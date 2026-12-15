# LSQv2 Architecture & Specification Independent Consolidated Review

- **Date:** 2026-12-15
- **Target Spec Set:** `gem5/src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2*.md` (all 15 files, ~1.0 MB)
- **Independence Declaration:** Conducted strictly and independently from the 15 STE100 LSQv2 specification files alone. No prior review reports and no files under `block_spec_cl/LSQv2*` were read.
- **Files Reviewed (15/15):**
  1. `LSQv2_Block_Spec.md`
  2. `LSQv2_LSQParentCL_SubBlock_Spec.md`
  3. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`
  4. `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`
  5. `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`
  6. `LSQv2_LoadQueueReplay_SubBlock_Spec.md`
  7. `LSQv2_LoadQueueRAR_SubBlock_Spec.md`
  8. `LSQv2_LoadQueueRAW_SubBlock_Spec.md`
  9. `LSQv2_LoadUnit_SubBlock_Spec.md`
  10. `LSQv2_StoreUnit_SubBlock_Spec.md`
  11. `LSQv2_VectorLSQ_SubBlock_Spec.md`
  12. `LSQv2_MergeBuffer_SubBlock_Spec.md`
  13. `LSQv2_StoreSetCL_SubBlock_Spec.md`
  14. `LSQv2_LQSupport_SubBlock_Spec.md`
  15. `LSQv2_TestbenchInjection_Spec.md`

---

## Executive Summary & Verdict

### Overall Verdict: **NO-GO for RTL / CL Implementation Without Remediation**

LSQv2 demonstrates strong high-level architectural ambition: unifying scalar and RVV vector memory execution around bank-aligned `cflow` beats, separating virtual ordering ledgers (`VLQ`/`VSQ`) from physical residency (`LRQ`/`PSQ`), eliminating `UnalignQueue`/`UncacheQueue`/in-LSQ `Sbuffer`, and enforcing deterministic `det=1` CL modeling discipline.

However, a complete cross-file audit of all 15 specifications uncovers **16 functional correctness defects** (including **10 Critical** deadlocks, silent memory-ordering holes, data-corruption paths, hardware wrap bugs, and mathematical ISA contradictions), **12 cross-file specification contradictions**, and **substantial hardware implementation friendliness issues** (excessive combinational folds, an unnecessary $O(N^2)$ age matrix, hidden PRF port explosion, a secondary 128-entry Issue Queue disguised as the NSQ, and severe vector serialization bottlenecks).

### Scorecard

| Dimension | Rating | Summary |
|---|---|---|
| **Consistency** | **Poor (Fail)** | 12 direct cross-file/intra-file contradictions (`psq_cmt_ptr` vs RAW hold, Sbuffer existence, NC SC fault vs monitor, `SEW ≠ EEW` chunk formulas, `C_TM` `retranslate=0`, missing port fields `psLsElem`/`is_last`/`SEW`/`ordered`). |
| **Clarity & Precision** | **Fair (Needs Cleanup)** | STE100 prose is concise and readable, but iterative patching left unexplained tags (`U6`, `U7`, `D1`), skipped numbers (`Block §7–§8`, `I7`, `W30`, `Parent §1.2a #3`, `Parent §3.7 #6`), and defensive strike-history prose. |
| **Self-Containment** | **Fair (Partial)** | Block §0 claims all rules live in this set except 10 dependencies in §9, yet normative behaviors depend on unquoted external specs (`DTLBProbeCL` miss contract, `Commit` sidebands/NC-SC IQ lifetime, `L1DCache §1.17`, `PL2 §3.9`, project dictionary). |
| **Logical Coherence** | **Poor (Fail)** | Several core invariants are mutually incompatible: forward-only `enq_ptr` vs. async `cancel_return`; `state_dealloc_ptr ≤ state_retire_ptr` vs. `commit_stores`-only walk; two-tenant PSQ buffer vs. in-place park reuse; post-commit NC LR vs. `rob_head` orphan release. |
| **Functional Correctness** | **Poor (Fail)** | 10 Critical and 6 High/Medium bugs spanning deadlocks, silent CoRR violations, wrong forwarded/drained bytes, broken `SEW ≠ EEW`, non-power-of-2 wrap corruption, missing LoadUnit non-blocking miss path, and segment `fof` corruption. |
| **Hardware Friendliness** | **Fair-to-Poor** | Strong `VLENB` bank-alignment idea, but burdened by 7 single-cycle 128-entry prefix folds, 128×128 VSQ age matrix, 3× byte-masked VRF + 3× byte-masked Int RF write ports, 128-entry Instruction-holding NSQ, heavy 4-port CAMs, and 1-wide vector serialization. |

### Finding Count Summary

| Severity | Functional Correctness | Spec Consistency & Gaps | Hardware Friendliness |
|---|---|---|---|
| **Critical** | 10 (`FC-1` – `FC-10`) | 6 (`CC-1` – `CC-6`) | 4 (`HW-1` – `HW-4`) |
| **High** | 5 (`FC-11` – `FC-15`) | 4 (`CC-7` – `CC-10`) | 4 (`HW-5` – `HW-8`) |
| **Medium / Low** | 1 (`FC-16`) | 2 (`CC-11` – `CC-12`) + Hygiene | 2 (`HW-9` – `HW-10`) |

---

## 1. Functional Correctness Audit

### Critical Functional Defects

#### FC-1 [CRITICAL — Deadlock]: Forward-Only VSQ/VLQ Recovery + Async `order 8c` Credit/Slot Return Deadlocks PSQ Behind Surviving Pre-STA Stores
- **Locations:** `Block §6.6`, `VSQ §3.2 #1a`, `VSQ §3.3 step 2`, `VLQ §3.3`, `VLQ §3.4 step 2`, `PSQ §3.1`, `PSQ §3.7`, `Parent §3.2 order 2/3/8c`.
- **Defect Mechanism:**
  1. On squash, `VSQ.cancel_after` sets `marked = True` on `[vsq_snap, state_enq_ptr)` and **does not roll back `state_enq_ptr`**. `allocated` stays `True` until `state_dealloc_ptr` advances over the marked entries (`VSQ §3.2 #1a landing (c)`).
  2. `Block §6.6` and `Parent §3.2 order 3 / 8c` dictate that **no credits return at the mark**; cancel credits return **only** on `order 8c` (`VSQ FREE/DEALLOC` → `PSQ.cancel_return`).
  3. **Deadlock Scenario:**
     - Store `S0` (`vsq_id = 0`) dispatches, reserves 2 credits, and waits for its base address (e.g., dependent on a slow L2 load miss) — so `S0` is **pre-STA** (`0` PSQ slots allocated).
     - Branch `B` dispatches younger than `S0`.
     - Speculative stores `S1..S63` dispatch after `B`, reserve remaining credits (`PSQCredits = 80 > PSQSize = 64`), and complete STA, allocating **all 64 PSQ slots**.
     - Branch `B` mispredicts (`vsq_snap = 1`). `VSQ` marks `S1..S63` logically dead; `PSQ.redirect_clean` marks `S1..S63` dead and re-bases `psq_resv_ptr := min(psq_resv_ptr, 1)`.
     - Now `S0`'s base address arrives and `S0` executes STA → calls `PSQ.write_addr`.
     - If `S1..S63`'s PSQ slots return asynchronously only on `VSQ FREE/DEALLOC` (`order 8c`), `psq_free_list` is **empty**. `S0` triggers `replay_search(W=0, psq_resv_ptr=1)` → window `(0, 1]` is **empty** (and `S1..S63` are outside `psq_resv_ptr` with `allocated=False`). `S0` self-replays and waits at the ROB head.
     - `VSQ.state_dealloc_ptr` is stuck at `S0` (`0`), because `S0` cannot retire or drain without a PSQ slot. Thus `state_dealloc_ptr` can **never** reach `S1..S63` to trigger `order 8c` → **irrecoverable deadlock**.
  4. **Severe Secondary Pathology (VLQ & VSQ Pinning):** Even when `psq_free_list` frees independently of `order 8c`, `VLQ` (`valid_count = enq_ptr - deq_ptr`) and `VSQ` never reclaim squashed tail entries behind *any* surviving older load/store. A single 200-cycle L2 load miss followed by branch mispredictions traps up to 100% of `VLQSize` (120) and `VSQSize` (128) entries as dead holes, stalling front-end dispatch completely. Furthermore, pre-STA squashed store credits (`PSQ §3.7` branch (a)) remain trapped until `state_dealloc_ptr` passes the surviving older store, which in SMT triggers Parent §3.6 rule 6's **global park** and stalls the *other* thread's stores too.
- **Required Fix:** Reclaim squashed tail slots and credits immediately (or via an out-of-order async free independent of `state_dealloc_ptr`) on squash; decouple age-key monotonicity from FIFO tail rollback (see OPT-1).

