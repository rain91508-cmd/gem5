# Consolidated Architectural & Specification Review Report: LSQv2 (15-File Spec Set)

## Executive Summary & Verdict

The **LSQv2 specification set** (comprising `LSQv2_Block_Spec.md` and its 14 sibling sub-block and testbench injection specs) defines a XiangShan Kunminghu-v3–inspired, cflow-granular, out-of-order Load/Store Queue with full RVV vector memory support, free-list-managed physical queues (`PSQ`, `LRQ`, `RAR`, `RAW`), a non-gathering `MergeBuffer`, and an ORB-less replay architecture (`ADR 0058`).

| Evaluation Dimension | Rating | Summary Assessment |
| :--- | :--- | :--- |
| **Consistency & Coherence** | **B+** | Strong automated seam enforcement (Gates 1–4, 57-row `W1a–W44` wiring table, single-home width/parameter tables). However, late-stage rulings (`Q-11`, `Q-17`, `Q-45(A')`, `Q-46(a)`) left several cross-file contradictions and unpropagated assumptions. |
| **Clarity & Self-Containment** | **B** | Self-contained within the 15-file set (with 6 explicitly parked neighbor dependencies in `Block` §9). However, heavy **“amendment accretion”** (inline strike-throughs layered 3–4 deep) makes clean-room implementation error-prone without a compaction pass. |
| **Functional Correctness** | **B- (Needs Fixes)** | Scalar and common-case vector flows are sound, but **two high-severity architectural bugs** exist in late-landed rulings: (1) `Q-17` (the 2026-11-14 commit rule) collides with `D-1=B` (shared `rob_idx` across sibling uops) to re-open the `B-3` credit deadlock and cause silent data loss on mid-instruction vector store traps; (2) `eorn` (adaptive over-reserve cap) can underflow `MinimalLsqV2Config` below the 22-credit bundle bound and never resets on full-pipeline squashes. |
| **Hardware Realizability** | **C+ (CL- friendly, RTL-heavy)** | Well-structured for PyMTL3 5-layer CL modeling (`@update_ff` / `@update_once`), but several single-cycle combinational constructs (cascaded multi-lane 128-entry replay searches, 64-to-128 cflow-to-VSQ fact broadcasts, 120-wide VLQ/LRQ scans, and 3× `VLEN`-wide VRF partial write ports) will create severe timing/area bottlenecks in RTL. |

---

## Part 1: Specification Consistency, Clarity, Self-Containment & Coherence

### 1.1 Architectural & Documentation Strengths
1. **Single-Home Parameter & Width Discipline (`Block` §2)**: Consolidating all capacity, port, and index-width formulas (`LQIdxW`, `LQIdW`, `SQIdxW`, `VSQIdW`, `PsIdxW`, `DcacheWrTagW`, `TlbHintW`) into `Block` §2 prevents magic-number drift across sub-blocks.
2. **Explicit Cross-Block Wiring & Read Mesh (`LSQParentCL` §1.2a / §1.2b)**: The 57-row `W1a–W44` wiring table and the combinational-read mesh explicitly account for every producer/consumer pair, per-cycle call bound (`I5`), and multi-thread owner conjunct (`SQ-Q18(a)`).
3. **Wrap-Aware Age Discipline & Liveness Gate (`Block` §0, `ADR §20 G-18` / `G-33`)**: Extending `VSQIdW` and `LQIdW` by 2 bits (`m = n + 2`) with a single sign-of-subtraction predicate (`is_before`/`is_not_before`/`is_after`) and a mandatory pre-compare liveness gate (`allocated ∧ ¬marked`) cleanly solves ring-wrap aliasing.

### 1.2 Cross-File Inconsistencies & Unpropagated Rulings
Despite the automated census gates, several late rulings were applied to their primary file without updating dependent assertions in sibling files:

1. **`Q-11` Prepend Link-List Order (`PSQ` §3.1) vs. Low-Line-First Drain Assertions (`Block`, `StoreUnit`, `TestbenchInjection`)**:
   * **The Conflict**: On 2026-11-14, `Q-11` amended `PSQ` §3.1 so that every `write_addr` call **prepends** the new entry to `VSQ.entries[vsq_id].link_head` (eliminating the tail walk). `PSQ` §3.1 and §6 (`test_drain.py`) explicitly note that for a cross-line scalar store (which issues the low line in cycle 1 and the high line in cycle 2), **the high line is now `link_head` and drains first**.
   * **Unpropagated Sibling Sites**: `Block` §0 (`Cross-line scalar store` row), `Block` §7 (`R4 / cross-line scalar store`), `StoreUnit` §3.6 #2, `StoreUnit` §6 (`test_misaligned_scalar.py`), and `TestbenchInjection` §0 / §4 #7 / §6 (`test_responder_memtype.py`) still normatively require that the low line is `link_head` and drains first (*"assert their order is the VSQ link-list order — low line first (it is the link head)"*). A testbench built to `TestbenchInjection` §4 #7 will fail against `PSQ` §3.1.
