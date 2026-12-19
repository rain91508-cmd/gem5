# LSQv2 (`block_spec_cl_ste100`) Independent Comprehensive Architecture & Specification Review

**Date:** 2026-12-19
**Target Spec Set:** `/workspace/gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2*` (15 files, 4,232 lines, ~1.02 MB):
- `LSQv2_Block_Spec.md` (773 lines)
- `LSQv2_LSQParentCL_SubBlock_Spec.md` (349 lines)
- `LSQv2_LQSupport_SubBlock_Spec.md` (168 lines)
- `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (223 lines)
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (267 lines)
- `LSQv2_LoadQueueRAR_SubBlock_Spec.md` (187 lines)
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (190 lines)
- `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (279 lines)
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (390 lines)
- `LSQv2_LoadUnit_SubBlock_Spec.md` (310 lines)
- `LSQv2_StoreUnit_SubBlock_Spec.md` (289 lines)
- `LSQv2_VectorLSQ_SubBlock_Spec.md` (208 lines)
- `LSQv2_MergeBuffer_SubBlock_Spec.md` (202 lines)
- `LSQv2_StoreSetCL_SubBlock_Spec.md` (193 lines)
- `LSQv2_TestbenchInjection_Spec.md` (204 lines)

**Independence Statement:** This review was conducted completely independently from the 15 specification files listed above. No prior review reports in `docs/reviews/` and no copy of the specification in `docs/block_spec_cl/` were read.

---

## Executive Verdict

| Review Dimension | Rating | Summary |
|---|---|---|
| **Functional Correctness** | **Needs Critical Fixes (Not Sign-Off Ready)** | The core architecture (per-uop virtual order ledgers + free-list cflow pools + bank-aligned `VLENB` beats + visibility-keyed RAW + RAR `flushAfter` + pre-own-reserve `sq_snap` AMO-DRAIN) is well-motivated. However, **10 critical/high functional bugs** break correctness or liveness: `SEW != EEW` vector math/masking/trap `vstart`, PSQ empty-search self-replay slot leak, SMT shared-PSQ deadlock, park-reuse `elem_set` loss, cross-line scalar store link/drain inversion, missing faulting vector store `set_executed` edge, premature segment `vl_new` finality + missing `fs_idx` return wire, split-load fault settlement drop-row gap, squash credit/slot conservation breach, and `dcache_load_pa_cancel` late-response aliasing. |
| **Internal Consistency** | **Poor (18 Direct Contradictions)** | Multiple normative rules contradict each other across files—and in three cases (`PSQ §0` vs `§3.1`, `PSQ §2 data` vs `dataValid`, `RAR §3.4` vs `§4 step 3`) **within the same file or adjacent sentences**. |
| **Clarity & Structure** | **Fair (Heavy Revision Residue)** | High prose density with repeated defensive negations ("X does not exist, Y was deleted") obscures the normative contract. Contains broken section references (`Block §7`, missing `Block §7–§8`, missing sub-block `§6` test sections), duplicate/missing table indices, and leaked internal review tokens (`Q-36(a)`, `D1`). |
| **Self-Containment** | **Incomplete** | Claims "a reader needs no v1 spec" (`Block` L17), yet contains **75 external `§` citations** across 12 neighbor specs (`Commit`: 29, `DTLBProbeCL`: 13, `IQ`: 7, `WriteBack`: 6, etc.), depends on external `PROJECT_DICTIONARY.md` and unstated v1/XiangShan negative-delta terminology, and omits required external boundary wires (`dcache_load_pa_cancel`, `fs_idx` ROB return). |
| **Hardware Implementation Friendliness** | **Low (CL-Biased, RTL-Hostile in Key Hotspots)** | Several mechanisms are trivial in a Python CL model but unsynthesizable or severely timing/area/power-hostile in RTL: seven single-cycle combinational 128-to-512-entry prefix folds over PSQ linked lists; single-cycle failed-alloc → 3× serialized `replay_search` → bulk linked-list free → credit update → cross-block W34 fan-out; byte-masked partial writes on both VRF and IRF across 3 ports; 128-entry full-instruction shadow `NSQ`; 8× oversized `mask[VLEN]` in MergeBuffer; and a 120×120 associative `lq_free_edge` scan in LRQ. |

---

## 1. Functional Correctness & Microarchitectural Bugs

### FC-1 [CRITICAL]: `SEW != EEW` Vector Participation, Mask Slicing, Register Offsets, and Trap `vstart` Formulas Are Mathematically Broken

**Locations:** `VectorLSQ §2` (L88–L100), `VectorLSQ §3.4` (L159–L161), `LoadUnit §3.1a #1` (L144), `MergeBuffer §1.1` (L53), `MergeBuffer §2` (L100–L102), `StoreUnit §2` (L117), `StoreUnit §3.1a` (L140), `VSQ §2` (L105), `VSQ §3.2 #3` (L155).

**Defect:** The spec attempts to unify RVV unit-stride/strided/segment (`EEW`-encoded data width) with widening/narrowing register element conversion (`sext` EEW→SEW) while setting `flowNum = VLEN/EEW` and indexing masks, chunks, and trap `vstart` in `VLEN/SEW` units. This breaks on both `EEW < SEW` and `EEW > SEW`:

1. **Out-of-bounds register offset under `EEW < SEW`:** `VectorLSQ §2` sets `flowNum = VLEN/EEW` (`16` flows per uop at `VLEN=128, EEW=8, SEW=32`). `VectorLSQ §3.4` (L161) states: *"Under widening, flow `e` maps to register element `e` at byte offset `e·(SEW/8)`."* For `e = 4..15`, `e · (32/8) = 16..60` bytes, overflowing the single 16-byte (`VLEN=128`) destination register.
2. **Corrupted `vma_mask` slicing under `EEW > SEW`:** `MergeBuffer §2` (L100) scales `vl` and `vstart` by `EEW/SEW` into SEW units when `EEW > SEW`, and `MergeBuffer §1.1` (L53) / `VectorLSQ §1.2` (L60) slice `vma_mask` by `[chunk_idx·(VLEN/SEW), (chunk_idx+1)·(VLEN/SEW))`. For `vle32.v` at `VLEN=128, SEW=8, LMUL=1` (`uopNum = 4`, `vl = 16`, 4 elements per uop), architectural `v0` has 16 mask bits (`v0[0..15]`), not 64. Slicing by `VLEN/SEW = 16` reads `v0[16..63]` for chunks 1–3 and checks `v0[4..7]` instead of `v0[1]` for element 1.
3. **Wrong trap `vstart` and `fault_latch` index when `EEW != SEW`:** `VSQ §3.2 #3` and `VectorLSQ §3.5 #3` compute `vstart = chunk_idx·(VLEN/SEW)`. For `vse32.v` (`EEW=32, SEW=8, VLEN=128`), a fault on chunk 1 (architectural elements 4..7) sets `vstart = 16`, skipping elements 4..15 on resume. Conversely, `elem = floor(e·EEW/SEW)` (`StoreUnit §2`, `VSQ §3.2 #3`) collapses elements 0–3 to `elem = 0` when `EEW=8, SEW=32`.

