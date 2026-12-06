# LSQv2 Specification Set — Consolidated Independent Architecture & Specification Review

**Target:** `src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2*.md` (15 files, 4,193 lines)
- `LSQv2_Block_Spec.md` (764 lines)
- `LSQv2_LSQParentCL_SubBlock_Spec.md` (342 lines)
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (384 lines)
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (265 lines)
- `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (223 lines)
- `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (277 lines)
- `LSQv2_LoadQueueRAR_SubBlock_Spec.md` (187 lines)
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (192 lines)
- `LSQv2_LoadUnit_SubBlock_Spec.md` (305 lines)
- `LSQv2_StoreUnit_SubBlock_Spec.md` (285 lines)
- `LSQv2_VectorLSQ_SubBlock_Spec.md` (208 lines)
- `LSQv2_MergeBuffer_SubBlock_Spec.md` (198 lines)
- `LSQv2_StoreSetCL_SubBlock_Spec.md` (192 lines)
- `LSQv2_LQSupport_SubBlock_Spec.md` (168 lines)
- `LSQv2_TestbenchInjection_Spec.md` (203 lines)

**Review Date:** 2026-12-06  
**Scope:** Consistency, clarity, self-containment, logical coherence, functional correctness, hardware implementation friendliness (RTL/PPA), and architectural improvement proposals (performance and hardware cost).  
**Independence Guarantee:** Conducted strictly from `src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2*.md`. No prior review reports in `docs/reviews/` and no files under `src/cpu/pyo3/docs/block_spec_cl/` were read.

---

## 1. Executive Summary & Overall Verdict

| Assessment Dimension | Verdict | Summary |
|---|---|---|
| **Architectural Vision** | **Strong** | Per-uop virtual queues (VLQ/VSQ) decoupled from cflow-granular physical pools (LRQ/PSQ), credit-metered NSQ parking with over-reserve headroom, unified 64 B line+bitmap forwarding, AMO-DRAIN via pre-own-reserve `sq_snap`, and structural TLBI freshness form a clean, well-motivated foundation. |
| **Functional Correctness** | **Not Sign-Off Ready (8 Critical Bugs)** | Eight concrete functional bugs cause silent data corruption, livelock, deadlock, or RVV 1.0 / RVWMO memory-ordering violations — most severely: non-power-of-two `VLQSize` modulo wrap-around corruption (**F1**), 64 B-masked `line_paddr` breaking 87.5% of cacheable 8 B LR/SC pairs (**F2**), broken `data_only` park-reuse-in-place bank alignment (**F3**), inverted `StoreUnit` fault arm (**F4**), RVV 1.0 `vleff`/`vlsegff` violations (**F5**), premature RAW settle pulses allowing stale loads to retire ahead of deferred/held nukes (**F6**), STD park-first deadlocking on stale/Nacked stores (**F7**), and AMO STD-before-STA releasing load half before `link_head` exists (**F8**). |
| **Cross-File Consistency** | **Moderate-Low (9 High / 12 Medium Conflicts)** | Multiple direct contradictions persist across specs on `data_ready` vs. `addrValid` under TLBI, `redirect_clean` async free vs. `allocated`, Sbuffer (`sbuf_empty`) in-scope vs. out-of-scope, NC store RAW vacuity, SC placeholder vs. real PSQ entry, StoreSet training on RAR, and Parent W-row caller/callee directions. |
| **Clarity & Self-Containment** | **Moderate** | Heavy cross-file repetition of invariants blurs single-source authority when edits drift; several consumed interfaces lack declared producers (`StoreUnit` `priv` input, `Parent` `sbuf_empty` input), and dangling references remain (`sub-block §6`, `Block §0 V10`, `Block §7–§8`, `VLQ §4.3 Cycle 3`). |
| **Hardware Implementation Friendliness** | **Mixed (Key RTL Bottlenecks)** | Hashed CAMs in RAR/RAW, free-list decoupling, direct partial VRF writes, and bank-aligned `VLENB` beats are RTL-friendly. However, 7 single-cycle 128–512-entry prefix folds over linked lists, a `VSQSize × VSQSize` age matrix, non-power-of-two `mod 120` / `mod 3` indexing, two-tenant PSQ data buffers, 120-entry CAM scans for `lq_free_edge`, and 1-wide vector/drain choke points create severe PPA and IPC bottlenecks. |

---

## 2. Critical Functional Correctness Bugs (Must-Fix Before Implementation)

### F1 [CRITICAL — Silent Data Corruption]: Non-Power-of-Two `VLQSize` (120 / 24 / 60 / 12) Breaks Modulo-`2^m` Extended Pointer Wrap-Around
* **Locations:** `Block §2` (L143–144, L194, L289), `VLQ §1` (L36–40), `VLQ §2` (L88–89), `VLQ §3.3` (L115).
* **Defect:** The specification simultaneously requires:
  1. `state_enq_ptr` and `state_deq_ptr` are modulo-`2^m` extended counters in `LQIdW = IdxW(VLQSize / NumEnabledThreads) + 2` space (`m = 9`, modulus `512` at parity `VLQSize = 120`; `m = 6`, modulus `64` at minimal `VLQSize = 24`; `m = 8`, modulus `256` at `N = 2`, depth `60`), compared using Block §0's sign-of-subtraction predicate `MSB((a − b) mod 2^m)`.
  2. Physical VLQ array slot indexing is `ptr mod (VLQSize / NumEnabledThreads)` (`VLQ §1:40`, `§2:89`).
* **Failure Proof:** Because `120 = 2³·3·5` and `24 = 2³·3` have odd prime factors, the ring depth never divides `2^m`:
  * At parity (`VLQSize = 120`, `m = 9`): `512 mod 120 = 32 ≠ 0`.
  * Suppose `state_deq_ptr = 480` (physical slot `480 mod 120 = 0`) and `state_enq_ptr = 511` (physical slot `511 mod 120 = 31`) — only **31 of 120** entries are occupied.
  * On the next load dispatch, `state_enq_ptr` wraps `(511 + 1) mod 512 = 0`. Its physical slot is `0 mod 120 = 0` — **skipping slots `32..119` and silently overwriting the live oldest load entry at slot `0`!**
  * The same discontinuity occurs at every stated tier: `64 mod 24 = 16` (minimal), `256 mod 60 = 16` (`N = 2` parity), `1024 mod 240 = 64` (`VLEN = 256`), and `2048 mod 480 = 128` (`VLEN = 512`).
  * Conversely, wrapping `ptr` at a multiple of `120` (e.g., `480`) breaks Block §0's sign-of-subtraction predicate across the `479 → 0` boundary: `(0 − 479) mod 512 = 33`, MSB = `0` (claiming `0` is older than `479` instead of younger).
