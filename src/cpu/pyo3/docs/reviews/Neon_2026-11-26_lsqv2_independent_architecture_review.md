# LSQv2 Architecture & Specification — Independent Comprehensive Review

**Scope:** All 15 LSQv2 specification documents (`LSQv2_Block_Spec.md`, 13 SubBlock specs, and `LSQv2_TestbenchInjection_Spec.md`) plus 3 neighbor block specifications (`IQ_Block_Spec.md`, `Commit_Block_Spec.md`, `ROB_Block_Spec.md`) — 18 files, 3.19 MB, 7,696 lines total.

---

## Executive Verdict & Scorecard

**Overall Assessment:** The LSQv2 architecture is ambitious and thoughtfully grounded in XiangShan-class out-of-order RISC-V load-store mechanics (per-uop virtual queues, split VSQ/PSQ, explicit RAR/RAW/LRQ separation, bank-parallel RVV coalescing, and deterministic mark-and-drain squashing). However, **in its current form it is NOT functionally ready for RTL or cycle-accurate implementation**, **is NOT internally consistent**, and **carries severe hardware-implementation hazards** that will break timing closure and inflate area/verification cost.

The root cause is structural: the specification has undergone dozens of overlapping in-place amendments (`RULED`, `SUPERSEDED`, `STRUCK`, `ADR §14–§20`, `ADR 0058`, `2026-10` through `2026-11-26` rulings) without a clean consolidation pass. Several late rulings—most critically the **2026-11-26 IO/device & NC LR commit-gate ruling** and the **2026-11-26 TLB epoch stamp-removal ruling**—were only partially propagated across the 18 files, introducing a **hard architectural deadlock** and multiple direct contradictions.

| Dimension | Rating | Summary Assessment |
|---|---|---|
| **Consistency** | **Poor (2/5)** | Multiple direct normative contradictions across files (IO/device commit-gate vs. ROB-head gate; deleted `state_tlb_walk_epoch` still live in consumer/test rows; neighbor specs out of sync; verbatim duplicate table rows). |
| **Clarity** | **Poor (2/5)** | Average line density reaches 515–767 bytes/line in core specs with 1,648 churn markers (`RULED`/`STRUCK`/`SUPERSEDED`/`AMENDED`/`TOMBSTONE`). Normative rules are buried inside multi-clause historical rationales and nested strike-throughs. |
| **Self-Containment** | **Fair (3/5)** | Core LSQ dataflows are well-enumerated, but the spec relies heavily on unattached external documents (`ADR 0017`–`0058`, `XS spec §4–§11`), imposes major unbudgeted obligations on neighbors (per-byte masked Int/Vec RF writes, `nc_sc_held_dests`, 88-bit `fu_real_complete`), and lists ~279 TDD test files with almost none materialized. |
| **Logical Coherence** | **Fair (3/5)** | Core invariants (per-uop VSQ/VLQ allocation, mark-and-drain squash, PSQ credit conservation, StoreSet dispatch-time LFST) are conceptually sound, but late patches (commit-gated loads, PSQ replay-victim cancellation, post-commit NC SC) violate invariants owned by neighboring structures. |
| **Functional Correctness** | **Critical Blocker (2/5)** | Contains at least **one guaranteed circular deadlock** (2026-11-26 IO/device & NC LR commit gate) plus cascading post-commit ROB/VLQ/WriteBack corruption, alongside subtle edge hazards in PSQ window cancellation and TLBI stale re-translation. |
| **Hardware Friendliness** | **Poor (2/5)** | Multiple non-synthesizable or timing-impossible single-cycle combinational operations (PSQ linked-list multi-chain free, 6× 128-entry prefix folds, 120-entry non-power-of-two contiguous scan, 4-wide 56-entry 64-bit byte-mask RAW CAM, 88-bit IQ wakeup broadcast, per-byte masked scalar & vector RF writes). |

---

## Part 1: Specification Consistency, Clarity, Self-Containment & Coherence

### 1.1 Direct Normative Contradictions (Incomplete Rollouts)

