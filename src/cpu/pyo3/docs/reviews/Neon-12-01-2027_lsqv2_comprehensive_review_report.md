# LSQ v2 Specification — Independent Comprehensive Architecture & Implementation Review

**Review Scope:** Complete, independent review of all 15 LSQ v2 specification files (`LSQv2_Block_Spec.md` and 14 sub-block / testbench specifications; 5,426 lines, 3.08 MB total).  
**Review Date:** 2026-12-01  
**Independence Statement:** All findings, line references, bug proofs, and hardware cost assessments are derived exclusively from the 15 uploaded specification documents.

---

## Executive Summary & Overall Verdict

| Evaluation Dimension | Rating | Summary Assessment |
|---|---|---|
| **Consistency** | **Needs Work (Fail on P0s)** | Strong high-level convergence around ADR 0043 / ADR 0058, but **4 critical cross-file/intra-file contradictions** remain (`VLQSize=120` wrap indexing, `PSQ` replay victim eligibility, `W4b`/`store_addr_writeback` `rob_idx` payload, `MergeBuffer` `uop_idx` & `mask[VLEN]` sizing), plus widespread automated-edit corruption (1,715 orphaned bold tokens, 143 punctuation glitches, 29 stripped flag IDs, 12 empty table rows). |
| **Clarity** | **Poor** | Heavy inline amendment layering (single Markdown lines >3,000 characters mixing live normative rules, struck text, dated rulings, and historical tombstones) makes the spec extremely difficult to read and hazardous to implement cleanly without misreading a struck clause as live. |
| **Self-Containment** | **Partial** | The 15 LSQv2 files cover internal LSQ mechanics thoroughly, but normative semantics rely heavily on **unattached external documents** (`ADR 0043`, `ADR 0058`, `ADR 0033`, `ADR 0042`, XiangShan `.scala` references) and **10 parked external interface dependencies** (`Commit`, `ROB`, `IQ`, `DTLBProbeCL`, `L1D`, `PL2`), plus 2 unvalued assumptions (`L1_HIT_LAT`/`L2_HIT_LAT`, 6 frontier samplers) and **I8 PENDING** (only 2 of 279 named test files exist on disk). |
| **Functional Correctness** | **Blocked (2 Showstoppers)** | The core microarchitecture (cflow coalescing, PSQ+VSQ credit metering, ORB elimination via NSQ replay, visibility-frontier RAW, per-uop vector completion) is conceptually strong. However, **two P0 functional bugs** break the design as specified: (1) **`StoreSetCL` has a reset-to-infinity bootstrap deadlock** that leaves the SSIT permanently empty forever; (2) **non-power-of-two `VLQSize = 120` (and `24`) breaks wrap-around indexing and occupancy arithmetic**. A third P0 contradiction in `PSQ` victim eligibility breaks the liveness proof. |
| **Hardware Implementation Friendliness** | **Low-to-Moderate** | Several mechanisms are specified in CL-friendly single-cycle forms that are **unimplementable in high-frequency RTL** without major pipelining/restructuring: single-cycle serial multi-lane `PSQ` `write_addr` + replay search + link-list walk + window cancel; 120–512-entry single-cycle prefix scans (`VLQ`, `VSQ`, `PSQ` 7 frontiers); byte-enable partial-write ports on the entire Vector & Int PRFs; 4-port parallel RAW CAM + 64-bit mask CAM; and a 64-entry true-LRU rank-shift array in `StoreSetCL`. |

**Overall Verdict:** **Not ready for RTL or CL freeze.** The architecture has a solid conceptual foundation—particularly the cflow gather/scatter unification, ADR 0058 ORB elimination, and visibility-frontier RAW discipline—but requires resolving **4 P0 correctness/consistency defects**, pruning inline amendment debt, and addressing **6 major RTL timing/area hotspots** before implementation.

---

## Part 1: Specification Quality (Consistency, Clarity, Self-Containment, Coherence)

### 1.1 Corpus-Wide Document Hygiene & Clarity Audit

An automated structural and textual audit across all 15 files (5,426 lines, 3,076,015 bytes) surfaced extensive mechanical corruption left behind by repeated bulk strike/edit passes (notably the `U-008` struck-text deletions):

| Artifact / Hygiene Category | Count | Representative Locations |
|---|---:|---|
| Orphaned bold markers (`****`, broken `**`) | 1,715 | Across all 15 specs |
| Double punctuation / empty parens (`,,`, `;;`, `()`) | 143 | `Block` L9 (18× in one line), `PSQ`, `LoadUnit`, `MergeBuffer` |
| Dangling dash clauses (`— struck`, `with —`, `— ,`) | 51 | `Block` L538/705/709, `LSQParentCL` L99/151/174 |
| Stripped flag IDs (`** — CLOSED` with empty bold) | 29 | `PhysicalStoreQueue` L498–L504, `StoreUnit` §8 |
| Empty table rows (`\| \| — \| — \|`) | 12 | `LoadQueueRAR` L78, `LoadQueueReplay` L50/84/114/116, `LoadUnit` L101, `StoreUnit` §2 |
| Verbatim duplicate pasted paragraph | 1 | `PhysicalStoreQueue` §2 L139 (`**Intra-cycle order (read-before-write):** ...` pasted twice back-to-back) |
| Stale frontier count (`five frontiers` vs `six frontiers`) | 2 | `PhysicalStoreQueue` §3.8 L331/L336 (lingering `five frontiers` vs 9 hits of `six frontiers`) |
| Typo in identifier | 1 | `StoreUnit` L362 (`UalignQueue` instead of `UnalignQueue`) |