* **Fix:** Change `VLQSize` to a power of two at every tier: **`VLQSize = 128` (parity), `32` (minimal), `256` (`VLEN = 256`), `512` (`VLEN = 512`)**. This makes `2^m` an exact multiple of the partition depth, eliminates hardware `mod 120` dividers, aligns slot indexing to low `LQIdxW` bits, and expands legal `NumEnabledThreads` to include `16` at parity.

---

### F2 [CRITICAL — Livelock & False SC Success]: Cacheable SC Compares 8 B Reservation Set Against 64 B-Masked `PSQ.line_paddr`
* **Locations:** `PSQ §2` (L128) vs. `StoreUnit §3.4 #3` (L197) & `Block §6.3a` (L670).
* **Defect:**
  * `PSQ §2:128` defines `line_paddr = paddr & ~63` (the low 6 bits are masked to zero).
  * `StoreUnit §3.4 #3:197` computes the cacheable SC verdict as `rsv.valid ∧ same_set(rsv.addr, first_byte_entry.line_paddr) ∧ is_after(vsq_entry.rob_idx, rsv.rob_idx)` with `LRSCReservationSetSizeExp = 3` (8 B granularity, comparing bits `[PAW-1:3]`). It falsely claims: *"`first_byte_entry.line_paddr` carries the full unmasked byte PA (LoadUnit §3.2 #1)."* — mistakenly citing the load-side `LRQ.resolved_addr.line_paddr` rather than PSQ's masked field.
* **Failure Trace:** Because `PSQ.line_paddr[5:3]` is always `3'b000`:
  * **87.5% of valid cacheable LR/SC sequences** (any address with cache-line offset `8..63`) have `rsv.addr[5:3] ≠ 3'b000`, so `same_set` returns `False` and SC **livelocks unconditionally**.
  * An `LR` to offset `0` followed by an `SC` to offset `8..56` in the same 64 B cache line **falsely succeeds** despite targeting a different 8 B reservation set.
* **Fix:** Reconstruct the exact physical byte address at zero hardware cost from `vaddr[5:0]` (invariant across 4 KB translation): `sc_paddr = first_byte_entry.line_paddr | (first_byte_entry.vaddr & 63)` (or store unmasked `paddr` in PSQ and mask `[5:0]` at forwarding/RAW match sites). Fix the erroneous `LoadUnit §3.2 #1` citation in `StoreUnit §3.4 #3`.

---

### F3 [CRITICAL — Silent Store Data Corruption]: PSQ `data_only` Park-Reuse-in-Place Leaves Unaligned Register-Order Bytes in Bank-Aligned Buffer
* **Locations:** `PSQ §0` (L22), `PSQ §2` (`data` row, L131), `PSQ §3.2` (L204), `StoreUnit §3.3 #1` (L170), `StoreUnit §3.5 #2` (L205).
* **Defect:**
  * `PSQ §0` mandates: *"Buffer byte `n` is hard-aligned to dcache bank `n`."*
  * When STD arrives before STA (`form = park`), addresses and bank alignments are unknown, so `vs_value[VLEN]` is parked in architectural register byte order (bytes `0..VLENB−1`).
  * Yet `PSQ §2:131` specifies: *"**Park-reuse tenancy inversion:** a park-reused entry already holds parked data (`dataValid` on reuse). `write_addr` writes no element set into it (§3.1), and no STD routing reads its set. **Vector reuse order:** the first unallocated cflow reuses the park in place with no element-set write. Parked bytes route out after `write_addr` writes the other entries' element sets."*
* **Failure Trace:**
  1. For any scalar store with `paddr % VLENB ≠ 0`, or any vector store with non-identity element-to-bank mapping (unaligned base, strided, indexed, or segment), keeping raw `vs_value[VLEN]` in place with `dataValid = True` places **un-rotated architectural bytes into the wrong dcache banks**, silently corrupting both store-to-load forwarding and D-Cache drain.
  2. Even if cflow 0 rotated its bytes into bank order during cflow 0's `write_addr`, doing so overwrites `vs_value[VLEN]` **before cflows `1..psLsElem−1` arrive** (which stream in over `psLsElem − 1` later cycles at `FlowIssueRate = 1`), destroying the store data for all remaining cflows.
  3. Conversely, if cflow 0 leaves `vs_value` un-rotated until the last cflow arrives, marking it `dataValid = True` on reuse exposes raw un-routed bytes to forwarding and drain.
* **Fix:** Never mark a `data_only` park `dataValid = True` on in-place reuse. Keep the `data_only` slot strictly as a read-only source buffer until all `psLsElem` real cflows are allocated and rotated into bank-aligned buffers, then free the `data_only` slot — or better, move pre-STA data staging out of PSQ into a dedicated small early-STD buffer (see §7 Recommendation R2).

---

### F4 [CRITICAL — Deadlock & Garbage Forwarding]: `StoreUnit §3.2 #4` Fault Arm Is Logically Inverted
* **Location:** `StoreUnit §3.2 #4` (L161).
* **Defect:** The specification reads:
  > *"If the faulting cflow's mask is non-empty, its slot carries `has_exception:0` and `nack:0` and counts as a Hit landing for #1c. In the degenerate empty-mask case (TLB fault or NC/MMIO atomic), issue `write_addr(has_exception=True)` with translated-so-far fields and never fire `mark_store_addr_ready`. ... Fire no RAW or LFST call: PSQ §3.4 treats `has_exception` as vacuously `raw_check_complete`..."*
* **Failure Trace:** Every real faulting cflow (TLB page fault, s0 vector/AMO misalignment, NC/MMIO atomic) has a **non-empty** active byte mask (masked-off elements never form cflows). Implementing the text literally:
  1. Writes `has_exception = 0` and `addrValid = 1` with an untranslated/garbage `line_paddr`, allowing younger loads to speculatively forward garbage data.
  2. Fires `mark_store_addr_ready` on a faulting store, prematurely waking `C_MA` waiters.
  3. Suppresses the RAW call while `has_exception = 0`, leaving `raw_check_complete == False` forever and **deadlocking `visibility` and `retire_ready`**.
* **Fix:** Unconditionally issue `write_addr(has_exception=True, nack=False)` (with `addrValid = False`, firing neither RAW nor `mark_store_addr_ready`) for every faulting store cflow (TLB fault, s0 misalignment, NC/MMIO atomic), regardless of byte-mask non-emptiness.