#### C-1. IO/Device & NC LR Gate: Commit-Gate vs. ROB-Head Gate (Critical)
A 2026-11-26 ruling changed IO/device loads and non-cacheable LR (`side_effect`) from a **ROB-head gate** to a **post-commit gate** (`entries[i].committed`), but left half the specification enforcing the old ROB-head gate:
- **New commit-gate rule:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §2 (L100) and §3.3 (L177, L179) specify that `head_gated` holds an IO/device or NC LR entry until `entries[i].committed` is set *"when the parent's commit walk retires the entry's `uop.rob_idx`"*.
- **Conflicting ROB-head rule still live:**
  - `LSQv2_Block_Spec.md` §7 (L742, `test_nc_head_only.py`): *"an IO/device load does not issue ... while any older instruction is unretired: the first device access waits in the LRQ as a head-gated pending entry"*.
  - `LSQv2_LoadUnit_SubBlock_Spec.md` §1.3 (L106): explicitly names `rob_head` as *"the LRQ's head-gate read — the IO/device head wait is LRQ §3.3's selection rule"*.
  - `LSQv2_LoadUnit_SubBlock_Spec.md` §3.4 (L194, `F04(d)`): specifies that an external interrupt arriving while the head load's access is in flight redirects after the head load, *"the load commits"*, implying the load executes **before** commit, not after.
  - `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.9 breaker clause (iii): spares an IO/device load at `rob_head`, assuming ROB-head releases it.

#### C-2. TLBI Epoch Stamp Removal (`state_tlb_walk_epoch` / `stale_epoch`)
A 2026-11-26 stamp-removal ruling deleted `state_tlb_walk_epoch[tid]` and `xlate_epoch` across `LSQv2_Block_Spec.md`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`, `LSQv2_LoadUnit_SubBlock_Spec.md`, and `LSQv2_LSQParentCL_SubBlock_Spec.md` §2 (L146) / §3.4 (L236). However, normative consumer rows and tests were left live:
- `LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2a (L49): still declares the published level as *"LRQ stale re-arm — the level's ONLY reader, and since ADR §20 G-10 a GENERATION TAG rather than a trigger"*.
- `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.2 (L68): still declares the `tlb_walk_done` two-carrier split with the per-tid epoch level.
- `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §6 (L286, `test_tlbi_stale.py`): still mandates that *"`tlbi_inv` marks translated entries stale on the ENTRY and the mark advances the published level (no per-entry latch is taken — U-057)"*.

#### C-3. `LoadQueueRAR` Association Carrier (`entries[i].lrq_idx`)
- `LSQv2_LoadQueueRAR_SubBlock_Spec.md` §2 struck `entries[i].lrq_idx` on 2026-11-26 ruling (b), yet §7 (L209) still declares `g-L13` as normative: *"RAR's `lrq_idx` carries the association (NORMATIVE HOME = this file) ... the `lrq_idx` row rewritten as THE association carrier"*.

#### C-4. Cross-Boundary Drift Against Neighbor Specifications
- **Deleted `LsInstEntries` still live in `IQ_Block_Spec.md`:** `LSQv2_Block_Spec.md` §2.2 and `LSQv2_VectorLSQ_SubBlock_Spec.md` (`SQ-Q19`) delete the per-instruction `ls_insts[]` table and state no `LsInstEntries` depth exists. `IQ_Block_Spec.md` §3.9 & §9 still size and reference `LsInstEntries = ceil((VectorLsIqSize + NSQSize) / 2)`.
- **Superseded Completion Signal Names in `Commit_Block_Spec.md`:** The `Commit_Block_Spec.md` header still references `fu_or_lsq_done_idx` and IQ's `instList`, both superseded by ADR 0033 (`fu_real_complete`) and `IQ_Block_Spec.md` Appendix A.
- **Unresolved `LRQ` `generation_alloc` Pacing vs. Partial-Accept Residue:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.5 (L219) switched from atomic all-or-nothing (`free_count >= k`) to partial accept (2026-11-25), while `LSQv2_Block_Spec.md` §7 (L786) and `LSQv2_LQSupport_SubBlock_Spec.md` (L42–44) still frame `alloc_width = MaxFlowNum` around whole-set-width requests under `FlowIssueRate = 1` without reconciling why a 1-cflow/cycle/pipeline pacer needs a `MaxFlowNum`-wide (16-wide for VLEN=128) FreeList allocation port at all.

### 1.2 Mechanical & Editorial Defects
Verbatim copy-paste duplicate rows exist in three normative tables:
1. `LSQv2_Block_Spec.md` §2.2 (L220 and L221): identical `PhysRegFile write port (neighbour obligation)` row duplicated consecutively.
2. `LSQv2_StoreUnit_SubBlock_Spec.md` §1.1 (L66 and L67): identical `snoop_inv` port row duplicated consecutively.
3. `LSQv2_MergeBuffer_SubBlock_Spec.md` §1.2 (L69–70 and L71–72): identical pair of rows (`truncation squash request` and `drop naming`) duplicated consecutively.

### 1.3 Clarity, Maintainability & Self-Containment Critique

An automated audit of the 15 LSQv2 files reveals severe specification bloat driven by append-only historical archaeology:

| File | Size (KB) | Lines | Avg Bytes/Line | Churn Markers (`RULED`/`STRUCK`/`SUPERSEDED`/etc.) |
|---|---:|---:|---:|---:|
| `LSQv2_Block_Spec.md` | 506 | 1,006 | 515 | 228 |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | 379 | 519 | 747 | 214 |
| `LSQv2_LSQParentCL_SubBlock_Spec.md` | 292 | 390 | 767 | 235 |
| `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | 228 | 336 | 694 | 168 |
| `LSQv2_MergeBuffer_SubBlock_Spec.md` | 226 | 320 | 723 | 186 |
| `LSQv2_LoadUnit_SubBlock_Spec.md` | 224 | 354 | 647 | 166 |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | 219 | 396 | 566 | 119 |
| `LSQv2_StoreUnit_SubBlock_Spec.md` | 205 | 375 | 559 | 117 |
| Remaining 7 LSQv2 files | 719 | 1,734 | 415 | 215 |
| **Total (15 LSQv2 files)** | **2,998 KB** | **5,430** | **552** | **1,648** |