**Recommended Fix:** Align strictly with RVV 1.0:
- For **unit-stride / strided / segment** memory ops, data elements in memory and in `vd`/`vs3` have width `DATA_EEW = EEW` (no widening/narrowing conversion; if custom widening loads exist, their per-uop `flowNum` must be `VLEN/SEW`, not `VLEN/EEW`).
- For **indexed** memory ops, data elements have width `DATA_EEW = SEW` and index elements have width `idx_eew`.
- Define a single `eff_eew = (SEW if indexed else EEW)` per uop. Every chunk range `[chunk_idx·(VLEN/eff_eew), (chunk_idx+1)·(VLEN/eff_eew))`, `vma_mask` slice, `flowNum = VLEN/eff_eew`, `elem_valid` bit index, and trap `vstart = chunk_idx·(VLEN/eff_eew)` then runs consistently in architectural element units with no `EEW/SEW` scaling distortion.

---

### FC-2 [CRITICAL]: PSQ Empty-Search Self-Replay Leaks Streaming Store's Already-Allocated Entries (Deadlock)

**Locations:** `PSQ §3.1` (L196: *"Window cancel: retreat cancels every non-draining granted entry in `(target, old psq_resv_ptr]`, even on a vacuous retreat. Here `target` is the victim on the victim arm and `W` on the empty arm."*).

**Defect:** Suppose a streaming vector store `W` (strided/indexed/segment, `psLsElem` up to 16) allocates `k = 5` PSQ entries across cycles 1–5, then hits an empty PSQ free list on cflow 6. `W` triggers `replay_search`, which returns empty (`found = False`). `psq_resv_ptr` retreats to `pre-W`, and `W` self-replays into the NSQ. However, window cancel covers `(target, old psq_resv_ptr] = (W, old psq_resv_ptr]`, which is **open on the left and excludes `W` itself**. Because `W` is neither a victim nor inside `(W, old psq_resv_ptr]`, `W`'s 5 already-allocated PSQ entries are **never freed**, permanently leaking 5 PSQ slots and allowing `W` to deadlock against its own leaked entries on re-issue.

**Recommended Fix:** On the empty-search arm, `W` itself must be included in the replay-free set—i.e., window cancel covers `[W, old psq_resv_ptr]` (equivalently `(pre-W, old psq_resv_ptr]`), freeing `W`'s `k` already-allocated entries, returning `W`'s credit residual, clearing `addr_arrived_cnt[W]` and `sta_done[W]`, and setting `replay_freed[W]`.

---

### FC-3 [CRITICAL]: Shared-PSQ Multi-Thread (SMT) Deadlock Due to Single-Thread `replay_search`

**Locations:** `Block §2.4a`, `PSQ §2`, `PSQ §3.1` (L194), `PSQ §3.6` (L291–L293).

**Defect:** `PSQ` (`PSQSize = 64` parity / `16` minimal) and `free_credits` are global shared pools with **no per-thread minimum slot reservation** (`Block §0`, `PSQ §0`). Yet `replay_search(tid, psq_resv_ptr, vsq_id)` searches **only `W`'s own thread `tid`** (`(W, psq_resv_ptr[tid]]`).

Under `NumEnabledThreads = 2` (e.g., `PSQSize = 16` minimal or `64` parity):
- Thread 0 spins on a synchronization flag (`while (!flag);`) while speculatively executing a younger uncommitted store that occupies 1 PSQ slot.
- Thread 1's ROB head is a maximal 16-cflow vector store `W` (writing `flag` and 15 scattered bytes) with no younger stores in Thread 1.
- `W` needs 16 PSQ slots, finds only 15 free, and calls `replay_search(tid=1, ...)` → **EMPTY**, because Thread 1 cannot evict Thread 0's speculative (`¬canWB`) PSQ entry.
- Thread 1 self-replays indefinitely waiting for Thread 0 to drain; Thread 0 cannot commit until Thread 1 writes `flag` → **unrecoverable architectural deadlock**.
- Even without synchronization, two threads whose ROB heads are both 9-cflow streaming vector stores (`PSQSize = 16`) can simultaneously allocate 8+8 entries and deadlock.

**Recommended Fix:** Extend `replay_search` to fall back to evicting youngest speculative (`¬canWB`) entries from *other* threads when own-thread search returns empty, and/or guarantee per-thread forward progress via a minimum per-thread PSQ quota when `NumEnabledThreads > 1` (requiring `PSQSize ≥ NumEnabledThreads × MaxFlowNum`).

---

### FC-4 [CRITICAL]: PSQ Park-Reuse-in-Place Loses `elem_set` & Contradicts `dataValid` State

**Locations:** `PSQ §2 data` (L133) vs `PSQ §2 dataValid` (L146), `PSQ §3.2` (L204), `StoreUnit §3.5 #2` (L210).

**Defect:**
1. **Unstored `elem_set`:** When vector STD arrives before STA, VStd allocates a `data_only` PSQ park entry holding `vs_value[VLEN]`. At STA (`psLsElem` cycles long), cflow 0 reuses the park entry in place and writes **no** `elem_set` into its `data` buffer (because `vs_value` occupies it). `StoreUnit §3.5 #2` (L210) states: *"The park-reused entry holds no set in its buffer. **The loop routes that cflow from the set on the reuse call.** The loop issues that cflow's routed write last among the uop's routings."* However, the reuse `write_addr` call occurred `psLsElem` cycles earlier (at cflow 0), and **neither `PSQ §2` nor `StoreUnit §2` defines any register holding cflow 0's `elem_set`** until the final routing cycle.
2. **Broken STD-vs-PSQ ownership:** `StoreUnit §3.5 #3` retains `vstd[(tid, vsq_id, uop_idx)]` (which already stores `vs_value[VLEN]`) until all cflows' `write_data` calls finish. Copying `vs_value[VLEN]` into a PSQ `data_only` slot is redundant if `vstd` stays live, or leaves no routing driver if `vstd` frees on park.
3. **Self-contradicting `dataValid`:** `PSQ §2` L133 says *"a park-reused entry already holds parked data (`dataValid` on reuse)"*, whereas `PSQ §2` L146 says `dataValid` is *"Cleared at allocation (park-reuse-in-place included)."*