---

### F5 [CRITICAL — RVV 1.0 ISA Violation & Register Corruption]: Fault-Only-First (`vleff` / `vlsegff`) Trap Rule and Out-of-Order Sibling Writeback
* **Locations:** `MergeBuffer §3.2 #5` (L139), `MergeBuffer §3.4 #1–#3` (L155–161), `Block §0` (`vl_eff`, L22).
* **Two Distinct Architectural Bugs:**
  1. **Incorrect trap condition vs. RVV 1.0 §7.7:** `MergeBuffer §3.4 #2` traps when `fault_elem == e_first` (the minimum *active* element `≥ vstart`), while `Block §0:22` still defines `vl_eff` using uop-local `e0` (contradicting `MergeBuffer §3.4 #2`). Under **RVV 1.0 §7.7**, a fault-only-first load traps **only if element index `0` faults** (`fault_elem == 0` with `vstart == 0` and element `0` active). If element `0` is masked off (`v0[0] == 0`) or `vstart > 0`, a fault on `e_first > 0` **must not trap** — it must truncate `vl` to `fault_elem` (and keep execution going).
  2. **Architectural destination register corruption from per-uop out-of-order completion:**
     * **`vlseg<nf>e<eew>ff.v` (`SEGMENT` + `fof`):** Uop 0 (`field_idx = 0`) and Uop 1 (`field_idx = 1`) share the same element indices `0..VLEN/EEW−1`. If a page boundary splits element `m`'s fields so Uop 0 succeeds on elements `0..k` (`k ≥ m`), completes first, writes `vd+0`, and frees its MergeBuffer slot before Uop 1 faults at element `m`, then `vl` truncates to `m`, **but Uop 0 already overwrote elements `m..k` of `vd+0` and freed its slot**. Because Uop 0 is older than Uop 1, Commit's tail-uop non-commit cannot undo `vd+0` — corrupting `vd+0` under both `vta = 0` and `vta = 1`.
     * **Multi-uop `vleff.v` (`LMUL ≥ 2`) with `vta = 1`:** If Uop 1 (on mapped page `P+1`) completes before Uop 0 faults on unmapped page `P`, `MergeBuffer §3.4 #3` states: *"For agnostic tail (`vta = 1`), no squash or non-commit occurs."* Thus `vd+1` commits with **speculatively loaded memory bytes from page `P+1`** instead of undisturbed or all-1s — violating RVV 1.0 §3.4.3 / §7.7 and leaking memory past the fault boundary.
* **Fix:**
  1. Change the `fof` trap condition to `fault_elem == 0` (which also eliminates the entire `e_first` and `ctx_arrived` finality-gate complexity in `instr_fault_state`) and align `Block §0:22`.
  2. For `fof` instructions, defer `create_vec_load` / slot release until `vl_new` is finalized (serialize `fof` uop completions in `uop_idx` order for non-segment `fof`, and synchronize across all fields of each chunk for `SEGMENT` `fof`), and enforce tail-policy restoration / non-commit for both `vta = 0` and `vta = 1` whenever a younger uop wrote speculative data past `vl_new`.

---

### F6 [CRITICAL — RVWMO Silent Data Corruption]: Premature RAW Settle Pulse Allows Violating Loads to Commit Before Deferred/Held Nukes Fire
* **Locations:** `RAW §1.3` (`settle_sta_pulse`, L74), `RAW §3.3 #4–#5` (L148–149), `RAW §4` (L176), `Parent §3.5` (L245–252), `VSQ §3.2 #1b` (L137).
* **Defect:** `RAW §1.3:74` and `RAW §4:176` emit `settle_sta_pulse` / `settle_deferred_pulse` unconditionally at `N+3`, explicitly including cycles where a violating thread's nuke lost cross-thread round-robin and was deferred into `deferred[tid]` (firing at `N+4` to `N+3+NumEnabledThreads−1`), or where `violation_signal` is sticky-held waiting for `violation_ack` on an earlier violation (`Parent §3.5`).
* **Failure Trace:**
  1. At cycle `N`, Thread 0 store `S0` and Thread 1 store `S1` enter RAW P0. Thread 1 load `L1` (younger than `S1`) already completed with stale data at `N+1`.
  2. At `N+3`, Thread 0 wins round-robin on `nuke_out`; Thread 1's nuke for `L1` latches into `deferred[1]`. **Yet `settle_sta_pulse` fires at `N+3`, setting `raw_check_settled = True` for `S1`.**
  3. At `N+4`, `S1` sees `retire_ready` passed and **retires at Thread 1's ROB head**. With `commitWidth ≥ 2` (or with `N ≥ 3` threads delaying `deferred[1]`, or in single-thread when `violation_signal` is sticky-held by an earlier un-acked RAR/RAW violation), **`L1` retires architecturally with stale data before `deferred[1]` / `violation_signal` is acknowledged and squashed.**
* **Fix:** Gate retirement / `retire_ready` for thread `tid` on **`¬deferred[tid].valid ∧ ¬parent_violation_pending[tid]`** (or withhold `raw_check_complete` until any detected nuke from that channel has been acknowledged into the redirect register).

---

### F7 [CRITICAL — Permanent Store Deadlock]: STD Park-First Check Reads `cflow-resident` Instead of Chain Arrival, Stranding Parked Data on Stale/Nacked Stores
* **Locations:** `StoreUnit §3.3 #1` (L170), `StoreUnit §3.5 #2` (L205), `PSQ §1.2` (L71), `PSQ §3.2` (L204).
* **Defect:** Before routing store data, both scalar STD (`StoreUnit §3.3 #1`) and VStd (`StoreUnit §3.5 #2`) read parent-published `cflow-resident`: *"If the chain is null or partial, take one PSQ data-only park."* However, `PSQ §1.2:71` defines `cflow-resident` as `sta_done ∧ addr_arrived_cnt == psLsElem_latched ∧ every cflow real ∧ none stale or Nacked`.
* **Failure Trace:**
  1. Store `S` finishes STA (`addr_arrived_cnt == psLsElem_latched`), allocating all its PSQ slots, with at least one cflow taking a TLB Nack (`nack:1`) or a subsequent TLBI `mark_stale` (`no_valid_translation = True`).
  2. `cflow-resident` is therefore `False`.
  3. STD arrives, reads `cflow-resident == False`, and parks `vs_value` in a `data_only` PSQ entry.
  4. `PSQ §3.9` resolves the Nacked/staled cflow via entry-driven re-translation — which **never re-runs `write_addr` and never triggers `PSQ §3.2` release event (a) (STA-consumed)**.
  5. **The `data_only` park is stranded forever, the real PSQ entries never become `dataValid`, and `S` permanently deadlocks at the drain cursor / ROB head.**