#### FC-2 [CRITICAL — Deadlock / Hard-Raise Contradiction]: VSQ `state_dealloc_ptr ≤ state_retire_ptr` Invariant vs. `commit_stores`-Only `retire_walk`
- **Locations:** `VSQ §3.2 #1a`, `VSQ §3.2 #1b`, `VSQ §3.2 #5`, `VSQ §4.1`, `VSQ §4.2`.
- **Defect Mechanism:**
  1. `VSQ §3.2 #5` asserts as a **hard raise**: `state_dealloc_ptr ≤ state_retire_ptr holds for every class with no exception`.
  2. `VSQ §3.2 #1b` states `retire_walk` (the sole advancer of `state_retire_ptr`) runs only when `commit_stores` fires for a retiring head store instruction, and is bounded to **at most `uopNum_max = 8` entries per call**.
  3. **Scenario A (Full-VSQ Speculative Squash):** Suppose speculative stores fill all 128 VSQ entries (`0..127`) behind a branch (`deq/retire = 0`, `enq = 128`, `vsq_free = 0`). The branch mispredicts and marks all 128 entries dead. Because no store commits, `commit_stores` never fires and `state_retire_ptr` stays at `0`.
     - If `state_dealloc_ptr` advances over the marked entries on landing (c), `state_dealloc_ptr = 128 > state_retire_ptr = 0` → **hard raise**.
     - If `state_dealloc_ptr` waits for `state_retire_ptr`, `vsq_free` remains `0`, so no new store can ever dispatch or commit → **permanent deadlock**.
  4. **Scenario B (>8 Marked Holes Before a Committing Store):** If 20 squashed marked entries sit between `state_retire_ptr` and a committing store `S20`, `retire_walk`'s `≤ uopNum_max = 8` bound cannot skip all 20 marked entries in the commit cycle, dropping `S20`'s commit edge.
- **Required Fix:** Have `state_retire_ptr` autonomously skip cancel-marked holes every cycle (independent of `commit_stores`), and ensure marked-hole skipping is not capped by `uopNum_max = 8` (or roll back `enq_ptr` on squash per OPT-1).