- **Cognitive Overload:** Single table cells routinely exceed 700–1,500 characters containing 3–5 layers of chronological rulings (`RULED 2026-10-07`, `AMENDED 2026-10-25`, `SUPERSEDED by ADR §20 G-42`, `STRUCK 2026-11-26`). An RTL or verification engineer cannot read a port signature or state-transition rule without manually evaluating a chronological patch stack.
- **Self-Containment Gaps:**
  - The specs cite external ADRs (`ADR 0017`, `0020`, `0024`, `0027`, `0033`, `0035`, `0043` §1–§20, `0058`) and XiangShan reference sections (`XS spec §4.2`, `§5.1`, `§11.1`) as normative authorities rather than fully stating the final behavioral contract inline.
  - Several external-block obligations are declared inside LSQv2 without corresponding contracts in the neighbor specs (e.g., byte-masked partial write ports on the Scalar Integer PhysRegFile and Vector PhysRegFile; `nc_sc_held_dests[tid]` live export to Commit; `W46 fault_state_free` and `W47/W48` NC SC register-release protocol).
  - The wiring table in `LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2b contains 60 rows (`W1a`–`W1g`, `W2`–`W48` plus lettered splits), making the parent CL a massive monolithic router with non-trivial same-cycle intra-pass ordering dependencies.

---

## Part 2: Functional Correctness Analysis

### 2.1 Critical Blocker: Circular Deadlock on IO/Device Loads & NC LR (2026-11-26 Commit Gate)

**Severity: Critical (Guaranteed Hang)**

Tracing the end-to-end lifecycle of any IO/device (`side_effect`) load or non-cacheable LR (`NC LR`) across `LoadUnit`, `LoadQueueReplay`, `ROB`, `Commit`, and `VirtualLoadQueue` exposes an **unbreakable circular deadlock**:

1. **Diversion at `LoadUnit` s1:** When an IO/device load or NC LR translates at s1, `LoadUnit` (§3.2 #6, §3.3 #3, §3.9) diverts it into the LRQ via `write_resolved_addr` (clearing `scheduled`). It does **not** issue a D-Cache PA read at s2, does **not** reach s3 completion, does **not** fire `lsq_execute_resp`, and therefore WriteBack **never** asserts `wb_rob_update_set_completed` for this `rob_idx`.
2. **Hold in `LoadQueueReplay`:** `LoadQueueReplay` §2 (L100) and §3.3 (L177) hold the entry under `head_gated` until `entries[i].committed == 1`, which is only set *"when the parent's commit walk retires the entry's `uop.rob_idx`"*.
3. **Stall in `ROB` / `Commit`:** Per `ROB_Block_Spec.md` §3.2–§3.3 and `Commit_Block_Spec.md` §3.3, Commit **cannot** retire the ROB head unless `rob_entry.can_commit == 1`. Aside from NOPs (which set `can_commit` at insert), `can_commit` is **only** set by `wb_rob_update_set_completed` from WriteBack.
4. **Deadlock Cycle:**
   `Commit waits for rob_entry.can_commit == 1` → `WriteBack waits for LoadUnit s3 lsq_execute_resp` → `LoadUnit waits for LRQ selection` → `LRQ waits for entries[i].committed == 1` → `Commit`.

**Cascading Architectural Corruptions (Even If `can_commit` Were Set Early):**
Even if a designer patched s1 diversion to prematurely set `can_commit = 1` so the load could retire before executing, three additional invariants immediately break:
- **VLQ Invariant Violation:** `VirtualLoadQueue` §3.3 assumes retirement implies completion is already visible (`mark_committed` fires at `LoadUnit` s3 row 6). Retiring before s3 frees or misorders VLQ state while the load has not yet read the device.
- **Retired/Recycled ROB Slot Corruption:** `LoadUnit` §3.4 row 6 fires `lsq_execute_resp` after the post-commit device read returns. That response routes through WriteBack → `wb_rob_update(rob_idx, set_completed=1)` to a **`rob_idx` that has already been retired and potentially reallocated to a younger instruction**. Unlike StoreUnit's W42/W47/W48 NC SC post-commit path (which explicitly holds destination register release and bypasses ROB completion), **no post-commit bypass path exists for loads**.
- **Precise Exception / Bus-Error Violation:** If the IO/device load or NC LR takes a bus access fault (SLVERR/DECERR) on the post-commit transaction, the instruction has already retired and architectural state cannot be rolled back cleanly.
- **Dependent Consumer Hang / Free-List Corruption:** Any younger instruction consuming the IO load's destination register cannot wake up until the post-commit read returns; if the ROB has already retired the load and recycled its old physical register or `rob_idx`, a subsequent trap on a younger instruction can corrupt register-file liveness.

**Verdict on Fix:** IO/device loads and NC LRs must **never** execute post-commit. They must execute **non-speculatively at the ROB head (pre-commit)**, with all older stores drained/visible as required by the ordering model, and with external interrupts held off (or handled via replay/re-issue before commitment only if the transaction has not been launched on the bus).

---

### 2.2 Secondary Functional & Edge-Case Hazards

#### F-1. NC SC Post-Commit Register-Release & Verdict Complexity (`StoreUnit` §3.4, `W42`/`W47`/`W48`)
For a non-cacheable Store-Conditional (`NC SC`), `StoreUnit` §3.4 (L193) inverts the cacheable order: at the ROB head, it fires `set_executed` so the NC SC can commit and drain to the bus, while holding its destination physical register (`dest_phys_reg`) via `nc_sc_held_dests[tid]` (`LSQParentCL` L234) and `W47`/`W48` until the bus monitor's `W42 nc_sc_verdict(tid, vsq_id, exok)` returns post-commit.
- **Hazard 1 (ROB/WriteBack Bypass):** When `W42` returns post-commit and writes `rd = 0/1` (`lsq_execute_resp`), the spec must guarantee WriteBack does **not** write `wb_rob_update` to the already-retired `rob_idx`, and that the scoreboard/IQ wakeup for `dest_phys_reg` remains valid even if the ROB entry is gone and a younger instruction has been squashed and re-dispatched.
- **Hazard 2 (Exception on Younger Instruction Before NC SC Verdict):** If a younger instruction commits? (It cannot commit before NC SC because NC SC is at ROB head, and once NC SC commits, younger instructions CAN commit if they don't depend on `rd`!). If a younger independent instruction overwrites the **same architectural register `rd`**, Commit must not free `dest_phys_reg` of the NC SC until `W48 dest_release_push` arrives — AND if the younger instruction commits and writes `rd_new`, a later trap/flush must not lose the architectural value of `rd` if the NC SC verdict was still pending when the younger instruction took an exception. This interaction is under-specified in `Commit_Block_Spec.md`.

#### F-2. PSQ Window Cancellation & Multi-Entry `W34 replay_free` Semantics
In `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §4 step 5 (`Q-31(b)`), when `write_addr` cannot allocate a PSQ entry and the youngest-first replay-victim search in `(W, psq_resv_ptr]` returns empty, PSQ retreats `psq_resv_ptr` and cancels **all** granted entries in the cancelled window in a single cycle, firing `W34 replay_free` for each cancelled entry.
- **Hazard:** `LSQParentCL` §1.2b `W34` (L112) and `LoadQueueReplay` §1.1 `replay_kill` (L48) declare `replay_free(tid, vsq_id)` and `replay_kill(tid, lq_idx)` as **`1 call`** per cycle (scalar `(tid, vsq_id)`), not a vector of up to `VSQSize` cancelled entries! A multi-entry window cancel in one cycle overflows the W34 / `replay_kill` port cardinality and silently drops StoreSet re-marks and AMO load-half kills for entries 2..N.

