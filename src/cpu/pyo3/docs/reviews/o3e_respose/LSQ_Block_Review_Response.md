# LSQ Block — Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e/LSQ_Block_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/LSQ_Block_Spec.md`
> Evidence base: gem5 C++ (`src/cpu/o3/lsq_unit.{hh,cc}`, `src/cpu/o3/lsq.{hh,cc}`, `src/cpu/o3/iew.cc`), gem5 spec (`src/cpu/pyo3/docs/block_spec_gem5/LSQ_Block_Spec.md`), sibling CL spec `IEW_Block_Spec.md`, parent `O3_Execution_Spec.md`. All C++ line numbers cite `src/cpu/o3/lsq_unit.cc` unless a different file is named.

## Verdict

**NEEDS REVISION.** The CL LSQ spec is a high-quality, compact re-expression of the 2941-line gem5 reference — its coverage of forwarding, TSO serialization, violation detection, squash, AMO/SC, and snoop semantics is faithful and well-organized. The CL 5-layer decomposition is correctly applied to most flows.

However, after cross-checking every review claim against the gem5 C++ source, **the Blocker (Issue 1) and Major Issue 2 are both confirmed valid** and would produce either incorrect functional behavior (committed stores skipped for writeback) or non-synthesizable CL (interface calls inside `@update_ff`). These must be fixed before the spec can serve as an executable CL model. The remaining Major/Minor issues are all valid against the C++ evidence and are cleanly resolvable within the LSQ spec.

**One cross-block conflict** (Issue 3: `lsq_store_violation` sticky vs one-shot) is **flagged for main-agent arbitration** rather than unilaterally resolved, because it touches both the LSQ and IEW specs and the gem5 C++ (one-shot) and gem5 spec recommendation (sticky+ack) intentionally diverge.

**Mandatory pre-implementation fixes:** Issues 1, 2, 4, 5, 7 (Blocker + correctness/synthesizability). **Strongly recommended:** 6, 8, 9, 10, 11, 13, 14, 15. **Arbitration:** Cross-Block Conflict 1 (Issue 3). **Editorial:** 12, 16, 17.

---

## Issue-by-Issue Analysis

### Issue 1 — (BLOCKER) `commit_stores` advances `state_storeWBIt`

- **Review claim**: CL §3.5 `up_ff_commit_stores` (lines 394-403) walks `state_storeWBIt` forward setting `canWB` and `advance state_storeWBIt`. gem5's `commitStores()` iterates the whole `storeQueue` and never touches `storeWBIt`; if implemented literally, the just-committed stores are skipped by `writeback_stores` and never reach the D-Cache.
- **Validity**: **VALID (confirmed).** C++ evidence:
  - `LSQUnit::commitStores` (`lsq_unit.cc:776-799`):
    ```cpp
    for (auto& x : storeQueue) {     // age-order forward iteration of the *whole* SQ
        assert(x.valid());
        if (!x.canWB()) {
            if (x.instruction()->seqNum > youngest_inst) { break; }
            x.canWB() = true;
            ++storesToWB;
        }
    }
    ```
    No reference to `storeWBIt` anywhere in `commitStores`. The loop body is a pure flag set + counter bump on the SQ entries themselves.
  - `storeWBIt` is advanced **only** on the writeback side:
    - `storePostSend` (`lsq_unit.cc:1096`) — normal store send after the D-Cache accepts the packet.
    - SC failure (`lsq_unit.cc:906-911`) — `completeStore(storeWBIt); if (!storeQueue.empty()) storeWBIt++; else storeWBIt = storeQueue.end();`
    - Zero-size store (`lsq_unit.cc:834-840`) — `completeStore(storeWBIt++); continue;`
    - Data-prefetch skip (`lsq_unit.cc:842-845`) — `storeWBIt++; continue;`
    - Local-access IPR (`lsq_unit.cc:915-926`) — `completeStore(storeWBIt); storeWBIt++; continue;`
  - `storeWBIt` is initialized at `lsq_unit.cc:233` (`storeWBIt = storeQueue.begin();`) and reset to `end()` only when the queue is emptied (`lsq_unit.cc:910`).
  - `writebackStores` (`lsq_unit.cc:812-941`) loop guard is `storeWBIt.dereferenceable() && storeWBIt->valid() && storeWBIt->canWB() && ((!needsTSO) || (!storeInFlight)) && lsq->cachePortAvailable(false)` (`lsq_unit.cc:819-824`) — it begins wherever `storeWBIt` currently points. If commit had advanced `storeWBIt` past the just-committed stores, the loop would start at the next uncommitted entry, fail the `canWB` check, and exit immediately. The committed stores would never be sent to the D-Cache. **The Blocker is real.**
- **HW adaptation**: None — this is a faithful gem5 invariant, not an adaptation. `storeWBIt` is the *writeback iterator* (advances as packets are sent); commit only sets the `canWB` flag. Conflating the two iterators breaks the producer (commit) / consumer (writeback) handoff.
- **Decision**: **Purely internal to LSQ → propose fix.**
- **Proposed spec change** (replace CL §3.5 `up_ff_commit_stores` pseudo-code):
  ```
  # Layer 5 — commit marks canWB; uses a SEPARATE commit-walk iterator, NOT state_storeWBIt
  def up_ff_commit_stores():
      if pending_commit_store[tid] is not None:
          (tid, youngest) = pending_commit_store[tid]
          # Iterate SQ head→tail in program order, matching gem5's `for (auto& x : storeQueue)`.
          # Stop at the first entry with seqNum > youngest (matches C++ `break`).
          idx = state_sq_head[tid]
          while idx != state_sq_tail[tid]:
              se = state_sq[idx]
              if not se.valid: break              # defensive (shouldn't happen on committed range)
              if se.seqnum > youngest: break      # C++ lsq_unit.cc:786-788
              if not se.canWB:
                  next_sq_canWB[idx] = 1          # staged; committed by this @update_ff
                  state_storesToWB[tid] += 1      # staged
              idx = (idx + 1) & (SQSize-1)
          # state_storeWBIt is NOT modified here — it is advanced only by writeback.
          pending_commit_store[tid] = None
  ```
  Add an explicit invariant note in §2.3: *"`state_storeWBIt` is advanced **only** by the writeback path (`storePostSend`, SC-failure fast-complete, zero-size skip, data-prefetch skip, local-access IPR skip). It is **never** advanced by `commit_stores`."*

---

### Issue 2 — (MAJOR) `@update_ff` makes `CallerIfcCL` calls; `CalleeIfcCL` method makes `CallerIfcCL` calls