**Recommended Fix:** Remove `data_only` PSQ parks for vector stores altogether—`vstd` already buffers `vs_value[VLEN]` in StoreUnit until `cflow-arrived` holds. For scalar stores (no `elem_set`), use a small dedicated `EarlySTDBuffer` (e.g., 4 entries × 64b) or scalar-only park with no `elem_set` tenancy inversion.

---

### FC-5 [CRITICAL]: Cross-Line Scalar Store Link Order & Drain Order Inversion (Data Corruption Risk)

**Locations:**
- **High-line-first (`link_head` = high line):** `Block §0` (L48: *"So the high side's cflow is the link head, and the low side's cflow follows"*), `PSQ §3.1` (L190: *"The low line lands first, and the high line lands second as `link_head`. Drain walks the VSQ chain from `link_head` (high line, then low line)."*).
- **Low-line-first (`link_head` = low line):** `Parent §5` (L345), `PSQ §0` (L29), `StoreUnit §3.6 #2` (L219), `VSQ §2` (L101), `TestbenchInjection §0` (L29) — all state *"the high line arrives first and the low line prepends as `link_head`. The pair drains low line first."*

**Defect:** Beyond contradicting itself inside `PSQ` (`§0` vs `§3.1`), `StoreUnit §3.3 #1` iterates from `link_head` to split scalar store bytes across the 64 B boundary (`vaddr` to line end, then remainder). If `link_head` is the high line (`Block §0`/`PSQ §3.1`) while STD assumes `link_head` is the low line (`StoreUnit §3.3`/`§3.6`), low and high store bytes are written to the **wrong cache lines**. It also inverts bus-observable order on cross-page NC/device stores.

**Recommended Fix:** Standardize everywhere on **high line issued first at s0 (cycle 1), low line issued second (cycle 2) and prepended as `link_head` → drain & STD iterate low line first**, and update `Block §0` L48 and `PSQ §3.1` L190.

---

### FC-6 [CRITICAL]: `dcache_load_pa_cancel` Missing From External Contract + Late-Response Aliasing Hazard

**Locations:** `LoadUnit §1.2` (L84), `LoadUnit §3.4 row 6` (L214), `LRQ §2 echo_pending` (L145), `Block §3.1`, `Parent §1.2b`, `Parent §1.3`, `TestbenchInjection §4`.

**Defect:**
1. On a forward hit with an outstanding PL2 read, `LoadUnit §3.4 row 6` fires `dcache_load_pa_cancel(cflow_hint)` and frees the LRQ slot even though `echo_pending` is set. However, `dcache_load_pa_cancel` is **completely absent** from `Block §3.1`, `Parent §1.2b`, `Parent §1.3`, and `TestbenchInjection §4`.
2. `LoadUnit §1.2` (L84) notes *"A cancel after the response is a no-op."* If PL2 already launched `LoadDCacheResp` into the `ResponseBufferDepth = 3` FIFO before the cancel arrived, `LRQ §2` only delays slot rebirth by 2 cycles (FL-2). If the response emerges from the FIFO at cycle N+2 or N+3 **after** `lrq_idx` has been re-allocated to a new load, `cflow_hint == pass.lrq_entry_id` **matches the new load and silently corrupts its data**.

**Recommended Fix:** Either (a) drop `dcache_load_pa_cancel` entirely and let the existing `echo_pending` hold delay `lrq_idx` recycling until the response lands and drops, or (b) add `dcache_load_pa_cancel` to `Block §3.1`, `Parent §1.2b/§1.3`, and `TestbenchInjection §4` and require synchronous FIFO scrubbing / keeping `echo_pending` held until any already-queued response drains.

---

### FC-7 [CRITICAL]: Credit Return Precedes Asynchronous PSQ Slot Free on Squash (Violates Credit-Slot Conservation)

**Locations:** `Block §6.6` (L723), `Parent §3.2 order 3 & 8c`, `PSQ §3.7`, `VSQ §3.2 #1a landing (c)`, `LQSupport §1.1 / §3.5`.

**Defect:** `Block §6.6` mandates: *"Credits return with the frees, never with the mark. A credit exists if and only if a slot is free. No window exists where admission sees returned credits against still-occupied slots."*
However:
- At `redirect_clean` (cycle N), `PSQ §3.7` immediately clears `allocated` on all `k` cancelled slots and enqueues them into `psq_free_list`'s `state_free_mask`, which drains at `free_width = 4` slots/cycle (up to 4 cycles for 16 cflows, or 16 cycles for a 64-entry squash).
- Meanwhile, `VSQ §3.2 #1a landing (c)` fires FREE/DEALLOC in **cycle N+1** (because `resp_pending == 0` for all uncommitted squashed stores), firing Parent order 8c `cancel_return(tid, vsq_id)` in cycle N+1 and returning ALL credits immediately—**while the PSQ slots are still stuck in `state_free_mask` for up to 15 more cycles**.
- Moreover, because `redirect_clean` cleared `allocated` at cycle N, `PSQ §3.7` never defines where `k` (the count of entries freed) is persisted between cycle N and cycle N+1's `cancel_return`.

**Recommended Fix:** Return `+1` credit as each slot actually drains out of `psq_free_list`'s `state_free_mask` (or allow full-width squash free without `free_width` throttling for PSQ), and explicitly compute/latch the residual (`psLsElem_latched - k` or `nsLsElem_resv - k`) from `addr_arrived_cnt` before clearing it at `redirect_clean`.

---

### FC-8 [HIGH]: Missing `VSQ.set_executed` Fault-Leg Producer for Faulting Vector Stores & Unreachable Mid-Cflow Fault Arm

**Locations:** `StoreUnit §1.2` (L78), `StoreUnit §3.2 #4` (L164), `StoreUnit §3.5 #3` (L212), `PSQ §1.1` (L55), `PSQ §2 addrValid` (L144), `VSQ §2 fault` (L105), `VSQ §3.2 #3` (L155).

