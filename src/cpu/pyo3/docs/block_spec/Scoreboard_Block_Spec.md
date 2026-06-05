# Scoreboard — Block-Level Specification

**Block:** Scoreboard (Physical Register Readiness Tracker)
**Scope:** Tracks which physical registers have valid data, enabling correct out-of-order dispatch and wakeup
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.12, 3.3.3, 3.3.6, 3.3.10)

---

## 1. Block Overview

The Scoreboard is a centralized readiness tracker for all physical registers in the O3 pipeline. It maintains a single ready-bit per physical register, indexed by flat physical register ID. The block supports three operations:

- **`setReg(phys_reg)`** — Mark a register as ready. Driven by Writeback (result available) and Rename squash recovery (restore architectural state).
- **`unsetReg(phys_reg)`** — Mark a register as not-ready (busy). Driven by Rename when a destination physical register is allocated for a writing instruction.
- **`getReg(phys_reg)`** — Query whether a register is ready. Driven by Rename (source operand readiness, WAW hazard detection) and IQ (dispatch-time dependency initialization).

**Pipeline role:** The Scoreboard exists because out-of-order execution decouples register allocation (Rename) from result production (Writeback). After Rename allocates a destination physical register, the register is busy until the producing instruction completes Writeback. Without a readiness tracker, subsequent instructions could read stale data from a physical register whose producer has not yet written its result. The Scoreboard provides this tracking with a single bit per physical register — a compact, O(1)-query structure that enables Rename to detect source-operand readiness and WAW hazards, and the IQ to initialize its dependency graph at dispatch time. The IQ maintains its own internal `regScoreboard` shadow for scheduling decisions (see Section 3.6), but the main Scoreboard is the authoritative readiness source for Rename and dispatch-time IQ initialization.

All three operations short-circuit for `isAlwaysReady()` registers (Section 2.3). Instructions with zero destination registers (e.g., NOPs) never assert `unsetReg` or `setReg` signals for the Scoreboard.

For the gem5 software model, see [scoreboard.hh](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh) and [scoreboard.cc](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc). Inter-stage ordering is handled by the TimeBuffer scheduling model; a hardware implementation must provide explicit write-port arbitration (Section 2.5).

---

## 2. Detailed Functionality

### 2.1 Data Structure

The Scoreboard is a flat array of ready bits:

```
regScoreBoard : bit [NumPhysRegs]    // indexed by flatIndex
```

The array covers **all** physical register classes (renameable + misc), using the unified flat index space:

```
[IntRegs 0..N_int-1] [FloatRegs 0..N_float-1] [VecRegs 0..N_vec-1]
[VecElemRegs 0..N_vecelem-1] [VecPredRegs 0..N_vecpred-1]
[MatRegs 0..N_mat-1] [CCRegs 0..N_cc-1] [MiscRegs 0..N_misc-1]
```