2. **Scalar STD Chain-Iterating Byte Split (`StoreUnit` §3.3 #1) vs. Scalar Empty `elem_set` (`PSQ` §2)**:
   * **The Conflict**: `StoreUnit` §3.3 #1 states that scalar STD iterates the uop's chain from `link_head`, *"shaping the data onto each entry's byte lanes by that entry's own element set — the byte split between a cross-line pair is the first entry's element-set boundary."*
   * **The Mismatch**: In `PSQ` §2 (`data` row, `Q-37(a)`) and `StoreUnit` §6 (`test_sta_hit_effects.py`), **a scalar cflow carries an empty `elem_set` (all zeros, never read)**! For a scalar cross-line store, byte-lane shaping is determined by each entry's `bank_map` (or `vaddr[5:0]` and `size`), not `elem_set`—and under `Q-11` prepend, the first entry visited at `link_head` is the high line, not the low line.
3. **`RAR` §4 Visibility Matrix Contradicts `RAR` §3.1 #2/#3 (`Q-46(a)` NC/Device Exemption)**:
   * **The Conflict**: `RAR` §3.1 #2/#3 (`Q-46(a)`, 2026-11-16) struck `is_nc_or_device` from the born-released fold (`released₀`) so that NC loads are born with `released = False` and never trigger spurious `flushAfter` squashes.
   * **Stale Residue**: `RAR` §4 (*Timing — Visibility matrix*) still states in live text: *"if C ∈ {N−1, N} E's coverage is the fold (§3.1 #3 — the `data_valid` arm struck; **the fold is the NC/device arm plus the release-match arm**)"*.
4. **`PSQ` §0 and §6 (`test_stale_nack.py`) Contradict `Q-17` (Struck `§20 G-32` Fault Clip)**:
   * **The Conflict**: Under the 2026-11-14 commit rule (`Q-17`), `StoreUnit` §3.2 #4, `PSQ` §3.9, `VSQ` §3.2 #3, and `Block` §7 struck the two-placed `§20 G-32` straddling-cflow fault clip.
   * **Stale Residue**: `PSQ` §0 (header ADRs carried) and `PSQ` §6 (`test_stale_nack.py`) still mandate testing the struck clip (*"every later cflow of the uop is sent `has_exception=True`, and the faulting cflow's `bank_map`/`byte_present` are clipped to elements `< elem` — then the uop retires and no-op-pops"*).
5. **Tuple Signature Drift in `TestbenchInjection` and `PSQ` §8**:
   * `TestbenchInjection` §4 #4 writes the `write_addr` probe tuple as `(tid, vsq_id, nsLsElem, slot: [(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, is_sc)])` — missing `elem_set`, `nack`, and `force_virt`, and wrapping `slot` in a list.
   * `TestbenchInjection` §6 (`test_vec_uop_stub.py`) omits `ordered` and `idx_eew` from the `execute_vec_load` and `execute_vec_store` tuples (which were added in §3 per `Q-42(a)`).
   * `PSQ` §8 (second-to-last bullet, `PF12` extension) quotes `forward_query`'s req tuple without `memory_type` (which was added in `PSQ` §1.1 and `Parent` W3 per `Q-45(A')`).
   * `VSQ` §2 (`entries[i].link_head` Meaning cell) and `VSQ` §7 still say `link_head` is written on the *first* `write_addr` call, whereas `VSQ` §2's `Set / cleared by` cell and `VSQ` §8 (`[link-head]`) were updated to *every* call (`Q-11` prepend).

### 1.3 Clarity & Self-Containment Assessment
* **Self-Containment**: High within the LSQv2 boundary. All 6 external interfaces not yet finalized (`DTLBProbeCL` E2 addendum, `IQ` W33 `replay_notify` mirror, `Dispatch` deferred insertion, `Commit/ROB` `psq_cmt_ptr` gate, `ReadOperand` vector operand delivery, `WriteBack` signal-only `create_vec_load` + `PhysRegFile` masked write) are explicitly cataloged in `Block` §9 and `MergeBuffer` §8 #14.
* **Clarity Debt (“Amendment Accretion”)**: Across all 15 files, normative sections retain multi-generation inline strike-throughs (e.g., `ADR 0043` → `§14` → `§15` → `§16/§17` → `§20` → `ADR 0058` → `W2/W3/W4/Q-*`). In several sections (such as `PSQ` §3.4/§3.8 and `Parent` W4/W16/W21), over 60% of a paragraph consists of historical explanations of why previous drafts were wrong.
  * **Recommendation**: Before handing the specs to implementers, move all `~~struck~~` text and historical rationale into §7 (`v1 / Draft Delta`) or an archive appendix, leaving §§1–4 with **only** the live, operative rules.

---

## Part 2: Functional Correctness Audit (Architectural Bugs & Edge Cases)

### 2.1 [CRITICAL-1] `Q-17` ("Commit Rule") Collides with `D-1=B` (One ROB Entry per Vector Instruction), Re-Opening the `B-3` Deadlock and Causing Silent Data Loss on Mid-Instruction Vector Store Faults

This is the most serious architectural defect in the current specification set. It arises from the interaction of three rules:
1. **`D-1=B` (`Block` §0, `VSQ` §0)**: All `uopNum` sibling uops (up to 8) of a vector instruction share **ONE `rob_idx`** (a single ROB entry).
2. **`Q-17` (2026-11-14 Commit Rule — `Block` §0 I4, `VSQ` §0, `VSQ` §3.2 #1b, `PSQ` §3.4)**: Strengthened the VSQ retire walk (`retire_walk` / `set_can_wb`) with a 4th conjunct: **"`commits` — the store's instruction commits (the walk fires on the commit event, Parent W12 `commit_stores`); a faulting store traps and never commits, so the walk never fires for it and `canWB` is never set"**; and **struck** R2 ("drain-then-trap") and the `§20 G-32` straddling-cflow byte clip.
3. **Trap-Resume `vstart` (`VSQ` §3.2 #3 & #4)**: On a vector store fault at `chunk_idx` and element `elem`, the trap sets **`vstart = chunk_idx·(VLEN/SEW) + elem`**, and on trap resume, uops/elements below `vstart` are skipped as no-access no-ops (`R3`).

**Why this breaks functional correctness in two ways:**

* **Failure Mode A — Re-opens the `B-3` Multi-Uop Credit Deadlock**:
  Consider an 8-uop vector store (`LMUL=8`, `eew=8`, `nsLsElem = 16` credits per uop, total 128 credits across the instruction) under `MinimalLsqV2Config` (`PSQCredits = 24`) or parity (`PSQCredits = 80`).
  - Uop 0 (or Uops 0..4 at parity) takes `nsLsElem = 16` credits at dispatch and executes STA+STD.
  - Uops 1..7 (at minimal) or Uops 5..7 (at parity) **park in the NSQ** waiting for `free_credits` to be freed by older uops draining (`Block` §2.6: *"the instruction-level product (`uopNum × MaxFlowNum`, up to 128 at parity) is never resident as credits, because each uop reserves, STA-allocates and drains in its own turn"*).
  - Under `D-1=B`, the single ROB entry for the vector instruction **cannot commit** until all 8 uops (Uops 0..7) have executed!
  - Under `Q-17`, Uop 0 **cannot set `canWB` and drain** until *"the store's instruction commits"*!
  - **Deadlock cycle**: Uop 0 waits for the instruction to commit before draining $\rightarrow$ the instruction waits for Uops 1..7 to execute before committing $\rightarrow$ Uops 1..7 wait in the NSQ for Uop 0 to drain and free `PSQCredits`!
  - *(Note: The original R1 "head-early per-uop drain" was invented specifically to break this cycle by retiring and draining Uop 0 as soon as the instruction reached `rob_head` and Uop 0 was `executed ∧ retire_ready`, **before** the whole instruction committed from the ROB!)*

* **Failure Mode B — Silent Data Loss on Mid-Instruction Vector Store Page/Access Fault (`vstart > 0`)**:
  Suppose a 2-uop vector store (`LMUL=2`, `SEW=32`, 4 elements/uop) has Uop 0 (`chunk_idx=0`, elements 0..3) succeed, and Uop 1 (`chunk_idx=1`, elements 4..7) take a TLB page fault on element 6 (`elem = 2` within Uop 1, which is on the next 4 KB page).
  - Because Uop 1 faults, the instruction traps at the ROB head and **does not commit**.
  - Even if Uop 0 already drained at the head, within Uop 1 itself, elements 4 and 5 (`< elem`) are in the **faulting uop**.
  - Because `Q-17` states *"a faulting uop never commits, so no bytes of it land at all"* and **struck the `§20 G-32` byte clip**, elements 4 and 5 of Uop 1 **never drain to memory**.
  - Yet `VSQ` §3.2 #3 traps with `vstart = chunk_idx·(VLEN/SEW) + elem = 1·4 + 2 = 6`!
  - After the OS page-fault handler maps the page and executes `sret`, the resumed vector store starts at **`vstart = 6`**, skipping elements 0..5!
  - **Result**: Elements 4 and 5 (and, if `canWB` waited for whole-instruction commit, elements 0..3 as well) are **never written to memory** either before or after the trap!

* **How to Fix CRITICAL-1**:
  You must choose **one** of two self-consistent architectural models (do not mix them):
  * **Option 1 (Restore Per-Uop Head Drain + `§20 G-32` Clip — Spike Byte-Exact)**: Keep R1's per-uop ROB-head retire (`set_can_wb` fires per uop when the instruction is at `rob_head` and that uop is `executed ∧ retire_ready`, without waiting for younger sibling uops of the same `rob_idx` to finish), **and** restore the `§20 G-32` pre-`elem` byte clip on a straddling faulting uop so that all elements `< vstart` drain before the trap is taken (R2). This preserves `B-3` deadlock freedom at `MinimalLsqV2Config` and makes `vstart = chunk_idx·(VLEN/SEW) + elem` exact.
  * **Option 2 (Uop-Granular Trap `vstart` + Per-Uop Head Drain for Non-Faulting Older Siblings)**: Allow non-faulting older sibling uops (`0 .. chunk_idx - 1`) at `rob_head` to set `canWB` and drain as each completes (closing the `B-3` deadlock and draining `0 .. chunk_idx - 1`), withhold `canWB` only on the faulting uop (`chunk_idx`) and younger siblings, and set the trap's **`vstart = chunk_idx·(VLEN/SEW)`** (the start of the faulting uop's chunk, since RVV allows trapping at any element boundary `≤` the faulting element, or if `elem > 0` within `chunk_idx` is required by Spike diff-testing, only fault at the start of a cflow/uop or keep the `§20 G-32` clip).

---

### 2.2 [HIGH-1] `eorn` (Adaptive Over-Reserve Counter) Can Throttle `MinimalLsqV2Config` Below the Bundle Bound and Never Resets on Full Squash

In `PSQ` §2, `PSQ` §3.0, `Parent` §3.1 #2, and `Block` §0 I1:
* `eorn` is initialized to `IORN = ORBSize` (`16` at parity, `8` at `MinimalLsqV2Config`).
* Admission requires: *"outstanding reservations must stay below `PSQSize + eorn`, equivalently the `free_credits` counter must stay above `IORN − eorn`"* (`free_credits > IORN - eorn`).
* On every PSQ-full search retreat (`Q-31(b)`), `eorn` is debited by the sum of outstanding claims of the waiting store `W` and every canceled granted store in `(target, old psq_resv_ptr]`, saturating at `0`.
* Recovery is **accept-pop only** (`+1` per accept-pop, capped at `IORN`); *"replay-free and cancel-free do not credit the counter."*

**Three bugs in this mechanism:**
1. **Strict Inequality (`>`) Wastes 1 Credit Permanently**: Since `outstanding_reservations = (PSQSize + IORN) - free_credits`, the condition `outstanding_reservations <= PSQSize + eorn` is **`free_credits >= IORN - eorn`**, not `free_credits > IORN - eorn`. With strict `>`, even at reset (`eorn = IORN`), `free_credits > 0` prevents the last credit from ever being used; and when `eorn = 0`, `free_credits > IORN` caps usable credits at `PSQSize - 1` (`15` at minimal, which is `< MaxFlowNum = 16`, so **a 16-cflow vector uop can never be admitted or promoted — deadlock!**).
2. **Even with `>=`, `eorn = 0` Breaks the `ADR §20 G-27` / `G-46` Bundle Bound (22 Credits) at `MinimalLsqV2Config`**:
   `ADR §20 G-46` raised `MinimalLsqV2Config`'s `ORBSize` from 4 to 8 (`PSQCredits = 16 + 8 = 24`) specifically so a worst-case 2-cycle dispatch bundle `{16, 2, 2, 2} = 22` credits could be admitted without underflowing `free_credits`. When `eorn` is debited to `0`, the effective credit cap drops to `PSQSize = 16` (< 22). If the threshold check is applied post-take across a bundle, a `{16, 2}` call at `W1f` (`reserve_credits`) needing 18 credits will fail forever even when the PSQ is completely empty!
3. **No Recovery on Full-Queue Squash (`sq_empty`)**:
   If a wrong-path speculative store burst triggers a search retreat (debiting `eorn` to `0`) and is then **squashed by `ic_squash`** when there are fewer than `IORN` older committed stores in the pipe, `cancel-free` does not restore `eorn`. Once the few older stores drain, the entire store pipeline is empty (`sq_empty == True`, `free_credits == PSQSize + IORN`), yet `eorn` remains stuck at a degraded value!
* **Fix**:
  1. Change the threshold inequality from strict `>` to **`free_credits >= IORN - eorn`** (or apply the `eorn` cap only while `PSQ` has ≥ 1 allocated entry so an empty PSQ can always admit a full bundle).
  2. Reset `eorn := IORN` whenever `sq_empty` holds (all threads have zero live VSQ entries and zero allocated PSQ entries).

---

### 2.3 [HIGH-2] `MergeBuffer` `vrf_partial_write` Port Missing Triggers and Arbitration for Non-Beat Writes (`§20 G-35` & `W4-F13(a)`)

Under `ADR §20 G-35` and `G-02(a)` (2026-10-26 consolidation), `create_vec_load` is **signal-only** (`data` is don't-care, and `WriteBack` performs no vector register write from `create_vec_load`). Instead, `MergeBuffer` §1.2 added `vrf_partial_write(dest_vec_reg, byte-key set, data)` with the trigger: *"On each arriving `cflow_return_beat` (§3.1 #2 — the byte-key write)... Bound: `≤ LoadPorts`/cycle"*.

**The Gap**: There are **three** MergeBuffer paths that write policy/restore bytes to `dest_vec_reg` **without** an arriving `cflow_return_beat`:
1. **Vacuous / Zero-Participation Completion (`MergeBuffer` §3.2 #1 & §3.5 `ADR §20 G-49`)**: When the participating set is empty (`vl = 0`, `vstart == vl`, all-masked, or all-below-`vstart` trap resume), **zero `cflow_return_beat`s ever arrive**. `MergeBuffer` §3.2 #1 states that the `alloc_slot` / `vec_exec_context` completion edge performs the degenerate whole-register initializing write from `old_vd`/policy.
2. **Fault-First Arrival (`MergeBuffer` §3.4 #1, `Q-13(a)`)**: When a `cflow_return_fault` arrives before any live `cflow_return_beat`, §3.4 #1 states that the faulting arrival writes the tail-policy value to elements `≥ fault_elem` and to masked-off elements `< fault_elem`, and sets `dst_initialised`.
3. **Sibling `vl_new` Completion Restore (`MergeBuffer` §3.2 #3, `Q-14(a)`)**: When a younger sibling uop completes after an older sibling latched `vl_new` in `instr_fault_state`, §3.2 #3 states that *"before the completion fires, if the per-instruction record (§2) holds a `vl_new`, the MB RESTORES the tail-policy value... to every element of this slot's range at or after `vl_new`"*.

* **Fix**: Explicitly state in `MergeBuffer` §1.2 and §3.1/§3.2/§3.4 that all three non-beat writes drive `vrf_partial_write`, and specify how they arbitrate with arriving `cflow_return_beat`s within the `≤ LoadPorts/cycle` bound on `vrf_partial_write` (or hold the completion/fault edge for 1 cycle if all `LoadPorts` write slots are busy with beats).

---

### 2.4 [MED-1] `PSQ` §3.1 Window Cancel (`Q-31(b)`) "Begun Draining" Check Needs a Explicit 1-Bit State Flag

In `PSQ` §3.1 (`Q-31(b)`), when `psq_resv_ptr` retreats, any granted entry in `(target, old psq_resv_ptr]` is canceled unless it *"has begun draining — any cflow accept-popped"*. The spec proposes testing this via: *"a fully-arrived entry (`addr_arrived_cnt == psLsElem_latched`) whose resident count is below the latched count has begun draining"*.
* **Problem**: Neither `PSQ` §2 nor `VSQ` §2 declares a maintained per-uop `resident_cnt[(tid, vsq_id)]` register (only `addr_arrived_cnt` is declared), and `C-E37` explicitly forbids counting resident nodes by traversing `link_next` chains in a single cycle. Moreover, what if a streaming store (or a store whose `canWB` somehow set early) pops a beat, or what if we simply want a 1-bit test?
* **Fix**: Add a 1-bit per-uop flag `drain_started[(tid, vsq_id)]` (cleared at admission per `§20 G-23`, set on the first accept-pop for that `(tid, vsq_id)`). Then "has begun draining" is a 1-bit read `drain_started[(tid, vsq_id)]` with zero arithmetic and zero chain traversal.

---

## Part 3: Hardware Implementation Friendliness & RTL Realizability Audit

While the spec is well-tailored for a 5-layer PyMTL3 cycle-level (`CL`) model, several mechanisms pack multi-step or wide-fan-in operations into a single `@update_once` combinational pass that will become critical-path or area bottlenecks in RTL:

1. **Multi-Lane Serialized Combinational Replay Search + Chain Free (`PSQ` §3.1, §4 Step 5)**:
   * **The Spec**: `PSQ` §3.1 states that `replay_search` is a single-cycle combinational selection over a 128-entry window `(W, psq_resv_ptr]`, and *"Simultaneous multi-lane triggers serialize by intra-pass step order (each lane's attempt plus search ordered within the pass; a later lane sees earlier lanes' frees), so the single searcher needs no arbiter and no busy flag"*. Plus, under `Q-31(b)`, the retreat also cancels and frees **every** granted entry in the retreat window `(target, old psq_resv_ptr]` in that same step!
   * **Hardware Reality**: In RTL, serializing up to 3 STA/STD lanes' 128-wide priority searches—where Lane 0's search finds a victim, walks/clears its PSQ entries, updates the victim bitmask, and feeds Lane 1's search in the **same clock cycle**—creates a 3× cascaded 128-bit priority encoder + CAM-clear critical path. Furthermore, freeing all PSQ slots belonging to *multiple* uops in `(target, old psq_resv_ptr]` in one cycle requires a 64-entry parallel range comparator on `ctrl[i].vsq_id` (similar to `redirect_clean`), not a pointer walk.
2. **Computing Per-VSQ-Entry `cflow-resident` and `raw_check_complete` Across a 64-Entry Free-List PSQ (`PSQ` §3.4 / §3.8)**:
   * **The Spec**: `W3-F07` (`PSQ` §3.8) computes a 128-entry combinational `shared ready mask` (one bit-vector per VSQ entry `0..127`) every cycle, then runs 7 prefix reductions over it (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`, `psq_cmt_ptr`).
   * **Hardware Reality**: Because the PSQ (`PSQSize = 64`) is **free-list managed**, the cflows belonging to `vsq_id` sit at arbitrary `ps_idx` indices `0..63`. If `cflow-resident(vsq_id)` and `raw_check_complete(vsq_id)` are evaluated combinationally by scanning `ctrl[0..63]` for matching `vsq_id`s, that requires **64 × 128 = 8,192 comparators** every cycle just to form the ready mask! (See **Optimization 3** below for a simple counter-based fix that eliminates all 8,192 comparators.)