**Defect:**
1. `VSQ §3.2 #3` relies on `entries[i].fault` (written by `set_executed(tid, uop_id, fault)`) to trigger trap `vstart` and the fault-edge grant for faulting vector stores. Yet in `StoreUnit`, `§3.2 #1c` fires `set_executed` for scalar stores only, `§3.5 #3` fires `set_executed(..., fault=none)` at VStd delivery completion, and **`§3.2 #4` (Fault) never calls `set_executed`**—it only folds `elem` into `fault_latch` and returns `fault(FaultInfo)` to the issue router.
2. `StoreUnit §3.2 #4` (L164) specifies a "non-empty element mask" faulting cflow that sends `write_addr` with `has_exception=0, nack=0`, while `PSQ §2` (L144) requires *"A faulting cflow's call does not set `addrValid` in either form."* Because `write_addr` has no fourth flag, **PSQ cannot distinguish that call from a normal Hit**; and if `addrValid` were left clear with `has_exception=0`, the entry would permanently wedge `data_ready` and drain eligibility.

**Recommended Fix:** (1) Explicitly trigger `VSQ.set_executed(tid, uop_id, fault=fault_latch)` when a faulting vector store finishes its STA enumeration (`is_last` or immediate fault abort), and suppress `§3.5 #3`'s `fault=none` fire when `fault_latch` is valid. (2) Delete the ill-defined "non-empty-mask faulting cflow with `has_exception=0`" arm; every faulting cflow must set `has_exception=1`.

---

### FC-9 [HIGH]: Premature `vl_new` Finality on Multi-Cycle Dispatched Segment Loads & Missing `fs_idx` Return Path to ROB

**Locations:** `MergeBuffer §1.1` (L51–L52), `MergeBuffer §2 instr_fault_state` (L80), `MergeBuffer §3.4 #2, #6a` (L161, L168), `VectorLSQ §3.1 #2` (L123), `Block §3.1 insert_load` (L349, L386), `Parent §1.2b W1g` (L81).

**Defect:**
1. **Premature `vl_new` finality:** Because `VLoadPorts = 1` (`Block §2.3`), an 8-uop segment load (`nf=3, LMUL=2`) takes **8 cycles to dispatch**. If sibling 0 (`field 0, chunk 0`) executes and faults on `e > e_first` at cycle 2 while siblings 3–7 have not yet dispatched, `MergeBuffer` does **not** know `uopNum` (banned in `VectorLSQ §2` and absent from `alloc_slot`), AND `ctx_arrived` is indexed by `chunk_idx` (so `field 0, chunk 0` sets `ctx_arrived[0] = 1` for all 4 fields). Consequently, `MergeBuffer §3.4 #6a`'s finality check (`ctx_arrived` + current slot census) passes prematurely before fields 1–3 even dispatch—firing an incorrect `vl_new` if field 3 later faults at a smaller element.
2. **Missing `fs_idx` wire to ROB:** `VectorLSQ §3.1 #2` states sibling 0 stamps `fs_idx` into the ROB entry, and `MergeBuffer §1.1` requires Commit/ROB to return `fs_idx` on W46 `fault_state_free`. Yet `Block §3.1` declares "`insert_load` returns only `lq_idx`", and `W1g` (`iq_dispatch_echo`) carries only `(cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg)`—there is **no external return or echo wire carrying `fs_idx` to Dispatch/ROB**.

**Recommended Fix:** (1) Pass `uopNum` (3 bits, `uopNum - 1`) on `alloc_slot` at sibling 0 into `instr_fault_state`, and track per-uop `uop_resolved[8]` indexed by `uop_idx` (not `chunk_idx`) so finality requires all `uopNum` siblings resolved. (2) Add `fs_idx` to the `insert_load` return (or `W1g` dispatch echo to ROB) in `Block §3.1` and `Parent §1.2b`.

---

### FC-10 [HIGH]: Split-Load Fault Settlement Missing State & `LoadUnit §3.4` Decision-Table Row (Double-Completion Crash)

**Locations:** `LoadUnit §2 state_split_done` (L127), `LoadUnit §3.4` (L199–L215), `LoadUnit §3.6 #5` (L240).

**Defect:** `LoadUnit §3.6 #5` states: *"a half's fault completion settles the pair. Both split records clear at that completion edge. A sibling that presents afterward takes the drop fate."*
Clearing `state_split_done` to `00` and `state_split_dest` to `invalid` at the first half's fault completion (cycles before ROB-head trap redirect) makes "already fault-settled" **indistinguishable from "neither half done yet."** Furthermore, `LoadUnit §3.4` has **no decision-table row** to drop the arriving second half before redirect. The second half therefore falls into Row 5c/5d (issuing `rf_partial_write` with an invalid `state_split_dest`) or Row 2 (firing a duplicate `VLQ.mark_committed`, which hard-raises in `VLQ §3.2 #1`).

**Recommended Fix:** Add a `fault_settled` bit to `state_split_done[(tid, lq_idx)]` (cleared only on squash/redirect or after both halves settle), and add an explicit row (between Row 1 and Row 2) in `LoadUnit §3.4` to silently drop and free the sibling's LRQ entry when `fault_settled == 1`.

---

## 2. Cross-Spec & Intra-Spec Inconsistencies / Contradictions

Every contradiction below was verified against exact file lines:

| # | Severity | Contradicting Locations | Exact Conflict |
|---|---|---|---|
| **C1** | Critical | `Block §0` (L48), `PSQ §3.1` (L190) **vs.** `Parent §5` (L345), `PSQ §0` (L29), `StoreUnit §3.6 #2` (L219), `VSQ §2` (L101), `TestbenchInjection §0` (L29) | Cross-line scalar store link/drain order: **high line as `link_head` (drains high first)** vs. **low line as `link_head` (drains low first)**. `PSQ` contradicts itself between `§0` and `§3.1`. |
| **C2** | Critical | `RAR §3.4` (L130) & `RAR §3.2` (L114) **vs.** `RAR §4 step 3` (L167) & `RAR §4` visibility matrix (L173) | Same-cycle release visibility in RAR query: `§3.4` includes `release_mmask[i]` (sees release at `Q = C`), while `§4` says `Q ≥ C + 1` only. **`RAR §4 step 3` contradicts itself in two consecutive sentences** (*"reads the committed marks and this cycle's release mask"* followed immediately by *"This cycle's release marking is excluded"*). |
| **C3** | Critical | `Block §0 I11` (L69) **vs.** `Block §3.8` (L535) & `LoadUnit §3.4 row 6` (L214) | Post-commit IO/device load external fault: `Block §0 I11` says *"If the load faults, the fault trap overwrites the speculative trap entry"* (synchronous retroactive fault), whereas `Block §3.8` explicitly forbids retroactive faulting (*"No mechanism in the set faults an already-committed instruction retroactively"*) and `LoadUnit §3.4 row 6` completes with `data = 0` + async fault record `device_load`. |
| **C4** | Critical | `PSQ §2 data` (L133) **vs.** `PSQ §2 dataValid` (L146) | Park-reuse-in-place `dataValid`: L133 says entry already holds `dataValid` on reuse; L146 says `dataValid` is *"Cleared at allocation (park-reuse-in-place included)."* |
| **C5** | High | `PSQ §3.2` (L208) **vs.** `StoreUnit §3.3 #1` (L171), `Block §0 dataValid` (L30), `PSQ §3.5` (L259) | `cbo.zero` `write_data`: `PSQ §3.2` says *"No `write_data` delivery is expected for it."* Yet `PSQ §3.5` drain eligibility (`allValid ∨ has_exception ∨ sc_failed ∨ nc_sc_ready`) has no `cbo_zero` disjunct, so without `StoreUnit §3.3 #1`'s `write_data(cbo_zero=True)` marker write, `cbo.zero` never reaches `dataValid` and deadlocks. |
| **C6** | High | `Block §0 I5` (L62) & `Block §9` (L742) **vs.** `StoreSetCL §0` (L31), `StoreSetCL §1.1` (L53), `StoreUnit §1.1` (L64–L65), `VSQ §1.1` (L45) | `Block §9` mandates *"Multi-call is forbidden. No I5 carve-out exists."* `StoreSetCL §0` explicitly violates I5 (*"except `mark_store_addr_ready`"* at up to 4 calls/cycle on one interface); `StoreUnit` `set_reservation`/`amo_old_value` and `VSQ` `retire_walk` similarly allow multiple calls/cycle without bundling or declaring multi-interface lanes. |
| **C7** | High | `LoadUnit §1.2` (L84) & `§3.4 row 6` (L214) **vs.** `Block §3.1`, `Parent §1.2b`, `Parent §1.3`, `TestbenchInjection §4` | `dcache_load_pa_cancel` is emitted by LoadUnit to PL2, but is completely omitted from the Block external contract, Parent wiring/outputs, and TestbenchInjection responder obligations. |
| **C8** | High | `MergeBuffer §1.2 / §3.1 #2` & `Block §3.5(b)` **vs.** `MergeBuffer §5` (L200) | `MergeBuffer §5` states *"PhysRegFile writes stay with WriteBack"*—a stale contradiction of the direct `vrf_partial_write` architecture (`Block §3.5(b)`: *"WriteBack performs no vector `rf_write` from this call"*). |
| **C9** | High | `Block §0 I17` & `Block §3.6` **vs.** `TestbenchInjection §4 #10` (L195) | `TestbenchInjection §4 #10` says *"The `st_addr_ready` sampler covers the LRQ `C_MA` gate, **`C_ST` / `C_SMF` / AMO-DRAIN**..."*, directly contradicting `Block §0 I17` & `§3.6` which assign `st_addr_ready` to `C_MA` *only* and explicitly call routing `C_ST`/`C_SMF`/AMO-DRAIN through `st_addr_ready` a 3-cycle-early bug. |
| **C10** | High | `Block §3.1` (`sre_id` minting, L386) **vs.** `TestbenchInjection §3` (Scalar stub, L95) | `Block §3.1`: `sre_id` is an input minted by the caller; `insert_load` returns only `lq_idx`. `TestbenchInjection §3`: *"The `sre_id` is filled from the `insert_*` return, never invented."* |
| **C11** | High | `LoadUnit §3.2 #7` **vs.** `Block §3.4` (L402) & `StoreUnit §3.6 #2` | Mixed-attribute page-crossing accesses: LoadUnit faults any mixed cacheable/NC/device page-crossing load at s1, whereas Block §3.4 & StoreUnit allow mixed-attribute cross-page scalar stores to execute and drain as two cflows with different `memory_type`s without faulting. |
| **C12** | Medium | `TestbenchInjection §0` (L25) **vs.** `LRQ §3.6 / §4` (L253) | `TestbenchInjection §0`: *"The re-arm fires at the `tlbi_inv(tid)` landing itself, **before** the entries are marked."* `LRQ §4`: entries are marked at step (3a) and first admitted to stale selection in the next pass (after marking). |
| **C13** | Medium | `VSQ §1.1` (L44) & `VSQ §2` (L99–L100) **vs.** `VSQ §3.1 #2` (L119) | `VSQ §3.1 #2` claims a 20-field carve (*"Write all 10 admission fields ... Clear all 10 lifecycle fields"*), omitting `sew` and `ordered` even though both are in `enq_alloc` (`§1.1`) and `VSQ §2` (actually 12 + 10 = 22 fields). |
| **C14** | Medium | `MergeBuffer §2` prose (L97) **vs.** `MergeBuffer §2` table (L103) & `Block §2` (`VlmaxW`) | Completion record arithmetic: prose sums to **21 / 19 bits**, table uses **20 / 18 bits** (`2,400 / 432` totals off by 120 / 24 bits). Also `fault_elem` is counted as **7 bits** in prose instead of `VlmaxW = 8` bits (`Block §2`). |
| **C15** | Medium | `Parent §2` (`state_pending_lq`, L151) **vs.** `Parent §3.2 order 7c` & `Parent §3.7 #2, #5` | `Parent §3.2 order 7c` and `§3.7 #5` clear `state_pending_lq` by testing `rob_idx`, and `§3.7 #2` latches `uop_idx` and `mb_index`, yet `Parent §2`'s field list for `state_pending_lq` omits `rob_idx`, `uop_idx`, and `mb_index`. |
| **C16** | Medium | `PSQ §1.1` (L55) & `StoreUnit §1.2` (L75) **vs.** `TestbenchInjection §4 #4` (L162) | `write_addr` slot payload has 12 fields ending in `force_virt, priv` (tuple); `TestbenchInjection §4 #4` omits `priv` (11 fields) and writes `slot: [...]` as a list. |
| **C17** | Medium | `Block §4 row 7`, `TestbenchInjection §0` **vs.** `RAW §0 / §1.1 / §3.3` | RAW fire site count: described as "three sites" in `Block §4` and `TestbenchInjection §0`, vs. "two fire sites: Site 1 and Site 3" in `RAW` and `StoreUnit` (Site 2 deleted without renumbering). |
| **C18** | Medium | `Parent §1.2b` (`W1a`–`W1g`) **vs.** 30+ citations to `W1` across 7 specs | `Parent §1.2b` split `W1` into `W1a`–`W1g` (and skipped `W30`), leaving 30+ dangling references to `W1` (e.g., `VectorLSQ §1.1` claims *"the parent's W1 row names the route `enq_alloc(uop)`"*, which no longer exists). |