* **Fix:** Gate STD park-first on **chain arrival only** (`sta_done ∧ addr_arrived_cnt == psLsElem_latched`), independent of `no_valid_translation`. Because `vaddr`, `bank_map`, and `elem_set` are already written in Nacked/staled PSQ entries (`PSQ §1.1`), STD can route directly into them without parking.

---

### F8 [CRITICAL — Deadlock / Crash]: AMO STD-Before-STA Sets `amo_std_done` While `VSQ.link_head` Is Still `None`
* **Locations:** `Parent §3.7 #4` (L286), `LoadUnit §3.3 #1` (L183), `StoreUnit §3.3 #3` (L176–178).
* **Defect:** `Parent §3.7 #4` sets `amo_std_done = True` when the AMO SQ half's STD accept transits parent routing — **even if SQ STA has not yet run** (so STD took `form = park` with `VSQ.link_head == None`, or even Nacked on an empty PSQ free list).
* **Failure Trace:** When all strictly older stores have already drained (`drain_frontier ≥ sq_snap`) and `amo_std_done == True`, the AMO load half passes `C_ST` at LoadUnit s2, reads D-Cache, completes at s3, and fires `amo_old_value(tid, vsq_id, data, size)`. Per `StoreUnit §3.3 #3`, `old` is consumed on arrival and never stored, and StoreUnit resolves `entry_id` from `VSQ.link_head` to read `rs2` and write `new = f(old, rs2)`. Because SQ STA has not yet landed, **`link_head == None` — losing `old` permanently and deadlocking the AMO.**
* **Fix:** Gate LoadUnit s2's AMO load half on **`amo_std_done ∧ sq_half_psq_resident`** — specifically, the SQ half's real PSQ entry is allocated AND has captured `rs2` (`sta_done ∧ data_arrived` on the real entry, never on a Nacked or pre-STA park).

---

## 3. High-Severity Consistency, Coherence, & Race Defects

### F9 [HIGH — Race Condition]: NC SC VSQ Deallocation Races Against Buffered `W42 nc_sc_verdict`
* **Locations:** `PSQ §3.5` (L275), `VSQ §2` (L97), `VSQ §3.2 #1a` (L125), `StoreUnit §3.4 #2` (L194–195).
* **Defect:** On an NC SC `StoreDCacheResp`, `PSQ §3.5` fires `W37 clear_resp_pending` (triggering VSQ FREE/DEALLOC) and `W42 nc_sc_verdict` in the same pass. `W42` buffers into StoreUnit Layer 1 and executes on cycle `N+1`, where `StoreUnit §3.4 #2` reads `VSQ.dest_phys_reg` and `VSQ.dest_release_pending` before calling `W45 clear_sc_verdict_pending`. Because neither `sc_verdict_pending` nor `dest_release_pending` gates VSQ FREE/DEALLOC (`VSQ §2:97`), a same-cycle or next-cycle `enq_alloc` can recycle the VSQ slot and overwrite `dest_phys_reg` / clear `dest_release_pending` before StoreUnit consumes `W42` — writing the SC result (`0`/`1`) to the wrong register and leaking the held register.
* **Fix:** Gate VSQ FREE/DEALLOC on `¬sc_verdict_pending` (or carry `dest_phys_reg` on `W42` and hold `dest_release_pending` until `W45`).

### F10 [HIGH — Underspecified / Broken Bypass]: RAW P0 Same-Pass Bypass Omits PA/Mask Matching & `need_enqueue`/`¬nacked` Guard
* **Locations:** `RAW §3.3 #1–#2` (L139–144).
* **Defect:** `RAW §3.3 #1` states P0 checks `req.tid == S.tid` and `is_after(req.sq_snap, S.vsq_id)` on pending `register` requests and sets the `p0` bypass bit indexed by `allocate_slot(offset)`, while `RAW §3.3 #2` states that when the `p0` bypass bit is set, it *"replaces both CAM terms"* (`violation_match` and `overlap_match`).
  1. Neither step specifies evaluating `violation_match(S.key, gen_partial_paddr_raw(req.paddr))` and `overlap_match(S.byte_present, req.byte_present)` in P0 — which is required because the CAM is invisible until `N+2`. Without them, every same-cycle load triggers a false nuke.
  2. Indexing the bypass mask by `allocate_slot(offset)` without gating on `need_enqueue ∧ ¬nacked` (and using the *allocated* offset rather than the raw request lane index when an earlier lane had `need_enqueue == False`) mis-indexes slots.
* **Fix:** Explicitly specify in `RAW §3.3 #1` that P0 evaluates `need_enqueue ∧ ¬nacked ∧ req.tid == S.tid ∧ is_after(req.sq_snap, S.vsq_id) ∧ violation_match(...) ∧ overlap_match(...) ∧ (req.vsq_ref ≠ S.vsq_id)` using the request's actual allocated slot index.

### F11 [HIGH — Three-Way Contradiction]: `data_ready` Frontier vs. `addrValid` Under TLBI Staleness
* **Locations:** `PSQ §3.8` (L309), `PSQ §2` (L142), `Block §0` (`addrValid`, L29), `Block §3.6` (L490).
* **Contradiction:**
  * `PSQ §3.8:309` defines `data_ready` using `allValid = addrValid ∧ dataValid`, yet claims: *"**Persists through TLBI staleness:** `mark_stale` clears neither `addr_arrived_cnt` nor `dataValid`, so the strengthened data-arrival fact stays true through a §3.9 stale mark."*
  * `PSQ §2:142` states `addrValid` is **cleared by `mark_stale`** — which immediately makes `allValid = False`, falsifying persistence through TLBI staleness.
  * `Block §0:29` contradicts `PSQ §2:142` by stating *"Only `redirect_clean` clears [`addrValid`]."*
  * `Block §3.6:490` defines `data_ready` using `dataValid` alone (without `addrValid`).
* **Fix:** Define `data_ready` in `PSQ §3.8` using `sta_done ∧ addr_arrived_cnt == psLsElem_latched ∧ dataValid` (matching `Block §3.6`), and reconcile `Block §0:29` with `PSQ §2:142` on `addrValid` clearers.