#### F-3. TLBI Stale Re-Translation Without Epoch Tag
After the 2026-11-26 removal of `state_tlb_walk_epoch`, freshness relies on marking entries `stale` on `W16 tlbi_inv` and serializing stale re-translation per entry.
- **Hazard:** What if a **second** `tlbi_inv(tid)` arrives **while** a stale entry's re-translation request is already in flight to the DTLB (after re-issue, before `translate_result` returns)? Without an epoch counter or an explicit `in_flight_retranslate_invalidated` latch cleared on re-issue and set on `tlbi_inv`, the returning `translate_result` from the *first* (now-stale) walk will clear `stale` and install a translation that predates the second TLBI! `LoadQueueReplay` §3.6 needs an explicit `retranslate_invalidated` bit (1 bit per entry) set if `tlbi_inv` hits while `tlb_echo_pending == 1`, forcing a second re-translation when the first echo lands.

#### F-4. RVV First-Fault (`vle*ff`) Truncation + Partial RF Write Interaction
In `LSQv2_MergeBuffer_SubBlock_Spec.md` §3.1/§3.4, ADR §20 G-35 eliminated the MergeBuffer's data gather array so cflow return beats write bytes directly into the renamed destination Vector PhysRegFile via a reverse bank map.
- **Hazard:** Under `vle*ff` (unit-stride first-fault load), elements `e > e_first` may complete out-of-order **before** element `e_first` discovers a fault. Because beats write directly into the renamed destination VRF before all siblings complete, elements `e > e_first` have already overwritten the destination VRF! If `vta == 0` (tail-undisturbed), those bytes were supposed to preserve `old_vd` (which was initialized on first arrival), NOT hold speculative post-fault data! `MergeBuffer` §3.4 #3 handles this by firing a `U-012` truncation squash (`include_inst=False`) for younger instructions, **but** a `include_inst=False` squash does **not** undo the polluted tail elements already written into the `vle*ff` instruction's own destination VRF! For `vta == 0`, the VRF destination now contains corrupted tail bytes unless either (a) `vle*ff` with `vta == 0` forces in-order element execution / holds VRF writes until `e_first` is known, or (b) `old_vd` bytes for `e >= e_first` are restored before `vle*ff` completes. This is a functional RVV architectural violation when `vta == 0`.