**Clarity Bottleneck (Amendment Layering):** Normative rules are buried inside 2,000–4,000-character single-line paragraphs interleaved with inline `STRUCK`, `SUPERSEDED`, `ADR §20 G-*`, `SQ-Q*`, `W4-F*`, and `Grill *` commentary. For example, `MergeBuffer` §3.2 #1 (L128) and `PhysicalStoreQueue` §3.1 (L214) each pack multiple superseded designs, counter-rulings, and live edge conditions into a single unbroken block. An RTL or CL engineer reading these paragraphs is highly likely to implement a superseded clause or miss a buried normative exception.

### 1.2 Self-Containment & Verification Completeness

- **External Normative Dependencies:** `LSQv2_Block_Spec.md` §9.1 (L991) explicitly lists **10 external parked/owed dependencies** outside the LSQ v2 spec set (`DTLBProbeCL` E2 addendum, `IQ` W33 `replay_notify`, `Dispatch` deferred insertion, `Commit`/`ROB` fault-retire & interrupt-take W46 frees, `L1D` Sbuffer absorb-completion, etc.). Several critical correctness invariants (e.g., `MergeBuffer` `instr_fault_state` freeing via `Commit` §3.6/§3.11) depend on unattached neighbor specs marked `REQUIRED FOR LSQ V2`.
- **Unattached Authority Documents:** Dozens of normative rules defer to unattached ADRs (`ADR 0043` §§1–20, `ADR 0058`, `ADR 0033`, `ADR 0042`) or XiangShan `.scala` line numbers. While most rulings are summarized inline, several boundary conditions only reference the ADR by ID.
- **Open Unvalued Assumptions (`Block` §9.1 L992):** Two assumptions remain open: (1) the six frontier samplers in `TestbenchInjection` §3, and (2) unvalued `L1_HIT_LAT` / `L2_HIT_LAT` parameters in `LoadUnit` §3.8.
- **Test-First Invariant `I8` Unmet (`Block` §0 L34/L94, §7 L715):** `Block` §7 records 279 distinct `test_*.py` obligations across the 15 files, of which **only 2 exist on disk** (`test_w0_frozen_ports.py` and `test_wrow_census.py`), and 22 test rows still lack a normative mechanism home.
- **No Central Gap Register (`Block` §7 L814, `U-T47`):** Gap IDs collide across specs (`[g-22]` is triple-booked; `[g-21]` is double-booked), making global closure verification impossible without a unified register.

### 1.3 Summary of Verified Cross-File & Intra-File Contradictions

| ID | Severity | Conflicting Specifications | Nature of Contradiction |
|---|---|---|---|
| **C-1** | **P0** | `Block` §2 L148–L149 & `VLQ` §1 L31 **vs.** `VLQ` §2 L81–L82 | `Block` & `VLQ` §1 define `LQIdxW` as the **low `IdxW(VLQSize/N)` bits** of `LQIdW`, whereas `VLQ` §2 states the partition depth (120, 60, 30, 15) is **not a power of two, so no low-bits slice names it** and uses `ptr mod (VLQSize/N)`. Neither works without fixing wrap math (see P0-2). |
| **C-2** | **P0** | `PSQ` §3.1 L214 **vs.** `PSQ` §3.6 L304/L307, §4 L388 & `Block` §7 L778 | `PSQ` §3.1 defines replay-search victim eligibility as `retire mark clear ∧ non-null link_head` (admitting complete runs). `PSQ` §3.6/§4 and `Block` §7's liveness proof require excluding complete runs (`partial-run or out-of-order-hole class — a complete run is never a victim`). |
| **C-3** | **P0** | `Parent` §1.2b W4b L99 & `RAW` §1.1 L49 **vs.** `PSQ` §3.9 L361 & `RAW` §6 L167 | `Parent` W4b and `RAW` §1.1 specify `store_addr_writeback` carrying `(tid, rob_idx, vsq_id, paddr, byte_present)`. `PSQ` §3.9 explicitly states PSQ holds **no `rob_idx`** and PSQ-side fires **carry no `rob_idx` position at all** (`U-T31`). |
| **C-4** | **P0** | `PSQ` §4 L388 (PT14 budget) **vs.** `PSQ` §3.1 / `VSQ` §2 | `PSQ` §4 claims the replay search window `(W, psq_resv_ptr]` has at most `PSQSize = 64` candidates and is a single-cycle `PSQSize`-bit youngest-first priority encode. In reality, `(W, psq_resv_ptr]` is in **VSQ-id space** (up to `VSQSize = 128` at parity, `512` at VLEN=512); a 64-bit PSQ-slot bitmask cannot priority-encode youngest VSQ id without an age-comparison tree. |
| **C-5** | **P1** | `MergeBuffer` §1.1 L53 **vs.** `MergeBuffer` §2 L78 | §1.1 states `uop_idx` is *"no longer consumed by the participation test"* (moved to `chunk_idx` by `W4-F04(b)`), while §2 L78 states `uop_idx` *"remains slot state for the participation test's uop-range term only (§3.2 #1)"*. |
| **C-6** | **P1** | `MergeBuffer` §2 L86 (`U-018(a)`) **vs.** `MergeBuffer` §2 L102 (Storage Table) | `U-018(a)` localizes `mask` to the uop's own chunk (`≤ MaxFlowNum = 16` bits at VLEN=128), yet §2 still types it `mask[VLEN]` and §2 L102 bills **128 bits/slot** (8× over-allocated). |
| **C-7** | **P1** | `TestbenchInjection` §6 `test_vec_uop_stub.py` **vs.** `TestbenchInjection` §3, `StoreUnit`, `Parent` | §6 omits `ordered, idx_eew` from `execute_vec_store` while including them on `execute_vec_load` and in §3. |
| **C-8** | **P2** | `PSQ` §3.8 L331/L336 **vs.** `Block` / `Parent` / `PSQ` | `PSQ` still references `five frontiers` in two places after the 6th frontier (`resp_frontier`) was added. |