### F12 [HIGH — Contradictory Squash/Credit Accounting]: `PSQ §3.7` `redirect_clean` Clears `allocated` at Mark While Free Is Async, Plus `canWB` Squash Conflict
* **Locations:** `PSQ §2` (L118, L138), `PSQ §3.4` (L247), `PSQ §3.7` (L291–293), `Parent §3.2 order 3` (L185), `Block §0 I4` (L61).
* **Contradictions:**
  1. `PSQ §3.7:291` clears `allocated` immediately at `redirect_clean` while keeping physical slot return asynchronous ("free-without-drain arm") — directly contradicting `PSQ §2:118,138` (*"Free list holds exactly the unallocated ids"*) and leaving no per-slot flag (`cancel_marked`) to identify which unallocated slots still need to return to `psq_free_list` and be counted in `k`.
  2. `Parent §3.2 order 3:185` says a canceled STA'd uop returns `+1` per allocated entry *"on the normal drain free"* — impossible, because canceled uops never hold `canWB` and never drain.
  3. `PSQ §3.4:247` states *"**Squash safety:** a squash of a marked [`canWB`] uop is safe... The entries are freed by §3.7's arm."* This directly contradicts `PSQ §3.7:293` (*"A `canWB` entry inside the range is a hard raise"*) and `Block §0 I4` (`squash ∩ canWB = ∅`).
  4. `PSQ §2:118` claims `psq_free_list` is *"Empty exactly when `free_credits` stands at the over-reserve floor"* — mathematically false both because unallocated dispatch reservations decrement `free_credits` without popping `psq_free_list`, and because `data_only` parks pop `psq_free_list` without moving `free_credits`.
* **Fix:** Uncommitted squashed PSQ entries have no `canWB` and no outstanding D-Cache drain beats (`resp_pending == False`). Free them cleanly via `free(mask)` (draining at `free_width`/cycle) using a dedicated `cancel_marked` bit (or directly in `redirect_clean`), pay the exact conserving credit return once (`nsLsElem_resv` if `¬sta_nsLsElem_written`, else `psLsElem_latched`), and delete the contradictory `PSQ §3.4:247` sentence.

### F13 [HIGH — Missing Edge & Classification Conflict]: Cacheable SC Omits `set_executed` and Is Misclassified as a Placeholder
* **Locations:** `StoreUnit §3.4 #2` (L190–193) vs. `StoreUnit §3.2 #1c` (L158) & `Block §6.3`; `Block §0` (`canWB`, L51) & `Parent §3.3` (L209) vs. `VSQ §3.6`.
* **Defect:**
  1. `StoreUnit §3.4 #2` cacheable SC actions (a)–(c) omit calling `VSQ.set_executed`, even though `StoreUnit §3.2 #1c` defers cacheable SC's `set_executed` to `§3.4 #2` and `Block §6.3` proves SC `set_executed` cannot collide with AMO `set_executed`. Without `set_executed`, cacheable SC can never pass `VSQ §3.2 #1b` conjunct 1.
  2. `Block §0:51` and `Parent §3.3:209` still read *"For SC and fence placeholders, 'executed' is `barrier_processed`"*, contradicting `VSQ §3.6`, `Block §6.3`, and `StoreUnit §3.4` (where SC is a real PSQ entry using `sc_verdict_pending` + `set_executed`, never a placeholder).
* **Fix:** Add `set_executed(tid, uop_id, fault=none)` to `StoreUnit §3.4 #2` cacheable SC step (b), and remove "SC" from the placeholder sentences in `Block §0:51` and `Parent §3.3:209`.

### F14 [HIGH — Memory Ordering Contradiction]: Stale Claims That NC Stores Have a Vacuous RAW Check
* **Locations:** `Block §0 I18` (L82), `Block §6.2 step 4` (L636), `Block §6.4a step 2` (L688) vs. `PSQ §3.4` (L249), `Parent §3.8` (L299), `LRQ §3.3`.
* **Defect:** `Block §0 I18 / §6.2 / §6.4a` claim an NC store's RAW check is vacuous because *"An NC store is ordered by the head discipline — head-gated drain and the head-hold on NC loads."* However, `LRQ §3.3` and `Parent §3.8` explicitly exempt plain NC loads (`memoryPbmtNc`, `b001`, `side_effect = 0`) from the commit head-hold so they execute speculatively out of order. `PSQ §3.4:249` correctly states: *"**The boundary of the vacuous arm is `has_exception` alone.** The boundary is memory-type-independent."*
* **Fix:** Delete the NC-store RAW vacuity claims from `Block §0`, `§6.2`, and `§6.4a` so all non-excepting NC/device stores run RAW checks per `PSQ §3.4`.

### F15 [HIGH — Logical Impossibility]: StoreSetCL Claims to Train on `rar_flush_after` Without a Store Operand
* **Locations:** `StoreSetCL §3.2` (L115), `Parent §3.5 #4` (L250).
* **Defect:** `StoreSetCL §3.2:115` states: *"StoreSetCL trains only on `raw_nuke` and `rar_flush_after`."* `Parent §3.5 #4:250` similarly says every `violation_signal` trains StoreSet except `kind = breaker`, using `store_vsq_id`. A `rar_flush_after` is a **load-load** violation triggered by `snoop_inv` — it has **no store instruction and no `store_vsq_id`**.
* **Fix:** Restrict StoreSet training in both `Parent §3.5 #4` and `StoreSetCL §3.2` to `kind == 'raw_nuke'` only.

### F16 [HIGH — Self-Containment & Scope Conflict]: Sbuffer (`sbuf_empty`) In-Scope vs. Out-of-Scope Schizophrenia
* **Locations:** `Block §0 I10` (L66), `Block §1` (L106), `Block §3.7 #1` (L510), `Parent §5` (L337) vs. `Parent §3.4` (L215), `PSQ §3.5` (L267–275), `Block §9` (L739), `TestbenchInjection §4 #11` (L194).
* **Defect:** `Block §1` and `§3.7 #1` declare Sbuffer and `has_stores_to_wb` buffer-empty visibility as future PL2 work, not built here. Yet `Parent §3.4:215` and `PSQ §3.5:273` normatively require `bc_iew_has_stores_to_wb = state_stores_to_wb > 0 ∨ ¬sbuf_empty` (`L1DCache §1.17`), while **`sbuf_empty` is absent from `Block §3.1` external ports and `Parent §1.1` / `§1.2a`**.
* **Fix:** Decide cleanly whether the L1D-owned Sbuffer `sbuf_empty` wire is an active external input (if yes, add it to `Block §3.1`, `Parent §1.1`, `Parent §1.2a`, and update `Block §1`/`§3.7`; if no, remove `¬sbuf_empty` from `Parent §3.4` and `PSQ §3.5`).