#### F-5. Split Scalar Load Partial RF Write on Exception
`LSQv2_Block_Spec.md` §2.2 (L220) and `LoadUnit` (`(B-high)(a)`) split a cacheable line-crossing scalar load into two cflows (low + high) that perform **per-byte masked partial writes** directly into the Scalar Integer PhysRegFile.
- **Hazard:** If the low cflow completes and writes bytes `[0..k-1]` to `dest_phys_reg`, and the high cflow takes a page fault (or is squashed), the renamed `dest_phys_reg` is discarded on trap/squash (fine for architectural state), **provided** no early-wakeup dependent consumer ever reads `dest_phys_reg` before both low and high cflows have completed without fault. The spec must explicitly prohibit `fu_early_complete` on the low cflow of a line-crossing scalar load (or guarantee `fu_early_complete` fires only on the second/final cflow), otherwise a speculative consumer can read a torn half-written integer register.

---

## Part 3: Hardware Implementation Friendliness & PPA Assessment

Even after resolving the functional bugs above, the microarchitecture as currently specified is **hostile to high-frequency synthesis (e.g., 2.5–3.5 GHz in advanced nodes)** and carries disproportionate area and wiring overhead.

### 3.1 Flawed Timing Assumptions & Non-Synthesizable Single-Cycle Operations

1. **PSQ §4 PT14 Timing Budget Is Mathematically Incorrect for Hardware:**
   - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §4 claims that youngest-first replay-victim selection over `(W, psq_resv_ptr]` is *"a youngest-first priority encode over at most `PSQSize` (64) bits"*.
   - **Why this is false:** PSQ is **free-list managed**, meaning physical slot index `0..63` has **no monotonic relationship** with VSQ program order. You cannot run a 64-bit priority encoder over PSQ slots to find the youngest store. In actual hardware, you must either:
     - Perform a 64-way parallel `VSQIdW` (9-bit) magnitude-comparator tree (6 levels of 9-bit subtractors/muxes = ~25–30 gate levels) after filtering by the `(W, psq_resv_ptr]` range, **or**
     - Project PSQ occupancy onto a 128-bit VSQ-indexed bitvector, barrel-rotate by `psq_resv_ptr`, and run a 128-bit priority encoder — and then map the winning `vsq_id` back to its PSQ chain.
2. **Single-Cycle Multi-Chain Linked-List Free (`PSQ §4` Step 5, `Q-31(b)`):**
   - In a **single** `@update_once` cycle, a failed `write_addr` triggers: (a) replay-victim search, (b) empty-result detection, (c) `psq_resv_ptr` retreat, (d) freeing **all** PSQ linked-list chains belonging to every cancelled VSQ entry in the retreated window (up to 64 PSQ entries across arbitrary variable-length linked lists), (e) summing and returning all credits, and (f) firing `W34` for every cancelled entry.
   - **Why this is non-synthesizable:** Chasing pointer chains (`link_head` → `next_ptr` → ...) in combinational logic is impossible in one cycle. To free in one cycle, hardware must implement a **64-entry parallel range-CAM** on `psq_entry[i].vsq_id ∈ (new_resv_ptr, old_resv_ptr]` (which makes the linked-list `next_ptr` array largely redundant for freeing, yet the spec maintains both!).