#### FC-3 [CRITICAL — Silent CoRR / Load-Load Ordering Violation]: RAR Misses Same-Cycle Releases and All Releases During Multi-Cycle D-Cache Responses
- **Locations:** `RAR §3.2`, `RAR §3.4`, `RAR §4`, `LoadUnit §3.3 #2–#3`, `LoadUnit §3.4`, `LoadUnit §3.5`.
- **Defect Mechanism:**
  1. **Same-Cycle Release Hole (`C = Q`):** In `RAR §4` intra-pass order, step (2) computes `pending_release` into *next-state* `released` (visible at `N+1`), while step (3) evaluates `alloc_and_query` against **committed** `released` state (**excluding** cycle `N`'s `pending_release`). Suppose younger load `Y` read the OLD value at `N-2` (registered in RAR), external snoop `release(PA)` arrives at cycle `N` (invalidating the line), and older load `O` runs s2 at cycle `N` (`dcache_load_pa_req` accepted at `N`, misses L1, refills NEW data). `O`'s RAR query at cycle `N` reads `Y.released == False`, returns `violation = False`, and `O` completes with NEW data while `Y` kept OLD data → **silent RVWMO CoRR violation**.
  2. **Multi-Cycle Response Hole (L1 Miss / `respond_after`):** `LoadUnit §3.5` parks (and re-queries RAR) **only** when `dcache_load_pa_req` is *not accepted*. Once `O`'s PA read is accepted at cycle `N` (e.g., an L1 miss taking 10 cycles to refill, or TB `respond_after(delay=5)`), `O` never re-queries RAR. Any `release(PA)` arriving at `N`, `N+1`, …, `N+9` before `O`'s refill data returns is **completely missed** by `O`'s cycle-`N` RAR query, letting `O` read NEW data while younger `Y` already read OLD data → **silent CoRR violation**.
  3. **Broken `Q = N` Closure Claim:** `RAR §4`'s non-parked closure ("both reads issue at s2 in cycle N and read the same cycle-N L1D view") fails whenever `Y` hits L1 at `N` (OLD value) while `O` is accepted into an L1 miss at `N` and refills NEW value at `N+k`.
- **Required Fix:** (a) Bypass `pending_release` into step (3) `alloc_and_query` so `C = Q` is never missed; (b) for any load whose `LoadDCacheResp` returns after a multi-cycle miss/refill (not an L1 hit on the cycle-`N` snapshot), perform a RAR violation re-check at data-return / refill time (or track in-flight miss loads against `release`).

#### FC-4 [CRITICAL — Data Corruption & Unspecified Routing]: PSQ Two-Tenant `data`/`elem_set` Buffer Breaks on Multi-Cflow `data_only` Park Reuse
- **Locations:** `PSQ §2 (data row)`, `PSQ §3.1`, `PSQ §3.2`, `StoreUnit §3.1a`, `StoreUnit §3.3 #1`, `StoreUnit §3.5 #2`.
- **Defect Mechanism:**
  1. When STD arrives before STA for a multi-cflow store (vector store with `psLsElem > 1` or cross-line scalar store with `psLsElem = 2`), StoreUnit writes the entire raw `vs_value[VLEN]` into one `data_only` PSQ slot `P` (`form=park`).
  2. `PSQ §2` specifies: *"a park-reused entry already holds parked data (`dataValid` on reuse). `write_addr` writes no element set into it (§3.1)... Vector reuse order: the first unallocated cflow reuses the park in place with no element-set write. Parked bytes route out after `write_addr` writes the other entries' element sets."*
  3. **Three Fatal Failures:**
     - **Bank Misalignment:** Raw `vs_value[VLEN]` is in VRF byte order, whereas a PSQ cflow entry's `data` buffer must have buffer byte `n` hard-aligned to dcache bank `n` (`n = (addr mod 64) mod VLENB`, `Block §0`). Setting `dataValid = True` on reuse in place leaves raw un-permuted VRF bytes in `P.data`!
     - **Corrupt Forwarding & Premature Destruction:** Because `write_addr` executes over `psLsElem` cycles (`FlowIssueRate = 1`), during cycles `1 .. psLsElem - 1`, `P` has `addrValid = True` and `dataValid = True` while still holding un-routed `vs_value` for sibling cflows `1 .. psLsElem - 1`. Any younger load forwarding from `P` reads **corrupt un-aligned bytes**. Worse, if `canWB` is granted (or head-granted), `P` can **drain** and pop before cflows `1 .. psLsElem - 1` finish `write_addr`, permanently destroying their store data!
     - **Missing Router & Missing `elem_set`:** `StoreUnit` VStd has no mechanism to wait and re-route from `P` (nor does `PSQ §3.2` define any PSQ-internal crossbar router), and `write_addr` explicitly skipped writing cflow 0's `elem_set` into `P`, so cflow 0's own byte-to-bank permutation cannot even be performed in place!
- **Required Fix:** Do **not** reuse a `data_only` PSQ slot in place as a live cflow entry, and decouple early-STD storage from PSQ cflow slots (see OPT-4).

#### FC-5 [CRITICAL — Mathematical / RVV ISA Bug & Missing `SEW` Wiring]: `SEW ≠ EEW` Chunk Indexing Contradiction and Missing `SEW` Across Three Blocks
- **Locations:** `Block §2.1 (uopNum)`, `Block §3.5(a)`, `VectorLSQ §2`, `VectorLSQ §3.4`, `LoadUnit §1.1`, `LoadUnit §3.1a #1`, `StoreUnit §1.1`, `StoreUnit §2`, `StoreUnit §3.1a`, `VSQ §1.1`, `VSQ §2`, `VSQ §3.2 #3`, `MergeBuffer §2`.
- **Defect Mechanism:**
  1. **Direct Mathematical Contradiction Within the Spec Set:**
     - `VectorLSQ §3.4` computes flow `e`'s memory address using **`chunk_idx · (VLEN / EEW) + e`**.
     - `LoadUnit §3.1a #1`, `StoreUnit §3.1a`, `MergeBuffer §2`, and `VSQ §3.2 #3` compute the uop's participation window, mask slice, and trap `vstart` using **`chunk_idx · (VLEN / SEW)`**.
     - Whenever `SEW ≠ EEW` (e.g., `vle8.v` with `SEW=32`, or `vle32.v` with `SEW=8`), `VLEN / EEW ≠ VLEN / SEW`. For `VLEN=128, SEW=8, EEW=32, LMUL=1` (`EMUL=4`, `VLMAX=16`), `uop 0` (`chunk_idx=0`) gets participation window `[0, 16)` (trying to pack 16 × 32-bit = 64 B into one 16 B register!), while `uop 1..3` (`chunk_idx=1..3`) get `[16, 32)`, `[32, 48)`, `[48, 64)` — all `≥ VLMAX = 16`, completing vacuously empty!
  2. **RVV 1.0 `EMUL` / `uopNum` Defect:** `Block §2.1` defines non-segment `uopNum = max(1, LMUL·EEW/SEW, LMUL)`. For `vle8.v` with `SEW=32, LMUL=4` (`EMUL=1`), RVV 1.0 writes **1** register (`vd`, 16 × 8-bit elements), NOT 4 registers (`vd..vd+3`). `Block §2.1` splits it into `4` uops targeting `vd..vd+3`, clobbering `vd+1..vd+3`! Conversely, `VectorLSQ §3.4`'s "`SEW ≠ EEW` composition" (`⌊e·EEW/SEW⌋`) treats RVV `vle<eew>` as a widening/narrowing packing op (which does not exist in RVV 1.0, where data element width in memory and register is `EEW` for unit-stride/strided and `SEW` for indexed).
  3. **Triple Missing `SEW` Field:** Even under the spec's own formulas, **`SEW` is completely absent** from:
     - `execute_vec_load` (`Block §3.5(a)`, `LoadUnit §1.1`) — yet `LoadUnit §3.1a #1` computes `chunk_idx·(VLEN/SEW)`!
     - `execute_vec_store` (`Block §3.5(a)`, `StoreUnit §1.1`) — yet `StoreUnit §3.1a` computes `chunk_idx·(VLEN/SEW)` and `StoreUnit §2` (`fault_latch`) computes `⌊e·EEW/SEW⌋`!
     - `VSQ.enq_alloc` and `VSQ §2` — yet `VSQ §3.2 #3` computes trap `vstart = chunk_idx·(VLEN/SEW)`!
- **Required Fix:** Align all vector memory modes to RVV 1.0: for unit-stride/strided/segment (`vle<eew>`/`vse<eew>`), data element width is `EEW`, per-register count is `VLEN/EEW`, `uopNum = (nf+1)·max(1, EMUL)`, and chunk range / trap `vstart` use `chunk_idx·(VLEN/EEW)`. For indexed (`vluxei<idx_eew>`/`vsuxei<idx_eew>`), data element width is `SEW`, `eew` on the port equals `SEW`, `uopNum = (nf+1)·max(1, LMUL)`, and `idx_eew` is the index width — making `VLEN/EEW` universally exact for every mode! Pass `eew` (or `sew` if custom widening is genuinely intended) into `VSQ.enq_alloc` so `VSQ §3.2 #3` can actually compute trap `vstart`.

#### FC-6 [CRITICAL — Hardware Wrap-Around Corruption]: Non-Power-of-Two Circular Queues Indexed by Modulo-`2^m` Counters Corrupt State on Wrap
- **Locations:** `Block §2 (LQIdW)`, `VLQ §1`, `VLQ §2`, `VLQ §3.3`, `LQSupport §1.1 (Wrap discipline)`, `LQSupport §3.5 (Drain update formulas)`.
- **Defect Mechanism:**
  1. `VLQ` (`VLQSize = 120` parity, `24` minimal; `60` / `12` at `N=2`) and `LQSupport` FreeLists (`LRQ=120/24`, `RAR=96/24`, `RAW=56/12`) have **non-power-of-two** depths.
  2. Both `VLQ §1–§2` and `LQSupport §1.1 / §3.5` specify hardware pointers as `(IdxW(size) + 2)`-bit binary counters (modulo $2^m$) with array indexing `ptr mod size`.
  3. **Wrap Corruption:** Because $2^m$ is **not divisible** by `size` when `size` has odd prime factors (`3`, `5`, `7`):
     - `VLQ` / `LRQ` (`size = 120`, $m = 9$, $2^m = 512$): $511 \bmod 120 = 31$, next tick wraps to $0 \bmod 120 = 0$ — jumping over slots `32..119` and **colliding with live slot `0`** (e.g., occupied by `ptr = 480`)!
     - `RAW` (`size = 56`, $m = 8$, $2^m = 256$): $255 \bmod 56 = 31 \to 0 \bmod 56 = 0$, colliding with live slot `0`!
     - `RAR` (`size = 96`, $m = 9$, $2^m = 512$): $511 \bmod 96 = 31 \to 0 \bmod 96 = 0$!
  4. This bug is masked in Python CL only because Python `int` is unbounded, and will cause guaranteed silent corruption in RTL on every $2^m$-th allocation.
- **Required Fix:** Make all ring/FreeList capacities powers of two (`VLQ=128/32`, `LRQ=128/32`, `RAR=64 or 128`, `RAW=64/16`), OR maintain explicit `(wrap_bit, slot_idx ∈ [0, size))` hardware counters that wrap `slot_idx` at `size - 1 → 0` (note: non-power-of-2 wrap counters cannot use `Block §0`'s binary `MSB((a - b) mod 2^m)` rule!). Making capacities powers of two fixes everything cleanly.

#### FC-7 [CRITICAL — Deadlock]: Post-Commit `NC LR` Orphan Release (`excl_in_flight`) Checks Impossible `rob_idx == rob_head`
- **Locations:** `LoadUnit §3.2 #6`, `LoadUnit §3.3 #1`, `LRQ §3.3`, `Parent §2 (excl_in_flight)`, `Parent §3.3`.
- **Defect Mechanism:**
  1. `NC LR` #1 commits, issues `excl = 1`, completes with `exok = 1`, sets `read_response_landed = True`, and leaves `excl_in_flight[tid] = True`. The program branches around `SC` (no matching `NC SC`).
  2. `NC LR` #2 executes: at s1 it diverts to LRQ (`LoadUnit §3.2 #6`). `Parent §3.3`'s commit walk **retires `NC LR` #2 from the ROB** and sets `entries[i].committed = True`, advancing `rob_head` **past** `NC LR` #2.
  3. Only *after* `committed = True` does LRQ re-issue `NC LR` #2 into `LoadUnit` s2 (`LRQ §3.3`).
  4. At s2 (`LoadUnit §3.3 #1`), `NC LR` #2 sees `excl_in_flight[tid] == True` and **stalls in `s2_l`** (blocking `s1→s2`). Its only escape is the orphan release: *"clear `excl_in_flight[tid]` when **the held LR sits at `rob_head`**, the prior response landed, and `is_not_before(drain, uop.sq_snap)` holds."*
  5. Because `NC LR` #2 **already retired from the ROB**, it will **never** equal `rob_head` → **`excl_in_flight` never clears, `NC LR` #2 never completes, its pipeline instance freezes permanently → total hart deadlock**.
- **Required Fix:** Remove the `uop.rob_idx == rob_head` condition from the post-commit orphan release. Because `NC LR` #2 is already post-commit, `read_response_landed ∧ is_not_before(drain, uop.sq_snap)` already guarantees that every older instruction (including any older `NC SC`) has committed and drained.

#### FC-8 [CRITICAL — Deadlock & Corrupted Fault Semantics]: Inverted `StoreUnit §3.2 #4` Fault Rule and `psq_cmt_ptr` Blocking Faulting Stores at ROB Head
- **Locations:** `StoreUnit §3.2 #4`, `Parent §3.4 (psq_cmt_ptr)`, `PSQ §3.8`, `VSQ §3.2 #1b`.
- **Defect Mechanism:**
  1. **Inverted Fault Rule (`StoreUnit §3.2 #4`):** States: *"If the faulting cflow's element mask is non-empty, its slot carries `has_exception:0` and `nack:0` and counts as a Hit landing for #1c... In the degenerate empty-mask case (TLB fault or NC/MMIO atomic), issue `write_addr(has_exception=True)` and never fire `mark_store_addr_ready`."*
     - Every active cflow by definition has a **non-empty** element mask (masked-off elements form no cflows). Setting `has_exception:0, nack:0` on a faulting cflow writes an invalid/garbage `line_paddr` with `addrValid = True`!
     - Two sentences later, §3.2 #4 says *"Fire no RAW or LFST call"* — directly contradicting *"counts as a Hit landing for #1c [`mark_store_addr_ready`]"* AND leaving `has_exception == False` with `raw_check_settled == False` forever!
  2. **Trap Deadlock Under Literal `psq_cmt_ptr` Gate:** `Parent §3.4` mandates *"ROB commit is gated past `psq_cmt_ptr`. The gate is literal. The gate is all-commit."* If a faulting vector store (e.g., `uop 1` faults while `uop 2..3` are pre-STA in NSQ, or `uop 1` stops mid-run) or a faulting cross-line scalar store reaches the ROB head, `psq_cmt_ptr` holds on pre-STA / partial-run / check-pending (with `has_exception:0` above!). The spec provides no exception allowing ROB-head trap delivery to bypass the `psq_cmt_ptr` commit gate → **ROB head deadlocks before taking the trap**.
- **Required Fix:** (a) Every faulting cflow (translation fault, alignment fault, NC/MMIO AMO fault) must unconditionally issue `write_addr(has_exception=True)` and never fire `mark_store_addr_ready` or RAW; (b) explicitly exempt ROB-head exception/trap delivery (when a head instruction has a recorded fault on an executed uop) from the `psq_cmt_ptr` commit gate.

#### FC-9 [CRITICAL — Missing Pipeline Architecture]: LoadUnit s3 Has No Handling for Multi-Cycle `LoadDCacheResp` After s2 PA-Read Acceptance
- **Locations:** `LoadUnit §1.0`, `LoadUnit §2`, `LoadUnit §3.4 rows 5 & 6`, `LoadUnit §3.5`, `TestbenchInjection §4 #9 (respond_after)`.
- **Defect Mechanism:**
  1. `LoadUnit §3.4` row 5 (`Park`) triggers **only** when *"PA read not yet accepted by D-Cache"* (`LoadUnit §3.5`: *"The park waits on request acceptance only"*).
  2. `LoadUnit §3.4` row 6 (`Complete`) triggers **only** when *"Data available (matched `LoadDCacheResp` or forward hit)"*.
  3. Suppose a cacheable load's `dcache_load_pa_req` is **accepted** at s2 (cycle `N`), and its `LoadDCacheResp` returns at cycle `N+5` (e.g., L1 miss / L2 hit, or TB `respond_after(delay=5)`). At cycle `N+1` (s3), the pass matches **no row** of §3.4's decision table!
  4. `LoadUnit §2` defines **no miss-response / MSHR-return landing path** outside `s3_l`, yet `LoadUnit §1.2` says `LoadDCacheResp` matches `pass.lrq_entry_id` at s3. Holding `s3_l` until `N+5` would contradict §3.5 and completely freeze all 3 `LoadPorts` on 3 L2 misses; leaving `s3_l` leaves nobody to consume `LoadDCacheResp` at `N+5` or fire `lsq_execute_resp` / `mark_committed` / `amo_old_value` / `set_reservation` / MergeBuffer beats!
- **Required Fix:** Define a non-blocking `LoadDCacheResp` completion/writeback path keyed by `cflow_hint = lrq_idx` (reading the needed completion metadata directly from the held `LRQ` entry when `LoadDCacheResp` arrives, without occupying `s3_l`), and specify its arbitration with s3 forward-hit completions and RAR re-check (per FC-3).

#### FC-10 [CRITICAL — Broken TLB-Miss Replay]: `C_TM` Re-Issues With `retranslate = 0` Yet Has No `line_paddr` or `memory_type`
- **Locations:** `LoadUnit §1.1 (lrq_reissue)`, `LoadUnit §1.2 (translate_req)`, `LoadUnit §3.2 #1, #4, #7`, `LRQ §3.1`, `LRQ §3.2`, `LRQ §3.3`.
- **Defect Mechanism:**
  1. On a DTLB miss at s1 (`LoadUnit §3.2 #4`), `write_resolved_addr` is **not** called, so `LRQ.entries[i].resolved_addr.line_paddr` and `memory_type` remain **unwritten**.
  2. Later, when the page walk returns `translate_result(tlb_hint = lrq_idx)`, LRQ wakes the `C_TM` entry (`blocking = False`). No LoadUnit pass exists in `s1_l` to capture `paddr`/`memory_type` into `write_resolved_addr` (nor to catch a PTW fault!).
  3. `LRQ §3.3` then re-issues the `C_TM` entry in the **normal** class with **`retranslate = 0`**.
  4. `LoadUnit §1.1` states: *"When `retranslate = 1`, issues `translate_req` from stored `vaddr` (§3.10). **When `retranslate = 0`, reuses resolved address directly.**"* (Directly contradicting `LoadUnit §1.2` which lists `replay re-issue` as a `translate_req` fire!). Reusing an unwritten `resolved_addr` feeds garbage PA and `memory_type` into s2. Even if `C_TM` re-translated, a PTW fault on the original `translate_result` would have been silently dropped!
- **Required Fix:** Either (a) set `retranslate = 1` on `C_TM` re-issues (and ensure DTLB caches/re-serves the walk result or fault on re-lookup), or (b) have LRQ/LoadUnit capture `translate_result(paddr, fault, memory_type)` directly into the `C_TM` LRQ entry on walk completion, and reconcile `LoadUnit §1.1` vs `§1.2`.

---

### High & Medium Functional Defects

#### FC-11 [HIGH — Segment `fof` Data Corruption & Missing `vl_new` Finality State]: MergeBuffer Releases Clean Slots Before Sibling Faults and Lacks Sibling-Resolution Tracking
- **Locations:** `MergeBuffer §2 (instr_fault_state)`, `MergeBuffer §3.2 #3`, `MergeBuffer §3.4 #1, #3, #6a`, `VectorLSQ §3.1 #1`.
- **Defect Mechanism:**
  1. **Already-Completed Sibling Re-Init Impossible (`§3.4 #1`):** `MergeBuffer §3.4 #1` requires fault-time re-initialization to write policy values into **each sibling uop's destination**, explicitly stating *"A sibling that already completed is covered the same way."* Yet `MergeBuffer §3.2 #3` frees a clean sibling's slot (discarding `dest_vec_reg` and `old_vd`) immediately at its final write grant.
  2. **Segment `fof` + `vta = 0` Corruption:** For `vlseg<nf>e<eew>ff.v` (`nf ≥ 1`, allowed by `VectorLSQ §3.1 #1`), sibling uops `field 0` and `field 1` share `chunk_idx = 0`. If `field 0` completes cleanly and frees its slot, and `field 1` later faults at `fault_elem = 3 > e_first`, `field 0`'s destination register contains committed elements `0..2` **and** live-overwritten truncated elements `3..7`. Commit cannot roll back `field 0`'s rename (it holds live `0..2`), and MergeBuffer already discarded `field 0`'s `dest_vec_reg` and `old_vd` → **unrecoverable architectural corruption**.
  3. **Missing State for `§3.4 #6a` Finality Gate:** `MergeBuffer §3.4 #6a` holds the `vl_new` carrier in `complete_pending` *"until every sibling has resolved: completed, fault-latched, or squashed."* Yet `instr_fault_state` (`MergeBuffer §2`: `valid`, `tid`, `rob_idx`, `ctx_arrived`, `e_first`, `vl_new`) stores **neither `uopNum` nor a `siblings_resolved` bitmap** — making the gate unimplementable.
- **Required Fix:** For `fof` instructions (`fof == 1`), either retain sibling slots (or `dest_vec_reg`/`old_vd` for `vta = 0` segment `fof`) until `fof` fault-resolution settles, and add `uop_count` / `resolved_mask[8]` to `instr_fault_state` to implement §3.4 #6a.

#### FC-12 [HIGH — Illegal Squash of Committed Instruction]: LRQ §3.9 Squash-Breaker Can Select an Already-Committed IO/Device Load
- **Locations:** `LRQ §3.3`, `LRQ §3.9`, `Parent §3.3`, `Parent §3.5`.
- **Defect Mechanism:** An IO/device load retires from the ROB at s1 diversion (`entries[i].committed = True`), advancing `rob_head` past it, and then waits in LRQ for `is_not_before(drain, uop.sq_snap)`. `LRQ §3.9` Class 1/2 skips only `uop.rob_idx == rob_head` and **fails to check `¬entries[i].committed`**. Because the committed IO/device load's `rob_idx != rob_head`, LRQ §3.9 can select it as a breaker victim and emit `violation_signal(kind=breaker, include_inst=True)` against an already-committed `rob_idx`!
- **Required Fix:** Add `¬entries[i].committed` to both Class 1 and Class 2 victim predicates in `LRQ §3.9`.

#### FC-13 [HIGH — Permanent Credit Leak]: PSQ Replay-Free Leaks Credits on Mid-Run Streaming Victims
- **Locations:** `PSQ §1.1`, `PSQ §3.0`, `PSQ §3.1 (Victim selection & Replay-free)`, `PSQ §3.7`.
- **Defect Mechanism:** `PSQ §3.1` explicitly allows partial runs as replay-search victims (*"Partial runs and chains with unarrived holes are eligible"*) and computes the victim's credit residual *"from `psLsElem_latched` and the entries freed."* However, for a **streaming** vector store (`STRIDED`, `INDEXED`, `SEGMENT*`), `psLsElem_latched` is written only on the **last** (`is_last`) `write_addr` call (`PSQ §1.1`, `§3.0`). A streaming victim chosen mid-run has `psLsElem_latched == 0` — causing replay-free to under-return (or compute a negative residual) and permanently leak `nsLsElem_resv` credits!
- **Required Fix:** Mirror `PSQ §3.7`'s branch key (`sta_nsLsElem` written vs. unwritten) in `PSQ §3.1` replay-free: if the STA release has not yet fired, return `nsLsElem_resv` total; if it has fired, return `psLsElem_latched` total.

#### FC-14 [HIGH — Spurious Hard Raise]: VLQ Retire-Ordering Assertion Fails Behind Any Held Older Entry
- **Locations:** `VLQ §3.3`, `VLQ §3.5 #2`.
- **Defect Mechanism:** `VLQ §3.5 #2` hard-raises unless every retiring position in `(old watermark, retire_pos]` satisfies `retire_pos < deq_ptr_after_this_pass` or *that position itself* is one of four exemptions (fault, `amo_hold`, cancel-hole, commit-gated). Because `state_deq_ptr` is an in-order prefix pointer, if an **older** entry `pos = 5` is legitimately held by `amo_hold`, a commit-gated IO/device load, or a cancel-marked echo hole, `state_deq_ptr` stops at `5`. When a **younger** ordinary cacheable load `pos = 6` completes and retires, `pos = 6` is non-exempt and fails `6 < 5` → **spurious hard raise on legal execution**.
- **Required Fix:** Change the assertion from `retire_pos < deq_ptr_after_this_pass` to per-entry `entries[pos].committed ∨ ¬entries[pos].allocated ∨ exempt(pos)` (checking the retiring entry itself rather than `deq_ptr` advancement past unrelated older holds).

#### FC-15 [HIGH — Echo-Hold Race]: Same-Cycle `generation_alloc` vs. `tlb_echo_issued` Leaves a 1-Cycle Unprotected Kill/TLBI Window
- **Locations:** `LoadUnit §1.0 (s0/s0b)`, `LoadUnit §3.1 #2`, `LRQ §4 (steps 0, 1, 3a, 5)`.
- **Defect Mechanism:** LoadUnit s0/s0b calls `generation_alloc` (combinational return of `lrq_idx`), issues `translate_req(tlb_hint = lrq_idx)`, and fires `tlb_echo_issued(lrq_idx)` in the same cycle `N`. In `LRQ §4`, step (0) processes `tlb_echo_issued` **before** step (5) processes `generation_alloc`. If `tlb_echo_issued` buffers to cycle `N+1` step (0), then during cycle `N` `entries[lrq_idx]` is born with `tlb_echo_pending = False` while `translate_req` is already in flight. A `squash_cancel` or `tlbi_inv` landing before `tlb_echo_issued` applies sees `tlb_echo_pending = False`, either freeing `lrq_idx` early (aliasing the returning `translate_result`) or failing to set `req_condemned`.
- **Required Fix:** Set `tlb_echo_pending = True` directly at `generation_alloc` for every cflow that issues `translate_req` in its birth cycle (or carry a `tlb_issued` bit on `generation_alloc` itself).

#### FC-16 [MEDIUM — Device Store Asymmetry & Reverse Byte-Order Drain]: Line-Crossing Scalar Device Stores Split and Drain High-Line First
- **Locations:** `Block §0 (Cross-line scalar store)`, `LoadUnit §3.1 #1(c)`, `LoadUnit §3.2 #7`, `PSQ §3.1`, `StoreUnit §3.6 #2`.
- **Defect Mechanism:** Line-crossing NC/device scalar **loads** stay one cflow within a page and fault at s1 if page-crossing device (`LoadUnit §3.2 #7`). Line-crossing scalar **stores** have no NC/device exception: they unconditionally split into two cflows, prepend high line ahead of low line (`PSQ §3.1`), and drain **high line first, low line second** (`PSQ §3.5`), reversing MMIO write order and failing to fault on page-crossing device stores.
- **Required Fix:** Match LoadUnit's rule for NC/device stores (keep within-page NC/device stores single-beat, fault page-crossing device stores at s1) and drain cross-line stores low-line-first (append or store a 1-bit tail pointer).

---

## 2. Specification Consistency, Clarity, Self-Containment & Logical Coherence Audit

### Cross-File & Intra-File Contradictions

| ID | Severity | Conflicting Specs | Contradiction Details |
|---|---|---|---|
| **CC-1** | **Critical** | `VSQ §2` & `Block §0` vs. `PSQ §3.8` & `Parent §3.4` | **`psq_cmt_ptr` check-pending hold:** `VSQ §2` explicitly states *"Unlike `retire_ready`, `psq_cmt_ptr` does not wait on RAW check completion."* `Block §0` (`Reservation pointers`) also omits check-pending. Conversely, `PSQ §3.8` and `Parent §3.4` explicitly state check-pending **is** the 5th class holding `psq_cmt_ptr` (*"A store does not commit until its RAW check settles"*). |
| **CC-2** | **Critical** | `Block §0 I10`, `§1`, `§3.7` vs. `Parent §3.4`, `PSQ §0/§3.5`, `VSQ §5`, `TB §4 #9/#11` | **Sbuffer existence & ownership:** `Block §0 I10`, `§1`, and `§3.7` state Sbuffer is future work in PL2 ("not built here"). `Parent §3.4`, `PSQ §3.5`, `VSQ §5`, and `Block §9 (8)` specify an L1D-owned Sbuffer (`L1DCache §1.17`) wired into `bc_iew_has_stores_to_wb` via `sbuf_empty` with Sbuffer-absorb response timing. `TestbenchInjection §4 #9` states *"This configuration has no Sbuffer"* (tying `sbuf_empty = 1`), yet `#11` requires the responder to model an Sbuffer with absorb completion and withholding! |
| **CC-3** | **Critical** | `StoreUnit §3.2 #4` vs. `Block §5.3`, `StoreUnit §3.4 #2`, `PSQ §3.5`, `Parent §3.8` | **NC/MMIO SC disposition:** `Block §5.3`, `StoreUnit §3.4 #2`, `PSQ §3.5`, and `Parent §3.8` send NC SC down the monitor drain path (`excl = 1`, resolved via `nc_sc_verdict`). `StoreUnit §3.2 #4` directly contradicts this: *"Non-LR NC/MMIO atomics **and SCs** complete the SQ half with `write_addr(has_exception=True)`."* |
| **CC-4** | **Critical** | `PSQ §1.1` / `StoreUnit §1.2` vs. `PSQ §3.0–§3.1` & `TB §4 #4` | **Missing `write_addr` payload fields:** `PSQ §1.1`, `§3.0`, `§3.1` and `StoreUnit §3.2 #1a` require `write_addr` to release `nsLsElem − psLsElem`, latch `psLsElem_latched`, and detect the marked `is_last` call for streaming stores — yet **neither `psLsElem` nor `is_last` (nor batched/streaming flag)** exists in the `write_addr` signature! Additionally, `TestbenchInjection §4 #4` omits `priv` from the `write_addr` slot tuple (11 fields vs. PSQ §1.1's 12). |
| **CC-5** | **Critical** | `PSQ §3.5` / `StoreUnit §3.1a` vs. `VSQ §2` & `PSQ §1.1/§2` | **Missing `ordered` bit in PSQ/VSQ:** `PSQ §3.5` requires ordered vector uops to drain strictly in link order at ≤ 1 beat/cycle without passing blocked nodes. However, **`ordered` is never carried on `write_addr` and is not stored in `PSQ §2` or `VSQ §2`** — PSQ cannot distinguish ordered from unordered uops. |
| **CC-6** | **Critical** | `PSQ §2 (allocated)` vs. `PSQ §3.7 (Redirect clean)` | **Broken `allocated` / `psq_free_list` invariant:** `PSQ §2` states *"Free list holds exactly the unallocated ids."* Yet `PSQ §3.7` clears `allocated` immediately at the `redirect_clean` mark while delaying slot return to `psq_free_list` asynchronously — breaking the invariant throughout the async-free window. |
| **CC-7** | **High** | `StoreSetCL §2`, `§3.1 #4` vs. `StoreSetCL §3.5` | **`state_strictCounter` increment rule:** `StoreSetCL §2`, `Block §2.2`, and `§3.1 #4` prose state `state_strictCounter` increments per `alloc_store` effect *on hit and miss alike*, whereas `§3.1 #4` indents the increment under *"On hit:"* and `§3.5` explicitly says *"per `alloc_store` **hit** effect."* |
| **CC-8** | **High** | `LoadUnit §1.0`, `§3.2 #1` vs. `StoreUnit §1.0`, `§3.2 #3` | **DTLB miss transport mismatch:** `LoadUnit` receives a **2-way** `translate_result` (hit/fault) plus a separate `DTLBProbeCL §3.1 miss(tlb_hint_id)` signal; `StoreUnit` receives a **3-way** `translate_result` (hit/miss/fault). Both connect to the exact same `translate_result` fan-out (`Parent §1.2a #8`). |
| **CC-9** | **High** | `TestbenchInjection §4 #10` vs. `Block §0 I17`, `LRQ §3.2` | **Frontier consumer contradiction:** `TestbenchInjection §4 #10` claims *"The `st_addr_ready` sampler covers the LRQ `C_MA` gate, **`C_ST` / `C_SMF` / AMO-DRAIN**..."* — directly violating `Block §0 I17`, which restricts `st_addr_ready` to `C_MA` alone (`C_ST`/AMO-DRAIN use `drain`; `C_SMF` uses `drain ∨ visibility`). |
| **CC-10** | **High** | `Block §0 I5` vs. `StoreUnit §1.1/§1.2`, `VLQ §1.1`, `VSQ §1.1`, `Parent §1.2b W20/W24` | **Port-rate & I5 (`≤ 1 call/interface/cycle`) violations:** (a) `write_data` is capped at `3`/cycle (`storeDataPorts + VStoreDataPorts`), yet cross-line scalar STD (`2`) + VStd (`1`) + AMO/SC resolution (`1`) = **`4`/cycle** with no arbiter; (b) `set_reservation` and `amo_old_value` are `1 call/cycle` scalar ports, yet `LoadPorts = 3` allows 2+ LRs (or 2 SMT AMOs) to complete in 1 cycle; (c) `VLQ.dst_initialised_set` is `1 call/cycle`, yet `LoadPorts = 3` vector cflows can first-arrive for 3 slots in 1 cycle; (d) `VSQ.retire_walk` (`≤ commitWidth`/cycle) and `clear_resp_pending` (`1 call per last response`) violate I5 if `commitWidth > 1` or responses burst; (e) `uop_drained(tid, vec[vsq_id] ≤ MaxThreads)` has a single outer `tid` despite carrying multi-thread entries (and `StoreSetCL §0/§1.1` writes it as scalar `(tid, vsq_id)`). |
| **CC-11** | **Medium** | `LRQ §1.1/§3.3`, `Parent §2`, `MergeBuffer §2`, `LoadUnit §1.3` | **Missing ports, state fields, and arbitration rules:** (a) `LRQ` defines `head_beat_data`/`head_beat_landed` (page-crossing NC) with **no CalleeIfcCL port or W-row** to write them, **no `¬stale`/`cause≠C_KILLED`/`¬ready_gated` guards** on the continuation predicate, and **no priority placement** in §3.3 per-bank arbitration; (b) `Parent §2` omits `force_virt` from `state_pending_lq` (read by `W18b` / `LoadUnit §3.1 #2`) and omits the holding buffer for `store_vsq_id` when 2 threads owe StoreSet training in 1 cycle (`Parent §3.5 #4`); (c) `MergeBuffer §2` omits `dest_alias_old` from `state_completion_q` bit totals; (d) `LoadUnit §1.3` omits any read of `MergeBuffer.vl_eff` used in `§3.1a #1`. |
| **CC-12** | **Medium** | `PSQ §1.3` vs. `PSQ §3.9` & `PSQ §4` | **PSQ intra-file omissions:** `PSQ §1.3` omits `force_virt` from the `translate_req` re-issue tuple (included in `PSQ §3.9` and `Block §3.1`); `PSQ §4` intra-pass order (steps 1–10) never lists where fresh `translate_result` landings write `line_paddr`/`addrValid` and clear `no_valid_translation`. |

### Clarity, Hygiene & STE100 Quality Observations

- **Strengths:** The STE100 conversion achieved clear active-voice prose, disciplined per-block structure (`§0`–`§5`), explicit reset dominance (`Block §0`), clear-at-admission doctrine (`I20`), and explicit `det=1` intra-pass orderings.
- **Structural & Numbering Gaps:**
  - `LSQv2_Block_Spec.md` skips **`§7` and `§8`** entirely (jumping from `§6` to `§9`) and skips **`I7`** in `§0`.
  - `Parent §1.2a` skips **Row 3**; `Parent §1.2b` skips **`W30`** (and places `W4a`/`W4b` out of order after `W20`); `Parent §3.7` skips **Item 6**.
- **Opaque Historical Patch Tags & Defensive Prose:** Unexplained review/ruling identifiers leak into normative text: **`U6`** (`StoreUnit §3.1a`), **`U7`** (`PSQ §3.4`), **`D1`** (`StoreSetCL §3.4 #5, §4`), and *"in the source form"* (`PSQ §2`). Multiple paragraphs repeat historical prohibitions (e.g., *"the older head spellings do not stand"*, *"a reader must not re-add..."*, *"no UnalignQueue exists"* repeated >15 times across files), bloating the spec to ~1 MB and creating drift when a later patch updates one copy but misses another (as in `CC-1`, `CC-2`, `CC-3`, `CC-9`).
- **I8 (Red Tests First) Status:** `Block §0 I8` commendably discloses that only `test_w0_frozen_ports.py` and `test_wrow_census.py` exist on disk today, so the per-sub-block `§6` test obligations are currently unmet pre-implementation requirements.

### Self-Containment Assessment

`Block §0` asserts that every rule required to implement LSQv2 lives in the 15-file set except the 10 external dependencies in `Block §9`. In practice, full implementation requires external definitions not reproduced locally:
1. **Project Dictionary:** Cited on line 3 of every file, absent from the LSQv2 spec set.
2. **DTLBProbeCL / MMU Contract:** Exact `miss(tlb_hint_id)` vs. `translate_result` wire protocol (`CC-8`), `VAProbeReq` timing, and `tlb_walk_done` derivation.
3. **Commit / ROB Contract:** Exact extended `ROBIdxW + 2` encoding, `squash_vsq_snap` / `squash_lq_snap` / `ic_include_squash_inst` sideband timing, `psq_cmt_ptr` vs. ROB-head trap bypass (`FC-8`), and IQ/ROB residency of post-commit `NC SC` and `NC LR` (`W46`/`W47`/`W48`).
4. **L1DCache / PL2 Sbuffer Contract:** `L1DCache §1.17` (`sbuf_empty`) and `L1DCache §3.9` / `PL2 §3.9` absorb-completion vs. `Block §0 I10` (`CC-2`).
5. **PhysRegFile / WriteBack Contract:** Byte-masked partial-write port count, arbitration with WriteBack, and `create_load` / `create_vec_load` signal-only write-skip rules.

---

## 3. Hardware Implementation Friendliness Audit

Even after fixing the functional bugs above, implementing this architecture verbatim in RTL (e.g., targeting 2.0–3.0 GHz in a modern FinFET node) faces **10 major hardware bottlenecks**:

| ID | Severity | Structure / Mechanism | Hardware Cost / Timing / Area Impact |
|---|---|---|---|
| **HW-1** | **Critical** | **Seven 128-entry Single-Cycle Combinational Prefix Folds + PSQ Chain Aggregation** (`PSQ §3.8`, `Parent §3.4`) | Computing 6 frontiers (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`) + `psq_cmt_ptr` combinationally over 128 VSQ entries (512 at `VLEN=512`) requires either a 128×64 PSQ-to-VSQ associative cross-matrix (8,192 comparators) or per-VSQ incremental counters, followed by **7 circular 128-bit priority encoders** (each needing barrel-rotation + LOD). Moreover, `retire_ready`, `visibility` (minus barriers), and `psq_cmt_ptr` duplicate essentially the same underlying predicate 3 times. |
| **HW-2** | **Critical** | **128×128 Pre-Computed VSQ Age Matrix** (`VSQ §1.3/§3.4` → `PSQ §3.3`) | Storing an $N \times N$ age matrix for `VSQSize = 128` consumes **16,384 FFs** (8,192 triangular), exploding quadratically to **262,144 FFs** at `VLEN = 512` (`VSQSize = 512`). Because `vsq_id` is an in-order FIFO sequence number, an age matrix is completely unnecessary: age comparison is a single 9-bit subtractor (`MSB(a - b)`). |
| **HW-3** | **Critical** | **Hidden PhysRegFile Multi-Port Byte-Masked Write Explosion** (`Block §2.2`, `LoadUnit §1.2`, `MergeBuffer §1.2`) | Shifting merge responsibilities into PRF pushes **3× `VLEN`-wide (128/256/512-bit) byte-masked write ports** onto VRF (`vrf_partial_write`) AND **3× 64-bit byte-masked write ports** onto Int PRF (`rf_partial_write`, purely to avoid a 2-entry scalar split-load merge buffer!). Adding 3 extra byte-enabled write ports to multi-ported PRFs causes severe bitcell area growth (+25–40%), routing congestion, and dynamic power penalty. |
| **HW-4** | **Critical** | **128-Entry NSQ Holding "Full Instruction Object References"** (`Parent §2`, `§3.6 rule 5`) | A Python object reference hides a **128-entry secondary Issue Queue** in RTL (~160–220 bits/entry = **20–28 Kb of FFs** storing physical src/dst reg IDs, immediate, PC, full vector shape, flags, `nsLsElem`) plus a second ReadOperand/Issue mux path for re-issuing replayed stores and AMOs. |
| **HW-5** | **High** | **Heavy Multi-Port CAMs & Bypass Comparators** (`PSQ §3.3`, `RAR §3.4`, `RAW §3.3`) | (a) **PSQ forward CAM:** `64` entries × `3` ports × (44b PA + 64b byte-present + 9b age window + youngest select + `VLEN`-bit byte rotation). (b) **RAW CAM:** `56` entries × `4` P0 slots × (22b PA + **64b mask CAM** = 86b/entry = 19,264 CAM bits + 4×56-way oldest-`rob_idx` select) + **12 full P0 bypass comparators** (4 stores × 3 incoming loads). (c) **RAR CAM:** `96` entries × `4` read ports (3 query + 1 release) × 16b hash + 3×96-way 9b `lq_idx` age comparators. |
| **HW-6** | **High** | **PSQ Two-Tenant `data`/`elem_set` Buffer** (`PSQ §2`, `§3.1–§3.2`) | Shares `PSQ.data` across up to 3 `write_addr` ports and 3 `write_data` ports (6 write ports!), requires a `VLENB`-wide arbitrary crossbar to permute VRF bytes into `bank_map`-aligned dcache banks on `write_data`, and breaks under `data_only` park reuse (`FC-4`). |
| **HW-7** | **High** | **`kill_cflow` (≤ 120 Tuples/Cycle) & `IQSize`-Bit `fu_real_complete` Mask** (`Block §3.1`, `LRQ §1.4`, `LoadUnit §1.1`) | Sending up to `LRQSize = 120` tuples of `{tid, lrq_idx, lq_idx, uop_idx, isvec, cluster_id, iq_local_id}` in 1 cycle on `kill_cflow` and driving an `IQSize`-wide global bitmask from LSQ to IQ on squash is wiring-prohibitive in RTL. |
| **HW-8** | **High** | **Single-Cycle Full-Table Scans & Indirect Squash Sweeps** (`VLQ §3.3`, `StoreSetCL §3.4`) | `VLQ` scans up to 120 entries in 1 cycle; `StoreSetCL §3.4` walks 128 `storeList` entries to find `ssid`s, clears up to 128 LFST slots across 64 rows, and runs pointer repair on all 64 rows in a single cycle (effectively a 128→64 associative crossbar). |
| **HW-9** | **Medium** | **Non-Power-of-Two Queue Capacities** (`VLQ=120`, `LRQ=120`, `RAR=96`, `RAW=56`) | Breaks binary counter wrap (`FC-6`), requires hardware modulo/wrap comparators, and caps SMT `NumEnabledThreads ≤ 8` even though `VSQ=128` supports higher thread counts. |
| **HW-10** | **Medium** | **Oversized MergeBuffer Context & Severe Vector Rate Serialization** (`MergeBuffer §2`, `Block §2.3`) | (a) `MergeBuffer` stores `mask[VLEN]` (128 bits/slot) when a uop has at most `MaxFlowNum = 16` elements (wasting 1,792 FFs = 87.5% of mask storage) plus `old_vd[VLEN]` (2,048 FFs) even for non-`fof` loads. (b) `VLoadPorts = 1` shared by both vector loads and stores at dispatch, `FlowIssueRate = 1` cflow/cycle, `VStoreDataPorts = 1`, and `DcacheWritePorts = 1` beat/cycle serialize a single `vse8.v` uop over 16 cycles at VLEN=128 and **64 cycles** at VLEN=512! |

---

## 4. Architecture Improvement Suggestions (Performance & Hardware Cost)

### OPT-1: Power-of-Two Capacities + True Tail Rollback on VLQ/VSQ Squash
- **What to Change:**
  1. Change non-power-of-two capacities to powers of two: `VLQSize = 128` (minimal `32`), `LRQSize = 128` (minimal `32`), `RARSize = 64` or `128` (minimal `32`), `RAWSize = 64` (minimal `16`).
  2. On squash, **roll back `VLQ.state_enq_ptr` and `VSQ.state_enq_ptr`** to the squash boundary immediately, freeing all squashed tail slots and returning their PSQ slots/credits in the squash cycle (or in a 1-cycle clean).
  3. Preserve echo safety without blocking the FIFO tail by keeping a tiny **`echo_held[LRQSize]` / `tlb_txn` bitmask** (which LRQ and PSQ *already* have!) so only slots with an active in-flight D-Cache/TLB echo wait to rejoin the free list, while `VLQ`/`VSQ` tail slots and pre-STA credits reclaim immediately. If `lq_idx` is still needed for RAR registrations, keep an extended `LQIdW` monotonic generation tag or simply squash RAR entries by `rob_idx` (which RAR already does at `W13 order 4`!).
- **Benefits:**
  - **Eliminates `FC-1` (PSQ deadlock), `FC-2` (VSQ pointer deadlock), `FC-6` (wrap corruption), and `FC-14` (VLQ assert failure)** simultaneously.
  - **Performance:** Eliminates post-mispredict VLQ/VSQ capacity pinning behind long-latency L2 misses (major IPC win on branchy memory workloads) and prevents SMT cross-thread stalls.
  - **Hardware Cost:** Eliminates `mod 120`/`mod 96`/`mod 56` arithmetic and simplifies FreeList/VLQ indexing to pure bit slices.

### OPT-2: Eliminate the 128×128 VSQ Age Matrix and Collapse Redundant Frontier Folds
- **What to Change:**
  1. **Delete `VSQ.age_matrix` (16K–262K FFs):** In `PSQ §3.3` forwarding, compute youngest-match among the `64` PSQ entries using a **6-level binary tournament tree of 9-bit subtractors** (`MSB(a - b)`) — ~0 FFs, ~300 gates per load port, easily closing within the registered s2→s3 cycle. (Alternatively, if single-cycle timing is tight at >3 GHz, keep a 64×64 age matrix over *PSQ* entries only — 4× smaller at parity and 16× smaller at `VLEN=512`.)
  2. **Replace combinational PSQ-chain scans with incremental per-VSQ counters:** Store compact 5-bit per-VSQ counters (`live_cflows`, `addr_ok_cnt`, `data_ok_cnt`, `raw_ok_cnt`, `stale_cnt`, `resp_cnt`) updated incrementally at `write_addr`, `write_data`, RAW settle, `mark_stale`, and drain pop/resp. Every per-VSQ frontier predicate becomes a single 5-bit equality compare (`cnt == psLsElem_latched`).
  3. **Merge redundant frontiers:** Collapse `retire_ready` and `psq_cmt_ptr` into a single commit-readiness fold, and decouple `psq_cmt_ptr` from `raw_check_complete` when `RAW.valid_count == 0` (see OPT-6).
- **Benefits:**
  - **Hardware Cost:** Saves **16,384 FFs** at `VLEN=128` (**262,144 FFs** at `VLEN=512`), eliminates the 128×64 cross-matrix, and cuts frontier priority-encoder area/power by ~35%.
  - **Performance:** Removes up to 3 cycles of store-commit stall when RAW is empty.

### OPT-3: Protect PhysRegFile Ports (Scalar `MisalignBuffer` + Narrowed VRF Partial Writes + Compact MergeBuffer)
- **What to Change:**
  1. **Int PRF:** Restore a tiny **2–4 entry scalar `MisalignBuffer`** (2–4 × 64-bit registers = 128–256 FFs!) to assemble line-crossing scalar loads inside `LoadUnit` and write back through the existing single scalar `WriteBack` port. **Eliminates all 3 byte-masked Int PRF write ports (`rf_partial_write`)** and eliminates `state_split_dest`, `state_split_done`, and split-load `state_early_fired` complexity.
  2. **VRF & MergeBuffer:**
     - Shrink `MergeBuffer.mask` from `VLEN` (128b) to **`MaxFlowNum` (16b at VLEN=128)** — saves **1,792 FFs** immediately with zero functional change.
     - Reduce VRF `vrf_partial_write` ports from `LoadPorts` (3) to **1–2 ports** (fed by a 4-entry `state_vrf_write_q` — vector loads have `VLoadPorts = 1` uop/cycle and `FlowIssueRate = 1` cflow/cycle, so steady-state vector beat return rate is **1 beat/cycle**, never 3!).
     - For non-`fof` loads (`fof == 0`), write `old_vd` policy fill into `dest_vec_reg` immediately on `vec_exec_context` (1/cycle) instead of storing `old_vd[VLEN]` in all 16 MergeBuffer slots; keep a small **2–4 entry `fof_old_vd` side buffer** only for `fof ∧ vta == 0` uops (and retain `fof` sibling restore metadata until instruction-level fault settlement, fixing `FC-11`).
- **Benefits:**
  - **Hardware Cost:** Cuts 3 Int PRF byte-masked write ports + 1–2 `VLEN`-wide VRF byte-masked write ports (huge core-wide area/power savings), cuts MergeBuffer FFs by **~55–65%** (~6–7 Kb saved at VLEN=128, ~25+ Kb at VLEN=512), and simplifies `LoadUnit`.

### OPT-4: Decouple Early-STD Storage from PSQ Free List (Eliminate Two-Tenant `data`/`elem_set` & Park-Reuse Corruption)
- **What to Change:**
  1. **Remove `data_only` parks from `psq_free_list`:** Add a dedicated small **8-entry `EarlySTDBuffer`** (`8 × VLEN` bits = 1 Kb at VLEN=128) or hold early STD in `VStd` (which already holds `vs_value[VLEN]` for 8 vector uops!) + a 4-entry scalar early-STD buffer until `cflow-arrived` becomes true.
  2. **Separate `elem_set` or route directly at STD-after-STA:** Because `VStd` holds `vs_value[VLEN]` until `cflow-arrived`, `PSQ.data` holds **only bank-aligned store bytes** (never `elem_set`!). Store the small per-cflow `elem_map` (only `VLENB × log2(VLENB)` = 64 bits at VLEN=128) in a dedicated compact SRAM/FF column beside `bank_map` (written only by STA, read only by VStd) — eliminating the 6-write-port conflict on `PSQ.data` and the read-before-write hazard.
- **Benefits:**
  - **Correctness:** Completely eliminates `FC-4` (corrupt forwarding, premature drain destruction, missing in-place permutation) and eliminates park-induced PSQ-slot starvation (`PSQ §3.2` park Nack/search/cancel complexity disappears!).
  - **Hardware Cost:** Eliminates `write_addr` write ports into `PSQ.data` (halving `PSQ.data` write ports from 6 → 3) and removes park-reuse/tenancy-inversion control logic.

### OPT-5: Collapse the 128-Entry NSQ Into Existing IQ Scheduling (Avoid Duplicating a 128-Entry Issue Queue)
- **What to Change:**
  - Instead of creating a 128-entry NSQ in `LSQParentCL` holding full decoded Instruction references for every dispatched store (including already-admitted stores until `psq_cmt_ptr` passes them!), **keep store uop replay/parking inside the existing `MemIQ` / `VecMemIQ`**:
    - Gate store IQ scheduling directly on `is_not_before(psq_resv_ptr[tid], entry.vsq_id)` (which Parent §3.1 #2 *already* specifies!).
    - Keep store IQ entries resident until `psq_cmt_ptr` passes them (or until `set_store_delivery_done` if `PSQ-full` replay is disabled/bounded by `PSQCredits = PSQSize` with `ORBSize = 0`!).
    - **Even stronger simplification:** Consider setting `ORBSize = 0` (exact `PSQCredits = PSQSize`, no over-reservation beyond physical slots) for scalar/normal operation, OR sizing `PSQSize` cleanly to 64 with exact credit accounting! Without over-reservation (`outstanding ≤ PSQSize`), **PSQ-full replay search, replay-free, `replay_freed` marks, `psq_resv_ptr` retreat, `eorn`, `W33`, `W34`, `replay_kill`, `amo_hold`, and the entire 128-entry NSQ disappear completely!**
  - *Tradeoff Analysis:* Over-reservation (`ORBSize = 16`) only helps when many vector stores have `psLsElem ≪ nsLsElem` (heavily masked or strongly coalesced unit-stride stores). If unit-stride `vse<eew>` coalesces statically at decode/rename (e.g., an aligned unit-stride 16 B uop is at most **2** 64 B lines — `nsLsElem = 2`, NOT `16`!! See **OPT-8** below!), then `nsLsElem` is already tight (2 credits instead of 16!), eliminating 90% of over-reservation waste and making `ORBSize = 0` (no PSQ-full replay, no NSQ, no `eorn`) a **massive** simplification in both area and verification complexity!
- **Benefits:**
  - **Hardware Cost:** Saves **20–28 Kb of FFs** (the 128-entry NSQ), removes `replay_search`, `replay_free`, `eorn`, `replay_kill`, `amo_hold`, and cuts LSQ verification state space in half.
  - **Performance:** Tight `UNIT_STRIDE` `nsLsElem = 2` increases effective vector store concurrency by **up to 8×** without any replay penalties!

### OPT-6: Cut Store-Commit Latency (RAW) and Close RAR Refill Window
- **What to Change:**
  1. **Tight `UNIT_STRIDE` Static `nsLsElem`:** For `UNIT_STRIDE` (and `UNIT_STRIDE_WHOLE`) vector stores, a `VLENB`-byte contiguous access (16 B at VLEN=128, 32 B at VLEN=256, 64 B at VLEN=512) can cross **at most 2** 64 B cache lines (`ceil(VLENB / 64) + 1 = 2` for `VLEN ≤ 512`) and has **zero bank conflicts** (contiguous bytes hit distinct banks!). Reserving `nsLsElem = VLEN/EEW = 16` (or `64` at VLEN=512!) for a 16 B unit-stride store over-reserves by **8×–32×**! Changing `flowNum(UNIT_STRIDE)` to **`2`** (for `VLEN ≤ 512`, `ceil(VLENB/64) + 1` in general) is still 100% static (respects `I15`), cuts credit pressure by 8×, and directly unlocks OPT-5!
  2. **Bypass RAW Commit Hold When `RAW.valid_count == 0`:** If no speculative load is currently registered in RAW for `tid`, `raw_check_complete` is vacuously true at STA s1 (0-cycle RAW commit penalty instead of +3 cycles). Even better, compress RAW P0–P3 from 3 cycles to 1–2 cycles (`num_w_delay = 1` matching RAR) by registering RAW at s2 and matching at P1 without an idle P2 register.
  3. **RAR Fix (`FC-3`) + NC Exemption:** Skip RAR allocation completely when `is_nc_or_device == True` (saves RAR slots and eliminates useless `C_RAR` Nacks on NC/device loads), bypass `pending_release` into `alloc_and_query`, and re-check RAR on late L1-miss refill responses.
- **Benefits:**
  - **Performance:** Eliminates +3 cycle ROB-head store commit stalls on every store when RAW is empty; saves RAR capacity and avoids spurious NC `C_RAR` replays.
  - **Correctness:** Closes `FC-3` cleanly.

### OPT-7: Eliminate 120-Wide `kill_cflow`, `IQSize`-Bit `fu_real_complete`, and Indirect LFST Squash Crossbar
- **What to Change:**
  1. **IQ Self-Clears on Squash:** Instead of LSQ sending up to 120 tuples on `kill_cflow` and assembling an `IQSize`-wide `fu_real_complete` bitmask to compensate squashed early-fired loads, have IQ clear `early_fired` / `wbOutstanding` directly on `ic_squash` (using `rob_idx`, which IQ already squashes on!). `fu_real_complete` shrinks back to `LoadPorts + 2` (≤ 5) narrow IDs per cycle, and `kill_cflow` disappears entirely!
  2. **Direct Parallel LFST Squash:** Because every `state_lfst[s][k]` slot already stores `{valid, tid, vsq_id}`, clear LFST on `squash(squashed_sq_idx, tid)` by comparing `is_not_before(slot.vsq_id, squashed_sq_idx)` directly in parallel across the 128 LFST slots — eliminating the 128→64 `storeList`-to-LFST crossbar in `StoreSetCL §3.4`.
- **Benefits:**
  - **Hardware Cost:** Eliminates a massive global wire bus (`IQSize`-bit mask + 120-tuple `kill_cflow`) and removes the `StoreSetCL` squash crossbar from the critical path.

### OPT-8: Unblock Vector Throughput Bottlenecks & SMT Fairness
- **What to Change:**
  1. **Split Vector Dispatch Accept (`VLoadPorts`):** Separate vector load dispatch accept and vector store dispatch accept (or raise `VLoadPorts` from `1` to `2`), so mixed vector load+store loops (e.g., AXPY / memcpy / GEMM microkernels) are not bottlenecked to 1 vector memory uop/cycle total.
  2. **Widen Store Drain & VStd for `VLEN ≥ 256`:** Raise `DcacheWritePorts` to `2` (or bank L1D/Sbuffer write intake into 2 banks) and `VStoreDataPorts` to `2` at `VLEN ≥ 256` so strided/indexed stores do not serialize for 32–64 cycles per uop.
  3. **Replace Global Park With Watermarked SMT Sharing (`Parent §3.6 rule 6`):** Instead of freezing Thread 1's 2-credit scalar stores whenever Thread 0's 16-credit vector store parks at its NSQ head, reserve a small per-thread minimum credit floor (e.g., 4–8 credits per enabled thread) or allow small scalar stores to bypass when `avail` cannot satisfy the parked head only up to a bounded bypass counter (e.g., 4 grants before stalling).
- **Benefits:**
  - **Performance:** Up to 2× vector dispatch/drain throughput on vector kernels and eliminates cross-thread SMT starvation under mixed scalar/vector workloads.

### OPT-9: Two-Stage CAM Filtering & Narrowed Byte-Overlap Masks
- **What to Change:**
  1. **Banked / Pre-Filtered CAMs:** In `PSQ` (64 entries × 3 ports) and `RAW` (56 entries × 4 ports), evaluate a fast 12-bit line-tag hash first to gate the full 44-bit PA and 64-bit `byte_present` comparators (clock/toggle gating in RTL cuts dynamic CAM power by >80%).
  2. **Compact `byte_present` Representation:** Notice every cflow accesses at most `VLENB` banks (`16` bytes at `VLEN=128`), each with a 2-bit `bankaddr`. Storing `(bank_valid[16], bank_addr[16×2])` = **48 bits** instead of a 64-bit expanded bitmap saves 25% of CAM/storage width at `VLEN=128` (and for scalar loads/stores, a 6-bit offset + 4-bit size expands only on tag hit!).

---

## 5. Prioritized Remediation Roadmap

### Phase 1 — Correctness Blockers (Must Resolve Before CL Implementation)
1. **Fix `FC-1` & `FC-2`:** Adopt OPT-1 (power-of-two sizes + true tail rollback on VLQ/VSQ squash with echo-hold protection; autonomous marked-hole skip if any holes remain).
2. **Fix `FC-3`:** Bypass `pending_release` into `RAR.alloc_and_query` and add a refill/late-response RAR check.
3. **Fix `FC-4`:** Adopt OPT-4 (decouple early-STD storage from PSQ cflow slots; remove in-place `data_only` park reuse and two-tenant `PSQ.data` sharing).
4. **Fix `FC-5`:** Align all vector chunk-range, mask-slice, `uopNum`, and trap-`vstart` formulas to RVV 1.0 (`VLEN/EEW` for unit-stride/strided/segment, `VLEN/SEW` for indexed) and carry `EEW`/`SEW` consistently across `execute_vec_*` and `VSQ.enq_alloc`.
5. **Fix `FC-6`:** Move `VLQ`, `LRQ`, `RAR`, `RAW` to power-of-two capacities (or fix non-power-of-two hardware wrap counters).
6. **Fix `FC-7` & `FC-12`:** Remove `rob_idx == rob_head` from post-commit `NC LR` orphan release (`LoadUnit §3.3 #1`) and add `¬entries[i].committed` to `LRQ §3.9` squash-breaker.
7. **Fix `FC-8`:** Fix `StoreUnit §3.2 #4` so every faulting cflow sets `has_exception=True` and exempt ROB-head trap delivery from `psq_cmt_ptr`.
8. **Fix `FC-9` & `FC-10`:** Add a non-blocking `LoadDCacheResp` completion path to `LoadUnit` (`§2`, `§3.4`) and fix `C_TM` replay translation (`retranslate = 1` or direct `write_resolved_addr` on PTW return).
9. **Fix `FC-11`, `FC-13`, `FC-14`, `FC-15`, `FC-16`:** Fix segment `fof` sibling retention & add `resolved_mask` to `instr_fault_state`; fix streaming replay-free credit branch; fix VLQ §3.5 retire assertion; set `tlb_echo_pending` at `generation_alloc`; align cross-line device store handling with loads.

### Phase 2 — Spec Reconciliation & Hygiene
1. Reconcile `CC-1` (`psq_cmt_ptr` check-pending hold), `CC-2` (`Sbuffer` / `sbuf_empty` ownership), `CC-3` (NC SC in `StoreUnit §3.2 #4`), `CC-7` (`StoreSetCL` `state_strictCounter`), `CC-8` (DTLB 2-way vs 3-way miss), and `CC-9` (`TestbenchInjection §4 #10` `st_addr_ready`).
2. Add missing port/state fields: `psLsElem` + `is_last` on `write_addr` (`CC-4`), `ordered` on `write_addr`/`PSQ`/`VSQ` (`CC-5`), `priv` in `TestbenchInjection §4 #4`, `force_virt` in `Parent §2` and `PSQ §1.3` (`CC-11`, `CC-12`), LRQ page-crossing NC writer port & continuation guards (`CC-11`), and PSQ §4 fresh-result landing step (`CC-12`).
3. Resolve `CC-10` port-budget & `I5` violations (`write_data` 4-way arbitration, vectorizing `set_reservation`, `amo_old_value`, `dst_initialised_set`, `uop_drained`).
4. Clean up numbering (`Block §7–§8`, `I7`, `W30`, `Parent §1.2a #3`, `Parent §3.7 #6`), remove opaque tags (`U6`, `U7`, `D1`), and inline the missing external interface contracts (`DTLBProbeCL` miss, `Commit` sidebands/NC-SC IQ lifetime).

### Phase 3 — High-Leverage Architecture & Hardware Optimizations
1. **Tight `UNIT_STRIDE` `nsLsElem = 2` (OPT-6)** + evaluate **`ORBSize = 0` / NSQ elimination (OPT-5)** to dramatically cut FF area and verification complexity.
2. **Delete 128×128 `VSQ.age_matrix` + incremental per-VSQ frontier counters (OPT-2)**.
3. **Add 2–4 entry scalar `MisalignBuffer`, shrink `MergeBuffer.mask` to `MaxFlowNum`, and cap VRF partial writes at 1–2 ports (OPT-3)**.
4. **Skip RAR allocation for NC/device loads, IQ self-clear on squash (no 120-wide `kill_cflow`), and parallel LFST squash (OPT-6, OPT-7)**.
5. **Unblock vector dispatch/drain rates and SMT fairness (OPT-8, OPT-9)**.