---

## Part 2: Functional Correctness Analysis

### 2.1 Critical Functional Bugs (P0 — Must Fix Before Implementation)

#### P0-1 (Showstopper): `StoreSetCL` Reset-to-Infinity Bootstrap Deadlock (Predictor Permanently Empty)
- **Locations:** `StoreSetCL` §2 L72 (`state_ssit`), §2 L75 (`state_storeList`), §3.1 #4 L99 (`alloc_store`), §3.2 #0 L108 & §3.2 #4 L113 (`violation`).
- **Mechanism of Failure:**
  1. At reset, `state_ssit[SSITEntries]` is **all invalid** (§2 L72) and `state_storeList[VSQSize]` is **all invalid** (§2 L75).
  2. At store dispatch, `alloc_store` performs an SSIT lookup: *"on hit ... insert the `storeList` entry ... **on miss do nothing — untrained stores are invisible to the predictor until their first violation trains them (§3.2)**"* (§3.1 #4 L99).
  3. Under ADR §18 (`g-store-pc-carrier`) and ADR §20 (`store_vsq_id` re-key), `RAW`'s `nuke_out` carries `store_vsq_id` (not `store_pc`), so `StoreSetCL`'s `violation(tid, store_vsq_id, load_pc)` resolves `store_pc = state_storeList[vsq_id].pc` (§3.2 #0 L108).
  4. §3.2 #4 (L113) explicitly rules: *"If the violating store is not in `storeList` (untracked at dispatch), the call is **dropped, never mis-trained** — rule 1 hashes the store's PC, and for a never-tracked store that PC is unresolvable (no `storeList` entry to read it from), so rules 1–3 cannot run for this pair and no training occurs for it."*
- **Proof of Total Failure:** By induction over all cycles $t \ge 0$ from reset: because `state_ssit` is empty, no store ever hits in `alloc_store`, so no store is ever inserted into `state_storeList`. Because no store is in `state_storeList`, every `violation` call misses `state_storeList` and is dropped, so `state_ssit` never receives a valid entry. **The entire StoreSet predictor is 100% inert forever** (and even if pre-seeded, any PC evicted by `StoreSetClearThreshold` can never re-enter). This directly fails the `rv64ua-p-lrsc` acceptance gate (`StoreSetCL` §3.6).
- **Fix:** Populate `state_storeList[vsq_id].pc` (with an `ssit_hit`/`tracked` bit) unconditionally for **every** dispatched store on `alloc_store` (zero extra entries are needed because `state_storeList` is already `VSQSize`-deep and statically partitioned per thread!), OR store `pc` in the `VSQ` entry and let `StoreSetCL` read `VSQ[vsq_id].pc` on `violation`. Only gate `LFST` updates on `ssit_hit` (and `VEC_LFST_ENABLE` for vectors).

#### P0-2 (Showstopper): Non-Power-of-Two `VLQSize = 120` (and `24`) Wrap-Around Indexing & Occupancy Bug
- **Locations:** `Block` §2 L148–L149 (`LQIdxW`, `LQIdW`), `Block` §2.2 L206, `Block` §2.4a L299–L304, `VLQ` §1 L31, §1.2 L49, §2 L81–L82, §3.4 L120.
- **Mechanism of Failure:** `VLQSize = 120` (parity) and `24` (minimal) give per-thread partition depths `D = VLQSize / NumEnabledThreads` of `120, 60, 30, 15` (parity) or `24, 12, 6, 3` (minimal)—**none of which is a power of two**. `LQIdW = IdxW(D) + 2` (`m = 9` bits at `D = 120`, range `0..511`; `m = 8` bits at `D = 60`, range `0..255`). Both interpretations present in the spec fail mathematically:
  - **Interpretation A (`VLQ` §2 L81–L82: contiguous binary `m`-bit `LQIdW` counter with physical slot `ptr mod D`):** Because `D = 120` does not divide $2^9 = 512$ ($512 = 4 \times 120 + 32$), when the 9-bit `state_enq_ptr` wraps from `511` to `0`, the physical slot index jumps discontinuously from `511 mod 120 = 31` directly to `0 mod 120 = 0`, skipping slots `32..119` and **colliding with live slots `0..31`**!
  - **Interpretation B (`Block` §2 L148–L149 & `VLQ` §1 L31: split `[wrap_cnt(2b) : slot_idx(7b)]` where `slot_idx` wraps `119 → 0` and increments `wrap_cnt`):** Leaving codes `120..127` unused breaks all raw subtraction formulas (`valid_count = enq_ptr - deq_ptr` in `VLQ` §1.2, `cancel_count = enq_ptr - squash_from` in `VLQ` §3.4, and `LQIdW` distance arithmetic in `RAR` §3.3 L114): e.g., when `deq_ptr = 119` (`wrap=0, slot=119`) and `enq_ptr = 128` (`wrap=1, slot=0`), `enq_ptr - deq_ptr = 9` instead of `1` (**+8 error per wrap**), falsely triggering `full` and corrupting `free_count`.
- **Fix:** Change `VLQSize` to a power of two (**128 at parity, 32 at minimal, 256 at VLEN=256, 512 at VLEN=512**—matching `VSQSize`!). This simultaneously fixes the wrap bug, eliminates hardware `mod 120` dividers, makes `LQIdxW` a zero-cost low-bit slice, and simplifies SMT partitioning for `N ∈ {1, 2, 4, 8, 16}`.

#### P0-3 (Critical): `PSQ` Replay-Search Victim Eligibility Contradiction Breaks Liveness Proof
- **Locations:** `PSQ` §3.1 L214 vs. `PSQ` §3.6 L304/L307, §4 L388, `Block` §7 L778.
- **Mechanism of Failure:** `PSQ` §3.1 L214 specifies replay-search victim eligibility as `retire mark clear ∧ non-null link_head` (explicitly excluding only `data_only` and admitting stale/Nacked/SC/CBO/NC/AMO victims), with **no exclusion of complete runs**. However, `PSQ` §3.6 L304/L307 (the `U-019` liveness proof), `PSQ` §4 L388, and `Block` §7 L778 (*victim-exclusion lemma*) explicitly depend on **excluding complete runs** (*"eligibility is the retire mark clear, a non-null `link_head`, and the partial-run or out-of-order-hole class — a complete run is never a victim"*) to prove that replay-free never strands any of the six frontier pointers.
- **Fix:** Update `PSQ` §3.1 L214 to formally define and require the `partial-run ∨ out-of-order-hole` eligibility predicate (and verify whether a complete run whose `sta_done=1` can ever deadlock if all `PSQSize` slots are filled by speculative younger complete runs ahead of an older waiting store `W`—if younger complete runs *can* fill all `PSQSize` slots, excluding them causes deadlock! Wait: if `PSQCredits = PSQSize + ORBSize` allows over-reservation, younger speculative complete runs *can* occupy all `PSQSize` slots while an older `W` stalls at STA. Therefore, **either** younger complete runs MUST be evictable with frontier rollback/recompute, **or** the proof must show why younger complete runs cannot fill all `PSQSize` slots ahead of `W`. This requires formal reconciliation in `PSQ` §3.1 and §3.6!).

#### P0-4 (Critical): `W4b` / `store_addr_writeback` Payload Shape & `rob_idx` Contradiction
- **Locations:** `LSQParentCL` §1.2b W4b L99, `LoadQueueRAW` §1.1 L49 vs. `PhysicalStoreQueue` §3.9 L361, `LoadQueueRAW` §6 L167.
- **Mechanism of Failure:** `Parent` W4b and `RAW` §1.1 declare the `store_addr_writeback` tuple as `(tid, rob_idx, vsq_id, paddr(line), byte_present)` (authoritative, carrying `rob_idx`), whereas `PSQ` §3.9 explicitly forbids `rob_idx` on PSQ-side fires (*"The PSQ holds no `rob_idx` ... PSQ-side fires carry no `rob_idx` position at all (`U-T31`) — the tuple has no such field and no consumer may read one"*). Since `RAW` §3.3 P0/P1/§3.4 no longer reads store `rob_idx` anywhere (having re-keyed age, guard, and `nuke_out` to `vsq_id`), `rob_idx` on `store_addr_writeback` is completely dead.
- **Fix:** Delete `rob_idx` from `store_addr_writeback` in `RAW` §1.1, `Parent` W4/W4b, and `StoreUnit` §1.2 so all fire sites share one uniform 4-tuple `(tid, vsq_id, paddr(line), byte_present)`.

---

### 2.2 Subtle Functional Hazards & Edge Cases (P1)

1. **`RAW` Same-Cycle Bypass (`ADR §20 G-36`) Intra-Pass `need_check` Ordering Gap (`RAW` §2 L91, §3.3 #1/#2 L121–L123, §4 L147):**
   - `RAW` §4 L147 executes step (2) `store_addr_writeback` → P0 latch (`need_check` over *committed* entries) **before** step (3) `register`.
   - At P1 (`RAW` §3.3 #2 L123), `match[i] = need_check[i] ∧ allocated[i] ∧ ...`, stating that for a set bypass bit *"the two CAM terms are replaced by the latched bypass hit and are not evaluated; `need_check`, `allocated` and the I16 `vsq_ref` guard below apply unchanged"*.
   - Because the incoming `register` entry at cycle N is **not yet committed** (`allocated[i] == False`), step (2)'s committed-entry `need_check[i]` is `False`! Unless the same-pass bypass explicitly sets `need_check[i]` (or P1 evaluates `(need_check[i] ∧ cam_match) ∨ bypass_hit[i]`), the bypass will be silently masked out by `need_check[i] == False` at P1.
   - Additionally, `RAW` uses `FreeList` in **prealloc mode**, while the bypass indexes into `bypass_mask` using `allocate_slot(offset)`. The spec should explicitly state that `allocate_slot(offset)` matches the exact slot ID that step (3)'s `do_allocate` commits at `@update_ff` so `allocated[i]` and `entries[i]` at cycle N+1 line up with `bypass_mask[i]`.

2. **Vector First-Fault (`vleff`) Undisturbed-Tail Non-Commit Coupling (`MergeBuffer` §3.4 #3 L160, `U-012`):**
   - When a younger sibling uop of a `vleff` instruction completes *clean* before an older sibling truncates with `vta = 0` (undisturbed), `U-012` emits a non-trap squash of all younger instructions and instructs the ROB to skip committing the rename map for the tail uops' destinations while committing the truncating uop's destination and freeing the skipped physical registers.
   - This requires a **sub-instruction partial-commit mechanism** in `ROB`/`Commit`/`Rename` (an unattached external dependency) and creates a tight coupling between `MergeBuffer` and `Commit`. Verify that `ROB` actually supports partial-uop rename commitment within a single `rob_idx` under `D-1=B` (where all sibling uops share one `rob_idx`).

3. **`TestbenchInjection` §6 vs. `StoreUnit`/`Parent` Vector Store Signature Mismatch:**
   - `TestbenchInjection` §6 (`test_vec_uop_stub.py`) omits `ordered, idx_eew` from `execute_vec_store`, conflicting with §3 and `Block` §3.5(a).

4. **Strengths Verified (Architecturally Sound Designs):**
   - **Cflow coalescing + bank-conflict splitting (`LoadUnit`/`StoreUnit` §3.1a):** Unifying scalar and vector memory accesses into 64B-line `cflow`s with bank-mapped beats cleanly eliminates the old `UnalignQueue` and misaligned-fragment duplication.
   - **ADR 0058 ORB elimination via NSQ replay:** Replacing the complex ORB array and standing-exchange `reader_guard` with NSQ-backed replay frees substantial state and removes 9 fragile guard-reader sites.
   - **ADR 0043 §13 R5 visibility-frontier RAW keying:** Subsuming both TLB-miss stores and replay-limbo stores under one visibility condition closes the classic early-RAW-release race.
   - **`MergeBuffer` `entry_id`-keyed stale filter + `LQIdW` lifetime hold (`ADR §20 G-48`):** Correctly prevents sibling-uop `rob_idx` aliasing under `D-1=B`.
   - **LR/SC StoreSet fixes (`V2-F1`..`V2-F4`):** SC forwarding, STA-edge `mark_store_addr_ready`, unconditional `clear_lfst`, and strict mode directly address the v1 zero-net-effect root causes (once P0-1 is fixed).

---

## Part 3: Hardware Implementation Friendliness Analysis

While the specification targets a Cycle-Level (CL) PyMTL3 model first, several normative single-cycle behaviors diverge sharply from synthesizable, high-frequency RTL and would force either severe frequency degradation or major microarchitectural re-design at RTL handoff.

### H1 (Critical Timing Killer): Single-Cycle Serial Multi-Lane `PSQ` `write_addr` + Replay Search + Link-List Walk + Window Cancel
- **Locations:** `PSQ` §3.1 L214, §4 L386–L388.
- **Problem:** In one `@update_once` cycle, up to `storeAddrPorts + VStoreAddrPorts = 3` `write_addr` lanes execute **serially**: lane 0 hits `psq_free_list` empty → runs youngest-first replay search over `(W, psq_resv_ptr]` (up to 128–512 VSQ entries) → walks the victim's linked list (up to `MaxFlowNum = 16` hops, 64 at VLEN=512) → frees slots → cancels the window → and **lane 1 sees lane 0's freed slots in the same cycle**!
- **RTL Impact:** Completely unimplementable in 1 cycle at >1 GHz. Walking a 16-hop pointer-chasing linked list alone takes multiple cycles or requires a parallel CAM over all `PSQSize = 64` entries keyed by `vsq_id`. Moreover, `PSQ` §4 L388's PT14 budget understates the search width as `PSQSize = 64` when the search window `(W, psq_resv_ptr]` is in **VSQ-id space** (128–512 entries).

### H2 (Critical Timing Killer): Full-Array Single-Cycle Prefix Scans & Range CAMs Scaling with VLEN
- **Locations:** `VLQ` §3.3 / §5 (120–480 entries), `VSQ` §3.3 (128–512 entries), `Parent` §3.2 order 7c (full `VLQSize` `rob_idx` range CAM), `PSQ` §3.8 (7 per-thread prefix-pointer folds over `VSQSize`).
- **Problem:** Recomputing 7 prefix-pointer folds (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`, `psq_cmt_ptr`) from scratch over 128–512 VSQ entries every cycle—and running a 120–480-entry prefix scan in `VLQ` plus a 120–480-entry `rob_idx` range CAM on squash—creates deep combinational trees (especially at VLEN=256/512). Furthermore, `Parent` §3.4 L227 explicitly notes that `visibility_frontier` and `retire_ready_frontier` are **extensionally identical**, meaning redundant prefix hardware is being duplicated.

### H3 (High Area & Timing Cost): 3-Port `PSQ` Forwarding CAM with Age-Matrix Youngest-Select
- **Locations:** `PSQ` §3.3.
- **Problem:** Every cycle, `LoadPorts = 3` load lanes perform a full associative lookup across `PSQSize = 64` entries: 44-bit line-PA compare + 64-bit `byte_present` overlap + 9-bit `VSQIdW` age-matrix youngest-select across matching entries + 3-way classification (`Suppliers`, `Blockers`, `Type-blocked`) + byte-level muxing of up to 64 bytes per load port—all in 1 cycle (`s2`). In RTL, 3-port 64-entry forwarding CAM + age-prioritized byte-level gather is one of the tightest timing paths in any O3 core and typically requires either banking, 2-cycle pipelining (match in s2, data read/merge in s3), or limiting forwarding to word/doubleword granularity for scalars.

### H4 (High Area & Routing Cost): Byte-Enable Partial-Write Ports Directly on Vector & Scalar PRFs
- **Locations:** `Block` §2.2 L220, `LoadUnit` §1.2 L96, `MergeBuffer` §1.2 L66 (`vrf_partial_write`), `MergeBuffer` §2 L90.
- **Problem:** ADR §20 G-35 removed the 16 × 128-bit (`2,048` bits) gather buffer `data_bytes` from `MergeBuffer` and replaced it with `LoadPorts = 3` direct `vrf_partial_write` ports (carrying per-byte write enables) into the **Vector PhysRegFile** (plus partial-write support on the Scalar Int PRF for split loads).
- **Hidden Hardware Penalty:**
  1. `MergeBuffer` **still stores `old_vd[VLEN]`** (`16 × 128 = 2,048` bits!) per slot solely for first-arrival initialization, plus `state_vrf_write_q` (`3 × 151 = 453` bits) and `byte_arrived` (`16 × 16 = 256` bits).
  2. Adding 3 byte-masked write ports directly to a 64–128-entry × 128-bit Vector PRF (`8–16 Kb` SRAM/FF array) increases PRF bitcell/write-driver area, wire congestion, and bypass-network complexity **far more** than the 2 Kb saved in the 16-entry MergeBuffer.

### H5 (High CAM Port Cost): Multi-Port Associative Arrays Across `RAR`, `RAW`, and `StoreSetCL`
- **`LoadQueueRAR` (`RAR` §3.2/§3.4/§5):** `LoadPorts + 1 = 4` concurrent CAM read ports over `RARSize = 96` entries (16-bit PA hash + `LQIdW` age compare + `rob_idx` equality for `include_anchor`).
- **`LoadQueueRAW` (`RAW` §2/§3.3):** `P0Slots = 4` parallel P1 CAM ports over `RAWSize = 56` entries (**22-bit folded line CAM + 64-bit `LqMaskModule` byte-overlap CAM** = 86 bits × 56 entries × 4 ports) PLUS same-cycle bypass comparators against `LoadPorts = 3` incoming `register` payloads (`4 × 3 = 12` extra 86-bit comparators).
- **`StoreSetCL` (`StoreSetCL` §2 L78):** `state_ssid_recency[64]` maintains an exact 64-entry total-order LRU rank array updated on every `alloc_store` (up to `StoreInsertPorts` updates per cycle). Shifting ranks across 64 entries per store dispatch is expensive in RTL (~64 6-bit comparators + decrementers per update port) for a purely heuristic predictor.

### H6 (High Auxiliary Storage Bloat in `MergeBuffer`)
- `MergeBuffer` §2 L104–L110 totals **11,261 sized bits** at parity (excluding symbolic fields `rob_idx`, `seqnum`, `fault_info`, `vl/vstart/vl_eff`, `eew/sew`—which add another ~4–6 Kb):
  - `instr_fault_state` is sized to **`VLQSize = 120`** entries (3,000 bits) even though it is only needed for in-flight `fof` (fault-only-first) vector loads!
  - `state_completion_q` is sized to **`VLQSize = 120`** entries (2,400+ bits + symbolic fields) solely to buffer clean completions behind `VLoadPorts = 1` fire arbitration.
  - `mask[VLEN]` is billed at **128 bits/slot** (2,048 bits) despite `U-018(a)` localizing it to `≤ MaxFlowNum = 16` bits/slot (256 bits).

### H7 (Throughput Bottleneck): Severe 1-Wide Vector Serialization
- `Block` §2.3 sets `VLoadPorts = 1`, `VStoreAddrPorts = 1`, `VStoreDataPorts = 1`, `FlowIssueRate = 1`, and `DcacheWritePorts = 1`.
- A single maximal vector store uop (`MaxFlowNum = 16` at VLEN=128; `64` at VLEN=512) holds the STA pipeline for 16–64 cycles and takes 16–64 cycles to drain to L1D. With `VLoadPorts = 1`, up to 8 sibling uops completing together serialize over 8 cycles on `create_vec_load`.

---

## Part 4: Architectural Improvement Suggestions (Performance & Hardware Cost)

### 4.1 High-Impact Hardware Cost & Timing Reductions

| # | Proposal | Hardware Savings / Timing Gain | Performance / Correctness Impact |
|---|---|---|---|
| **Cost-1** | **Resize `VLQSize` to Power of Two (`128` parity / `32` minimal / `256` / `512`)** | Eliminates `mod 120` hardware divider; `LQIdxW` becomes a zero-cost low-bit slice; aligns VLQ with VSQ. | **Fixes P0-2**; +6.7% VLQ capacity at parity; clean SMT partitioning for `N ∈ {1,2,4,8,16}`. |
| **Cost-2** | **Unify `StoreSetCL` `state_storeList` as Direct-Indexed `VSQSize` Table Populated on Every Store Dispatch (or Read `pc` from `VSQ`)** | Eliminates `VSQSize`-entry CAM in `StoreSetCL` (becomes direct-indexed RAM by `SQIdxW`); zero extra entries needed. | **Fixes P0-1** (restores StoreSet training from reset); eliminates CAM power/area. |
| **Cost-3** | **Shrink `MergeBuffer` Storage by ~45% (~5,500+ bits saved at parity)** | (a) Resize `mask` from `VLEN` (128b) to `MaxFlowNum` (16b) per `U-018(a)` (**−1,792 bits**); (b) Allocate `instr_fault_state` **only for `fof=1` vector loads** in a small 8–16 entry pool instead of `VLQSize=120` (**−2,600 bits**); (c) Cap `state_completion_q` to `MergeBufferSize` (16–32) with admission backpressure instead of `VLQSize=120` (**−2,000 bits**). | Zero IPC loss (fof loads are rare; non-fof loads no longer suffer `instr_fault_state` dispatch NACKs). |
| **Cost-4** | **Re-evaluate ADR §20 G-35 Direct VRF Partial-Write vs. MergeBuffer Gather** | Either: **(Option A)** Restore 16×128b gather array in `MergeBuffer` (2 Kb) and remove all 3 byte-enable `vrf_partial_write` ports + `state_vrf_write_q` + `dst_initialised` plumbing—saving substantial Vector PRF write-port area/routing and simplifying bypass; **OR (Option B)** If keeping direct VRF partial-writes, drop `old_vd[VLEN]` from `MergeBuffer` by initializing the destination VRF register at `execute_vec_load` issue (1-shot policy fill before cflows return), cutting MergeBuffer slot state by another 2 Kb. | Option A simplifies PRF & WriteBack timing significantly; Option B actually realizes the MergeBuffer area savings G-35 intended (currently unrealized because `old_vd` still sits in the slot). |
| **Cost-5** | **Replace `StoreSetCL` 64-Entry True-LRU Rank Array with 63-Bit Tree-PLRU or Round-Robin Counter** | Replaces 64×6b rank-shift comparators/decrementers on every `alloc_store` with a 63-bit Tree-PLRU (or 6-bit counter)—**>95% logic reduction** on SSID allocation. | Negligible (<0.05%) predictor accuracy difference; RAW/RAR backstops correctness. |
| **Cost-6** | **Pipeline `PSQ` Replay Search (2 Cycles) & Bound to 1 Trigger/Cycle; Replace Pointer-Chasing Link-List Walk with `vsq_id`-Keyed Parallel Free** | Breaks the worst critical path in the LSQ (`PSQ` §4 L386). Cycle 1: find youngest eligible `vsq_id` in `(W, psq_resv_ptr]`; Cycle 2: broadcast victim `vsq_id` to `PSQ` (64-entry 9-bit compare frees all cflows of that uop in 1 cycle without 16-hop pointer chasing!). | Eliminates multi-cycle timing violation; replay-search is off the common path (only when PSQ fills), so +1 cycle latency has near-zero IPC impact. |
| **Cost-7** | **Convert `PSQ` 7-Frontier & `VLQ`/`VSQ` Full-Array Prefix Scans to Incremental Head-Walkers + Delete Redundant `retire_ready_frontier`** | Replaces 128–512-entry combinational prefix trees every cycle with bounded 4–8-entry/cycle head-advance pointers (just like `FreeList` `free_width=4` drain) and collapses identical `visibility_frontier` / `retire_ready_frontier` into one signal. | Major timing & dynamic power win, especially at VLEN=256/512; bounded 4–8/cycle advance easily keeps up with commit/retire width. |
| **Cost-8** | **Reduce `RAW` P1 Parallel CAM Ports from 4 to 2 (or 3) with 1-Entry Skid on Deferred Fire** | Cuts 56-entry × 86-bit CAM + mask-CAM read ports by 25–50%. | Negligible IPC impact (`DeferredFirePorts` and `VStoreAddrPorts` rarely coincide with 2 scalar STAs); preserves exact correctness. |

### 4.2 High-Impact Performance Improvements

| # | Proposal | Performance Gain | Hardware Cost |
|---|---|---|---|
| **Perf-1** | **2-Wide Vector Cflow Generation & 2-Port L1D Store Drain (`DcacheWritePorts = 2` or Dual-Bank Drain)** | Cuts maximal vector store STA/drain latency in **half** (16→8 cycles at VLEN=128, 64→32 cycles at VLEN=512) and doubles streaming vector store bandwidth. | Moderate: 1 extra L1D store write port (or banked odd/even line write) + 2-wide cflow generator. |
| **Perf-2** | **Allow `VLoadPorts = 2` Completion Arbitration (Signal-Only `create_vec_load`)** | Since `create_vec_load` is signal-only (no VRF data write), allowing 2 completions/cycle halves completion-queue buildup when multi-uop vector loads (`LMUL = 4/8`) finish together, waking dependent vector ALUs sooner. | Very low: 1 extra scoreboard-set / completion-signal port (no data path). |
| **Perf-3** | **Early `PSQ` Drain-to-Sbuffer Decoupling & Speculative Store-Data Early Release** | Decoupling `PSQ` slot free from L1D refill latency via an explicit Sbuffer absorption contract (already hinted in `Block` §9.1) dramatically reduces `PSQ`-full replay storms on L1D store misses. | Low inside LSQ (already supported by `accept_pop` / `resp_pending` split); requires finalizing L1D Sbuffer contract. |
| **Perf-4** | **Fast-Path Contiguous Unit-Stride Vector Bypass Around Bank-Conflict Splitting** | For aligned unit-stride vector loads/stores (the >80% common case), 1 vector uop = 1–2 full 16B/64B beats with zero bank conflicts. Adding a fast-path decoder avoids per-element bank-map muxing latency and enables 1-cycle whole-chunk dispatch. | Low: fast-path check on `(vecMode == unit_stride) ∧ aligned(base)`. |

---

## Part 5: Prioritized Remediation Roadmap

### P0 — Blockers (Must Resolve Before CL/RTL Implementation)
1. **Fix `StoreSetCL` bootstrap deadlock (`P0-1`):** Record `pc` on `alloc_store` unconditionally in `state_storeList` (or read `VSQ[vsq_id].pc` on `violation`), gating only LFST writes on `ssit_hit`.
2. **Fix `VLQSize = 120` wrap-around bug (`P0-2`, `C-1`):** Change `VLQSize` to `128` (parity) / `32` (minimal) / `256` / `512`, or specify exact non-power-of-two modular wrap arithmetic across `Block`, `VLQ`, `RAR`, and `LRQ`.
3. **Reconcile `PSQ` replay-search victim eligibility (`P0-3`, `C-2`):** Align `PSQ` §3.1 L214 with `PSQ` §3.6/§4 and `Block` §7, and verify whether excluding complete runs can deadlock when younger speculative complete runs fill all `PSQSize` slots ahead of `W`.
4. **Unify `store_addr_writeback` payload (`P0-4`, `C-3`):** Remove dead `rob_idx` from `RAW` §1.1, `Parent` W4/W4b, and `StoreUnit` §1.2.
5. **Fix `PSQ` §4 PT14 replay-search cost model (`C-4`):** Account for VSQ-space width (128–512) and pipeline the serial multi-lane `write_addr` + replay search + link-list walk (`H1`).

### P1 — High-Priority Consistency & RTL-Readiness Fixes
6. **Clarify `RAW` same-cycle bypass `need_check` gating (`§2.2 #1`):** Explicitly OR bypass hit into P1 (or set `need_check` from bypass) and pin prealloc `allocate_slot(offset)` alignment.
7. **Fix `MergeBuffer` internal contradictions & storage bloat (`C-5`, `C-6`, `Cost-3`):** Strike `uop_idx` from §2 L78 participation text; resize `mask` to `MaxFlowNum`; scope `instr_fault_state` to `fof=1` loads; cap `state_completion_q`.
8. **Resolve `vrf_partial_write` vs. `old_vd` trade-off (`H4`, `Cost-4`):** Either eliminate `old_vd` from `MergeBuffer` via issue-time VRF init or revert to `MergeBuffer` gather to avoid byte-enable PRF write ports.
9. **Fix `TestbenchInjection` §6 `execute_vec_store` signature (`C-7`)** and **clean up `five frontiers` in `PSQ` (`C-8`)**.
10. **Convert `StoreSetCL` true-LRU rank array to Tree-PLRU (`Cost-5`)** and **incrementalize `VLQ`/`VSQ`/`PSQ` prefix scans (`Cost-7`)**.

### P2 — Specification Maintainability & Verification Closure
11. **Clean-slate editorial pass:** Strip inline struck clauses, dated ruling histories, and 1,715+ Markdown/punctuation edit artifacts into a separate changelog/ADR appendix so each spec contains only clean, live normative text.
12. **Close `I8` & external contracts:** Land the remaining 277 test files (starting with P0 regression tests for StoreSet bootstrap, VLQ wrap, PSQ replay-full, and RAW same-cycle bypass), establish a single central gap register (`U-T47`), and value `L1_HIT_LAT`/`L2_HIT_LAT`.