3. **Six Single-Cycle 128-Entry Combinational Prefix Folds (`PSQ §3.8` / `VSQ`):**
   - Publishing six separate frontiers (`state_retire_ptr`, `psq_resv_ptr`, `psq_drain_ptr`, etc.) via combinational prefix scans across `VSQSize = 128` entries in one cycle creates a deep combinational cone (≥ 14–18 logic levels including wrap-around rotation and mask generation) that feeds directly into dispatch, LRQ wakeups, and PSQ allocation.
4. **Non-Power-of-Two `VLQSize = 120` with Full-Queue Contiguous-Prefix Scan (`VLQ §3.3`):**
   - `VLQSize = 120` is not a power of two. Pointer arithmetic (`(ptr + k) mod 120`), wrap-bit handling, and barrel-rotating a 120-bit vector for the single-cycle *"maximal contiguous prefix"* dequeue scan require expensive modulo-120 comparators/adders and asymmetric rotators instead of free bit-wrapping.
   - Furthermore, freeing up to 120 entries in a single cycle provides negligible IPC gain over XiangShan's `CommitWidth` (8-wide) dequeue scan, while multiplying combinational delay and area by ~10×.
5. **88-Bit `fu_real_complete` Wakeup Broadcast Explosion (`IQ_Block_Spec.md` §3.2 / §5.4):**
   - LSQv2 emits an `IQSize`-wide (88-bit) bitmask `fu_real_complete` to the IQ, which decomposes it into up to 88 simultaneous `consumer_mask` broadcasts in one cycle. In real hardware, waking 88 arbitrary IQ entries simultaneously requires 88-port OR-reductions per IQ entry — completely unimplementable. Even if bounded by actual completion ports (`LoadPorts + VLoadPorts + StorePorts`), the interface should carry **bounded completion tags** (width `≤ CommitWidth`), never an 88-bit raw bitmask.

### 3.2 CAM, Port & Register-File Cost Explosion

| Structure / Interface | Specified Requirement | Hardware / PPA Impact |
|---|---|---|
| **LoadQueueRAW** | `P0Slots = 4` parallel P1 CAM ports over 56 entries, matching PA + **64-bit `byte_present` mask** + same-cycle P0 bypass + oldest-wins selection | Extremely high dynamic power and area (~3,584-bit CAM array with 4 read/search ports + 56-way oldest-age select tree in one cycle). |
| **LoadQueueRAR** | `LoadPorts + 1 = 4` CAM ports over 96 entries | High CAM power; 96-entry 4-port PA CAM is one of the hottest structures in an OoO core. |
| **VSQ `age_matrix`** | 128 × 128 age matrix (`VSQ §3.4`) | 16,384 flip-flops just for age comparison, even though `VSQIdW` (9-bit wrap-extended ID) already gives O(1) age comparison via a single 9-bit subtractor (`(a - b)[8]`)! |
| **PhysRegFile (Int & Vec)** | Per-byte masked partial writes on **both** Scalar Int RF (`LoadUnit` split loads) and Vector RF (`MergeBuffer`) | Forces byte-enable write decoders and bitcell/latch banking on the **Scalar Integer RF** (normally word-granular, highest-frequency multi-ported RF in the core), degrading Int RF access time and area by ~15–25% solely for rare line-crossing scalar loads. |
| **VLENB 16-Bank Scatter/Gather** | 16 independent byte banks with per-byte `bank_map` and reverse `bank_map` crossbar | Full 16×16 byte crossbar in both STA/LDU and MergeBuffer/VRF writeback; heavy routing congestion for VLEN ≥ 256. |
| **Metadata State Bloat** | `NSQSize = VSQSize = 128` holding full Instruction refs; `MergeBuffer` `instr_fault_state` (120 × 25b) + `state_completion_q` (120 × 20b); `LoadUnit` `state_coalesce` up to VLQ-sized | Storing full Instruction refs in 128-entry queues and sizing vector-only tables (`instr_fault_state`, `state_completion_q`) to `VLQSize = 120` wastes thousands of flip-flops on scalar loads that never use them. |

---

## Part 4: Concrete Architectural & Specification Improvement Recommendations

### Prioritized Roadmap