### F17 [HIGH — Missing Signal Sources / Leaks]: Undeclared `priv` Producer in `StoreUnit` and Missing `W19b` on Zero-Participation Stores
* **Locations:** `PSQ §1.1` (L55), `PSQ §2` (`fault_priv`, L133), `StoreUnit §1.2` (L78), `Block §3.8`, `TestbenchInjection §4 #4` (L162); `StoreUnit §3.1a` (L141) vs. `VectorLSQ §1.3` (L70) & `§2` (L106).
* **Defects:**
  1. `StoreUnit` outputs `priv` on `PSQ.write_addr`, yet **no StoreUnit input port or combinational read (`§1.1`, `§1.3`) provides `priv`** (unlike `LRQ §2`, which specifies `commit_priv` is latched from committed CSR state at Commit). Also `TestbenchInjection §4 #4:162` omits `priv` from the `write_addr` slot tuple (11 fields vs. 12).
  2. `VectorLSQ §1.3` and `§2:106` rely on `StoreUnit §3.1a` firing `W19b set_store_delivery_done(tid, uop_id)` on zero-participation vector stores, but `StoreUnit §3.1a:141` fires only `W19 set_executed` (omitting `W19b`) — leaking VectorLSQ's `iq_idx` latch and the store's IQ entry.
* **Fix:** Declare the `priv` source on `StoreUnit` (e.g., combinational CSR privilege read at s0 or `translate_result` echo) and add `priv` to `TestbenchInjection §4 #4`. Explicitly add `W19b set_store_delivery_done(tid, uop_id)` to `StoreUnit §3.1a:141` and `Parent §1.2b W19b:99`.

---

## 4. Medium-Severity Consistency, Clarity, & Self-Containment Findings

| ID | File & Line | Defect |
|---|---|---|
| **M1** | `Parent §1.2b W10` (L87) | Lists `VSQ → D-Cache` for `dcache_store_pa_req`; **PSQ** (`PSQ §1.3`, `§3.5`), not VSQ (`VSQ §1.4: None external`), drives it. |
| **M2** | `Parent §1.2b W18` (L95) | Lists `StoreUnit → Parent` for `amo_old_value`; backwards — **LoadUnit** (`LoadUnit §1.2`, `Block §3.6`) calls StoreUnit. |
| **M3** | `Parent §1.2b W19` (L98) | Lists `StoreUnit and VectorLSQ → Parent` for `set_executed`; **StoreUnit** is the sole producer (`VSQ §1.1`, `StoreUnit §1.2`). |
| **M4** | `LoadUnit §3.4 row 6` (L209) | Cites `Parent §1.2b W42` for NC LR `exok=1` post-commit write; **W42** is `PSQ → StoreUnit nc_sc_verdict` for NC **SC**. |
| **M5** | `Block §6.6` (L713) vs. `Parent §4.2` (L318) | `Block §6.6` states *"No insert-`rdy()` stall gate stands during the window (Parent §4.2)"*, directly contradicting `Parent §4.2` (*"During the single recovering window inserts NACK. The method `rdy()` is false in the window."*). |
| **M6** | `VLQ §4.3` (L214) | Stale recovery timeline says *"Cycle 1: cancel-mark ... Cycle 3: the report and the FSM exit"*, contradicting `Parent §4.2`'s 1-cycle mark pass. |
| **M7** | `Parent §3.2` order 1 (L183) & order 5 (L189) | Order 1 refers to VLQ *"credits"* (loads hold no credits); Order 5 describes LRQ squash hold using `translate_req` only, omitting `echo_pending` (D-Cache response hold required by `LRQ §3.5:184`). |
| **M8** | `MergeBuffer §3.4 #5` (L163) | Hardcodes `T = 2` (`MergeBufferSize·T = 32 / 16`) citing `Block §2.4a`, contradicting `Block §2.4a`'s parametric `N = NumEnabledThreads ∈ {1,2,4,8}`. |
| **M9** | `MergeBuffer §2` (L97–102) | Storage table claims `instr_fault_state` is 25 bits (`valid` 1, `ctx_arrived` 8, `e_first` 8, `vl_new` 8), omitting `(tid, rob_idx)` declared in the same row, and `e_first`/`vl_new` 8-bit width overflows at `VLEN=512, SEW=8, LMUL=8` (`VLMAX = 512`, needs 10 bits). |
| **M10** | `TestbenchInjection §4 #6(ii)` (L174) | Cites `MergeBuffer §3.5` (vstart-resume) as the per-cflow `data` input port instead of `MergeBuffer §1.1` / `§3.1`. |
| **M11** | `Block §0 I8` (L64), `§2.4a` (L298) | Reference nonexistent sub-block `§6` test sections (all 14 sub-block specs terminate at `§5`). |
| **M12** | Structural numbering gaps | `Block` jumps `§6 → §9` (no `§7`, `§8`) and `I6 → I8` (no `I7`); `Parent §0:26` cites nonexistent `Block §0 V10`; `Parent §1.2a` skips row 3, `§1.2b` skips `W30`, `§3.7` skips item 6. |

---

## 5. Hardware Implementation Friendliness Analysis (RTL / PPA)

### What Is Hardware-Friendly
1. **Bank-aligned `VLENB` cflow geometry (`Block §0`, `PSQ §0`):** Hard-aligning buffer byte `n` to dcache bank `n` with `log2(64/VLENB)`-bit `bankaddr` avoids crossbars on the D-Cache write/read interface and handles in-line scalar misalignment without an UnalignQueue.
2. **Hashed partial-PA CAMs in RAR (16 b) & RAW (22 b folded) (`LQSupport §3.1–§3.2`):** Folding upper PA bits into narrow tags keeps CAM comparator power low while preserving zero false negatives.
3. **Direct partial VRF writes via MergeBuffer (`MergeBuffer §3.1`):** Eliminating `MergeBufferSize × VLEN` data-gathering arrays saves ~2 KB of flip-flops at parity (8 KB at `VLEN=512`) and avoids N+1 full-vector writeback muxing.
4. **Structural TLBI freshness (`PSQ §2 tlb_txn`, `LRQ §3.6`):** Eliminating global epoch comparators and pipeline-latch hunting keeps TLBI shootdown localized to housing queues.

### Major RTL / PPA Pain Points