---

## 3. Clarity, Self-Containment, and Structural Completeness Audit

1. **Broken & Missing Sections:**
   - `LSQv2_Block_Spec.md` jumps from `## 6. End-to-end Flows` straight to `## 9. CL Modeling Conventions` (Sections 7 and 8 are absent), while **`PSQ §3.6` (L293) cites `Block §7`** (broken reference).
   - `Block §0 I8` (L64), `Block §2.4a` (L302), and `RAW §5` (L189) cite **`§6` test obligation sections** in the sub-block specs, yet **all 13 sub-block specs end at `§5`** (no `§6` exists in any file).
   - `Parent §1.2a` row numbering is malformed: `1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 15, 16, 17, 18, 19` (row 3 missing; rows 15–19 duplicated).
   - `Parent §3.7` skips item 6 (`1, 2, 3, 4, 5, 7, 8`).
   - `Parent §1.2b` skips `W30` (`W29` → `W31`).
2. **Leaked Unexplained Review/Draft Artifacts:**
   - `StoreUnit §1.1` (L64): *"under the **Q-36(a)** guard"* — undefined identifier.
   - `StoreSetCL §3.4 #5` (L152): *"The **D1** pointer repair runs on `free_store`"* — undefined identifier.
3. **Self-Containment Deficits:**
   - Across the 15 files, there are **75 external `§` references** to neighbor specs (`Commit`: 29, `DTLBProbeCL`: 13, `IQ`: 7, `WriteBack`: 6, `MMU`: 4, `PhysRegFile`: 4, `PL2`: 3, `L1DCache`: 3, `ROB`: 2, `Scoreboard`: 2, `Rename`: 1, `ReadOperand`: 1), plus a normative dependency on `PROJECT_DICTIONARY.md` on line 3 of every file.
   - Several core LSQ invariants rely on external mechanics not fully pinned inside `LSQv2*`: Commit's sideband emission timing (`squash_vsq_snap`, `squash_lq_snap`, `ic_include_squash_inst`), Commit's W46/W47/W48 deferred-free FIFO, IQ's W1g echo storage and `VecMemIQ` sizing, and `L1DCache`'s Sbuffer absorb-completion latency.
   - Contrary to `Block` L17 (*"A reader needs no v1 spec for this block"*), the specs are heavily littered with undefined v1/XiangShan negative-delta references (`possible_load_violation`, `specialMode`, `youngCrossHead`, `waitStoreS2`, `mmioStout`, `staNukeQueryReq`, `preCommitPtr`, `EnsbufferWidth`, `DeqModule`, `MisalignBuffer`, `HybridUnit`).
4. **Prose Redundancy & Readability:**
   - Core rules (`sta_done` vacuity, `is_frag1 = 0` on stores, `sq_phys_idx` aliasing `vsq_id`, `nsLsElem = 2` for scalar stores, no-UnalignQueue) are restated 5–10 times across files with slight wording drift, which is the primary driver of the contradictions in Section 2. Enforcing a strict **single-home rule** (define once, cite concisely elsewhere) would shrink the spec by ~35% and prevent drift.

---

## 4. Hardware Implementation Friendliness (RTL Feasibility, Timing, Area & Power)

While the high-level architecture (virtual order queues + free-list physical cflow pools + bank-aligned `VLENB` beats) is conceptually strong, the detailed mechanisms specified here are **heavily optimized for a Python CL simulator and hostile to high-frequency RTL synthesis**:

| Hotspot | Spec Requirement | RTL Impact (Timing / Area / Complexity) |
|---|---|---|
| **1. Seven Single-Cycle 128-to-512-Entry Combinational Prefix Folds over Linked Lists** (`PSQ §3.8`, `Parent §3.4`) | Recompute 6 VSQ frontiers + `psq_cmt_ptr` combinationally over `VSQSize` (128 parity, 512 at VLEN=512) by aggregating per-entry linked lists of PSQ cflows in 1 cycle. | **Unsynthesizable as written.** Linked lists cannot be traversed combinationally in 1 cycle. Flattening requires a `PSQSize × VSQSize` (`64×128 = 8,192`) comparator crossbar + 128 reduction trees + **seven 128-bit rotating priority encoders** driving ROB commit, IQ scheduling, and LRQ wakes in one cycle. |
| **2. Single-Cycle Failed-Alloc → Serialized `replay_search` → Bulk Linked-List Free → Credit Update → Cross-Block W34** (`PSQ §3.1`, `PSQ §4 step 5`) | Inside one cycle after `write_addr` sees empty `psq_free_list`: serialize up to 3 `replay_search` scans, walk and free victim linked lists + window-cancel all entries in `(target, psq_resv_ptr]`, recompute `free_credits`/`eorn`, and fire W34 `replay_free`/`replay_kill`. | **Critical timing failure.** Serializing 3 associative searches + variable-length pointer chasing + bulk free + credit arithmetic + cross-module wakeup inside a single clock period is unbuildable at target O3 clock speeds (>2 GHz). |
| **3. Byte-Masked Partial Writes on Both VRF and IRF Across 3 Ports** (`Block §2.2`, `MergeBuffer §1.2`, `LoadUnit §3.6 #4`) | PhysRegFile must support per-byte write enables on `LoadPorts = 3` concurrent VRF write ports (`3 × 128b = 384b`, or `1,536b` at VLEN=512) AND `3 × 64b` IRF write ports, plus MergeBuffer first-arrival whole-register merge muxes. | **High SRAM/RF macro area & power penalty (~15–30% RF overhead).** Demands custom byte-enable bitcells/write-drivers on multi-ported regfiles plus wide `VLEN`-bit merge crossbars before every VRF write port. |
| **4. 8× Oversized `mask[VLEN]` & Redundant `old_vd[VLEN]` in MergeBuffer** (`MergeBuffer §2`) | Stores `mask[VLEN]` (128b) + `old_vd[VLEN]` (128b) per slot across 16 slots, even though a single uop has at most `MaxFlowNum = VLEN/8` (16) elements. | **Wastes 1,792 FFs at VLEN=128 (7,168 FFs at VLEN=512)** on unused mask bits alone, plus 112 unnecessary wire bits on `execute_vec_load` and `vec_exec_context`. |
| **5. 128-Entry Full-Instruction Shadow `NSQ`** (`Parent §2`, `§3.6`) | Every dispatched store (scalar & vector) allocates a holder in a 128-entry `state_nsq` storing full Instruction references / operand register IDs until `psq_cmt_ptr` passes. | **Massive area duplication (~10–15 Kb FFs).** Duplicates the store portion of the Issue Queue even though `psq_resv_ptr` already gates IQ scheduling. |
| **6. 6-Read-Port Two-Tenant PSQ `data` Array** (`PSQ §2`) | Overlays `elem_set` metadata inside `data[VLEN]` before STD arrives, requiring read-before-write hazard logic plus 6 concurrent read ports (3 forward + 1 drain + 1 VStd `elem_set` + 1 AMO `rs2`). | **Severe register-file/SRAM porting cost.** Adding 2 extra read ports and R-before-W bypass to a `64×128b` (up to `256×512b`) data array to save a tiny metadata table is a net area/power loss. |
| **7. Unbounded Single-Cycle Associative Scans** (`LRQ §3.5`, `VLQ §3.3`, `Parent §3.2 order 7c`) | (a) `LRQ §3.5` computes `lq_free_edge(lq_idx)` via a same-pass full scan of all 120 LRQ entries with "no counter"; (b) `VLQ §3.3` scans up to 120 (480 at VLEN=512) entries in 1 cycle; (c) `Parent §3.2 order 7c` clears 120 `state_pending_lq` entries by `rob_idx` comparison in 1 cycle. | (a) `120 × 120` associative scan when freeing multiple entries in one cycle; (b) 120–480-wide rotating prefix encoder; (c) 120 redundant `rob_idx` comparators when `lq_snap` range indexing is already available. |
| **8. Multi-Ported CAM & Age-Tree Power Hotspots** (`PSQ §3.3`, `RAW §3.3`, `RAR §3.2/§3.4`) | PSQ: 3×64-entry PA+64b-mask CAM + 3×64-way age tournament trees. RAW: 4×56-entry PA+64b-mask CAM + 4×56-way oldest-wins trees + 12 bypass comparators. RAR: 4×96-entry 16b CAM + 3×96-way age comparators. | High dynamic switching power per cycle; RAW P1 (CAM + 56-way oldest-wins + 4-way merge) will be tight to close in 1 cycle at high frequency. |

---

## 5. Architectural Improvement Suggestions (Performance & Hardware Cost)

### Performance Improvements

1. **Unblock Vector Throughput Bottlenecks (`VLoadPorts`, `FlowIssueRate`, `DcacheWritePorts`):**
   - Currently `VLoadPorts = 1` serializes dispatch of *both* vector loads and vector stores (an `LMUL=8` instruction takes 8 cycles just to dispatch), `FlowIssueRate = 1` serializes scattered/strided cflows to 1/cycle (16–64 cycles per uop), and `DcacheWritePorts = 1` caps store drain at 1 beat/cycle (16–64 cycles per uop, starving NSQ credit recovery).
   - **Recommendation:** Decouple vector dispatch width from `VLoadPorts` (allow 2–4 vector uops/cycle dispatch to match `LoadInsertPorts`/`StoreInsertPorts = 4`). Increase `DcacheWritePorts` to 2 (or coalesce same-line beats across adjacent unit-stride uops at drain). Allow `FlowIssueRate = 2` on `VLoadPorts`/`VStoreAddrPorts` (or dual-bank coalesce) for strided/indexed workloads.
2. **Eliminate `C_FF` Head-of-Line Blocking via Direct `write_data` Wakeup Broadcast:**
   - Currently `C_FF` waits on the prefix pointer `data_ready_frontier`, which pins behind *any* older store awaiting data (e.g., an older FP-divide store, an unresolved AMO, or an NC SC whose `dataValid` never sets until post-commit drain).
   - **Recommendation:** Broadcast the `(tid, vsq_id)` of completing `write_data` calls (≤ 3/cycle, mirroring W14 `mdp_wakeup`) directly to LRQ `C_FF` waiters matching `block_ref == vsq_id`, retaining `data_ready_frontier`/`drain` only as a safety backstop. This eliminates false head-of-line stalls on store-to-load forwarding with minimal hardware cost (sharing or mirroring the W14 comparator fabric).
3. **Avoid Pipeline-Stalling Cacheable s3 Park Loops (`LoadUnit §3.5`):**
   - Holding `hold.park` in s3 stalls an entire LoadUnit pipeline lane while waiting for D-Cache acceptance and forces continuous per-cycle RAR/PSQ re-queries.
   - **Recommendation:** Treat cacheable PA-read non-accept uniformly with NC non-accept (`C_DM` in LRQ with `dcache_load_pa_rdy[bank]` ready-gating), freeing the LoadUnit pipeline lane for independent loads and eliminating `hold.park` and RAR `requery` completely.

### Hardware Cost & RTL Simplicity Improvements

4. **Eliminate Byte-Masked VRF/IRF Writes at Zero Net Flip-Flop Cost in MergeBuffer (Highest-ROI Change):**
   - **Key Insight:** `MergeBuffer §2` *already* stores `old_vd[VLEN]` (128b) in every slot (`16 × 128b = 2,048` FFs).
   - **Recommendation:**
     - Reuse that exact `VLEN`-bit slot register as the **in-place gather data buffer**: at `vec_exec_context`, initialize it with the policy fill (`old_vd` / `vma` ones / `vta` ones); as cflow beats arrive, merge their bytes directly into the MergeBuffer slot; on completion, perform **one ordinary whole-register VRF write** via WriteBack.
     - **Savings:** **0 extra data FFs**; eliminates **3 concurrent byte-masked VRF write ports** on PhysRegFile; deletes `state_vrf_write_q` (**−453 FFs**); deletes `dst_initialised_set` (W22) and `VLQ.dst_initialised`; simplifies fault/truncation rollback (no dirty partial writes in VRF to scrub).
     - Simultaneously shrink `mask[VLEN]` to `mask[MaxFlowNum]` (`16b` vs `128b` at VLEN=128): **saves 1,792 FFs at VLEN=128 (7,168 FFs at VLEN=512)** and cuts `vec_exec_context` bus width by 112 bits.
     - For scalar line-crossing loads, add a tiny 4-entry `SplitAccumBuffer` (`4 × 64b = 256` FFs) to merge low+high halves before a single ordinary IRF write—eliminating byte-masked write enables from the entire Integer Physical Register File as well.