| Priority | Area | Recommendation | Impact |
|---|---|---|---|
| **P0 (Blocker)** | IO/Device & NC LR | Replace post-commit gate with **pre-commit ROB-head non-speculative issue** | Fixes guaranteed deadlock, ROB corruption, VLQ invariant, and precise bus-fault handling. |
| **P0 (Blocker)** | `vle*ff` + `vta==0` | Gate direct VRF writes for `vle*ff` (or restore `old_vd` / buffer 1 uop for `vle*ff`) | Fixes RVV architectural data corruption on tail-undisturbed first-fault loads. |
| **P0 (Blocker)** | TLBI Stale Re-Xlate | Add 1-bit `retranslate_invalidated` latch per LRQ entry | Closes double-TLBI-in-flight stale-translation race without restoring epoch counters. |
| **P0 (Blocker)** | `W34` Multi-Cancel | Either cap cancellation to 1 VSQ entry/cycle (FSM) or vectorize `W34` | Fixes silent port-overflow drop on multi-entry PSQ window cancel. |
| **P1 (PPA/Timing)** | Scalar Split Loads | **Merge low+high scalar bytes in a small 2–4 entry LoadUnit merge latch** before a single full-width Int RF write | **Eliminates per-byte masked writes from the Scalar Integer RF** (huge frequency & area win) and eliminates torn-register early-wakeup hazards. |
| **P1 (PPA/Timing)** | VSQ `age_matrix` | **Delete the 128×128 `age_matrix`**; use 9-bit `VSQIdW` wrap-bit subtraction `(a - b)[8]` | Saves 16,384 FFs and routing with identical O(1) age comparison. |
| **P1 (PPA/Timing)** | `VLQSize` & Dequeue | Change `VLQSize` from **120 → 128** (power of two) and cap dequeue scan to `CommitWidth` (8/cycle) | Eliminates `mod 120` arithmetic and 120-way combinational prefix scan with zero measurable IPC loss. |
| **P1 (PPA/Timing)** | PSQ Replay & Cancel | Replace single-cycle multi-chain cancel with **multi-cycle drain/free FSM** (or tag PSQ entries with `vsq_id` and drop linked-list pointers); pipeline replay-victim selection across 2 cycles | Makes PSQ synthesizable at target frequency; eliminates impossible single-cycle pointer chasing. |
| **P1 (PPA/Timing)** | `fu_real_complete` | Replace 88-bit raw bitmask with **bounded completion-port tags** (`≤ LoadPorts + VLoadPorts + StorePorts`) | Makes IQ wakeup physically implementable. |
| **P2 (Area/Power)** | RAW/RAR Filtering | Add **12-bit/16-bit PA hash / bloom filter** or bank RAW/RAR by cache-line index bits `PA[9:6]` | Cuts dynamic CAM power by 4–8× and reduces 4-port 56/96-entry CAM area. |
| **P2 (Area/Power)** | Vector Tables | Size `instr_fault_state` and `state_completion_q` to `MaxInFlightVecLoads` (e.g., 16–32), not `VLQSize` (120) | Cuts vector-metadata FF area by 4–7×. |
| **P2 (Perf/Simplicity)** | NC SC Handling | Execute NC SC **pre-commit at ROB head** (wait for bus `exok` before setting `can_commit`) instead of post-commit `W42`/`W47`/`W48` | Eliminates `nc_sc_held_dests`, `W47`, `W48`, Commit-side free-list hold logic, and younger-exception hazards. NC SC is rare; pre-commit stall has ~0% real-world IPC impact. |
| **P2 (Spec Hygiene)** | Spec Consolidation | Strip all 1,648 historical churn markers/strike-throughs into a separate `ADR_Changelog.md`; establish a single machine-checkable schema for ports & constants | Cuts spec size by ~50–60% and prevents partial-rollout contradictions. |

---

### 4.1 Deep-Dive on Top Architectural Improvements

#### 1. Clean Non-Speculative ROB-Head Protocol for IO/Device Loads, NC LR, and NC SC
Instead of two different, fragile post-commit mechanisms (a broken commit-gate for IO/device loads & NC LR, and the complex `W42`/`W47`/`W48` held-register dance for NC SC), unify **all three** under one simple **ROB-head pre-commit non-speculative protocol**:
- At s1, IO/device loads, NC LRs, and NC SCs divert to LRQ/VSQ with `head_gated = 1` and do **not** set `can_commit`.
- When the instruction reaches `rob_head` (and for NC SC / ordered IO, when all older stores have drained to the memory system), the LSQ issues **exactly one** bus transaction.
- While the bus transaction is in flight, `Commit` holds off external interrupts (since the instruction is at `rob_head` and not yet `can_commit`, architectural state is clean; once launched on the bus, it completes atomically and then sets `can_commit = 1` via standard WriteBack).
- **Result:** Zero deadlock, zero post-commit ROB/VLQ/RF hazards, precise bus-error exceptions, and complete deletion of `nc_sc_held_dests`, `W47`, and `W48`.