3. **120-Wide Single-Cycle Scans in `VLQ` (§3.3) and `LRQ` (§3.5 `Q-10(a)`)**:
   * `VLQ` §3.3 walks up to `VLQSize = 120` entries in a single cycle to advance `state_deq_ptr` (`ld_wb_ptr`). In RTL, XiangShan bounds this to `CommitWidth = 8` per cycle.
   * `LRQ` §3.5 (`Q-10(a)`) requires `squash_cancel` to walk the entire flushed `lq_idx` range (up to 120 uops) and, for each `lq_idx` in the range that has **zero** allocated entries in the 120-entry `LRQ`, deliver a vacuous `lq_free_edge(lq_idx)` to the VLQ. Naively checking 120 `lq_idx` values against 120 `LRQ` entries is a 120×120 = 14,400-comparator matrix! (In hardware, this should be a 120-bit bitmask of `has_lrq_entry[lq_idx]` maintained at `generation_alloc` and `free`).
4. **3× `VLEN`-Wide Byte-Masked VRF Write Ports (`MergeBuffer` §1.2 `vrf_partial_write`)**:
   * Driving up to `LoadPorts = 3` independent `VLEN`-wide byte-masked writes per cycle into the Vector Physical Register File (`PhysRegFile`) is very expensive in VRF wire tracks and bank-write ports.