5. **Replace Linked-List + Combinational Crossbar Frontiers with Per-VSQ Summary Counters & Incremental Pointer Advance:**
   - Add small 5-bit per-VSQ-entry counters (`alloc_cnt`, `addr_valid_cnt`, `data_valid_cnt`, `raw_settled_cnt`, `drained_cnt`) updated incrementally at `write_addr`/`write_data`/settle/pop/stale edges (~3.2 Kb FFs total for 128 entries).
   - Every frontier predicate becomes an O(1) equality check (`addr_valid_cnt == psLsElem_latched`, etc.), completely eliminating the `64 × 128` PSQ-to-VSQ crossbar.
   - Deduplicate `retire_ready` and `visibility` onto one shared ready-bit plane and cap frontier pointer advance to 4–8 entries/cycle (matching `StoreInsertPorts`/`commitWidth`) instead of a 128–512-wide single-cycle rotating prefix scan.
   - Pipeline `replay_search` + replay-free across 2 cycles (Cycle N: detect PSQ-full + select victim; Cycle N+1: free victim + retreat `psq_resv_ptr` + fire W34) instead of cramming 3 serialized searches + bulk linked-list frees into 1 cycle.
6. **Eliminate the 128-Entry Shadow `NSQ` by Keeping Un-Admitted Stores in IQ (or Using a Small 16-Entry Replay Buffer):**
   - `psq_resv_ptr` already prevents un-admitted stores from issuing out of the IQ. Keeping stores resident in the IQ until `psq_cmt_ptr` passes (or buffering only the ≤16 replay-evicted uops in a compact replay buffer) eliminates a redundant 128-entry full-instruction shadow array (~10–15 Kb FFs).
7. **Eliminate PSQ `data_only` Parks & Two-Tenant `data` Buffer:**
   - Keep vector `vs_value` in `vstd[VStdEntries]` until `cflow-arrived` (removing vector `form=park` completely) and move scalar early STD into a dedicated 4-entry `EarlySTDBuffer` (`4 × 64b = 256` FFs).
   - Store `elem_set` (or compact bank-to-element index) in a small dedicated metadata array (or derive directly from `bank_map` + base offset for affine modes), removing 2 read ports and the read-before-write hazard from PSQ `data[]`.
8. **Replace `LRQ` 120×120 `lq_free_edge` Scan with a 5-Bit Per-VLQ Counter & Use `lq_snap` for `state_pending_lq` Squash:**
   - Storing a 5-bit `live_cflow_cnt` on each VLQ entry (`120 × 5b = 600` FFs) eliminates the 120×120 associative `lq_free_edge` scan in LRQ §3.5.
   - Clearing `state_pending_lq[tid][lq_idx]` using VLQ's `[lq_snap, enq_ptr)` index range eliminates 120 `rob_idx` comparators and `rob_idx` storage in `Parent §3.2 order 7c`.
9. **Bank `RAW` and `RAR` CAMs by `paddr[7:6]` (4 Banks):**
   - Partitioning the 56-entry RAW CAM (4×14) and 96-entry RAR CAM (4×24) by low cache-line address bits reduces CAM comparison power by ~4× and cuts the RAW P1 oldest-wins tournament tree depth by 2 logic levels.

---

## 6. Prioritized Remediation Roadmap

1. **P0 (Correctness Blockers — Fix Before Implementation):**
   - Rewrite `SEW != EEW` vector participation, `vma_mask` slicing, register byte offset, and trap `vstart` formulas around `eff_eew` (FC-1).
   - Fix PSQ empty-search window cancel from `(W, psq_resv_ptr]` to `[W, psq_resv_ptr]` (FC-2) and add cross-thread fallback or per-thread PSQ quota for SMT (FC-3).
   - Remove vector PSQ `data_only` parks (fixing FC-4 & C4) and unify cross-line scalar store link/drain order to low-line-first (FC-5 & C1).
   - Resolve `RAR §3.4` vs `§4` same-cycle release contradiction (C2), `Block §0 I11` vs `§3.8` post-commit IO fault contradiction (C3), and `cbo.zero` `write_data` drain deadlock (C5).
   - Add `VSQ.set_executed` fault fire in `StoreUnit §3.2 #4` (FC-8), add `uopNum` + `uop_idx`-keyed finality and `fs_idx` return wire for `MergeBuffer`/`ROB` (FC-9), add `fault_settled` state & s3 drop row for split loads (FC-10), fix `dcache_load_pa_cancel` contract & late-echo aliasing (FC-6), and align squash credit return with actual PSQ slot free (FC-7).
2. **P1 (Spec Consistency & Cleanliness):**
   - Resolve all remaining contradictions (C6–C18): fix I5 multi-call carve-out in `StoreSetCL`, fix `MergeBuffer §5` stale WriteBack claim, fix `TestbenchInjection` (`sre_id`, `st_addr_ready` sampler, `tlbi_inv` order, `write_addr` `priv`), reconcile `W1`→`W1a`–`W1g` references, restore/remove missing `Block §7–§8` and sub-block `§6` refs, fix `Parent §1.2a`/`§3.7` numbering, `VSQ §3.1 #2` field count, `MergeBuffer §2` bit table, and scrub `Q-36(a)`/`D1`.
3. **P2 (Hardware Cost & Performance Upgrades):**
   - Convert MergeBuffer to in-place gather using existing `old_vd` storage + shrink `mask[VLEN]` → `mask[MaxFlowNum]` + add 4-entry scalar `SplitAccumBuffer` to eliminate byte-masked VRF/IRF writes.
   - Replace PSQ linked-list combinational folds with per-VSQ summary counters, pipeline `replay_search`, add `write_data` `vsq_id` wakeup for `C_FF`, replace `lq_free_edge` scan with 5-bit VLQ counters, and widen vector dispatch / `DcacheWritePorts`.
