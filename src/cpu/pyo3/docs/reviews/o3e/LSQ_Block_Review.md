# LSQ Block — Spec Review

> CL spec: `src/cpu/pyo3/docs/block_spec_cl/LSQ_Block_Spec.md` (675 lines)
> gem5 spec: `src/cpu/pyo3/docs/block_spec_gem5/LSQ_Block_Spec.md` (2941 lines)
> Parent spec: `src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`
> C++ source consulted: `src/cpu/o3/lsq_unit.{hh,cc}`, `src/cpu/o3/lsq.{hh,cc}`; sibling CL spec `IEW_Block_Spec.md`
> Reviewer notes: All correctness claims were cross-checked against the C++ source (`lsq_unit.cc` line numbers cited). The CL spec is a deliberately compact, method-based (CalleeIfcCL/CallerIfcCL) re-expression of the signal-based gem5 spec, so "missing" gem5-only content is judged by whether it affects functional correctness or RTL derivation, not by line-count parity.

## Summary

**Verdict: NEEDS REVISION.** The CL spec is well-structured, concise, and captures the core LSQ semantics (forwarding, TSO serialization, violation detection, squash, AMO/SC, snoop) far more compactly than the 2941-line gem5 reference. However, it contains one **Blocker** correctness defect in the `commit_stores`→`writeback_stores` pointer flow (the `commit_stores` pseudo-code advances `state_storeWBIt`, which gem5 never does and which would cause committed stores to be skipped for writeback if implemented literally), a **Major** CL-layering violation (`@update_ff` makes `CallerIfcCL` calls and a `CalleeIfcCL` method makes `CallerIfcCL` calls directly, both explicitly forbidden by the spec's own Section 1 rule), and a **Major** cross-block inconsistency (`lsq_store_violation` is sticky in the LSQ spec but one-shot in the IEW spec). Several gem5 features are omitted (split/unaligned accesses, HTM, TLBI/stale-translation, local-access/IPR, blocked-store retry, Result/Zombie queues) that should at least be explicitly declared out-of-scope for a CL model. None of the omissions are individually fatal, but collectively they leave an implementer guessing in enough places to require a revision pass before RTL/CL coding.

## 1. Coverage

**Verdict: PARTIAL — core memory-ordering functionality is covered; several gem5 features are omitted without an out-of-scope statement.**

- **Covered well (matches gem5 + C++):**
  - LQ/SQ entry fields, head/tail/count pointers, `storeWBIt`, `storesToWB`, `storeInFlight`, `isStoreBlocked`, `cacheBlocked` (CL §2.1–2.3 vs gem5 §2.1–2.2, `lsq_unit.hh:460-520`).
  - Store-to-load forwarding with the full decision matrix and physical-address mandate (CL §3.3/§3.6 vs gem5 §2.2 point 9, §8.10; C++ `lsq_unit.cc:1429-1471`).
  - TSO single-store-in-flight, `storeInFlight` set on send / cleared on response, cleanup-on-squash (CL §4.3 vs gem5 §2.9; C++ `lsq_unit.cc:1093,1207`).
  - Violation detection (store-on-load + load-on-load gated by `LSQCheckLoads`), `depCheckShift`, oldest-store-wins, 2-cycle recovery (CL §3.7 vs gem5 §2.6; C++ `lsq_unit.cc:526-599`).
  - Snoop invalidation, TSO force-squash of younger loads, LL/SC reservation clear, `snoop_inv_is_resp` distinction (CL §1.7/§5.4 vs gem5 §2.10, §8.11; C++ `lsq_unit.cc:443-521`).
  - Squash walk, `SquashWidth`/cycle, LQ tail→head, SQ **terminates** (not skips) on `canWB==1`, multi-cycle `squash_complete` handshake (CL §3.8 vs gem5 §2.16; C++ `lsq_unit.cc:944-1057`, `break` at 1029-1031).
  - AMO/SC: `canWB` set at execute, no data in `_data[]`, no forwarding, SC reservation check, SC-failure 1-cycle WritebackEvent, AMO dual response (CL §3.9 vs gem5 §2.7-2.8; C++ `lsq_unit.cc:727-733,886-911`).
  - Predicated-false fast path, strictly-ordered reschedule (CL §3.10 vs gem5 §2.3; C++ `lsq_unit.cc:623-629,1355-1374`).
  - DTLB tag scheme `tag = lq_idx | LQSize+sq_idx`, `ReqTagWidth=log2(LQSize+SQSize)` (CL §1.6 vs gem5 §8.9).
  - D-Cache port status (`cache_blocked`, `load_ports_free`/`store_ports_free`, `dcache_req_retry`, `dcache_resp_stall`) and `ResponseBufferDepth` (CL §1.5/§7 vs gem5 §3.3/§8.7).
  - Status outputs `free_lq/sq_entries`, `has_stores_to_wb`, `drain_done`, `update_next_cycle`, `squash_complete` (CL §1.4 vs gem5 §3.2).
  - Reset values (CL §6.3 vs gem5 §2.20).
  - Parameters: `FlagsWidth=12` (incl. `ATOMIC_RETURN_OP`/`ATOMIC_NO_RETURN_OP`), `FaultWidth=8`, `FORWARDING_LATENCY=1` default, `DTLB_HIT_CYCLES≥1` — all match the gem5 spec's final reviewed values (CL §7 vs gem5 §7).

- **Missing — should be declared out-of-scope or added (gem5 reference):**
  - **Split / unaligned accesses** (`SplitDataRequest`, `PartialFault`, two-fragment translation). gem5 §2.4, §8.4. The CL `dtlb_req(vaddr,...)` and `dcache_req(...)` assume a single fragment. A CL model needs at least a stated simplification ("single-fragment only; unaligned traps to ISA"). — *Major*
  - **Hardware Transactional Memory** (HTM): `htmStarts`/`htmStops`/`lastRetiredHtmUid`, transactional packet marking, HTM abort from cache, HTM squash UID recovery, `UnsquashableDirectRequest`. gem5 §2.15, §8.8. Entirely absent. — *Major* (unless HTM is explicitly out-of-scope for this CL model)
  - **Stale translation / TLBI handling** (`startStaleTranslationFlush`, `hasStaleTranslation`, `TLBI_EXT_SYNC_COMP`). gem5 §2.13. Absent; no `hasStaleTranslation` field on LQ/SQ entries. — *Major*
  - **Local access / memory-mapped IPR** (`isLocalAccess()` bypass of D-cache, `localAccessor` callback). gem5 §2.12. Absent. — *Minor* (RISC-V baseline may not need it, but the gem5 ref models it)
  - **Blocked-store retry path** (`writebackBlockedStore()`, the 5th replay path). gem5 §2.18. The CL spec has the `state_isStoreBlocked` flag (§2.3) and `dcache_req_retry` input (§1.5) but never describes the retry mechanism that re-sends the blocked store packet. — *Major*
  - **Result Queue / Zombie Request Table** (self-owned `LSQRequest` tracking after entry freed with in-flight ops; discarded-response accounting). gem5 §2.21, §8.5. The CL `pending_dcache_resp` is a single-entry buffer; there is no mechanism to discard responses for squashed loads, and `ResponseBufferDepth` is a parameter but the buffer design does not reflect it. — *Major*
  - **Store-prefetch handling** (store prefetch skipped during writeback, `storeWBIt++` without D-cache send). gem5 §2.14. CL §3.10 mentions only load prefetch. — *Minor*
  - **Cache-maintenance writeback behavior** (consumes a store port under TSO, `storeInFlight` hold-off). gem5 §2.11. CL §3.3 only lists cache-maintenance as a forwarding-scan exclusion. — *Minor*
  - **Barrier-LSQ interactions** (`iew_has_stores_to_wb` commit gate, release-store SQ-head enforcement). gem5 §2.19. CL covers release-store head enforcement (§3.5) and `has_stores_to_wb` (§1.4) but does not consolidate the barrier story. — *Minor*
  - **`bc_ldstq_count` backward-bus signal** (LSQ occupancy for Fetch SMT `LSQCount` policy). gem5 §3.9. CL §1.4 omits it. — *Minor*
  - **`effAddrValid` transition table** (false→true on translation complete; true→false on strictly-ordered / partial-forwarding reschedule; downstream consumers). gem5 §2.2.1. CL has the `eff_addr_valid` field but does not document the clear-on-reschedule semantics (see §2 finding on partial forwarding). — *Minor*
  - **Data-prefetch store** and **zero-size store** writeback skip (C++ `lsq_unit.cc:834-845`). CL writeback pseudo-code (§3.5) does not handle `size==0` or store-prefetch skips. — *Minor*

## 2. Control / Data Flow Correctness

**Verdict: ONE BLOCKER (commit→writeback pointer conflation) plus one Major CL-layering violation; remaining flows match gem5.**

- **[Blocker] `commit_stores` advances `state_storeWBIt` (CL §3.5, lines 394-403).** The pseudo-code walks `state_storeWBIt` forward setting `canWB` and `advance state_storeWBIt`. This is wrong. In gem5, `commitStores()` iterates the **whole `storeQueue`** with `for (auto& x : storeQueue)` and does **not** touch `storeWBIt` (`lsq_unit.cc:776-799`); `storeWBIt` is advanced **only** by writeback-side operations (`storePostSend` `lsq_unit.cc:1096`, SC failure `908`, zero-size `838`, data-prefetch `843`, local-access `925`). If the CL pseudo-code is implemented literally, after `commit_stores` runs, `state_storeWBIt` points *past* the just-committed stores, so the `writeback_stores` loop (which begins at `state_storeWBIt` and checks `se.canWB`) starts at the next uncommitted entry, fails the `canWB` check, and exits — **the committed stores are never sent to the D-cache**. The prose in §1.3 ("walk SQ forward, set canWB…") is correct; only the pseudo-code is wrong. *Fix: use a separate commit-walk iterator (or iterate head→tail like gem5) and leave `state_storeWBIt` untouched by commit.*

- **[Major] `@update_ff` makes `CallerIfcCL` calls; `CalleeIfcCL` method makes `CallerIfcCL` calls — both violate the spec's own layering rule.** CL §1 (line 15) states: "`@update_ff` runs before `@update_once`; no interface calls are permitted inside `@update_ff`" and "a `CalleeIfcCL` method only buffers into `pending_*`". Violations:
  - `up_ff_dcache_resp()` (§3.3, lines 310-318) is an `@update_ff` block that writes `state_*` **and** calls `execute_resp(...)` (a `CallerIfcCL`, per §1.4). It also runs `lookup_lq_by_seq` (a combinational CAM) inside the sequential block.
  - `dcache_resp()` (§3.3, lines 303-307) is a `CalleeIfcCL` method that directly calls `load_block(...)`/`load_retry(...)` (`CallerIfcCL`) instead of buffering into `pending_*`.
  These cannot be translated to synthesizable CL/RTL as written; the response handling must be split: `@update_ff` commits `pending_dcache_resp`→`state_*` only, and `@update_once` issues the `execute_resp`/`load_retry`/`load_block` calls.

- **[Minor] `eff_addr_valid` is not cleared on partial-forwarding stall.** CL §3.3 (lines 273-276) sets `stalled=1` + `stalling_store_seq` and reschedules, but leaves `eff_addr_valid=1`. gem5 clears `effAddrValid(false)` on partial-forwarding (`lsq_unit.cc:1576`) and on strictly-ordered reschedule (`lsq_unit.cc:1361`). The CL design retains `phys_addr` and gates re-issue via `stalled[i]`, so this is functionally defensible, but it is a deliberate divergence from gem5 that should be called out (and the `eff_addr_valid` transition table from gem5 §2.2.1 should be mirrored).

- **[Minor] `pending_exec_load` / `pending_exec_store` are single-entry (§2.6, line 181; §1.2).** With `LoadPorts=2`/`StorePorts=2` (defaults), the IQ may issue up to 2 loads/stores per cycle, but only one can be buffered. The spec does not define how the second issue is serialized or whether `execute_load` `rdy()` deasserts after the first. Throughput/arbitration underspecified.

- **Flows that correctly match gem5 (verified):** load forward-hit/miss/stall branching (§3.3 vs `lsq_unit.cc:1439-1471`); store execute data capture + violation scan + combinational `execute_resp` (§3.4 vs `lsq_unit.cc:727-733,526-599`); writeback TSO gate, release/SC head enforcement, SC-reservation check, SC-failure 1-cycle completion (§3.5 vs `lsq_unit.cc:819-911`); SQ head batch-pop on completion (§3.5 vs `lsq_unit.cc:1176-1181`); squash terminate-on-`canWB` (§3.8 vs `lsq_unit.cc:1029-1031`); snoop TSO force-squash (§5.4 vs `lsq_unit.cc:490-494`); AMO dual-response (§3.9 vs gem5 §3.2); 1-cycle commit→writeback pipeline delay (§4.2 vs gem5 §2.17 / `iew.cc:1480` vs `1494`); violation 2-cycle recovery (§3.7 vs gem5 §2.6).

## 3. Consistency (internal + with O3_Execution_Spec)

**Verdict: Major cross-block inconsistency on `lsq_store_violation`; minor internal-notation and parent-consistency items.**

- **[Major] `lsq_store_violation` sticky vs one-shot.** CL LSQ §1.4 (line 54) specifies `violation` is "**sticky until `violation_ack`**". CL IEW spec (`IEW_Block_Spec.md` line 161) lists `lsq_store_violation / lsq_store_violator_seqnum` as "**one-shot**". These are contradictory. The gem5 C++ is one-shot (`getMemDepViolator()` atomically reads+clears, `lsq_unit.cc:416-423`); the gem5 spec *recommends* sticky-with-ack (§3.2). The two CL sibling specs must agree. Additionally, `violation_ack` is referenced in the LSQ spec but is **not defined in any interface table** (it would be an IEW→LSQ input, absent from §1.1-1.3). *Fix: pick one semantics (recommend sticky+ack per gem5 HW recommendation), define `violation_ack` as an IEW→LSQ input, and update the IEW spec to match.*

- **[Minor] `execute_resp` timing mismatch with IEW spec.** CL IEW spec line 160 states loads respond "`DCACHE_HIT_CYCLES` after req". CL LSQ §4.1 gives forwarded-load latency as `DTLB_HIT_CYCLES + FORWARDING_LATENCY` and D-cache-load as `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES`. The IEW summary omits the DTLB component entirely. The LSQ spec is authoritative, but the IEW summary should reference it rather than contradict it.

- **[Minor] Pseudo-code notation inconsistency (internal).** §3.4 mixes `next_sq_data[sq_idx] = data  # written @update_ff` (correct staged notation) with `state_storesToWB[tid] += 1  # staged` and `state_violation_valid[tid] = 1  # staged` (writes to `state_*` inside `@update_once`, which §2 intro forbids: "`@update_once` … never write them"). The "# staged" hint is insufficient — all `@update_once` state mutations should use explicit `next_*` names committed by `@update_ff`.

- **[Minor] `state_storeWBIt dereferenceable` (§3.5, lines 398, 409) is pseudo-natural-language**, not a defined operation. For a CL/RTL spec, the iterator-validity condition (e.g., `storeWBIt != storeQueue.end()`) must be concrete.

- **[Minor] Parent O3_Execution_Spec consistency:** Consistent. Parent §2.5 describes per-thread LQ/SQ, store forwarding, `storeInFlight` — all reflected in the CL spec. Parent §3.3 phased-execution (Phase B computes EA, Phase B2 does mem access) matches CL §1.2 ("effective address is computed in Phase B by the FU and is passed in"). No parent conflicts found.

- **[Minor] Sibling MemDepUnit/IQ interface:** `violation`→IEW→IQ→MemDepUnit StoreSet training path (CL §1.4/§3.7) matches the gem5 routing (gem5 §3.2 `mdu_violation_valid` diagram). Consistent.

## 4. Hardware Implementation Friendliness

**Verdict: Major issues — the layering violations and pointer conflation force a designer to re-derive the CL structure; several structures are undersized or underspecified.**

- **[Major] CL 5-layer structure is violated by the pseudo-code** (see §2 Blocker/Major). An RTL/CL implementer cannot directly transcribe `up_ff_dcache_resp` (writes state + calls out + CAM lookup in the sequential block). This is the single biggest obstacle to "direct RTL/CL implementation."

- **[Major] `pending_exec_load`/`pending_exec_store` single-entry vs `LoadPorts`/`StorePorts ≥ 2`.** No arbitration, no per-port indexing, no `rdy()` deassertion after one accept. A designer must invent the multi-issue buffering.

- **[Major] No discarded-response path for squashed loads.** gem5's `ignoredResponses` (`lsq_unit.cc:1106-1108`) drops responses whose LQ entry was freed. The CL `pending_dcache_resp` (single entry) and `up_ff_dcache_resp` `lookup_lq_by_seq` have no defined behavior when the lookup misses (entry already squashed). This is a correctness gap for squash-during-miss.

- **[Minor] SQ-entry flag fields referenced by the CAM are not in the SQ entry table.** §3.3/§3.5 read `se.is_atomic`, `se.is_sc`, `se.is_all_zeros`, `se.is_masked`, `se.strictly_ordered`, `se.cache_maintenance`, `se.is_release` combinationally, but §2.2 only lists `is_atomic`/`is_sc`/`is_all_zeros` as explicit fields — the rest must be decoded from the `flags` field. The spec should state that these are decoded flag outputs resident on the SQ entry (or list them as fields), since the CAM needs them as per-entry 1-bit signals.

- **[Minor] `sqIt`/`lqIt` not in entry field tables.** §2.4/§2.5/§3.3/§3.4 rely on `load.sqIt` and `store.lqIt` but §2.1/§2.2 do not list them (they live on the `DynInstPtr` in gem5, `lsq_unit.hh` §2.20.5). The spec should state where these iterators are stored and that they are set at dispatch (`sqIt=storeQueue.end()` for loads, `lqIt=loadQueue.end()` for stores).

- **[Minor] Multi-load/multi-store per-cycle port arbitration not specified.** §3.5 "Writeback arbitration" only states store priority over loads; no round-robin/age policy among same-type ports, no SMT fairness (gem5 §3.6 notes `cachePortBusy` takes only `is_load`, not `tid`).

- **[Minor] `ResponseBufferDepth` parameter exists (§7) but the `pending_dcache_resp` design is single-entry.** The buffer depth parameter is not connected to any described structure.

- **[Minor] Reset table (§6.3) incomplete.** Resets `valid`/`fsm`/`stalled`/pointers/counters but not `eff_addr_valid`, `phys_addr`, `possible_load_violation`, `resp_data`, `pending_resp`, SQ `canWB`/`committed`/`completed`/`data`. For a CL model these should be explicitly "don't-care on reset because valid=0" or listed.

- **[Good] Power/area/CAM analysis is appropriately omitted** for a CL spec (the gem5 spec's §2.23 CAM optimization discussion is gem5/RTL-level detail not needed in a CL model). `FORWARDING_LATENCY=1` recommendation and `SquashWidth` guidance are retained, which is the right level.

## 5. Conciseness & Clarity

**Verdict: GOOD — the spec is appropriately concise (675 vs 2941 lines); main detractions are pseudo-code notation sloppiness and one redundancy.**

- **[Good] Right level of abstraction.** Method-based CL interfaces (CalleeIfcCL/CallerIfcCL) with the 5-layer pattern is a clean, compact re-expression. Gem5 C++ trivia (`M5PanicFault` simulation artifact, `recvRespThrottling`, `LSQRequest` self-ownership C++ mechanics) is correctly omitted or abstracted. No legacy change-history baggage (unlike the gem5 spec's §9 review log).

- **[Minor] Forwarding decision matrix appears twice** — once as a flow in §3.3 Stage B (lines 262-292) and once as a table in §3.3 (lines 321-331). §3.6 then summarizes again. Consider keeping only the table and the single-line invariants.

- **[Minor] Pseudo-code mixes Python control flow with natural-language predicates** (`state_storeWBIt dereferenceable`, `sq_range_youngest_to_oldest(lq_idx)`, `lq_range_youngest(...)`, `complete_store_immediately(se, success=0)`). These undefined helpers force the reader to guess the iteration bounds and side effects. Either define them or use concrete index arithmetic with `& (Size-1)` wraparound (which the spec already uses elsewhere).

- **[Minor] "staged" comment convention is used inconsistently** to hand-wave `@update_once`→`@update_ff` state transfer (see §3). A single explicit `next_*` convention would remove ambiguity.

- **[Nit] §3.5 "Balanced alternative: store priority only when `storesToWB>0 && !storeInFlight`"** is a useful aside but reads as a design suggestion mid-spec; fine to keep but could be a footnote.

- **[Nit] §1.4 lists `cache_unblocked` under "LSQ → IEW/Commit" outputs**, but it is triggered by the D-Cache `cache_blocked` input (§1.5). The direction is technically correct (LSQ pulses it to the IQ) but the table grouping could confuse; a note that it is derived from the D-Cache input would help.

## Issues Table

| # | Severity | Category | Location | Description | Suggested Fix |
|---|----------|----------|----------|-------------|---------------|
| 1 | Blocker | Correctness | CL §3.5 `up_ff_commit_stores` (lines 394-403) | `commit_stores` pseudo-code advances `state_storeWBIt`. gem5 `commitStores` (`lsq_unit.cc:776-799`) never touches `storeWBIt`; only writeback-side ops advance it (`storePostSend` `lsq_unit.cc:1096`). Implemented literally, committed stores are skipped by `writeback_stores` and never reach the D-cache. | Use a separate commit-walk iterator (head→tail) to set `canWB`; leave `state_storeWBIt` untouched by commit. |
| 2 | Major | HW/CL friendliness / Consistency | CL §3.3 `up_ff_dcache_resp` (lines 310-318), `dcache_resp` (303-307) | `@update_ff` calls `execute_resp` (CallerIfcCL) and runs `lookup_lq_by_seq` CAM; `CalleeIfcCL` `dcache_resp` directly calls `load_block`/`load_retry`. Both violate the §1 layering rule ("no interface calls in `@update_ff`"; "CalleeIfcCL only buffers"). | Split: `@update_ff` commits `pending_dcache_resp`→`state_*` only; `@update_once` issues `execute_resp`/`load_retry`/`load_block`. `dcache_resp` buffers retry/block decisions into `pending_*`. |
| 3 | Major | Consistency (cross-block) | CL LSQ §1.4 (line 54) vs CL IEW §1.10 (line 161) | `lsq_store_violation` is **sticky until `violation_ack`** in LSQ spec but **one-shot** in IEW spec. `violation_ack` is referenced but never defined as an IEW→LSQ input. | Pick one semantics (recommend sticky+ack per gem5 HW rec), define `violation_ack` in the IEW→LSQ interface, update IEW spec to match. |
| 4 | Major | Coverage | CL §1.5/§2.6/§3.5 | Blocked-store retry path (`writebackBlockedStore`) not described despite `state_isStoreBlocked` (§2.3) and `dcache_req_retry` (§1.5) existing. gem5 §2.18 5th path. | Add a `writeback_blocked_store` flow: on `dcache_req_retry`, re-send the blocked store packet via `storeWBIt`; clear `isStoreBlocked` on success. |
| 5 | Major | Coverage | CL §3.3 `up_ff_dcache_resp` | No discarded-response path for squashed loads (gem5 `ignoredResponses`, `lsq_unit.cc:1106-1108`). `lookup_lq_by_seq` miss behavior undefined. | Define: if `lookup_lq_by_seq` misses (entry squashed), drop the response and increment an `ignored_responses` counter; do not assert `execute_resp`. |
| 6 | Major | Coverage | CL §1.6/§2.1/§2.2/§7 | Split/unaligned accesses, HTM, TLBI/stale-translation, local-access/IPR, Result/Zombie queues entirely absent with no out-of-scope statement. | Add an explicit "Out of scope for this CL model" list (or minimal handling), at minimum for split accesses and discarded-response tracking. |
| 7 | Major | HW friendliness | CL §2.6/§1.2 | `pending_exec_load`/`pending_exec_store` single-entry but `LoadPorts`/`StorePorts` default to 2; no multi-issue buffering/arbitration defined. | Either size the pending buffers per port (`pending_exec_load[LoadPorts]`) and define port arbitration, or state single-issue-per-cycle and set default `LoadPorts=1`. |
| 8 | Minor | Correctness / Coverage | CL §3.3 (lines 273-276) | `eff_addr_valid` not cleared on partial-forwarding stall; gem5 clears it (`lsq_unit.cc:1576`). CL design is defensible but diverges undocumented. | Either clear `eff_addr_valid` on reschedule to match gem5, or explicitly document the divergence and add the `eff_addr_valid` transition table (gem5 §2.2.1). |
| 9 | Minor | Coverage | CL §3.5/§3.10 | Store-prefetch and zero-size store writeback skips absent (C++ `lsq_unit.cc:834-845`); cache-maintenance writeback port behavior absent (gem5 §2.11). | Add zero-size / store-prefetch `storeWBIt++`-without-D-cache-send cases to `writeback_stores`; note cache-maintenance consumes a store port under TSO. |
| 10 | Minor | HW friendliness | CL §2.2 | SQ-entry flags read by the CAM (`is_masked`, `strictly_ordered`, `cache_maintenance`, `is_release`) are not listed as entry fields; `sqIt`/`lqIt` not in entry tables. | State that request flags are decoded into per-entry 1-bit signals on the SQ entry; list `sqIt`/`lqIt` (on DynInst, set at dispatch) explicitly. |
| 11 | Minor | Consistency (internal) | CL §3.4 (lines 356-382) | Pseudo-code writes `state_*` inside `@update_once` ("# staged") contradicting §2 intro; mixes `next_*` and `state_*` notation. | Use explicit `next_*` names for all `@update_once` mutations, committed by `@update_ff`. |
| 12 | Minor | Consistency (cross-block) | CL IEW §1.10 (line 160) vs CL LSQ §4.1 | IEW execute_resp timing omits `DTLB_HIT_CYCLES` and forwarding latency that LSQ §4.1 specifies. | Update IEW summary to reference LSQ §4.1's timing classes, or state the DTLB component. |
| 13 | Minor | Coverage | CL §1.4 | `bc_ldstq_count` (Fetch SMT `LSQCount` policy input) missing (gem5 §3.9). | Add `ldstq_count` to the LSQ→backward-bus status outputs. |
| 14 | Minor | HW friendliness | CL §6.3 | Reset table omits `eff_addr_valid`, `phys_addr`, `possible_load_violation`, `canWB`/`committed`/`completed`/`data`, `resp_data`/`pending_resp`. | Either list them or state "all non-listed entry fields are don't-care when `valid=0`". |
| 15 | Minor | Clarity | CL §3.5 (lines 398, 409); §3.3/§3.4 helpers | Pseudo-natural-language predicates (`storeWBIt dereferenceable`, `sq_range_youngest_to_oldest`, `complete_store_immediately`) are undefined. | Define helpers or use concrete `& (Size-1)` index arithmetic. |
| 16 | Nit | Clarity | CL §3.3/§3.6 | Forwarding decision matrix appears twice (Stage B flow + table) plus a §3.6 recap. | Keep only the table + single-line invariants. |
| 17 | Nit | Clarity | CL §1.4 | `cache_unblocked` grouped under LSQ→IEW outputs but is derived from the D-Cache `cache_blocked` input (§1.5). | Add a note that it is a derived pulse triggered by the D-Cache unblocking. |