---

## Part 4: Concrete Suggestions to Improve Performance and Hardware Cost

### 4.1 Performance Improvements

1. **[Perf & Power] Fix the `Q-45(A')` Type-Blocked Forwarding Spin-Poll Loop (`PSQ` §3.3 / `LRQ` §3.2)**:
   * **Current Behavior**: When a cacheable or plain-NC load hits an older NC/device store in `PSQ` §3.3 (`Type-blocked`), the PSQ returns `incomplete` → `C_SMF` (`wake = drain ∨ visibility`). Because `visibility` is *already true* for a PSQ-resident store whose RAW check settled, `PSQ` §3.3 notes that the load wakes up on the very next cycle, re-issues through `reissue_out`, hits the same store, and **spins in a continuous replay loop every few cycles** until the store reaches the ROB head and drains. This wastes `reissue_out` (1/cycle) and LoadUnit s0–s3 bandwidth, starving other legitimate replays.
   * **Improvement**: For a `Type-blocked` match in `PSQ` §3.3, either (a) map the replay cause to **`C_ST` with `block_ref = entry.vsq_id`** (waking on `is_not_before(drain, block_ref) ∨ sq_empty`), or (b) add a 1-bit sub-mode on `C_SMF` (`wait_drain_only = 1`) that disables the `visibility` disjunct when `C_SMF` was triggered by a `Type-blocked` store or a `cbo_blocked` store (note that `cbo_blocked` has the exact same spin-poll bug if the CBO is already `visibility`-satisfied!). This turns a continuous pipeline-thrashing poll loop into a zero-power sleep until the blocking store/CBO actually drains.