| Hotspot | Spec Location | RTL / PPA Issue |
|---|---|---|
| **1. Seven single-cycle combinational prefix folds over linked lists** | `PSQ §3.8`, `Parent §3.4`, `Block §0` | Computing 7 independent prefix pointers (`st_addr_ready`, `drain`, `retire_ready`, `visibility`, `data_ready`, `resp_frontier`, `psq_cmt_ptr`) over `VSQSize = 128` (512 at `VLEN=512`) entries in **1 cycle** requires reducing scattered PSQ linked lists (`link_head → link_next`, up to 16–64 hops) into 128–512 bit-planes and running seven 128–512-bit rotated priority encoders — an infeasible single-cycle timing path at >1.5 GHz. |
| **2. `VSQSize × VSQSize` pre-computed age matrix** | `VSQ §1.3`, `§3.4`, `PSQ §3.3` | `128 × 128 = 16,384` FFs at parity (`262,144` FFs at `VLEN=512`) for a **strict FIFO** whose entries are already totally ordered by 9-bit `VSQIdW` — completely redundant area and switching power. |
| **3. PSQ forwarding CAM + 64:1 `VLEN` mux** | `PSQ §3.3` | 3 parallel search ports × 64 entries (256 at `VLEN=512`) comparing 44-bit PA + 64-bit `byte_present` + 9-bit `sq_snap`, followed by youngest-match selection and 64:1 × 128b–512b FF data muxing in a single cycle. |
| **4. Two-tenant PSQ `data` buffer (`elem_set` overlaid on `data`)** | `PSQ §2:131`, `StoreUnit §3.5` | Forces same-cycle read-before-write conflicts on the `VLEN`-wide store data array, adds read ports for STD routing, and directly caused the broken park-reuse-in-place bug (**F3**). |
| **5. `LRQ §3.5` CAM scan for `lq_free_edge`** | `LRQ §3.5:189` | Detecting the last freeing cflow of `(tid, lq_idx)` *"with no counter"* via a same-pass scan across all 120 LRQ entries for up to `LoadPorts` freeing `lq_idx`s per cycle requires a 120-entry multi-port associative CAM just to avoid a 5-bit counter. |
| **6. Non-power-of-two `mod 120` & `mod 3` indexing** | `VLQ §2`, `LRQ §3.3` | `ptr mod 120` adds non-power-of-two divider/comparator logic on every VLQ read/write (and breaks wrap-around, **F1**). Global 120-entry `LRQ` with `lrq_idx mod 3` banking causes uneven bank utilization. |
| **7. Oversized `MergeBuffer` auxiliary tables & `NSQ` instruction duplication** | `MergeBuffer §2`, `Parent §2` | `instr_fault_state` and `state_completion_q` are sized to `VLQSize = 120` (which counts scalar loads) despite `MergeBufferSize = 16`. `NSQ` duplicates full decoded Instruction objects across `128` entries (20–32 Kb of FFs redundant with ROB/IQ). |
| **8. 120-entry single-cycle `rob_idx` CAM clear on `state_pending_lq`** | `Parent §3.2 order 7c` (L193) | Compares 120 entries associatively against `rob_idx` in 1 cycle when `state_pending_lq` is already indexed by `lq_idx` and `VLQ` already computes the exact `lq_snap` range. |

---

## 6. Performance Bottlenecks in the Current Architecture

1. **False Head-of-Line Blocking on `C_FF` (and `C_SMF`):** `C_FF` wakes on the global prefix pointer `data_ready_frontier` (`LRQ §3.2`), not on the specific covering store `block_ref`'s `dataValid`. If an unrelated older store `S0` (`vsq_id = 10`) awaits a long-latency FDIV/load for its STD, `data_ready_frontier` freezes at `10`, stalling every younger load waiting on store `S1` (`vsq_id = 50`) even after `S1`'s data has arrived.
2. **1-Wide Vector & Store-Drain Choke Points (`Block §2.3`):**
   * `VLoadPorts = 1` is shared by **both** vector load and vector store dispatch (`accept_vec_uop`), capping mixed vector code to 1 uop/cycle.
   * `DcacheWritePorts = 1` serializes a 16-cflow strided/indexed vector store uop to **16 drain cycles** (128 cycles per `LMUL=8` instruction), filling PSQ and triggering NSQ stalls and `psq_cmt_ptr` commit freezes.
   * `NSQ` promotes at most **1 uop/cycle globally** (`Parent §3.6 rule 2`), creating long promotion convoys behind transient credit dips even when 4+ credits free simultaneously.
