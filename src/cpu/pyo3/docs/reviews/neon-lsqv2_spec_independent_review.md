# Independent Architectural & Specification Review: LSQ v2 (with Commit / ROB / IQ Boundary Audit)

**Date:** 2026-11-24
**Scope:** Complete LSQ v2 specification corpus (**all 15 of 15 LSQ v2 files** — 5,293 lines, 453,431 words, ~3.0 MB) **plus 3 core external neighbor specifications** (`Commit_Block_Spec.md`, `ROB_Block_Spec.md`, `IQ_Block_Spec.md`) — **18 specification files audited in full**.
**Remaining External Boundary:** Only 4 of the 7 parked external neighbor dependencies in `Block_Spec` §9 (`DTLBProbeCL`, `Dispatch`, `ReadOperand`, `WriteBack`) remain outside the audited corpus.

## Executive Verdict

The LSQ v2 architecture is **ambitious and unusually thorough in its cycle-level (CL) edge-case reasoning**, especially around RVV cflow coalescing, credit conservation, mark-and-drain squash, head-early store drain (`VSQ` §3.2 #1b), streaming STA coalescing (`StoreUnit` W4-F16(a)), and out-of-order first-fault (`vleff`) semantics. Auditing all 15 LSQ v2 specs alongside `Commit`, `ROB`, and `IQ` leads to **three clear conclusions**:

| Review Dimension | Verdict | Primary Drivers |
|---|---|---|
| **Consistency, Clarity, Self-Containment & Coherence** | **Needs Major Cleanup (Not Implementation-Ready as Prose)** | **14 live contradictions (`C1–C14`)** across the 18 files — 11 inside LSQ v2 plus 3 direct cross-boundary mismatches with `Commit` and `IQ` (`non_spec_release` live in `Commit` §3.5 vs. retired in `VSQ` §8 `g-11`; `parent.trap_release` in `Commit` §3.6 vs. absent in LSQ v2; `W1`/`W33` unimplemented/absent in `IQ`); severe prose bloat across the 15 LSQ v2 specs (**453k words, 793 strikethrough spans, 407 inline amendment tags, single lines up to 11,889 characters**). |
| **Functional Correctness** | **Contains 3 Proven Single-Thread Deadlocks/Architectural Bugs, 1 SMT Deadlock, & 2 Confirmed Cross-Boundary Resource Leaks** | (1) **Hard deadlock at `MaxThreads=1`** in the LRQ-full squash-breaker (`0 < free_count < k` on vector loads); (2) **Self-contradictory "vacuous retreat"** in `PSQ` §3.1 breaking `L4(iii)` liveness; (3) **100% proven NC SC deadlock** across `Commit`/`ROB`/`VSQ`/`PSQ`/`StoreUnit` (plus recycled-PRF corruption if ROB commits early); (4) **SMT cross-thread LRQ starvation/deadlock**; (5) RAW same-pass bypass ordering & P0/P1 timing bug; (6) `StoreUnit` §3.2 #4 Q-17 vs. `§14 G-1(ii)` faulting-store contradiction; (7) **`U-012` permanent VRF register leak** (`ROB` lacks truncation metadata and Phase-3 walk skips the committing head); (8) **Permanent MergeBuffer `fs_idx` leak** on trapping/interrupted vector loads (`Commit` §3.6/§3.11 retires head outside §3.4 and before `ROB` §3.6 walk); (9) `PT01` reset premise breach, `g-21` TLBI `retire_ready` leak, `VLQ` `amo_hold` stall, and `IQ` §5.8 SC STA dealloc-at-issue hazard. |
| **Hardware Implementation Friendliness** | **CL-Friendly, RTL-Hostile in Several Key Structures** | 7 single-cycle combinational prefix folds over 128-entry VSQ + 64-entry single-cycle replay search + 120-entry 3-class VLQ dequeue scan; 4-wide parallel RAW CAM + 4-port RAR CAM + P0 combinational bypass; 7 dedicated non-arbitrated DTLB ports; masked byte-enable partial writes into both VRF (`+3` ports) and scalar PRF (`+3` ports); 128-entry NSQ holding "full Instruction object references"; `StoreUnit` routing-time `link_head` → tail chain walk; 1-port D-Cache drain bottleneck; plus neighbor bottlenecks (`MemIQ = 12` severely undersized under U-167 per-uop vector dispatch, and `IQ` §4.1's ~31 KB `producer_seqnums` diagnostic array). |

## 1. Specification Consistency, Clarity, Self-Containment & Coherence

### 1.1 Readability and Document Bloat Metrics (15 LSQ v2 Files)

The LSQ v2 specification set has evolved through dozens of review rounds (`ADR 0043`, `ADR 0058`, `U-*`, `Q-*`, `G-*`, `W2-*`, `W4-*`) by appending inline amendments and leaving superseded rulings struck through in place. Across all 15 LSQ v2 files, the corpus reads like a **git blame log merged with a legal brief** rather than an actionable engineering specification.

| File | Lines | Words | Strikethrough Spans | Struck Words (%) | Inline Amendment Tags | Max Single-Line Chars |
|---|---:|---:|---:|---:|---:|---:|
| `LSQv2_Block_Spec.md` | 966 | 75,884 | 155 | 2,020 (2.7%) | 41 | 6,457 |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | 514 | 58,376 | 104 | 1,214 (2.1%) | 83 | **11,889** |
| `LSQv2_LSQParentCL_SubBlock_Spec.md` | 387 | 44,120 | 134 | 1,089 (2.5%) | 53 | **10,208** |
| `LSQv2_LoadUnit_SubBlock_Spec.md` | 354 | 33,993 | 36 | 585 (1.7%) | 9 | 7,508 |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | 394 | 33,271 | 95 | 848 (2.5%) | 43 | 6,476 |
| `LSQv2_StoreUnit_SubBlock_Spec.md` | 373 | 32,294 | 71 | 1,211 (3.7%) | 49 | 5,281 |
| `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | 326 | 32,156 | 25 | 572 (1.8%) | 13 | **10,477** |
| `LSQv2_MergeBuffer_SubBlock_Spec.md` | 302 | 31,906 | 56 | 1,676 (5.3%) | 15 | 8,319 |
| `LSQv2_StoreSetCL_SubBlock_Spec.md` | 277 | 22,293 | 11 | 67 (0.3%) | 46 | 4,298 |
| `LSQv2_VectorLSQ_SubBlock_Spec.md` | 280 | 20,496 | 14 | 84 (0.4%) | 9 | 4,307 |
| `LSQv2_TestbenchInjection_Spec.md` | 229 | 18,712 | 21 | 272 (1.5%) | 21 | 8,547 |
| `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | 248 | 17,121 | 15 | 471 (2.8%) | 8 | 4,085 |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | 228 | 13,350 | 30 | 547 (4.1%) | 0 | 4,577 |
| `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | 219 | 12,061 | 10 | 454 (3.8%) | 10 | 4,985 |
| `LSQv2_LQSupport_SubBlock_Spec.md` | 196 | 7,398 | 16 | 455 (6.2%) | 7 | 2,900 |
| **Total (All 15 LSQ v2 files)** | **5,293** | **453,431** | **793** | **11,565 (2.6%)** | **407** | **11,889** |

*(Note: `IQ_Block_Spec.md` was rebuilt on 2026-10-30 by moving superseded mechanisms into Appendix A and stating only the live design in the body—a clean refactoring pattern that LSQ v2 should adopt.)*

### 1.2 Verified Internal & Cross-Boundary Contradictions (`C1–C14`)

An audit across all 15 LSQ v2 files plus `Commit`, `ROB`, and `IQ` (strictly excluding struck-through `~~...~~` text) uncovered **14 concrete live inconsistencies**:

| # | Defect | Exact Locations | Contradiction / Impact |
|---|---|---|---|
| **C1** | **Surviving `POST-TAKE` NSQ admission rule & test** | `LSQParentCL` L52, L338 (`test_nsq_park_promote.py`), L351 & `VectorLSQ` §3.1 #2 vs. `LSQParentCL` §3.6 rule 0 & `Block_Spec` §0 | U-002 (2026-11-18) struck the ADR §20 G-28 post-take head-priority rule in favor of strict `own-head-empty` wait-behind convoying, yet four live sites still specify and test the struck behavior. |
| **C2** | **`NSQSize` formula contradiction** | `LSQParentCL` L351, L361, L385 & `VSQ` §7 L366 (`g-3` row) vs. `LSQParentCL` §3.6 rule 4 & `Block_Spec` §2.2 | Under the 2026-11-24 static-partitioning restatement, `NSQSize = VSQSize` (total). Four live locations still state `NSQSize = MaxThreads × VSQSize`, over-sizing NSQ by `MaxThreads×` under SMT. |
| **C3** | **W-row census drift (57 vs. 58 rows)** | `Block_Spec` L34 & L706 vs. `LSQParentCL` L63, L124, L347, L351 | `Block_Spec` §0 and §7 (Gate 2) claim `rows=57 ok=57` (`W1a–W1g, W2–W45` minus `W30`). `LSQParentCL` added `W46` (`fault_state_free`) on 2026-11-23, raising the census to **58 rows**; Gate 2 has not been re-baselined. |
| **C4** | **Verbatim duplicated prose in two specs** | `LoadUnit` §3.2 L160–L161 & `VLQ` §2 L71 (`entries[i].allocated` row) | `LoadUnit` repeats item `6. IO/device diversion` twice verbatim. `VLQ` L71 repeats the bold `Window invariant` sentence twice consecutively. |
| **C5** | **Zombie `PSQ/ORB` normative references** | `LSQParentCL` L43 (`reader_guard`), L351 (`W4a PSQ/ORB`) | ADR 0058 (2026-11-01) deleted the ORB array and `reader_guard` in full, yet live table rows in `LSQParentCL` still reference them. |
| **C6** | **`PSQ` §3.1 "vacuous retreat" contradicts `PSQ` §3.6 `L4(iii)`** | `PSQ` §3.1 L209 vs. `PSQ` §3.6 L303 | L209 leaves granted entries beyond `W` untouched when `W == psq_cmt_ptr`, breaking `L4(iii)`'s window-cancel liveness premise (**Functional Finding F2**). |
| **C7** | **Four conflicting `enq_alloc` carve counts & stale `reserve_credits` pair cap in `VSQ`** | `VSQ` §0 L9 (**16**), §2 L117 (**14**), §3.1 #2 L124 (**19**), §7 `§20 G-23` L337 (**13**); `VSQ` §2 L96 (`≤ 2` pairs) vs. §1.1/§5/§7 (`≤ StoreInsertPorts` = 4) | Four sections of `VSQ` disagree on how many fields `enq_alloc` writes/clears, and `VSQ` §2 L96 hardcodes `reserve_credits` to `≤ 2` pairs instead of 4. |
| **C8** | **Intra-paragraph faulting-store retire/drain contradiction in `StoreUnit`** | `StoreUnit` §3.2 #4 L163 (Q-17 vs. `§14 G-1(ii)`) | One sentence states a faulting store never commits/drains (Q-17); two sentences later the same paragraph says it retires and drains as a no-op pop (`§14 G-1(ii)`), including C-8 NC/MMIO atomics (**Functional Finding F6**). |
| **C9** | **Stale per-instruction IQ-entry lifetime text** | `StoreUnit` L22, L60, L283, L310 & `VectorLSQ` L273, L280 vs. `VectorLSQ` §0/§2/§3.2 #4 & `IQ` §3.1/§4.1 (U-167) | Confirmed against `IQ_Block_Spec` U-167 (2026-11-22): IQ entries are strictly per-uop, yet six live passages in `StoreUnit` and `VectorLSQ` still describe *"dispatch → last-uop-accept"* and `uop_idx == uopNum − 1` lifetime. |
| **C10** | **Opposite cross-line scalar store drain order in `TestbenchInjection`** | `TestbenchInjection` §6 L196 (`test_responder_memtype.py`) vs. §0 L28 & §4 #7 L169 | `test_responder_memtype.py` asserts **"low line first"**, directly contradicting §0 L28 and §4 #7 L169 (**"high line first"** under Q-11 prepend). |
| **C11** | **Incorrect vector decoder contract & stale stub signature in `TestbenchInjection`** | `TestbenchInjection` §0 L33 & §6 (`test_vec_uop_stub.py`) vs. `Block_Spec` §3.5(a) & `W2-F15` | §0 L33 writes `LMUL × (nf+1) ≤ 8` instead of `W2-F15`'s `(nf+1) × max(1, LMUL×EEW/SEW) ≤ 8`, and `test_vec_uop_stub.py` omits `ordered, idx_eew` from `execute_vec_store`. |
| **C12** | **Cross-boundary SC `canWB` / `non_spec_release` contradiction (`Commit` vs. `VSQ`/`LSQParentCL`)** | `Commit_Block_Spec` §3.5 vs. `VSQ` §8 L362/L379 & `LSQParentCL` L362 (`g-11`) | `Commit` §3.5 normatively states *"The SC's SQ `canWB` is RELEASE-ONLY — set by `nonSpecInstReady`→`non_spec_release`, never by `commit_stores`"*. `VSQ` §8 and `LSQParentCL` L362 explicitly **FULLY RETIRED** `non_spec_release` / `sc_released` under ADR §17 (`g-11`). Directly causes the **F3 NC SC deadlock**. |
| **C13** | **Cross-boundary `P5` `parent.trap_release` contradiction (`Commit` vs. LSQ v2)** | `Commit_Block_Spec` §3.6 (`P5 amendment 2026-11-19`) vs. `LSQParentCL` W1–W46 & `Commit` §3.7 (U-001) | `Commit` §3.6 mandates releasing a faulting head's LSQ entries via `parent.trap_release(tid, rob_idx)` riding v1's `pending_squash_entries`. **No `trap_release` wire exists in LSQ v2**, which releases the head via `squash_vsq_snap`/`squash_lq_snap` (`post_commit_*_snap` with `include=True`). |
| **C14** | **Unimplemented/missing LSQ v2 seams in `IQ_Block_Spec`** | `IQ_Block_Spec` §3.8, §3.9, §9 vs. `Block_Spec` §9 & `LSQParentCL` W1, W33 | (a) `IQ` §3.9/§9 confirm `iq_dispatch_echo` (W1) and `VectorLsIqSize` are unimplemented with **no numeric default**; (b) `IQ_Block_Spec` has **zero mention** of `W33` `replay_notify(tid, vsq_id, instruction_ref)` required by `PSQ`/`NSQ`; (c) `IQ` §3.8 still references dead `bc_serialize_after_active` (replaced by `bc_serialize_after_squash` in `Commit` §1.6). |

### 1.3 Self-Containment Audit

With all 15 LSQ v2 specs plus `Commit`, `ROB`, and `IQ` audited, the core control-plane boundary is now fully verified. Remaining external gaps in `Block_Spec` §9 are:
1. **4 unaudited external neighbor specs:** `DTLBProbeCL` (E2 addendum), `Dispatch` (deferred insertion), `ReadOperand` (`§20 G-7` operand delivery), and `WriteBack` (`isSquashed` + signal-only `create_vec_load`).
2. **3 audited-but-open neighbor items:** `IQ` W1 dispatch echo + `VectorLsIqSize` (`OPEN in CL`), `IQ` W33 `replay_notify` mirror (absent from `IQ_Block_Spec`), and `Commit` G-49 trap-entry dest commit / interrupted-head dest accounting (`OPEN in CL`, `Commit` §3.6 & §3.11).
3. **3 open assumptions** (`Block_Spec` §9 L940): the 6 frontier samplers (`TestbenchInjection`), unvalued `L1_HIT_LAT`/`L2_HIT_LAT`, and the assumed `1/cycle` LRQ re-issue rate.

## 2. Independent Functional Correctness & Proof Audit

We independently tested the four "discharged" proofs (`PT01`, `Post-ORB Liveness`, `g-21 Frontier Monotonicity`, `PT14`) and the `Commit`/`ROB`/`IQ` boundary contracts. We found **3 critical single-thread deadlocks/architectural bugs, 1 SMT deadlock, 4 high-severity bugs/leaks, and 4 medium-severity defects (`F1–F12`)**.

### F1 [CRITICAL — Deadlock at `MaxThreads = 1`]: LRQ-Full Squash-Breaker Fails on Vector Loads (`0 < free_count < k`)

- **Locations:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.1 (L45), §3.8 (L212), §3.9 (L218).
- **Mechanism:** Load cflow generation (`generation_alloc`, W6a) is atomic per cycle and stalls whenever `free_count < k` (`k ≤ MaxFlowNum` = 16 at VLEN=128, 32 at VLEN=256, 64 at VLEN=512). The §3.9 squash-breaker triggers **only** when `(i) free_count == 0`.
- **Failure Scenario (`MaxThreads = 1`):** If the ROB head is a vector load needing `k = 16` cflows while younger speculative waiters (`C_SO`, `C_ST`, IO/device) occupy `LRQSize − 1` entries (`free_count = 1`), the head stalls forever on `generation_hold` (`1 < 16`), younger waiters wait forever for the ROB head, and §3.9 **never fires** because `free_count != 0`.
- **Fix:** Change §3.9 condition `(i)` from `free_count == 0` to **`generation_held` (`free_count < k_req` for a thread whose ROB head—or oldest ungenerated load—is blocked at `generation_alloc`)**, firing repeatedly until `free_count >= k_req`.

### F2 [CRITICAL — Deadlock / Proof Breach at `MaxThreads = 1`]: `PSQ` §3.1 "Vacuous Retreat" Breaks Post-ORB Liveness (`L4(iii)`)

- **Locations:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.1 (L209) vs. §3.6 `L4(iii)` (L303); cross-checked against `VSQ` §3.2 #1b and `Commit_Block_Spec` §3.2 (U-066).
- **Mechanism:** `PSQ` §3.6 `L4(iii)` relies on `Q-31(b)` window cancel when waiting store `W`'s search finds no victim (because younger **complete** runs are ineligible). Yet `PSQ` §3.1 L209 declares that when `W` sits at `psq_cmt_ptr`, *"the retreat is vacuous... A vacuous retreat cancels W only... so the granted entries beyond W keep their grants."* `VSQ` §3.2 #1b's head grant only grants *older* finished uops below `W`, and `Commit` §3.2's U-066 commit gate freezes all commits while `psq_cmt_ptr` lags—leaving zero escape hatch.
- **Failure Scenario (`MaxThreads = 1`):** `W` sits at `psq_cmt_ptr`; younger complete store runs `S1, S2, ...` fill the remaining PSQ slots. `W` hits PSQ-full, finds no victim, performs a "vacuous retreat" leaving `S1, S2, ...` granted, and **deadlocks permanently**.
- **Fix:** Rewrite `PSQ` §3.1 L209 so retreat cancels `(W, old_psq_resv_ptr]` whenever `old_psq_resv_ptr > W`, regardless of whether `W == psq_cmt_ptr`. A retreat is vacuous **only** when `old_psq_resv_ptr == W`.

### F3 [CRITICAL — 100% Proven Deadlock & Recycled-PRF Corruption at `MaxThreads = 1`]: NC SC Post-Commit `nc_sc_verdict` Paradox

- **Locations:** `StoreUnit` §3.4 #2 (L191), `PSQ` §3.5 (L289), `VSQ` §8 (L362/L379 `g-11`), `Commit_Block_Spec` §3.5, `ROB_Block_Spec` §3.1/§3.3.
- **Proven Cross-Boundary Deadlock:**
  1. `ROB_Block_Spec` §3.1/§3.3 inserts an NC SC with `can_commit = 0`; `can_commit` only sets when `wb_rob_update_set_completed = 1` arrives (via `lsq_execute_resp`).
  2. `StoreUnit` §3.4 #2 L191 fires `set_executed` on the **VSQ** entry at ROB head *without* firing `lsq_execute_resp(rd = 0|1)`, holding `lsq_execute_resp` until `nc_sc_verdict` returns from the bus.
  3. `Commit_Block_Spec` §3.5 assumes SC `canWB` is set pre-commit via `nonSpecInstReady` → `non_spec_release`, **but `VSQ` §8 (`g-11`) and `LSQParentCL` L362 fully retired `non_spec_release`!** In LSQ v2, `canWB` is set only by `commit_stores` (after ROB commit).
  4. **Circular deadlock:** ROB `can_commit` waits for `lsq_execute_resp` → `StoreUnit` waits for `nc_sc_verdict` → `PSQ` drain waits for `canWB` → `VSQ` waits for `commit_stores` → `Commit` waits for ROB `can_commit`.
- **Second Horn (If ROB Commits Early):** Even if ROB bypassed `can_commit` to retire the NC SC before `nc_sc_verdict`, an interrupt between commit and `nc_sc_verdict` sees an unwritten `rd` (breaking precise state), AND a younger instruction overwriting the same architectural `rd` can commit and **free/recycle `dest_phys_reg`** while the bus `Comp` is in flight—causing `nc_sc_verdict` to **silently corrupt a recycled physical register**.
- **Fix:** Restore a **pre-commit head-early `canWB` grant** for NC SC when `sc_verdict_pending` passes its ROB-head gate (`!iew_has_stores_to_wb`), keeping ROB `can_commit = 0` until `nc_sc_verdict` returns and fires `lsq_execute_resp(rd = 0|1)` + `fu_real_complete` + `sb_setReg` → WriteBack → ROB `can_commit = 1` → normal ROB commit.

### F4 [CRITICAL — SMT Deadlock / Starvation (`MaxThreads > 1`)]: LRQ §3.9 "Own-Thread Victim Only" Cannot Clear Foreign-Thread Occupancy

- **Locations:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.8 (L212), §3.9 (L218).
- **Mechanism:** LRQ is a single shared pool (`LRQSize = 120`, no per-thread floor), yet §3.9 forbids victimizing a foreign thread's load. If Thread 1's speculative waiters fill all 120 slots while Thread 1's ROB head is a non-load (e.g., a store blocked on PSQ), Thread 0's ROB-head load stalls with 0 own-thread victims—causing permanent starvation or cross-thread deadlock.
- **Fix:** Statically partition LRQ per enabled thread (matching VLQ/VSQ/ROB `Partitioned`), reserve a `MaxFlowNum` per-thread floor, or allow §3.9 to victimize a foreign thread's youngest non-head waiter when the stalled thread owns 0 LRQ entries.

### F5 [HIGH — Timing Contradiction & Spurious MDP Training]: `LoadQueueRAW` Same-Pass Bypass Ordering and P0/P1 Split

- **Locations:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md` §3.3 (L119), §4 (L142, L144).
- **Two Concrete Bugs:**
  1. **P0/P1 timing contradiction:** With `num_w_delay = 2`, a load registering at `N` is not in `cam[i]` until `N+2`. A same-cycle store at `N` cannot merely latch `need_check` in P0 and read `cam[i]` in P1 (`N+1`); it must perform full key + 64-bit byte-mask comparison combinationally in P0 and latch a pre-matched hit.
  2. **Step-2-before-step-3 ordering:** P0 runs at step 2 *before* `register` at step 3, so P0 has no `alloc_id` and ignores RAW-full NACKs and s3 D-Cache-miss `revoke`s—causing spurious RAW nukes and false StoreSet training.
- **Fix:** Run `register` before P0, bind the pre-matched bypass hit to `alloc_id` so P1 re-checks `allocated[alloc_id]` against s3 `revoke` (or reduce `num_w_delay` to 1).

### F6 [HIGH — Contradictory Faulting-Store Retire/Drain Semantics]: `StoreUnit` §3.2 #4 Q-17 vs. `§14 G-1(ii)`

- **Locations:** `LSQv2_StoreUnit_SubBlock_Spec.md` §3.2 #4 (L163) vs. `PSQ` §3.4/§3.5.
- **Analysis:** `StoreUnit` §3.2 #4 simultaneously mandates Q-17 (faulting store never commits, `canWB` never set, freed by trap squash) and `§14 G-1(ii)` (faulting store retires and drains as a no-op pop, including C-8 NC/MMIO atomics).
- **Fix:** Cleanly separate trapping faulting stores (Q-17: never commit, freed on trap squash) from non-trapping no-op pops (failed cacheable `sc`, all-masked vector stores), and clarify that C-8 NC/MMIO faults follow Q-17.

### F7 [HIGH — Confirmed Cross-Boundary Physical Register Leak]: `U-012` Undisturbed `vleff` Partial-Uop Commit Missing in `ROB_Block_Spec`

- **Locations:** `Commit_Block_Spec.md` §1.5 & §3.4 step 3 vs. `ROB_Block_Spec.md` §1.8, §2.2, §3.6.2; `MergeBuffer` §3.4 #3 (L145).
- **Analysis:** `Commit` §3.4 step 3 implements `U-012` by skipping architectural-map updates for tail uops of an undisturbed truncating `vleff` load and explicitly relying on the ROB squash walk (§1.5) to push those skipped tail uops' `newPhysReg` into `fip_fifo`. However, inspecting `ROB_Block_Spec.md` reveals **three missing pieces**:
  1. `ROB` §2.2 has **no field** storing the truncating uop index or tail policy (`vta`), and `ROB` §1.8 (`wb_rob_update_*`) has **no wire** carrying the truncation point from WriteBack/LSQ.
  2. `ROB` §3.6.2 (Phase-3 free collection) ONLY scans entries strictly younger than the squash boundary (`in_sre_union` or `alloc_no > SQ_pos`)—it **never** visits the committing `vleff` head entry itself!
  3. Consequently, the skipped tail destinations' `newPhysReg`s have **no path into `fip_fifo`** and **permanently leak** from the vector FreeList.
- **Fix:** Either (a) add `trunc_uop_idx` / `vta_undisturbed` to `wb_rob_update_*` and `ROB` §2.2 and have `Commit` §3.4 step 3 push the skipped tail `phys_dest_reg[d]` directly into `fip_fifo` (or `cmt_fl_free_*`) at the `vleff` commit edge (cleanest—no ROB walk change needed), or (b) extend `ROB` §3.6.2 to emit partial tail dests for the boundary entry itself.

### F8 [HIGH — Confirmed Cross-Boundary Resource Leak]: Faulting / Interrupted Vector Load Head Leaks MergeBuffer `fs_idx` (`W46`)

- **Locations:** `Commit_Block_Spec.md` §3.4 step 12, §3.6 ("Faulting-head retire"), §3.11 (Interrupt take) vs. `ROB_Block_Spec.md` §2.2, §3.6.
- **Analysis:** Under `U-049` (2026-11-23), every vector load allocates a MergeBuffer `instr_fault_state` record (`fs_idx` on the ROB entry) that is supposed to be freed exactly once by either `Commit` §3.4 step 12 (normal commit) or `ROB` §3.6 (squash walk). However, **`Commit` §3.6 ("Faulting-head retire") and §3.11 (Interrupt take)** retire the faulting/interrupted ROB head (`rob_retire_count = 1`) at trap/interrupt detection *outside* §3.4 normal commit AND *before* `trapSquash` invokes the `ROB` §3.6 walk (whose boundary `head − 1` excludes the already-retired head).
- **Impact:** **Neither edge ever fires `fault_state_free(tid, fs_idx)` (Parent W46) for a trapping or interrupted vector load**, permanently leaking `instr_fault_state` slots until exhaustion. *(Additionally, `Commit` §3.6 & §3.11 explicitly note as OPEN that this same non-accounting retire drops G-49 trap-entry dest commit and leaks `newPhysReg` on interrupted heads.)*
- **Fix:** Fire `fault_state_free(tid, head.fs_idx)` in `Commit` §3.6 (fault-retire arm) and §3.11 (interrupt-retire arm) whenever `head.fs_idx` is valid, and close the `Commit` §3.6/§3.11 OPEN dest-accounting gaps (implementing G-49 dest commit for faulting vector loads and FIP reclaim for interrupted heads).

### F9 [MEDIUM — Proof Premise Breach]: `PT01` Case 10 (`sq_empty ⇒ outstanding = 0`) Violated by Async Mark-and-Drain

- **Locations:** `PSQ` §3.0 `PT01` Case 10 (L197) vs. `Block_Spec` §7 `test_mark_drain.py` (L700).
- **Analysis:** Under ADR §20 G-42 mark-and-drain, `sq_empty` skips marked entries while their PSQ slots/credits return asynchronously via order-8c `cancel_return`, violating `PT01` Case 10's premise `sq_empty ⇒ outstanding = 0` at `eorn := IORN` reset.
- **Fix:** Gate `eorn := IORN` on `sq_empty ∧ (free_credits == PSQCredits)`.

### F10 [MEDIUM — Abstraction Leak & Head Grant Verification]: `g-21` `retire_ready` Past TLBI-Stale Entries (and `VSQ` §3.2 #1b Verification)

- **Locations:** `Block_Spec` §7 `g-21` (L724–L725); `VSQ` §3.2 #1b.
- **Analysis:** (1) Under TLBI `mark_stale`, `retire_ready` can sit past a stale unretired entry; elevate the required per-entry `¬no_valid_translation` guard to a prominent normative warning on the `retire_ready` interface row. (2) Verified `VSQ` §3.2 #1b's head-early drain grant: it is architecturally sound on its own terms (grants only strictly older finished uops of the ROB-head instruction, blocking interrupts via `!iew_has_stores_to_wb`), provided `F2` is fixed.

### F11 [MEDIUM — Unbounded Queue & Unbounded `ld_wb_ptr` Stall]: `MergeBuffer` `state_vrf_write_q` & `VLQ` `amo_hold`

- **Locations:** `MergeBuffer` §2 (L93); `VLQ` §3.3 (`amo_hold` + `Q-30(c)`).
- **Analysis:** (1) `MergeBuffer` `state_vrf_write_q` has no declared depth parameter or backpressure contract; worst-case simultaneous enqueues across 16 slots can exceed 3 writes/cycle. (2) `VLQ` §3.3 holds `ld_wb_ptr` behind a completed AMO load half until its store half drains, stalling VLQ dequeue and RAR entry release for all younger loads behind any long-latency AMO store miss.

### F12 [MEDIUM — Cross-Boundary IQ Slot Hazard]: `IQ` §5.8 STA/STD Dealloc-at-Issue vs. SC `fu_real_complete`

- **Locations:** `IQ_Block_Spec.md` §2.6, §5.8 vs. `StoreUnit` L83, L189.
- **Analysis:** `IQ` §5.8 states generically that *"STA/STD: deallocate at issue"*, while `IQ` §2.6 and `StoreUnit` L83 state that for **SC**, the SQ side owns `fu_real_complete` (firing it later via the LSQ completion mask when the SC resolves) and `IQ` §3.2/§5.8 assert single-fire per slot. If `MemIQ` deallocates an SC's STA entry at issue, `StoreUnit`'s subsequent `fu_real_complete` will hit a freed or **recycled** IQ slot.
- **Fix:** Explicitly exempt SC's STA entry from `IQ` §5.8's dealloc-at-issue rule (since SC produces an integer `rd` and has dependents on `consumer_mask`, it must remain allocated in `MemIQ` until `StoreUnit` fires `fu_real_complete` on resolution).

## 3. Hardware Implementation Friendliness Audit

LSQ v2 was explicitly designed as a **Cycle-Level (CL) PyMTL3 model**, and several mechanisms that look clean in Python (`@update_once` loops over lists and object references) translate into **severe timing, area, port, or power bottlenecks in synthesizable RTL**.

### 3.1 Quantitative Hardware Cost & Timing Hotspot Census (LSQ v2)

| Structure / Mechanism | Spec Location | Parity Sizing (`VLEN=128`) | Hardware / RTL Cost & Risk | Severity |
|---|---|---|---|---|
| **7 Single-Cycle Combinational Prefix Folds + Replay Search + 120-Entry VLQ Scan** | `PSQ` §3.1/§3.8/§4; `VLQ` §5 (`PT14`); `Block` §9 | 6 frontiers × 128-entry VSQ + `psq_cmt_ptr` fold + 64-entry youngest-first search + 120-entry 3-class leading-run VLQ scan | Computing per-entry ready masks and running full 120/128-bit circular priority-encode/prefix-folds (and a 64-entry masked youngest-first search *after* `write_addr` free-list failure in the same cycle!) creates a **massive combinational critical path** incompatible with >1.5–2 GHz RTL. | **Critical** |
| **Dedicated Non-Arbitrated DTLB Ports** | `Block` §2.3 (L259) | **`DTLBPorts = 7`** (`3 Load + 2 Scalar STA + 1 Vec STA + 1 PSQ retry`) | A 7-read-port L1 DTLB (64–128 fully-associative CAM entries) dominates LSU area and dynamic power. Standard OoO cores use 3–5 DTLB ports with lightweight arbitration for rare paths. | **High** |
| **Register File Masked Partial-Write Port Explosion** | `MergeBuffer` §1.2; `LoadUnit` §1.2 (L96) | VRF: `+LoadPorts` (**+3** masked byte-enable write ports); Scalar PRF: `rf_partial_write` (**+3** masked byte-enable write ports) | Adding byte-write-enable masking and 3 extra write ports to the **scalar PRF** solely to avoid a 2-entry unaligned merge buffer for rare line-crossing scalar loads is extremely expensive in SRAM/regfile area and bypass network complexity. | **High** |
| **RAW 4-Wide Parallel P1 CAM + P0 Combinational Bypass** | `LoadQueueRAW` §3.3 (L116–L121) | `P0Slots = 4` × 56 entries × (22b folded line + 64b byte mask) + `4 × 3` P0 bypass comparators | 4 parallel 86-bit CAM+mask lookups plus 4× 56-way cyclic `rob_idx` oldest-wins priority trees in 1 cycle (P1), plus combinational `4 × 3` key+mask bypass in P0. | **High** |
| **NSQ Holding "Full Instruction Object References"** | `LSQParentCL` §3.6 (L256, L265) | `NSQSize = 128` entries | Pure CL-ism. In RTL, storing 128 copies of full decoded instruction + operand metadata inside the LSQ duplicates ROB/IQ payload RAM (~10–20 KB) and adds wide promotion muxes. | **High** |
| **RAR 4-Port CAM + PSQ 3-Port Forwarding CAM + VSQ Age Matrix** | `LoadQueueRAR` §3.4; `PSQ` §3.3; `VSQ` §3.2/§3.3 | RAR: 4 × 96 × 16b CAM; PSQ: 3 × 64 × (PA + 64b mask) + 128-entry VSQ `age_matrix` | Expected for an OoO LSU, though 64-bit byte-mask overlap + 128-entry VSQ age-matrix youngest-select across 3 load ports is already a tight 1-cycle path (`forward_query` s2 → s3). | **Medium** |
| **`StoreUnit` Routing-Time Chain Walk (`link_head` → Tail)** | `StoreUnit` §3.3 / §3.4 | Walked on every scalar STD accept and SC poll | Multi-hop combinational pointer chase in RTL to locate the first-byte entry for SC or split scalar STD. Trivially eliminated by storing a direct `link_tail` pointer on the head entry. | **Medium** |
| **Oversized Auxiliary Queues & CAMs** | `MergeBuffer` §2; `LSQParentCL` §2 | `state_completion_q`: depth `VLQSize = 120`; `instr_fault_state`: depth `ROBSize`; `state_pending_lq[120]` associative squash CAM; `fu_real_complete(mask[IQSize])` | `state_completion_q` is sized to 120 entries even though `MergeBufferSize = 16`. `fu_real_complete` OR-ing an `IQSize`-wide (72-bit) bitvector across 4+ producers in one cycle creates wide global routing congestion. | **Medium** |
| **PSQ Data Array Dual-Use (`elem_set` Muxing)** | `PSQ` §3.1 (L205) | 64 × `VLEN` bits | Reusing the idle VLEN store-data buffer for `elem_set` adds write/read port contention and muxing between STA metadata and STD data paths (and complicates ECC/parity). | **Low–Med** |
| **1-Port D-Cache Store Drain Bottleneck** | `Block` §2.3 (L257) | `DcacheWritePorts = 1`, `FlowIssueRate = 1` | A single maximal vector store uop (`MaxFlowNum = 16` at VLEN=128, `64` at VLEN=512) takes **16 to 64 cycles** to drain—holding PSQ slots and credits the entire time and throttling scalar stores behind the NSQ convoy. | **High (Perf)** |

### 3.2 Neighbor-Boundary Hardware Bottlenecks (`IQ` / `ROB`)

Auditing `IQ_Block_Spec.md` and `ROB_Block_Spec.md` surfaced two neighbor-side hardware issues directly impacting LSQ v2:
- **`MemIQ = 12` capacity cliff under U-167 (`IQ` §2.1):** With `IQSize_Mem = 12` and per-uop IQ entries (U-167), a single `LMUL = 8` vector load or store consumes **8 of 12 `MemIQ` entries** (67% of the entire MemIQ; and each scalar store takes 2 entries for STA + STD). Under vector-heavy workloads, `MemIQ` will stall Dispatch long before `VLQ` (120), `VSQ` (128), or `MergeBuffer` (16) ever fill, stranding LSQ v2's parallelism. Either widen `IQSize_Mem` (to 24–32) or split vector memory uops into a dedicated `VecMemIQ` (which also defines `VectorLsIqSize`).
- **`IQ` §4.1 `producer_seqnums` diagnostic array (~31 KB):** Storing `IQSize × SeqNumWidth` (`72 × 48 bits`) per IQ entry costs **248,832 bits (~31 KB)** of storage solely for a diagnostic backstop. Replace with a 2–3 bit per-slot generation counter (as `IQ` §4.1 itself suggests) before RTL.

### 3.3 Structural Strengths Worth Keeping

- **ADR 0058 ORB deletion:** Removing the separate ORB array, bidirectional atomic swap, and 9-site `reader_guard` interlock eliminated a notoriously fragile state machine.
- **`StoreUnit` W4-F16(a) s0a streaming-coalesce split:** Splitting vector STA coalescing into a streaming `s0a` stage avoids an O(N²) indexed/strided comparator tree in one cycle—an exemplary RTL-aware refinement.
- **Unified line + 64-bit byte-mask cflow representation:** Handling aligned/misaligned/split scalar, CBOs, and vector gather/scatter uniformly simplifies forwarding and RAW/RAR logic.
- **Accept-release PSQ drain (`F05(d)`):** Decoupling PSQ slot/credit reclamation (at D-Cache accept) from `outstanding_beats` response tracking hides L1/L2 store-miss latency without enlarging the PSQ forwarding CAM.
- **Direct-indexed `fs_idx` (`U-049`) and `ROB` `uops_remaining` 4-bit countdown (`U-168`):** Clean, hardware-friendly direct indexing and compact 4-bit completion tracking.

## 4. Concrete Recommendations: Correctness, Performance, Hardware Cost & Spec Hygiene

### 4.1 Priority 1 — Functional Correctness Fixes (Must-Do Before Implementation)

1. **Fix LRQ-Full Squash-Breaker for Vector Loads (`F1`):** Change `LoadQueueReplay` §3.9 condition `(i)` from `free_count == 0` to `generation_held` (`free_count < k_req`), firing repeatedly until `free_count >= k_req`.
2. **Fix `PSQ` §3.1 "Vacuous Retreat" Rule (`F2`):** Amend `PSQ` §3.1 L209 so retreat cancels `(W, old_psq_resv_ptr]` whenever `old_psq_resv_ptr > W`, regardless of whether `W == psq_cmt_ptr`.
3. **Fix NC SC Deadlock & Recycled-PRF Corruption (`F3`, `C12`):** Restore a **pre-commit head-early `canWB` grant** for NC SC when `sc_verdict_pending` passes its ROB-head gate (`!iew_has_stores_to_wb`), holding ROB `can_commit = 0` until `nc_sc_verdict` writes `rd` and fires `lsq_execute_resp`/`fu_real_complete`; align `Commit` §3.5 with `VSQ` §8 (`g-11`).
4. **Fix SMT LRQ Starvation/Deadlock (`F4`):** Statically partition LRQ per enabled thread (matching VLQ/VSQ/ROB), reserve a `MaxFlowNum` per-thread floor, or allow §3.9 to victimize a foreign thread's youngest non-head waiter when the stalled thread owns 0 entries.
5. **Fix `LoadQueueRAW` Same-Pass Bypass Timing & Ordering (`F5`):** Run `register` before P0 in RAW §4, bind the pre-matched bypass hit to `alloc_id` so P1 re-checks `allocated[alloc_id]` against s3 `revoke` (or drop `num_w_delay` to 1).
6. **Resolve `StoreUnit` §3.2 #4 Faulting-Store Contradiction (`F6`, `C8`):** Cleanly separate trapping faulting stores (Q-17: never commit, freed on trap squash) from non-trapping no-op pops (`PSQ` §3.4/§3.5).
7. **Close `U-012` VRF Register Leak (`F7`) & Trapping/Interrupted `fs_idx` Leak (`F8`):** Add `trunc_uop_idx` / `vta_undisturbed` to `wb_rob_update_*` and `ROB` §2.2, and have `Commit` §3.4 step 3 push skipped tail `phys_dest_reg[d]` directly into `fip_fifo` (or `cmt_fl_free_*`) at `vleff` commit. Fire `fault_state_free(tid, head.fs_idx)` in `Commit` §3.6 (fault-retire) and §3.11 (interrupt-retire), and implement G-49 dest commit + interrupted-head dest reclaim.
8. **Tighten `PT01` Reset Guard (`F9`), Bound `state_vrf_write_q` (`F11`), & Exempt SC STA from `IQ` §5.8 Dealloc-at-Issue (`F12`):** Gate `eorn := IORN` on `sq_empty ∧ (free_credits == PSQCredits)`; declare an explicit depth and backpressure rule for `state_vrf_write_q`; keep SC's STA entry allocated in `MemIQ` until `StoreUnit` fires `fu_real_complete`.

### 4.2 Priority 2 — Performance Improvements

| Proposal | Target Bottleneck | Expected Impact | Cost / Trade-off |
|---|---|---|---|
| **P1: Widen `DcacheWritePorts` to 2 (or 2-beat banked drain)** | `DcacheWritePorts = 1` takes 16 cycles/uop at VLEN=128 (64 cycles at VLEN=512), starving PSQ credits & slots. | **2× faster vector store drain**, halves credit-turnover latency and reduces PSQ-full replays under store-heavy RVV kernels. | Adds 1 banked L1D write port (can share L1D banks with read ports via bank-conflict arbitration). |
| **P2: Small-Store Credit Carve-Out or 2-Wide NSQ Promotion** | `own-head-empty` wait-behind convoy forces all scalar stores to park and serialize at 1 grant/cycle whenever a vector store parks. | Eliminates scalar store front-end/issue bubble during vector-store credit waits; cuts post-park recovery time in half. | Minor arbiter widening in Parent §3.6 (2-wide) or 4–8 credit scalar carve-out bounded by `eorn`. |
| **P3: 2-Cflow/Cycle Unit-Stride Vector STA** | `FlowIssueRate = 1` occupies vector STA pipe for up to 16 cycles per uop. | Doubles address-generation throughput for unit-stride/strided vector memory ops without widening gather/scatter. | Only needed for contiguous/strided cflows sharing a single 4 KB TLB page (1 TLB lookup covers 2 cflows). |
| **P4: Decouple `VLQ` `amo_hold` from `ld_wb_ptr` Dequeue** | `VLQ` §3.3 stalls `ld_wb_ptr` behind a completed AMO load half until its store half drains, stalling VLQ dequeue & RAR release for all younger loads. | Eliminates head-of-line VLQ/RAR stalls under AMO-heavy synchronization workloads. | Track the in-flight AMO store-half hazard via a dedicated 1-entry AMO-pending guard rather than pinning `ld_wb_ptr`. |
| **P5: Widen `MemIQ` (12 → 24–32) or Add Dedicated `VecMemIQ`** | Under U-167, one `LMUL=8` vector load/store takes 8 of 12 `MemIQ` entries (67%), starving scalar/vector MLP. | Prevents `MemIQ` from bottlenecking LSQ v2's 120-entry VLQ / 128-entry VSQ / 16-slot MergeBuffer and gives `VectorLsIqSize` a clean numeric definition. | Moderate area increase in `MemIQ` (or a dedicated 16-entry `VecMemIQ` with its own 16×16 age matrix). |

### 4.3 Priority 3 — Hardware Cost & Timing Improvements

| Proposal | Target Cost / Bottleneck | Hardware Savings | Performance Trade-off |
|---|---|---|---|
| **H1: Replace 120/128-Entry Single-Cycle Prefix Folds with Bounded-Step Pointers (4–8 entries/cycle)** | 7 full-VSQ combinational prefix folds + 64-entry single-cycle replay search (`PSQ` §3.1/§3.8/§4) + 120-entry 3-class `VLQ` scan (`VLQ` §5). | **>50% reduction in LSQ critical path** and combinational logic; eliminates multi-level circular priority encoders. | Near-zero IPC impact: ROB commits ≤4–8 uops/cycle and `DcacheWritePorts` drains 1–2/cycle. Pipeline PSQ-full search into 2 cycles (exception path). |
| **H2: Consolidate `DTLBPorts` from 7 to 4–5** | 7 dedicated non-arbitrated L1 DTLB ports (`Block` §2.3). | **~30–40% L1 DTLB area and dynamic power reduction.** | Arbitrate low-frequency `PSQ retry` and `VStoreAddr` onto the 2 scalar STA DTLB ports (priority to PSQ retry). Negligible IPC loss (<0.5%). |
| **H3: Replace Scalar `rf_partial_write` with a 2-Entry Split-Load Merge Buffer; Bound `vrf_partial_write` to `VLoadPorts` (1–2)** | `+3` masked byte-enable write ports on scalar PRF (`LoadUnit` L96) and `+3` masked write ports + unbounded `state_vrf_write_q` on VRF (`MergeBuffer` L93). | Eliminates byte-write-enable masking from the entire scalar PRF; cuts VRF write-port area by 33–66%; bounds `state_vrf_write_q` to 8–16 entries. | Scalar line-crossing loads (<2% of loads) take 1 extra cycle to merge before a single clean PRF writeback. |
| **H4: Narrow RAW P1 from 4-Wide to 2-Wide with 2-Entry Skid Buffer** | 4-wide parallel 86-bit CAM + 4× 56-way oldest-wins trees (`RAW` §3.3). | **~50% reduction in RAW CAM area and power.** | Adds 1 cycle to RAW nuke latency only when ≥3 store cflows write back in the exact same cycle. |
| **H5: Compact NSQ Handles, Shrink `state_completion_q`, Add `link_tail`, & Replace `IQ` `producer_seqnums`** | `NSQSize = 128` full instruction copies (`Parent` L256); `state_completion_q` depth 120 (`MergeBuffer` L92); `StoreUnit` `link_head` → tail walk; `IQ` §4.1 31 KB `producer_seqnums`. | Saves ~10–15 KB in LSQ + ~30 KB in IQ; shrinks `state_completion_q` **7.5×** (120 → 16); eliminates single-cycle pointer chasing in `StoreUnit`. | Zero IPC impact (16 pending completions covers 16 cycles of `VLoadPorts = 1` drain; 2–3 bit gen counter matches `producer_seqnums` safety). |
| **H6: Replace `fu_real_complete(mask[IQSize])` Wide Bitvector with Port-Bounded IDs** | Single-cycle 72-bit OR across 4+ producers (`Parent` L102, `IQ` §3.2). | Eliminates wide global bitvector routing between LSQ and IQ. | Normal completions emit ≤`LoadPorts + VLoadPorts + 1` IDs/cycle; IQ already handles squashed entries via its lazy SRE shadow (`IQ` §5.6). |

### 4.4 Priority 4 — Spec Hygiene & Cutover Readiness

Before starting RTL or finalizing the CL implementation, perform a **clean-cut v2.1 spec refactoring** modeled on `IQ_Block_Spec.md`'s 2026-10-30 rebuild:
1. **Strip all 793 strikethrough spans and 407 inline ruling tags** out of normative LSQ v2 prose into an appendix or `ADR_Changelog.md`. Target ≤120 characters/line and concise bulleted rules so each sub-block spec shrinks by ~60–70% without losing a single invariant.
2. **Resolve all 14 live contradictions (`C1–C14`)** — including reconciling `Commit` §3.5 (`non_spec_release`) and §3.6 (`P5 trap_release`) with LSQ v2, landing `IQ` W1 (`iq_dispatch_echo` + `VectorLsIqSize`) and `W33` (`replay_notify`), and re-baselining Gate 2 (`wrow_census.py`) against all **58 W-rows**.
3. **Close the remaining 4 external neighbor contracts** (`DTLBProbeCL`, `Dispatch`, `ReadOperand`, `WriteBack`) before LSQ v2 cutover.