- **Review claim**: CL §3.3 `up_ff_dcache_resp()` (lines 310-318) is an `@update_ff` block that writes `state_*` **and** calls `execute_resp(...)` (a `CallerIfcCL`); it also runs `lookup_lq_by_seq` (a combinational CAM) inside the sequential block. `dcache_resp()` (CL §3.3, lines 303-307) is a `CalleeIfcCL` method that directly calls `load_block(...)`/`load_retry(...)` (`CallerIfcCL`) instead of buffering into `pending_*`. Both violate the spec's own §1 layering rule.
- **Validity**: **VALID (confirmed against CL rules).** The CL rules in Context (CRITICAL CL RULES #3 and #4) are unambiguous:
  - Rule #3: *"`@update_ff` MUST NOT make `CallerIfcCL` calls (interface calls in `@update_ff` have non-deterministic ordering)."*
  - Rule #4: *"`CalleeIfcCL` methods MUST only buffer into `pending_*` — they MUST NOT make `CallerIfcCL` calls directly."*

  The CL spec violates both:
  - `up_ff_dcache_resp` (CL §3.3, line 317) calls `execute_resp(seqnum, tid, is_load=1, fault, result=data, forwarding_valid=0)` from inside `@update_ff`. Line 313 also runs `lookup_lq_by_seq(tid, seqnum)` — a combinational LQ CAM — inside the sequential block.
  - `dcache_resp` (CL §3.3, lines 304-307) calls `load_block(seqnum, tid)` or `load_retry(seqnum, tid)` directly from the CalleeIfcCL method body, instead of buffering a retry/block decision into `pending_*` for `@update_once` to consume.
- **gem5 C++ reference**: The C++ side does not separate "CalleeIfcCL" from "@update_ff" the way CL does — `recvTimingResp` (`lsq_unit.cc:91-103`) dispatches to `request->recvTimingResp()`, which eventually calls `completeDataAccess` (load path, `lsq_unit.cc:104`) or `completeStore` (store path, `lsq_unit.cc:1162`). The "issue `execute_resp` to IEW" side-effect in gem5 happens via `iewStage->wakeCPU()` and the `instToCommit` queue (not a same-cycle interface call from inside the response handler). The CL spec's bundling of "commit response to state" + "issue `execute_resp` to IEW" into one `@update_ff` is the layering mistake.
- **HW adaptation**: Not a HW adaptation — these are pure CL layering violations. As written, the pseudo-code cannot be translated to synthesizable CL/RTL: an `@update_ff` block runs before `@update_once` and its CallerIfcCL calls would resolve in non-deterministic order against the consumer's `@update_once` (CRITICAL CL RULE #2 — `@update_ff` ordering across components is UNDEFINED).
- **Decision**: **Purely internal to LSQ → propose fix.**
- **Proposed spec change** — split the response path into three layers (matching the 5-layer pattern):

  **Layer 1 (CalleeIfcCL — buffer only):**
  ```
  def dcache_resp(seqnum, tid, data, fault, retry):
      # Buffer the FULL response (including retry classification) into pending_*.
      # Do NOT call load_block/load_retry here.
      if retry:
          # Defer the retry-vs-block decision to @update_ff (which reads state_cacheBlocked)
          # and the actual CallerIfcCL call to @update_once.
          pending_dcache_retry = (seqnum, tid)
      else:
          pending_dcache_resp = (seqnum, tid, data, fault)
  ```

  **Layer 5 (@update_ff — commit pending_* to state_* only, NO interface calls):**
  ```
  def up_ff_dcache_resp():
      # Commit normal load/store responses to state. No CallerIfcCL calls.
      if pending_dcache_resp is not None:
          (seqnum, tid, data, fault) = pending_dcache_resp
          lq_idx = state_lq_seqmap.lookup(tid, seqnum)   # pre-built seq→idx map, NOT a CAM
                                                          # in @update_ff (or move to @update_once)
          if lq_idx is None:
              # Entry already squashed/freed — discard (Issue 5 fix)
              state_ignored_responses += 1
          else:
              state_lq[lq_idx].resp_data    = data
              state_lq[lq_idx].pending_resp = 1
              state_lq[lq_idx].fsm          = Complete
              pending_execute_resp_load = (seqnum, tid, fault, data)   # hand to @update_once
          pending_dcache_resp = None

      # Translate retry decisions into state for @update_once to consume.
      if pending_dcache_retry is not None:
          (seqnum, tid) = pending_dcache_retry
          if state_cacheBlocked:
              pending_load_block = (seqnum, tid)        # consumed by @update_once
          else:
              pending_load_retry = (seqnum, tid)        # consumed by @update_once
          pending_dcache_retry = None
  ```
  Note: `lookup_lq_by_seq` (a combinational CAM over `state_lq[*].seqnum`) must NOT run in `@update_ff`. Either (a) maintain a parallel `state_lq_seqmap[tid]` (a flat seqNum→LQ-index SRAM written at insert time and invalidated at commit/squash time — the HW-friendly option), or (b) move the CAM lookup into `@update_once` and have `@update_ff` only mark "a response arrived" — the lookup and `execute_resp` then both happen in `@update_once`. Option (b) is simpler and matches the gem5 C++ structure (`recvTimingResp` → `completeDataAccess` does the lookup, then `instToCommit` carries the data forward for IEW's next-tick processing). Recommend option (b).

  **Layers 2-4 (@update_once — issue CallerIfcCL calls):**
  ```
  def up_once_dcache_resp():
      if pending_execute_resp_load is not None:
          (seqnum, tid, fault, data) = pending_execute_resp_load
          execute_resp(seqnum, tid, is_load=1, fault, result=data, forwarding_valid=0)
          pending_execute_resp_load = None
      if pending_load_retry is not None:
          (seqnum, tid) = pending_load_retry
          load_retry(seqnum, tid)
          pending_load_retry = None
      if pending_load_block is not None:
          (seqnum, tid) = pending_load_block
          load_block(seqnum, tid)
          pending_load_block = None
  ```

  **Layer assignment summary** (corrected):
  | Layer | Site | Permitted actions |
  |-------|------|-------------------|
  | 1 (CalleeIfcCL) | `dcache_resp` | Buffer to `pending_dcache_resp` / `pending_dcache_retry` only |
  | 5 (@update_ff) | `up_ff_dcache_resp` | Commit `pending_dcache_resp` → `state_lq[*]`; classify retry vs block → `pending_load_retry` / `pending_load_block`; **NO CallerIfcCL calls; NO CAM over state_*** |
  | 2-4 (@update_once) | `up_once_dcache_resp` | Drain `pending_execute_resp_load` / `pending_load_retry` / `pending_load_block` via `execute_resp` / `load_retry` / `load_block` |

---

### Issue 3 — (MAJOR, CROSS-BLOCK) `lsq_store_violation` sticky (LSQ) vs one-shot (IEW)

→ **Flagged for main-agent arbitration.** See §Cross-Block Conflicts below.

---

### Issue 4 — (MAJOR) Blocked-store retry path not described

- **Review claim**: CL §1.5/§2.3/§3.5 have the `state_isStoreBlocked` flag and the `dcache_req_retry` input, but never describe the retry mechanism that re-sends the blocked store packet. gem5 §2.18 5th path.
- **Validity**: **VALID (confirmed).** C++ evidence:
  - `LSQUnit::writebackBlockedStore` (`lsq_unit.cc:802-809`):
    ```cpp
    assert(isStoreBlocked);
    storeWBIt->request()->sendPacketToCache();
    if (storeWBIt->request()->isSent()){ storePostSend(); }
    ```
  - Called from `writebackStores` (`lsq_unit.cc:814-817`) as the very first action when `isStoreBlocked` is set — it short-circuits the normal `while (storesToWB > 0 ...)` loop.
  - The retry is triggered by `recvRetry` (`lsq_unit.cc:1297` per gem5 spec §3.3) which clears `isStoreBlocked` and re-enters `writebackStores`.
  - The CL spec's `up_once_writeback_stores` (§3.5) has no branch for `state_isStoreBlocked[tid]` — it would proceed straight to the TSO/port checks and re-send a different store, corrupting the in-flight packet.
- **HW adaptation**: None — required for correctness under D-Cache back-pressure.
- **Decision**: **Purely internal to LSQ → propose spec addition.**
- **Proposed spec change** — add at the top of `up_once_writeback_stores` (CL §3.5):
  ```
  def up_once_writeback_stores():
      for tid in range(num_threads):
          # Blocked-store retry path (matches C++ lsq_unit.cc:814-817, 802-809)
          if state_isStoreBlocked[tid]:
              # Re-send the SAME store packet at storeWBIt (do NOT advance the iterator).
              se = state_sq[state_storeWBIt]
              dcache_req(se.phys_addr, is_load=0, se.data, se.size, se.byte_enable, tid, se.flags)
              if dcache_req_accepted:    # caller returns accept/NAK
                  state_isStoreBlocked[tid] = 0     # staged
                  # storePostSend-equivalent: advance storeWBIt, set storeInFlight, etc.
                  ... (same as the normal send path below)
              continue   # do not enter the normal while-loop this cycle
          # ... existing normal-path body ...
  ```
  Add a row to §1.5 documenting that `dcache_req_retry` clears `state_isStoreBlocked` and re-enters `up_once_writeback_stores` next cycle.

---

### Issue 5 — (MAJOR) No discarded-response path for squashed loads

- **Review claim**: CL §3.3 `up_ff_dcache_resp` `lookup_lq_by_seq` has no defined behavior when the lookup misses (entry already squashed). gem5's `ignoredResponses` (`lsq_unit.cc:1106-1108`) drops responses whose LQ entry was freed. Correctness gap for squash-during-miss.
- **Validity**: **VALID (confirmed).** C++ evidence:
  - `LSQUnit::writeback` (`lsq_unit.cc:1100-1109`):
    ```cpp
    iewStage->wakeCPU();
    if (inst->isSquashed()) {
        assert (!inst->isStore() || inst->isStoreConditional());
        ++stats.ignoredResponses;
        return;
    }
    ```
  - The squashed-instruction short-circuit happens *before* any state update — the response is silently dropped and a counter is bumped.
  - The CL spec's `lookup_lq_by_seq` has no miss case defined; if the entry was invalidated by a squash between request issue and response arrival, the lookup would either fault or, worse, write `state_lq[*]` fields on a freed/reused entry.
- **HW adaptation**: None — required for correctness (squash-during-miss is a normal operating condition, not a corner case).
- **Decision**: **Purely internal to LSQ → propose fix.**
- **Proposed spec change** — in the corrected `up_ff_dcache_resp` (see Issue 2 fix), add the miss branch explicitly:
  ```
  lq_idx = lookup_lq_by_seq(tid, seqnum)   # NOTE: in @update_once, NOT @update_ff (see Issue 2)
  if lq_idx is None or not state_lq[lq_idx].valid
                    or state_lq[lq_idx].seqnum != seqnum:
      # Entry already squashed/freed — drop the response (matches C++ lsq_unit.cc:1105-1108)
      state_ignored_responses += 1
      # Do NOT assert execute_resp; do NOT write state_lq fields.
      return
  ```
  Add `state_ignored_responses` (per-thread counter, `log2(LQSize+1)` width or wider) to §2.3 and document it as a debug/stat counter matching C++ `stats.ignoredResponses`.

---

### Issue 6 — (MAJOR) Split/unaligned, HTM, TLBI, local-access, Result/Zombie queues absent

- **Review claim**: CL §1.6/§2.1/§2.2/§7 omit Split/unaligned accesses, HTM, TLBI/stale-translation, local-access/IPR, Result/Zombie queues with no out-of-scope statement.
- **Validity**: **VALID (confirmed).** C++ evidence for each omitted feature:
  - **Split / unaligned accesses**: `LSQRequest::isSplit()`, `SplitDataRequest`, `PartialFault`. Referenced in `lsq_unit.cc:1379` (`request->isSplit() ? " split" : ""`). The CL `dtlb_req(vaddr,...)` / `dcache_req(...)` assume a single fragment.
  - **HTM**: `lsq_unit.cc:1500-1510` (store-to-load forwarding within a transaction), `lsq_unit.cc:1604-1609` (HTM cmd load), `getLatestHtmUid()` (`lsq_unit.cc:1062-1066`). HTM abort handling and `UnsquashableDirectRequest` are entirely absent from the CL spec.
  - **Stale translation / TLBI**: gem5 spec §2.13. The CL LQ/SQ entry tables (§2.1/§2.2) have no `hasStaleTranslation` field; no `TLBI_EXT_SYNC_COMP` handling.
  - **Local access / IPR**: `lsq_unit.cc:915-927` — `request->mainReq()->isLocalAccess()` bypasses the D-Cache entirely and calls `localAccessor(thread, main_pkt)`. The CL spec has no equivalent path.
  - **Result Queue / Zombie Request Table**: gem5 §2.21, §8.5 — `LSQRequest` self-ownership after the LQ/SQ entry is freed with in-flight ops. The CL `pending_dcache_resp` is single-entry and has no discarded-response accounting (see Issue 5).
- **HW adaptation**: None — these are genuine coverage gaps.
- **Decision**: **Purely internal to LSQ → propose explicit out-of-scope declaration** (preferred for a CL baseline model) **OR minimal spec additions** (if any of these are required for the target ISA).
- **Proposed spec change** — add a new subsection §1.8 "Out of Scope for the CL Baseline Model":
  ```
  ### 1.8 Out of Scope for the CL Baseline Model

  The following gem5 features are NOT modeled in this CL spec. They must be
  re-introduced if/when the target ISA or memory model requires them:

  | Feature | gem5 reference | Re-introduction trigger |
  |---------|----------------|-------------------------|
  | Split / unaligned accesses | §2.4, §8.4; `SplitDataRequest` | ISA with split-access trap semantics (e.g., ARM unaligned) |
  | Hardware Transactional Memory (HTM) | §2.15, §8.8; `lsq_unit.cc:1500-1510` | ISA with HTM instructions (x86 RTM, ARM TME) |
  | Stale translation / TLBI | §2.13; `hasStaleTranslation` | Multi-core with TLB shootdown |
  | Local access / memory-mapped IPR | §2.12; `lsq_unit.cc:915-927` | ISA with `M5Ops` or MMIO-side-effect loads |
  | Result Queue / Zombie Request Table | §2.21, §8.5 | Required only if LQ/SQ entries can be freed while ops are still in-flight to the D-Cache (typically false in a HW model where entries are held until response) |
  | `UnsquashableDirectRequest` | §8.8 | HTM-only |
  ```
  Add a note in §3.3 / §3.5 that single-fragment, no-HTM, no-TLBI, no-IPR is assumed.

---

### Issue 7 — (MAJOR) `pending_exec_load` / `pending_exec_store` single-entry vs `LoadPorts` / `StorePorts` ≥ 2

- **Review claim**: CL §2.6/§1.2 — `pending_exec_load` / `pending_exec_store` are single-entry, but `LoadPorts=2` / `StorePorts=2` are the defaults (§7). The IQ may issue up to 2 loads/stores per cycle, but only one can be buffered. Throughput/arbitration underspecified.
- **Validity**: **VALID (confirmed by spec inspection).** The CL §7 table lists `LoadPorts=2` and `StorePorts=2` as defaults. The §2.6 buffer table lists `pending_exec_load` / `pending_exec_store` as scalars (no indexing by port). The §1.2 `rdy()` check (`entry FSM == Idle && !stalled[lq_idx]`) does not deassert after one accept per cycle, so the second issue in the same cycle has no defined buffering target.
- **HW adaptation**: This is a CL simplification that under-utilizes the configured port bandwidth. It is not a HW-friendly adaptation — multi-port D-Cache designs expect per-port issue buffering.
- **Decision**: **Purely internal to LSQ → propose multi-issue buffering.**
- **Proposed spec change**:
  - Change §2.6 buffer table entries to per-port arrays:
    ```
    | pending_exec_load[LoadPorts]  | execute_load (port-arb) | @update_once then @update_ff | Issue request (one per port) |
    | pending_exec_store[StorePorts]| execute_store (port-arb)| @update_once then @update_ff | Issue request (one per port) |
    ```
  - Update §1.2 `execute_load`/`execute_store` `rdy()` to:
    ```
    rdy() = (any pending_exec_load[p] is None) and entry FSM == Idle and !stalled[lq_idx]
    ```
    and have IQ route the issue to the first free port slot.
  - Update §3.3 `up_once_load` to iterate over `pending_exec_load[:]` and process all non-None entries (each may issue a DTLB req or SQ CAM in parallel — limited by DTLB port count, which is a separate parameter).
  - Alternative (simpler, lower-throughput): keep single-entry buffers and change §7 defaults to `LoadPorts=1`, `StorePorts=1`. Document the throughput trade-off. Recommend the multi-entry option since the defaults are already 2.

---

### Issue 8 — (MINOR) `eff_addr_valid` not cleared on partial-forwarding stall

- **Review claim**: CL §3.3 (lines 273-276) sets `stalled=1` + `stalling_store_seq` and reschedules, but leaves `eff_addr_valid=1`. gem5 clears `effAddrValid(false)` on partial-forwarding (`lsq_unit.cc:1576`) and on strictly-ordered reschedule (`lsq_unit.cc:1361`).
- **Validity**: **VALID (confirmed).** C++ evidence:
  - Partial-forwarding stall (`lsq_unit.cc:1561-1588`):
    ```cpp
    stalled = true;
    stallingStoreIsn = store_it->instruction()->seqNum;
    stallingLoadIdx = load_idx;
    iewStage->rescheduleMemInst(load_inst);
    load_inst->clearIssued();
    load_inst->effAddrValid(false);      // line 1576 — cleared
    ++stats.rescheduledLoads;
    ```
  - Strictly-ordered reschedule (`lsq_unit.cc:1355-1374`):
    ```cpp
    if (request->mainReq()->isStrictlyOrdered() && ...) {
        iewStage->rescheduleMemInst(load_inst);
        load_inst->clearIssued();
        load_inst->effAddrValid(false);  // line 1361 — cleared
        ...
    }
    ```
  - gem5 spec §2.2.1 documents the full `effAddrValid` transition table (gem5 LSQ_Block_Spec.md lines 318-331):
    - `false → true`: translation completes (`lsq.cc:813`).
    - `true → false`: strictly-ordered reschedule (`lsq_unit.cc:1361`).
    - `true → false`: partial-forwarding stall (`lsq_unit.cc:1576`).
    - Initial: `false`.
    - Key invariant: *"`effAddrValid` is only meaningful for loads and stores that have completed address translation. Once set `true`, it remains `true` until the instruction is explicitly rescheduled."*
- **HW adaptation**: The CL design (retain `phys_addr`, gate re-issue via `stalled[i]`) is **functionally defensible** as a HW adaptation — the physical address is still valid, so re-translation is unnecessary on replay. This is arguably **more HW-friendly** than gem5's clear-on-reschedule (avoids a redundant DTLB access on replay). However, it is an **undocumented divergence** and conflicts with gem5's invariant that `effAddrValid=false` is the reschedule signal (downstream consumers — `executeLoad` violation check, `checkSnoop`, `checkViolations` — all skip entries with `effAddrValid=false`).
- **Decision**: **Purely internal to LSQ → propose fix (preferred: match gem5) OR document the divergence.**
- **Proposed spec change** (recommended — match gem5):
  - In §3.3 partial-forwarding stall branch (lines 273-276), add:
    ```
    state_lq[lq_idx].stalled = 1
    state_lq[lq_idx].stalling_store_seq = se.seqnum
    next_lq_eff_addr_valid[lq_idx] = 0      # match C++ lsq_unit.cc:1576 (staged)
    reschedule_to_iq(inst)
    ```
  - In §3.10 strictly-ordered load handling, add the same `eff_addr_valid=0` clear.
  - Add the `eff_addr_valid` transition table (mirror gem5 §2.2.1) to §2.1 immediately after the field definition. Specify downstream consumers that skip `eff_addr_valid=0` entries: violation CAM, snoop scan, forwarding CAM (for stores).

  Alternative (if the HW-preferred retain-phys_addr design is intentional): add a §3.3 note stating *"Divergence from gem5: this spec retains `eff_addr_valid=1` on partial-forwarding stall because `phys_addr` remains valid; replay re-issues the SQ CAM directly without re-translation. Downstream consumers must use `stalled[i]`, not `eff_addr_valid`, as the reschedule signal."* — this requires auditing every consumer that currently keys off `eff_addr_valid`.

---

### Issue 9 — (MINOR) Store-prefetch and zero-size store writeback skips absent; cache-maintenance writeback port behavior absent

- **Review claim**: CL §3.5/§3.10 — store-prefetch and zero-size store writeback skips absent (C++ `lsq_unit.cc:834-845`); cache-maintenance writeback port behavior absent (gem5 §2.11).
- **Validity**: **VALID (confirmed).** C++ evidence:
  - Zero-size store (`lsq_unit.cc:832-840`):
    ```cpp
    if (storeWBIt->size() == 0) {
        completeStore(storeWBIt++);   // advance storeWBIt, no D-Cache send
        continue;
    }
    ```
  - Data-prefetch store (`lsq_unit.cc:842-845`):
    ```cpp
    if (storeWBIt->instruction()->isDataPrefetch()) {
        storeWBIt++;                  // advance storeWBIt, no D-Cache send
        continue;
    }
    ```
  - Cache maintenance: see gem5 §2.11 — consumes a store port under TSO, holds off `storeInFlight`. The CL §3.3 only lists cache-maintenance as a forwarding-scan exclusion.
- **HW adaptation**: None — required for correctness (zero-size and data-prefetch stores must not consume a D-Cache port).
- **Decision**: **Purely internal to LSQ → propose spec additions.**
- **Proposed spec change** — in §3.5 `up_once_writeback_stores`, add the two skip cases at the top of the loop body (before the TSO/port checks), matching the C++ ordering (zero-size first, then data-prefetch, then the SC/release head check, then the normal send):
  ```
  se = state_sq[state_storeWBIt]
  if not se.canWB: continue
  # Zero-size store: complete immediately, no D-Cache send (C++ lsq_unit.cc:834-840)
  if se.size == 0:
      complete_store_immediately(se, success=1)   # pop and advance storeWBIt
      advance state_storeWBIt; state_storesToWB[tid] -= 1
      continue
  # Data-prefetch store: skip D-Cache send, just advance (C++ lsq_unit.cc:842-845)
  if se.is_data_prefetch:
      advance state_storeWBIt; state_storesToWB[tid] -= 1
      continue
  # ... existing TSO / SC / release / send logic ...
  ```
  Add a §3.5 note for cache-maintenance: *"Cache-maintenance stores consume a store port and set `storeInFlight` under TSO (gem5 §2.11). They are excluded from the forwarding CAM (§3.3) but follow the normal writeback send path."*

---

### Issue 10 — (MINOR) SQ-entry flags read by CAM not in entry table; `sqIt`/`lqIt` not in entry tables

- **Review claim**: §3.3/§3.5 read `se.is_atomic`, `se.is_sc`, `se.is_all_zeros`, `se.is_masked`, `se.strictly_ordered`, `se.cache_maintenance`, `se.is_release` combinationally, but §2.2 only lists `is_atomic`/`is_sc`/`is_all_zeros` as explicit fields — the rest must be decoded from `flags`. `sqIt`/`lqIt` not in §2.1/§2.2.
- **Validity**: **VALID (confirmed).** C++ evidence:
  - SQ entry explicit fields (`lsq_unit.hh:155-185` per gem5 spec §2.2.2): `_data[]`, `_canWB`, `_committed`, `_completed`, `_isAllZeros`. The other flags (`is_masked`, `strictly_ordered`, `cache_maintenance`, `is_release`, `is_data_prefetch`) are decoded from the `Request::Flags` field on the SQ entry's request, not stored as separate bits.
  - `sqIt`/`lqIt` live on the `DynInst` (not on the SQ entry directly) — `lsq_unit.cc:181` uses `request->instruction()->sqIt` to index back into the SQ. `storeWBIt` is on `LSQUnit` (`lsq_unit.hh:490`), not on the SQ entry.
- **HW adaptation**: For a CL/RTL implementation, decoded 1-bit flag outputs per SQ entry are required (the CAM comparators need them as per-entry 1-bit signals). This is a standard HDL pattern: store the compact `flags` field, decode it into per-entry 1-bit signals combinationally.
- **Decision**: **Purely internal to LSQ → propose spec clarification.**
- **Proposed spec change**:
  - In §2.2 SQ entry table, add a row documenting the decoded flag outputs:
    ```
    | flag_decode_out | 6 | Combinational decode of `flags` into per-entry 1-bit signals:
                          `is_masked`, `strictly_ordered`, `cache_maintenance`,
                          `is_release`, `is_data_prefetch`, `is_llsc`.
                          Read combinationally by the forwarding CAM (§2.4) and
                          the writeback path (§3.5). |
    ```
  - Add a §2.1/§2.2 note on `sqIt`/`lqIt`: *"`sqIt` (per LQ entry) and `lqIt` (per SQ entry) are iterator pointers into the sibling queue, set at dispatch: `load.sqIt = state_sq_tail[tid]` (youngest store at load dispatch), `store.lqIt = state_lq_tail[tid]` (youngest load at store dispatch). They are stored on the DynInst (matching C++ `DynInst::sqIt`/`lqIt`), not on the LQ/SQ SRAM entries themselves; the CL model may either store them as auxiliary per-entry fields or carry them on the DynInst handle."*

---

### Issue 11 — (MINOR) Pseudo-code writes `state_*` inside `@update_once` ("# staged" hint)

- **Review claim**: §3.4 (lines 356-382) mixes `next_sq_data[sq_idx] = data  # written @update_ff` (correct staged notation) with `state_storesToWB[tid] += 1  # staged` and `state_violation_valid[tid] = 1  # staged` (writes to `state_*` inside `@update_once`, which §2 intro forbids).
- **Validity**: **VALID (confirmed by spec inspection).** CL §2 intro (line 104): *"`@update_once` and CalleeIfcCL methods read them combinationally but never write them."* The §3.4 `# staged` comments are insufficient — they rely on the reader inferring that the write is buffered into a `next_*` shadow and committed by `@update_ff`.
- **HW adaptation**: None — this is a notation inconsistency, not a HW adaptation. The actual CL semantics (commit in `@update_ff`) are correct; only the notation is sloppy.
- **Decision**: **Purely internal to LSQ → propose notation fix.**
- **Proposed spec change** — replace all `state_*` writes inside `@update_once` blocks with explicit `next_*` names, and add a §2 intro convention:
  ```
  Convention: @update_once may write ONLY to `next_*` shadow variables. @update_ff
  copies all `next_*` shadows into `state_*` at the clock edge and clears the shadows.
  The `# staged` comment convention is deprecated.
  ```
  Example (§3.4 store execute):
  ```
  next_sq_data[sq_idx]               = data
  next_sq_eff_addr_valid[sq_idx]     = 1
  if state_sq[sq_idx].is_atomic or state_sq[sq_idx].is_sc:
      next_sq_canWB[sq_idx]          = 1
      next_storesToWB[tid]           = state_storesToWB[tid] + 1
  if violator is not None:
      next_violation_valid[tid]      = 1
      next_violator_store_seq[tid]   = inst.seqnum
      next_violator_load_seq[tid]    = violator.seqnum
  ```

---

### Issue 12 — (MINOR) `execute_resp` timing mismatch with IEW spec

- **Review claim**: CL IEW spec line 160 states loads respond "`DCACHE_HIT_CYCLES` after req". CL LSQ §4.1 gives forwarded-load latency as `DTLB_HIT_CYCLES + FORWARDING_LATENCY` and D-Cache-load as `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES`. The IEW summary omits the DTLB component entirely.
- **Validity**: **VALID (confirmed by spec inspection).** IEW §1.10 line 160: *"`lsq_execute_resp_valid` / `lsq_execute_result` / `lsq_execute_fault` | 1 / DataWidth / FaultWidth | Execute response (loads: `DCACHE_HIT_CYCLES` after req; stores/forwarding: same cycle)".* LSQ §4.1 correctly includes the DTLB component; IEW §1.10 omits it.
- **HW adaptation**: None — the LSQ spec is authoritative.
- **Decision**: **Cross-block (LSQ↔IEW), but trivially resolvable by reference.** Recommend the IEW spec be updated to reference LSQ §4.1 rather than restate the timing. Flag for main-agent awareness but not blocking arbitration — the LSQ spec is correct, and the IEW summary is a documentation cross-reference issue.
- **Proposed spec change** (IEW §1.10 line 160): replace the timing cell with:
  ```
  | `lsq_execute_resp_valid` / `lsq_execute_result` / `lsq_execute_fault` | 1 / DataWidth / FaultWidth | Execute response. **Timing classes:** forwarded load = `DTLB_HIT_CYCLES + FORWARDING_LATENCY`; D-cache load = `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` (hit) or variable (miss); store execute / predicated-false load = 0 cycles (combinational); AMO = combinational + async old-value response. See LSQ_Block_Spec §4.1 for the authoritative table. |
  ```

---

### Issue 13 — (MINOR) `bc_ldstq_count` missing from LSQ §1.4 status outputs

- **Review claim**: CL §1.4 omits `bc_ldstq_count` (Fetch SMT `LSQCount` policy input, gem5 §3.9).
- **Validity**: **VALID (confirmed by spec inspection).** The IEW spec §1.6 line 97 *does* list `bc_ldstq_count[MaxThreads]` as a backward-bus signal sourced by the LSQ (`Source: IEW (LSQ)`). The LSQ §1.4 status-outputs table (lines 60-68) does not include it. The signal exists in the system but is not documented at its source.
- **HW adaptation**: None — required for SMT Fetch `LSQCount` policy.
- **Decision**: **Purely internal to LSQ → propose addition.**
- **Proposed spec change** — add a row to §1.4 status outputs table:
  ```
  | `ldstq_count[tid]` | log2(LQSize+SQSize+1) | Total LSQ occupancy (LQ + SQ) for Fetch SMT `LSQCount` policy. Routed via the backward bus as `bc_ldstq_count[MaxThreads]` (see IEW §1.6). |
  ```

---

### Issue 14 — (MINOR) Reset table incomplete

- **Review claim**: §6.3 resets `valid`/`fsm`/`stalled`/pointers/counters but not `eff_addr_valid`, `phys_addr`, `possible_load_violation`, `resp_data`, `pending_resp`, SQ `canWB`/`committed`/`completed`/`data`.
- **Validity**: **VALID (confirmed by spec inspection).** §6.3 (lines 631-644) lists resets for pointers, counters, `valid`, `fsm`, `stalled`, `pending_*` buffers, and `reservation_valid`, but omits the per-entry fields listed above.
- **HW adaptation**: In HW, the `valid=0` reset on each entry makes most other fields don't-care (they will be overwritten on insert before being read). However, an explicit reset policy is needed for `canWB` (must be 0, otherwise a spurious store writeback could fire) and for `eff_addr_valid` (must be 0, otherwise the violation CAM would scan garbage addresses).
- **Decision**: **Purely internal to LSQ → propose completion.**
- **Proposed spec change** — add to §6.3:
  ```
  | `state_lq[*].eff_addr_valid` / `state_sq[*].eff_addr_valid` | 0 |
  | `state_lq[*].phys_addr` / `state_sq[*].phys_addr` | 0 (don't-care; valid=0 gates reads) |
  | `state_lq[*].possible_load_violation` | 0 |
  | `state_lq[*].resp_data` / `state_lq[*].pending_resp` | 0 (don't-care; valid=0 gates) |
  | `state_sq[*].canWB` | 0 (CRITICAL: prevents spurious writeback) |
  | `state_sq[*].committed` / `state_sq[*].completed` | 0 |
  | `state_sq[*].data` | don't-care (valid=0 gates) |
  | `state_ignored_responses` | 0 |
  ```
  Plus a general note: *"All non-listed entry fields are don't-care on reset because `valid=0` gates all reads."*

---

### Issue 15 — (MINOR) Pseudo-natural-language predicates undefined

- **Review claim**: §3.5 (lines 398, 409) `state_storeWBIt dereferenceable`, plus §3.3/§3.4 helpers `sq_range_youngest_to_oldest`, `lq_range_youngest`, `complete_store_immediately` are undefined pseudo-natural-language.
- **Validity**: **VALID (confirmed by spec inspection).** C++ evidence that the predicates are concrete:
  - `storeWBIt.dereferenceable()` is a real `CircularQueue::iterator` method (`lsq_unit.hh:368-372`, used in `willWB()`; `lsq_unit.cc:820` in the `writebackStores` loop guard). It checks that the iterator points to a valid (non-`end()`) element.
  - `storeWBIt = storeQueue.begin()` (`lsq_unit.cc:233`); `storeWBIt = storeQueue.end()` (`lsq_unit.cc:910`).
- **HW adaptation**: For a CL/RTL spec, "dereferenceable" must be expressed as a concrete index-validity condition over the circular-buffer indices.
- **Decision**: **Purely internal to LSQ → propose concrete definitions.**
- **Proposed spec change**:
  - Replace `state_storeWBIt dereferenceable` with: `state_storeWBIt != state_sq_tail[tid]` (i.e., the writeback iterator has not reached the tail — there is at least one valid entry to scan). This mirrors `storeWBIt != storeQueue.end()` semantically. Note: in gem5 C++, the SQ is a `CircularQueue` with head/tail semantics where `storeWBIt` is an iterator that may be `end()` when the queue is empty; in the CL model with explicit `state_sq_head`/`state_sq_tail`/`state_sq_count`, the equivalent is `state_sq_count[tid] > 0 AND state_storeWBIt != state_sq_tail[tid]`.
  - Replace `sq_range_youngest_to_oldest(lq_idx)` with explicit index arithmetic: iterate `sqi` from `(load.sqIt)` backward (decrement with `& (SQSize-1)` wraparound) until reaching `state_storeWBIt` (exclusive) or wrapping back to `load.sqIt` (full-circle termination).
  - Replace `lq_range_youngest(store.lqIt)` with: iterate `lqi` from `(store.lqIt)` forward (increment with `& (LQSize-1)` wraparound) until reaching `state_lq_tail[tid]` (exclusive).
  - Replace `complete_store_immediately(se, success=0)` with explicit steps: set `state_sq[sq_idx].completed = 1` (staged via `next_*`); if `success=0`, set the SC failure result on the inst; schedule a 1-cycle WritebackEvent (`curTick+1`) to deliver the failure `execute_resp`; advance `state_storeWBIt` and decrement `state_storesToWB` (both staged).

---

### Issue 16 — (NIT) Forwarding decision matrix appears twice

- **Review claim**: §3.3 Stage B flow (lines 262-292) and §3.3 table (lines 321-331) both contain the matrix; §3.6 then summarizes again.
- **Validity**: **VALID (confirmed by spec inspection).**
- **Decision**: **Purely internal to LSQ → propose consolidation.**
- **Proposed spec change**: keep only the table in §3.3 (lines 321-331) plus single-line invariants in §3.6. Replace the Stage B flow's inline matrix with a reference: *"`// Forwarding decision: see table below`"*. The Stage B flow then only describes the iteration order and the early-exit on first full match.

---

### Issue 17 — (NIT) `cache_unblocked` grouped under LSQ→IEW outputs but derived from D-Cache input

- **Review claim**: §1.4 lists `cache_unblocked` under LSQ→IEW/Commit outputs, but it is triggered by the D-Cache `cache_blocked` input (§1.5). Direction is correct but grouping could confuse.
- **Validity**: **VALID (confirmed by spec inspection).** §1.4 line 57: *"`cache_unblocked` | `()` | One-cycle pulse when D-Cache transitions blocked→unblocked."* §1.5 line 79: *"`cache_blocked` | 1 | D-Cache globally blocked (no new requests)"*.
- **Decision**: **Purely internal to LSQ → propose clarification.**
- **Proposed spec change** — add a footnote/note to §1.4 `cache_unblocked` row: *"Derived from the D-Cache `cache_blocked` input (§1.5): the LSQ detects the blocked→unblocked transition (using a `state_cacheBlocked_prev` shadow register) and pulses `cache_unblocked` for one cycle. The signal is sourced by the LSQ but triggered by an external D-Cache state change."*

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1: `lsq_store_violation` sticky (LSQ) vs one-shot (IEW)

- **LSQ view** (CL LSQ §1.4 line 54, §3.7 line 458, §5.3 line 583): `violation` is **sticky until `violation_ack`**. The signal is held asserted by the LSQ until IEW explicitly acknowledges it. `violation_ack` is referenced in the LSQ spec prose but is **NOT defined in any interface table** (not in §1.1 IEW→LSQ inputs, not in §1.4 LSQ→IEW outputs — it would be an IEW→LSQ input).
- **IEW view** (CL IEW §1.10 line 161, §4.8 line 590): `lsq_store_violation` / `lsq_store_violator_seqnum` are **one-shot** signals. §4.8 explicitly warns: *"Violator identity lost; violation silently dropped"* if IEW misses the cycle.
- **gem5 C++ behavior** (one-shot, atomic read+clear):
  - `LSQUnit::getMemDepViolator` (`lsq_unit.cc:415-423`):
    ```cpp
    DynInstPtr LSQUnit::getMemDepViolator() {
        DynInstPtr temp = memDepViolator;
        memDepViolator = NULL;          // atomic clear on read
        return temp;
    }
    ```
  - `LSQUnit::violation` (`lsq_unit.hh:287-294`):
    ```cpp
    /** Returns if there is a memory ordering violation. Value is reset upon
     *  call to getMemDepViolator(). */
    bool violation() const { return static_cast<bool>(memDepViolator); }
    ```
  - `LSQ::getMemDepViolator` (`lsq.cc:344-348`): delegates to the per-thread unit.
  - `IEW` consumption (`iew.cc:1318-1324`):
    ```cpp
    } else if (ldstQueue.violation(tid)) {
        assert(inst->isMemRef());
        // If there was an ordering violation, then get the DynInst that
        // caused the violation.  Note that this clears the violation signal.
        DynInstPtr violator;
        violator = ldstQueue.getMemDepViolator(tid);
    ```
    The comment *"Note that this clears the violation signal"* (`iew.cc:1322`) is the strongest evidence: in gem5 C++, the violation is **one-shot** — calling `getMemDepViolator()` atomically reads and clears.
  - No `violation_ack` handshake exists anywhere in the gem5 C++ source. There is no input port, no callback, and no method that performs an "ack without read" operation.
- **gem5 spec recommendation** (sticky+ack):
  - The gem5 LSQ spec §3.2 (signal `lsq_store_violation`, `block_spec_gem5/LSQ_Block_Spec.md` line 1860) explicitly states:
    > *"**Hardware alternative:** A hardware implementation may prefer a **sticky-bit** design where `lsq_store_violation` remains asserted until explicitly cleared by an acknowledgment signal (`lsq_store_violation_ack`) from IEW. This relaxes the timing constraint on the consumer but requires an additional handshake signal and a clear mechanism. The one-shot design matches gem5's `getMemDepViolator()` semantics (`lsq_unit.cc:416-423`) which atomically reads and clears `memDepViolator`.*
    >
    > ***Recommendation:** Use the sticky-bit design with `lsq_store_violation_ack` handshake. The one-shot design requires the consumer to capture the seqNum in the exact cycle the violation is detected, creating a tight timing constraint that is difficult to meet in hardware. The sticky-bit design relaxes this at the cost of one additional signal and a simple clear-flop per thread."*
  - So the review's claim that *"the gem5 spec recommends sticky-with-ack (§3.2)"* is **VALID** — the gem5 spec deliberately diverges from the gem5 C++ in favor of a HW-friendlier design, and explicitly recommends the sticky+ack model.
- **HW-friendliness analysis**:
  | Aspect | One-shot (gem5 C++) | Sticky+ack (gem5 spec rec) |
  |--------|---------------------|----------------------------|
  | Race between LSQ raise and IEW consume | **Fragile**: IEW must consume in the exact cycle the violation is raised. If IEW's `@update_once` is scheduled in a different tick (CRITICAL CL RULE #2: `@update_ff` ordering across components is UNDEFINED, and `@update_once` scheduling can also vary), the signal is lost. | **Robust**: LSQ holds the violation until acked; IEW can consume in any subsequent cycle. |
  | Cost | 0 extra signals; 1 flop (`memDepViolator` pointer) cleared on read. | +1 input signal (`violation_ack`); +1 clear-flop per thread; LSQ must hold `violation_valid`, `violator_store_seq`, `violator_load_seq` until ack. |
  | Failure mode if missed | In gem5 C++, `checkViolations` (`lsq_unit.cc:525-599`) sets `memDepViolator` AND returns a `M5PanicFault` that drives the squash path in the *same* call — so the pipeline squash itself is not lost if `getMemDepViolator` is missed (the fault has already propagated via `iew.cc:1334-1337` `squashDueToMemOrder`). What IS lost is the StoreSet *training* data ({store_pc, load_pc, store_seq, load_seq}) — `instQueue.violation(inst, violator)` (`iew.cc:1334`) requires the violator pointer from `getMemDepViolator()`. The IEW spec §4.8 warning ("Violator identity lost; violation silently dropped") is therefore about the StoreSet training data, not the squash itself. The performance impact is recurrence of the same violation pattern until re-trained. | No failure mode — training data held until ack. |
  | CL/RTL translation | Tricky: requires the consumer's `@update_once` to be guaranteed to run in the same sim_tick as the producer's `@update_once`. PyMTL3 does not guarantee this across siblings. | Clean: producer raises a sticky flag in `@update_ff`; consumer reads + acks in `@update_once`; ack is buffered into `pending_*` and clears the sticky flag in the next `@update_ff`. |
- **Recommendation**: **Adopt sticky+ack** (matching the gem5 spec recommendation and the LSQ CL spec's existing prose). Rationale:
  1. The gem5 spec §3.2 *explicitly recommends* this for HW implementations.
  2. The CL/RTL translation is dramatically cleaner — sticky+ack maps naturally onto the 5-layer pattern (LSQ `@update_ff` sets sticky; IEW `@update_once` reads + sends ack; LSQ `@update_ff` clears on ack).
  3. The CL LSQ spec already references `violation_ack` in its prose (§1.4 line 54, §5.3 line 583) — adopting sticky+ack makes the spec internally consistent.
  4. The cost is trivial: 1 extra input signal + 1 clear-flop per thread.
  5. The CL IEW spec's one-shot characterization (§1.10 line 161, §4.8 line 590) appears to be a direct transcription of the gem5 C++ behavior without considering the gem5 spec's HW recommendation — it should be updated to match.

  **Required interface changes** (if sticky+ack is adopted):
  - **IEW → LSQ input** (add to CL LSQ §1.3 or a new §1.3a "IEW → LSQ Control Inputs"):
    ```
    | `violation_ack` | `(tid)` | CalleeIfcCL | always | `pending_violation_ack[tid]` | `@update_ff`: clears `state_violation_valid[tid]`, `state_violator_store_seq[tid]`, `state_violator_load_seq[tid]` |
    ```
  - **LSQ → IEW output** (update CL LSQ §1.4 `violation` row): change "sticky until `violation_ack`" to a precise spec: *"`violation` is asserted in cycle N (detection) and held asserted until `violation_ack(tid)` is received. The {store_seqnum, load_seqnum} payload is held stable during the same interval. IEW may assert `violation_ack` any cycle after consuming the payload."*
  - **IEW spec updates** (CL IEW §1.10 line 161, §4.8 line 590): change "one-shot" to "sticky until `violation_ack`"; remove the "violator identity lost; violation silently dropped" warning (it no longer applies); add `violation_ack` to the IEW → LSQ interface table; update §3.6 `squashDueToMemOrder` flow to assert `violation_ack` after reading the violator.
  - **Edge case to specify**: if a *second* violation is detected on the same thread before `violation_ack` is received for the first, the LSQ must either (a) drop the second violation (oldest-store-wins, matching gem5 C++ `lsq_unit.cc:580-581` `if (memDepViolator && ld_inst->seqNum > memDepViolator->seqNum) break;`), or (b) overwrite with the older violator if the new one is older. Recommend (a) — keep the existing oldest-store-wins arbitration and document that the LSQ does not queue multiple violations per thread.

- **Flag for main-agent arbitration**: This conflict touches both the LSQ and IEW CL specs and requires coordinated interface changes. The recommendation above is the LSQ-side position; the IEW-side spec owner must confirm the IEW `@update_once` consumer flow and the `violation_ack` insertion point. The main agent should arbitrate and either (a) accept the sticky+ack recommendation and dispatch spec edits to both LSQ and IEW, or (b) override with the one-shot model and dispatch edits to the LSQ spec to remove `violation_ack` references and align with IEW.

---

## Summary Table

| Issue | Validity | Action | Owner |
|-------|----------|--------|-------|
| 1 (Blocker) — `commit_stores` advances `state_storeWBIt` | VALID (`lsq_unit.cc:776-799` does not touch `storeWBIt`; advances only at `1096, 908, 838, 843, 925`) | Fix: separate commit-walk iterator; leave `state_storeWBIt` untouched | LSQ spec (internal) |
| 2 (Major) — `@update_ff` makes CallerIfcCL calls; CalleeIfcCL makes CallerIfcCL calls | VALID (violates CRITICAL CL RULES #3, #4) | Fix: split into Layer 1 (buffer) / Layer 5 (state commit) / Layer 2-4 (CallerIfcCL calls) | LSQ spec (internal) |
| 3 (Major, CROSS-BLOCK) — `lsq_store_violation` sticky vs one-shot | VALID (gem5 C++ one-shot `lsq_unit.cc:415-423`, `iew.cc:1318-1324`; gem5 spec §3.2 recommends sticky+ack) | **FLAG FOR ARBITRATION**: recommend sticky+ack per gem5 spec rec; requires `violation_ack` IEW→LSQ input + IEW spec updates | Main-agent arbitration (LSQ + IEW) |
| 4 (Major) — Blocked-store retry path not described | VALID (`lsq_unit.cc:802-809`, `814-817`) | Add `writeback_blocked_store` flow at top of `up_once_writeback_stores` | LSQ spec (internal) |
| 5 (Major) — No discarded-response path for squashed loads | VALID (`lsq_unit.cc:1105-1108` `++stats.ignoredResponses; return;`) | Add miss branch to `lookup_lq_by_seq`; add `state_ignored_responses` counter | LSQ spec (internal) |
| 6 (Major) — Split/unaligned, HTM, TLBI, local-access, Result/Zombie queues absent | VALID (C++ evidence per feature above) | Add §1.8 "Out of Scope for the CL Baseline Model" table | LSQ spec (internal) |
| 7 (Major) — `pending_exec_load`/`pending_exec_store` single-entry vs `LoadPorts`/`StorePorts ≥ 2` | VALID (spec inspection: §2.6 scalars vs §7 `LoadPorts=2`) | Per-port arrays `pending_exec_load[LoadPorts]` / `pending_exec_store[StorePorts]` + port arbitration | LSQ spec (internal) |
| 8 (Minor) — `eff_addr_valid` not cleared on partial-forwarding stall | VALID (`lsq_unit.cc:1576`, `1361`; gem5 spec §2.2.1 transition table) | Match gem5: clear on reschedule; add `eff_addr_valid` transition table to §2.1 (or document divergence if HW-preferred retain design is intentional) | LSQ spec (internal) |
| 9 (Minor) — Store-prefetch / zero-size / cache-maintenance writeback skips absent | VALID (`lsq_unit.cc:834-840`, `842-845`; gem5 §2.11) | Add zero-size + data-prefetch skip cases to §3.5; add cache-maintenance port-consume note | LSQ spec (internal) |
| 10 (Minor) — SQ-entry CAM flags not in entry table; `sqIt`/`lqIt` not listed | VALID (`lsq_unit.hh:155-185`; `sqIt`/`lqIt` on DynInst) | Add `flag_decode_out` row to §2.2; document `sqIt`/`lqIt` storage and dispatch-time init | LSQ spec (internal) |
| 11 (Minor) — Pseudo-code writes `state_*` inside `@update_once` ("# staged") | VALID (spec inspection; violates §2 intro) | Replace with explicit `next_*` names; add convention to §2 intro | LSQ spec (internal) |
| 12 (Minor) — `execute_resp` timing mismatch with IEW §1.10 | VALID (IEW §1.10 line 160 omits DTLB component) | Update IEW §1.10 to reference LSQ §4.1 authoritative timing table | IEW spec (cross-reference; trivial, no arbitration needed) |
| 13 (Minor) — `bc_ldstq_count` missing from LSQ §1.4 | VALID (IEW §1.6 line 97 lists it as LSQ-sourced; LSQ §1.4 omits) | Add `ldstq_count[tid]` row to LSQ §1.4 | LSQ spec (internal) |
| 14 (Minor) — Reset table incomplete | VALID (spec inspection) | Add explicit resets for `eff_addr_valid`, `canWB`, etc.; add "don't-care when valid=0" note | LSQ spec (internal) |
| 15 (Minor) — Pseudo-natural-language predicates undefined | VALID (`storeWBIt.dereferenceable()` is real C++ `lsq_unit.hh:368`; spec uses pseudo-natural-language) | Replace with concrete index arithmetic: `state_storeWBIt != state_sq_tail[tid]`, explicit wraparound iteration | LSQ spec (internal) |
| 16 (Nit) — Forwarding decision matrix appears twice | VALID (spec inspection) | Keep only the §3.3 table + single-line invariants in §3.6 | LSQ spec (internal) |
| 17 (Nit) — `cache_unblocked` grouping confusing | VALID (spec inspection) | Add note: derived from D-Cache `cache_blocked` input via `state_cacheBlocked_prev` shadow | LSQ spec (internal) |

**Aggregate verdict**: **NEEDS REVISION.** All 17 review findings are confirmed valid against the gem5 C++ source and the gem5 spec. The Blocker (Issue 1) and Major Issue 2 must be fixed before implementation. Issue 3 is a cross-block conflict requiring main-agent arbitration; the LSQ-side position is to adopt sticky+ack per the gem5 spec's explicit HW recommendation. The remaining 14 issues are cleanly resolvable within the LSQ spec (or, for Issue 12, via a trivial IEW cross-reference update).