3. **Cross-Thread Convoy Under Global NSQ Park (`Parent §3.6 rule 6`):** In SMT (`N ≥ 2`), a single credit-blocked NSQ head in Thread 0 parks **all** store dispatches in Threads `1..N−1`, collapsing multi-thread dispatch into 1/cycle serialized promotion.
4. **Scalar Store `nsLsElem = 2` Halves Effective Credit Capacity (`Block §0 I1`):** Reserving 2 credits for every scalar store (>95% of which are aligned 1-cflow stores) cuts the effective dispatch-to-STA scalar store window in half (only 12 scalar stores fit in `MinimalLsqV2Config`'s 24 credits before NSQ parking).
5. **Load Pipeline Stall on `hold.park` (`LoadUnit §3.5`):** A single cacheable load waiting for D-Cache request acceptance freezes 1 of 3 `LoadPorts` pipelines completely AND burns 1 PSQ CAM port + 1 RAR CAM port every cycle via `requery`.
6. **Heavy Blast Radius on `psq_resv_ptr` Retreat (`PSQ §3.1`):** A PSQ-full empty search cancels **every** granted store in `(target, old psq_resv_ptr]`, discarding already-completed STA translations, STD register reads, and RAW checks, and debiting `eorn` down to 0.

---

## 7. Actionable Architecture Improvement Suggestions (Performance & Hardware Cost)

### R1. Replace Linked-List Prefix Folds & VSQ Age Matrix with Per-VSQ Counters + Bounded Pointer Advance
* **Change:**
  * Delete the `VSQSize × VSQSize` age matrix (`VSQ §1.3`). Use a 6-level 9-bit `VSQIdW` tournament max-tree across the `PSQSize` (64) forwarding CAM match bits (~2K gates, **0 FFs**, saving **16 Kb FFs at parity / 262 Kb at `VLEN=512`**).
  * Maintain compact per-VSQ-entry cflow counters (`arrived_cnt`, `data_valid_cnt`, `raw_settled_cnt`, `stale_cnt`, `drained_cnt` — 5 bits each, updated incrementally on PSQ events) and cap frontier pointer advances to `4` or `8` entries/cycle (matching `StoreInsertPorts`/`commitWidth`).
* **Impact:** Eliminates the worst single-cycle timing path (128–512-bit linked-list reduction + 7 wide priority encoders) and substantially reduces VSQ flip-flop area with zero IPC loss.

### R2. Eliminate Two-Tenant PSQ `data` Buffer & `data_only` Parks Using a Dedicated Small Early-STD Buffer
* **Change:** Replace `data_only` PSQ slots and `elem_set`-overlaid PSQ `data` buffers with:
  * A dedicated `VStdEntries`-sized (8-entry) vector STD staging table + small scalar early-STD buffer (e.g., 8–16 × 64 b = 0.5–1 Kb) holding pre-STA `vs_value` until STA finishes, plus an `8 × 16 × 4b = 512 b` `elem_to_cflow` metadata array in `VStd`.
  * Store PSQ `data[PSQSize][VLEN]` in a **2-stage banked SRAM** (Stage 1: CAM tag+bitmap+age match → single winning `ps_idx`; Stage 2: SRAM read of `data[ps_idx]`).
* **Impact:** Completely fixes **F3** and **F7**, restores `psq_free_list` / `free_credits` accounting cleanliness, removes read-before-write port hazards, and cuts PSQ forwarding mux area/power by ~50–60% at `VLEN=256/512`.

### R3. Make `VLQSize` Power-of-Two (128 / 32) and Replace `lq_free_edge` CAM Scan with a 5-Bit VLQ Counter
* **Change:**
  * Set `VLQSize = 128` (parity) / `32` (minimal) (fixes **F1**, removes `mod 120` hardware, enables `N = 16`).
  * Replace `LRQ §3.5`'s 120-entry associative `lq_free_edge` scan with a 5-bit `live_cflow_cnt` on each VLQ entry (`128 × 5 = 640` bits), incremented on `generation_alloc` and decremented on LRQ free.
  * Replace `Parent §3.2 order 7c`'s 120-entry `rob_idx` CAM clear on `state_pending_lq` with direct range indexing over `[lq_snap, state_enq_ptr)`.
* **Impact:** Eliminates two 120-entry associative CAMs and non-power-of-two modulo logic for <1 Kb of counters.

### R4. Eliminate `C_FF` Head-of-Line Blocking with Per-VSQ `data_ready_vec` / `std_wakeup`
* **Change:** Publish a 128-bit `data_ready_vec[vsq_id]` (1 bit per VSQ entry = 16 bytes) or broadcast `(tid, vsq_id)` on STD completion (mirroring `mdp_wakeup`) so `C_FF` waiters wake immediately when their specific covering store `block_ref` becomes `dataValid`, rather than waiting for all older unrelated stores via `data_ready_frontier`.
* **Impact:** Significant IPC gain on FP/pointer-chasing workloads where an older store's STD lags behind a younger store-to-load forward pair, at negligible hardware cost (128 bits + 1-bit indexed read).

### R5. Unify Cacheable D-Cache Non-Accept with `C_DM` and Delete `hold.park` + RAR `requery`
* **Change:** Route cacheable D-Cache PA-read non-accepts through the existing `C_DM` LRQ cause (already implemented for plain NC loads) instead of freezing a `LoadUnit` pipeline instance in `hold.park`.
* **Impact:** Reclaims lost load-issue bandwidth under L1D bank/MSHR pressure, deletes `hold.park` latches, and removes the entire RAR `requery` path (`RAR §3.4`) and its dedicated re-query state checks.

### R6. Right-Size `MergeBuffer` Auxiliary Tables & `NSQ` Payload, and Support 2-Wide Drain / Promotion
* **Change:**
  * Size `MergeBuffer.instr_fault_state` and `state_completion_q` to `MergeBufferSize` (or `2·MergeBufferSize = 32`), not `VLQSize = 120` — cutting MergeBuffer auxiliary storage by ~4× (`3,000 + 2,400 → ~1,350` bits) with dispatch backpressure already in place.
  * Store compact `(rob_idx, iq_ref / reg_ids)` in `NSQ` instead of full Instruction objects, raise NSQ promotion width to `2/cycle` (or `StoreInsertPorts/2`), and replace the SMT global-park rule with per-thread credit-reserve watermarks (or strict per-thread head-priority + fair credit reservation) to eliminate cross-thread convoys.
  * Consider `DcacheWritePorts = 2` (or 1-beat wide 64 B coalesced writeback for unit-stride stores) and 1-credit optimistic scalar store reservation (falling back to replay search only on the <5% cross-line scalar stores) to double effective scalar credit capacity and halve vector store drain latency.

### R7. Compress `RAW` `LqMaskModule` Granularity (Optional Area/Power Win)
* **Change:** Because `RAW` already accepts conservative false-positive nukes (`RAW §0`, `§5`), compressing `LqMaskModule` from 64-bit byte granularity to **16-bit 4-byte word granularity** (or 8-bit 8-byte doubleword granularity) cuts `RAW` mask storage (`56 × 64 → 56 × 16` FFs) and 4-port comparator area/power by 4×–8× with negligible false-nuke increase on standard 32/64-bit code.

---

## 8. Prioritized Remediation Roadmap

1. **P0 — Fix Correctness Blockers Before Coding:** **F1** (`VLQSize` power-of-2), **F2** (SC `same_set` PA reconstruction), **F3** (remove broken `data_only` park-reuse-in-place), **F4** (`StoreUnit §3.2 #4` fault arm), **F5** (RVV 1.0 `fof` trap on element `0` + safe sibling completion), **F6** (gate commit/retire on pending/deferred RAW nukes), **F7** (STD park-first checks arrival, not `cflow-resident`), **F8** (AMO load half waits for real PSQ entry + `rs2`).
2. **P1 — Close Races & Spec Contradictions:** **F9** (NC SC VSQ free vs. `W42`), **F10** (RAW P0 bypass PA/mask + guard), **F11** (`data_ready` vs. `addrValid` TLBI), **F12** (`redirect_clean` mark vs. free & `canWB`), **F13** (cacheable SC `set_executed` & placeholder wording), **F14** (NC store RAW check), **F15** (StoreSet trains on RAW only), **F16** (Sbuffer `sbuf_empty` contract), **F17** (`StoreUnit` `priv` source & zero-participation `W19b`).
3. **P2 — Hardware & Editorial Cleanup:** Fix **M1–M12**, then adopt **R1–R6** before RTL freeze to eliminate the 128-entry combinational folds, age matrix bloat, `C_FF` head-of-line blocking, and `hold.park` complexity.
