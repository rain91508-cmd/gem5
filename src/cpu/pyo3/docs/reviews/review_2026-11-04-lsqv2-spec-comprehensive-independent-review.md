# Independent Comprehensive Review of the LSQv2 Specification Set (`LSQv2*`)

- **Review Date:** 2026-11-04
- **Scope:** All 15 specification files under `src/cpu/pyo3/docs/block_spec_cl/LSQv2*` (`5,010` lines total):
  1. `LSQv2_Block_Spec.md`
  2. `LSQv2_LSQParentCL_SubBlock_Spec.md`
  3. `LSQv2_LQSupport_SubBlock_Spec.md`
  4. `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`
  5. `LSQv2_LoadQueueRAR_SubBlock_Spec.md`
  6. `LSQv2_LoadQueueRAW_SubBlock_Spec.md`
  7. `LSQv2_LoadQueueReplay_SubBlock_Spec.md`
  8. `LSQv2_LoadUnit_SubBlock_Spec.md`
  9. `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`
  10. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`
  11. `LSQv2_StoreUnit_SubBlock_Spec.md`
  12. `LSQv2_MergeBuffer_SubBlock_Spec.md`
  13. `LSQv2_VectorLSQ_SubBlock_Spec.md`
  14. `LSQv2_StoreSetCL_SubBlock_Spec.md`
  15. `LSQv2_TestbenchInjection_Spec.md`
- **Methodology:** Independent, clean-room audit of all 15 `LSQv2*` files conducted directly in the main agent without consulting any prior review reports.

---

## Executive Summary & Overall Verdict

The LSQv2 specification set defines an ambitious, XiangShan-inspired, out-of-order Load/Store Queue architecture supporting scalar and RVV vector memory operations, runtime line-membership coalescing (**cflows**), decoupled virtual/physical queues (`VLQ`/`LRQ` and `VSQ`/`PSQ`), registration-based `RAR`/`RAW` hazard detection, StoreSet memory-dependence prediction, and a 5-value `memoryType` PMA/PBMT pipeline.

Over multiple iterative design rounds (most recently the `ADR 0044` ORB elimination by NSQ replay and the `2026-11-04` accept-release / `resp_frontier` rulings), the spec set has achieved strong mechanical alignment on its 48 parent-to-child `W`-rows (`Gate 2` passes with `0` mismatches across 83 port comparisons) and high coverage on its core ordering primitives (`is_before`/`is_not_before`/`is_after` serial-number arithmetic, `sta_done` pre-STA vacuity guards, and `tlb_hint`/`cflow_hint` per-cflow response attribution).

However, **the specification set is not yet ready for bug-free RTL or CL implementation without resolving several critical functional correctness defects, incomplete ruling propagations, and hardware-realizability bottlenecks**:

| Evaluation Dimension | Verdict | Summary Assessment |
|---|---|---|
| **1. Functional Correctness** | **Has Critical Defects (8 Critical/High Bugs)** | The recent `ADR 0044` (ORB elimination by NSQ replay) and `2026-11-04` (accept-release) landings introduced several severe protocol bugs and deadlocks: (1) a **`psq_resv_ptr` cold-start / self-replay deadlock** where `psq_resv_ptr` only advances on accept-pops and holds at a pre-STA head; (2) an **NSQ dual-role contradiction** where stores admitted with `avail ≥ nsLsElem` bypass NSQ parking even when the NSQ is full, leaving them without an `Instruction` holder if later victimized by the PSQ-full search; (3) a **PSQ `raw_check_settled` fixed `+3`-cycle timer bug** that ignores `RAW` `nuke_pipe.p0[]` staging delay (`N+3+k`), allowing stores to retire and RAW registrations to release before a staged RAW check completes; (4) an **early-STD `data_only` deadlock/leak** under `psq_resv_ptr` retreat and PSQ-full victim search; (5) a **mid-run (`k < psLsElem`) scalar/vector STD race** where STD sees a non-NULL `link_head` before all `psLsElem` cflows are linked; (6) an **AMO replay bug** (`amo_std_done` not cleared on replay-free + impossible "fresh `lq_idx`" claim); (7) a **VectorLSQ IQ-entry double-free hazard** on store replay; and (8) **accept-release slot vs. credit divergence** causing self-replay livelock churn. |
| **2. Consistency** | **Mostly Consistent, with Incomplete Late-Ruling Propagation** | While the 48 `W`-rows match mechanically, the `2026-11-04` 6th frontier (`resp_frontier`) and `ADR 0044` landings were only partially propagated: `Parent §3.4` still declares **5** frontiers and omits `resp_frontier` from its publication table; `Block §0`/`§3.6`/`§7(d)` and `TestbenchInjection` mix 5-frontier and 6-frontier counts; `PSQ §0`/`§1.1` still state the superseded `C-3` single-write AMO rule while `PSQ §3.2` and `StoreUnit §3.3 #3` state the `C-C21` two-write rule. |
| **3. Clarity** | **Low (Needs De-layering)** | The specs are written as an append-only sediment of strike-throughs (`~~...~~`), tombstones, and nested supersessions (often 3–4 layers deep within a single table cell). This "patch-log" prose style severely obscures the live state machine and invites implementation errors. |
| **4. Self-Containment** | **Substantially Self-Contained, with 6 Unvalued Parameters & 6 External Seams** | All internal rules are in the 15 files, but `NSQSize` ("parameter (re-derived)"), `iq_completion_port_width` (`W = TBD`), `VectorLsIqSize`, `EpochW`, and `L1_HIT_LAT`/`L2_HIT_LAT` have no numeric values in `Block §2`, and the `ADR 0044` PSQ-full replay liveness proof is explicitly marked undischarged. |
| **5. Hardware Friendliness** | **Challenging in 5 Areas** | (1) Single-cycle full-uop cflow coalescing at `StoreUnit STA s0` (up to 16–64 flows all-pairs line compare + bank conflict split in 1 cycle); (2) Single-cycle 64-to-256-entry × 64-bit byte-mask forwarding CAM with youngest-age matrix reduction on 3 load ports; (3) Per-cflow partial VRF writes from `MergeBuffer` (up to 16× VRF write-port pressure); (4) Per-VSQ-entry universal quantifiers over linked lists (`link_head` → `link_next`) for frontier folds; (5) Unthrottled 4-to-1 arrival-to-drain ratio at `RAW` `nuke_pipe.p0[]` with no backpressure. |

---

## Part I: Functional Correctness & Logical Coherence Findings

