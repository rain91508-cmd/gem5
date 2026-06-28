# FreeList CL Block Spec — Review Report

**Spec under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/FreeList_Block_Spec.md`
**References:**
- gem5 spec: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_gem5/FreeList_Block_Spec.md`
- Upper-level spec: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/O3_Control_Spec.md`
- C++ sources: `src/cpu/o3/free_list.hh`, `src/cpu/o3/free_list.cc`, `src/cpu/reg_class.hh`

---

## Executive Summary

The CL FreeList specification provides a generally well-structured, hardware-oriented definition of the physical register free list as passive per-class FIFO queues with vectorized allocation/reclamation interfaces and **required, multi-slot checkpoint support**. Checkpoints are NOT optional and are NOT deferred to RTL — they are a mandatory CL-level feature, since CL squash recovery is built on **checkpoint restore + forward replay**, not backward undo. The spec correctly captures the core architectural decisions: per-class FIFO organization, unified/global free lists across SMT threads, fire-and-forget reclamation from Commit, registered checkpoint save/restore per ADR 0003, and the atomic-coupling requirement with RenameMap.

The CL recovery model has three phases that the FreeList participates in:

1. **Checkpoint restore** — FreeList head/tail/count are restored from a snapshot (atomic with RenameMap). This returns all registers allocated *after* the checkpoint to the free pool and removes registers freed *after* the checkpoint from the free pool (tail retreats).
2. **Forward replay** — surviving instructions (`ckpt_seqNum < seqNum <= SQ`) are replayed OLDEST→YOUNGEST, re-applying `setEntry(arch, newPhysReg)` via normal Rename flow. This does NOT touch the FreeList directly; the surviving instructions' new allocations come out of the restored free pool.
3. **Free collection (fallback only)** — squashed instructions' `newPhysReg` are pushed to FIP for delayed reclamation. **With checkpoints in the loop, this phase is NOT needed for register reclamation** because checkpoint restore already returned all post-checkpoint allocations (including squashed instructions' `newPhysReg`) to the free pool. FIP free collection is only required for the **non-checkpoint fallback path** (pure ROB walk with no checkpoint).

The review identified **2 Critical bugs**, **5 Major issues**, and **6 Minor issues** that must be addressed before the spec can be considered implementation-ready:

1. **Critical (C1):** The `count[c]` register is incorrectly updated when both allocation and reclamation occur in the same cycle — the two pseudocode blocks independently compute and write `count[c]`, causing the second write to overwrite the first. The correct update must be `count = prev_count + pushes − pops`.
2. **Critical (C2):** The `FreeInProgressBufDepth` parameter contradicts itself across sections (§7 vs §6.4 vs §8.7). With checkpoint-based recovery, FIP is only required for the no-checkpoint fallback path, which narrows but does not eliminate the depth requirement: the fallback path still needs a worst-case bound, and the streaming-with-backpressure claim still lacks a specified backpressure mechanism.
3. **Major (M1):** Checkpoint restore availability timing (N+1) contradicts the SRAM read-after-write latency; restored registers require an additional cycle (N+2) before FIFO data is valid.
4. **Major (M2):** No stall requirement specified during checkpoint restore (Rename must be stalled, consistent with save). **Now elevated in priority** because checkpoints are mandatory for CL and the restore path is on the critical path of every squash recovery.
5. **Major (M3):** Per-class write-port limits for reclamation and Commit-side serialization are not addressed (allocation read-port limits are mentioned but reclamation write-port limits are omitted).
6. **Major (M4):** SMT FIP drain arbitration policy (which thread's FIP to drain when multiple are ready) is not specified. Applies to the no-checkpoint fallback path.
7. **Major (M5):** FIP drain start timing (N+1 after `rob_squash_walk_done`, registered) is not explicitly stated. Applies to the no-checkpoint fallback path.
8. **Minor (m1):** `fl_ckpt_save_done` generation is not shown in the save pseudocode.
9. **Minor (m2):** Reset does not mention FIP buffer/squash flag clearing (acknowledged to be in Commit, but a cross-reference note would help).
10. **Minor (m3):** `cmt_fip_write_*` interface is referenced but not defined (forward reference to Commit spec is insufficient).
11. **Minor (m4):** Checkpoint slot invalidation lifecycle (when `ckpt_valid` is cleared) is not specified.
12. **Minor (m5):** Initial architectural register consumption from FreeList during RenameMap init is mentioned but not fully described (two-phase init).
13. **Minor (m6):** `fl_alloc_count[]` width rationale (uniform width for interface simplicity) is not justified.

**Additional coverage gaps introduced by the new recovery model:**
- The `fe_branch_confidence_high[tid]` gating signal for skipping checkpoint save on high-confidence conditional branches is not described.
- The checkpoint save **pre-rename capture** timing (snapshot must reflect state BEFORE the trigger instruction's dest regs are allocated) is not stated explicitly.
- The spec does not state that FIP free collection is bypassed on the checkpoint-restore path (it is only required for the no-checkpoint fallback).

---

## 1. Coverage Analysis

### 1.1 Covered Functionality

The CL spec successfully covers the following core functionality from the gem5 spec:

| Feature | CL Spec Section | gem5 Spec Section | Status |
|---------|----------------|-------------------|--------|
| Per-class FIFO organization (7 renameable classes) | §1.2, §3.1 | §2.1 | ✅ Covered |
| MiscRegClass exclusion | §1.2 | §2.1 | ✅ Covered |
| Vectorized allocation interface (`fl_alloc_req_*` / `fl_alloc_resp_*`) | §2.1–2.2 | §3.1 | ✅ Covered |
| Vectorized reclamation interface (`cmt_fl_free_req_*`) | §2.3 | §3.3 | ✅ Covered |
| Per-class empty/count status signals | §2.2 | §3.1.3 | ✅ Covered |
| Allocation pseudocode (pop from head) | §4.1 | §2.2 | ✅ Covered |
| Reclamation pseudocode (push to tail, class decoded from PhysRegId) | §4.2 | §2.3 | ✅ Covered |
| Guard G1 (`newPhysReg != prevPhysReg`) | §4.2, §8.6 | §2.4.1, §2.7 | ✅ Covered |
| Zero/constant register handling | §4.2 | §2.12 | ✅ Covered |
| Checkpoint save (head/tail/count per class) | §3.2, §4.3 | §2.11.1 | ✅ Covered |
| Checkpoint restore | §4.4 | §2.11.2 | ✅ Covered |
| Oversized FIFO for checkpoint integrity | §3.1 | §2.11.3 | ✅ Covered |
| FIFO ordering preservation | §3.1, §8.3 | §8.9 | ✅ Covered |
| SMT shared free list, no thread arbitration in FreeList | §1.3 | §2.9 | ✅ Covered |
| Strict priority arbitration: commit frees > FIP drain | §2.3, §8.8 | §2.10 | ✅ Covered |
| Reset/initialization (parallel load, ordering vs RenameMap) | §4.5 | §2.8 | ✅ Covered |
| Atomic checkpoint save/restore with RenameMap | §2.4 | §2.11 | ✅ Covered |
| FIP three-phase protocol overview (no-checkpoint fallback) | §6.3 | §2.5 | ⚠️ Partially — see §1.2 |
| Superseding squash behavior (FIP clear, checkpoint restore) | §6.4 | §2.5 (Superseding) | ✅ Covered |
| Registered checkpoint save per ADR 0003 | §2.4, §4.3 | (ADR-specific deviation) | ✅ Covered |
| Rename stall during checkpoint save | §2.4 | §2.11.2 | ✅ Covered |
| No reclamation response channel (fire-and-forget) | §2.3 | §3.3.1 | ✅ Covered |
| Combinational bypass as optional optimization | §4.2 | §4.2 | ✅ Covered |
| Combinational allocation/reclamation latency | §5.1–5.2 | §4.1–4.2 | ✅ Covered |

### 1.2 Missing or Incomplete Coverage

The following items are **not fully covered** in the CL spec:

| Missing Feature | gem5 Spec Section | Severity | Notes |
|----------------|-------------------|----------|-------|
| Per-class write-port limits for reclamation + Commit-side serialization | §2.3 | **Major** | Allocation read-port limits are mentioned (§4.1) but reclamation write-port limits are omitted. |
| SMT FIP drain thread arbitration policy (no-checkpoint fallback path) | §2.10.4 | **Major** | Round-robin recommendation and starvation-freedom requirement not specified. |
| FIP drain start timing (N+1 after `rob_squash_walk_done`) — fallback path only | §2.5 Phase 3, §4.4 | **Major** | CL spec says drain happens after walk completes but doesn't specify registered N+1 timing. With checkpoints, this only applies to the no-checkpoint fallback; spec must distinguish the two paths. |
| Rename stall during checkpoint restore | §2.11.2 | **Major** | Stall is required during save (§2.4) but not during restore. **Elevated** because checkpoints are mandatory. |
| `fe_branch_confidence_high[tid]` gating of checkpoint save | (new) | **Major** | New Frontend signal: checkpoint save for conditional branches is SKIPPED when confidence is high. Affects FreeList because the save must be triggered atomically with RenameMap; spec doesn't mention the gating. |
| Checkpoint save pre-rename capture timing | (new) | **Major** | Snapshot must reflect state BEFORE the trigger instruction's dest regs are allocated from FreeList. Spec doesn't state the "Rename stalls → save → resume" ordering or that head/count must be captured prior to the trigger's allocation. |
| Forward-replay semantics (recovery model) | (new) | **Major** | Spec describes restore as "undo allocations" but CL recovery uses **forward replay** of surviving instructions. Spec should note that the restored FreeList state is the input to forward replay, not a final state. |
| FIP-free-collection bypass on checkpoint path | (new) | **Major** | Spec doesn't state that on the checkpoint-restore path, FIP free collection is unnecessary (checkpoint restore already returned post-checkpoint allocations to the free pool). |
| `cmt_fip_write_*` interface definition | §3.2 | **Minor** | Referenced in §6.3 but signals (valid, phys_reg, thread) are not defined. |
| Checkpoint slot lifecycle (`ckpt_valid` clearing) | §5.4 | **Minor** | Set on save but never cleared. Spec should note Rename manages slot deallocation. |
| Two-phase initialization (FreeList load then RenameMap init consumes arch regs) | §2.8.1 | **Minor** | §4.5 mentions ordering but doesn't describe the post-init count = NumPhysRegs − NumArchRegs state. |
| `fl_alloc_count[]` uniform width justification | §3.1.3 | **Minor** | Gem5 spec explains uniform width simplifies routing; CL spec doesn't justify it. |
| Concrete per-class port serialization algorithm | §2.2 | **Minor** | CL spec says Rename handles it (§4.1) but doesn't include the cumulative-demand algorithm. |
| FIP drain completion detection (`fip_drain_done`) | §4.7.2 | **Minor** | Not mentioned (acceptable since FIP is Commit-owned, but a note would help). |
| FIP buffer microarchitecture recommendation (circular buffer with head/tail/entries) | §5.2 | **Minor** | Not specified (FIP is in Commit, so this is arguably Commit spec's responsibility). |
| Reset clearing of FIP buffers and `squash_in_progress` flags | §2.8.2 | **Minor** | CL spec correctly says these are Commit-owned, but a cross-reference would improve clarity. |
| Critical path estimates / hardware resource estimates | §5.5 | **Minor** | Acceptable for a CL spec (implementation detail), but useful for timing closure. |

### 1.3 Items Correctly Omitted

The CL spec correctly omits the following gem5-spec items that are outside FreeList's block boundary:

- **FIP buffer internals:** Physically located in Commit (§1.3), so microarchitecture details are correctly left to the Commit block spec.
- **FSM specifications:** The FreeList is a passive block (§1: "passive storage resource"); no FSM is needed.
- **gem5 deviation analysis (§7 of gem5 spec):** This is reference material for understanding gem5 differences, not needed for CL implementation.
- **Review/changelog history (§9 of gem5 spec):** Correctly omitted per conciseness criterion.
- **C++ source code references:** Not required for CL hardware modeling.

---

## 2. Correctness Analysis

### 2.1 Critical: Count Register Double-Write on Same-Cycle Alloc + Free

**Location:** §4.1 (lines 151–153) and §4.2 (lines 178–180)

The allocation pseudocode and reclamation pseudocode **independently read and write** the `count[c]` register:

```
// Allocation (§4.1):
for c in 0..NumRenameableRegClasses-1:
    pops_remaining[c] = count[c]        // reads registered count
    ...
