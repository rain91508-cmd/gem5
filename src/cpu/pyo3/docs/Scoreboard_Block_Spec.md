# Scoreboard — Block-Level Specification

**Block:** Scoreboard (Physical Register Readiness Tracker)
**Scope:** Tracks which physical registers have valid data, enabling correct out-of-order dispatch and wakeup
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.12, 3.3.3, 3.3.6, 3.3.10)

---

## 1. Block Overview

The Scoreboard is a centralized readiness tracker for all physical registers in the O3 pipeline. It maintains a single ready-bit per physical register, indexed by flat physical register ID. The block supports three operations:

- **`setReg(phys_reg)`** — Mark a register as ready. Driven by Writeback (result available) and Rename squash recovery (restore architectural state).
- **`unsetReg(phys_reg)`** — Mark a register as not-ready (busy). Driven by Rename when a destination physical register is allocated for a writing instruction.
- **`getReg(phys_reg)`** — Query whether a register is ready. Driven by Rename (source operand readiness) and IQ (dispatch-time dependency initialization).

All three operations short-circuit for `isAlwaysReady()` registers, which are always reported as ready and never modified in the storage array (see Section 2.3).

In gem5, the Scoreboard is implemented in [scoreboard.hh](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh) and [scoreboard.cc](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc). It is a simple `std::vector<bool>` with no synchronization logic — inter-stage ordering is handled by the TimeBuffer scheduling model. A hardware implementation must provide explicit write-port arbitration (see Section 2.5).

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