### [CRIT-1] `psq_resv_ptr` Cold-Start and Self-Replay Deadlock (Advance Rule & Pre-STA Hold)
- **Locations:**
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:120` (§2, Reservation pointers)
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:191` (§3.0, Reservation-pointer advance, retreat, and monotonicity)
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:210` (§3.1, PSQ-full trigger and the replay search)
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:152` (§3.1 #2), `:210` (§3.4 `psq_resv_ptr`), `:247` (§3.6 rule 2)
  - `LSQv2_Block_Spec.md:39` (§0, Reservation pointers)
- **Description:**
  1. **No Reset Value Specified:** None of `Block`, `Parent`, `VSQ`, or `PSQ` specifies the initial/reset value of `psq_resv_ptr[tid]`, nor whether the comparison "any entry younger than `psq_resv_ptr` may not schedule in the IQ" is strict (`is_after(vsq_id, psq_resv_ptr)`) or non-strict (`is_not_before(vsq_id, psq_resv_ptr)`).
  2. **Accept-Pop-Only Advance + Pre-STA Head Hold Deadlocks STA Issue:**
     `PSQ §2` (`:120`) and `Parent §3.4` (`:210`) specify:
     > "The reservation pointer is the entry already allowed to issue into the PSQ (soft-reserved PSQ entries); **any entry younger than this pointer may not schedule in the IQ. It advances exactly when accept-pops free credits, head-first in VSQ order per owner** — one promotion per cycle, one VSQ entry per promotion (W2-T33(a)). **It holds at a pre-STA head: an untranslated head produces no drain pops, so no advance event fires for it, and the hold clears by STA progress fed by drain (mirror of the commit-pointer hold, W2-F09 RULED 2026-11-01).**"
     
     This creates an immediate deadlock in two reachable scenarios:
     - **Scenario A (Cold Start / Empty PSQ):** At reset (or whenever all older stores have drained and the PSQ is empty), `free_credits = PSQSize + ORBSize` is full, so **no stores are draining and zero accept-pops can occur**. If `psq_resv_ptr` advances *only* when accept-pops free credits, `psq_resv_ptr` can never advance over newly dispatched stores when the PSQ is empty!
     - **Scenario B (Self-Replay at `psq_cmt_ptr`):** Suppose waiting store `W` sits at `psq_cmt_ptr` (all older stores have already drained) and triggers a PSQ-full search (or an early-STD park Nack search, `PSQ §3.2 :218`) that returns empty. Per `PSQ §3.1` (`:210`) and `PSQ §3.2` (`:218`), `W` is replay-freed (setting `sta_done[W] = 0`, making `W` an untranslated pre-STA head!) and **`psq_resv_ptr` retreats to `pre-W`** (`W - 1`). Now `W` is strictly younger than `psq_resv_ptr` (`pre-W`), so `W` is blocked from scheduling in the IQ until `psq_resv_ptr` advances over `W`. Meanwhile, all stores older than `W` have already drained (so zero accept-pops will ever occur), and `W` itself is a pre-STA head (`sta_done[W] = 0`). Under the rule *"It advances exactly when accept-pops free credits ... It holds at a pre-STA head"*, `psq_resv_ptr` is permanently stuck at `pre-W` and `W` can never re-promote!
- **Root Cause:** Applying the `W2-F09` pre-STA hold rule of `psq_cmt_ptr` (which only gates ROB commit, allowing STA to run ahead) to `psq_resv_ptr` (which gates IQ/STA scheduling itself) creates a circular dependency (`STA issue` $\Leftarrow$ `psq_resv_ptr advance` $\Leftarrow$ `accept-pop / sta_done` $\Leftarrow$ `STA issue`).
- **Recommended Fix:**
  - Define `psq_resv_ptr[tid]` as the **next-to-promote VSQ id** (initialized to `0` at reset, matching `state_enq_ptr = 0`), where entries with `is_before(vsq_id, psq_resv_ptr)` are allowed to schedule in the IQ.
  - Drive `psq_resv_ptr[tid]` advance by the **level condition** `is_before(psq_resv_ptr[tid], state_enq_ptr[tid]) ∧ (avail ≥ head.nsLsElem) ∧ (outstanding_reservations + head.nsLsElem ≤ PSQSize + eorn)` (up to 1 head per cycle), **not** gated on an accept-pop edge or `sta_done` of the head.

---

### [CRIT-2] NSQ Dual-Role Contradiction: Bypassing NSQ at Dispatch Leaves Over-Reserved Stores Without an `Instruction` Holder for Replay
- **Locations:**
  - `LSQv2_Block_Spec.md:39` (§0, NSQ), `:74` (I1)
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:121` (§2, `state_nsq`), `:151-152` (§3.1 #1–#2), `:243-251` (§3.6, The NSQ)
- **Description:**
  Under `ADR 0043`, the NSQ was only a *credit-shortfall parking structure*: a store uop with `avail ≥ nsLsElem` took its credits at dispatch (`W1f reserve_credits`) and went directly to the IQ without occupying an NSQ slot. Specifically, `Block :39`, `Block :74`, `Parent :152`, and `Parent :248` state:
  > `VSQ-free ∧ (own-head-empty ∨ avail − its_takes ≥ own-head.nsLsElem) ∧ (avail ≥ nsLsElem ∨ NSQ-slot-free)`
  > "a uop with enough credit is admitted when its own head is empty or the own head fits — **including when the NSQ is full (the NSQ's fullness is irrelevant to it)**"
  > `Parent §3.6 :243`: "When the PSQ's `free_credits` cannot admit a store uop's worst case (`free_credits < nsLsElem` ...) and the VSQ entry exists, the uop's STA+STD halves park together in the NSQ"

  However, `ADR 0044` repurposed the NSQ into the **all-store replay `Instruction` holder** for every store until `psq_cmt_ptr` passes it (`Parent §2 :121`, `Parent §3.6 rule 2 :247`, `Parent §3.6 rule 6 :251`):
  - Because `PSQCredits = PSQSize + ORBSize` (`80 > 64` at parity; `24 > 16` at minimal), stores admitted with `avail ≥ nsLsElem` at dispatch are **over-reserved** relative to `PSQSize`.
  - Any such store in `(psq_cmt_ptr, psq_resv_ptr]` can later hit PSQ-full at STA, be chosen as a victim by an older store's PSQ-full search (`PSQ §3.1`), or be cancelled by `psq_resv_ptr` retreat removal (`Parent §3.6 rule 2 :247`), after its IQ entry has already issued and freed!
  - If a store with `avail ≥ nsLsElem` bypassed the NSQ at dispatch (especially when `NSQ-full`!), **no `state_nsq` entry holds its `Instruction` reference**, so `W33 replay_notify` and retreat re-promotion fail with a missing holder!
  - Furthermore, if every dispatched store *does* allocate an NSQ holder until `psq_cmt_ptr` passes it, then:
    1. `NSQ-slot-free` is required for **every** store at dispatch (not just when `avail < nsLsElem`), so `(avail ≥ nsLsElem ∨ NSQ-slot-free)` is wrong and must be `NSQ-slot-free`.
    2. `state_nsq` has **two distinct heads per thread**: the **holder-release head** at `psq_cmt_ptr` (oldest unreleased store) and the **promotion head** at `psq_resv_ptr` (oldest unpromoted store). `Parent §2 :121` and `Parent §3.6 :245-247` conflate the two into a single "per-tid head".
- **Recommended Fix:**
  - Explicitly split `state_nsq` pointers per thread into `nsq_dealloc_ptr` (= `psq_cmt_ptr`), `nsq_promo_ptr` (= `psq_resv_ptr`), and `nsq_enq_ptr` (= `state_enq_ptr`), or size the NSQ as a direct extension of the `VSQ` (`VSQSize` entries, since every live un-committed store already has a `vsq_id` in the `VSQ`!).
  - Require `NSQ-slot-free` unconditionally in the store dispatch admission conjunction, and specify that `own-head` in the head-priority rule (`G-28`) refers to the **promotion head** (`nsq_promo_ptr`), not the holder-release head (`nsq_dealloc_ptr`).

---

### [CRIT-3] `PSQ` Local `+3`-Cycle `raw_check_settled` Timer Ignores `RAW` `nuke_pipe.p0[]` Staging Delay (`N+3+k`), Causing Missed Violations & Stale Retirements
- **Locations:**
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:158` (§2, `raw_check_settled` row), `:233` (§3.4), `:327` (§4 Timing)
  - `LSQv2_LoadQueueRAW_SubBlock_Spec.md:85` (§2, `nuke_pipe.p0/p1/p2`), `:114` (§3.3 intro), `:130` (§4 Timing)
- **Description:**
  - In `LSQv2_LoadQueueRAW_SubBlock_Spec.md:85` and `:130`:
    `store_addr_writeback` accepts up to `P0Slots = 4` store cflows in a single cycle into the staging array `nuke_pipe.p0[0 .. P0Slots-1]`, while `P1` (the CAM match + oldest-wins selector) admits **at most 1 slot per cycle** ("the pipeline is therefore throughput-1-per-cycle with a staging depth, not a fixed N+3 for every slot ... a contributor staged behind `k` others fires at **`N+3+k`**").
  - However, in `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:158` and `:327`:
    > "`raw_check_settled`: ... The bit is set only once that slot has been presented to RAW and the pipeline's window has run out ... **Change-coupling: this `+3` is PSQ-local, duplicating RAW's P0–P3 depth — a RAW pipeline change must update this countdown, and the countdown is observed at the §4 latency edge; no RAW-exported settle signal exists.**"
  - **The Failure Mode:**
    1. In cycle `N`, 3 store cflows (`S_0, S_1, S_2`) arrive on `store_addr_writeback`. `S_0` enters `P1` at `N+1` (completing at `N+3`), `S_1` is staged in `p0` (`k=1`, completing at `N+4`), and `S_2` is staged in `p0` (`k=2`, completing at `N+5`).
    2. Because `PSQ` uses a blind local `+3` countdown with no visibility into `RAW`'s `p0` staging queue, `PSQ` sets `raw_check_settled = True` for `S_2` at **`N+3` — two cycles BEFORE `S_2`'s RAW check actually finishes at `N+5`!**
    3. At `N+3`/`N+4`, `visibility_frontier` and `retire_ready_frontier` advance past `S_2`. A younger violating load `L` at the ROB head **retires at `N+4`** before `S_2`'s `nuke_out` fires at `N+5` — resulting in **architectural silent data corruption** (retired load with stale data)!
  - **Additional Overflow Bug in `nuke_pipe.p0[]`:**
    `nuke_pipe.p0[]` has depth `P0Slots = 4`, arrival rate up to `4` slots/cycle (`storeAddrPorts=2` + `VStoreAddrPorts=1` + `DeferredFirePorts=1`), drain rate `1` slot/cycle into `P1`, and **no backpressure signal** from `RAW` to `StoreUnit`/`PSQ`. Two consecutive cycles presenting 3 store cflows (6 arrivals vs. 2 drains) followed by a 3rd cycle presenting 3 store cflows overflows the 4-entry `p0` buffer!
- **Recommended Fix:**
  - Either:
    1. Export an explicit `raw_p1_admitted(vsq_id / slot_id)` or `raw_p3_done(vsq_id / slot_id)` acknowledgment from `LoadQueueRAW` back to `PSQ` to set `raw_check_settled`, **and** export `raw_p0_free_count` backpressure to stall STA `s1` / `DeferredFire` when `p0` cannot accept the cycle's arrivals; **or**
    2. Widen `P1` in the CL model to evaluate all arrived `P0` slots in parallel (up to `P0Slots = 4` per cycle) and merge their oldest-wins candidates in `P2`/`P3`, eliminating `p0` staging latency `k` and making the `N+3` latency exact!

---

### [CRIT-4] Early-STD `data_only` PSQ Entries Leak or Deadlock Under `psq_resv_ptr` Retreat & PSQ-Full Victim Search
- **Locations:**
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:164` (§2, `data_only` discriminator), `:210` (§3.1, Victim eligibility), `:218` (§3.2, STD write / `data_only` release condition M14)
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:247` (§3.6 rule 2, Retreat removal)
  - `LSQv2_StoreUnit_SubBlock_Spec.md:192` (§3.5 #2, Replay)
- **Description:**
  Two interacting defects occur when STD executes before STA (creating a PSQ-resident `data_only` entry):
  1. **Leak / Double-Allocation on `psq_resv_ptr` Retreat Removal:**
     - Suppose store `Y` is promoted (`Y ≤ psq_resv_ptr`). Its STD arrives first (from ReadOperand, bypassing the IQ) and allocates a `data_only` entry in the PSQ (`PSQ §3.2 :218`), while `Y`'s STA is still unissued in the IQ.
     - Now an older store `W` triggers a PSQ-full search, and `psq_resv_ptr` retreats past `Y` (either because a store older than `Y` is chosen as victim, or on an empty search where `psq_resv_ptr` retreats to `pre-W`).
     - Per `Parent §3.6 rule 2` (`:247`), because `Y` is a promoted-but-unissued IQ entry younger than the new `psq_resv_ptr`, `Y` undergoes **retreat removal** ("cancel plus re-promote, pre-issue only: its reserve returns through the existing keyed cancel-return, and the surviving NSQ holder re-promotes it fresh — new credit take, fresh W2/W4 record, **STA+STD together** — when the pointer re-advances").
     - However, `PSQ §3.2` (`:218`, rule M14) states that `Y`'s `data_only` PSQ entry is freed **only** at (a) `Y`'s `write_addr` (STA) or (b) `redirect_clean` (squash) — **not** on `psq_resv_ptr` retreat removal!
     - When `Y` later re-promotes "STA+STD together" and re-runs STD (`StoreUnit §3.5 #2 :192`: "an early-STD park is re-created by the re-STD, never retained across replay-free"), `Y`'s previous `data_only` entry is still sitting in the PSQ!
  2. **PSQ-Full Deadlock When Younger `data_only` Entries Exhaust `psq_free_list`:**
     - `PSQ §2` (`:164`) and `PSQ §3.1` (`:210`) rule that `data_only` entries are **never search victims** ("data-only-only entries are not victims (no chain to walk, no credit to return)").
     - If `PSQSize` slots are filled by `data_only` entries of younger stores `Y_1 .. Y_k` in `(W, psq_resv_ptr]` (whose STAs have not yet issued), and older head store `W` (at `psq_cmt_ptr`) arrives at `write_addr`, `psq_free_list` is empty.
     - `W` runs the PSQ-full search over `(W, psq_resv_ptr]`, finds **zero** victims (because `Y_1 .. Y_k` only have `data_only` entries and null `link_head`), and **self-replays**, retreating `psq_resv_ptr` to `pre-W` (which cancels `Y_1 .. Y_k`'s unissued STAs in the IQ!). Now `Y_1 .. Y_k` can never run STA to consume their `data_only` entries, no older store exists to drain, `data_only` entries are excluded from victim selection, and `W` is **permanently deadlocked**!
- **Recommended Fix:**
  - Include `data_only` entries in `(W, psq_resv_ptr]` as valid victims in the PSQ-full search (keyed by their `ctrl[i].tid` and `ctrl[i].vsq_id` fields, which `PSQ §2 :144` already stores on every `data_only` entry!), and free any `data_only` entry belonging to a uop cancelled by `psq_resv_ptr` retreat removal.

---

### [CRIT-5] Mid-Run (`k < psLsElem`) STD-vs-STA Race and Two-Tenant Buffer Overwrite on Reuse-in-Place
- **Locations:**
  - `LSQv2_StoreUnit_SubBlock_Spec.md:173` (§3.3 #1, Scalar STD chain-iterating accept), `:192` (§3.5 #2, Per-cflow routing loop)
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:85`, `:136` (§2, Two-tenant `data` buffer), `:218` (§3.2, STD-before-STA reuse-in-place)
- **Description:**
  1. **Mid-Run (`k < psLsElem`) Scalar/Vector STD Race:**
     - Under `ADR §20 M6`, a multi-cflow store (a 2-cflow cross-line scalar store, or a `psLsElem`-cflow vector store) allocates its PSQ entries **1 cflow per cycle** across `psLsElem` cycles, setting `VSQ.entries[vsq_id].link_head` on the **first** call (`k = 1`).
     - In `StoreUnit §3.3 #1` (`:173`), when scalar `execute_store_data` (STD) arrives, it resolves the uop's entries by iterating the chain starting at `link_head` and issues `write_data` for each entry in the chain *within that single accept cycle*.
     - If scalar STD arrives on cycle 1 of a 2-cycle cross-line scalar STA run, `link_head` is **already non-NULL** (pointing to the low-line cflow `k = 1`), while the high-line cflow (`k = 2`) has **not been allocated or linked yet**! Scalar STD writes only cflow 1 and completes its single-stage accept — leaving cflow 2 (`k = 2`, allocated on the next cycle) with `dataValid = False` forever (**permanent drain deadlock at the ROB head**)!
  2. **Two-Tenant `data` Buffer Overwrite on Early-STD Reuse-in-Place (`PSQ §3.2 :218`):**
     - When STD arrives before STA, `write_data(tid, vsq_id, vs_value[VLEN])` writes the un-routed `vs_value[VLEN]` into `data[slot].data` of a `data_only` PSQ entry.
     - When STA later arrives (`write_addr` call 1 of `psLsElem`), `PSQ §3.2 :218` says the parked slot may be **reused in place** ("`write_addr` supplies its address fields, **element set** and chain link; its own elements' bytes are the parked value's, already in its buffer").
     - First, `data[slot].data` cannot simultaneously hold both `write_addr`'s **element set** (`elem_to_cflow`) and the un-routed `vs_value[VLEN]`!
     - Second, for a multi-cflow uop (`psLsElem > 1`), calls `2 .. psLsElem` of `write_addr` arrive over the next `psLsElem - 1` cycles and need the original `vs_value[VLEN]` to route their own elements' bytes; if `data[slot].data` is overwritten on call 1 (or if its bytes are shifted/rotated in place for cflow 1's bank alignment), the source bytes for cflows `2 .. psLsElem` are corrupted!
- **Recommended Fix:**
  - **For Scalar STD (`StoreUnit §3.3 #1`):** Gate chain-iterating STD delivery on `addr_arrived_cnt[(tid, vsq_id)] == psLsElem_latched[(tid, vsq_id)]` (full STA arrival), or keep the scalar STD pending in `std[p]` until the second cross-line cflow's `write_addr` completes.
  - **For Early-STD (`PSQ §3.2` / `StoreUnit §3.5`):** Keep vector STD data in `StoreUnit.vstd[(tid, vsq_id, uop_idx)].vs_value[VLEN]` until all `psLsElem` cflows have been allocated and written (which `vstd` already holds!), and restrict PSQ `data_only` entries to **scalar** early-STD stores (where `data` is at most 8B, or routed to 1–2 cflows once `addr_arrived_cnt == psLsElem_latched`).

---

### [CRIT-6] AMO Replay (`ADR 0044 Q8`) Fails to Clear `amo_std_done` and Claims an Impossible "Fresh `lq_idx`"
- **Locations:**
  - `LSQv2_StoreUnit_SubBlock_Spec.md:178` (§3.3 #3, Replay bullet)
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:125` (§2, `state_pending_lq[tid][lq_idx].amo_std_done`), `:256` (§3.7 #4)
  - `LSQv2_LoadUnit_SubBlock_Spec.md:148` (§3.3 #1, STD gate)
- **Description:**
  1. **Impossible "Fresh `lq_idx`" Claim:**
     `StoreUnit §3.3 #3` (`:178`) states:
     > "Replay (ADR 0044 Q8, ruled 2026-10-30, option (b)): an AMO fully re-executes. A replayed AMO is a fresh atomic attempt, correct because the victim never drained: **the load half re-issues with a fresh LRQ entry and a fresh `lq_idx`**, and `amo_old_value` routes by the stable VSQ id"
     
     In LSQv2, `lq_idx` is a **dispatch-allocated VLQ position** (`VLQ §3.1`, allocated in strict program order by `enq_alloc` at `state_enq_ptr`). An instruction re-issuing from the IQ mid-window **cannot** call `VLQ.enq_alloc` to get a "fresh `lq_idx`"! Moreover, because an AMO is victimized only when an **older** store `W` (`vsq_id < sq_snap`) has not yet drained, the AMO's load half is guaranteed by `AMO-DRAIN` (`C_ST`: `drain_frontier ≥ sq_snap`) to still be **waiting in the LRQ** with its original `lq_idx` and `lrq_idx`! If the IQ re-issues `execute_load` for the AMO, `LoadUnit s0` will call `generation_alloc` a second time for the same uop, violating `LRQ`'s single-entry-per-cflow invariant!
  2. **`amo_std_done` Not Cleared on Replay-Free:**
     When the AMO's SQ half first accepted STD, `Parent` set `state_pending_lq[tid][lq_idx].amo_std_done = True` (`Parent §2 :125`). When the AMO's SQ half is later **replay-freed** by the PSQ-full search, its PSQ entry (holding `rs2`) is deallocated — **but no rule in `PSQ` or `Parent` clears `amo_std_done` on replay-free**! If `drain_frontier` then reaches `sq_snap` before the AMO's re-STD lands, the AMO's load half in the LRQ sees `amo_std_done == True`, reads memory, completes, and fires `amo_old_value` while the SQ half has **no PSQ entry and no `rs2` operand**!
- **Recommended Fix:**
  - Do **not** re-issue the AMO's load half from the IQ on a store-side PSQ-full replay (the load half is already waiting in the LRQ on `C_ST` because `drain_frontier < sq_snap` holds whenever an older store `W` triggers a PSQ-full search!).
  - On `replay_free(tid, vsq_id)`, clear `amo_std_done := False` on the matching `state_pending_lq[tid][lq_idx]` record (where `amo_sq_phys_idx == vsq_id`), so the LRQ/LoadUnit STD gate holds the load half until the replayed SQ half's re-STD re-establishes `rs2` in its new PSQ entry.
  - Add `tid` to `amo_old_value(tid, sq_phys_idx, data, size)` so the shared `StoreUnit` can disambiguate `sq_phys_idx` (= `vsq_id`, which is per-thread) across threads.

---

### [HIGH-7] VectorLSQ IQ-Entry Residence (`SQ-Q19`) Prematurely Frees Before Store Replay
- **Locations:**
  - `LSQv2_VectorLSQ_SubBlock_Spec.md:71` (`execute_vec_store`), `:95` (§2, iq-idx latch), `:124` (§3.1 #3), `:138` (§3.3 #3)
- **Description:**
  Under `SQ-Q19`, the per-instruction vector record is the **IQ entry**, and its residence ends when the instruction's last sibling edge lands in time (`set_store_delivery_done(tid, uop_id)` for stores, `VectorLSQ §3.3 #3 :138`).
  - If all sibling uops of a vector store instruction complete their first STA+STD pass, `set_store_delivery_done` has fired for every sibling, so the **IQ entry's residence ends and its iq-idx latches are dropped**.
  - If an **older** store (delayed by a TLB miss or long address dependency) subsequently reaches STA and triggers a PSQ-full search, it can select one of those younger vector store uops (which is not yet `canWB`) as a **victim** and replay-free it!
  - Even though `W2-PF12(a)` (`VectorLSQ :71`) says the re-issued uop re-latches its iq-idx tracking entry on `execute_vec_store`, the underlying IQ entry residence already ended when the first pass finished, and the second `set_store_delivery_done` will trigger a duplicate last-sibling completion!
- **Recommended Fix:**
  - Under `ADR 0044`, because any store uop Younger than `psq_cmt_ptr` can be replay-freed, a store instruction's residence cannot be finalized at its first `set_store_delivery_done`; it must remain live until `psq_cmt_ptr` passes all sibling uops of the instruction (aligning IQ/NSQ holder release with `psq_cmt_ptr`, as `Parent §3.6 rule 6` already does for the NSQ holder).

---

### [HIGH-8] PSQ Accept-Release Slot-vs-Credit Divergence Causes Spurious PSQ-Full Search & Self-Replay Livelock
- **Locations:**
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:122` (§2, `outstanding_beats`), `:172` (§3.0), `:189` (§3.0 `eorn`), `:261` (§3.5, Accept-completion vs. response-completion)
- **Description:**
  Per the `2026-11-04` accept-release ruling (`PSQ :261`):
  - When a drain beat is **accepted** by the D-Cache bridge (`dcache_store_pa_req`), the PSQ immediately pops the drain cursor, **increments `free_credits` (`+1`)**, **increments `eorn` (`+1`)**, **advances `psq_resv_ptr`**, and **fires `uop_drained`**.
  - However, **the physical PSQ slot (`ps_idx`) is NOT returned to `psq_free_list` at accept**:
    > "`PSQ :122`: a record stays occupied from its beat's accept until its response drops it, and the drain engine issues no beat whose `idx` record is occupied — **the slot's `idx` is reusable only after the response, so the slot returns to `psq_free_list` at resp, not at the accept-timed pop.**"
  - And after `StoreDCacheResp` arrives, `psq_free_list.free(mask)` still takes **at least 1 more cycle** (plus `free_width = 4` drain pacing, `LQSupport §3.5 FL-2`) before the slot is allocatable by `write_addr`!
  - **Consequence:**
    During the `accept → StoreDCacheResp → FL-2 drain` window, `free_credits`, `eorn`, and `psq_resv_ptr` all report that the slot has been freed, waking/promoting a waiting store `W` from the NSQ to issue `write_addr`. When `W` reaches `write_addr`, `psq_free_list` is **still empty** (because the slot hasn't returned from `StoreDCacheResp` + `FL-2` yet!), causing `W` to falsely trigger a PSQ-full search, debit `eorn`, and self-replay!
- **Recommended Fix:**
  - Decouple the `StoreDCacheResp` transaction tag from the physical PSQ slot index `ps_idx` (e.g., use a small dedicated `StoreRespTag` ID from `outstanding_beats` on `dcache_store_pa_req.idx`, since the data beat has already been sent on `dcache_store_pa_req` at accept!), **or** delay the `psq_resv_ptr` advance and `free_credits` increment until the slot is actually returned to `psq_free_list`.

---

## Part II: Cross-Spec Consistency, Clarity, and Self-Containment Audit

### 1. Cross-Spec Inconsistencies & Incomplete Ruling Propagations

| ID | Severity | Files & Lines | Inconsistency Description |
|---|---|---|---|
| **CON-1** | **HIGH** | `Block:38-63, 79, 444, 723`<br>`Parent:38, 199, 205-225, 319, 329`<br>`PSQ:53, 273, 276, 286`<br>`TB:157, 169, 185` | **5 vs. 6 Published VSQ-id Frontiers (`resp_frontier` incomplete landing):**<br>• `Block :40, :443, :705`, `Parent :38`, `VSQ :13, :49, :75`, and `PSQ :273, :286` state there are **six** published frontiers (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`).<br>• Yet `Parent §3.4` (`:199`) — the **declared publication home** — says *"The frontier count is FIVE"*, **omits `resp_frontier` from the §3.4 publication table (`:205-225`)**, and asserts in `Parent §6` (`:319, :329`) that *"the frontier set is FIVE everywhere in this file"*.<br>• `Block §0` (`:38-63` table & `I17 :79`), `Block §3.6` (`:444` consumer list), `Block §7(d)` (`:723`), `PSQ §1.2` (`:53`), and `TestbenchInjection` (`:157, :169, :185`) also still state **five** frontiers and omit `resp_frontier`. |
| **CON-2** | **HIGH** | `PSQ:28, 42` vs.<br>`PSQ:155, 218`, `StoreUnit:175`, `Block:440, 623` | **Contradictory AMO STD Write Rules in `PSQ` (`C-3` Single-Write vs. `C-C21` Two-Write):**<br>• `PSQ §0` (`:28`) states: *"STD accept for an `is_atomic` slot writes NO slot (C-3 — the RMW result is the only `write_data`)"* and `PSQ §1.1` (`:42`) repeats: *"the AMO RMW result is the slot's ONE write (C-3)."*<br>• `PSQ §2` (`:155`), `PSQ §3.2` (`:218`), `StoreUnit §3.3 #3` (`:175`), and `Block §3.6`/`§6.3` state the opposite (`C-C21`): STD accept for `is_atomic` **does** call `write_data(..., amo_outcome=none)` to capture `rs2` with `dataValid=False`, and the RMW completion issues a **second** resolution `write_data(..., amo_outcome=resolved)`. |
| **CON-3** | **HIGH** | `Parent:76, 98`<br>`RAW:42, 116` | **Shared `store_addr_writeback` Single Outer `tid` vs. Multi-Thread Shared Producers:**<br>• `Parent W4` (`:76`) and `W4b` (`:98`) state that all store-side RAW fire sites share the single 1-call/cycle `store_addr_writeback(tid, stores: [...])` port with **no arbiter needed** because `P0Slots = 4` covers the sum of producers.<br>• However, the producers (`storeAddrPorts = 2`, `VStoreAddrPorts = 1`, `DeferredFirePorts = 1`) are **shared across threads**, so in a single cycle they can emit cflows belonging to **different `tid`s**, whereas `store_addr_writeback` has only a **single outer `tid` parameter** used by `RAW §3.3 P0` (`:116`, `entries[i].tid == S.tid`) for all slots in the call! `tid` must be per-slot inside `stores`, or same-cycle cross-thread fires cannot be merged into one call. |
| **CON-4** | **MEDIUM** | `Block:440`<br>`Parent:92`<br>`LoadUnit:95`<br>`StoreUnit:68` | **`amo_old_value(sq_phys_idx, data, size)` Missing `tid` Argument:**<br>• `StoreUnit §1.1` (`:68`) states that `amo_old_value` is keyed by `(tid, vsq_id)` because `vsq_id` (`= sq_phys_idx`) is a per-thread value and `StoreUnit`/`LoadUnit` are shared across threads.<br>• Yet the signature in all 4 files is `(sq_phys_idx, data, size)` with **no `tid` argument**! |
| **CON-5** | **MEDIUM** | `Block:288`<br>`PSQ:189` | **`EORN = 0` Violates `MinimalLsqV2Config` Dispatch-Bundle Bound (`G-27`/`G-46`):**<br>• `Block §2.6` (`:288`) proves `MinimalLsqV2Config` (`PSQSize=16, ORBSize=8`) is legal *only* because `ORBSize` was overridden from `PSQSize/4 = 4` to `PSQSize/2 = 8` (`§20 G-46`) so that `PSQCredits = 24 ≥ 22` (`MaxFlowNum + 2·(StoreInsertPorts-1)`).<br>• Yet `PSQ §3.0` (`:189`) allows `eorn` to debit down to `0` and never recover on squash/cancel, reducing the admission cap `PSQSize + eorn` at `MinimalLsqV2Config` to `16 < 22`, re-breaking the bundle bound! |
| **CON-6** | **MEDIUM** | `TestbenchInjection:141, 185, 200` vs.<br>`Block:35`, `PSQ:114, 172` | **Testbench Credit Conservation Formula Uses 4 Terms Instead of 5:**<br>• `Block §0` (`:35`) and `PSQ §3.0` (`:172`) state there are **five** credit mutators (`reserve_credits`, STA release, drain frees, squash cancel return, and **replay-free**).<br>• `TestbenchInjection §4 #4` (`:157`) and `§6` (`:185`) still specify `credit_conservation_counter` as the **four-term** formula `reserved − STA-released − drained − cancelled = 0`, omitting `replay-free` and the re-promotion take! |
| **CON-7** | **LOW** | `LQSupport:8, 175`<br>`TestbenchInjection:141` | **Residual `ORB` References in Live Text:**<br>• `LQSupport` header (`:8`) still says `(the PSQ free list + the ORB free list — ADR 0043 §2/§5)` and `LQSupport §8` (`:186`) says `credits <= psq_free_list.size + orb_free_list.size` against "both accumulated instances" even though the ORB FreeList instance was deleted by `ADR 0044`. |

---

### 2. Self-Containment Gaps & Unvalued Parameters

While the specification set is commendably thorough in documenting its internal interfaces and state machines, the following items prevent it from being 100% self-contained as a standalone implementation blueprint:

1. **`NSQSize` Has No Numeric Value or Formula (`Block §2.2 :207`, `§2.4 :263`, `Parent §3.6 #4 :249`):**
   - After `ADR 0044` expanded the NSQ from a vector-store-only park (`NSQSize = MaxFlowNum = 16`) to an all-store FIFO holding `Instruction` references until `psq_cmt_ptr` passes them, `NSQSize` was replaced with `"parameter (re-derived) — no number is stated here; the re-derivation is owed"`.
   - **Suggestion:** Since every store in the NSQ already occupies a `VSQ` entry (`vsq_id`) from dispatch until `FREE/DEALLOC` (which is strictly after `psq_cmt_ptr` passes it), **`NSQSize` should simply be `VSQSize` (128 parity / 32 minimal)**, or merged directly into the `VSQ` entry table!
2. **`iq_completion_port_width` (`W` on `fu_real_complete`) is `"value TBD"` (`Block §3.1 :344`):**
   - `fu_real_complete(tid, vec[W]: [{valid, cluster_id, iq_local_id}])` leaves `W` as `"value TBD"`. It should be fixed in `Block §2.3` (e.g., `W = LoadPorts + VLoadPorts = 4`).
3. **`EpochW` Has No Concrete Bit-Width (`Block §2 :164`):**
   - Left as `"config (n)"` with an unbounded `int` in CL and `"an RTL instantiation picks n large enough"`. For hardware self-containment, a concrete width (or a wrap-safe epoch management scheme, see Part IV) is needed.
4. **`L1_HIT_LAT` and `L2_HIT_LAT` Are Unvalued (`LoadUnit §3.8 :184`, `Block §9 :902`):**
   - `ISS_LAT = 2` and `WAKE_LEAD = 3` are fixed, but `L1_HIT_LAT` (e.g., 3 or 4) and `L2_HIT_LAT` have no default values in `Block §2`.
5. **Undischarged Liveness Proof for `ADR 0044` PSQ-Full Search + NSQ Replay (`PSQ §0 :25`, `§3.6 :269`):**
   - The spec candidly notes that the liveness proof replacing the deleted ORB standing exchange is undischarged. As shown in **[CRIT-1]**, **[CRIT-4]**, and **[HIGH-8]**, there are indeed concrete deadlock/livelock scenarios in the current `ADR 0044` rules that must be fixed before liveness holds.

---

### 3. Clarity & Readability Assessment ("Patch-Log" Accretion)

The single biggest barrier to clarity across all 15 files is **editorial accretion**:
- Almost every section contains inline strike-throughs (`~~...~~`), multi-epoch historical debates, and nested supersessions (e.g., a base rule from Gate 2, amended by `§14 G-x`, re-scoped by `§15 R-x`, overridden by `§20 M-x`, and then partially struck by `§20 G-31`, `SQ-Qxx`, and `ADR 0044`).
- For example, in `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:11` (the `ADRs carried` header block), a single blockquote spans **over 6,000 words** on a single line!
- Similarly, in `LSQv2_StoreUnit_SubBlock_Spec.md` and `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`, the `is_frag1` story is told as a 4-stage historical narrative (`ADR 0005` fragment $\rightarrow$ `g-frag1` kept dead bit $\rightarrow$ `§20 M5` store line index $\rightarrow$ `§20 G-9` drain-0 split $\rightarrow$ `§20 G-31 / C-C23` line-index struck, always `0` on store side), when the actual live rule is one sentence: *"On the store side, `is_frag1` is always `0` on every `translate_req`, `dcache_store_pa_req`, and response; on the load side, `is_frag1` is `1` only for the high-line pass of a line-crossing scalar load."*
- **Recommendation:** Move all ruling provenance, strike-throughs, and amendment history exclusively into `§7 (v1 Delta)` / `§8 (Open Items / Tombstones)` or a separate `CHANGELOG.md`, leaving `§0–§6` as clean, declarative, current-state specifications.

---

## Part III: Hardware Implementation Friendliness Analysis

Is this architecture hardware-implementation friendly? **The high-level sub-queue decomposition (splitting VLQ/LRQ/RAR/RAW/VSQ/PSQ/MergeBuffer) is hardware-inspired (following XiangShan Kunminghu), but several specific mechanisms introduced in LSQv2 are NOT hardware-friendly and would create severe timing, area, or routing bottlenecks in RTL:**

### 1. Single-Cycle Full-Uop Vector Coalescing at `StoreUnit STA s0` (`StoreUnit §3.1a :160`, Staging Fork `D2`)
- **What the spec requires:**
  While `LoadUnit` splits vector coalescing into `s0a` (streaming 1 cflow/cycle for strided/indexed/segment modes) and `s0b`, `StoreUnit §3.1a` (`:160`) explicitly rules (`Staging fork D2`):
  > "the store side keeps whole-set compute at s0: **the uop's full cflow set is computed here, in the STA s0 cycle, for every mode (deterministic, strided, segment, indexed alike)**"
  And `PSQ §3.1` (`:195`) requires `psLsElem` (the total cflow count for the uop after line coalescing and bank-conflict splitting across all flows) to be known on the **very first `write_addr` call at `s1`**.
- **Why this is hardware-hostile:**
  - For an indexed/scatter or strided vector store at `EEW = 8`, a single uop has `MaxFlowNum = 16` flows at `VLEN = 128` (and **32 flows at `VLEN = 256`, 64 flows at `VLEN = 512`**!).
  - Computing the full cflow set in **one `s0` cycle** requires:
    1. `MaxFlowNum` parallel 64-bit AGU additions (`base_vaddr + idx_operand[e]`),
    2. An **all-pairs $\binom{\text{MaxFlowNum}}{2}$ 58-bit cache-line address comparator matrix** (120 comparators at `VLEN=128`; **2,016 comparators at `VLEN=512`**!) to group active flows by cache line, AND
    3. Per-line bank-conflict multiplicity counting across `VLENB` banks to determine `psLsElem` and partition conflicting flows into separate cflows!
  - In real high-frequency OoO CPUs (including XiangShan!), scatter/gather coalescing is **pipelined or window-bounded** (e.g., coalescing only within adjacent elements or streaming 1–2 elements per cycle), and credits are released incrementally as flows are coalesced rather than requiring the global `psLsElem` on cflow #0's `s1`!

### 2. Single-Cycle Full-Window Forwarding CAM + Youngest-Match Selector (`PSQ §3.3`, `§5 :332`)
- **What the spec requires:**
  `PSQ §5` (`:332`) states:
  > "**Single-stage PA-based forwarding** replaces XS's 3-stage pipeline: v2 matches on the uniform `{line PA, bitmap}` key directly (the translation is in hand at the load's s2)"
  Across `LoadPorts = 3` simultaneous load queries at `s2`, each query searches all `PSQSize` entries (`64` at `VLEN=128`, `128` at `VLEN=256`, `256` at `VLEN=512`):
  - 58-bit `line_paddr` CAM match,
  - 64-bit `byte_present` overlap check (`B ∩ entry.byte_present ≠ ∅`) and subset check (`B ⊆ entry.byte_present`),
  - `VSQSize × VSQSize` age-matrix filtering (`vsq_id < Q.sq_snap`),
  - **Single youngest match** selection across all matching suppliers and CBO blockers (no byte-level merging across stores, `ADR 0043 §4`), followed by `VLEN`-bit data read and byte rotation, all in **one cycle (`s2 -> s3`)**!
- **Why this is hardware-hostile:**
  - XiangShan pipelines forwarding across `s1` (VA/partial-PA CAM match + age matrix) and `s2` (data mux + byte-level youngest merge) specifically because a 64-to-256-entry CAM + age-matrix reduction + data mux cannot close timing in a single cycle at GHz frequencies.
  - Furthermore, **forbidding multi-store byte merging (`C_SMF` on any partial cover)** (`PSQ §3.3 #2`) hurts both hardware performance and software idioms (see Part IV, Recommendation 3).

### 3. Direct Per-Cflow Partial Writes to the Physical VRF (`MergeBuffer §3.1 #2`, `ADR §20 G-35`)
- **What the spec requires:**
  To save `MergeBufferSize × VLEN` bits of storage in the MergeBuffer (`16 × 128b = 256 Bytes` at `VLEN=128`), `ADR §20 G-35` eliminated `data_bytes` from `MergeBuffer` slots and mandated that **every arriving load cflow beat directly performs a partial byte-masked write into the physical Vector Register File (`dest_vec_reg`)**, with the first arriving beat (and any faulting beat under `W2-PF13(a)`) performing a full-register policy initialization write using `old_vd`.
- **Why this is hardware-hostile:**
  - **VRF Write-Port Contention & Area Explosion:** A physical VRF is a large, multi-read/write-ported register file shared across all vector execution pipelines (VALU, VFMA, VDIV, VPERM, VLD). Writing to the VRF on **every cflow beat** (up to `LoadPorts = 3` beats/cycle, and up to `MaxFlowNum = 16..64` writes per uop!) instead of **once per uop** (`≤ VLoadPorts = 1`/cycle) increases VRF write-port demand from the LSQ by **3× peak and up to 16×–64× dynamic energy/writes**!
  - **Byte-Enable Cost in VRF SRAM/Regfile:** Supporting arbitrary scattered byte-enables on VRF write ports (plus a 128b–512b mux for `old_vd` / `1`s initialization on the same write path) requires byte-strobed flip-flops or read-modify-write banks in the VRF, costing far more area and power in the VRF than a 16-entry × 16B (`256B`) local gather buffer in the MergeBuffer!
  - **Still Holds `old_vd[VLEN]` in the MergeBuffer Anyway!** Notice `MergeBuffer §2` (`:69`) and `§3.4 #1` (`:133`, `W2-PF13(a)`): because an out-of-order fault arrival must *re-initialize* lanes `≥ fault_elem` from `old_vd`, the MergeBuffer slot **still stores `old_vd[VLEN]`** until completion! So the slot did not even save the `VLEN`-wide register per slot during the fault window!

### 4. Combinational Link-List / All-Cflow Scans for 7 Prefix Frontiers (`PSQ §3.8`)
- **What the spec requires:**
  `PSQ §3.8` computes 6 ordering frontiers (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`) plus `psq_cmt_ptr`. Their per-VSQ-entry predicates require knowing whether **all** cflows of `vsq_id` are PSQ-resident, whether **none** is `stale/Nacked`, whether **all** have `dataValid`, and whether **all** have `raw_check_settled`.
- **Why this is hardware-hostile:**
  - In `PSQ §2`, cflows of a `vsq_id` are chained in a singly-linked list (`VSQ.link_head` $\rightarrow$ `PSQ.ctrl[i].link_next`) of length up to `MaxFlowNum` (16..64).
  - Walking a pointer-linked list combinationally every cycle for every `vsq_id` in `[frontier_ptr, enq_ptr)` is **impossible in single-cycle hardware** (`PSQ §2 :98` acknowledges this for `addr_arrived_cnt`: *"a traversal is not single-cycle hardware"*).
  - While `C-E37` added `addr_arrived_cnt[(tid, vsq_id)]` for arrival counting, **no equivalent per-`vsq_id` counters exist in `PSQ §2` for `data_valid_cnt`, `stale_nack_cnt`, or `raw_settled_cnt`**! Without per-`vsq_id` counters (or a `PSQSize`-wide parallel reduction per `vsq_id`), evaluating `data_ready`, `st_addr_ready`, `visibility`, `retire_ready`, and `psq_cmt_ptr` requires either traversing linked lists or a `VSQSize × PSQSize` (`128 × 64`) crossbar reduction every cycle.

### 5. `VLQ` and `VSQ` Unbounded / Full-Window Single-Cycle Prefix Walks (`VLQ §3.3 :112`, `PSQ §3.8 :278`)
- `VLQ §3.3` (`:112`) specifies that the completion-driven dequeue scan walks up to **`VLQSize = 120` (480 at `VLEN=512`) entries in a single cycle** (`VLQ §5 :164` notes this is a CL divergence from XiangShan's `CommitWidth = 8` cap).
- In hardware, a 120-to-480-entry priority/prefix scan in 1 cycle is impractical; capping the dequeue scan at `CommitWidth` (e.g., 4 or 8 entries/cycle) is trivial and hardware-accurate.

---

## Part IV: Recommendations to Improve Performance and Hardware Cost

### Recommendation 1: Replace the `ADR 0044` Over-Reserved `PSQ` + Replay-Search Machinery with Exact-Credit Dispatch or a Small Post-STA Staging FIFO
- **Problem:**
  `ADR 0044` deleted the `ORB` array (16 entries) to save area, but kept `PSQCredits = PSQSize + ORBSize` (over-reserving the 64-entry PSQ by 16 credits). Because dispatch hands out 80 credits for 64 physical slots, `ADR 0044` had to introduce:
  - `psq_resv_ptr` and `psq_cmt_ptr` pointers,
  - An **all-commit ROB head stall gate** (`Parent §3.4 :197`: blocks *all* ROB commits, even ALU instructions, and halts physical register reclamation whenever `psq_cmt_ptr` is held!),
  - A PSQ-full victim search (`PSQ §3.1`),
  - `replay_free` credit/fact reset + `StoreSet` LFST resurrection (`W34`),
  - All-store NSQ `Instruction` holders + `W33 replay_notify` to re-issue stores through the IQ, and
  - Adaptive `eorn` debit/recovery counters.
  As shown in **[CRIT-1]**, **[CRIT-2]**, **[CRIT-4]**, **[CRIT-6]**, and **[HIGH-7]**, this machinery is complex, error-prone, and introduces severe performance penalties (blocking *all* ROB commits and PRF reclamation on `psq_cmt_ptr`, plus re-issuing stores from the IQ).
- **Hardware & Performance Improvement:**
  - **Option A (Simplest, Zero Replay Hardware):** Set `PSQCredits = PSQSize` (64 credits = 64 physical slots; or 80 physical slots if 80 credits are desired) and **release unused credits (`nsLsElem − psLsElem`) at STA**!
    - Why did `ORBSize` exist in the first place? Only to absorb the `nsLsElem − psLsElem` over-reservation *between dispatch and STA*!
    - Notice that a pre-STA store **does not occupy a physical PSQ slot yet** (PSQ slots are allocated at STA!). Only `nsLsElem` *credits* are reserved at dispatch, and the moment the store reaches STA (`s0`/`s1`, typically 1–3 cycles after dispatch when operands are ready), it immediately releases `nsLsElem − psLsElem` credits!
    - If `PSQCredits = PSQSize`, **a store that has reserved `nsLsElem` credits is 100% guaranteed to find `psLsElem ≤ nsLsElem` free physical PSQ slots at STA** (subject only to the 1–4 cycle `FreeList` drain lag `FL-2`, which a 4-entry STA skid buffer absorbs)!
    - **Impact:** Eliminates **100%** of PSQ-full victim searches, `replay_free`, `W33 replay_notify`, `W34` LFST resurrection, `psq_cmt_ptr` all-commit ROB stalls, `psq_resv_ptr` retreats, `eorn`, AMO/SC replay hazards, and NSQ `Instruction` holders after issue! If slightly more dispatch slack is desired for un-STA'd stores, simply increasing `PSQSize` from 64 to 72 or 80 costs only `8–16 × ~32B ≈ 256–512 Bytes` of SRAM/flops — **far smaller** than the area of the all-store NSQ `Instruction` holders + replay search + `W33`/`W34` replay plumbing, and with strictly better IPC!

### Recommendation 2: Restore Local Data Gathering in `MergeBuffer` Instead of Per-Cflow Partial VRF Writes (`§20 G-35`)
- **Problem:**
  `ADR §20 G-35` removed `data_bytes[VLENB]` from the 16-entry `MergeBuffer` (saving only `16 × 16B = 256 Bytes` at `VLEN=128`), and instead writes every arriving cflow beat directly into the physical VRF, while **still keeping `old_vd[VLEN]` in the MergeBuffer slot** (`MergeBuffer §2 :69`) to handle `vma`/`vta`/`vstart` initialization and `W2-PF13(a)` fault re-initialization.
- **Hardware & Performance Improvement:**
  - Keep a `VLEN`-bit data buffer per `MergeBuffer` slot (initialized from `old_vd` / `1`s when `vec_exec_context` arrives, so **`old_vd[VLEN]` does not need to be stored separately!**).
  - Gather arriving cflow beats into that single `VLEN`-bit slot buffer (which is therefore **area-neutral** against storing `old_vd[VLEN]`!), and perform **one full-VLEN write to the VRF at `create_vec_load` completion**.
  - **Benefits:**
    1. **Zero net storage increase in `MergeBuffer`** (replaces `old_vd[VLEN]` with the pre-initialized gather buffer `data_bytes[VLENB]` — same `16 × 128b` storage!).
    2. **Reduces VRF write-port traffic from LSQ by up to 16×** (1 write per uop instead of up to 16 per-cflow partial writes + fault re-initialization writes).
    3. Eliminates the need for byte-granular write enables on the VRF write ports.
    4. Eliminates the need for `W2-PF13(a)` fault-time VRF re-initialization (if a non-`fof` fault occurs, the slot is simply discarded without ever touching the VRF; if an `fof` truncation occurs at `fault_elem`, the slot masks elements `≥ fault_elem` to the tail policy before its single `create_vec_load` VRF write!).

### Recommendation 3: Speculate `nsLsElem = 1` for Aligned Scalar Stores (or Decode Alignment from Immediate/Base) Instead of Always Reserving `2` Credits
- **Problem:**
  `ADR §15 R4` reserves `nsLsElem = 2` credits at dispatch for **every** scalar store because a scalar store *might* cross a 64B cache line. In real workloads, `>98%` of scalar stores (`sb`, `sh`, `sw`, `sd`) are naturally aligned (and `sb` — 1-byte store — can **never** cross a 64B cache line under any address!). Reserving 2 credits for every scalar store halves the effective dispatch credit pool for un-STA'd scalar stores.
- **Hardware & Performance Improvement:**
  1. **Immediate Zero-Cost Win for `sb`:** A 1-byte store (`mem_size == 1`, `sb`) can **never** cross a 64B cache line! Its static worst-case cflow count is **1**, never 2. Setting `nsLsElem = 1` for `sb` is 100% static at decode/dispatch and violates no invariant.
  2. **General Scalar Stores:** Reserve `nsLsElem = 1` credit per scalar store with a small shared cross-line reserve pool (e.g., 4 credits reserved for line-crossing scalar stores, or stalling only the rare cross-line store at STA if the last credit is taken). This nearly **doubles** the number of un-STA'd scalar stores that can be dispatched before NSQ parking.

### Recommendation 4: Support Byte-Level Store-to-Load Forwarding Merge Across PSQ Entries (Eliminating `C_SMF` on Same-Line Multi-Store Cover)
- **Problem:**
  `ADR 0043 §4` and `PSQ §3.3 #2` rule that if the single youngest matching PSQ entry covers a load's requested bytes `B` only partially (even if an older PSQ entry in the same line covers the remaining bytes, or a single vector scatter uop split into two bank-conflicting cflows on the same line covers `B`), the PSQ returns `incomplete` $\rightarrow$ **`C_SMF` replay**, forcing the load to stall until the blocking store **drains to L1 D-Cache after ROB commit**!
- **Performance Impact:**
  - In common C/C++ code patterns (struct field initialization followed by a wider load, byte/halfword stores followed by a word/dword load, or stack spills), forcing the load to wait until the store retires at the ROB head and drains to D-Cache adds **20–100+ cycles of penalty** per occurrence.
- **Hardware & Performance Improvement:**
  - For scalar loads (8 bytes max, within an aligned 8B word of the 64B line), perform **per-byte youngest-match forwarding** across the 8 bytes of the target 64-bit word (as XiangShan and BOOM do). Each of the 8 byte lanes independently selects the youngest PSQ entry matching its `(line_paddr, byte_idx)`.
  - If all requested bytes hit `dataValid` entries, forward the merged 8B word in 1 pass; only raise `C_SMF` if a byte lane is partially written in memory and partially in the PSQ where the load's D-Cache read data isn't merged with forwarded bytes (or merge the forwarded byte mask with the D-Cache read response at `s3`!).
  - **Merging forwarded bytes with the `s3` D-Cache read response** (since `LoadUnit s2` *already* issues `dcache_load_pa_req` in parallel with `forward_query`!) completely eliminates `C_SMF` for partial store-to-load overlaps: bytes covered by younger stores come from `forward_resp`, and uncovered bytes come from `LoadDCacheResp`!

### Recommendation 5: Pipeline Vector-STA Coalescing (`s0a` / `s0b`) Symmetric with `LoadUnit`
- **Problem:**
  `StoreUnit §3.1a` (`D2` staging fork) forces Vector-STA to compute all cflows of a uop in a single `s0` cycle, whereas `LoadUnit §3.1a` (`C-A14`) splits vector coalescing into `s0a` (streaming 1 cflow/cycle for strided/segment/indexed) and `s0b` (translate/birth).
- **Hardware & Performance Improvement:**
  - Unify `StoreUnit` with `LoadUnit`'s `s0a`/`s0b` staging: form 1 cflow per cycle at `s0a`, issue its `translate_req` at `s0b`, and release the unused credits `nsLsElem − psLsElem` at the **end** of the uop's coalescing pass (when the last flow is processed and `psLsElem` is naturally known by a simple counter!) rather than on the *first* `write_addr` call.
  - **Benefits:**
    1. Eliminates the massive all-pairs 16-to-64-flow address comparator matrix in `StoreUnit s0`.
    2. Allows `StoreUnit` and `LoadUnit` to share the exact same hardware coalescer module.
    3. Simplifies `PSQ` cancel-return arithmetic (`§20 G-1`): if `nsLsElem − psLsElem` is released when the *last* cflow of the uop is allocated (instead of the *first*), a cancel mid-run (`k < psLsElem`) simply returns `nsLsElem − k` (the unallocated remainder of `nsLsElem`), eliminating `psLsElem_latched`!

### Recommendation 6: Replace Combinational Link-List Frontier Walks with Per-VSQ-Entry Cflow Counters
- **Problem:**
  `PSQ §3.8` defines 6 frontiers + `psq_cmt_ptr` whose per-VSQ-entry predicates quantify over all cflows of a `vsq_id`. Only `addr_arrived_cnt` is maintained as a counter (`C-E37`).
- **Hardware & Performance Improvement:**
  - Maintain three small `NsLsElemW`-bit (`5`-bit at `VLEN=128`) counters per `vsq_id` in the VSQ/PSQ:
    1. `unsettled_addr_cnt[vsq_id]` (initialized to `nsLsElem` at admission, adjusted by `-(nsLsElem - psLsElem)` at coalesce end, decremented when a cflow's valid PA + `raw_check_settled` lands, incremented if marked `stale`).
    2. `unsettled_data_cnt[vsq_id]` (decremented as each cflow sets `dataValid`).
    3. `undrained_cnt[vsq_id]` (decremented as each cflow drains).
  - Then every per-VSQ-entry frontier predicate reduces to a **single zero-compare (`cnt == 0`)** per VSQ entry, eliminating all combinational linked-list traversals and `VSQSize × PSQSize` reductions!

---

## Part V: Per-File Summary Matrix

| # | Spec File | Consistency & Clarity | Functional / HW Issues Found |
|---|---|---|---|
| 1 | `LSQv2_Block_Spec.md` | Mixes 5-frontier (`:79`, `:444`, `:723`) and 6-frontier (`:40`, `:64`, `:443`, `:705`) counts; missing `resp_frontier` row in `§0` and consumer in `§3.6`; `NSQSize` and `W` (`fu_real_complete`) left unvalued. | `[CRIT-1]`, `[CRIT-2]`, `[CON-1]` |
| 2 | `LSQv2_LSQParentCL_SubBlock_Spec.md` | `§1.2a :38` says 6 frontiers while `§3.4 :199`, `:205-225`, `:319`, `:329` say 5 frontiers and omit `resp_frontier`; `W4`/`W4b` shared `store_addr_writeback` lacks per-slot `tid`; `state_pending_lq.amo_std_done` not cleared on replay-free. | `[CRIT-1]`, `[CRIT-2]`, `[CRIT-6]`, `[CON-1]`, `[CON-3]` |
| 3 | `LSQv2_LQSupport_SubBlock_Spec.md` | Cleanest file in the set; minor residual ORB references in header (`:8`) and `§8` (`:186`). | `[CON-7]` |
| 4 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | Logically coherent; `VLQSize`-wide single-cycle dequeue scan (`§3.3 :112`) should be capped at `CommitWidth` for RTL friendliness. | HW scan width (`§3.3`) |
| 5 | `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | Coherent and well-specified; `rar_p0` staging array has a sound backpressure bound (`≤ LoadPorts`) via `LoadUnit s3` park. | None (sound) |
| 6 | `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | `nuke_pipe.p0[0..P0Slots-1]` (`P0Slots=4`) drains at 1/cycle into `P1` with up to 4 arrivals/cycle and **no backpressure**, and its variable staging delay `+k` is ignored by `PSQ`'s fixed `+3` `raw_check_settled` timer; `store_addr_writeback` has only a single outer `tid`. | `[CRIT-3]`, `[CON-3]` |
| 7 | `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | Coherent; dual bits `scheduled` and `pass_in_flight` work as specified; `reissue_out` 1/cycle is a potential bottleneck under heavy vector gather replay. | Minor replay bandwidth limit (`1/cycle`) |
| 8 | `LSQv2_LoadUnit_SubBlock_Spec.md` | Coherent; `s0a`/`s0b` vector staging is hardware-friendly; `amo_old_value` output (`:95`) omits `tid`; `L1_HIT_LAT`/`L2_HIT_LAT` unvalued. | `[CON-4]` |
| 9 | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | Updated for 6 frontiers (`resp_frontier` and `resp_pending`); `psq_cmt_ptr` fold and `retire_walk` interaction with `ADR 0044` are clear. | Couples to `[CRIT-1]` |
| 10 | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | Most heavily patched file; contains `[CRIT-1]` (`psq_resv_ptr` deadlock), `[CRIT-3]` (`+3` local countdown), `[CRIT-4]` (`data_only` non-victim deadlock/leak), `[CRIT-5]` (two-tenant `data` buffer overwrite on reuse-in-place), `[HIGH-8]` (accept-release credit-vs-slot divergence), `[CON-2]` (`C-3` vs `C-C21` contradiction), and `[CON-5]` (`eorn=0` minimal-config violation). | `[CRIT-1]`, `[CRIT-3]`, `[CRIT-4]`, `[CRIT-5]`, `[HIGH-8]`, `[CON-1]`, `[CON-2]`, `[CON-5]` |
| 11 | `LSQv2_StoreUnit_SubBlock_Spec.md` | Contains `[CRIT-5]` (mid-run scalar cross-line STD race), `[CRIT-6]` (AMO replay fresh `lq_idx` error + `amo_std_done` not cleared), `[CON-4]` (`amo_old_value` missing `tid`), and hardware-hostile single-cycle `s0` whole-uop vector coalescing (`D2`). | `[CRIT-5]`, `[CRIT-6]`, `[CON-4]`, HW `s0` coalescer |
| 12 | `LSQv2_MergeBuffer_SubBlock_Spec.md` | Coherent internal logic, but `§20 G-35` direct per-cflow partial VRF writes create severe VRF write-port contention while still keeping `old_vd[VLEN]` in the slot for `W2-PF13(a)` fault re-initialization; `≤ LoadPorts` beat arrival bound is marked "assumed" (`:55-56`) when it is directly derivable from `LoadPorts` LoadUnit `s3` stages. | HW VRF write-port contention (Rec. 2) |
| 13 | `LSQv2_VectorLSQ_SubBlock_Spec.md` | `[HIGH-7]` (`SQ-Q19` IQ-entry residence ends on first pass's last `set_store_delivery_done`, before a later PSQ-full search victimizes and replays a store uop of that instruction). | `[HIGH-7]` |
| 14 | `LSQv2_StoreSetCL_SubBlock_Spec.md` | Coherent and self-contained; `W34 replay_free` LFST resurrection and `F3-12` translation `clear_lfst` are well-specified. | None (sound) |
| 15 | `LSQv2_TestbenchInjection_Spec.md` | Still asserts 5 frontiers (`:157, :169, :185`), missing `resp_frontier_sample`; `credit_conservation_counter` (`:157, :185`) still uses 4-term formula without `replay-free`. | `[CON-1]`, `[CON-6]` |

---

## Summary of Priority Action Items Before Implementation Cutover

1. **Fix `psq_resv_ptr` Advance & Cold-Start/Self-Replay Deadlock (`[CRIT-1]`):** Define `psq_resv_ptr`'s reset value, remove the `W2-F09` pre-STA head hold from `psq_resv_ptr` (it belongs only on `psq_cmt_ptr`), and advance `psq_resv_ptr` on credit/cap availability (`avail ≥ head.nsLsElem` ∧ `outstanding + head.nsLsElem ≤ PSQSize + eorn`) rather than only on accept-pop edges.
2. **Resolve the NSQ Dual-Role Contradiction (`[CRIT-2]`):** Either require every store to allocate an NSQ holder at dispatch (changing `(avail ≥ nsLsElem ∨ NSQ-slot-free)` to require `NSQ-slot-free` unconditionally and separating `nsq_promo_ptr` from `nsq_dealloc_ptr`), or adopt **Recommendation 1** (`PSQCredits = PSQSize`) to eliminate post-issue store replay altogether.
3. **Close the `RAW` `nuke_pipe.p0[]` Staging vs. `PSQ` `+3`-Cycle `raw_check_settled` Bug (`[CRIT-3]`):** Either evaluate all `P0Slots` in parallel at `P1` or handshake `raw_check_settled` + `p0` backpressure from `RAW` to `PSQ`/`StoreUnit`, and move `tid` inside each element of `store_addr_writeback.stores` (`[CON-3]`).
4. **Fix Early-STD `data_only` Victim/Retreat Handling and Mid-Run STD Delivery (`[CRIT-4]`, `[CRIT-5]`):** Clean up `data_only` entries on `psq_resv_ptr` retreat removal, include them in PSQ-full victim search, gate scalar chain-iterating STD on `addr_arrived_cnt == psLsElem_latched`, and do not overwrite `vs_value[VLEN]` in a reused `data_only` slot when `psLsElem > 1`.
5. **Fix AMO Replay (`[CRIT-6]`) and `VectorLSQ` Replay Lifetime (`[HIGH-7]`):** Clear `state_pending_lq.amo_std_done` on `replay_free`, do not re-issue the AMO load half with a "fresh `lq_idx`", add `tid` to `amo_old_value`, and hold store IQ-entry residence until `psq_cmt_ptr` passes the instruction.
6. **Complete `2026-11-04` 6th Frontier (`resp_frontier`) & `C-C21` Propagation (`[CON-1]`, `[CON-2]`, `[CON-6]`):** Add `resp_frontier` to `Parent §3.4`, `Block §0`/`§3.6`/`§7(d)`, `PSQ §1.2`, and `TestbenchInjection §4`; remove the stale `C-3` single-write text in `PSQ §0`/`§1.1`; and supply concrete defaults for `NSQSize`, `W`, `EpochW`, `L1_HIT_LAT`, and `L2_HIT_LAT` in `Block §2`.