for c in 0..NumRenameableRegClasses-1:
    head[c] = next_head[c]
    count[c] = pops_remaining[c]       // writes: count = prev_count - num_pops

// Reclamation (§4.2):
for c in 0..NumRenameableRegClasses-1:
    next_tail[c] = tail[c]
    next_count[c] = count[c]           // reads SAME registered count (again!)
    ...
for c in 0..NumRenameableRegClasses-1:
    tail[c] = next_tail[c]
    count[c] = next_count[c]           // writes: count = prev_count + num_pushes — OVERWRITES!
```

When both allocation and reclamation occur in the same cycle (which is the common case during normal operation):

1. Allocation computes `pops_remaining = prev_count − pops` and writes `count = pops_remaining`.
2. Reclamation computes `next_count = prev_count + pushes` and writes `count = next_count`, **clobbering** the allocation-updated count.

The resulting `count[c]` will be `prev_count + pushes` (if reclamation is ordered last) or `prev_count − pops` (if allocation is ordered last), but **NEVER** the correct value `prev_count + pushes − pops`.

**Impact:** This is a functional correctness bug. The free register count will drift from the true value, leading to either:
- **False empty** (count too low): Rename stalls unnecessarily when registers are available.
- **False non-empty** (count too high): Rename attempts to allocate from an empty queue, hitting the deasserted `fl_alloc_resp_valid[i]` case — but this corrupts FIFO state over time as the count diverges.

**Fix:** The pseudocode must be restructured to compute the net count update in a single pass. One approach:

```
// Combined pointer/count update:
for c in 0..NumRenameableRegClasses-1:
    num_pops[c]   = count[c] - pops_remaining[c]    // from allocation logic
    num_pushes[c] = next_count[c] - count[c]        // from reclamation logic
    head[c]  = next_head[c]
    tail[c]  = next_tail[c]
    count[c] = count[c] + num_pushes[c] - num_pops[c]