#### 2. Eliminate Scalar Integer RF Byte-Masked Writes via a 4-Entry Split-Load Latch
Forcing byte-enable write ports onto the Scalar Integer PhysRegFile solely to avoid a tiny merge buffer for misaligned line-crossing scalar loads is a poor PPA trade-off:
- Line-crossing scalar loads represent <1–2% of dynamic loads, whereas the Scalar Integer RF is on the critical path of the entire integer execution cluster.
- Add a tiny **4-entry × 64-bit Split-Load Merge Buffer** inside `LoadUnit` (256 bits of data FFs total). The low cflow deposits its bytes into the latch and suppresses `lsq_execute_resp` / `fu_early_complete`. When the high cflow arrives cleanly, `LoadUnit` merges the two halves in 1 mux level and performs **one ordinary full-width 64-bit write** to the Integer RF.
- **Result:** Standard, fast, word-granular Integer RF; zero torn-register speculation bugs; negligible area (~0.02% of LSQ).

#### 3. Eliminate the 128×128 VSQ `age_matrix` and Simplify PSQ Storage/Cancellation
- **Drop `age_matrix`:** Every VSQ entry already carries an `(n+2)`-bit wrap-extended `VSQIdW` (9 bits for 128 entries). Comparing any two live entries `a` and `b` is a 9-bit signed subtraction — ~4 gate levels, zero flip-flops. Replacing the 128×128 flip-flop matrix eliminates 16,384 FFs and massive fan-out routing.
- **Simplify PSQ Cancellation & Replay:**
  - Rather than chasing linked lists in 1 cycle during a window cancel, store `vsq_id` in each PSQ slot (already needed for forwarding/snoop) and make cancellation a **pipelined 2-stage or multi-cycle FSM** (stall `write_addr` for 1–N cycles while freeing cancelled entries and emitting 1 `W34` per cycle). Window cancellation is an exceptional backpressure corner case; optimizing it for 1-cycle combinational completion wastes huge area and wrecks timing for zero IPC benefit.
  - Similarly, pipeline the youngest-first replay-victim search across 2 cycles (cycle 1: filter PSQ entries in `(W, psq_resv_ptr]` and project onto a 128-bit VSQ bitmap; cycle 2: rotated priority encode + victim eviction).

#### 4. Fix `vle*ff` First-Fault Direct-to-VRF Corruption
With MergeBuffer's gather array removed (ADR §20 G-35), direct-to-VRF writes are safe for ordinary vector loads (if any element faults, the whole instruction traps and `dest_vec_reg` is discarded), **except** for `vle*ff` (unit-stride first-fault) where element `e_first > 0` truncates `vl` instead of trapping:
- **Recommended Hardware-Friendly Fix:** When `vle*ff` is active with `vta == 0` (tail-undisturbed), either (a) pace `vle*ff` cflows **in-order** and gate each beat's VRF write on the previous beat completing without fault (since `vle*ff` is rare, in-order pacing costs virtually zero IPC and requires zero extra data storage), or (b) allocate a small 1-uop (`VLEN`-bit) staging register for `vle*ff` only.

#### 5. Banked / Hash-Filtered RAW & RAR CAMs + Bounded IQ Wakeups
- **Bank RAW and RAR by `PA[7:6]` (4 banks):** A 4-bank RAW (14 entries/bank) and 4-bank RAR (24 entries/bank) reduce CAM capacitance and search power by ~4× and simplify the 4-port `P0Slots` arbitration.
- **Replace 88-bit `fu_real_complete` with Port-Bounded Tags:** Have LSQv2 emit at most `LoadPorts + VLoadPorts + StorePorts` `(valid, iq_idx)` completion tags per cycle (or `phys_reg` wakeup tags, matching standard OoO wakeup networks) rather than an 88-bit raw bitmask.

---

### 4.2 Specification Refactoring Plan (Before RTL / CL Implementation)

1. **Separate Normative Spec from ADR History:** Move all `RULED`/`STRUCK`/`SUPERSEDED`/`AMENDED`/`TOMBSTONE` history into a dedicated `LSQv2_ADR_Changelog.md`. Each SubBlock spec should state **only** the current active architecture, targeting ≤ 200 bytes/line and zero strike-throughs.
2. **Enforce Single-Source-of-Truth Schema Checks:** Maintain a machine-readable JSON/YAML manifest of all 60 `W*` wires (name, producer, consumer, exact payload fields, max calls/cycle) and all global parameters (`VLQSize`, `VSQSize`, `PSQSize`, `LRQSize`, `MaxFlowNum`, etc.), and auto-verify every SubBlock spec and neighbor spec (`IQ`, `Commit`, `ROB`) against it in CI so partial rollouts (like `state_tlb_walk_epoch`, `LsInstEntries`, `head_gated`) fail immediately.
3. **Close Neighbor-Spec Contracts Explicitly:** Add explicit interface sections to `Commit_Block_Spec.md`, `ROB_Block_Spec.md`, `IQ_Block_Spec.md`, and the PhysRegFile spec for every LSQv2 cross-boundary requirement before freezing the spec.