2. **[Perf] Increase `DeferredFirePorts = 1` or Merge Site-3 RAW Fires with Unused Site-1 Slots (`Block` §2.3 / `PSQ` §3.9)**:
   * **Current Behavior**: `P0Slots = (storeAddrPorts + VStoreAddrPorts) + DeferredFirePorts = 3 + 1 = 4`. Site 3 (post-TLB-miss / post-TLBI fresh translations in `PSQ` §3.9) is hard-capped at `DeferredFirePorts = 1` per cycle, even when the 3 STA lanes (`site 1`) are idle (which is common right after a DTLB walk completes for a burst of Nacked vector cflows!).
   * **Improvement**: Allow `PSQ` §3.9's deferred RAW fires to **opportunistically use any unused slots of the 4-wide `P0Slots` RAW input bus** in a cycle (guaranteed `≥ 1` slot via `DeferredFirePorts = 1`, up to `4` slots/cycle when STA s1 is idle). This drains post-TLB-miss vector store RAW checks up to **4× faster** at zero additional `P0Slots` CAM hardware cost!

3. **[Perf] Relax `rar_full` Margin (`free_count < 2 × LoadPorts = 6`) for Single-Cflow Scalar/Re-issue Calls (`RAR` §3.5)**:
   * **Current Behavior**: `rar_full = free_count < 2 × LoadPorts` (6 slots) Nacks *or* holds `C_RAR` wakeups whenever fewer than 6 slots are free, even when a single re-issuing load cflow only needs 1 slot.
   * **Improvement**: Since `RAR` uses a **non-prealloc** FreeList with exact combinational `can_allocate(offset)` (`RAR` §3.1 #4), `alloc_and_query` already admits requests up to the exact `free_count`. Only `rar_full` (the `C_RAR` wakeup status) uses `< 2 × LoadPorts`. Lowering the `C_RAR` wake threshold to `free_count < LoadPorts` (3 slots) or `free_count == 0` (since `lrq_reissue` only issues **1 cflow/cycle**!) avoids holding `C_RAR` waiters when 1–5 RAR slots are available.

### 4.2 Hardware Cost (Area, Timing & Power) Improvements

4. **[Area & Timing] Convert `StoreSetCL.state_storeList[VSQSize]` from a 128-Entry CAM to a Direct-Mapped Ring Array (`StoreSetCL` §2)**:
   * **Current Spec**: `state_storeList[VSQSize]` is specified as a 128-entry associative CAM searched by `vsq_id` on `mark_store_addr_ready` (up to 4/cycle), `violation` (1/cycle), `free_store`, `replay_free`, and `squash`.
   * **Improvement**: Because `vsq_id` is a per-thread FIFO ring index where the low `SQIdxW = 7` bits (`0..127`) uniquely index the VSQ slot (`StoreSetCL` §2 Invariant #2: at most one live entry per `vsq_id`), index `state_storeList` **directly by `vsq_id[SQIdxW-1:0]`**! Store only the 2 upper wrap bits `vsq_id[VSQIdW-1:SQIdxW]` as a tag. This eliminates **all 128-entry CAM comparators** in `StoreSetCL` (`mark_store_addr_ready`, `violation`, `free_store`, `replay_free`), turning them into 7-bit direct SRAM/register index reads and turning `squash` into a simple range mask over the 128-bit valid vector.

5. **[Area & Timing] Replace the 64×128 Cflow-to-VSQ Fact Broadcast with Per-VSQ-Entry Incremental Counters (`PSQ` §2 / §3.4 / §3.8)**:
   * **Current Spec**: Evaluating `cflow-resident`, `raw_check_complete`, and `data_ready` per VSQ entry (`0..127`) by universal quantification over the 64 free-list PSQ entries requires matching `ctrl[0..63].vsq_id` against all 128 VSQ entries every cycle.
   * **Improvement**: Alongside `addr_arrived_cnt[(tid, vsq_id)]` (`C-E37`), maintain three small `NsLsElemW`-bit (5-bit) counters per VSQ entry:
     1. `valid_xlate_cnt`: `+1` on `write_addr` hit or §3.9 fresh result; `−1` on `mark_stale`. Then `cflow-resident ⇔ sta_done ∧ (valid_xlate_cnt == psLsElem_latched)`.
     2. `raw_settled_cnt`: `+1` when a cflow's `raw_check_settled` bit sets (or at `write_addr` for `has_exception`/NC). Then `raw_check_complete ⇔ sta_done ∧ (raw_settled_cnt == psLsElem_latched)`.
     3. `data_valid_cnt`: `+1` when a cflow's `dataValid` sets. Then `data_ready` candidate test is `sta_done ∧ (data_valid_cnt == psLsElem_latched)`.
     This replaces an 8,192-comparator cross-array broadcast with **three 5-bit equality comparators per VSQ entry**!

6. **[Area & Hygiene] Consolidate the 5 Per-`(tid, vsq_id)` Metadata Arrays in `PSQ` §2 into `VSQ.entries[i]`**:
   * **Current Spec**: `PSQ` §2 maintains five separate 128-entry per-`(tid, vsq_id)` arrays (`nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt`, `sta_done`), while `VSQ` §2 *also* maintains `VSQ.entries[i].nsLsElem` (which holds the exact same value as `nsLsElem_resv` and `sta_nsLsElem`!).
   * **Improvement**: Merge `nsLsElem` (1 copy instead of 3!), `psLsElem_latched`, `addr_arrived_cnt`, `sta_done`, and `drain_started` into the per-thread `VSQ` entry record (or a single unified per-`vsq_id` status array), saving `2 × 128 × 5 = 1,280` flip-flops per thread and eliminating duplicate admission-edge clear logic.

7. **[Timing] Bound the `VLQ` Dequeue Walk (`VLQ` §3.3) and Use a Bitmask for `LRQ` Vacuous `lq_free_edge` (`LRQ` §3.5)**:
   * Cap `VLQ` §3.3's completion-driven dequeue walk at `CommitWidth = 8` entries/cycle (matching XiangShan) rather than `VLQSize = 120`, and maintain a 120-bit per-thread `uop_live_cflow_cnt[lq_idx]` (or non-zero bitmask) in `LRQ` so `squash_cancel` can emit vacuous `lq_free_edge`s in O(1) without a 120×120 associative scan.

---

## Summary Checklist of Recommended Spec Edits Before Implementation

1. **[Must-Fix / Correctness]** Resolve the `Q-17` vs. `D-1=B` conflict in `VSQ` §3.2 #1b/#3 and `Block` §0 I4 (allow per-uop `set_can_wb` at `rob_head` for non-faulting older sibling uops to prevent the `B-3` deadlock, and either restore the `§20 G-32` clip for straddling faulting uops or trap at `vstart = chunk_idx·(VLEN/SEW)`).
2. **[Must-Fix / Correctness]** Change `eorn`'s admission threshold in `PSQ` §3.0 / `Parent` §3.1 #2 from strict `>` to `free_credits >= IORN - eorn` (with a floor/bypass when the PSQ is empty so a 22-credit bundle at `MinimalLsqV2Config` cannot deadlock), and reset `eorn := IORN` on `sq_empty`.
3. **[Must-Fix / Seam]** Route non-beat destination writes (vacuous completion `§3.2 #1`, fault-first init `§3.4 #1`, and completion `vl_new` tail restore `§3.2 #3`) through `MergeBuffer.vrf_partial_write` (§1.2) with explicit port arbitration.
4. **[Must-Fix / Consistency]** Reconcile `Q-11` prepend link-list order (high line at `link_head`) with `Block` §0/§7, `StoreUnit` §3.3 #1/§3.6 #2, and `TestbenchInjection` §4 #7, and clean up the 5 stale text residues listed in **Part 1.2**.