```

Or more cleanly, restructure to compute `num_pops[c]` and `num_pushes[c]` per class before committing any pointer/counter updates.

---

### 2.2 Critical: FIP Buffer Depth Contradiction — Re-scoped to No-Checkpoint Fallback Path

**Locations:** §7 (line 347), §8.7 (line 359), §6.4 (line 325)

The CL spec specifies three different and contradictory buffer depths:

1. **§7 parameter table:** `FreeInProgressBufDepth = 2 × SquashWidth × MaxDestRegs` with note "(streaming-drain with back-pressure per ADR 0002)"
2. **§8 constraint 7:** "`FreeInProgressBufDepth` must be at least `2 × SquashWidth × MaxDestRegs` per thread (streaming-drain with back-pressure per ADR 0002)"
3. **§6.4 superseding squash:** "bounding `FreeInProgressBufDepth` at `ROBSize × MaxDestRegs`"

The values differ by an order of magnitude in typical configurations:
- `2 × SquashWidth × MaxDestRegs` ≈ 2 × 8 × 4 = **64 entries**
- `ROBSize × MaxDestRegs` ≈ 256 × 4 = **1024 entries**

#### Re-scoping under checkpoint-based recovery

The CL recovery model is now **checkpoint restore + forward replay**, which significantly reduces the load on the FIP buffer. The semantics are:

- On a checkpoint-covered squash, the FreeList checkpoint restore returns **all** registers allocated after the checkpoint to the free pool. This includes the `newPhysReg` of every squashed instruction (since all squashed instructions satisfy `seqNum > SQ > ckpt_seqNum`, i.e. they were renamed **after** the checkpoint).
- The surviving instructions (`ckpt_seqNum < seqNum <= SQ`) are replayed OLDEST→YOUNGEST via normal Rename flow, drawing new allocations from the restored free pool.
- The squashed instructions' `newPhysReg` are **already** back in the free pool courtesy of checkpoint restore — they do **NOT** need to be pushed to FIP and re-drained.

**Conclusion:** On the checkpoint-restore path, **FIP free collection (Phase 3 free push) is not required**. FIP is only needed as the **no-checkpoint fallback path** (pure ROB walk without a usable checkpoint), where:
- The ROB is walked from the squash point toward the tail.
- For each squashed instruction with `newPhysReg != prevPhysReg`, `newPhysReg` is pushed to FIP.
- After `rob_squash_walk_done`, Commit drains FIP through `cmt_fl_free_req_*`.

The contradiction between §7/§8.7 and §6.4 must still be resolved, but the resolution is now scoped only to the fallback path:

- **Without backpressure (throttling the ROB walk when FIP is near-full),** the fallback-path buffer must hold `ROBSize × MaxDestRegs` entries because **no drain occurs during Phase 2** (the walk), and the buffer must absorb the entire squash output before Phase 3 drain starts.
- **With backpressure (walk throttling),** a smaller buffer is possible, but the throttling mechanism must be explicitly specified.

The CL spec claims "streaming-drain with back-pressure" but:
- Does **not** specify how/when backpressure is applied
- Does **not** describe how the ROB walk is throttled
- Does **not** define the handshake signals between Rename (walker) and Commit (FIP owner) for backpressure
- The term "streaming-drain" is misleading because drain does NOT occur during Phase 2 (drain is gated by `!squash_in_progress[tid]`, which is false during the walk)
- Does **not** state that on the checkpoint-restore path the FIP free-collection phase is bypassed

**Impact:** Implementers following §7/§8.7 will build a 64-entry FIP buffer that will **overflow on the no-checkpoint fallback path** during a full-ROB squash (up to 1024 entries), causing lost registers and incorrect free list management. The checkpoint-restore path is unaffected (it doesn't use FIP), but the fallback path remains vulnerable.

**Fix:** Either:
1. **Adopt the safe default** (recommended): Set `FreeInProgressBufDepth = ROBSize × MaxDestRegs` as the worst-case required depth for the fallback path, matching gem5 spec §5.2 and §6. Remove the `2 × SquashWidth` formula unless a concrete backpressure mechanism is specified. Add an explicit statement that on the checkpoint-restore path, FIP free collection is bypassed.
2. **Specify backpressure fully:** If the streaming/backpressure approach is intended per ADR 0002, add a complete specification of: (a) FIFO near-full threshold, (b) backpressure signal from Commit to Rename, (c) ROB walk stall/resume protocol, and (d) proof that 2 × SquashWidth × MaxDestRegs is sufficient under this protocol — **for the fallback path only**.

---

### 2.3 Major: Checkpoint Restore Register Availability Timing

**Location:** §4.4 (line 215), §5.3b (line 262)

The CL spec states:
- §5.3b Cycle N+1: "FreeList restores head/tail/count registers. `fl_ckpt_restore_done` asserted. Restored registers available for allocation."
- §4.4: "Restored registers are available for allocation in the cycle after restore completes (N+1...)"

This claims that registers are available for allocation in **cycle N+1** (same cycle as pointer restore and `fl_ckpt_restore_done`). However, the gem5 spec §4.5 correctly identifies that restored registers are available at **N+2**, with the following rationale:

- Cycle N: `fl_ckpt_restore_valid` asserted
- Cycle N→N+1 (rising edge): head/tail/count registers loaded from checkpoint SRAM
- Cycle N+1: FIFO read logic uses updated pointers to address SRAM; SRAM access occurs
- Cycle N+1→N+2 (rising edge): SRAM output registers latch the read data
- Cycle N+2: Data is available at `fl_alloc_resp_phys_reg[]`

This is the standard register-after-SRAM-read latency. The N+1 claim assumes zero-latency SRAM reads (i.e., purely combinational read from pointer to data out without an output register), which may be feasible in some implementations but should not be stated as fact.

**Impact:** If an implementer follows the spec and attempts to allocate in N+1, the `fl_alloc_resp_phys_reg[]` data will be from the **previous** head pointer (pre-restore), returning incorrect register IDs. This is especially severe because, under the new forward-replay recovery model, the surviving-instruction replay reads allocations from the restored FreeList immediately after restore completes — an N+1-vs-N+2 mismatch here corrupts the entire replay.

**Fix:** Change availability timing to N+2, with an explanatory note about SRAM read latency (matching gem5 spec §4.5). Or add a qualification that N+1 is achievable only with combinational SRAM reads (no output register), noting the timing/frequency tradeoff.

---

### 2.4 Major: Missing Rename Stall During Checkpoint Restore (Elevated)

**Location:** §2.4, §4.4

The CL spec explicitly states (§2.4): "Rename is stalled during the save cycle (no new renames, no commits, no frees) so FreeList and RenameMap observe identical state at the same clock edge."

However, there is **no equivalent stall requirement for restore**. The gem5 spec §2.11.2 states: "Rename must be stalled during checkpoint restore to prevent inconsistent FIFO state. If Rename were to allocate registers (pop from the FIFO) while the head/tail/count pointers are being restored, the FIFO would be in an undefined intermediate state."

During restore, if Rename issues allocation requests while head/tail/count are being updated:
- The FIFO pointers are in a metastable/transitioning state.
- Reads from the old head would return stale data.
- Pointer updates could be corrupted by concurrent pop increments.

**Elevated severity rationale:** Because checkpoints are now mandatory for CL (not deferred to RTL, not optional), the restore path is on the critical path of **every** squash recovery. A stall omission here would corrupt the FreeList on every checkpoint-based squash, which is the dominant recovery mechanism. The M2 issue is therefore more critical than under the prior "checkpoint optional" framing.

**Fix:** Add a statement that Rename is also stalled during the restore cycle (consistent with save), and that allocations/frees do not occur during restore. The stall must persist from `fl_ckpt_restore_valid` assertion through `fl_ckpt_restore_done` (and, given the M1 timing fix, until N+2 when restored data is actually readable).

---

### 2.5 Reset Tail Initialization

**Location:** §4.5 (line 221)

The spec says: `tail[c] = NumPhysRegs[c]` (i.e. `NumPhysRegs[c] % depth[c]`).

Given the push convention (write at tail, then advance tail) as defined in §4.2:
- Push writes to `freeLists[c][next_tail[c]]`, then `next_tail[c] = (next_tail[c] + 1) % depth[c]`.

If registers 0..NumPhysRegs[c]-1 are loaded at indices 0..NumPhysRegs[c]-1 during reset, the tail should point to the next empty slot, which is `NumPhysRegs[c]`. This is **correct**.

The head is 0 and count is NumPhysRegs[c], which is also correct.

**Status:** ✅ Correct.

---

### 2.6 C++ Implementation Alignment

The C++ implementation (`free_list.hh`, `free_list.cc`) is very simple:
- `SimpleFreeList` wraps `std::queue<PhysRegIdPtr>` with `addReg()`, `getReg()`, `numFreeRegs()`, `hasFreeRegs()`.
- `UnifiedFreeList` dispatches by `classValue()` on `addReg()` and by explicit `RegClassType` parameter on `getReg()`.
- Initialization is done by `PhysRegFile::initFreeList()` which bulk-adds all PhysRegIds per class.

The CL spec correctly models:
- Class dispatch on reclamation via `classValue()` (matches `UnifiedFreeList::addReg()` at free_list.hh:173–177).
- Explicit class on allocation (matches `UnifiedFreeList::getReg(RegClassType)` at free_list.hh:162).
- FIFO ordering (matches `std::queue` semantics).
- Bulk initialization (matches `addRegs()` / `initFreeList()`).

The CL spec's deviations from C++ (vectorized interfaces, checkpoint mechanism, FIP relocation to Commit, forward-replay recovery model) are all intentional hardware adaptations documented as deviations in the gem5 spec.

**Status:** ✅ Correct alignment with gem5 C++ for the modeled functionality, with intentional hardware-specific additions.

---

## 3. Consistency Analysis

### 3.1 Internal Consistency

**FIFO pointer convention:** The spec consistently uses "read at head, then advance head" for pops (§4.1) and "write at tail, then advance tail" for pushes (§4.2). Reset initialization (§4.5) is consistent with this convention. ✅

**Register classes:** The spec consistently treats classes 0–6 as renameable and class 7 (Misc) as excluded (§1.2, §2.2, §3.1). ✅

**Interface N:** The spec consistently uses `N = MaxWidth × MaxDestRegs` for both allocation and reclamation interface widths (§2.1, §2.3, §4.1, §4.2). ✅

**Checkpoint atomicity:** The spec consistently states that save/restore is atomic with RenameMap, using the same slot ID and simultaneous assertion (§2.4). ✅

**FIP ownership:** The spec consistently states that FIP buffers and `squash_in_progress[]` flags live in Commit, not FreeList (§1.3, §6.3, §6.4). ✅

**Contradictions found:**

1. **FIP depth** (§7 vs §6.4 vs §8.7) — see §2.2 (Critical, scoped to fallback path). ❌
2. **Checkpoint save latency description:** §2.4 line 87 says "registered save per ADR 0003"; §4.3 says "Checkpoint save is a **registered 1-cycle operation**"; §5.3a shows registered capture in N+1. These are **consistent** with each other but deviate from the gem5 spec which says save is combinational (this is an intentional ADR 0003 deviation). ⚠️ Consistent within CL but differs from gem5 spec.
3. **Checkpoint restore availability:** §4.4 says N+1; gem5 spec says N+2. See §2.3 (Major). ❌
4. **Recovery model semantics (new):** The spec describes checkpoint restore as "undoing allocations" (§6.3) and FIP interaction as "moving tail back, undoing partially-drained entries" (§6.4). Under the new forward-replay recovery model, the FreeList checkpoint restore returns post-checkpoint allocations to the free pool **as the input** to forward replay, not as a final state. The "undo" framing is loose and should be replaced with "restore snapshot for forward replay" semantics. ⚠️ Needs clarification.

### 3.2 Consistency with O3_Control_Spec.md

| Aspect | O3_Control_Spec | CL FreeList Spec | Status |
|--------|----------------|------------------|--------|
| FreeList role | "Pool of available physical registers. Allocates on Rename; reclaims on Commit. Per-class FIFO queues." (§1.4, §2.3) | Passive per-class FIFO queues, allocation by Rename, reclamation by Commit (§1, §3.1) | ✅ Consistent |
| FIP buffer location | Per-thread buffer "physically located in **Commit**" (§3.4) | "Per-thread `freeingInProgress` buffers and `squash_in_progress[]` flags live in Commit" (§1.3) | ✅ Consistent |
| FIP protocol | Three phases: Rename populates during walk → drain after walk completes (§3.4 Stages 1–3) | Three-phase flow described in §6.3, Commit drains to `cmt_fl_free_req_*` | ⚠️ Consistent but only describes fallback path; checkpoint path is missing |
| Allocation timing | Step 3 of Rename flow: allocate from FreeList (§3.1) | Combinational same-cycle allocation (§5.1) | ✅ Consistent |
| Reclamation timing | "prevPhysReg is freed back to the FreeList" at commit (§3.3 Step 3, §3.5) | Combinational push, visible N+1 (§5.2) | ✅ Consistent |
| Guard G1 | `newPhysReg != prevPhysReg` implicit in commit/squash flows | Explicitly stated in §4.2, §8.6 | ✅ Consistent |
| Squash recovery | Checkpoint restore + ROB walk + FIP drain (§3.4) | Checkpoint save/restore + FIP interaction described in §6.3–6.4 | ⚠️ CL spec needs to make explicit that ROB walk + FIP drain are the **fallback path**, while checkpoint restore + forward replay are the primary path |
| SMT | Shared free list, per-thread FIP (§2.3 description) | Shared FIFOs, no FreeList arbitration, per-thread FIP in Commit (§1.3) | ✅ Consistent |
| Rename stall for structural hazards | Rename checks FreeList free entries (§3.1 Step 1) | `fl_alloc_empty[]`/`fl_alloc_count[]` for stall check, Rename responsibility (§2.2, §4.1) | ✅ Consistent |
| `fe_branch_confidence_high[tid]` | (new) gating of checkpoint save | Not mentioned in CL spec | ❌ Missing |

**O3_Control_Spec gaps that affect FreeList:** The upper-level spec does not mention checkpoint save/restore signals or FIFO oversizing, but those are block-level details appropriately left to the block spec.

---

## 4. Hardware-Friendliness

### 4.1 Strengths

1. **Explicit signal-level interfaces:** All signals have defined width, direction, and timing. This is directly implementable.
2. **Registered state clearly identified:** head/tail/count as registers with combinational read paths aligns with standard hardware design.
3. **Compact checkpoint state:** Saving only head/tail/count (3 pointers per class per checkpoint) is area-efficient (~200 bits per slot).
4. **Combinational allocation response:** Matches single-cycle rename requirements; the allocated register feeds directly into RenameMap/Scoreboard/ROB in the same cycle.
5. **Per-class banking:** Independent FIFO per class (§3.1) naturally maps to per-class SRAM banks.
6. **No FSM in FreeList:** As a passive storage block, it minimizes control complexity.
7. **FIFO oversizing for checkpoint integrity:** The `NumPhysRegs[c] + MaxPushesBetweenCheckpoints` depth formula correctly addresses the circular-buffer wrap-around problem.
8. **Vectorized interfaces:** `MaxWidth × MaxDestRegs` slots match wide-issue pipeline requirements.
9. **Forward-replay recovery:** The checkpoint-restore-plus-forward-replay model avoids the need for backward-undo logic in the FreeList. The FreeList only needs to (a) snapshot on save, (b) restore pointers on restore, and (c) hand the restored free pool to Rename for forward re-allocation. This is simpler and more hardware-friendly than tracking per-instruction undo records.

### 4.2 Weaknesses

1. **Count update bug (§2.1):** The double-write on `count[c]` is a fundamental RTL coding error that would produce incorrect hardware.
2. **Timing ambiguity on same-cycle alloc+free:** The pseudocode doesn't clearly define how the same-cycle interaction works. A combined update section is needed.
3. **Per-class port requirements:** The worst-case requirement of `MaxWidth × MaxDestRegs` read AND write ports per class is not acknowledged with practical mitigation guidance (multi-pump, banking, serialization — gem5 spec §5.1 covers this). The CL spec mentions read-port serialization but omits write-port serialization.
4. **Checkpoint restore N+2 timing not addressed:** Assuming immediate availability after pointer restore ignores SRAM latency. Critical because forward replay reads from the restored FreeList immediately after restore.
5. **FIP depth ambiguity (§2.2):** The contradictory depth formula makes buffer sizing impossible without interpretation, even after re-scoping to the fallback path.
6. **No backpressure on reclamation interface:** While fire-and-forget is correct (§2.3: "No response channel exists"), the spec should explicitly note that Commit must never exceed per-class write port capacity (or accept that invalid data is written).
7. **Reset parallelism:** §4.5 says all classes loaded in parallel with independent write ports. This assumes per-class write ports during reset, which is acceptable but should be noted as an implementation requirement.
8. **Pre-rename capture timing not stated (new):** The checkpoint save must snapshot FreeList state BEFORE the trigger instruction's dest regs are allocated. The spec does not state the "Rename stalls → save → Rename resumes" ordering explicitly, leaving it ambiguous whether the save captures pre- or post-trigger-allocation state. This is critical for forward-replay correctness — the snapshot must be the pre-trigger state so that replay can re-allocate the trigger's dest regs from the restored pool.
9. **Branch confidence gating not modeled (new):** The `fe_branch_confidence_high[tid]` signal affects when checkpoint saves are issued (high-confidence conditional branches skip the save). The FreeList save interface must be triggered atomically with RenameMap's save whenever the save is enabled; the spec doesn't mention this gating condition.

---

## 5. Conciseness

### 5.1 Appropriate Content

The CL spec is focused and concise. It correctly:
- Defines only the FreeList block's responsibilities
- References sibling specs for external interfaces (Commit, Rename, RenameMap)
- Does not include gem5 C++ code references or changelog history
- Does not include gem5 deviation analysis (appropriate for CL spec)
- Has a clear hierarchical structure (Overview → Interfaces → Data Structures → Functionalities → Timing → Data Flows → Parameters → Constraints)

### 5.2 Missing Conciseness Issues

1. **No legacy functions:** ✅ The spec does not contain obsolete functions like `addRegs()` beyond its reset context.
2. **No change history/review log:** ✅ Unlike the gem5 spec (which has §9 changelog), the CL spec is clean.
3. **No unnecessary info:** ADR references (0002, 0003) are appropriate since they justify architectural decisions (registered save, FIP sizing).
4. **Minor redundancy:** The FIFO ordering property is stated in §3.1 (Properties bullet), §4.2 (indirectly), and §8.3 (constraint). This is acceptable redundancy for a spec.
5. **Forward reference to Commit spec for FIP:** The spec states FIP lives in Commit multiple times (§1.3, §6.3, §6.4); once is sufficient.
6. **Recovery model description (new gap):** The spec does not concisely state the three-phase recovery model (checkpoint restore → forward replay → optional FIP free collection for fallback only). A short paragraph in §6.3 orienting the reader to the primary vs. fallback path would help.

**Status:** ✅ Generally concise and focused. The spec does not carry legacy/gem5-history baggage.

---

## 6. Checkpoint/Squash Mechanism

### 6.1 Multiple Checkpoints (Required, Not Optional)

The CL spec supports multiple concurrent checkpoints, and this support is **mandatory for CL** (not deferred to RTL):

- `ckpt_head/c/tail/count[c][slot]` arrays with `NumCheckpoints` slots (§3.2).
- Globally unique slot IDs (no per-thread banking) — matches gem5 spec §2.4 (§3.2).
- `ckpt_valid[slot]` per slot to track occupied slots.

**Issues:**
- `ckpt_valid[slot]` is set on save (§4.3) but **never cleared**. The spec doesn't describe when a checkpoint slot is freed (invalidated). In practice, when a squash to checkpoint S occurs, all checkpoints younger than S should be invalidated. This is Rename's responsibility, but the spec should note that `ckpt_valid` can be cleared by Rename via an explicit mechanism (e.g., `fl_ckpt_invalidate` signal or implicit invalidation on restore of an older slot). (**Minor**)
- No `ckpt_seqNum` is stored in FreeList checkpoint state (gem5 spec §5.4 includes it, though it's arguably RenameMap/Rename metadata). The CL spec says slot IDs are globally unique and `ckpt_tid` is in RenameMap (§2.4). This is acceptable since FreeList doesn't need to know the sequence number — it just saves/restores by slot ID. ✅
- The spec does not state that **multiple checkpoints are required** for CL correctness, given that forward-replay recovery relies on having a checkpoint older than the squash point. If all checkpoints were exhausted, the fallback path would be required; the spec should state this dependency. (**Major, new**)

### 6.2 Checkpoint Save Atomicity and Pre-Rename Capture

The CL spec follows ADR 0003: registered 1-cycle save with Rename stalled during the save cycle (no renames, commits, or frees). This ensures:
- head/tail/count are stable (no concurrent modification) when captured
- FreeList and RenameMap observe identical state

The save captures head, tail, and count for all renameable classes — **not just head**, which is the critical correctness requirement identified in the gem5 spec (C++ bug that was fixed in the gem5 spec review cycle).

**Pre-rename capture (new requirement):** The FreeList state at save time must reflect the state **BEFORE** the trigger instruction's destination registers are renamed — i.e., before any FreeList allocation for the trigger instruction. The correct ordering is:

1. Rename detects a checkpoint-eligible instruction (conditional branch with low confidence, or other trigger).
2. **Rename stalls** (no allocations, no frees, no commits).
3. FreeList saves head/tail/count snapshot (registered, 1 cycle).
4. RenameMap saves its speculative map snapshot (registered, 1 cycle, same slot ID).
5. Rename resumes; the trigger instruction's dest regs are now allocated from the (unchanged) FreeList state, and the snapshot captures the pre-trigger state.

If the save captured the post-trigger state (after the trigger's dest regs were popped from the FreeList), the forward replay after restore would not be able to re-allocate the trigger's dest regs — they would already be missing from the snapshot's free pool. The spec must state this pre-rename-capture ordering explicitly.

**Branch confidence gating (new):** A new Frontend signal `fe_branch_confidence_high[tid]` indicates that the most recent branch prediction is high-confidence. Checkpoint save for conditional branches is **skipped** when confidence is high, conserving checkpoint slots for low-confidence branches where squashes are more likely. This affects the FreeList because the save interface must be triggered simultaneously with RenameMap's save (same slot ID, same cycle). The spec does not currently describe this gating; it should be added (likely with reference to the Frontend/Rename specs for the gating decision logic).

**Status:** ⚠️ Atomicity is correctly specified, but pre-rename capture ordering and branch-confidence gating are missing.

### 6.3 Checkpoint Restore Correctness (Forward-Replay Semantics)

The restore operation (§4.4) correctly writes all three pointer/counter fields from the checkpoint:

```
head[c]  <= ckpt_head[c][slot]
tail[c]  <= ckpt_tail[c][slot]
count[c] <= ckpt_count[c][slot]
```

Under the **forward-replay** recovery model (the correct CL semantics), this restore does the following:

- **head[c] restoration:** Returns all registers allocated *after* the checkpoint (by both surviving and squashed instructions) to the free pool — they are now between `ckpt_head[c]` and `tail[c]`, hence "free."
- **tail[c] restoration:** Removes registers that were freed (pushed to FreeList tail) *after* the checkpoint from the free pool — `tail` retreats to its checkpoint-time position, so any frees that happened between checkpoint and squash are no longer in the free set.
- **count[c] restoration:** Restores the free-pool size to its checkpoint-time value.

This snapshot is the **input** to forward replay, not a final state. The surviving instructions (`ckpt_seqNum < seqNum <= SQ`) are then replayed OLDEST→YOUNGEST via normal Rename flow, drawing new allocations from the restored free pool. The squashed instructions' `newPhysReg` are already in the free pool (returned by the head-retreat), so they do **NOT** need to be pushed to FIP — see §6.5.

The oversized circular buffer (§3.1) ensures that SRAM entries between `ckpt_head` and `ckpt_tail` have not been overwritten by wrap-around pushes. ✅

**Issues:**
- **Restore timing (N+1 vs N+2):** See §2.3 (Major). Critical because forward replay reads from the restored FreeList immediately after restore.
- **Missing stall during restore:** See §2.4 (Major, elevated).
- **"Undo" framing is misleading:** §6.3 currently says restore "undoes allocations" and "undoes frees." Under forward-replay semantics, the restore *returns post-checkpoint allocations to the free pool* (not "undoes" them — the allocations still happened, the registers are just available again) and *removes post-checkpoint frees from the free pool* (the frees still happened, they're just not in the free set anymore). The spec should reframe this as "snapshot restore for forward replay."

### 6.4 Cooperation with RenameMap Checkpoints

The CL spec correctly specifies:
- Atomic save: `fl_ckpt_save_valid` and `rmap_ckpt_save_valid` asserted in the same cycle with the same slot ID (§2.4).
- Atomic restore: simultaneous assertion of restore signals (§2.4).
- Distributed checkpoint ownership: FreeList owns `ckpt_head/tail/count/valid`; RenameMap owns `ckpt_map/seqNum/tid/valid` (§2.4).

This is a clean separation that matches the gem5 spec §2.11 and §3.6.

**Checkpoint interface signals to verify (per spec §2.4 + §3.2):**
- `fl_ckpt_save_valid` + `rmap_ckpt_save_valid` (same cycle, same slot ID) ✅
- `fl_ckpt_save_id` (slot ID) ✅
- `fl_ckpt_save_done` (1-cycle response) ✅
- `fl_ckpt_restore_valid` + `rmap_ckpt_restore_valid` (same cycle, same slot ID) ✅
- `fl_ckpt_restore_id` (slot ID) ✅
- `fl_ckpt_restore_done` (1-cycle response) ✅
- `ckpt_head[c][slot]`, `ckpt_tail[c][slot]`, `ckpt_count[c][slot]` (per-class per-slot storage) ✅
- `ckpt_valid[slot]` (valid bit, managed by Rename) ✅ — but clearing lifecycle is unspecified (see §6.1)

**Status:** ✅ Correctly specified, with the caveat that the `ckpt_valid` clearing mechanism needs definition.

### 6.5 FIP Interaction with Checkpoint Restore (Re-scoped)

#### Checkpoint-restore path (primary)

On a superseding squash that uses checkpoint restore:

1. **FIP buffer is cleared (combinational).** The buffer lives in Commit, so FreeList only observes the resulting absence of `cmt_fl_free_req_*` drain traffic.
2. **Checkpoint restore:** FreeList head/tail/count restored to checkpoint state.
   - Registers allocated after the checkpoint (by both surviving and squashed instructions) are returned to the free pool (head retreats).
   - Registers freed after the checkpoint are removed from the free pool (tail retreats).
3. **Forward replay:** Surviving instructions (`ckpt_seqNum < seqNum <= SQ`) are replayed OLDEST→YOUNGEST, re-applying `setEntry(arch, newPhysReg)` via normal Rename flow. Their dest regs are allocated from the restored free pool. **The FreeList is touched only via normal allocation traffic during this phase.**
4. **Free collection (NOT needed on this path):** Squashed instructions' `newPhysReg` are already in the free pool courtesy of checkpoint restore (because all squashed instructions satisfy `seqNum > SQ > ckpt_seqNum`, i.e. they were renamed *after* the checkpoint, and head retreated past their allocations). Therefore, FIP free collection is **bypassed** on the checkpoint-restore path.

The clear-before-restore ordering in §6.4 is correctly specified as combinational clear before 1-cycle restore. The rationale (preventing double-counting from re-walked entries) is preserved.

#### No-checkpoint fallback path

When no usable checkpoint exists (e.g., all checkpoint slots are exhausted, or the squash point predates the oldest checkpoint), the fallback path is the **pure ROB walk**:

1. Rename walks the ROB from the squash point toward the tail.
2. For each squashed instruction with `newPhysReg != prevPhysReg`:
   - `setEntry(arch_reg, prevPhysReg)` (RenameMap restore)
   - `scoreboard.setReg(newPhysReg)`
   - **`cmt_fip_write_*(newPhysReg)` — push `newPhysReg` to FIP**
3. After `rob_squash_walk_done`, Commit drains FIP through `cmt_fl_free_req_*` (strict priority: commit frees > FIP drain).

This is the only path on which FIP free collection is required. The C2, M4, and M5 issues are scoped to this path.

#### Implications

- The FIP buffer sizing (C2) only needs to bound the no-checkpoint fallback path.
- The SMT FIP drain arbitration (M4) only applies to the fallback path.
- The FIP drain start timing (M5) only applies to the fallback path.
- However, the spec must explicitly state that the fallback path exists and is the only consumer of FIP free collection. Currently §6.3 describes FIP drain as if it applies to all squashes.

**Status:** ⚠️ The checkpoint-restore path is correctly described in §6.4, but the FIP-bypass-on-checkpoint semantics and the explicit fallback-path scoping are missing.

### 6.6 FIFO Allocation and Reclamation Timing

**Commit-time freeing:**
- §4.2: Push is combinational in cycle N.
- §5.2: Registers visible N+1 (count updated, fl_alloc_empty/count updated at next clock edge).
- This matches gem5 spec §4.2 and gives correct 1-cycle delay. ✅
- Optional combinational bypass is mentioned (§4.2) as a permitted optimization, matching gem5 spec §4.2. ✅

**Squash-time freeing (FIP drain, fallback path only):**
- §6.3 describes drain happening after ROB walk completes.
- §8.8 specifies strict priority: commit frees > FIP drain.
- **Issue:** Exact N+1 start timing for drain is not specified (gem5 spec §2.5 Phase 3 explicitly says "Drain begins in the cycle following `rob_squash_walk_done` assertion (registered timing)"). This is needed to avoid a same-cycle race where FIP entries are drained in the same cycle `rob_squash_walk_done` is asserted (when `squash_in_progress[tid]` may still be set). (**Major**, fallback path only)
- **Issue:** The drain cadence ("every cycle when `!squash_in_progress[tid]` and buffer non-empty") is not explicitly stated in the CL spec (it's implicit). Adding a brief statement would clarify. (**Minor**)

**Status:** ⚠️ Mostly correct with timing detail omissions, all scoped to the fallback path.

### 6.7 No Use-After-Free Guarantee

The CL spec states the FIP three-phase protocol as a Commit-level mechanism and asserts (§8.9): "A physical register must not be allocated until all in-flight instructions that may read it have drained from IEW. The FIP three-phase protocol guarantees this for squashed registers."

Under the new model, this guarantee is provided by:
- **Checkpoint-restore path:** The restored FreeList free pool includes registers that were allocated by squashed instructions. These registers are safe to re-allocate because the squash has already invalidated the squashed instructions' mappings (RenameMap restore is atomic with FreeList restore). IEW drain is handled by the squash pipeline (squashed instructions are marked in ROB and never reach writeback).
- **No-checkpoint fallback path:** The FIP three-phase protocol provides the guarantee as before.

This correctly identifies the safety requirement and delegates the guarantee to the appropriate mechanism per path. ✅

---

## 7. Issues Found

### Critical Issues

| ID | Severity | Location | Description |
|----|----------|----------|-------------|
| C1 | **Critical** | §4.1 (lines 151–153) and §4.2 (lines 178–180) | **Count register double-write bug.** Allocation and reclamation pseudocode independently read the registered `count[c]` and each writes a new value. When both occur in the same cycle, the second write overwrites the first, producing `count = prev_count + pushes` or `count = prev_count − pops` instead of the correct `count = prev_count + pushes − pops`. This corrupts the free register count over time. |
| C2 | **Critical** | §7 (line 347), §8.7 (line 359), §6.4 (line 325) | **FIP buffer depth contradiction (re-scoped to no-checkpoint fallback path).** §7 and §8.7 specify `2 × SquashWidth × MaxDestRegs` (≈64 entries) citing "streaming-drain with back-pressure per ADR 0002", while §6.4 bounds it at `ROBSize × MaxDestRegs` (≈1024 entries). No backpressure/walk-throttling mechanism is specified. With checkpoint-based recovery, FIP free collection is bypassed on the primary path; however, the no-checkpoint fallback path still requires the worst-case bound, and the streaming/backpressure claim is still unproven. The 64-entry buffer will overflow on a full-ROB squash on the fallback path. Spec must also explicitly state the FIP-bypass-on-checkpoint semantics. |

### Major Issues

| ID | Severity | Location | Description |
|----|----------|----------|-------------|
| M1 | **Major** | §4.4 (line 215), §5.3b (line 262) | **Checkpoint restore register availability at N+1 is incorrect for SRAM-based FIFOs.** After pointer restore at rising edge N→N+1, FIFO SRAM read requires a cycle; data is available at N+2. Specifying N+1 will cause allocation of stale register IDs if implemented with registered-output SRAM. Critical under the forward-replay model because surviving-instruction replay reads allocations from the restored FreeList immediately after restore. |
| M2 | **Major** (elevated) | §2.4, §4.4 | **Rename stall during checkpoint restore not specified.** §2.4 mandates Rename stall during save but not during restore. Concurrent allocation during pointer restore would corrupt FIFO state. **Elevated** because checkpoints are now mandatory for CL and the restore path is on the critical path of every checkpoint-based squash recovery. Must add: Rename is stalled from `fl_ckpt_restore_valid` through `fl_ckpt_restore_done` (and through N+2 per M1). |
| M3 | **Major** | §4.2, §2.3 | **Per-class write port limits for reclamation not addressed.** §4.1 mentions read-port serialization is Rename's responsibility for allocation, but no equivalent discussion exists for reclamation write ports. When multiple reclamation slots target the same class and exceed write ports, either Commit must serialize or FreeList must have sufficient ports. Spec should state Commit's responsibility or require sufficient ports. |
| M4 | **Major** (fallback-only) | §1.3, §8.8 | **SMT FIP drain thread arbitration policy not specified (no-checkpoint fallback path).** When multiple threads have non-empty FIP buffers (Phase 3 of the fallback path), Commit must select which thread to drain. No policy (round-robin recommended), no starvation-freedom requirement is stated. Gem5 spec §2.10.4 provides this. |
| M5 | **Major** (fallback-only) | §6.3 | **FIP drain start timing not explicitly specified (no-checkpoint fallback path).** Should state: "Drain begins in the cycle following `rob_squash_walk_done` assertion (registered timing)." Without this, an implementer might start draining combinationally in the same cycle `rob_squash_walk_done` is asserted, when `squash_in_progress[tid]` has not yet been cleared. |
| M6 | **Major** (new) | §2.4, §4.3 | **Checkpoint save pre-rename capture ordering not specified.** The save must snapshot FreeList state BEFORE the trigger instruction's dest regs are allocated. Spec doesn't state the "Rename stalls → save → Rename resumes" ordering, leaving ambiguous whether the snapshot is pre- or post-trigger-allocation. Critical for forward-replay correctness. |
| M7 | **Major** (new) | §2.4 | **`fe_branch_confidence_high[tid]` gating of checkpoint save not described.** New Frontend signal: checkpoint save for conditional branches is skipped when confidence is high. FreeList save must be triggered atomically with RenameMap save whenever enabled. Spec must reference the gating decision and state the atomicity requirement. |
| M8 | **Major** (new) | §6.3, §6.4 | **Forward-replay recovery model and FIP-bypass-on-checkpoint not stated.** Spec describes restore as "undo" and FIP as always-on. Should reframe as: checkpoint restore returns post-checkpoint allocations to the free pool as the INPUT to forward replay; FIP free collection is bypassed on the checkpoint-restore path and only required for the no-checkpoint fallback. |

### Minor Issues

| ID | Severity | Location | Description |
|----|----------|----------|-------------|
| m1 | **Minor** | §4.3 | **`fl_ckpt_save_done` generation not shown in pseudocode.** The save pseudocode captures head/tail/count but doesn't show `fl_ckpt_save_done` being asserted one cycle later. Should show a registered version of `fl_ckpt_save_valid` driving `fl_ckpt_save_done`. |
| m2 | **Minor** | §4.5 | **Reset doesn't cross-reference FIP/squash flag clearing.** §4.5 correctly says FIP is in Commit and reset focuses on FreeList state, but a brief note that Commit resets its own FIP/squash state would prevent confusion. |
| m3 | **Minor** | §6.3 (lines 308–309) | **`cmt_fip_write_*` interface referenced but not defined.** The spec says "see Rename_Block_Spec.md §1.8 and Commit_Block_Spec.md §1.5" but doesn't summarize the signals. Adding a brief signal summary (valid[], phys_reg[], thread_id) would improve readability. |
| m4 | **Minor** | §3.2, §4.3 | **Checkpoint slot invalidation lifecycle not specified.** `ckpt_valid[slot]` is set on save but no mechanism for clearing it is described (Rename-managed invalidation when a checkpoint is overwritten or committed past). Should note Rename manages slot deallocation. |
| m5 | **Minor** | §4.5 | **Two-phase initialization not fully described.** Spec says FreeList init before RenameMap init but doesn't mention that RenameMap init consumes `NumArchRegs[c]` registers per class, resulting in `count[c] = NumPhysRegs[c] − NumArchRegs[c]` post-init. Gem5 spec §2.8.1 describes this. |
| m6 | **Minor** | §2.2 (line 70) | **`fl_alloc_count[]` uniform width not justified.** Spec says width is `ceil(log2(NumPhysRegs_max + 1))` per class (uniform). Should note this is for interface routing simplicity, with unused upper bits zero for smaller classes. Gem5 spec §3.1.3 explains this. |

---

## 8. Recommendations

### 8.1 Critical Fixes (Required Before Implementation)

1. **Fix count update logic (C1):** Restructure §4.1 and §4.2 to compute a single unified count update:
   ```
   // Compute pops and pushes per class first
   for c in 0..NumRenameableRegClasses-1:
       num_pops[c]   = 0
       num_pushes[c] = 0

   // Process allocations
   ...
   for each valid alloc slot: num_pops[c]++
   ...

   // Process reclamations
   ...
   for each valid free slot: num_pushes[c]++
   ...

   // Commit all state updates atomically
   for c in 0..NumRenameableRegClasses-1:
       head[c]  = (head[c] + num_pops[c])   % depth[c]
       tail[c]  = (tail[c] + num_pushes[c]) % depth[c]
       count[c] = count[c] + num_pushes[c] - num_pops[c]
   ```

2. **Resolve FIP depth contradiction and re-scope to fallback path (C2):** Adopt `FreeInProgressBufDepth = ROBSize × MaxDestRegs` as the default safe value for the no-checkpoint fallback path, matching the gem5 spec. Remove the `2 × SquashWidth × MaxDestRegs` formula unless ADR 0002 is reviewed and a complete backpressure specification is added (near-full threshold, backpressure signals, walk stall protocol). Add an explicit statement in §6.3 and §6.4 that FIP free collection is bypassed on the checkpoint-restore path.

### 8.2 Major Fixes (Required Before Implementation)

3. **Fix restore availability timing (M1):** Update §4.4 and §5.3b to state that restored registers are available at N+2 (with SRAM read explanation), or qualify N+1 as achievable only with combinational (unregistered) SRAM outputs.

4. **Add restore stall requirement (M2, elevated):** Add to §2.4 and §4.4: "Rename is stalled from `fl_ckpt_restore_valid` through `fl_ckpt_restore_done` (and through N+2 per SRAM read latency), consistent with the save stall requirement, to prevent FIFO state corruption during pointer restoration." The stall is mandatory because checkpoints are required for CL.

5. **Add reclamation write-port discussion (M3):** Add to §4.2 a paragraph on per-class write port limits, stating that Commit is responsible for not exceeding per-class write ports (mirroring the read-port serialization discussion in §4.1), or require `MaxWidth × MaxDestRegs` write ports per class.

6. **Add SMT FIP drain arbitration (M4, fallback-only):** Add to §1.3 or §8.8: "When multiple threads have non-empty FIP buffers on the no-checkpoint fallback path and `!squash_in_progress[tid]`, Commit must select which thread to drain using a starvation-free arbitration policy (round-robin recommended)."

7. **Specify FIP drain start timing (M5, fallback-only):** Add to §6.3: "Drain begins in the cycle following `rob_squash_walk_done` assertion (registered timing): the `squash_in_progress[tid]` flag is cleared at the rising edge of the walk-done cycle, and drain logic evaluates the flag combinationally in the next cycle."

8. **Specify pre-rename capture ordering (M6, new):** Add to §2.4 and §4.3: "Checkpoint save must capture FreeList state BEFORE the trigger instruction's destination registers are allocated. The required ordering is: (1) Rename detects a checkpoint-eligible instruction, (2) Rename stalls (no allocs/frees/commits), (3) FreeList saves head/tail/count (registered), (4) RenameMap saves its map (registered, same slot ID), (5) Rename resumes; the trigger's dest regs are then allocated from the unchanged FreeList, with the snapshot capturing the pre-trigger state for forward replay."

9. **Add branch confidence gating (M7, new):** Add to §2.4 a reference to `fe_branch_confidence_high[tid]` (defined in Frontend/Rename specs): "Checkpoint save for conditional branches is skipped when `fe_branch_confidence_high[tid]` is asserted, conserving checkpoint slots for low-confidence branches. When a save is enabled, `fl_ckpt_save_valid` and `rmap_ckpt_save_valid` must be asserted in the same cycle with the same slot ID; the FreeList save interface has no awareness of the gating decision — it simply responds to whatever `fl_ckpt_save_valid` it receives."

10. **Reframe recovery model as forward replay (M8, new):** Update §6.3 and §6.4 to describe:
   - **Primary path (checkpoint restore + forward replay):** Phase 1 — checkpoint restore returns post-checkpoint allocations to the free pool (atomic with RenameMap); Phase 2 — surviving instructions replayed OLDEST→YOUNGEST via normal Rename flow, drawing allocations from the restored free pool; Phase 3 — FIP free collection is **bypassed** (squashed instructions' `newPhysReg` are already in the free pool courtesy of head retreat).
   - **Fallback path (no usable checkpoint):** Pure ROB walk with FIP free collection as previously specified.
   Replace the "undo allocations / undo frees" framing in §6.3 with "snapshot restore for forward replay."

### 8.3 Minor Improvements (Recommended)

11. Add `fl_ckpt_save_done` generation to §4.3 pseudocode.
12. Add a cross-reference note in §4.5 that Commit's reset clears FIP buffers and squash flags.
13. Add a brief summary of the `cmt_fip_write_*` interface signals in §6.3 or a dedicated interface subsection.
14. Add a note in §3.2 that `ckpt_valid[slot]` is cleared by Rename when a checkpoint slot is deallocated (committed past or overwritten).
15. Expand §4.5 to describe the two-phase initialization: after Phase A (FreeList load, count=NumPhysRegs), Phase B (RenameMap init) consumes NumArchRegs registers per class.
16. Add a brief justification for uniform `fl_alloc_count[]` width in §2.2.

### 8.4 Additional Recommendations

17. **Add per-class port requirements summary:** Consider adding a table or subsection summarizing the required read/write ports per class (similar to gem5 spec §5.5.2), with recommended multi-pump or banking strategies.
18. **Clarify checkpoint save_done timing in §5.3a:** The table shows `fl_ckpt_save_done` in N+1. Confirm this means done is a registered pulse asserted one cycle after the save request (consistent with restore_done).
19. **Consider adding a combined alloc+free timing diagram:** A cycle-accurate waveform showing same-cycle allocation and reclamation with correct count update would help implementers.
20. **Add a checkpoint-slot-exhaustion note (new):** State that if all `NumCheckpoints` slots are occupied when a save is requested, the recovery must fall back to the no-checkpoint path. This makes explicit the dependency between checkpoint slot count and the FIP fallback requirement.