The flat index is the same one used by `PhysRegId::flatIndex()` — see [reg_class.hh:493-494](file:///home/cp/gem5/src/cpu/reg_class.hh#L493-L494). The total width `NumPhysRegs` equals the sum of per-class physical register counts (renameable classes) plus the number of misc registers.

**Initialization:** All entries are set to `true` (ready) at construction ([scoreboard.cc:40](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc#L40)). This matches the architectural reset state: all physical registers that are mapped at reset are ready.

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
| Writeback | `wb_sb_set_req_valid` | Result written to PhysRegFile; dependent instructions can now read this register. Gated by pinned-writes counter — see Section 2.4. |
| Rename (squash recovery) | `sb_set_req_valid` | Restores readiness for squashed mappings. For renameable registers this is redundant (unreachable until recycled); for non-`isAlwaysReady()` misc registers it is the only recovery mechanism — see Section 2.3. |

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
| Rename | `sb_unset_req_valid` | Destination register allocated for a writing instruction. Subsequent `getReg()` queries for this register will return `false` until writeback calls `setReg()`. |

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
| Rename | `sb_rename_query_valid` / `sb_rename_query_ready` | Source operand readiness check at rename time. Populates `_readySrcIdx` in the DynInst bundle — see [rename.cc:1099-1113](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099-L1113). |
| IQ | `sb_query_valid` / `sb_query_ready` | One-time readiness initialization at dispatch time. The IQ uses this to initialize its internal dependency graph — see Section 3.3.6 of the parent spec. |

**Source:** [scoreboard.hh:L95-L108](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95-L108).

### 2.3 `isAlwaysReady()` Short-Circuit

All three Scoreboard operations (`setReg`, `unsetReg`, `getReg`) check `phys_reg.isAlwaysReady()` before accessing the storage array. If the check returns `true`, the operation short-circuits:

- `setReg` / `unsetReg`: No write to storage (the entry is never meaningful).
- `getReg`: Always returns `true` without reading storage.

**`isAlwaysReady()` resolution chain** (in gem5):

```
PhysRegId::isAlwaysReady()
  → RegClass::isSerializing(RegId)
    → RegClassOps::serializing(RegId)
      → default: !RegId.isRenameable()
```

Source: [reg_class.hh:488-491](file:///home/cp/gem5/src/cpu/reg_class.hh#L488-L491) (`isAlwaysReady`), [reg_class.hh:186-190](file:///home/cp/gem5/src/cpu/reg_class.hh#L186-L190) (default `serializing`).

**Per-class behavior summary:**

| Register Class | Renameable | Default `serializing()` | `isAlwaysReady()` | Scoreboard Entry |
|----------------|------------|------------------------|-------------------|------------------|
| `IntRegClass` | Yes | `false` | `false` | **Active** — set/unset/get operate on storage |
| `FloatRegClass` | Yes | `false` | `false` | **Active** |
| `VecRegClass` | Yes | `false` | `false` | **Active** |
| `VecElemClass` | Yes | `false` | `false` | **Active** |
| `VecPredRegClass` | Yes | `false` | `false` | **Active** |
| `MatRegClass` | Yes | `false` | `false` | **Active** |
| `CCRegClass` | Yes | `false` | `false` | **Active** |
| `MiscRegClass` (default) | No | `true` (default) | `true` | **Bypassed** — all ops short-circuit |
| `MiscRegClass` (non-serializing ISA override) | No | `false` (ISA override) | `false` | **Active** — must track readiness |

The default `serializing()` returns `!id.isRenameable()`, so all misc registers are serializing (`isAlwaysReady() == true`) by default. ISA-specific overrides can change this for individual misc registers — see Section 7 for per-ISA analysis.

**Hardware implication:** For `isAlwaysReady() == true` registers, the Scoreboard storage entry exists but is never read or written. A hardware implementation may either (a) include the entry and gate access with the `isAlwaysReady` check (gem5's approach), or (b) exclude these registers from the storage entirely and resolve readiness in the combinational `isAlwaysReady` bypass path. Option (b) saves storage bits but requires the flat-index mapping to account for the gap.

### 2.4 Pinned-Writes Gating (Writeback Path)

The Scoreboard's `setReg()` is **not** called directly by the writeback stage for every completing instruction. Instead, the writeback path gates the `wb_sb_set_req_valid` signal on the instruction's pinned-writes counter:

```
// In writeback logic (IEW stage):
for each dest_reg_idx in 0..inst.numDestRegs()-1:
    if inst.renamedDestIdx(dest_reg_idx).numPinnedWritesToComplete == 0:
        wb_sb_set_req_valid   ← 1
        wb_sb_set_phys_reg    ← inst.renamedDestIdx(dest_reg_idx)
    else:
        wb_sb_set_req_valid   ← 0    // suppress — more pinned writes pending
```

**Pinned writes** are used for multi-register destination instructions (e.g., ARM `LDP` producing two destination registers across two micro-ops). The `numPinnedWritesToComplete` counter is decremented by the IQ's `wakeDependents()` logic on each writeback event; the Scoreboard is updated only when the counter reaches zero (the last pinned write).

**Source:** [iew.cc:1380](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1380) (`writebackInsts` gating check).

**Signals:**

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_sb_set_pinned_writes_remaining` | `log2(MaxPinnedWrites+1)` | Remaining pinned writes for this instruction. 0 = last write, Scoreboard update permitted. |

**Timing dependency:** The IQ's `wakeDependents()` must decrement the pinned-writes counter **before** the writeback logic checks it in the same cycle. See Section 3.3.10 of the parent spec for the full timing analysis.

**Source:** Pinned-writes bookkeeping is defined in [rename_map.hh:L211-L215](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L211-L215). See also the RenameMap block spec Section 2.5 for counter initialization and lifecycle.

### 2.5 Write-Port Arbitration

The Scoreboard has **three** write sources that share the single-port storage array. A hardware implementation must arbitrate between them when multiple sources target the same entry in the same cycle.

#### 2.5.1 Write Sources

| Priority | Source | Operation | Signal | Origin |
|----------|--------|-----------|--------|--------|
| 1 (highest) | Rename squash recovery | `setReg` (set ready) | `sb_set_req_valid` / `sb_set_phys_reg` | Section 3.3.3 of parent spec |
| 2 | Rename allocation | `unsetReg` (set busy) | `sb_unset_req_valid` / `sb_unset_phys_reg` | Section 3.3.3 of parent spec |
| 3 (lowest) | Writeback | `setReg` (set ready) | `wb_sb_set_req_valid` / `wb_sb_set_phys_reg` | Section 3.3.10 of parent spec |

#### 2.5.2 Arbitration Rules

**Squash recovery vs. Writeback (priority 1 vs. 3):**
When both target the same entry in the same cycle, squash recovery wins. During a squash, recovery `setReg` calls restore correct architectural state; a concurrent writeback `setReg` from a squashed instruction would be stale and incorrect. In gem5 this priority is implicit — squash recovery runs in Rename before writeback processing in IEW within the same tick — but a hardware implementation with parallel pipelines must make it explicit.

**Squash recovery vs. Rename allocation (priority 1 vs. 2):**
When a squash redirects Rename while new destinations are being allocated, the same register could be both allocated (`unsetReg`) and squash-recovered (`setReg`) in the same cycle. Squash recovery must win: the squashed allocation is being rolled back. This is an edge case — in practice, Rename stalls during squash recovery — but the arbitration must handle it correctly.

**Rename allocation vs. Writeback (priority 2 vs. 3):**
These operations target different bits semantically (`unsetReg` = set busy, `setReg` = set ready) and in normal operation do not conflict (Writeback sets a register that was allocated in an earlier cycle). However, if a register is both being written back and re-allocated in the same cycle (possible with rename width > 1 and writeback occurring simultaneously), the `unsetReg` (new allocation) must take priority: the new producer's result is not yet available, so the register must be busy. This conflict is rare but the hardware must resolve it by favoring `unsetReg`.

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

In practice, the three sources rarely target the same entry simultaneously. The arbitration can be implemented as a simple priority mux on the write data, gated by the write-valid signals.

### 2.6 Read Port Sharing

The Scoreboard is queried by two consumers with different timing requirements:

| Consumer | When | Purpose | Signal |
|----------|------|---------|--------|
| Rename | Same cycle as instruction rename | Source operand readiness check → populates `_readySrcIdx` in DynInst bundle | `sb_rename_query_valid` / `sb_rename_query_ready` |
| IQ | Dispatch time (one-time per instruction) | Initializes instruction's dependency graph in the IQ | `sb_query_valid` / `sb_query_ready` |

**Port sharing options:**

1. **Shared read port:** If Rename and IQ accesses are non-overlapping in time (e.g., Rename reads in the first half of the cycle, IQ in the second), a single read port suffices. This is feasible when the Rename→IEW pipeline latch separates the two access windows.

2. **Separate read ports:** If Rename and IQ may query in the same cycle (e.g., Rename is processing instruction N while IEW dispatches instruction N-k), the Scoreboard needs two independent read ports. This is the safer design and adds minimal area cost (the storage is a simple register file, not a dense SRAM).

3. **Rename-initiated propagation:** An alternative hardware optimization — Rename's readiness result can be forwarded to the IQ along with the renamed instruction bundle (via `ri_insts[MaxWidth]`), eliminating the IQ's separate Scoreboard read entirely. The IQ initializes its dependency graph from the forwarded `_readySrcIdx` bits rather than querying the Scoreboard. This removes the IQ read port but increases the Rename→IEW bundle width.

**gem5 behavior:** In gem5, both Rename and IQ access the Scoreboard in the same tick, but through different code paths — Rename in `renameSrcRegs()` and IQ in `addToProducers()`. The TimeBuffer model ensures correct ordering.

---

## 3. Interface Signal Bundles

### 3.1 Rename → Scoreboard (unset — mark busy at allocation)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `sb_unset_req_valid` | 1 | Rename → Scoreboard | Assert to mark destination register as not-ready |
| `sb_unset_phys_reg` | PhysRegIdWidth | Rename → Scoreboard | Flat physical register ID of destination being allocated |

**Source:** [scoreboard.hh:L132](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L132) (`unsetReg`). Called at Rename when a writing instruction's destination register is allocated.

### 3.2 Rename → Scoreboard (query — source readiness check)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `sb_rename_query_valid` | 1 | Rename → Scoreboard | Assert to query source register readiness |
| `sb_rename_query_phys_reg` | PhysRegIdWidth | Rename → Scoreboard | Physical register ID to check |

### 3.3 Scoreboard → Rename (readiness response)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `sb_rename_query_ready` | 1 | Scoreboard → Rename | `true` if register is ready (or `isAlwaysReady()`). Combinational read — available same cycle as query. |

**Source:** [scoreboard.hh:L95-L97](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95-L97) (`getReg`). Populate `_readySrcIdx` in the DynInst bundle — see [rename.cc:1099-1113](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1099-L1113).

### 3.4 Rename → Scoreboard (squash recovery set — mark ready)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `sb_set_req_valid` | 1 | Rename → Scoreboard | Assert to mark register as ready during squash recovery |
| `sb_set_phys_reg` | PhysRegIdWidth | Rename → Scoreboard | Physical register to set ready |

**Source:** [scoreboard.hh:L112](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L112) (`setReg`). Called during `Rename::doSquash()` at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976) to restore readiness for all squashed registers.

**Effect on different register classes:**

| Register Class | `isAlwaysReady()` | Effect of `sb_set_req_valid` |
|----------------|-------------------|------------------------------|
| Renameable (Int, Float, Vec, etc.) | `false` | Sets bit in storage, but **redundant** — the register is unreachable until recycled and will be marked busy on next allocation. |
| Misc (serializing, default) | `true` | **No effect** — short-circuits before storage access. |
| Misc (non-serializing ISA override, e.g., ARM `ID_PFR0_EL1`) | `false` | **Required** — restores readiness since the register is not recycled. Without this, the entry would remain busy indefinitely. |

### 3.5 IQ → Scoreboard (query at dispatch)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `sb_query_valid` | 1 | IQ → Scoreboard | Assert for each source register at dispatch time |
| `sb_query_phys_reg` | PhysRegIdWidth | IQ → Scoreboard | Physical register ID to check |

### 3.6 Scoreboard → IQ (readiness response)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `sb_query_ready` | 1 | Scoreboard → IQ | `true` if register is ready (or `isAlwaysReady()`). Combinational read. |

**Source:** IQ dispatch-time initialization — see Section 3.3.6 of the parent spec. The IQ uses this to initialize its internal dependency graph (`regScoreboard` shadow and producer/consumer lists in the `addToProducers()` loop at [inst_queue.cc:1509-1531](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L1509-L1531)).

**Note:** After dispatch, the IQ tracks readiness via its own internal `regScoreboard` shadow (see [inst_queue.hh:533](file:///home/cp/gem5/src/cpu/o3/inst_queue.hh#L533)). The IQ does **not** re-query the main Scoreboard for scheduling decisions — it uses local wakeup from `wakeDependents()`. The IQ's shadow is a write-through copy: cleared in `addToProducers()` on dispatch, set in `wakeDependents()` on producer completion. Squash recovery of the main Scoreboard does not require a separate IQ-side recovery pass (see Section 3.3.6 of the parent spec for the full analysis).

### 3.7 IEW/Writeback → Scoreboard (set ready on result completion)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `wb_sb_set_req_valid` | 1 | IEW → Scoreboard | Assert when last pinned write completes (see Section 2.4) |
| `wb_sb_set_phys_reg` | PhysRegIdWidth | IEW → Scoreboard | Physical register whose result is now available |
| `wb_sb_set_pinned_writes_remaining` | `log2(MaxPinnedWrites+1)` | IEW → Scoreboard | Remaining pinned writes; 0 = safe to update Scoreboard |

**Source:** [iew.cc:1380](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1380) (`writebackInsts`). The `wb_sb_set_req_valid` signal must be suppressed (held low) when `pinned_writes_remaining > 0`. The Scoreboard itself does not need to read `wb_sb_set_pinned_writes_remaining` — the gating is performed in the IEW writeback logic before asserting `wb_sb_set_req_valid`. The signal is provided as a sideband for implementation flexibility (e.g., if the Scoreboard performs its own gating as a safety check).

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

All `setReg` / `unsetReg` operations take effect at the end of the cycle — the storage uses read-before-write (RBW) semantics, so a read in cycle N sees the value from the end of cycle N-1, not any writes asserted in cycle N by a different pipeline stage. In gem5 this RBW ordering is implicit from the TimeBuffer scheduling: Rename reads the Scoreboard before IEW writes to it within the same tick, so Rename naturally sees the pre-tick value.

**Write port latency:** One cycle from write assertion to cross-stage read visibility. Same-stage forwarding (e.g., squash recovery write visible to subsequent Rename read within the same cycle) requires a separate bypass path — see Section 4.4.

### 4.3 Write-Port Arbitration Timing

The three write sources operate in the following relative timing:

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

---

## 5. Design Parameters

| Parameter | Type | Description | Typical Values |
|-----------|------|-------------|----------------|
| `NumPhysRegs` | integer | Total number of physical register entries (all classes including misc) | 256–512 (renameable) + ISA-dependent misc count |
| `NumRegClasses` | integer | Number of register classes (8 in gem5: Int, Float, Vec, VecElem, VecPred, Mat, CC, Misc) | 8 |
| `PhysRegIdWidth` | `ceil(log2(NumPhysRegs))` | Bit width of the flat physical register index | 8–10 bits |
| `MaxPinnedWrites` | integer | Maximum number of pinned writes per instruction (determines `wb_sb_set_pinned_writes_remaining` signal width) | ISA-dependent; typically 2–4 for ARM multi-register ops |
| `NumRenameReadPorts` | integer | Number of simultaneous Scoreboard read ports for Rename queries | 1 (minimum) to `MaxRenameWidth` |
| `NumIQReadPorts` | integer | Number of simultaneous Scoreboard read ports for IQ queries | 1 (minimum) to `MaxDispatchWidth` |
| `NumWritePorts` | integer | Number of write ports after arbitration (typically 1 with priority mux, or 2–3 if banked) | 1–3 |

**Storage size:** `NumPhysRegs` bits ≈ 32–64 bytes for typical configurations. Negligible area cost — the Scoreboard is one of the smallest structures in the O3 pipeline.

---

## 6. Summary of gem5 Function Call Mapping

| gem5 Call | gem5 Source | This Spec's Signal | Producer | Consumer |
|-----------|-----------|-------------------|----------|----------|
| `scoreboard->setReg(phys_reg)` | [scoreboard.hh:112](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L112) | `wb_sb_set_req_valid` (writeback) or `sb_set_req_valid` (squash) | IEW Writeback / Rename | Scoreboard |
| `scoreboard->unsetReg(phys_reg)` | [scoreboard.hh:132](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L132) | `sb_unset_req_valid` | Rename | Scoreboard |
| `scoreboard->getReg(phys_reg)` | [scoreboard.hh:95](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L95) | `sb_rename_query_ready` (Rename) or `sb_query_ready` (IQ) | Scoreboard | Rename / IQ |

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

The squash recovery `setReg` call at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976) iterates over **all** squashed registers (both renameable and misc). The gem5 code's comment ("This is instead required for fixed mapping registers") is misleading — it conflates "fixed mapping" with "non-serializing". Only non-serializing fixed-mapping registers (where `isAlwaysReady() == false` and `isFixedMapping() == true`) actually benefit from the squash recovery `setReg` call. For renameable registers, the call is redundant since the physical register is unreachable until recycled and will be marked busy on next allocation. For serializing misc registers, the call is a no-op (short-circuits on `isAlwaysReady()`).

### 7.4 Implication for Hardware `isAlwaysReady` Implementation

A hardware implementation can implement the `isAlwaysReady` check as:

1. **Per-register static ROM/LUT:** A `NumPhysRegs`-bit read-only vector indicating which registers are always-ready. Fused at synthesis time based on the target ISA. This avoids runtime computation.

2. **Per-class check:** For ISAs where the default `serializing()` is used (x86, RISC-V), a simple `isRenameable` bit per class suffices. All misc registers are always-ready; all renameable registers are not.

3. **Per-register class-indexed check:** For ISAs with per-register overrides (ARM), a per-misc-register LUT is needed, indexed by the misc register index within `MiscRegClass`. Renameable registers always use the per-class check.

Option 1 is the most general and simplest to implement in hardware.