The flat index is the same one used by `PhysRegId::flatIndex()` — see [reg_class.hh:493-494](file:///home/cp/gem5/src/cpu/reg_class.hh#L493-L494).

**`NumPhysRegs` derivation:**

```
NumPhysRegs = Σ(NumPhysRegs_class)  for class ∈ {IntReg, FloatReg, VecReg,
              VecElem, VecPred, MatReg, CCReg, MiscReg}
```

Where `NumPhysRegs_class` for renameable classes equals the per-class physical register count, and `NumPhysRegs_MiscReg` equals the number of misc registers. See parent spec Section 2.12 for the full register class breakdown.

**Initialization:** All entries are set to `true` (ready) at construction ([scoreboard.cc:40](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc#L40)). This is the authoritative reset state — see Section 2.7 for the hardware reset protocol and consistency requirements with PhysRegFile. **Implication for free (unallocated) registers:** Because the array initializes to all-`true` and only `unsetReg` (called at allocation time by Rename) can set an entry to `false`, a free physical register that has never been allocated will always return `true` (ready) from `getReg()`. This is correct behavior — free registers are not referenced by any instruction until allocated by Rename, at which point `unsetReg` marks them busy. A hardware implementation must initialize all entries to `true` (not `false`) to preserve this invariant.

**C++ storage class:** The C++ implementation uses `std::vector<bool>` ([scoreboard.hh:75](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L75)), which is a packed bit-vector specialization in libstdc++/libc++ (proxy references, bit-packed storage). A hardware implementation should **not** replicate this packing — use a flat bit array or a dedicated register file, not word-oriented storage. The C++ packing is an implementation detail of the simulation model.

**Bounds checking:** The C++ code includes `assert(phys_reg->flatIndex() < numPhysRegs)` in all three operations ([scoreboard.hh:105](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L105), [scoreboard.hh:122](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L122), [scoreboard.hh:142](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L142)). These are debug-only assertions — in a hardware implementation, the flat index is always valid because it is produced by the Rename/Writeback/Squash logic which operates on allocated physical registers. A hardware implementation may omit bounds checking for area/timing efficiency, or include it as a debug assertion that fires an error interrupt if an out-of-range index is detected. The `numPhysRegs` member ([scoreboard.hh:78](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L78)) is only used by these `assert()` calls — it is dead in release builds (`NDEBUG` defined), with `GEM5_CLASS_VAR_USED` suppressing the unused-variable warning. A hardware implementation does not need to store `numPhysRegs` at all; the fixed array size is implicit in the hardware structure.

### 2.2 Core Operations

#### 2.2.1 `setReg(phys_reg)` — Mark Ready

```
if phys_reg.isAlwaysReady():
    return                              // short-circuit: no storage write
regScoreBoard[phys_reg.flatIndex()] ← true
```

**Callers:**

| Caller | Signal | Context |
|--------|--------|---------|
| Writeback | `wb_sb_set_req_valid[wbWidth × MaxDestRegs]` | Result written to PhysRegFile; dependent instructions can now read this register. Gated by pinned-writes counter and writeback preconditions — see Section 2.4. |
| Rename (squash recovery) | `sq_sb_set_req_valid[SquashWidth × MaxDestRegs]` | Restores readiness for squashed mappings. The target register is the squashed instruction's `newPhysReg` (the speculative mapping being rolled back), **not** `prevPhysReg` — see Section 3.4. For renameable registers this is redundant (unreachable until recycled); for non-`isAlwaysReady()` misc registers it is the only recovery mechanism — see Section 2.3. The top-level spec (Section 2.12) notes that gem5 unconditionally calls `setReg` for every squashed register; a hardware implementation **must** filter this to save write-port bandwidth — see Section 3.4 for the required filtering. |

**Source:** [scoreboard.hh:L112-L128](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L112-L128).

#### 2.2.2 `unsetReg(phys_reg)` — Mark Busy

```
if phys_reg.isAlwaysReady():
    return                              // short-circuit: no storage write
regScoreBoard[phys_reg.flatIndex()] ← false
```

**Caller:**

| Caller | Signal | Context |
|--------|--------|---------|
| Rename | `sb_unset_req_valid[MaxRenameWidth × MaxDestRegs]` | Destination register allocated for a writing instruction. Subsequent `getReg()` queries for this register will return `false` until writeback calls `setReg()`. |

**Source:** [scoreboard.hh:L132-L148](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L132-L148).

#### 2.2.3 `getReg(phys_reg)` — Query Readiness

```
if phys_reg.isAlwaysReady():
    return true                         // short-circuit: no storage read
return regScoreBoard[phys_reg.flatIndex()]
```

**Callers:**

| Caller | Signal Pair | Context |
|--------|-------------|---------|
| Rename (source readiness) | `sb_rename_query_valid[MaxRenameWidth × MaxSrcRegs]` / `sb_rename_query_ready[MaxRenameWidth × MaxSrcRegs]` | Source operand readiness check at rename time. Populates `_readySrcIdx` in the DynInst bundle — see [rename.cc:1099-1113](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099-L1113). |
| Rename (WAW hazard) | `sb_rename_query_valid[MaxRenameWidth × MaxSrcRegs]` / `sb_rename_query_ready[MaxRenameWidth × MaxSrcRegs]` | Destination register WAW hazard detection for non-serializing misc registers. If the previous physical mapping for a destination misc register is still busy, the instruction is serialized before rename — see [rename.cc:1195-1201](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1195-L1201). **WAW queries are multiplexed onto the same read ports as source readiness checks** — the `sb_rename_query_*` signals carry both source readiness and WAW hazard queries in the same cycle. For ISAs with non-serializing misc registers (e.g., ARM), this adds up to `MaxRenameWidth × MaxDestRegs` additional Scoreboard reads per cycle on top of the `MaxRenameWidth × MaxSrcRegs` source readiness reads. See Section 2.6.2 for the impact on read port requirements. |
| IQ | `sb_query_valid[MaxDispatchWidth × MaxSrcRegs]` / `sb_query_ready[MaxDispatchWidth × MaxSrcRegs]` | One-time readiness initialization at dispatch time (subsequent readiness tracking uses the IQ's internal shadow — see Section 3.6). The IQ uses this to initialize its internal dependency graph — see parent spec Section 3.3.6. |

**Source:** [scoreboard.hh:L95-L108](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95-L108). Note: `getReg()` is declared `const` in C++ ([scoreboard.hh:95](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95)), confirming it is a read-only operation with no side effects. A hardware implementation need not worry about read side-effects on the Scoreboard storage.

### 2.2.4 Register Readiness Lifecycle

The three core operations form a lifecycle for each physical register's Scoreboard entry. This section traces the full lifecycle including the squash recovery reversal — the case where `unsetReg` (marking busy at allocation) is undone by `setReg` (marking ready during squash recovery) for the same register.

**Normal path (no squash):**

```
Cycle N:   unsetReg(p12)     — Rename allocates p12 as destination → busy
Cycle N+1: getReg(p12)=false — IQ dispatch-time query: source not ready
Cycle N+4: setReg(p12)       — Writeback completes → ready
```

**Squash recovery path:**

```
Cycle N:   unsetReg(p12)     — Rename allocates p12 as destination → busy
Cycle N+2: setReg(p12)       — Rename squash recovery: allocation rolled back → ready
           (same cycle as squash detection; same-cycle bypass visible to Rename reads)
```

In the squash recovery path, `setReg` is called on the **same physical register** (`newPhysReg`) that was marked busy by `unsetReg` at allocation. This reversal restores the register to ready because the squashed allocation is being rolled back — the producing instruction will never write back, so the register's previous data (from its prior producer) remains valid. The C++ code confirms this at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976): `scoreboard->setReg(hb_it->newPhysReg)` is called unconditionally for every squashed register during `doSquash()`.

**Per-class effect of squash recovery setReg:**

| Register Class | Effect of Squash Recovery `setReg` | Rationale |
|----------------|-------------------------------------|-----------|
| Renameable (Int, Float, Vec, etc.) | **Redundant** — register is unreachable until recycled | The physical register is not referenced by any live instruction after squash; it will be marked busy on next allocation regardless |
| Misc (serializing, `isAlwaysReady()=true`) | **No effect** — short-circuits before storage access | `setReg` returns immediately for always-ready registers |
| Misc (non-serializing, `isAlwaysReady()=false`) | **Required** — restores readiness | The register uses a fixed architectural mapping and may be re-referenced as a source after squash; without `setReg`, it would remain busy indefinitely |

See Section 3.4 for the squash recovery interface signals and Section 7.3 for the per-ISA analysis of which misc registers are non-serializing.

**Per-register state machine:** Each Scoreboard entry is an independent two-state machine. Transitions are driven solely by `setReg` and `unsetReg` operations on that entry — there is no global Scoreboard state.

```
                              unsetReg(p)
                                │
                                ▼
        ┌──────────────────────────────────────┐
        │            regScoreBoard[p]          │
        │                                      │
        │   ┌──────────┐         ┌──────────┐  │
        │   │  ready   │◄──setReg┤   busy   │  │
        │   │  (true)  │         │  (false) │  │
        │   └──────────┘         └──────────┘  │
        │       │     ▲                │        │
        │       │     │                │        │
        │       │     └──setReg────────┘        │
        │       │       (squash recovery)       │
        │       │                               │
        │       │  getReg → true                │
        │       │  getReg → false               │
        └──────────────────────────────────────┘
```

The squash recovery `setReg` arrow from `busy` back to `ready` represents the `unsetReg`→`setReg` reversal documented in the squash recovery path above. This is the only transition that can move an entry from `busy` to `ready` without a writeback completing — it restores the register to its pre-allocation state.

### 2.3 `isAlwaysReady()` Short-Circuit

All three Scoreboard operations check `phys_reg.isAlwaysReady()` before accessing the storage array. If the check returns `true`, the operation short-circuits:

- `setReg` / `unsetReg`: No write to storage.
- `getReg`: Always returns `true` without reading storage.

**Resolution chain:** `PhysRegId::isAlwaysReady()` → `RegClass::isSerializing(RegId)` → `RegClassOps::serializing(RegId)` → default: `!RegId.isRenameable()`. Source: [reg_class.hh:488-491](file:///home/cp/gem5/src/cpu/reg_class.hh#L488-L491).

**Per-class behavior summary:**

| Register Class | Renameable | `isAlwaysReady()` | Scoreboard Entry |
|----------------|------------|-------------------|------------------|
| IntReg | Yes | `false` | **Active** — set/unset/get operate on storage |
| FloatReg | Yes | `false` | **Active** — set/unset/get operate on storage |
| VecReg | Yes | `false` | **Active** — set/unset/get operate on storage |
| VecElemReg | Yes | `false` | **Active** — set/unset/get operate on storage |
| VecPredReg | Yes | `false` | **Active** — set/unset/get operate on storage |
| MatReg | Yes | `false` | **Active** — set/unset/get operate on storage |
| CCReg | Yes | `false` | **Active** — set/unset/get operate on storage |
| MiscRegClass (default, serializing) | No | `true` | **Bypassed** — all ops short-circuit |
| MiscRegClass (non-serializing ISA override) | No | `false` | **Active** — must track readiness |

The default `serializing()` returns `!id.isRenameable()`, so all misc registers are serializing by default. ISA-specific overrides can change this for individual misc registers — see Section 7 for per-ISA analysis.

**Hardware implication:** For `isAlwaysReady() == true` registers, the Scoreboard storage entry exists but is never read or written. A hardware implementation may either (a) include the entry and gate access with the `isAlwaysReady` check (gem5's approach), or (b) exclude these registers from the storage entirely and resolve readiness in the combinational `isAlwaysReady` bypass path. Option (b) saves storage bits but requires the flat-index mapping to account for the gap.

**Note on `isAlwaysReady` visibility:** The `isAlwaysReady` check is entirely internal to the Scoreboard. Consumers (Rename, IQ) only see the final `ready`/`not-ready` result via `sb_rename_query_ready` or `sb_query_ready` — they do not need to know whether the result came from the `isAlwaysReady` bypass or the storage array. The internal `is_always_ready` LUT signal (Section 7.4) is not exposed as an interface signal.

**SRAM savings estimate (option b) — Not Recommended for typical configurations:** For x86/RISC-V, all misc registers are always-ready — option (b) eliminates the entire MiscReg Scoreboard range (64–256 bits typical). For ARM, only the non-serializing subset of misc registers needs storage; the serializing majority can be omitted. However, the savings are modest in absolute terms (tens to hundreds of bits out of ~1 Kb total) and are outweighed by the cost of a remapping table from flat index to compressed Scoreboard index, which adds decode logic on both the read and write paths (see remapping table analysis below). For configurations where `NumPhysRegs` ≤ 1024, option (a) is simpler and the area savings of option (b) are unlikely to justify the added index translation complexity.

**Remapping table structure (option b):** If option (b) is chosen, the remapping table is a read-only lookup structure that maps each flat physical register index to a compressed Scoreboard index (or a special "always-ready" sentinel). The table has `NumPhysRegs` entries, each `ceil(log2(NumActiveRegs + 1))` bits wide (where `NumActiveRegs` is the number of non-always-ready registers, and the +1 accounts for the sentinel value). For a 4-wide ARM configuration: `NumPhysRegs = 672`, `NumActiveRegs ≈ 608`, so each entry is `ceil(log2(609)) = 10` bits, and the table is `672 × 10 = 6720 bits` — approximately 8× larger than the Scoreboard bits saved (64 bits for MiscReg). This confirms that option (b) is not area-efficient for typical configurations; it is only justified when the always-ready register count is large relative to the total, or when the per-bank port reduction is critical. The table is static (fused at synthesis time based on the target ISA) and can be implemented as a ROM.

### 2.4 Pinned-Writes Gating and Writeback Preconditions (Writeback Path)

> **Boundary note:** The following describes IEW-internal logic that determines when `wb_sb_set_req_valid` is asserted. The Scoreboard only receives the gated valid signal — it has no knowledge of the pinned-writes counter or writeback preconditions. This context is provided to explain the conditions under which the Scoreboard's write port is exercised.

The Scoreboard's `setReg()` is **not** called directly by the writeback stage for every completing instruction. The writeback path gates the `wb_sb_set_req_valid` signal on two sets of conditions:

**Writeback preconditions** (from [iew.cc:1405-1406](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1405-L1406)):

1. Instruction must be **non-squashed** (`!inst->isSquashed()`)
2. Instruction must have **executed** (`inst->isExecuted()`)
3. Instruction must have **no fault** (`inst->getFault() == NoFault`)

Only when all three preconditions are satisfied does writeback proceed to check the pinned-writes counter and potentially update the Scoreboard.

**Pinned-writes gating:**

```
// In writeback logic (IEW stage):
for each inst in 0..wbWidth-1:
    if inst.isSquashed() or !inst.isExecuted() or inst.getFault() != NoFault:
        skip this instruction
    instQueue.wakeDependents(inst)          // Phase 1: IQ wakeup
    for each dest_reg_idx in 0..inst.numDestRegs()-1:
        if inst.renamedDestIdx(dest_reg_idx).numPinnedWritesToComplete == 0:
            wb_sb_set_req_valid   ← 1
            wb_sb_set_phys_reg    ← inst.renamedDestIdx(dest_reg_idx)
        else:
            wb_sb_set_req_valid   ← 0    // suppress — more pinned writes pending
```

**Pinned writes** are used for multi-register destination instructions (e.g., ARM `LDP` producing two destination registers across two micro-ops). The `numPinnedWritesToComplete` counter is decremented by the IQ's `wakeDependents()` logic on each writeback event; the Scoreboard is updated only when the counter reaches zero (the last pinned write).

**Intra-stage phase ordering:** Within the writeback stage, `wakeDependents()` must execute **before** the Scoreboard update check within the same cycle. This is because `wakeDependents()` decrements the pinned-writes counter, and the Scoreboard update decision depends on the counter value. In hardware, `wakeDependents()` (IQ wakeup + counter decrement) must complete in the phase of the cycle that precedes the Scoreboard write port assertion. See parent spec Section 3.3.10 for the full timing analysis.

**Source:** [iew.cc:1380](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1380) (`writebackInsts`). Pinned-writes bookkeeping is defined in [rename_map.hh:L211-L215](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L211-L215).

### 2.5 Write-Port Arbitration

The Scoreboard has **three** write sources that share the single-port storage array. A hardware implementation must arbitrate between them when multiple sources target the same entry in the same cycle.

#### 2.5.1 Write Sources

| Priority | Source | Operation | Signal | Origin |
|----------|--------|-----------|--------|--------|
| 1 (highest) | Rename squash recovery | `setReg` (set ready) | `sq_sb_set_req_valid[SquashWidth × MaxDestRegs]` / `sq_sb_set_phys_reg` | Parent spec Section 3.3.3 |
| 2 | Rename allocation | `unsetReg` (set busy) | `sb_unset_req_valid[MaxRenameWidth × MaxDestRegs]` / `sb_unset_phys_reg` | Parent spec Section 3.3.3 |
| 3 (lowest) | Writeback | `setReg` (set ready) | `wb_sb_set_req_valid[wbWidth × MaxDestRegs]` / `wb_sb_set_phys_reg` | Parent spec Section 3.3.10 |

#### 2.5.2 Arbitration Rules

**Squash recovery vs. Writeback (priority 1 vs. 3):**
When both target the same entry in the same cycle, squash recovery wins. During a squash, recovery `setReg` calls restore correct architectural state; a concurrent writeback `setReg` from a squashed instruction would be stale and incorrect. In gem5 this priority is implicit — squash recovery runs in Rename before writeback processing in IEW within the same tick — but a hardware implementation with parallel pipelines must make it explicit.

**Squash recovery vs. Rename allocation (priority 1 vs. 2):**
When a squash redirects Rename while new destinations are being allocated, the same register could be both allocated (`unsetReg`) and squash-recovered (`setReg`) in the same cycle. **Design requirement:** Squash recovery MUST win — the squashed allocation is being rolled back, and if the `unsetReg` write were not suppressed, the register would remain busy after squash recovery, causing a readiness tracking error that would persist until the register is next allocated and written back. In the priority arbitration (Section 2.5.3), the `elif` chain ensures that the lower-priority `unsetReg` write is **suppressed** (never applied to the storage), not merely overridden after being written. This is the preferred hardware implementation — suppression avoids a redundant write toggle and is simpler to implement as a priority mux. Although this is an edge case — in practice, Rename stalls during squash recovery — the arbitration must handle it correctly for architectural correctness.

**Rename allocation vs. Writeback (priority 2 vs. 3):**
These operations target different bits semantically (`unsetReg` = set busy, `setReg` = set ready) and in normal operation do not conflict (Writeback sets a register that was allocated in an earlier cycle). However, if a register is both being written back and re-allocated in the same cycle (possible with rename width > 1 and writeback occurring simultaneously), the `unsetReg` (new allocation) must take priority: the new producer's result is not yet available, so the register must be busy. This conflict is rare but the hardware must resolve it by favoring `unsetReg`.

**Same-source multi-write invariant:** When multiple signals from the **same** write source target the same Scoreboard entry in the same cycle (e.g., two squash recovery entries for the same physical register), they must agree on the write value. For the Scoreboard's single-bit storage, this means all same-source writes to the same entry must be identical (all `setReg` or all `unsetReg`). Conflicting same-source writes to the same entry in the same cycle indicate a bug in the producer logic.

**Cross-source conflict summary:** The following table summarizes the resolution for all possible same-entry, same-cycle conflicts between different write sources. The priority column indicates which value is written to storage; the suppressed column indicates which write is discarded.

| Conflict | Priority Winner | Suppressed | Rationale |
|----------|----------------|------------|-----------|
| Squash `setReg` vs. Writeback `setReg` | Squash `setReg` (both write `true`) | Writeback (stale — squashed instruction) | Both write the same value (`true`), but writeback is from a squashed instruction and is semantically stale |
| Squash `setReg` vs. Rename `unsetReg` | Squash `setReg` (writes `true`) | Rename `unsetReg` (suppressed, not applied) | Squash rolls back the allocation; the register must be ready |
| Rename `unsetReg` vs. Writeback `setReg` | Rename `unsetReg` (writes `false`) | Writeback `setReg` (overridden) | New producer's result not yet available; register must be busy |

All three conflicts are resolved by the priority mux in Section 2.5.3 (squash > unset > writeback). The "suppressed" semantics for squash-vs-unset means the `unsetReg` write is never applied to storage — it is eliminated at the priority mux input, avoiding a redundant write toggle. **Note:** For the squash `setReg` vs. writeback `setReg` conflict, both operations write the same value (`true`), so the outcome is identical regardless of which wins — suppression here is an optimization (avoiding a redundant write toggle from a squashed instruction) rather than a correctness requirement. This contrasts with the other two conflicts where the priority winner determines the correct architectural state.

#### 2.5.3 Arbitration Pseudocode

```
// Per-cycle, per-entry arbitration
for each entry e in 0..NumPhysRegs-1:
    if squash_set[e]:           // priority 1
        regScoreBoard[e] ← true
    elif unset[e]:              // priority 2
        regScoreBoard[e] ← false
    elif wb_set[e]:             // priority 3
        regScoreBoard[e] ← true
    // else: no write, retain current value
```

In practice, the three sources rarely target the same entry simultaneously. The arbitration can be implemented as a simple priority mux on the write data, gated by the write-valid signals. **The priority decision is combinational and occurs before the registered write** — the winning value is selected combinationally from the write sources in the same cycle, and only the winning value is latched into the storage at the end of the cycle. Suppressed writes are never applied to storage; they are eliminated at the priority mux input.

### 2.6 Read Port Sharing

The Scoreboard is queried by two consumers with different timing requirements:

| Consumer | When | Purpose | Signal |
|----------|------|---------|--------|
| Rename | Same cycle as instruction rename | Source readiness check + WAW hazard detection → populates `_readySrcIdx` in DynInst bundle | `sb_rename_query_valid[MaxRenameWidth × MaxSrcRegs]` / `sb_rename_query_ready[MaxRenameWidth × MaxSrcRegs]` |
| IQ | Dispatch time (one-time per instruction) | Initializes instruction's dependency graph in the IQ | `sb_query_valid[MaxDispatchWidth × MaxSrcRegs]` / `sb_query_ready[MaxDispatchWidth × MaxSrcRegs]` |

**Port sharing options:**

1. **Shared read port:** If Rename and IQ accesses are non-overlapping in time (e.g., Rename reads in the first half of the cycle, IQ in the second), a single read port suffices. This is feasible when the Rename→IEW pipeline latch separates the two access windows.

2. **Separate read ports:** If Rename and IQ may query in the same cycle (e.g., Rename is processing instruction N while IEW dispatches instruction N-k), the Scoreboard needs two independent read ports. This adds minimal area cost (the storage is a simple register file, not a dense SRAM).

3. **Rename-initiated propagation:** Rename's readiness result can be forwarded to the IQ along with the renamed instruction bundle (via `ri_insts[MaxRenameWidth]`), eliminating the IQ's separate Scoreboard read entirely. The IQ initializes its dependency graph from the forwarded `_readySrcIdx` bits rather than querying the Scoreboard. This removes the IQ read port but increases the Rename→IEW bundle width by `MaxDispatchWidth × MaxSrcRegs` bits (e.g., 12 bits for 4-wide ARM with `MaxSrcRegs=3`, 24 bits for 8-wide RISC-V).

**Recommendation:** **Separate read ports (option 2) is the recommended approach for configurations with `MaxRenameWidth ≤ 6`.** Rename requires combinational same-cycle response on the critical rename path — any arbitration delay from port sharing would directly impact rename throughput. The IQ dispatch-time query is less latency-sensitive but can occur in the same cycle as Rename queries. Providing separate read ports avoids contention, eliminates the need for time-division multiplexing, and adds negligible area cost (the storage is a simple register file, not a dense SRAM). For configurations with `MaxRenameWidth ≥ 8`, Option 3 (Rename-initiated propagation) is **required** to keep per-bank read port counts within practical limits — see Section 2.6.2. Option 3 eliminates the IQ read port entirely at the cost of increased Rename→IEW bundle width (`MaxDispatchWidth × MaxSrcRegs` bits, e.g., 12 bits for 4-wide ARM with `MaxSrcRegs=3`, 24 bits for 8-wide RISC-V).

**gem5 behavior:** In gem5, both Rename and IQ access the Scoreboard in the same tick, but through different code paths — Rename in `renameSrcRegs()` and IQ in `addToProducers()`. The TimeBuffer model ensures correct ordering.

### 2.6.1 Banking by Register Class

For configurations with `NumPhysRegs` ≥ 256, banking the Scoreboard by register class can reduce read-port fanout and improve timing. Each bank is an independent bit array covering one register class's flat-index range:

| Bank | Register Class | Typical Size | Read Ports | Write Ports |
|------|---------------|-------------|------------|-------------|
| 0 | IntReg | 128–256 bits | 2 (Rename + IQ) | 3 (squash/unset/wb) |
| 1 | FloatReg | 96–128 bits | 2 | 3 |
| 2 | VecReg + VecElemReg | 320–640 bits | 2 | 3 |
| 3 | VecPredReg + MatReg + CCReg | 64–160 bits | 2 | 3 |
| 4 | MiscReg | 64–256 bits | 2 | 3 |

**Banking rationale:** The flat-index space is already contiguous per class (Section 2.1), so banking requires only a class decode on the incoming `PhysRegId` to select the target bank. The `isAlwaysReady()` check can be resolved at the bank level — the MiscReg bank can be entirely bypassed for ISAs where all misc registers are serializing. Banking reduces per-bank read-port fanout proportionally to the number of banks, which improves timing on the combinational read path. The write-port arbitration (Section 2.5) operates independently per bank — conflicts only arise within a bank, not across banks.

**Grouping rationale:** The five-bank scheme groups register classes by access frequency and size similarity. VecReg and VecElemReg share a bank because they are typically accessed together (vector operations reference both vector registers and vector elements) and their combined size (320–640 bits) is comparable to a single large bank. VecPredReg, MatReg, and CCReg are grouped because they are small (64–160 bits combined) and infrequently accessed — grouping them avoids the overhead of three separate tiny banks. IntReg and FloatReg each receive dedicated banks due to their high access frequency on the Rename critical path. MiscReg is isolated in its own bank because its entries are entirely bypassed for ISAs where all misc registers are serializing (x86, RISC-V), allowing the bank to be power-gated or omitted entirely.

**Dependency on flat-index contiguity:** The banking scheme assumes per-class contiguous flat indices as defined in Section 2.1 — each register class occupies a contiguous range in the flat index space (`PhysRegId::flatIndex()` = `class()*classSize() + idx()`). Bank decode is a simple class-extraction from the flat index. Any hardware deviation in index allocation (e.g., interleaved class assignment) must update the bank decode logic accordingly.

**ISA variation impact:** The five-bank grouping is based on typical ARM/RISC-V configurations. For ISAs with significantly different register class distributions (e.g., x86 with fewer vector register classes, or a future ISA with additional matrix register classes), the grouping may need adjustment. The key principle is: high-frequency classes (IntReg, FloatReg) get dedicated banks; small/infrequent classes are grouped; MiscReg is isolated for bypassability.

**Clock gating / power management:** For a structure read every cycle on the Rename critical path, clock gating of unused banks provides significant power savings. The MiscReg bank (Bank 4) is the primary candidate: for ISAs where all misc registers are serializing (x86, RISC-V), the bank is never read or written and can be entirely clock-gated or omitted. For ARM, only the non-serializing subset of misc registers requires active tracking; the serializing entries within the bank can be gated individually using the `is_always_ready` LUT (Section 7.4). Banking by register class (Section 2.6.1) naturally enables per-bank clock gating — each bank's read/write enable signals can be derived from the bank decode of the incoming query/write addresses, preventing unnecessary toggling of unused banks. Per-entry or per-row clock gating is unlikely to justify the additional control logic area given the Scoreboard's small total size (~1 Kb); per-bank gating provides the primary power savings with minimal overhead.

### 2.6.2 Read Port Requirements and Multi-Cycle Query Options

The Rename query requires `MaxRenameWidth × MaxSrcRegs` simultaneous read ports on the Scoreboard for source readiness checks. For ISAs with non-serializing misc registers (e.g., ARM), WAW hazard detection adds up to `MaxRenameWidth × MaxDestRegs` additional read ports (multiplexed onto the same physical ports as source readiness — see Section 2.2.3). For ISAs where all misc registers are serializing (x86, RISC-V), WAW queries are not needed and the source readiness ports are sufficient. For typical configurations:

| Configuration | MaxRenameWidth | MaxSrcRegs | MaxDestRegs | Source Readiness Ports | WAW Query Ports (ARM only) | Total Rename Ports | IQ Read Ports | Total Read Ports |
|---------------|---------------|------------|-------------|----------------------|---------------------------|-------------------|---------------|-----------------|
| 4-wide ARM    | 4             | 3          | 2           | 12                   | 8                         | 20                | 12            | 32              |
| 6-wide ARM    | 6             | 3          | 2           | 18                   | 12                        | 30                | 18            | 48              |
| 8-wide RISC-V | 8             | 3          | 2           | 24                   | 0                         | 24                | 24            | 48              |

Combined with the 3 write sources (Section 2.5), the total port count exceeds typical single-ported SRAM capabilities. However, the Scoreboard storage is a register file of ~1 Kb (Section 5), not a dense SRAM — multi-ported register file implementations are feasible up to ~8–16 read ports with moderate area overhead (technology-node dependent; this range assumes a 7nm-class process and may vary significantly by technology node and register file implementation style). Beyond that, the following options reduce port count:

**Option A: Banking by register class (Section 2.6.1).** Each bank receives only the queries targeting its register class. Since a typical instruction's source registers are predominantly from one or two classes (e.g., IntReg + CCReg for ARM conditional ops), the per-bank read port count is substantially lower than the total. A 5-bank scheme reduces per-bank read ports to approximately `MaxRenameWidth × MaxSrcRegs / 5` on average, though the worst-case per-bank port count depends on the ISA's register class distribution.

**Option B: Multi-cycle query.** If the Rename stage can tolerate additional latency, the Scoreboard can be queried over 2+ cycles with fewer read ports per cycle. For example, a 6-wide × 3-src configuration (18 queries) can be serviced by 9 read ports over 2 cycles. This requires Rename to buffer the query results and is only viable if Rename is not on the critical path or if the query can be pipelined. **Latency impact analysis:** Adding 1 cycle of Scoreboard query latency shifts the Rename stage's effective latency from 1 cycle to 2 cycles, which directly increases the branch mispredict penalty by 1 cycle and reduces rename throughput for serializing dependencies. For a typical 4–8 wide O3 pipeline with a 5–7 cycle branch mispredict penalty, this represents a 14–20% penalty increase. The area savings from halved read ports do not justify this performance cost for most configurations. This option is not recommended for the Rename path due to its latency sensitivity. For narrow configurations (2-wide) with lower branch mispredict penalties, the relative cost is smaller but still negative; for very wide configurations (≥12-wide) where per-bank port counts remain high even with banking, this option may warrant reconsideration as a last resort, but Rename-initiated propagation (Option C) is preferred.

**Option C: Rename-initiated propagation (Section 2.6, option 3).** Eliminates the IQ read port entirely by forwarding readiness bits from Rename to IQ via the instruction bundle. This reduces total read ports to `MaxRenameWidth × MaxSrcRegs` (Rename only).

**Recommendation:** For configurations with `MaxRenameWidth ≤ 6`, banking (Option A) with separate read ports (Section 2.6, option 2) is sufficient — the per-bank port count remains within register file capabilities. Option C can be applied as an additional optimization to eliminate the IQ read port. For configurations with `MaxRenameWidth ≥ 8`, Option C (Rename-initiated propagation) is **required** — the IntReg bank's worst-case read port count (32 for 8-wide RISC-V with separate Rename+IQ ports) exceeds practical register file capabilities, and Option C reduces it to 16 Rename-only read ports which is feasible. Multi-cycle querying (Option B) is not recommended for the Rename path due to its latency sensitivity.

**Per-bank worst-case read port counts:** The following table shows worst-case per-bank read port counts for representative ISA configurations. "Worst case" assumes all source registers of all renamed/dispatched instructions target the same bank in a single cycle. For ISAs where most source registers are IntReg (e.g., RISC-V integer-only code), the IntReg bank sees the highest load.

| Bank | Register Class | 4-wide ARM (Rename+IQ) | 8-wide RISC-V (Rename+IQ) | Worst-Case Scenario |
|------|---------------|----------------------|--------------------------|---------------------|
| 0 | IntReg | 8+8=16 | 16+16=32 | Integer-heavy code |
| 1 | FloatReg | 4+4=8 | 8+8=16 | FP-intensive loops |
| 2 | VecReg+VecElemReg | 6+6=12 | 12+12=24 | Vector kernels |
| 3 | VecPred+Mat+CCReg | 4+4=8 | 8+8=16 | ARM conditional ops |
| 4 | MiscReg | 2+2=4 | 4+4=8 | System reg access |

The IntReg bank is the bottleneck — for 8-wide RISC-V, it requires 32 read ports in the worst case, which exceeds practical register file capabilities. For such configurations, Option C (Rename-initiated propagation, eliminating the IQ read port) is **required** — it reduces the IntReg bank to 16 Rename-only read ports, which is feasible with a multi-ported register file.

### 2.7 Reset and Initialization

#### 2.7.1 Reset Behavior

**Authoritative reset state:** All `regScoreBoard` entries are set to `true` (ready) on reset. This matches gem5's constructor initialization: `regScoreBoard(_numPhysicalRegs, true)` at [scoreboard.cc:40](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc#L40).

**Consistency with PhysRegFile:** The PhysRegFile SRAM contents are undefined after hardware reset. The Scoreboard's all-ready reset state is correct because: (1) architectural registers mapped at reset have their initial values written by the thread initialization sequence before any instruction issues, and (2) free (unmapped) physical registers are not referenced by any instruction until allocated by Rename, at which point `unsetReg` marks them busy. A hardware implementation may choose to initialize the Scoreboard to all-not-ready as a defensive measure against reads of undefined PhysRegFile data, but must ensure that all architectural register Scoreboard bits are set to ready by the thread initialization sequence before instruction fetch begins. The gem5-accurate behavior is all-ready.

#### 2.7.2 Reset Signal

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `sb_reset_valid` | 1 | CPU control → Scoreboard | Pulse-signaled reset. When asserted, all `regScoreBoard` entries are set to `true` on the next clock edge. |

**Reset behavior:**

```
if sb_reset_valid:
    for each entry e in 0..NumPhysRegs-1:
        regScoreBoard[e] ← true
```

**Timing:** Reset takes one cycle. All Scoreboard queries and writes are ignored during the reset cycle. Normal operation resumes the cycle after `sb_reset_valid` is deasserted.

**In-flight query responses:** Before asserting `sb_reset_valid`, the pipeline must be fully drained, which guarantees that all in-flight Scoreboard query responses have been consumed by their respective consumers (Rename, IQ). No query responses are "in flight" at the time of reset because the drain requirement ensures no instructions are in the Rename or IQ dispatch stages. The Scoreboard does not need to separately track or flush in-flight responses.

**Drain requirement:** Before asserting `sb_reset_valid`, the pipeline must be fully drained — all in-flight instructions must have completed writeback or been squashed. This ensures that no pending `setReg` or `unsetReg` writes are lost during the reset. In gem5, the Scoreboard is only initialized at construction (before any instructions issue), so there is no runtime reset path; the hardware reset protocol must enforce the drain requirement explicitly. The drain handshake protocol is defined in the CPU control block spec — the commit stage signals `pipeline_drained` when all in-flight instructions have retired or been squashed, and only then may `sb_reset_valid` be asserted. The Scoreboard does not generate its own drain acknowledgment; it relies on the CPU-wide drain coordination.

**Source:** gem5 initializes the Scoreboard to all-`true` at construction ([scoreboard.cc:40](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc#L40)). The hardware reset protocol replicates this behavior.

### 2.8 SMT Considerations

The Scoreboard is a **shared** structure across all hardware threads. Every thread's physical register readiness state is tracked in the same `regScoreBoard` array. This section covers the hardware implications for SMT configurations.

#### 2.8.1 Storage Sharing

The `regScoreBoard` array is shared across all threads — there is no per-thread banking or partitioning. All threads' physical registers occupy the same flat index space. This design is safe because:

- Each physical register is owned by exactly one thread at any time, enforced by the per-thread RenameMap and FreeList allocation.
- Two threads never write to the same Scoreboard entry in the same cycle for conflicting purposes (the same-source multi-write invariant, Section 2.5.2, holds across threads).

#### 2.8.2 Signal Multiplexing

All Scoreboard interface signals are produced by per-thread pipeline stages. In a multi-threaded hardware implementation, these signals are multiplexed by thread ID before entering the Scoreboard:

| Signal Group | Per-Thread Origin | Multiplexing |
|---|---|---|
| `sb_unset_req_valid` / `sb_unset_phys_reg` | Each thread's Rename stage | Mux by `tid` before Scoreboard write arbitration |
| `sb_rename_query_valid` / `sb_rename_query_phys_reg` | Each thread's Rename stage | Mux by `tid` before Scoreboard read ports |
| `sq_sb_set_req_valid` / `sq_sb_set_phys_reg` | Each thread's Rename stage (squash recovery) | Mux by `tid` before Scoreboard write arbitration |
| `wb_sb_set_req_valid` / `wb_sb_set_phys_reg` | Each thread's IEW writeback path | Mux by `tid` before Scoreboard write arbitration |
| `sb_query_valid` / `sb_query_phys_reg` | Each thread's IQ dispatch logic | Mux by `tid` before Scoreboard read ports |

The Scoreboard itself is thread-agnostic — it operates purely on flat physical register indices and does not need to know which thread a request comes from.

**Hardware implementation:** For `NumThreads` threads, each signal group requires a `tid`-indexed mux before entering the Scoreboard. For write signals, a `NumThreads`-to-1 priority mux per write slot selects the active thread's request; since each physical register is owned by exactly one thread (Section 2.8.3), at most one thread asserts a write for a given entry per cycle, so the mux can be a simple OR of per-thread valid signals (no arbitration needed). For read signals, a `NumThreads`-to-1 mux per read slot selects the active thread's query; thread selection is driven by the pipeline's thread scheduling logic. For configurations with `NumThreads ≤ 2`, the mux fanout is negligible. For `NumThreads ≥ 4`, the mux adds one level of logic per read/write port — this is unlikely to be timing-critical given the Scoreboard's small storage, but should be verified in the physical design flow for wide (≥8) configurations with high clock targets.

#### 2.8.3 Cross-Thread Conflict Avoidance

Because each thread has its own rename map and physical register allocation (see parent spec Section 2.13), the same-source multi-write invariant (Section 2.5.2) is maintained across threads. A physical register is owned by exactly one thread at any time, so cross-thread write conflicts are structurally impossible. The write-port arbitration (Section 2.5) still applies within each thread's own operations (e.g., a thread's squash recovery vs. its own rename allocation), but never across threads on the same physical register.

#### 2.8.4 `freeingInProgress` and Squash Recovery

During squash recovery, gem5 delays the freelist update for squashed physical registers using `freeingInProgress[tid]` ([rename.hh:367](file:///home/cp/gem5/src/cpu/o3/rename.hh#L367)) to avoid ownership hazards in SMT configurations — a squashed register may still be in use by an in-flight instruction from another thread's IEW. This delay is a Rename/FreeList concern, not a Scoreboard concern; the Scoreboard's squash recovery `setReg` is applied immediately regardless of `freeingInProgress` status. The Scoreboard has no knowledge of `freeingInProgress` and does not need it — the mechanism is entirely internal to the Rename/FreeList blocks. The Scoreboard correctly reflects that the physical register's data is still valid (ready) even though the register has not yet been returned to the FreeList. See the FreeList block spec (Section 2.5) for the `freeingInProgress` drain protocol and the Rename block spec (Section 3.5.4) for the squash recovery sequence.

---

## 3. Interface Signal Bundles

> **Signal width convention:** All signal widths in this section are vectorized per pipeline width (e.g., `MaxRenameWidth × MaxSrcRegs`). The top-level architecture spec shows per-slot scalar widths (e.g., Width=1 for valid signals, `PhysRegIdWidth` for index signals) to describe per-signal semantics; the vectorized widths here represent the full bundle. Each vector element corresponds to one instruction×operand slot.

> **Signal naming convention:** Interface signals use prefixes to disambiguate write sources: `sb_unset_*` (Rename allocation), `sq_sb_set_*` (squash recovery), `wb_sb_set_*` (writeback). Query signals use `sb_rename_query_*` for Rename queries and `sb_query_*` for IQ queries — the Rename prefix distinguishes the two query consumers. All signals share the `sb_` root prefix indicating Scoreboard as the target block.

> **Cross-block observations:** See [cross_block_observations.md](reviews/review_ds/cross_block_observations.md) for inter-block issues. Scoreboard-relevant items: X-12 (signal width convention — block specs use vectorized, top-level should adopt or note), X-13 (top-level spec missing signals including `sb_reset_valid`), X-14 (ROB-Scoreboard interaction during squash recovery — see Rename block spec Section 3.5.4), X-15 (IQ wakeup vs. Scoreboard update ordering — see Section 3.6 of this spec). Additional cross-block consistency issues documented inline: Section 3.5 (IQ `sb_query_*` scalar-vs-vectorized width note), Section 3.7 (IEW `wb_sb_set_*` scalar-vs-vectorized width note and `wb_sb_set_pinned_writes_remaining` signal conflict).

### 3.1 Rename → Scoreboard (unset — mark busy at allocation)

> **Top-level spec reference:** Section 3.3.3, "Rename → Scoreboard (set busy)" in [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md). Also referenced from the Rename block spec (Section 3.5.1).

| Signal | Width | Direction | Timing | Same-cycle Bypass | Description |
|--------|-------|-----------|--------|-------------------|-------------|
| `sb_unset_req_valid` | `MaxRenameWidth × MaxDestRegs` | Rename → Scoreboard | Registered (end-of-cycle) | No | Assert per-instruction per-destination to mark register as not-ready |
| `sb_unset_phys_reg` | `MaxRenameWidth × MaxDestRegs × PhysRegIdWidth` | Rename → Scoreboard | Combinational (same-cycle index) | — | Flat physical register ID of each destination being allocated |

**Source:** [scoreboard.hh:L132](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L132) (`unsetReg`). Called at Rename when a writing instruction's destination register is allocated.

### 3.2 Rename → Scoreboard (query — source readiness and WAW hazard check)

> **Top-level spec reference:** Section 3.3.3, "Rename → Scoreboard (query readiness)" in [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md). Also referenced from the Rename block spec (Section 3.5.2).

| Signal | Width | Direction | Timing | Same-cycle Bypass | Description |
|--------|-------|-----------|--------|-------------------|-------------|
| `sb_rename_query_valid` | `MaxRenameWidth × MaxSrcRegs` | Rename → Scoreboard | Combinational (same-cycle) | — | Assert per-instruction per-source to query register readiness |
| `sb_rename_query_phys_reg` | `MaxRenameWidth × MaxSrcRegs × PhysRegIdWidth` | Rename → Scoreboard | Combinational (same-cycle index) | — | Physical register ID to check |

### 3.3 Scoreboard → Rename (readiness response)

> **Top-level spec reference:** Section 3.3.3, "Scoreboard → Rename (readiness response)" in [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md). Also referenced from the Rename block spec (Section 3.5.3).

| Signal | Width | Direction | Timing | Same-cycle Bypass | Description |
|--------|-------|-----------|--------|-------------------|-------------|
| `sb_rename_query_ready` | `MaxRenameWidth × MaxSrcRegs` | Scoreboard → Rename | Combinational (same-cycle) | **Yes — squash recovery writes** | Per-query readiness result — **parallel vector of one bit per query slot**. Each bit corresponds to the same-index `sb_rename_query_valid`/`sb_rename_query_phys_reg` slot. `true` if register is ready (or `isAlwaysReady()`). Response is available in the same cycle as the query assertion — no registration delay. This is not a serialized single-bit response; all `MaxRenameWidth × MaxSrcRegs` results are available simultaneously. **Same-cycle bypass:** If a squash recovery `setReg` (Section 3.4) targets the same register in the same cycle, the readiness response reflects the squash-recovered value (ready), not the pre-cycle value. This bypass is required because `Rename::doSquash()` executes before `Rename::renameSrcRegs()` within the same tick — see Section 4.4. |

**Source:** [scoreboard.hh:L95-L97](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95-L97) (`getReg`). Populates `_readySrcIdx` in the DynInst bundle — see [rename.cc:1099-1113](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099-L1113). Also used for WAW hazard detection on non-serializing misc registers — see [rename.cc:1195-1201](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1195-L1201).

### 3.4 Rename → Scoreboard (squash recovery set — mark ready)

> **Top-level spec reference:** Section 3.3.3, "Rename → Scoreboard (squash recovery set ready)" in [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md). Also referenced from the Rename block spec (Section 3.5.4).

| Signal | Width | Direction | Timing | Same-cycle Bypass | Description |
|--------|-------|-----------|--------|-------------------|-------------|
| `sq_sb_set_req_valid` | `SquashWidth × MaxDestRegs` | Rename → Scoreboard | Registered (end-of-cycle) | **Yes — visible to Rename reads** | Assert per-squashed-instruction per-destination to mark register as ready during squash recovery. Although the write is registered (takes effect at end-of-cycle for cross-stage consumers), it **must** be visible to same-cycle Rename `getReg` queries via a bypass path — see Section 4.4. |
| `sq_sb_set_phys_reg` | `SquashWidth × MaxDestRegs × PhysRegIdWidth` | Rename → Scoreboard | Combinational (same-cycle index) | — | Physical register to set ready — this is the squashed instruction's **`newPhysReg`** (the speculative mapping being rolled back), **not** `prevPhysReg`. The `newPhysReg` is the register that was allocated by the squashed instruction and needs its readiness restored so that it can be correctly re-used after recycling. See [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976): `scoreboard->setReg(hb_it->newPhysReg)`. |

**Source:** [scoreboard.hh:L112](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L112) (`setReg`). Called during `Rename::doSquash()` at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976) to restore readiness for all squashed registers. See Section 2.2.4 for the per-class effect of squash recovery `setReg` and the register readiness lifecycle.

**Hardware requirement — omit squash recovery setReg for renameable registers:** In gem5, `scoreboard->setReg(hb_it->newPhysReg)` is called unconditionally for all squashed registers ([rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976)). For renameable registers, this write is redundant (the register is unreachable until recycled) and wastes write-port bandwidth. A hardware implementation **must** filter `sq_sb_set_req_valid` to assert only for **non-serializing fixed-mapping registers** (i.e., registers where `!isAlwaysReady() && !isRenameable()` — the only class that requires squash recovery `setReg` to restore readiness). This eliminates the majority of squash recovery writes — for ISAs with few or no non-serializing misc registers (x86, RISC-V), it eliminates them entirely. **The filter must be applied at the producer (Rename side)** — Rename should only assert `sq_sb_set_req_valid` for registers that pass the filter check, rather than asserting all signals and having the Scoreboard ignore the filtered ones. This avoids unnecessary signal toggling on the Rename→Scoreboard interface and reduces the write-port arbiter's input fan-in. The filter can be implemented as a simple combinational check on the register class before asserting the write port.

**Filtering savings estimate:** For a 4-wide ARM configuration with `SquashWidth × MaxDestRegs = 8` slots per squash, the filter reduces squash recovery writes from 8 slots to approximately 0–2 slots (only non-serializing misc registers remain; the vast majority of squashed registers are renameable). For x86/RISC-V configurations where all misc registers are serializing, the filter eliminates squash recovery writes entirely. This significantly reduces write-port arbiter input fan-in and signal toggling on the Rename→Scoreboard interface during squash recovery.

### 3.5 IQ → Scoreboard (query at dispatch)

> **Top-level spec reference:** Section 3.3.6, "IQ ↔ Scoreboard Interface" in [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md). Also referenced from the IQ block spec (Section 3.3).

| Signal | Width | Direction | Timing | Same-cycle Bypass | Description |
|--------|-------|-----------|--------|-------------------|-------------|
| `sb_query_valid` | `MaxDispatchWidth × MaxSrcRegs` | IQ → Scoreboard | Combinational (same-cycle) | — | Assert per-instruction per-source at dispatch time |
| `sb_query_phys_reg` | `MaxDispatchWidth × MaxSrcRegs × PhysRegIdWidth` | IQ → Scoreboard | Combinational (same-cycle index) | — | Physical register ID to check |

> **Timing note — one-cycle delay from Rename `unsetReg`:** The IQ dispatch-time query is combinational (reads current Scoreboard state), but Rename's `unsetReg` is registered (Section 3.1). This means the IQ's dispatch-time query in cycle N+1 observes the Scoreboard state as of the **previous** cycle's writes (cycle N). A register marked busy by `unsetReg` in cycle N will appear busy to the IQ in cycle N+1 but would have appeared ready in cycle N (before the registered write took effect). This one-cycle delay is architecturally correct — the instruction whose destination was allocated in cycle N is dispatched in cycle N+1, at which point the busy state is visible.

> **Cross-block width note:** The IQ block spec (Section 3.3) defines the `sb_query_*` signals as **scalar** (width 1 / PhysRegIdWidth), matching the IQ's sequential `addToDependents()` usage pattern where one register is queried at a time. This Scoreboard block spec defines the same signals as **vectorized** (width `MaxDispatchWidth × MaxSrcRegs`), matching the physical interface where all source registers of all dispatched instructions are presented simultaneously. The two conventions are compatible — the scalar convention describes per-slot semantics, while the vectorized convention describes the full physical bundle. A hardware implementation that uses the recommended approach (receiving ready bits from Rename at dispatch time, Section 2.6 option 3) does not need the `sb_query_*` interface at all, eliminating this width discrepancy. See IQ Block Spec, Section 3.3 for the IQ-side width note.

### 3.6 Scoreboard → IQ (readiness response)

> **Top-level spec reference:** Section 3.3.6, "IQ ↔ Scoreboard Interface" in [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md). Also referenced from the IQ block spec (Section 3.3).

| Signal | Width | Direction | Timing | Same-cycle Bypass | Description |
|--------|-------|-----------|--------|-------------------|-------------|
| `sb_query_ready` | `MaxDispatchWidth × MaxSrcRegs` | Scoreboard → IQ | Combinational (same-cycle) | No | Per-query readiness result. `true` if register is ready (or `isAlwaysReady()`). Response is available in the same cycle as the query assertion — no registration delay. |

**Source:** IQ dispatch-time initialization — see parent spec Section 3.3.6. The IQ uses this to initialize its internal dependency graph. After dispatch, the IQ tracks readiness via its own internal `regScoreboard` shadow (see [inst_queue.hh:533](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L533)). The IQ does **not** re-query the main Scoreboard for scheduling decisions — it uses local wakeup from `wakeDependents()`. The IQ's shadow is a write-through copy: cleared in `addToProducers()` on dispatch, set in `wakeDependents()` on producer completion. Squash recovery of the main Scoreboard does not require a separate IQ-side recovery pass (see parent spec Section 3.3.6).

**Scoreboard does NOT directly wake up the IQ:** The Scoreboard's only output to the IQ is the dispatch-time readiness query response (`sb_query_ready`). IQ wakeup on producer completion is driven by IEW writeback via a separate interface (`iq_wakeup_valid[MaxWidth]` / `iq_wakeup_inst[MaxWidth]` — see IQ Block Spec, Section 3.4 — Wakeup Interface), not by the Scoreboard. In the C++ code, IEW calls `instQueue.wakeDependents(inst)` at [iew.cc:1407](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1407) **before** calling `scoreboard->setReg()` at [iew.cc:1416](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1416). Both are driven by the same IEW writeback logic in the same cycle, but the IQ wakeup (via `wakeDependents`) precedes the Scoreboard update (via `setReg`). This ordering is required because `wakeDependents()` decrements the pinned-writes counter, and the Scoreboard update decision depends on the counter value (Section 2.4). In hardware, the IQ wakeup and Scoreboard update are parallel outputs of the IEW writeback stage, with the IQ wakeup completing in an earlier phase of the cycle. The squash recovery filter compatibility (Section 3.4) is guaranteed by the Rename block — see Rename Block Spec, Section 3.5.4 — Squash Recovery Interface.

**IQ shadow `regScoreboard` consistency protocol:**

The IQ maintains an internal `regScoreboard` ([inst_queue.hh:533](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L533)) that shadows the main Scoreboard for dispatch-time readiness checks and writeback-time wakeup. The consistency protocol is:

| Event | IQ Shadow Update | Main Scoreboard Update | Consistency Guarantee |
|-------|-----------------|----------------------|----------------------|
| Dispatch (addToProducers) | Checks `isAlwaysReady()` first — if true, skips ([inst_queue.cc:1517](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1517)); otherwise `regScoreboard[dest_flat] ← false` ([inst_queue.cc:1531](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1531)) | `unsetReg(dest)` by Rename (earlier same cycle) | IQ shadow mirrors main Scoreboard's `isAlwaysReady()` short-circuit on write path. IQ shadow is set busy **after** main Scoreboard is already busy — consistent |
| Writeback (wakeDependents) | Checks `isAlwaysReady()` first — if true, skips ([inst_queue.cc:1120](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1120)); otherwise `regScoreboard[dest_flat] ← true` ([inst_queue.cc:1168](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1168)) | `setReg(dest)` by IEW (same cycle) | IQ shadow mirrors main Scoreboard's `isAlwaysReady()` short-circuit on write path. Both set ready in same cycle — consistent |
| Dispatch (addToDependents) | Checks `isAlwaysReady()` first — if true, skips ([inst_queue.cc:1473](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1473)); otherwise reads `regScoreboard[src_flat]` to check if source became ready in flight ([inst_queue.cc:1475](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1475)) | No update | IQ shadow mirrors main Scoreboard's `isAlwaysReady()` short-circuit on read path. IQ shadow may be **more up-to-date** than `_readySrcIdx` (set by Rename earlier) — this is the purpose of the two-level check |
| Squash | No explicit IQ shadow correction | `setReg(newPhysReg)` by Rename squash recovery | IQ shadow is **not** corrected on squash. This is safe because: (1) squashed instructions are removed from the IQ, so their destination registers' shadow entries are no longer referenced; (2) when the register is re-allocated, `addToProducers()` sets the shadow to `false`; (3) when a new producer writes back, `wakeDependents()` sets the shadow to `true`. The shadow converges to the correct state without an explicit squash correction pass. |
| Reset | All entries set to `false` ([inst_queue.cc:508-510](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L508-L510)) | All entries set to `true` ([scoreboard.cc:40](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc#L40)) | **Intentionally different** — see Section 3.6.1 for the rationale and convergence mechanism. |

#### 3.6.1 IQ Shadow Reset State and Convergence

**Reset state asymmetry:** The IQ shadow `regScoreboard` initializes to all-`false` (all busy), while the main Scoreboard initializes to all-`true` (all ready). This asymmetry is intentional and safe:

| Structure | Reset State | Semantic Meaning | Rationale |
|-----------|------------|------------------|-----------|
| Main Scoreboard | All `true` (ready) | All physical registers are ready | Architectural registers mapped at reset have valid data; free registers are not referenced until allocated by Rename. See Section 2.7.1. |
| IQ shadow `regScoreboard` | All `false` (busy) | All physical registers are not-ready | Conservative default — no instruction in the IQ should be incorrectly considered ready. The IQ comment at [inst_queue.cc:503-507](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L503-L507) states: "the registers corresponding to the logical registers start off as ready. However this doesn't matter for the IQ as the instruction should have been correctly told if those registers are ready in rename. Thus it can all be initialized as unready." |

**Convergence mechanism:** The IQ shadow converges to the correct state through normal pipeline operation — no explicit synchronization with the main Scoreboard is required at or after reset:

1. **Dispatch (`addToProducers`):** For each dispatched instruction's destination register, the IQ first checks `isAlwaysReady()` at [inst_queue.cc:1517](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1517) — if true, the register is skipped (mirroring the main Scoreboard's `unsetReg` short-circuit). Otherwise, the IQ shadow is explicitly set to `false` ([inst_queue.cc:1531](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1531)). This overwrites the reset-state `false` with an authoritative `false`, which is consistent. The main Scoreboard's `unsetReg` was already applied by Rename earlier in the same cycle.

2. **Dispatch (`addToDependents`):** For each source register, the IQ checks readiness in order:
   - **First:** `_readySrcIdx[src_idx]` — set by Rename's `getReg()` query (which reads the main Scoreboard). If the source was ready at rename time, the instruction marks it ready and skips the dependency check.
   - **Second:** `isAlwaysReady()` check at [inst_queue.cc:1473](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1473) — if the source register is always-ready, the dependency check is skipped (the register is always available). This mirrors the main Scoreboard's `getReg()` short-circuit.
   - **Third:** `regScoreboard[src_flat]` — the IQ shadow, read at [inst_queue.cc:1475](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1475). If the source was not ready at rename time but became ready in flight (writeback occurred between rename and dispatch), the IQ shadow's `true` value catches this and marks the source ready. If the IQ shadow is still `false` (not yet written back), the instruction is added to the dependency graph.

   **Decision tree pseudocode:**
   ```
   if _readySrcIdx[src_idx]:           // Step 1: ready at rename time
       mark source ready; done
   elif isAlwaysReady(src_reg):        // Step 2: always-ready bypass
       mark source ready; done
   elif regScoreboard[src_flat]:       // Step 3: became ready in flight
       mark source ready; done
   else:                               // Not ready — add to dependency graph
       add instruction to producer's dependent list
   ```

   The all-`false` reset state of the IQ shadow is safe because: any source that was ready at rename time is already captured by `_readySrcIdx` (first check), so the IQ shadow's `false` value for that register is never consulted. Any source that was not ready at rename time will have its IQ shadow entry set to `true` by `wakeDependents()` when the producer completes — the `false` reset state is the correct initial value for these registers.

3. **Writeback (`wakeDependents`):** Checks `isAlwaysReady()` first at [inst_queue.cc:1120](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1120) — if true, the register is skipped (mirroring the main Scoreboard's `setReg` short-circuit). Otherwise, sets `regScoreboard[dest_flat] ← true` ([inst_queue.cc:1168](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1168)). This transitions the IQ shadow from `false` to `true`, matching the main Scoreboard's `setReg` in the same cycle.

4. **Squash:** No explicit IQ shadow correction. Squashed instructions are removed from the IQ; their destination registers' shadow entries are no longer referenced. When the register is re-allocated, `addToProducers()` sets the shadow to `false`; when the new producer writes back, `wakeDependents()` sets it to `true`.

**Key insight:** The IQ shadow's all-`false` reset state is a **conservative over-approximation** of the main Scoreboard's all-`true` state. It never causes an instruction to be incorrectly marked ready (which would be a correctness issue). It may cause an instruction to be incorrectly marked not-ready (which is a performance issue — the instruction waits for wakeup instead of issuing immediately), but this is resolved by the two-level readiness check in `addToDependents()`: the `_readySrcIdx` bits from Rename capture the correct readiness state at rename time, and the IQ shadow's `true` entries capture readiness changes that occur between rename and dispatch.

The IQ shadow is a **write-through** copy: it is cleared on dispatch and set on writeback, mirroring the main Scoreboard's transitions but with different timing (the IQ shadow update happens within the IQ's own processing, not via the main Scoreboard's write port). The shadow never needs to be explicitly synchronized with the main Scoreboard because the IQ's dependency graph ensures that readiness is tracked correctly through the producer-consumer chain.

### 3.7 IEW/Writeback → Scoreboard (set ready on result completion)

> **Top-level spec reference:** Section 3.3.10, "IEW/Writeback → Scoreboard Interface" in [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md). Also referenced from the IEW block spec (Section 3.9).

| Signal | Width | Direction | Timing | Same-cycle Bypass | Description |
|--------|-------|-----------|--------|-------------------|-------------|
| `wb_sb_set_req_valid` | `wbWidth × MaxDestRegs` | IEW → Scoreboard | Registered (end-of-cycle) | No | Assert per-instruction per-destination when last pinned write completes and writeback preconditions are met (non-squashed, executed, no-fault — see Section 2.4) |
| `wb_sb_set_phys_reg` | `wbWidth × MaxDestRegs × PhysRegIdWidth` | IEW → Scoreboard | Combinational (same-cycle index) | — | Physical register whose result is now available |

**Source:** [iew.cc:1380](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1380) (`writebackInsts`). The `wb_sb_set_req_valid` signal is suppressed when `pinned_writes_remaining > 0` or when writeback preconditions are not met. The pinned-writes gating and precondition checks are performed entirely within the IEW writeback logic before asserting `wb_sb_set_req_valid`; the Scoreboard does not need to read the pinned-writes counter.

**Note on pinned-writes counter:** The pinned-writes remaining counter (`numPinnedWritesToComplete` in the C++ code — [rename_map.hh:211-215](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L211-L215)) is internal to the IEW writeback logic. It is **not** part of the Scoreboard interface — the Scoreboard only receives the gated `wb_sb_set_req_valid` signal. The counter width and decrement logic are defined in the IEW block spec (see IEW Block Spec, Section 2.4 — Pinned-Writes Gating).

> **Cross-block consistency notes:**
>
> 1. **Signal width convention:** The IEW block spec (Section 3.9) defines `wb_sb_set_req_valid` as width 1 and `wb_sb_set_phys_reg` as width `PhysRegIdWidth` (scalar, per-slot). This Scoreboard block spec defines the same signals as **vectorized** (width `wbWidth × MaxDestRegs` / `wbWidth × MaxDestRegs × PhysRegIdWidth`), representing the full physical bundle. The scalar convention describes per-slot semantics; the vectorized convention describes the full interface. A hardware implementation must provide the full vectorized bundle to support `wbWidth` instructions each with up to `MaxDestRegs` destination registers completing in the same cycle. The IEW block spec should be updated to use vectorized widths or add an explicit scalar-to-vectorized mapping note.
>
> 2. **`wb_sb_set_pinned_writes_remaining` signal:** The IEW block spec (Section 3.9) includes a `wb_sb_set_pinned_writes_remaining` signal with description "Used by the Scoreboard to track when all pinned writes have completed." This Scoreboard block spec explicitly states that the pinned-writes counter is **not** part of the Scoreboard interface — the Scoreboard only receives the gated `wb_sb_set_req_valid` signal. **Approach (a) (IEW-internal tracking) is the required approach:** the check `pinnedWritesToComplete == 0` is performed before asserting `wb_sb_set_req_valid`, matching gem5 C++ behavior at [iew.cc:1416](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1416) and avoiding per-register counter state in the Scoreboard. Approach (b) (Scoreboard-internal tracking, where the counter is sent to the Scoreboard and the Scoreboard decrements it internally) adds per-register counter state to the Scoreboard and is not recommended. The IEW block spec includes `wb_sb_set_pinned_writes_remaining` as an alternative but recommends approach (a) as the primary approach. The top-level spec (Section 3.3.10) mentions a possible `sb_set_pinned_count` signal but agrees with approach (a) in its note at line 1725. Both block specs must use approach (a) consistently.

### 3.8 CPU Control → Scoreboard (reset)

| Signal | Width | Direction | Timing | Same-cycle Bypass | Description |
|--------|-------|-----------|--------|-------------------|-------------|
| `sb_reset_valid` | 1 | CPU control → Scoreboard | Registered (end-of-cycle) | No | Pulse-signaled reset. When asserted, all entries are set to ready on the next clock edge |

See Section 2.7 for reset protocol details.

> **Top-level spec gap note:** The `sb_reset_valid` signal is defined in this block spec but is not present in the top-level architecture spec. The top-level spec should be updated to include `sb_reset_valid` in its Scoreboard interface table (Section 3.3 of [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md)). This signal is required for hardware implementations that support runtime reset or power-up initialization.

### 3.9 Backward Control Bus Interactions

The Scoreboard does **not** directly consume or produce backward control bus signals. However, it is indirectly affected by backward control signals through the pipeline stages that drive its interfaces:

| Backward Bus Signal | Indirect Effect on Scoreboard | Mechanism |
|---------------------|-------------------------------|-----------|
| `bc_rename_squash[tid]` | Triggers squash recovery `setReg` | `Rename::doSquash()` calls `scoreboard->setReg(hb_it->newPhysReg)` for all squashed registers — see Section 3.4 |
| `bc_iew_squash[tid]` | Suppresses writeback `setReg` for squashed instructions | Squashed in-flight instructions in IEW fail the writeback preconditions (`!inst->isSquashed()`) — see Section 2.4 |

These indirect effects are fully captured by the Scoreboard's existing interface signals (`sq_sb_set_req_valid` for squash recovery, `wb_sb_set_req_valid` for writeback). The backward control bus signals do not create any additional Scoreboard interface requirements — they simply cause the producer stages (Rename, IEW) to assert or suppress the existing signals.

---

## 4. Timing

### 4.1 Read Path (Combinational)

Both `getReg` operations (Rename query and IQ query) are combinational:

```
query_valid  ──┐
query_phys_reg ─┤──► [isAlwaysReady bypass?] ──► ready
                │         │            │
                │    true │      false │
                │         ▼            ▼
                │     ready=1    regScoreBoard[flatIndex]
                │                            │
                └────────────────────────────┘──► query_ready
```

**Latency:** Zero cycles (combinational). The readiness response is available in the same cycle as the query assertion.

### 4.2 Write Path (Registered)

All `setReg` / `unsetReg` operations take effect at the end of the cycle. The storage uses read-before-write (RBW) semantics: a read in cycle N observes the value written at the end of cycle N-1 (or the reset value if no prior write), and does **not** observe any writes asserted in cycle N by a different pipeline stage. Writes asserted in cycle N become visible to reads in cycle N+1. In gem5 this RBW ordering is implicit from the TimeBuffer scheduling: Rename reads the Scoreboard before IEW writes to it within the same tick, so Rename naturally sees the pre-tick value.

**Write port latency:** One cycle from write assertion to cross-stage read visibility. Same-stage forwarding (e.g., squash recovery write visible to subsequent Rename read within the same cycle) requires a separate bypass path — see Section 4.4.

**Signal assertion vs. storage update:** The top-level architecture spec's timing table (Section 5) classifies some write signals (e.g., WB→Scoreboard) as "Combinational (same-cycle)," referring to when the signal is **asserted** by the producer stage (IEW asserts `wb_sb_set_req_valid` combinationally within its writeback logic). This block spec classifies the same writes as "Registered (end-of-cycle)," referring to when the write **takes effect in the Scoreboard's storage**. Both classifications are correct — they describe different points in the signal path. The signal is asserted combinationally by the producer and latched into the Scoreboard's storage at the end of the cycle.

### 4.3 Write-Port Arbitration Timing

The three write sources operate in the following relative timing (see Section 2.5 for the full arbitration specification and conflict resolution rules):

| Source | Pipeline Stage | Cycle Relative to Writeback |
|--------|---------------|----------------------------|
| Writeback `setReg` | IEW (writeback phase) | Cycle 0 |
| Rename `unsetReg` | Rename | Cycle 0 (same tick, but in an earlier pipeline stage) |
| Rename squash recovery `setReg` | Rename | Cycle 0 (same tick, squash processing precedes normal rename) |

In gem5's tick-based model, all three execute in the same tick, with squash recovery processed first (in `Rename::doSquash()`), then normal rename (`Rename::renameSrcRegs()` and `Rename::renameDestRegs()`), then IEW writeback (`IEW::writebackInsts()`). A hardware implementation must preserve this ordering through the priority arbitration described in Section 2.5.

### 4.4 Single-Cycle Write-Read Hazard

If a register is written (`setReg` or `unsetReg`) in cycle N and queried (`getReg`) in cycle N by a **different pipeline stage**, the read must see the **old** value (not the new write). This is consistent with the pipeline model: Rename reads the Scoreboard for instruction I's sources before Writeback sets the result for instruction I's producer in the same cycle (the producer completed in a previous cycle's execution, but writeback and rename happen in the same pipeline tick with rename reading first).

In hardware, this is naturally satisfied if the read occurs in the first phase of the cycle and the write in the second phase, or if the storage uses read-before-write (RBW) semantics for same-cycle conflicts.

**Same-stage forwarding exception:** When squash recovery writes to the Scoreboard in `Rename::doSquash()` and Rename subsequently reads the Scoreboard in `renameSrcRegs()` within the same cycle, the read **must** see the squash recovery write — the recovered readiness state is the correct architectural state for the instructions being renamed after the squash. In gem5, this is naturally satisfied because `doSquash()` executes before `renameSrcRegs()` within the same tick. In hardware, this requires a same-cycle bypass path from the squash recovery write port to the Rename read port, or equivalently, the squash recovery write must be applied in an earlier phase of the clock than the Rename read.

**Internal bypass signal definition:** The same-cycle bypass can be implemented as an internal signal that the Scoreboard's read logic ORs with the storage array output:

```
// Per-query-slot bypass logic (Rename read path only)
sq_bypass_hit[i] = sq_sb_set_req_valid[j] && (sq_sb_set_phys_reg[j] == sb_rename_query_phys_reg[i])  for any j
sb_rename_query_ready[i] = isAlwaysReady(sb_rename_query_phys_reg[i]) || regScoreBoard[sb_rename_query_phys_reg[i].flatIndex] || sq_bypass_hit[i]
```

The bypass is only needed on the Rename read path — the IQ read path does not require same-cycle bypass because squash recovery and IQ dispatch do not occur in the same pipeline stage within the same cycle.

**Bypass CAM cost:** The `sq_bypass_hit` logic requires comparing each squash recovery write address against each Rename query address — `SquashWidth × MaxDestRegs × MaxRenameWidth × MaxSrcRegs` comparators, each `PhysRegIdWidth` bits wide. Representative costs:

| Configuration | Squash Slots | Rename Query Slots | Comparators | Comparator Width | Total Comparator Bits |
|---------------|-------------|-------------------|-------------|-----------------|----------------------|
| 4-wide ARM | 8 | 12 | 96 | 10 bits | 960 |
| 6-wide ARM | 12 | 18 | 216 | 10 bits | 2160 |
| 8-wide RISC-V | 16 | 24 | 384 | 10 bits | 3840 |

This is a non-trivial amount of combinational logic on the critical Rename→Scoreboard path. However, in practice, squash recovery and normal rename rarely target the same register in the same cycle — the bypass hit rate is very low. A timing-optimized implementation may use a smaller associative structure (e.g., a `SquashWidth × MaxDestRegs`-entry CAM that broadcasts hits to all query slots) rather than a full cross-product comparator array.

**Critical path impact:** The bypass CAM logic sits on the combinational path from `sb_rename_query_phys_reg` to `sb_rename_query_ready`, which is on the Rename critical path. For an 8-wide RISC-V configuration, this adds 384 × 10-bit comparators feeding a 24-wide OR tree — potentially significant delay. **Timing optimization strategies for wide configurations (≥8-wide):**

1. **Early squash address broadcast:** Broadcast the squash recovery write addresses in an earlier phase of the cycle (e.g., at clock edge rather than after CAM decode), allowing the bypass comparison to begin before the Rename query addresses are available.
2. **Partitioned CAM:** Partition the bypass comparators by register class bank (Section 2.6.1), so each bank's bypass logic only compares addresses within its flat-index range. This reduces the OR tree width from `SquashWidth × MaxDestRegs` to the per-bank squash slot count.
3. **Speculative bypass with late correction:** Assume no bypass hit (the common case) and speculatively output the storage array value. If a bypass hit is detected later in the cycle, correct the output with a late-select mux. This removes the bypass CAM from the critical path at the cost of a late-correction mux on the uncommon path.

**Width-dependent recommendation:**

| Pipeline Width | Recommended Strategy | Rationale |
|---------------|---------------------|-----------|
| ≤4-wide | Full cross-product CAM | 96 comparators (4-wide ARM) is manageable on the critical path; simplicity outweighs optimization complexity |
| 6-wide | Partitioned CAM by register-class bank | 216 comparators (6-wide ARM) begins to stress critical-path timing; partitioning by bank reduces OR tree width per partition |
| ≥8-wide | Speculative bypass with late correction | 384+ comparators (8-wide RISC-V) is prohibitive on the critical path; speculative approach removes CAM from critical path entirely, with late correction on the rare bypass-hit path |

### 4.5 Complete Write→Read Timing Example

The following diagram shows the end-to-end lifecycle of a register's Scoreboard entry for a typical renameable register (e.g., integer register `r5` mapped to physical register `p12`):

```
Cycle:     N-1        N         N+1      N+2        N+3       N+4
          │          │         │        │          │         │
Rename    │          │Rename   │        │          │         │
          │          │dest=r5  │        │          │         │
          │          │→p12     │        │          │         │
          │          │unset    │        │          │         │
          │          │p12=busy │        │          │         │
          │          │         │        │          │         │
IEW       │          │         │Dispatch│Execute   │         │
          │          │         │IQ      │          │         │
          │          │         │        │          │         │
Scoreboard│          │unsetReg │        │          │         │Writeback
(read)    │          │p12=busy │        │          │         │setReg
          │          │         │        │          │         │p12=ready
          │          ▼         ▼        ▼          ▼         ▼
          ├──────────┼─────────┼────────┼──────────┼─────────┼────►
          │p12=ready │p12=busy │p12=    │p12=busy  │p12=busy │p12=
          │          │         │busy    │          │         │ready
          │          │         │        │          │         │
          │ Rename   │ Rename  │ IQ     │          │         │ IQ
          │ query    │ query   │ queries│          │         │ wakeup
          │ src=r5   │ src=r5  │ p12:   │          │         │: reads
          │ → ready  │ → busy  │ busy   │          │         │ p12=ready
          │          │ (dep)   │ (init  │          │         │
          │          │         │ deps)  │          │         │
```

**Key events by cycle:**

| Cycle | Event | Scoreboard State (p12) | Consumer Impact |
|-------|-------|------------------------|-----------------|
| N-1 | Register is ready (initial or from prior writeback) | `ready` | Any Rename query for r5→p12 returns `ready` |
| N | Rename allocates p12 as dest for instruction I (Rename→Scoreboard, priority 2) | `busy` | Rename query for instruction I+1's source=r5 returns `busy` → dependency registered |
| N+1 | Instruction I dispatched to IQ. IQ queries Scoreboard for its sources | `busy` | IQ's `addToDependents()` initializes dependency graph: I's dest-p12 marked busy |
| N+2 | Instruction I executes (function unit busy) | `busy` | No Scoreboard access |
| N+3 | — (execution continuing for multi-cycle ops) | `busy` | No Scoreboard access |
| N+4 | Writeback completes: `wakeDependents()` + Scoreboard setReg (IEW→Scoreboard, priority 3) | `ready` | IQ CAM wakeup matches p12 → all dependents' source regs marked ready. Next Rename query for r5→p12 returns `ready` |

**Squash recovery timing (inserted between N+2 and N+3 if a branch mispredict is detected):**

```
Cycle:     N+2                    N+3 (squash detected)
          │                      │
Rename    │                      │Rename::doSquash()
          │                      │sq_sb_set_req_valid(p12)
          │                      │renameSrcRegs()
          │                      │→ reads p12=ready
          │                      ▼
          ├──────────────────────┼──────────────────►
          │p12=busy              │p12=ready
          │                      │(bypass: sq write
          │                      │ visible to rename
          │                      │ read same cycle)
```

In the squash case, the Scoreboard entry for p12 is restored to `ready` in the same cycle as the squash. The RenameMap is also restored (p12 is no longer mapped to r5), and p12 is added to `freeingInProgress` for delayed FreeList return. The ready state correctly reflects that p12's data (from its previous producer, before the squashed allocation) is still valid. When p12 is re-allocated in a future cycle, `unsetReg` will mark it busy again.

---

## 5. Design Parameters

| Parameter | Type | Description | Typical Values |
|-----------|------|-------------|----------------|
| `NumPhysRegs` | integer | Total number of physical register entries (all classes including misc). Derived as `Σ(NumPhysRegs_class)` — see Section 2.1. | 256–512 (renameable) + ISA-dependent misc count |
| `NumRegClasses` | integer | Number of register classes (8 in gem5: Int, Float, Vec, VecElem, VecPred, Mat, CC, Misc) | 8 |
| `PhysRegIdWidth` | `ceil(log2(NumPhysRegs))` | Bit width of the flat physical register index | 8–10 bits |
| `MaxWidth` | integer | Maximum pipeline width (rename, fetch, dispatch, issue, writeback). Compile-time limit from [limits.hh:49](file:///home/cp/gem5/src/cpu/o3/limits.hh#L49). | 16 |
| `MaxRenameWidth` | integer | Maximum number of instructions renamed per cycle | 4–8 |
| `MaxDispatchWidth` | integer | Maximum number of instructions dispatched per cycle | 4–8 |
| `wbWidth` | integer | Number of writeback slots per cycle | 4–8 |
| `SquashWidth` | integer | Number of instructions that can be squashed per cycle | 1–8 |
| `MaxSrcRegs` | integer | Maximum number of source registers per instruction | 3–4 (ISA-dependent) |
| `MaxDestRegs` | integer | Maximum number of destination registers per instruction | 2–4 (ISA-dependent; includes pinned destinations) |
| `MaxPinnedWrites` | integer | Maximum number of pinned writes per instruction (determines pinned-writes counter width within IEW). Corresponds to `numPinnedWritesToComplete` in [rename_map.hh:211-215](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L211-L215). | ISA-dependent; typically 2–4 for ARM multi-register ops |
| `NumRenameReadPorts` | integer | Number of simultaneous Scoreboard read ports for Rename queries | 1 (minimum) to `MaxRenameWidth` |
| `NumIQReadPorts` | integer | Number of simultaneous Scoreboard read ports for IQ queries | 1 (minimum) to `MaxDispatchWidth` |
| `NumWritePorts` | integer | Number of write ports after arbitration (typically 1 with priority mux, or 2–3 if banked) | 1–3 |

> **Note on read port parameters:** Per the recommendation in Section 2.6, Rename and IQ should have separate read ports (not shared) for configurations with `MaxRenameWidth ≤ 6`. `NumRenameReadPorts` should be set to `MaxRenameWidth × MaxSrcRegs` (plus `MaxRenameWidth × MaxDestRegs` for ISAs with WAW hazard queries — see Section 2.2.3) and `NumIQReadPorts` should be set to `MaxDispatchWidth × MaxSrcRegs`. For configurations with `MaxRenameWidth ≥ 8`, Option C (Rename-initiated propagation, Section 2.6 option 3) is required, eliminating `NumIQReadPorts` entirely. These parameters are not independently configurable — they are derived from the pipeline width and ISA-specific register counts.

**Storage size:** `NumPhysRegs` bits ≈ 32–64 bytes for typical configurations. Negligible area cost — the Scoreboard is one of the smallest structures in the O3 pipeline. For per-class sizing details including `isAlwaysReady()` status and active bit counts, see the concrete numerical example below and the per-class behavior table in Section 2.3.

**Concrete numerical example (4-wide ARM configuration):**

| Register Class | NumPhysRegs | Scoreboard Bits | `isAlwaysReady()` | Active Bits |
|----------------|-------------|-----------------|--------------------|-------------|
| IntReg | 128 | 128 | No | 128 |
| FloatReg | 96 | 96 | No | 96 |
| VecReg | 64 | 64 | No | 64 |
| VecElemReg | 256 | 256 | No | 256 |
| VecPredReg | 32 | 32 | No | 32 |
| MatReg | 0 | 0 | No | 0 |
| CCReg | 32 | 32 | No | 32 |
| MiscReg | 64 | 64 | Mostly Yes | 0–few |
| **Total** | **672** | **672 bits (84 bytes)** | — | **608+** |

`NumPhysRegs = 672`, `PhysRegIdWidth = ceil(log2(672)) = 10 bits`. Total Scoreboard storage: 672 bits = 84 bytes. If always-ready MiscReg entries are excluded from storage (Section 2.3, option b), the active storage is ~608 bits = 76 bytes.

**Write bandwidth per source (per cycle):**

| Write Source | Signal | Bandwidth (4-wide ARM) | Bandwidth (8-wide RISC-V) |
|-------------|--------|----------------------|--------------------------|
| Rename `unsetReg` | `sb_unset_req_valid` | `4 × 2 = 8` slots | `8 × 2 = 16` slots |
| Rename squash recovery `setReg` | `sq_sb_set_req_valid` | `4 × 2 = 8` slots | `8 × 2 = 16` slots |
| Writeback `setReg` | `wb_sb_set_req_valid` | `4 × 2 = 8` slots | `8 × 2 = 16` slots |
| **Total write slots** | — | **24** | **48** |

Bandwidth is `Width × MaxDestRegs` per source. After arbitration (Section 2.5.3), at most one write per entry per cycle reaches storage. The total number of distinct entries written per cycle is bounded by the sum of all source bandwidths but is typically much lower due to the per-entry priority mux.

**Per-class sizing (typical ARM configuration):**

| Register Class | Typical NumPhysRegs | Scoreboard Bits | `isAlwaysReady()` | Active Bits |
|----------------|--------------------|-----------------|--------------------|-------------|
| IntReg | 128–256 | 128–256 | No | 128–256 |
| FloatReg | 96–128 | 96–128 | No | 96–128 |
| VecReg | 64–128 | 64–128 | No | 64–128 |
| VecElemReg | 256–512 | 256–512 | No | 256–512 |
| VecPredReg | 32–64 | 32–64 | No | 32–64 |
| MatReg | 0–32 | 0–32 | No | 0–32 |
| CCReg | 32–64 | 32–64 | No | 32–64 |
| MiscReg | ISA-dependent (e.g., 64–256 for ARM) | 64–256 | Mostly Yes (ISA-dependent) | 0–few (non-serializing only) |
| **Total** | **672–1440** | **672–1440** | — | **608–1184+** |

For ISAs where all misc registers are serializing (x86, RISC-V), the MiscReg Scoreboard bits are dead storage (see Section 2.3). For ARM, a small number of non-serializing misc registers (e.g., ID registers, thread pointers) require active Scoreboard tracking. A hardware implementation that omits always-ready entries from storage (Section 2.3, option b) can reduce the active Scoreboard size accordingly.

**Bit-vector hardware implementation options:** The Scoreboard storage can be implemented in hardware as:

1. **Flip-flop array:** `NumPhysRegs` DFFs with per-entry write-enable. Simple, but consumes area for configurations with many physical registers. Suitable for small configurations (`NumPhysRegs` ≤ 256). For `NumPhysRegs` > 256, the flip-flop array area becomes comparable to a register file implementation, and the register file's denser layout is preferred.

2. **Multi-ported register file:** A register file with 1 write port (after arbitration, Section 2.5) and `MaxRenameWidth × MaxSrcRegs + MaxDispatchWidth × MaxSrcRegs` read ports. Recommended for most configurations (256 < `NumPhysRegs` ≤ 1024) — the storage is small enough (~1 Kb) that multi-ported register file implementations are feasible.

3. **Banked register file:** As described in Section 2.6.1, banking by register class reduces per-bank port count and improves timing. Recommended for configurations with `NumPhysRegs` ≥ 256 or wide pipelines (≥6-wide). For `NumPhysRegs` > 1024 or pipelines ≥8-wide, banking is strongly recommended to keep per-bank read port counts within practical limits.

**Error detection:** The Scoreboard is a small structure (~1 Kb) where a single bit flip could cause a readiness misprediction, leading to an instruction reading stale data from the PhysRegFile or unnecessarily stalling. **Per-bank parity is included as standard** — a single parity bit per bank (5 bits total for the five-bank scheme) adds negligible area overhead and detects single-bit errors. A parity error is reported as a debug interrupt and can trigger a pipeline flush and Scoreboard reset (Section 2.7). For configurations requiring higher reliability, per-entry parity (adding `NumPhysRegs` bits, roughly doubling the storage) can detect and localize errors, but is not warranted for typical configurations given the structure's small size and the low probability of multi-bit errors.

---

## 6. Summary of gem5 Function Call Mapping

| gem5 Call | gem5 Source | This Spec's Signal | Producer | Consumer |
|-----------|-----------|-------------------|----------|----------|
| `scoreboard->setReg(phys_reg)` | [scoreboard.hh:112](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L112) | `wb_sb_set_req_valid[wbWidth × MaxDestRegs]` + `wb_sb_set_phys_reg` (writeback) or `sq_sb_set_req_valid[SquashWidth × MaxDestRegs]` + `sq_sb_set_phys_reg` (squash) | IEW Writeback / Rename | Scoreboard |
| `scoreboard->unsetReg(phys_reg)` | [scoreboard.hh:132](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L132) | `sb_unset_req_valid[MaxRenameWidth × MaxDestRegs]` + `sb_unset_phys_reg` | Rename | Scoreboard |
| `scoreboard->getReg(phys_reg)` (Rename) | [scoreboard.hh:95](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95) | Request: `sb_rename_query_valid[MaxRenameWidth × MaxSrcRegs]` + `sb_rename_query_phys_reg`; Response: `sb_rename_query_ready[MaxRenameWidth × MaxSrcRegs]` | Scoreboard (response) | Rename (response) |
| `scoreboard->getReg(phys_reg)` (IQ) | [scoreboard.hh:95](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95) | Request: `sb_query_valid[MaxDispatchWidth × MaxSrcRegs]` + `sb_query_phys_reg`; Response: `sb_query_ready[MaxDispatchWidth × MaxSrcRegs]` | Scoreboard (response) | IQ (response) |

---

## 7. gem5 Deviations: `isAlwaysReady()` Per-ISA Analysis

The `isAlwaysReady()` short-circuit is ISA-dependent because `RegClassOps::serializing()` can be overridden per-ISA. The default implementation ([reg_class.hh:186-190](file:///home/cp/gem5/src/cpu/reg_class.hh#L186-L190)) returns `!id.isRenameable()`, making all misc registers serializing by default. ISA overrides change this for specific registers:

### 7.1 x86 / RISC-V (No Override)

- All misc registers use the default `serializing()` → `true` → `isAlwaysReady()` → `true`.
- Scoreboard entries for misc registers are **never accessed** (always bypassed).
- Squash recovery `setReg` for misc registers has **no effect**.
- The Scoreboard effectively tracks only renameable registers (Int, Float, CC).

### 7.2 ARM (ISA Override)

ARM overrides `serializing()` in [misc_info.hh:L595-L599](file:///home/cp/gem5/src/arch/arm/regs/misc_info.hh#L595-L599). The behavior is per-register:

| ARM Misc Register | `serializing()` | `isAlwaysReady()` | Scoreboard Behavior |
|-------------------|-----------------|-------------------|---------------------|
| NZCV (condition flags) | `true` (default via `MiscRegLUTEntryInitializer`) | `true` | **Bypassed** — squash recovery `setReg` has no effect |
| `ID_PFR0_EL1`, `ID_PFR1_EL1`, etc. (read-only ID regs) | `false` (explicit `.serializing(false)` at [misc.cc:5573+](file:///home/cp/gem5/src/arch/arm/regs/misc.cc#L5573)) | `false` | **Active** — squash recovery `setReg` is required to restore readiness |
| `TPIDR_EL0/EL1/EL2/EL3` (thread pointers) | `false` | `false` | **Active** — requires WAW hazard detection at rename (see RenameMap block spec Section 2.6) |

**Hardware implication for ARM:** The Scoreboard must include entries for non-serializing misc registers and handle them identically to renameable registers in the read/write paths. The `isAlwaysReady` bypass must be per-register (not per-class), since different misc registers within the same `MiscRegClass` have different readiness semantics.

### 7.3 Impact on Squash Recovery

The squash recovery `setReg` call at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976) iterates over **all** squashed registers (both renameable and misc). The target is always `newPhysReg` (the speculative mapping being rolled back), not `prevPhysReg`. For renameable registers, the call is redundant since the physical register is unreachable until recycled and will be marked busy on next allocation. For serializing misc registers, the call is a no-op (short-circuits on `isAlwaysReady()`). Only non-serializing fixed-mapping registers (where `isAlwaysReady() == false`) actually benefit from the squash recovery `setReg` call. See parent spec Section 2.12 for the full analysis.

### 7.4 Implication for Hardware `isAlwaysReady` Implementation

A hardware implementation can implement the `isAlwaysReady` check as:

1. **Per-register static ROM/LUT:** A `NumPhysRegs`-bit read-only vector indicating which registers are always-ready. Fused at synthesis time based on the target ISA. This avoids runtime computation.

2. **Per-class check:** For ISAs where the default `serializing()` is used (x86, RISC-V), a simple `isRenameable` bit per class suffices. All misc registers are always-ready; all renameable registers are not.

3. **Per-register class-indexed check:** For ISAs with per-register overrides (ARM), a per-misc-register LUT is needed, indexed by the misc register index within `MiscRegClass`. Renameable registers always use the per-class check.

Option 1 is the most general and simplest to implement in hardware. **Recommendation:** Use Option 1 (per-register static ROM/LUT) as the default implementation. It avoids ISA-specific decode logic at runtime, is fused at synthesis time, and provides a single-cycle combinational result with minimal area cost (`NumPhysRegs` additional bits of read-only storage). For ISAs where all misc registers are serializing (x86, RISC-V), Option 2 (per-class check) is a valid simplification that reduces the LUT to a single `isRenameable` bit per class.

**Internal LUT interface signal:**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `is_always_ready` | 1 (per query/write slot) | LUT → Scoreboard logic | Combinational lookup indexed by `PhysRegIdWidth`-bit flat index. Returns `1` if the register is always-ready (serializing fixed-mapping), `0` otherwise. Used by all three Scoreboard operations to short-circuit storage access. The LUT has `NumPhysRegs` entries of 1 bit each, implemented as a read-only ROM fused at synthesis time. |

---

## 8. Review Issue Resolutions

This section documents the resolution of review issues raised during the DS, GLM, and Kimi reviews. Each issue is assessed against the C++ O3 source code and either validated (with a corresponding spec change) or rejected (with rationale).

### 8.1 DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| SB-S1: Multi-port read requirements for Rename query | Significant | **Yes** | Added Section 2.6.2 quantifying read port requirements per configuration, with options for reducing port count (banking, multi-cycle query, Rename-initiated propagation). The C++ code confirms Rename queries all source registers for all instructions in a cycle (`renameSrcRegs()` at [rename.cc:1099](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099)), requiring `MaxRenameWidth × MaxSrcRegs` read ports. |
| SB-M1: Squash recovery setReg is redundant for renameable registers | Minor | **Yes** | Added hardware optimization recommendation in Section 3.4 to filter `sq_sb_set_req_valid` for renameable registers, saving write-port bandwidth. The C++ code at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976) confirms `setReg` is called unconditionally; the code's own comment (lines 969-975) acknowledges the redundancy for renameable registers. |
| SB-M2: isAlwaysReady() should explicitly list which register classes benefit | Minor | **Yes** | Expanded the per-class behavior table in Section 2.3 from 3 rows (grouped) to 9 rows (one per register class), adding a "Renameable" column. Each renameable class (IntReg, FloatReg, VecReg, VecElemReg, VecPredReg, MatReg, CCReg) is now listed individually with its `isAlwaysReady()` value. |
| SB-M3: Top-level spec describes squash recovery setReg as unconditionally applied | Minor | **Yes** | Added clarification in Section 2.2.1 (setReg caller table) noting that the top-level spec (Section 2.12) describes gem5's unconditional `setReg` call, and cross-referencing Section 3.4 for the hardware optimization to filter redundant writes. |
| SB-M4: sb_rename_query_ready response should clarify vector vs. single bit | Minor | **Yes** | Updated Section 3.3 signal description to explicitly state that `sb_rename_query_ready` is a **parallel vector of one bit per query slot** (`MaxRenameWidth × MaxSrcRegs` bits), not a serialized single-bit response. All results are available simultaneously in the same cycle. |

### 8.2 GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| SB-S1: Multi-port read requirements | Significant | **Yes** | Same as DS SB-S1. Added Section 2.6.2. |
| SB-S2: Write-port conflict resolution not fully specified | Significant | **Partially** | The spec already covered write-port arbitration in Section 2.5 with priority ordering and pseudocode. Added a cross-source conflict summary table in Section 2.5.2 that explicitly enumerates all three pairwise conflicts (squash vs. writeback, squash vs. unset, unset vs. writeback) with priority winner, suppressed operation, and rationale. This makes the existing arbitration rules more accessible. |
| SB-M1: IQ's internal regScoreboard shadow consistency protocol not fully specified | Minor | **Yes** | Added detailed IQ shadow consistency protocol table in Section 3.6 covering all five events (dispatch addToProducers, writeback wakeDependents, dispatch addToDependents, squash, reset) with IQ shadow update, main Scoreboard update, and consistency guarantee for each. The C++ code at [inst_queue.cc:1531](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1531) (addToProducers), [inst_queue.cc:1168](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1168) (wakeDependents), [inst_queue.cc:1475](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1475) (addToDependents), and [inst_queue.cc:508-510](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L508-L510) (reset) confirms the protocol. |
| SB-M2: IQ→Scoreboard query interface (sb_iq_query_*) not listed in top-level spec | Minor | **No** | The IQ→Scoreboard interface **is** listed in the top-level spec at Section 3.3.6 with signals `sb_query_valid`, `sb_query_phys_reg`, and `sb_query_ready` (lines 1341-1347 of the top-level spec). The review used the name `sb_iq_query_*` but the spec uses `sb_query_*` — the interface is present under a different naming convention. No change needed. |

### 8.3 Kimi Review Issues

| Issue | Validated | Change |
|-------|-----------|--------|
| isAlwaysReady per-register static ROM/LUT (Option 1) recommended as default | **Already addressed** | The spec already recommends Option 1 in Section 7.4. No change needed. |
| Read port sharing: Separate ports recommended | **Already addressed** | The spec already recommends separate read ports (option 2) in Section 2.6. No change needed. |
| Storage size is negligible (~1 Kb) — banking is optional | **Already addressed** | The spec already notes the storage size is negligible and banking is optional in Sections 2.6.1 and 5. No change needed. |

### 8.4 Follow-up Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| Same-cycle bypass requirement for squash recovery writes not reflected in interface signal tables | Medium | **Yes** | Added "Same-cycle Bypass" column to all interface signal tables (Sections 3.1–3.8). The `sq_sb_set_req_valid` signal (Section 3.4) is marked "Yes — visible to Rename reads" and the `sb_rename_query_ready` signal (Section 3.3) is marked "Yes — squash recovery writes". All other signals are marked "No" or "—". The C++ code confirms: `Rename::doSquash()` calls `scoreboard->setReg()` at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976) before `Rename::renameSrcRegs()` calls `scoreboard->getReg()` at [rename.cc:1099](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099) within the same tick (both called from `Rename::tick()` at [rename.cc:426](file:///home/cp/gem5/src/cpu/o3/rename.cc#L426), with `checkSignalsAndUpdate()` at line 442 preceding `rename()` at line 444). Since C++ executes sequentially, the `setReg` from `doSquash` is visible to the `getReg` in `renameSrcRegs` in the same tick. A hardware implementation must provide a same-cycle bypass path from the squash recovery write port to the Rename read port, as documented in Section 4.4. |
| IQ shadow `regScoreboard` reset state (all-`false`) vs. main Scoreboard (all-`true`) and convergence mechanism should be documented more clearly | Medium | **Yes** | Added Section 3.6.1 ("IQ Shadow Reset State and Convergence") with a dedicated reset state asymmetry table and step-by-step convergence mechanism. The C++ code confirms: main Scoreboard initializes to all-`true` at [scoreboard.cc:40](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc#L40) (`regScoreBoard(_numPhysicalRegs, true)`), while the IQ shadow initializes to all-`false` at [inst_queue.cc:508-510](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L508-L510) (`regScoreboard[i] = false`). The IQ's own comment (lines 503-507) explains the rationale: readiness is determined by Rename's `_readySrcIdx` bits, so the IQ shadow's conservative all-busy default is safe. The convergence mechanism is documented through four pipeline events (dispatch addToProducers, dispatch addToDependents, writeback wakeDependents, squash) with the key insight that the all-`false` reset state is a conservative over-approximation that never causes incorrect readiness but may cause unnecessary dependency tracking, which is resolved by the two-level readiness check in `addToDependents()`. |

### 8.5 Second-Round Review Issues (GLM, Kimi)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| S1: Missing signal `sb_wakeup_valid` — Scoreboard→IQ wakeup not documented | GLM | Significant | **No** | The Scoreboard does **not** send a wakeup signal to the IQ. The C++ code confirms: IQ wakeup is driven by IEW via `instQueue.wakeDependents(inst)` at [iew.cc:1407](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1407), not by the Scoreboard. The Scoreboard→IQ interface is only the dispatch-time readiness query (`sb_query_ready`, Section 3.6). Added explicit clarification in Section 3.6 that the Scoreboard does NOT directly wake up the IQ, with C++ source references and timing explanation for the IEW-driven wakeup path. |
| S2: Scoreboard→IQ wakeup timing not specified (combinational vs. registered) | GLM | Significant | **Partially** | Since there is no direct Scoreboard→IQ wakeup signal, the timing question applies to the IEW→IQ wakeup path instead. Added clarification in Section 3.6 that IEW drives both IQ wakeup (`wakeDependents`) and Scoreboard update (`setReg`) in the same writeback cycle, with IQ wakeup preceding Scoreboard update. The C++ code at [iew.cc:1407](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1407) and [iew.cc:1416](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1416) confirms this ordering. |
| S3: `setReg` during squash not clearly documented for registers that become ready again | GLM | Significant | **Yes** | Added Section 2.2.4 ("Register Readiness Lifecycle") documenting the full lifecycle including the `unsetReg`→`setReg` reversal during squash recovery. The C++ code at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976) confirms `scoreboard->setReg(hb_it->newPhysReg)` is called for every squashed register, reversing the `unsetReg` that was applied at allocation time. The new section includes per-class effect analysis and cross-references to Sections 3.4 and 7.3. |
| L1: Scoreboard bit-vector size calculation could benefit from a concrete numerical example | GLM | Minor | **Yes** | Added a concrete numerical example for a 4-wide ARM configuration in Section 5, showing `NumPhysRegs = 672`, `PhysRegIdWidth = 10 bits`, total storage = 672 bits (84 bytes), and active storage = ~608 bits (76 bytes) with always-ready exclusion. |
| L2: Redundancy between bit-vector description and interface signal description | GLM | Minor | **Partially** | Removed the duplicated per-class effect table from Section 3.4 (now cross-referenced from Section 2.2.4). The remaining overlap between Sections 2.1/2.2 and Section 3 is intentional for self-containedness — each section should be readable independently. |
| L3: Missing parameter `ScoreboardWidth` (setReg/clearReg bandwidth) | GLM | Minor | **Partially** | Added a write bandwidth summary table in Section 5 showing per-source bandwidth (`Width × MaxDestRegs`) for 4-wide ARM and 8-wide RISC-V configurations. Did not add a single `ScoreboardWidth` parameter because the C++ code has no such parameter — bandwidth differs per write source and is derived from existing pipeline-width parameters. |
| Wakeup timing from Scoreboard to IQ could be more explicit | Kimi | Significant | **Partially** | Same as GLM S1/S2. Added clarification in Section 3.6. |
| `setReg`/`unsetReg` interaction with squash not fully documented | Kimi | Significant | **Yes** | Same as GLM S3. Added Section 2.2.4. |
| Missing discussion of Scoreboard's role in the overall pipeline (why it exists) | Kimi | Medium | **Yes** | Added "Pipeline role" paragraph in Section 1 (Block Overview) explaining why the Scoreboard exists: out-of-order execution decouples register allocation from result production, requiring a readiness tracker to prevent stale data reads. The Scoreboard provides O(1)-query readiness tracking that enables Rename hazard detection and IQ dependency initialization. |

### 8.6 Third-Round Review Issues (GLM, MM)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| No explicit error handling for invalid phys_reg indices | GLM | LOW | **Yes** | Added "Bounds checking" paragraph in Section 2.1 noting the C++ `assert()` checks ([scoreboard.hh:105,122,142](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L105)) and the hardware implementation choice (omit for efficiency, or include as debug assertion). The C++ code confirms bounds checking is debug-only — `assert()` is compiled out in release builds. |
| Banking scheme grouping not fully justified | GLM | LOW | **Yes** | Added "Grouping rationale" paragraph in Section 2.6.1 explaining why VecReg+VecElemReg share a bank (accessed together, combined size), why VecPred+MatReg+CCReg are grouped (small, infrequently accessed), and why MiscReg is isolated (bypassable for most ISAs). |
| Multi-cycle query dismissed without quantitative analysis | GLM / MM | LOW | **Yes** | Added quantitative latency impact analysis in Section 2.6.2 Option B: 1 additional cycle of Scoreboard query latency increases branch mispredict penalty by 14–20% for typical 4–8 wide O3 pipelines. This justifies the "not recommended" classification with concrete numbers. |
| Reset protocol interaction with in-flight operations — no drain requirement specified | GLM | LOW | **Yes** | Added "Drain requirement" paragraph in Section 2.7.2 requiring full pipeline drain before `sb_reset_valid` assertion. The C++ code has no runtime reset path (construction-only initialization at [scoreboard.cc:40](file:///home/cem5/src/cpu/o3/scoreboard.cc#L40)), so the hardware must enforce this explicitly. |
| IQ shadow edge case after squash (consumer shadow remains `false` while main SB shows `true`) | GLM | MEDIUM | **Already addressed** | The spec already documents this in Section 3.6 (consistency table, "Squash" row) and Section 3.6.1 (convergence mechanism). The IQ shadow is not corrected on squash because squashed instructions are removed from the IQ; the shadow converges through normal pipeline operation. No change needed. |
| `isAlwaysReady()` storage option (b) remapping table not described in detail | MM | LOW | **Yes** | Added "Remapping table structure (option b)" paragraph in Section 2.3 describing the table structure (`NumPhysRegs` entries, each `ceil(log2(NumActiveRegs+1))` bits), a concrete numerical example (672 × 10 = 6720 bits for 4-wide ARM), and the conclusion that option (b) is not area-efficient for typical configurations. |
| `sb_reset_valid` not present in top-level spec | MM | LOW | **Yes** | Added a top-level spec gap note in Section 3.8 flagging that `sb_reset_valid` should be added to the top-level architecture spec's Scoreboard interface table. This is a top-level spec issue, not a block spec issue, but the note ensures it is tracked. |
| Filter for non-renameable squash-recovery setReg optimization location (producer vs. consumer) not explicit | MM | MEDIUM | **Yes** | Updated Section 3.4 to explicitly specify that the filter must be applied at the producer (Rename side) — Rename should only assert `sq_sb_set_req_valid` for registers that pass the `!isAlwaysReady() && !isRenameable()` check. This avoids unnecessary signal toggling and reduces write-port arbiter input fan-in. |
| Read-port fanout "feasible up to ~8–16" claim is implementation-specific | MM | LOW | **Yes** | Added technology-node qualifier in Section 2.6.2: the range assumes a 7nm-class process and may vary significantly by technology node and register file implementation style. |
| `wb_sb_set_pinned_writes_remaining` IEW block spec cross-reference missing | MM | LOW | **Yes** | Added explicit cross-reference in Section 3.7: "see IEW Block Spec, Section 2.4 — Pinned-Writes Gating". |
| SMT cross-thread signal multiplexing not described in detail for 4+ thread designs | MM | LOW | **Yes** | Added "Hardware implementation" paragraph in Section 2.8.2 describing `tid`-indexed mux implementation: simple OR for write signals (single-thread ownership), `NumThreads`-to-1 mux for read signals, and timing impact analysis for `NumThreads ≥ 4`. |
| `freeingInProgress` cross-reference to FreeList spec is implicit | MM | LOW | **Yes** | Added explicit cross-references in Section 2.8.4: "See the FreeList block spec (Section 2.5) for the `freeingInProgress` drain protocol and the Rename block spec (Section 3.5.4) for the squash recovery sequence." |
| Cross-references to IQ spec (wakeup bypass) and Rename spec (filter compatibility) should be explicit | MM | LOW | **Yes** | Updated Section 3.6 with explicit cross-references: "see IQ Block Spec, Section 3.4 — Wakeup Interface" and "see Rename Block Spec, Section 3.5.4 — Squash Recovery Interface". |

### 8.7 Fourth-Round Review Issues (DS, GLM, MM)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| IQ shadow `isAlwaysReady()` short-circuit not documented in consistency table | DS | Medium | **Yes** | Updated Section 3.6 consistency table to document `isAlwaysReady()` checks on all three IQ shadow paths: `addToProducers()` ([inst_queue.cc:1517](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1517)), `wakeDependents()` ([inst_queue.cc:1120](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1120)), and `addToDependents()` ([inst_queue.cc:1473](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1473)). The C++ code confirms all three paths check `isAlwaysReady()` before accessing `regScoreboard`, mirroring the main Scoreboard's short-circuit behavior. The DS review's claim that "the IQ shadow does not implement `isAlwaysReady()` short-circuiting" is incorrect — the C++ code shows it does on all paths. However, the block spec's documentation of these checks was incomplete, which was a valid gap. |
| IQ shadow `isAlwaysReady()` checks not documented in convergence mechanism (Section 3.6.1) | DS | Medium | **Yes** | Updated Section 3.6.1 convergence mechanism steps 1–3 to mention the `isAlwaysReady()` checks: `addToProducers()` skips always-ready registers before writing `false`, `addToDependents()` checks `isAlwaysReady()` before reading the shadow (now step 2 of 3 in the readiness check order), and `wakeDependents()` skips always-ready registers before writing `true`. |
| Same-cycle bypass should be defined as explicit internal signal | GLM | Medium | **Yes** | Added internal bypass signal definition in Section 4.4 with pseudocode showing per-query-slot CAM match (`sq_bypass_hit`) ORed with storage array output and `isAlwaysReady` result. Noted that bypass is only needed on the Rename read path. |
| `isAlwaysReady` LUT interface not defined as signal | GLM | Medium | **Yes** | Added internal LUT interface signal table in Section 7.4 defining `is_always_ready` as a 1-bit combinational lookup per query/write slot, indexed by flat index, implemented as a read-only ROM fused at synthesis time. |
| `freeingInProgress` — Scoreboard's lack of knowledge should be explicit | GLM | Low | **Yes** | Added explicit statement in Section 2.8.4: "The Scoreboard has no knowledge of `freeingInProgress` and does not need it — the mechanism is entirely internal to the Rename/FreeList blocks." |
| Squash recovery filtering savings not quantified | GLM | Low | **Yes** | Added filtering savings estimate in Section 3.4: for 4-wide ARM, filter reduces squash recovery writes from 8 slots to ~0–2; for x86/RISC-V, eliminates them entirely. |
| MM review claims writeback > unsetReg priority (Section 17.3.3) | MM | — | **No** | The MM review's write-port priority order is incorrect. The block spec correctly specifies unsetReg > writeback (priority 2 > 3). If writeback had higher priority, a register being both written back and re-allocated in the same cycle would incorrectly remain "ready" despite the new producer not having produced its result. The C++ code's implicit ordering (rename before writeback within a tick) and the block spec's rationale (Section 2.5.2) confirm unsetReg must win. No change needed. |
| MM review claims squash recovery latency is 2 cycles (Section 17.3.4) | MM | — | **No** | The MM review's squash recovery latency is incorrect. The C++ code shows same-cycle execution: `Rename::doSquash()` calls `scoreboard->setReg()` at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976) before `Rename::renameSrcRegs()` calls `scoreboard->getReg()` at [rename.cc:1099](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099) within the same tick. The block spec correctly documents this as same-cycle with a bypass path (Section 4.4). No change needed. |

### 8.8 Fifth-Round Review Issues (DS, GLM, Kimi, MM)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| Option (b) SRAM savings estimate could mislead — no "Not Recommended" label | DS SB-4, K-SB-3, MM SB-4 | Low | **Yes** | Added "Not Recommended for typical configurations" label to the option (b) heading in Section 2.3. Restructured the paragraph to lead with the conclusion (savings are outweighed by remapping table cost) rather than listing savings first. The C++ code uses option (a) (include all entries with `isAlwaysReady` gating). |
| Banking scheme assumes flat-index contiguity without explicit dependency note | DS SB-5, K-SB-4, MM SB-5 | Low | **Yes** | Added "Dependency on flat-index contiguity" paragraph in Section 2.6.1 noting that banking relies on per-class contiguous flat indices from `PhysRegId::flatIndex()`, and that any hardware deviation in index allocation must update bank decode logic. |
| `addToDependents` three-level readiness check complex — needs decision tree | DS SB-6, K-SB-5, MM SB-6 | Low | **Yes** | Added decision tree pseudocode in Section 3.6.1 showing the three-step readiness check: `_readySrcIdx` → `isAlwaysReady()` → `regScoreboard[src_flat]` → dependency. Matches C++ code at [inst_queue.cc:1473-1475](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1473). |
| Squash recovery filter description is double-negative heavy | DS SB-7, K-SB-6, MM SB-7 | Info | **Yes** | Restructured Section 3.4 filter description to lead with "non-serializing fixed-mapping registers" as the primary description, with the logical expression `!isAlwaysReady() && !isRenameable()` in parentheses as an implementation note. |
| `wb_sb_set_pinned_writes_remaining` signal name ambiguous — implies Scoreboard interface signal | GLM Issue 1 | Medium | **Yes** | Renamed the Section 3.7 note from `wb_sb_set_pinned_writes_remaining` to "pinned-writes counter" with the C++ field name `numPinnedWritesToComplete` and source reference. The old signal name used the `wb_sb_set_` prefix which incorrectly implied it was a Scoreboard interface signal. |
| Per-bank worst-case read port counts not quantified | GLM Issue 2 | Medium | **Yes** | Added per-bank worst-case read port count table in Section 2.6.2 for 4-wide ARM and 8-wide RISC-V configurations. Identified IntReg bank as the bottleneck (32 ports for 8-wide RISC-V), and recommended Option C for such configurations. |
| Same-cycle bypass CAM cost not quantified | GLM Issue 1 (5th round) | Medium | **Yes** | Added bypass CAM cost table in Section 4.4 showing comparator counts for 4-wide ARM (96), 6-wide ARM (216), and 8-wide RISC-V (384). Noted that a broadcast CAM structure can reduce the cross-product comparator array. |
| Squash vs. writeback suppression is optimization, not correctness | GLM Issue 3 | Low | **Yes** | Added clarification note in Section 2.5.2 that for the squash `setReg` vs. writeback `setReg` conflict, both write the same value (`true`), so suppression is an optimization rather than a correctness requirement. This contrasts with the other two conflicts where priority determines the correct architectural state. |
| Reset drain handshake protocol not specified | GLM Issue 4 | Low | **Yes** | Added drain handshake protocol description in Section 2.7.2: the commit stage signals `pipeline_drained`, and only then may `sb_reset_valid` be asserted. The Scoreboard does not generate its own drain acknowledgment; it relies on CPU-wide drain coordination. |
| Top-level spec timing table ambiguity for WB→Scoreboard | GLM Issue 5 | Low | **Yes** | Added "Signal assertion vs. storage update" clarification in Section 4.2 explaining that the top-level spec's "Combinational (same-cycle)" refers to signal assertion by the producer, while the block spec's "Registered (end-of-cycle)" refers to storage update in the Scoreboard. Both are correct — they describe different points in the signal path. |
| Top-level spec signal widths underspecified (scalar vs. vectorized) | DS SB-1, K-SB-2, MM SB-1, X-12 | Low | **Yes** | Added signal width convention note at the top of Section 3 explaining the relationship between top-level scalar widths (per-slot semantics) and block-level vectorized widths (full bundle). Cross-referenced cross-block observation X-12. |
| `sb_reset_valid` missing from top-level spec | DS SB-3, K-SB-1, MM SB-3, X-13 | Medium | **Already flagged** | The block spec already flags this gap in Section 3.8. Added cross-reference to cross-block observation X-13 in the new Section 3 header note. This is a top-level spec issue. |
| Per-class tables have minor redundancy between Section 2.3 and Section 5 | K-SB-7 | Info | **Yes** | Added cross-reference in Section 5 storage size paragraph pointing to the per-class behavior table in Section 2.3 and the concrete numerical example in Section 5. |
| Function call mapping table lacks consumer annotations and full signal pairs | K-SB-8, DS SB-2 | Info | **Yes** | Expanded Section 6 mapping table: split `getReg` into separate Rename and IQ rows with full request+response signal pairs; added `sb_unset_phys_reg`, `wb_sb_set_phys_reg`, and `sq_sb_set_phys_reg` to the `setReg`/`unsetReg` rows. |
| `MaxPinnedWrites` parameter missing C++ reference | GLM Issue 9 | Info | **Yes** | Added C++ reference to `numPinnedWritesToComplete` in [rename_map.hh:211-215](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L211-L215) in the Section 5 design parameters table. |
| Banking scheme sensitivity to ISA variation not analyzed | GLM Issue 3 | Low | **Yes** | Added "ISA variation impact" paragraph in Section 2.6.1 noting that the five-bank grouping is based on typical ARM/RISC-V and may need adjustment for ISAs with different register class distributions. |
| Multi-cycle query dismissal too specific to 4–8 wide | GLM Issue 4 | Low | **Yes** | Added nuance in Section 2.6.2 Option B: for narrow (2-wide) configs the relative cost is smaller but still negative; for very wide (≥12-wide) configs where banking alone is insufficient, Option C is preferred over multi-cycle query. |
| Cross-block observations X-14, X-15 not referenced in block spec | Cross-block | Info | **Yes** | Added cross-block observations note at the top of Section 3 referencing X-12, X-13, X-14, X-15 with brief descriptions and cross-references to relevant spec sections. |
| IQ→Scoreboard signal naming inconsistency in mapping table | DS SB-2, MM SB-2 | Info | **No** | The mapping table correctly uses `sb_rename_query_*` for Rename and `sb_query_*` for IQ — these are different interfaces with different naming conventions, which is intentional. The table now includes full signal pairs for both paths (fixed via K-SB-8 resolution above). No naming inconsistency exists. |
| Multi-ISA `is_always_ready` LUT not addressed | GLM Issue 7 | Info | **No** | The spec recommends a synthesis-time ROM (Section 7.4, Option 1) which is ISA-specific by design. For multi-ISA or runtime-configurable designs, the LUT would need to be a RAM loaded at context-switch time — this is a system-level design decision outside the scope of this block spec. The current recommendation is correct for single-ISA hardware. |
| `unblock()`/`block()` methods in IQ | GLM Issue 14 | Info | **No** | These are IQ-internal methods that do not interact with the Scoreboard. The Scoreboard is only queried at dispatch time; after dispatch, the IQ manages readiness through its own shadow and `wakeDependents()`. Not relevant to the Scoreboard block spec. |
| 7nm read-port fanout formula | GLM Issue 8 | Info | **No** | Providing a technology-node-specific formula is outside the scope of a microarchitecture spec. The existing qualifier ("this range assumes a 7nm-class process and may vary significantly") is sufficient. Physical design teams should derive exact numbers from their technology library. |

### 8.9 Sixth-Round Review Issues (DS, GLM, Kimi, MM)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| Backward control bus interactions not documented | DS §3.9, GLM §3.9 | Medium | **Yes** | Added Section 3.9 documenting how `bc_rename_squash` and `bc_iew_squash` indirectly affect the Scoreboard through the pipeline stages that drive its interfaces. The C++ code confirms: `Rename::doSquash()` is triggered by squash signals and calls `scoreboard->setReg()`; IEW squash causes instructions to fail the `!inst->isSquashed()` precondition, suppressing writeback `setReg`. The Scoreboard does not directly consume backward control bus signals — the effects are fully captured by existing interface signals. |
| C++ `std::vector<bool>` packing not noted — hardware may replicate | Kimi §7.8, MM §2.1 | Low | **Yes** | Added "C++ storage class" paragraph in Section 2.1 noting that the C++ `std::vector<bool>` ([scoreboard.hh:75](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L75)) is a packed bit-vector specialization. A hardware implementation should use a flat bit array or dedicated register file, not replicate the C++ packing. The packing is an implementation detail of the simulation model. |
| Per-register state machine not visualized | Kimi §4.3 | Low | **Yes** | Added per-register state machine diagram in Section 2.2.4 showing the two-state (ready/busy) machine with `setReg`/`unsetReg` transitions and the squash recovery `setReg` reversal path. Each entry is independent — there is no global Scoreboard state. |
| `numPhysRegs` dead code in release builds not documented | Kimi §7.1 | Low | **Yes** | Expanded the bounds checking paragraph in Section 2.1 to note that `numPhysRegs` ([scoreboard.hh:78](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L78)) is only used by `assert()` calls and is dead in release builds (`NDEBUG` defined), with `GEM5_CLASS_VAR_USED` suppressing the unused-variable warning. A hardware implementation does not need to store `numPhysRegs`. |
| Bit-vector hardware implementation options not documented | DS §5.4 | Low | **Yes** | Added "Bit-vector hardware implementation options" paragraph in Section 5 describing three implementation choices: flip-flop array (small configs), multi-ported register file (most configs), and banked register file (large/wide configs). Cross-references Section 2.6.1 for banking details. |
| Combinational logic gate count estimates | Kimi §9.5 | Info | **No** | Technology-node-specific gate count estimates are outside the scope of a microarchitecture spec. The existing port count and storage size analysis (Sections 2.6.2, 5) provides sufficient information for physical design teams to derive implementation-specific estimates. |
| Critical path timing estimate (35–70 ps at 7nm) | Kimi §9.6 | Info | **No** | Technology-node-specific timing estimates are outside the scope of a microarchitecture spec. The existing critical path analysis (Section 4.1, 4.4) identifies the path components (`isAlwaysReady` ROM → MUX → storage read → bypass CAM OR → output) which is sufficient for physical design teams to perform their own timing analysis. |
| PyMTL3 interface file cross-references | GLM §8.3 | Info | **No** | PyMTL3 interface files are implementation artifacts that may change independently of the spec. The block spec documents the logical interface signals; specific implementation file mappings belong in the implementation documentation, not the architecture spec. |
| PyMTL3 `RenameScoreboardSetReq` naming inconsistency (`sb_set_*` vs `sq_sb_set_*`) | GLM §11 #3 | Info | **No** | This is a PyMTL3 implementation naming issue, not a spec issue. The block spec's `sq_sb_set_*` naming correctly disambiguates the squash recovery path from the writeback path. The PyMTL3 implementation should be updated to match the spec naming, not the other way around. |

### 8.10 Seventh-Round Review Issues (DS, GLM, Kimi)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| SB-R2/SB-G2: IEW block spec Scoreboard interface width mismatch — `wb_sb_set_req_valid` defined as width 1 (scalar) in IEW block spec §3.9 vs. `wbWidth × MaxDestRegs` (vectorized) in Scoreboard block spec §3.7 | DS, GLM | MEDIUM | **Yes** | Added cross-block consistency note in Section 3.7 documenting the scalar-vs-vectorized width convention difference. The C++ code at [iew.cc:1380](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1380) processes multiple writeback instructions per cycle, confirming the vectorized width is correct for the physical interface. The IEW block spec should be updated to use vectorized widths or add an explicit scalar-to-vectorized mapping note. |
| SB-R3/SB-G3: `wb_sb_set_pinned_writes_remaining` signal conflict — IEW block spec §3.9 includes this signal as part of the Scoreboard interface, while Scoreboard block spec §3.7 explicitly states the pinned-writes counter is not part of the Scoreboard interface | DS, GLM | MEDIUM | **Yes** | Added cross-block consistency note in Section 3.7 documenting the signal conflict and the two mutually exclusive approaches: (a) IEW-internal tracking (recommended, matches C++ at [iew.cc:1416](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1416)), or (b) Scoreboard-internal tracking (alternative, adds per-register counter state). The top-level spec (Section 3.3.10, line 1725) agrees with approach (a). A hardware implementation should choose one approach consistently across both blocks. |
| SB-R4/SB-G4: IQ block spec Scoreboard query interface width mismatch — `sb_query_*` signals defined as scalar (width 1) in IQ block spec §3.3 vs. vectorized (width `MaxDispatchWidth × MaxSrcRegs`) in Scoreboard block spec §3.5–3.6 | DS, GLM | MEDIUM | **Yes** | Added cross-block width note in Section 3.5 documenting the scalar-vs-vectorized convention difference. The IQ block spec already has a "Width note — scalar vs. vectorized Scoreboard query" paragraph (IQ Block Spec, Section 3.3) explaining the difference. The two conventions are compatible — scalar describes per-slot semantics, vectorized describes the full physical bundle. A hardware implementation using the recommended approach (receiving ready bits from Rename, Section 2.6 option 3) does not need the `sb_query_*` interface, eliminating the width discrepancy. |
| SB-R5/SB-G5: `sb_reset_valid` missing from top-level spec interface tables | DS, GLM | LOW | **Already flagged** | The block spec already flags this gap in Section 3.8 with a "Top-level spec gap note." The top-level spec's Section 7 (Summary of Interfaces) lists three Scoreboard interfaces (Rename↔Scoreboard, IEW→Scoreboard, IQ↔Scoreboard) but does not include a CPU control→Scoreboard reset interface. This is a top-level spec issue — the block spec is correct. |
| SB-R6/SB-G6: `_numMiscRegs` parameter in C++ Doxygen comment but not in constructor signature | DS, GLM | INFO | **No** | The C++ constructor at [scoreboard.hh:83](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L83) documents `_numMiscRegs` in the Doxygen comment, but the actual signature at [scoreboard.cc:38-39](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc#L38-L39) only takes `_name` and `_numPhysicalRegs`. The block spec correctly does not mention `_numMiscRegs`. This is a minor C++ documentation inconsistency, not a spec issue. No change needed. |

### 8.11 Eighth-Round Review Issues (DS, GLM, Kimi)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| SB-F-1 / F-1: Free (unallocated) physical registers always appear ready — not explicitly documented | DS, GLM | Medium | **Yes** | Added "Implication for free (unallocated) registers" paragraph in Section 2.1 after the initialization statement. The C++ code at [scoreboard.cc:40](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc#L40) confirms `regScoreBoard(_numPhysicalRegs, true)` — all entries initialize to `true` and only `unsetReg` (called at allocation) can set them to `false`. Free registers are never `unsetReg`'d, so they always return `true` from `getReg()`. |
| SB-F-2 / F-2: `getReg()` is `const` in C++ — read-only nature not noted | DS, GLM | Low | **Yes** | Added note after Section 2.2.3 source reference that `getReg()` is declared `const` at [scoreboard.hh:95](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95), confirming it is a read-only operation with no side effects. |
| SB-F-3 / F-3: WAW hazard query port sharing not quantified | DS, GLM | Low | **Yes** | Updated Section 2.6.2 read port table to include WAW query port demand (`MaxRenameWidth × MaxDestRegs` for ARM). Updated WAW hazard entry in Section 2.2.3 to explicitly state multiplexing and quantify additional port demand. The C++ code at [rename.cc:1195-1201](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1195-L1201) confirms `handleMiscRegWaW()` calls `scoreboard->getReg()` on destination registers. |
| SB-I-1 / I-1: WAW hazard query interface not separately defined | DS, GLM | Medium | **Yes** | Updated Section 2.2.3 WAW hazard entry to explicitly state that WAW queries are multiplexed onto the same read ports as source readiness checks, with quantified additional port demand. Did not add separate `sb_rename_waw_query_*` signals because the C++ code uses the same `scoreboard->getReg()` call for both, and multiplexing is the natural hardware mapping. |
| SB-I-3 / I-3: No explicit signal for `isAlwaysReady` check result | DS, GLM | Info | **Yes** | Added "Note on `isAlwaysReady` visibility" paragraph in Section 2.3 clarifying that the check is entirely internal to the Scoreboard and consumers only see the final ready/not-ready result. |
| SB-T-1 / T-1: Same-cycle bypass CAM cost on critical path not fully analyzed | DS, GLM | Medium | **Yes** | Added "Critical path impact" paragraph in Section 4.4 analyzing the timing impact of the bypass CAM on the Rename critical path, with three optimization strategies: early squash address broadcast, partitioned CAM, and speculative bypass with late correction. |
| SB-T-2 / T-2: IQ dispatch query timing relative to Rename `unsetReg` not explicitly stated | DS, GLM | Low | **Yes** | Added timing note in Section 3.5 clarifying that the IQ's dispatch-time query observes the Scoreboard state as of the previous cycle's writes, due to the registered nature of `unsetReg`. |
| SB-T-3 / T-3: Reset timing — in-flight query responses during active pipeline | DS, GLM | Info | **Yes** | Added "In-flight query responses" paragraph in Section 2.7.2 clarifying that the drain requirement guarantees all in-flight responses are consumed before reset. |
| SB-H-1 / H-1: No discussion of clock gating / power management | DS, GLM | Medium | **Yes** | Added "Clock gating / power management" paragraph in Section 2.6.1 noting that the MiscReg bank can be entirely clock-gated for ISAs where all misc registers are serializing, and that banking naturally enables per-bank clock gating. |
| SB-H-2 / H-2: No discussion of error detection / parity | DS, GLM | Low | **Yes** | Added "Error detection consideration" paragraph in Section 5 noting that a single parity bit per bank adds negligible area and can detect single-bit errors. |
| SB-H-3 / H-3: Multi-ported register file implementation guidance insufficient | DS, GLM | Low | **Yes** | Updated Section 5 implementation options with transition thresholds: flip-flop array for `NumPhysRegs` ≤ 256, multi-ported register file for 256 < `NumPhysRegs` ≤ 1024, banked register file for `NumPhysRegs` > 1024 or ≥8-wide. |
| SB-H-4 / H-4: Rename-initiated propagation (Option C) bundle width not quantified | DS, GLM | Info | **Yes** | Updated Section 2.6 Option 3 to quantify the Rename→IEW bundle width increase: `MaxDispatchWidth × MaxSrcRegs` bits (e.g., 12 bits for 4-wide ARM, 24 bits for 8-wide RISC-V). |
| SB-TL-1: `sb_reset_valid` missing from top-level spec | DS, GLM | Medium | **Already flagged** | Already flagged in Section 3.8. This is a top-level spec issue — the block spec is correct. |
| SB-TL-2: Signal width convention difference | DS, GLM | Low | **Already addressed** | Already documented in Section 3 header note. |
| SB-TL-3: Top-level spec mentions `sb_set_pinned_count` | DS, GLM | Low | **Already addressed** | Already addressed in Section 3.7 — the block spec correctly states the pinned-writes counter is not part of the Scoreboard interface. |
| C-1: Section 2.2.3 IQ query vs Section 3.6 "Scoreboard does NOT directly wake up the IQ" juxtaposition | GLM | Low | **Yes** | Added parenthetical in Section 2.2.3 IQ entry clarifying that the IQ query is "one-time initialization only; subsequent readiness tracking uses the IQ's internal shadow — see Section 3.6." |
| C-2: `NumRenameReadPorts` and `NumIQReadPorts` as configurable parameters vs recommendation of separate read ports | GLM | Info | **Yes** | Added note in Section 5 after the parameter table clarifying that these parameters are derived from pipeline width and ISA-specific register counts, not independently configurable. |
| CL-1: Section 2.4 mixes Scoreboard and IEW concerns | GLM | Low | **Yes** | Added boundary note at the beginning of Section 2.4 clarifying that the section describes IEW-internal logic that determines when `wb_sb_set_req_valid` is asserted; the Scoreboard only receives the gated signal. |
| CL-3: Signal naming convention could be more consistent | GLM | Info | **Yes** | Added "Signal naming convention" note in Section 3 header explaining the prefix conventions (`sb_unset_*`, `sq_sb_set_*`, `wb_sb_set_*`, `sb_rename_query_*`, `sb_query_*`) and their rationale. |
| R-2: Write-port arbitration described in Section 2.5 and again in Section 4.3 | GLM | Low | **Yes** | Added cross-reference in Section 4.3 pointing to Section 2.5 for the full arbitration specification and conflict resolution rules. |
| SB-X-2: Scoreboard query vs. IQ internal shadow — dispatch-time query clarification | DS | Info | **Yes** | Addressed via C-1 change — the IQ entry in Section 2.2.3 now clarifies that the dispatch-time query is one-time initialization and subsequent tracking uses the IQ shadow. |

### 8.12 Ninth-Round Review Issues (DS, GLM, Kimi)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| Bypass CAM width-dependent recommendation missing — spec lists three optimization strategies but does not give concrete width-dependent guidance | GLM §6.2.1, Kimi §5.2.1 | Medium | **Yes** | Added width-dependent recommendation table in Section 4.4: ≤4-wide → full cross-product CAM; 6-wide → partitioned CAM by register-class bank; ≥8-wide → speculative bypass with late correction. The C++ code has no bypass CAM (sequential execution provides natural same-cycle visibility), so this is purely a hardware implementation concern. The recommendation is based on the comparator counts quantified in the existing bypass CAM cost table. |
| Write-port arbitration priority decision timing not explicitly stated as combinational | GLM §6.2.2, Kimi §5.2.2 | Medium | **Yes** | Added explicit statement in Section 2.5.3 that the priority decision is combinational and occurs before the registered write — the winning value is selected combinationally from the write sources, and only the winning value is latched into storage at the end of the cycle. Suppressed writes are never applied to storage. The C++ code uses sequential execution within the same tick (squash → rename → writeback), which naturally provides this ordering; hardware must make it explicit. |

### 8.13 Tenth-Round Review Issues (DS, GLM, Kimi)

| Issue | Source | Severity | Validated | Change |
|-------|--------|----------|-----------|--------|
| SB-DS-3: Squash-vs-unset write-port arbitration edge case should be stated more prominently as a design requirement | DS | Minor | **Yes** | Strengthened Section 2.5.2 squash-vs-unset conflict language: added "Design requirement" label with explicit correctness consequence (register would remain busy after squash recovery, causing a persistent readiness tracking error). The C++ code's sequential execution (squash before rename within a tick) makes this implicit; hardware must handle it explicitly. |
| SB-DS-8 / M-3 / G-3: `wb_sb_set_pinned_writes_remaining` signal conflict — approach (a) vs. (b) presented as equally viable | DS, GLM, Kimi | Medium | **Yes** | Updated Section 3.7 cross-block consistency note to state that approach (a) (IEW-internal tracking) is the **required** approach, not merely recommended. The C++ code at [iew.cc:1416](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1416) confirms IEW-internal tracking — the check `pinnedWritesToComplete == 0` is performed before `scoreboard->setReg()` is called. Approach (b) (Scoreboard-internal tracking) is explicitly marked as not recommended. Both block specs must use approach (a) consistently. |
| SB-DS-1 / M-1 / G-1: `sb_reset_valid` missing from top-level spec | DS, GLM, Kimi | Major | **Valid — top-level spec issue** | The block spec already defines `sb_reset_valid` in Section 3.8 and flags the top-level spec gap. No block spec change needed — this requires a top-level spec update (add `sb_reset_valid` to Scoreboard interface table and Section 7 Summary of Interfaces). |
| SB-DS-9 / M-2 / G-2: Signal width convention inconsistency (scalar vs. vectorized) | DS, GLM, Kimi | High | **Valid — already documented** | The block spec already documents this in the Section 3 header note. No change needed — the top-level spec should adopt or note the convention. |
| SB-DS-6 / m-3 / G-6: C++ Doxygen `_numMiscRegs` parameter not in actual constructor signature | DS, GLM, Kimi | Info | **Valid — C++ doc bug** | The C++ Doxygen comment at [scoreboard.hh:83](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L83) mentions `_numMiscRegs` but the actual constructor at [scoreboard.cc:38-39](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc#L38-L39) only takes `_name` and `_numPhysicalRegs`. The block spec correctly does not mention `_numMiscRegs`. No spec change needed — this is a C++ documentation bug. |
| SB-DS-4 / m-1 / G-4: Section 2.4 describes IEW-internal logic, not Scoreboard functionality | DS, GLM, Kimi | Minor | **Valid — already mitigated** | Section 2.4 already has a boundary note clarifying that the content describes IEW-internal logic. The context is necessary to explain when `wb_sb_set_req_valid` is asserted. No change needed. |
| SB-DS-5 / m-2 / G-5: Section 8 (Review Issue Resolutions) is very long | DS, GLM, Kimi | Info | **Valid — structural preference** | The section is necessary for traceability. Could be moved to an appendix in a future revision. No change needed. |
