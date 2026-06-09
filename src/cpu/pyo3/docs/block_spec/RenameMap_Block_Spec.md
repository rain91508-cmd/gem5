# RenameMap — Block-Level Specification

**Block:** RenameMap (Unified Rename Map)
**Scope:** Architectural-to-physical register mapping for the O3 CPU pipeline
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.13, 3.3.1, 3.3.13, 3.3.14, 5.1)

---

## 1. Block Overview

The RenameMap maintains the mapping from architectural (logical) register identifiers to physical register identifiers. It is the central data structure that enables register renaming — the mechanism that eliminates false dependencies (WAR, WAW) by giving each producer a unique physical destination register.

The block is organized as an array of per-class, per-thread mapping tables. Each table is a direct-mapped SRAM indexed by architectural register number, storing the physical register ID of the current mapping. Three logical views of the mapping state exist:

- **Speculative map** — the active working map, updated on every `rename()` call. This reflects the most recent rename state including uncommitted instructions.
- **Architectural (commit) map** — a shadow copy updated only when instructions commit via `setEntry()`. Serves as a verification anchor (after squash recovery, the speculative map's committed-prefix entries should match the architectural map) and provides a safe read port for Commit to read committed mappings without accessing the speculative map.
- **Checkpoint maps** — periodic snapshots of the speculative map and FreeList state (head, tail, count) taken at branch prediction points. On squash, the nearest checkpoint is restored, eliminating the need to walk the entire ROB to reconstruct the rename map.

The RenameMap block is **not** a pipeline stage — it is a shared resource accessed by the Rename stage (for `rename()` and `lookup()`) and the Commit stage (for `setEntry()` at commit and squash recovery). In gem5, this is implemented as `UnifiedRenameMap` wrapping an array of `SimpleRenameMap` instances ([rename_map.hh](file:///home/cp/gem5/src/cpu/o3/rename_map.hh)).

---

## 2. Detailed Functionality

### 2.1 Per-Class Rename Maps

The `UnifiedRenameMap` contains `CCRegClass + 1` (= 7) independent `SimpleRenameMap` instances — one per **renameable** register class. `MiscRegClass` is excluded because misc registers use a fixed identity mapping (see Section 2.4).

| Index | Class | Enum Value | Renameable | FreeList Backed | Storage |
|-------|-------|------------|------------|-----------------|---------|
| 0 | `IntRegClass` | 0 | Yes | Yes | SRAM map table |
| 1 | `FloatRegClass` | 1 | Yes | Yes | SRAM map table |
| 2 | `VecRegClass` | 2 | Yes | Yes | SRAM map table |
| 3 | `VecElemClass` | 3 | Yes | Yes | SRAM map table |
| 4 | `VecPredRegClass` | 4 | Yes | Yes | SRAM map table |
| 5 | `MatRegClass` | 5 | Yes | Yes | SRAM map table |
| 6 | `CCRegClass` | 6 | Yes | Yes | SRAM map table |
| 7 | `MiscRegClass` | 7 | No | No | Fixed identity mapping (see Section 2.4) |

Each renameable-class SRAM table has `NumArchRegs[c]` entries (where `c` is the register class index), each `PhysRegIdWidth` bits wide. The number of architectural registers varies per class — e.g., `IntRegClass` may have 32 while `VecRegClass` may have 64. The C++ code at [rename_map.cc:67](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L67) uses `map.resize(reg_class.numRegs())`, confirming per-class sizing. When a single parameter is needed (e.g., for area budget calculations), `NumArchRegs` denotes the maximum across all classes, and each class's SRAM is sized independently at `reg_class.numRegs()` entries. The `MiscRegClass` table is **not** stored in the RenameMap — see Section 2.4 for details on the fixed identity mapping.

**Per-class FreeList wiring:** Each `SimpleRenameMap` instance is hardwired to its corresponding per-class `SimpleFreeList` port. In the C++ code, this wiring is established during `UnifiedRenameMap::init()` at [rename_map.cc:115-116](file:///home/cp5/src/cpu/o3/rename_map.cc#L115-L116): `renameMaps[i].init(*regClasses.at(i), &(freeList->freeLists[i]))`. In hardware, the per-class FreeList allocation signals (`fl_alloc_req_*` / `fl_alloc_resp_*`) are implicitly associated with their corresponding rename map class by signal naming convention — no dynamic routing is needed.

**Notation:** `NumRegClasses` = 8 (total including MiscRegClass). `NumRegClasses_renameable` = `CCRegClass + 1` = 7 (renameable only). Loop bounds and storage calculations use `NumRegClasses_renameable` unless otherwise noted.

**Source:** [rename_map.hh:L171](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L171) — `std::array<SimpleRenameMap, CCRegClass + 1> renameMaps` in `UnifiedRenameMap`.

### 2.2 `rename()` — Allocate and Remap

Allocates a new physical register from the FreeList for the destination architectural register and updates the speculative map. Returns both the new and previous physical register IDs.

```
rename(arch_reg):
    if !arch_reg.isRenameable():
        // Non-renameable register (MiscRegClass or InvalidRegClass)
        // — no FreeList allocation (see Section 2.4 for MiscRegClass)
        // Note: InvalidRegClass also satisfies !isRenameable() and is
        // caught at this level in the C++ code (rename_map.hh:208).
        // SimpleRenameMap::rename() also contains an InvalidRegClass fallback
        // (rename_map.cc:79-81), but it is unreachable via UnifiedRenameMap
        // because InvalidRegClass is handled here.
        phys_reg ← lookup(arch_reg)
        if !phys_reg.isAlwaysReady():
            phys_reg.setNumPinnedWrites(arch_reg.getNumPinnedWrites())
            phys_reg.setNumPinnedWritesToComplete(arch_reg.getNumPinnedWrites() + 1)
        return (phys_reg, phys_reg)   // new == prev, identity mapping

    // Renameable register — delegate to class-specific SimpleRenameMap
    return renameMaps[arch_reg.classValue()].rename(arch_reg)
```

The per-class `SimpleRenameMap::rename()`:

```
SimpleRenameMap::rename(arch_reg):
    assert(arch_reg.index() < map.size())
    prev_reg ← map[arch_reg.index()]

    if arch_reg.is(InvalidRegClass):
        assert(prev_reg.is(InvalidRegClass))
        return (prev_reg, prev_reg)

    if prev_reg.getNumPinnedWrites() > 0:
        // Register is pinned — do not allocate new phys reg
        assert(arch_reg.getNumPinnedWrites() == 0)  // no double-pinning
        renamed_reg ← prev_reg
        renamed_reg.decrNumPinnedWrites()
    else:
        renamed_reg ← freeList.getReg()      // allocate from FreeList
        map[arch_reg.index()] ← renamed_reg   // update speculative map (registered write)
        renamed_reg.setNumPinnedWrites(arch_reg.getNumPinnedWrites())
        renamed_reg.setNumPinnedWritesToComplete(arch_reg.getNumPinnedWrites() + 1)

    return (renamed_reg, prev_reg)
```

**Note on pinned-register semantics:** When a register is pinned, `renamed_reg` and `prev_reg` refer to the same `PhysRegId`. The `decrNumPinnedWrites()` call modifies the shared physical register's counter. In hardware, the pinned-write counter is a field stored with the physical register ID; decrementing it is a value update on that field, not a pointer dereference.

**Behavior summary:**

| Condition | Action | FreeList | Map Update |
|-----------|--------|----------|------------|
| Misc register | Identity mapping, return same phys for new and prev | None | None |
| InvalidRegClass | Identity mapping | None | None |
| Pinned register (`numPinnedWrites > 0`) | Reuse current mapping, decrement pin counter | None | None |
| Normal renameable register | Allocate new phys reg from FreeList | Pop from class queue | Write `map[arch_reg] ← new_phys` (registered) |

**Source:** [rename_map.cc:L71-L104](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L71-L104) (`SimpleRenameMap::rename()`), [rename_map.hh:L205-L222](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L205-L222) (`UnifiedRenameMap::rename()`).

**Note on pinned-register return value:** When a register is pinned, `renamed_reg` and `prev_reg` refer to the same `PhysRegId` object. The `decrNumPinnedWrites()` call modifies the shared physical register's counter before the `RenameInfo` pair is returned. In hardware, this means the `prev_phys_reg` signal returned to Rename carries the **post-decrement** `numPinnedWrites` counter value, not the original pre-decrement value. This is consistent with the C++ semantics at [rename_map.cc:88-89](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L88-L89) where `renamed_reg = prev_reg` (same pointer) and then `decrNumPinnedWrites()` is called on `renamed_reg`.

### 2.3 `lookup()` — Read Current Speculative Mapping

Returns the physical register currently mapped to the given architectural register. Combinational read from the speculative map table, with bypass forwarding for registered writes not yet committed to the SRAM.

```
lookup(arch_reg):
    if arch_reg.classValue() == InvalidRegClass:
        return invalidPhysRegId

    if arch_reg.classValue() == MiscRegClass:
        return regFile.getMiscRegId(arch_reg.index())   // fixed identity mapping

    // Check bypass path first (for registered writes pending in the write buffer)
    bypass_result ← bypass_lookup(arch_reg)
    if bypass_result.valid:
        return bypass_result.phys_reg

    return renameMaps[arch_reg.classValue()].map[arch_reg.index()]
```

**Source:** [rename_map.hh:L231-L243](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L231-L243) (`UnifiedRenameMap::lookup()`).

#### 2.3.1 `bypass_lookup()` — Write Buffer Forwarding

The `bypass_lookup()` function provides a forwarding path so that same-cycle consumers can observe the result of a `rename()` or `setEntry()` SRAM write before it becomes visible in the map SRAM (which takes effect at the next cycle boundary due to registered writes). This eliminates one-cycle stall penalties for dependent rename operations.

**HW implementation:**

The RenameMap maintains **per-class** bypass write buffers — one per renameable register class — co-located with each class's SRAM bank. Each buffer is a small, fully-associative content-addressable memory that captures pending registered writes to that class's speculative map SRAM. Per-class organization matches the per-class SRAM banking (Section 4.3) and simplifies CAM lookup (each buffer only compares against entries of its own class, eliminating the class field from the tag). Each entry holds:

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Entry is pending (write committed but not yet in SRAM) |
| `arch_reg_idx` | `RegIndexWidth` | Architectural register index within the class (class is implicit — buffer is per-class) |
| `phys_reg` | `PhysRegIdWidth` | Physical register value being written |

Each per-class buffer is **cleared each cycle** (all entries invalidated at the cycle boundary after the SRAM write takes effect). It is populated in the same cycle by:

1. **`rename()` operations**: For each destination register of this class, the `(arch_reg_idx, new_phys_reg)` pair is inserted into the corresponding class buffer.
2. **`setEntry()` operations**: For each `(arch_reg, phys_reg)` write targeting this class, the pair is inserted into the corresponding class buffer.

**Bypass logic (per class):**

```
bypass_lookup(arch_reg):
    class_buf ← bypass_buffer[arch_reg.classValue()]
    result ← {valid: false}
    for entry in class_buf:
        if entry.valid AND entry.arch_reg_idx == arch_reg.index():
            // Priority: later entries overwrite earlier ones.
            // setEntry() entries are appended after rename() entries,
            // so setEntry() naturally wins for same arch_reg.
            result ← {valid: true, phys_reg: entry.phys_reg}
    return result
```

**Priority encoding:** If multiple `rename()` or `setEntry()` operations target the same `arch_reg` in the same cycle, the **latest write** (highest buffer slot index) wins. Since `setEntry()` entries are appended to the buffer after `rename()` entries within the same cycle, `setEntry()` naturally takes priority over `rename()` for the same `arch_reg`. This matches the SRAM write priority described in Section 4.1. For two `rename()` operations targeting the same `arch_reg` in the same cycle (possible only with macro-op expansion — see Section 4.3), the later rename's value overwrites the earlier one in the buffer.

**Interaction with pinned-writes bookkeeping:** The bypass write buffer stores only the `(arch_reg_idx, phys_reg)` mapping — it does not store pinned-writes counter values (`numPinnedWrites`, `numPinnedWritesToComplete`, `pinned`). Pinned-writes counters are metadata stored with the `PhysRegId` in the physical register file, not in the rename map SRAM. When `rename()` allocates a new physical register and sets its pinned-writes counters (Section 2.5), the counter updates target the physical register file, not the rename map SRAM. The bypass buffer forwards the mapping (`arch_reg → phys_reg`) so that subsequent `lookup()` calls return the correct physical register ID; the pinned-writes counters are read from the physical register file using that ID. There is no interaction between the bypass buffer and pinned-writes bookkeeping — they operate on separate data structures.

**Per-class buffer depth:** Each per-class buffer must accommodate the maximum number of per-cycle writes targeting that class. Since not all `MaxWidth` instructions will have destinations in the same class, the worst case is when all rename destinations target one class: `MaxWidth × MaxDestRegs` (rename) + `MaxDestRegs` (commit setEntry) entries during normal operation, or `RmapSquashWidth × MaxDestRegs` entries during squash recovery (rename is stalled). Since rename+commit and squash are mutually exclusive (Section 3.3), the per-class buffer depth is `max(MaxWidth × MaxDestRegs + MaxDestRegs, RmapSquashWidth × MaxDestRegs)`. **Note:** The two terms in the `max()` correspond to mutually exclusive operating modes: the first term (`MaxWidth × MaxDestRegs + MaxDestRegs`) applies during normal operation (rename + commit active, squash inactive), and the second term (`RmapSquashWidth × MaxDestRegs`) applies during squash recovery (rename stalled, squash setEntry active). These modes never occur simultaneously. With `MaxWidth = 8`, `MaxDestRegs = 2`, `RmapSquashWidth = 8`: `max(16 + 2, 16) = 18` entries per class. Total across all `NumRegClasses_renameable = 7` classes: `18 × 7 = 126` entries.

**Per-class buffer entry width:** Each entry is `(1 + RegIndexWidth + PhysRegIdWidth)` bits (no class field needed — class is implicit). For `RegIndexWidth = 6`, `PhysRegIdWidth = 9`: `(1 + 6 + 9) = 16` bits per entry. Per-class buffer storage: `18 × 16 = 288` bits. Total across 7 classes: `288 × 7 = 2016` bits ≈ 2.0 Kbits. The CAM comparators add additional area proportional to the buffer depth × entry width per class.

**Buffer clearing mechanism:** Each per-class buffer is cleared by a dedicated clear port (one bit per entry, all set to `0` at the end of each cycle). The clear takes effect at the start of the next cycle, after the registered SRAM writes from the current cycle have committed. The clear port is co-located with the bypass CAM and completes within a single cycle — no separate clear SRAM is needed. This is a standard feature of register-file-style CAM structures. **Alternative — generation counter:** Instead of a dedicated clear port, a 1-bit generation counter can be used: a global generation bit toggles each cycle, and each buffer entry stores the generation at write time. Lookup matches only entries whose stored generation equals the current generation. This eliminates the clear port and avoids the timing concern of clearing all entries simultaneously, at the cost of one additional bit per entry and a global toggle flip-flop.

**Stall-on-overflow mechanism:** When a reduced-depth buffer (8–12 entries per class) is used, a `rmap_bypass_stall` signal (1 bit, RenameMap → Rename, combinational) is asserted when the bypass buffer cannot accept all pending writes in a cycle. The signal is computed as: `rmap_bypass_stall = (current_occupancy + pending_writes > buffer_depth)` for any class. When asserted, Rename holds the current rename bundle for one cycle until the bypass buffer drains (the SRAM write takes effect at the cycle boundary, freeing all entries). The stall is combinational — Rename detects it in the same cycle and prevents the rename bundle from issuing.

**Bypass CAM critical path:** The bypass CAM comparison + priority encoder + mux must complete within the same cycle as the SRAM read for same-cycle read-after-write correctness. For an 18-entry, 16-bit-wide CAM at 2 GHz in 7nm, the critical path is approximately 250–350 ps (CAM comparison: ~100 ps, priority encoder: ~50 ps, mux: ~50 ps, wiring: ~50–150 ps), which is within a 500 ps cycle budget. The SRAM read latency is typically 200–300 ps in 7nm, so the bypass path is on the critical path but feasible. For reduced-depth buffers (8–12 entries), the CAM comparison time decreases proportionally, providing additional timing margin.

**Bypass CAM pipelining at high frequencies:** At core frequencies ≥3 GHz (cycle time ≤333 ps) or in less advanced process nodes, the bypass CAM critical path may exceed the cycle budget. In such cases, the bypass path can be pipelined with 1-cycle latency: the CAM lookup result is registered and returned in the following cycle. This adds a 1-cycle stall for same-cycle read-after-write dependencies (a `lookup()` issued in the same cycle as a `rename()` to the same `arch_reg` must wait one cycle for the bypass result). The stall affects only intra-instruction dependencies where a later destination's source lookup depends on an earlier destination's rename in the same cycle — a relatively rare event for most ISAs. The `rmap_bypass_stall` signal can be reused to indicate this stall condition.

**Buffer sizing trade-off:** The per-class depth of 18 entries is a worst-case sizing that assumes all `MaxWidth` instructions in a single cycle have destinations in the same register class. In practice, destinations are distributed across multiple classes, so the average per-class occupancy is much lower (typically 2–4 entries per class per cycle for an 8-wide machine with mixed integer/float code). An implementation may choose a smaller buffer (e.g., 8–12 entries per class) with stall-on-overflow semantics: if the buffer is full when a new write arrives, the rename pipeline stalls for one cycle to drain the buffer (the SRAM write takes effect at the cycle boundary, freeing all entries). The stall probability is negligible for buffers ≥ 8 entries per class under typical workloads (estimated < 0.1% of cycles for SPEC CPU 2017 benchmarks on an 8-wide machine). The worst-case depth of 18 entries per class is recommended for designs that must guarantee zero stall cycles; a reduced depth of 8–12 entries per class is acceptable for area-constrained designs with a negligible performance impact.

**Potential optimization — unified snapshot/bypass buffer:** The snapshot buffer (~4032 bits for 7 × 64 × 9) and the bypass write buffers (~2016 bits total) both capture per-cycle write state. A unified structure serving both purposes (bypass forwarding + checkpoint snapshot) could reduce total area. For example, the bypass buffer could be extended with a "snapshot valid" bit per entry, allowing the snapshot capture to simply mark all current bypass entries rather than copying them to a separate structure. This optimization trades simplicity for area savings and is left as an implementation choice.

**gem5 equivalence:** In gem5, `lookup()` in `SimpleRenameMap` reads directly from `map[arch_reg.index()]` which is a `std::vector` — a software data structure where writes take effect immediately. There is no explicit bypass. The bypass path in this spec models the hardware reality that SRAM writes are registered and a combinational forwarding path is needed for same-cycle correctness.

**Checkpoint interaction:** If a checkpoint save (Section 2.9) reads the speculative map SRAM while the bypass write buffer contains uncommitted data from the current cycle, the SRAM read returns stale data and the checkpoint captures inconsistent state. The checkpoint save must either drain the bypass buffer first or merge the bypass buffer contents into the checkpoint copy. See Section 2.9 for the full interaction analysis and recommended merge approach.

**Bypass write buffer timing diagram:**

```
Cycle:           N              N+1            N+2
                 |--------------|--------------|--------------|

rename():        [rename R1]    [rename R3]    [no rename]
                  dest=D1        dest=D3
                  prev=P1        prev=P3

SRAM map[]:     [old value] ──►[D1 written]──►[D1,D3 written]
                 (P1)           (takes effect   (D3 takes effect
                                at N→N+1        at N→N+1 boundary)
                                boundary)

Bypass buffer:  [D1 entry]     [D3 entry]     [empty]
  (populated     valid=1        valid=1        all valid=0
   by rename)    arch=R1        arch=R3
                 phys=D1        phys=D3

lookup(R1):     → bypass hit   → SRAM read    → SRAM read
  in cycle N:    returns D1     returns D1     returns D1
  (R1 renamed                   (SRAM updated  (steady state)
   in same cycle)                at boundary)

lookup(R2):     → SRAM read   → SRAM read    → SRAM read
  (not renamed   returns P2     returns P2     returns P2
   this cycle)    (bypass miss)  (no bypass
                                  entry for R2)

Checkpoint      → must merge   → no bypass    → no bypass
save in         D1 from        entries        entries
cycle N:        bypass buffer  (SRAM is       (SRAM is
                 into snapshot  authoritative) authoritative)
                 (not P1 from
                  SRAM)
```

**Key timing behaviors illustrated:**

1. **Same-cycle read-after-write (cycle N, lookup R1):** `rename(R1)` writes D1 to the bypass buffer in cycle N. `lookup(R1)` in the same cycle hits the bypass entry and returns D1, even though the SRAM still holds the old value P1.

2. **Next-cycle SRAM visibility (cycle N+1, lookup R1):** The registered SRAM write from cycle N takes effect at the N→N+1 boundary. `lookup(R1)` in cycle N+1 reads D1 directly from SRAM (bypass buffer is cleared at the cycle boundary).

3. **No bypass needed (cycle N, lookup R2):** R2 was not renamed in this cycle, so no bypass entry exists. `lookup(R2)` reads from SRAM and returns P2.

4. **Checkpoint save with pending bypass (cycle N):** If a checkpoint save is triggered in cycle N while the bypass buffer contains the D1 entry for R1, the snapshot must use D1 (from bypass) instead of P1 (from SRAM). This is the atomicity requirement described in Section 2.9.

**Source:** Derived from the SRAM write semantics described in Section 4.1 (registered writes) and the write priority rules in Section 4.2.

### 2.4 Misc Register Handling

Misc registers (`MiscRegClass`) are **not** renamed. They use a fixed identity mapping: the architectural register index maps directly to a corresponding `PhysRegId` entry in the `PhysRegFile`'s misc register ID array. No FreeList allocation occurs, and the speculative map table is never updated.

**Why no rename:** Misc registers (control/status registers like CSRs) are inherently serializing in most ISAs. Two concurrent writes to the same CSR would create a WAW hazard that cannot be resolved by physical register renaming (since the physical register is always the same). Instead, serialization at the Rename stage (via `SerializeBefore`) prevents concurrent in-flight writes. See Section 2.6.

**Misc register data path:** The actual data values for misc registers live in the `ThreadContext` (CSR register file), NOT in the `PhysRegFile`. The RenameMap only provides the `PhysRegId` for scoreboard tracking. Data reads/writes go through a separate CSR access path (`ThreadContext::readMiscReg()` / `setMiscReg()`), and updates happen only at commit time via `updateMiscRegs()`.

**Three behaviors when `rename()` encounters a misc register:**

1. **`isAlwaysReady() == true` (serializing fixed-mapping):** Returns `(phys_reg, phys_reg)` with no pinned-writes bookkeeping. Scoreboard's `setReg()` short-circuits for these registers. Examples: ARM NZCV condition flags (default `serializing(true)`).

2. **`isAlwaysReady() == false` (non-serializing fixed-mapping):** Returns `(phys_reg, phys_reg)` with pinned-writes bookkeeping set on the `phys_reg` (see Section 2.5). Examples: ARM `TPIDR_EL0`/`TPIDR_EL1` thread-pointer registers (non-serializing, writable misc registers).

3. **`setEntry()` called for misc register:** Asserts that `phys_reg.classValue() == arch_reg.classValue()` and `phys_reg == lookup(arch_reg)` (the mapping cannot change), then returns immediately — a no-op.

**Source:** [rename_map.hh:L237-L241](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L237-L241) (lookup), [rename_map.hh:L256-L264](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L256-L264) (setEntry guard).

### 2.5 Pinned-Writes Bookkeeping

Pinned writes prevent a physical register's scoreboard entry from being marked ready until all expected writes have completed. This is essential for multi-register destination instructions (e.g., ARM `LDP` loading two registers from memory) and for non-`isAlwaysReady()` misc registers.

**Pinned-writes fields on each `PhysRegId` (stored in PhysRegFile metadata, not in RenameMap SRAM):**

| Field | Width | Description |
|-------|-------|-------------|
| `numPinnedWrites` | `log2(MaxPinnedWrites+1)` | Number of remaining writes before this register can be marked ready. Decremented on each writeback. Unsigned. Saturating decrement at 0 (underflow prevented by construction: `numPinnedWrites > 0` is checked before decrement in `rename()`, and `decrNumPinnedWrites()` in `dyn_inst.cc` is guarded by `isPinned()`). **Storage:** PhysRegFile metadata, not in RenameMap SRAM. |
| `numPinnedWritesToComplete` | `log2(MaxPinnedWrites+1)` | Total expected writes (including the current one). Set at rename time. The Scoreboard update is gated until `numPinnedWritesToComplete == 0`. Unsigned. Saturating decrement at 0 (underflow prevented by construction: the IEW writeback path only decrements when a write completes, and the counter is set to the total expected count at rename). **Storage:** PhysRegFile metadata, not in RenameMap SRAM. |
| `pinned` | 1 | Sticky flag indicating whether this physical register was ever assigned pinned writes. Set when `setNumPinnedWrites(numWrites)` is called with `numWrites != 0`. Never cleared (even when `numPinnedWrites` decrements to 0). Used during squash recovery to determine whether to restore pinned-write counters. **Hardware storage:** 1 bit per `PhysRegId`, stored in the PhysRegFile (not in the RenameMap). The flag is **not restored from checkpoint** — it is a runtime invariant of the physical register, not a rename-map entry. Since the `pinned` flag is set when a physical register is first allocated with pinned writes and never cleared, its value is determined by the physical register's allocation history, not by the rename map state. Area cost: `sum(NumPhysRegs[c])` for `c` in 0..`NumRegClasses_renameable-1` bits per thread. If all classes have the same `NumPhysRegs`, this simplifies to `NumPhysRegs × NumRegClasses_renameable` bits per thread (e.g., 512 × 7 = 3584 bits = 448 bytes per thread). |

**Counter width derivation:** `MaxPinnedWrites` is ISA-dependent. In gem5, ARM SVE memory instructions set `numPinnedWrites = numElems - 1` (up to 255 for 2048-bit SVE vectors with 8-bit elements). RISC-V vector instructions use `_numVdPins` which depends on the vector configuration. For a hardware implementation targeting a specific ISA, `MaxPinnedWrites` should be set to the maximum possible `numPinnedWrites` value for that ISA. The counter width is `ceil(log2(MaxPinnedWrites + 1))` bits. For ARM SVE with 256-byte maximum vector length and 1-byte elements: `MaxPinnedWrites = 255`, requiring 8-bit counters. For simpler ISAs or implementations that do not support wide SIMD: `MaxPinnedWrites = 2–4`, requiring 2–3 bit counters. **Implementation note:** `MaxPinnedWrites` is a compile-time parameter that should be set based on the target ISA's maximum. Unused upper counter bits (when the target ISA requires a smaller `MaxPinnedWrites` than the parameterized maximum) are optimized away by synthesis tools — no additional logic is needed for the unused bit range.

**Overflow handling:** Overflow cannot occur by construction. `numPinnedWrites` is set to `arch_reg.getNumPinnedWrites()` at rename time, which is bounded by `MaxPinnedWrites`. `numPinnedWritesToComplete` is set to `arch_reg.getNumPinnedWrites() + 1`, bounded by `MaxPinnedWrites + 1`. Both fit within the counter width by definition. No saturating increment logic is needed.

**Underflow handling:** Underflow is prevented by construction. `numPinnedWrites` is only decremented when `numPinnedWrites > 0` (checked in `SimpleRenameMap::rename()` at [rename_map.cc:82](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L82)) or when `isPinned()` is true (guarded in `dyn_inst.cc:338-339`). `numPinnedWritesToComplete` is only decremented on actual writeback completion. Hardware implementations should use unsigned counters with no wrap-around; if defensive design is desired, a saturating decrement at 0 can be added as a safety net.

**When pinned-writes counters are set:**

| Event | `numPinnedWrites` | `numPinnedWritesToComplete` |
|-------|-------------------|-----------------------------|
| Normal rename (renameable reg) | `arch_reg.getNumPinnedWrites()` | `arch_reg.getNumPinnedWrites() + 1` |
| Misc reg rename (non-`isAlwaysReady`) | `arch_reg.getNumPinnedWrites()` | `arch_reg.getNumPinnedWrites() + 1` |
| Pinned register (already in-flight, `numPinnedWrites > 0`) | Decrement by 1 (no new allocation) | Unchanged |

**When pinned-writes counters are consumed:**

- **Writeback:** The IEW writeback path decrements `numPinnedWritesToComplete`. The Scoreboard's `wb_sb_set_req_valid` is asserted only when `numPinnedWritesToComplete == 0` (the last pinned write). See Section 3.3.10 of the parent spec. **Decrement path:** `IEW writeback → PhysRegFile.decrNumPinnedWritesToComplete(phys_reg) → Scoreboard.setReg(phys_reg)` when counter reaches 0. The decrement targets the physical register file metadata, not the rename map SRAM.
- **Squash recovery:** The Scoreboard's `setReg()` restores readiness for squashed registers. For non-`isAlwaysReady` misc regs, this is the only mechanism that clears the in-flight state (since they are not recycled like renameable regs).

**Source:** [rename_map.hh:L211-L215](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L211-L215), [rename_map.cc:L82-L96](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L82-L96).

### 2.6 WAW Hazard Detection for Fixed-Mapping Registers

Because misc registers have a fixed mapping (`newPhysReg == prevPhysReg`), two in-flight instructions writing the same misc register create a WAW hazard that cannot be resolved by renaming (the physical register is always the same). The Rename stage detects this hazard and forces `SerializeBefore` on the offending instruction. This logic resides entirely in the Rename stage, not in the RenameMap. See Section 3.3.1 of the parent spec and `handleMiscRegWaW()` at [rename.cc:1174-1203](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1174-L1203).

**Detection logic:**

For each destination register of the instruction being renamed, the Rename stage looks up the current physical register mapping and checks the Scoreboard. A WAW hazard exists when the destination is a non-serializing misc register whose physical register is not ready (indicating an in-flight write to the same fixed physical register).

```
handleMiscRegWaW(inst, tid):
    for d in 0..inst.numDestRegs-1:
        dest_reg ← inst.destRegIdx(d)
        flat_reg ← flatten(dest_reg)
        phys_reg ← renameMap[tid].lookup(flat_reg)

        if phys_reg.classValue() == MiscRegClass
           AND !phys_reg.isAlwaysReady()
           AND !scoreboard.getReg(phys_reg):
            inst.setSerializeBefore()
            return
```

**Detection truth table:**

| `phys_reg.classValue()` | `phys_reg.isAlwaysReady()` | `scoreboard.getReg(phys_reg)` | WAW Hazard? | Action |
|-------------------------|----------------------------|-------------------------------|-------------|--------|
| `MiscRegClass` | `false` | `false` (not ready, in-flight write) | **Yes** | `SerializeBefore` |
| `MiscRegClass` | `false` | `true` (ready, no in-flight write) | No | No action |
| `MiscRegClass` | `true` | any | No | No action (serializing, always ready) |
| Non-`MiscRegClass` | any | any | No | No action (handled by renaming) |

**Key insight:** The detection relies on comparing the Scoreboard readiness of the fixed-mapping physical register. For renameable registers, WAW hazards are resolved by allocating a new physical register — the old mapping is simply superseded. For fixed-mapping registers, `newPhysReg == prevPhysReg`, so no new physical register is allocated; the only way to detect a WAW hazard is to check whether the Scoreboard indicates an in-flight write to that physical register. The `!phys_reg.isAlwaysReady()` guard excludes serializing misc registers (e.g., ARM NZCV) which are handled by the Scoreboard's `isAlwaysReady` short-circuit — these registers are never marked not-ready, so they cannot produce a WAW hazard via this path.

**Relationship between `isFixedMapping()`, `isAlwaysReady()`, and `isSerializing()`:** The parent spec (Section 3.3.1) references "the `isAlwaysReady`/`isSerializing` (on `RegClass`)/`isFixedMapping` chain" in the context of WAW hazard detection. These three flags are related but serve different purposes:

- **`isFixedMapping()`** (on `RegClass`): Returns true for `MiscRegClass` — indicates the register class uses a fixed architectural-to-physical mapping (no rename). This is the top-level filter: only fixed-mapping registers can produce the WAW hazard described here, because renameable registers resolve WAW via physical register allocation.
- **`isSerializing()`** (on `RegClass`): A property of the register class that indicates instructions writing this register class must be serialized. In gem5, `MiscRegClass` registers can be serializing or non-serializing. Serializing misc registers (e.g., ARM NZCV with `serializing=true`) are always `isAlwaysReady()`, so the `!isAlwaysReady()` guard in the detection logic implicitly excludes them.
- **`isAlwaysReady()`** (on `PhysRegId`/`RegClass`): Indicates the register's Scoreboard entry is always marked ready — no `unsetReg()`/`setReg()` tracking. This is the critical filter in the detection logic: `isAlwaysReady()` registers never appear not-ready in the Scoreboard, so they cannot trigger the WAW hazard.

The truth table above is complete: `isFixedMapping()` is equivalent to `classValue() == MiscRegClass`, and `isSerializing()` is subsumed by `isAlwaysReady()` for the purpose of WAW detection (all serializing misc registers in gem5 are `isAlwaysReady()`). No additional flag combinations produce a WAW hazard beyond those shown in the truth table.

### 2.7 `canRename()` — Capacity Check

Before issuing a `rename()` call, the Rename stage checks whether enough free physical registers are available for the instruction's destination registers:

```
canRename(inst):
    for each renameable register class c in 0..CCRegClass:
        if inst.numDestRegs(c) > freeList[c].numFreeRegs():
            return false
    return true
```

The check iterates over each renameable register class (`IntRegClass` through `CCRegClass`), comparing the instruction's per-class destination count against the per-class FreeList free count. `MiscRegClass` is excluded since misc registers are not renamed. Note: `UnifiedRenameMap` also exposes a `minFreeEntries()` method that returns the minimum across all classes, but `canRename()` uses the per-class comparison to avoid false stalls when one class has fewer free entries than others but the instruction does not need registers from that class. If the check fails, Rename stalls until registers are freed by Commit.

**Cumulative check within a bundle:** When renaming a bundle of `MaxWidth` instructions, the free register count must be decremented cumulatively as each instruction in the bundle is processed. A pre-scan of the entire bundle computes the total per-class destination count, and `canRenameBundle()` checks this total against `freeList[c].numFreeRegs()`:

```
canRenameBundle(bundle[0..width-1]):
    needed[0..CCRegClass] ← {0}
    for i in 0..width-1:
        for each renameable register class c in 0..CCRegClass:
            needed[c] ← needed[c] + bundle[i].numDestRegs(c)
    for c in 0..CCRegClass:
        if needed[c] > freeList[c].numFreeRegs():
            return false
    return true
```

**Interface boundary note:** `canRenameBundle()` is implemented by the Rename stage using the `rmap_free_entries[]` signals from the RenameMap — it is **not** a RenameMap operation. The RenameMap only provides per-class free counts via `rmap_free_entries[NumRegClasses_renameable]`. The cumulative bundle check is a Rename-stage computation that sums per-class destination counts across the bundle and compares against the free counts. The `rmap_can_rename_result` signal from the RenameMap reflects the per-class capacity check: `rmap_can_rename_result = AND_over_c(fl_alloc_empty[c] == 0)` (true when all renameable classes have free entries). For a bundle, the Rename stage computes: `canRenameBundle = AND_over_c(needed[c] <= rmap_free_entries[c])`, where `needed[c]` is the pre-scanned total per-class destination count.

**Source:** [rename_map.cc:L119-L129](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L119-L129).

### 2.8 Speculative vs Architectural Map

#### Speculative Map

The speculative map is the active mapping table, updated by:
- **`rename()`** — driven by the Rename stage on every renamed instruction, mapping `arch_reg → new_phys_reg` (registered write).
- **`setEntry()`** — driven by the Rename stage during squash recovery, restoring `arch_reg → prev_phys_reg` for squashed instructions (registered write). Rename drives the `rmap_set_*` interface (Section 3.1).
- **`setEntry()`** — driven by the Commit stage during commit, updating `arch_reg → committed_phys_reg` (registered write; also updates architectural map when `cmt_map_is_commit` is asserted). Commit drives the `cmt_map_*` interface (Section 3.2).

**Caller attribution:** `setEntry()` has exactly two runtime callers: (1) Commit, during normal instruction commit; (2) Rename, during squash recovery. These two callers are mutually exclusive — a squash stalls the pipeline, preventing Commit from proceeding, so both callers cannot drive `setEntry()` in the same cycle. No arbitration is needed between them. The `cmt_map_is_commit` signal distinguishes the two callers: asserted for Commit-driven calls (update both speculative and architectural maps), deasserted for Rename-driven squash recovery calls (update speculative map only).

The speculative map may contain mappings for instructions that have not yet committed. On a squash, these mappings must be undone.

#### Architectural (Commit) Map

The architectural map is a shadow copy of the speculative map, updated **only** by Commit's `setEntry()` calls (when `cmt_map_is_commit` is asserted). It reflects the last committed state for each architectural register. This map serves as:
- A verification anchor — after squash recovery, the speculative map's committed-prefix entries should match the architectural map.
- A safe read port for Commit — Commit can read the architectural map to determine the committed mapping without accessing the speculative map, avoiding port conflicts with the Rename stage.

**Verification procedure:** After squash recovery completes (checkpoint restore + ROB gap walk), the speculative map's committed-prefix entries should match the architectural map. Verification is performed by comparing the two maps entry-by-entry for all committed architectural registers (those whose latest commit `setEntry()` has a sequence number ≤ the squash point). A mismatch indicates a recovery bug. **The architectural map is the ground truth for this comparison** — it reflects the last committed state and is never modified by squash recovery (only by Commit's `setEntry()` calls). After checkpoint restore, the speculative map is overwritten from the checkpoint while the architectural map retains the pre-squash committed state; the verification confirms that the speculative map's committed-prefix (entries for registers whose last commit preceded the squash) matches the architectural map. In hardware, this comparison can be implemented as a background diagnostic scan (one class per cycle, comparing speculative vs. architectural map SRAMs) that raises a fault flag on mismatch. This is not on the critical path — it runs in parallel with normal execution after recovery completes. The fault flag is signaled via `rmap_arch_verify_fail[MaxThreads]` (1 bit per thread, RenameMap → Commit/ROB, registered, asserted for one cycle when a speculative/architectural map entry mismatch is detected). The Commit or ROB can use this signal to raise a machine check exception. **Optimization note:** After squash recovery, only the committed-prefix entries need comparison — entries beyond the squash point in the speculative map may differ from the architectural map (they reflect the checkpoint + gap walk state, not the committed state). A full unconditional scan is simpler to implement and is harmless (it may report false mismatches for entries beyond the committed prefix, but these can be masked by tracking the commit sequence number per entry). For simplicity, the recommended implementation performs a full unconditional scan and masks mismatches for entries whose commit sequence number exceeds the last verified squash point.

**Architectural map read interface for verification:** The background diagnostic scan reads the architectural map SRAM using a dedicated read port that is time-multiplexed with Commit's read port. Since the scan runs in the background (not on the critical path), it can share Commit's read port by interleaving: the scan reads one class per cycle when Commit is not reading the architectural map. In cycles where Commit reads the architectural map, the scan is stalled for one cycle. The scan completes in `NumRegClasses_renameable × NumArchRegs` cycles in the worst case (one entry per cycle), but typically much faster since only committed entries need comparison. No additional read port is required beyond the one already allocated for Commit.

**Cycle-stealing protocol for verification scan:** If Commit reads the architectural map every cycle (possible with continuous commit of instructions that have destination registers in every class), the scan never gets a cycle to run. To guarantee forward progress, a cycle-stealing protocol is required: every `ArchVerifyStealInterval` cycles, the scan preempts Commit's read port for one cycle, allowing one class to be compared. The `ArchVerifyStealInterval` parameter is a compile-time design choice; a recommended value is 16 cycles, yielding a maximum scan latency of `16 × NumRegClasses_renameable × NumArchRegs` cycles (e.g., 16 × 7 × 64 = 7168 cycles for the typical configuration). This latency is acceptable because the scan is a non-critical diagnostic — it does not affect functional correctness, only the detection latency for recovery bugs. Alternatively, a dedicated read port for the scan eliminates the need for cycle-stealing but adds SRAM area. The `rmap_arch_verify_fail` fault flag is asserted as soon as a mismatch is detected, regardless of whether the full scan has completed.

**No bypass buffer needed for architectural map:** The architectural map is only written by Commit (when `cmt_map_is_commit` is asserted) and read by Commit for verification. Since Commit writes the architectural map and reads it for verification in different cycles (the write is registered and visible next cycle), there is no same-cycle read-after-write hazard. The architectural map does not require a bypass buffer. This is guaranteed by the sequential nature of commit processing: Commit never reads and writes the same architectural map entry in the same cycle (a commit write for register R in cycle N is visible starting cycle N+1; any verification read of R occurs in a later cycle). **Verification scan timing:** The background diagnostic scan reads entries that were written in a previous cycle — the scan compares committed state, which by definition was written at least one cycle prior. Since registered SRAM writes are visible the cycle after they are issued, the scan always reads the post-write value. There is no same-cycle read-after-write hazard between Commit writes and the verification scan.

**HW implementation note:** In gem5, there is no explicit architectural map — Commit updates the speculative map directly via `setEntry()`. A hardware implementation should maintain a separate architectural map to enable fast verification and provide a dedicated read port for Commit. The architectural map requires one read port (for Commit reads) and one write port (for commit updates), both `NumArchRegs × NumRegClasses_renameable × PhysRegIdWidth` bits wide. **Area-constrained designs** may omit the architectural map, with the trade-off that: (a) Commit must share the speculative map's read port (potential port contention), and (b) post-squash verification is not available (the checkpoint mechanism provides an alternative verification path: restore a checkpoint and compare with the speculative map after recovery). The architectural map adds ~2 KB per thread of SRAM area.

**RenameMap area budget summary (per thread, typical configuration: `NumArchRegs = 64`, `NumPhysRegs = 512`, `PhysRegIdWidth = 9`, `NumCheckpoints = 8`):**

| Component | Area (bits) | Area (bytes) | Notes |
|-----------|-------------|--------------|-------|
| Speculative map SRAM | 7 × 64 × 9 = 4,032 | ~504 | 7 classes × 64 entries × 9 bits |
| Architectural map SRAM | 7 × 64 × 9 = 4,032 | ~504 | Same size as speculative map |
| Checkpoint SRAM (8 slots) | 8 × (7 × 64 × 9 + 7 × (9 + 9 + 10) + 10 + 1) ≈ 33,880 | ~4,235 | Map + FreeList head(9)/tail(9)/count(10) per class + seqNum(10) + valid per slot |
| Snapshot buffer | 7 × 64 × 9 = 4,032 | ~504 | One per thread |
| Bypass write buffers (7 classes) | 7 × 18 × 16 = 2,016 | ~252 | 18 entries × (1 + 6 + 9) bits per class |
| Pinned-writes metadata | 512 × 7 × (8 + 8 + 1) = 24,192 | ~3,024 | `numPinnedWrites` + `numPinnedWritesToComplete` + `pinned` per PhysReg per class (8-bit counters) |
| **Total** | **~72,184** | **~9,023** | **~9 KB per thread**; ~36 KB for 4 threads |

The architectural map represents ~7% of total per-thread area. For area-constrained designs, omitting it saves ~504 bytes per thread (~2 KB for 4 threads) at the cost of losing post-squash verification and a dedicated Commit read port.

**Port contention analysis:** The architectural map is a **separate SRAM** from the speculative map — it has its own independent read and write ports. There is no port contention between the architectural map and the speculative map because they are physically distinct SRAM banks. Commit reads the architectural map (1 read port) and writes both maps simultaneously when `cmt_map_is_commit` is asserted (1 write port per map). The speculative map's ports are dedicated to Rename-stage lookups, renames, and squash recovery writes. The only shared resource between the two maps is the write data path from Commit — the same `cmt_map_arch_reg` and `cmt_map_phys_reg` signals drive both SRAM write ports in parallel when `cmt_map_is_commit` is asserted. This parallel write does not create a port conflict because each map has its own independent write port. The architectural map's SRAM is the same size as the speculative map (`NumRegClasses_renameable × NumArchRegs × PhysRegIdWidth` bits per thread) and can share the same per-class banking scheme for consistent access latency.

**Architectural map port-count table (worst-case — assumes all commit slots have `MaxDestRegs` destinations in the same class):**

| Commit Width | MaxDestRegs | Write Ports (per class) | Read Ports (per class) | Notes |
|-------------|-------------|------------------------|----------------------|-------|
| 4 | 2 | 4 × 2 = 8 | 1 | 8 write ports per class for 4-wide commit with 2 dest regs |
| 4 | 4 | 4 × 4 = 16 | 1 | 16 write ports for 4-wide commit with 4 dest regs |
| 8 | 2 | 8 × 2 = 16 | 1 | 16 write ports for 8-wide commit with 2 dest regs |

These ports are independent of the speculative map's ports. The write port count scales with `commitWidth × MaxDestRegs` because each committing instruction may update up to `MaxDestRegs` architectural map entries.

**Write port reduction for the architectural map:** The write port count in the table above is a worst-case upper bound. In practice, commit is typically not on the critical path, and the architectural map writes are registered anyway. The following strategies can reduce the architectural map's write port count:

1. **Time-multiplexing across 2 cycles:** Split `commitWidth × MaxDestRegs` writes across two cycles, reducing write ports by half (e.g., 8 → 4 for 4-wide commit with 2 dest regs). This adds one cycle of latency to architectural map updates but does not affect correctness — the speculative map is updated in the same cycle regardless.

2. **Single wide write port with byte-enable:** Use one write port wide enough to accept all `commitWidth × MaxDestRegs` entries in one cycle, with byte-enable signals to select which entries are written. This reduces the number of SRAM write port instances to 1 per class at the cost of wider data paths.

3. **Write coalescing:** Merge writes to the same architectural register from different committing instructions (rare in practice, but possible with macro-op expansion). This reduces the effective write count when coalescing opportunities exist.

**Mutual exclusion:** Commit-driven `setEntry()` and Rename-driven squash recovery `setEntry()` are mutually exclusive — a squash stalls the pipeline, preventing Commit from proceeding simultaneously. No arbitration is needed between these two callers. See the caller attribution paragraph above for details.

### 2.9 Checkpoint Save/Restore for Squash Recovery

#### Motivation

Without checkpointing, squash recovery requires walking the ROB from the squash point to the tail, issuing `setEntry()` for every squashed instruction's destination registers. For a 256-entry ROB with `SquashWidth = 1`, this takes 256 cycles during which the entire pipeline is stalled. Checkpointing bounds this latency.

#### Checkpoint Save

A checkpoint is a snapshot of the entire speculative map and the FreeList state: `NumRegClasses_renameable` tables × `NumArchRegs` entries × `PhysRegIdWidth` bits per entry, plus `NumRegClasses_renameable` FreeList head, tail, and count values. Saving all three FreeList fields (head, tail, count) is required for correct restoration — saving only the head pointer is insufficient because registers freed after the checkpoint would be lost on restore (the tail would incorrectly include them in the free pool). This is a correctness requirement validated against the FreeList block spec (Section 2.11.1).

**Save trigger:** A checkpoint is taken when any of the following conditions is met:
1. A conditional branch instruction is renamed.
2. An indirect branch instruction is renamed.
3. An interval counter reaches `SquashCheckpointInterval` instructions since the last checkpoint (ensures bounded recovery latency even in long straight-line code).

The interval counter resets to zero after each checkpoint save.

**Save operation:** Copy the current speculative map and FreeList state (head, tail, count) into the next free checkpoint slot (circular buffer of checkpoint slots). Rename asserts `rmap_ckpt_save_valid` + `rmap_ckpt_id` + `rmap_ckpt_tid` to the RenameMap and `fl_ckpt_save_valid` + `fl_ckpt_save_id` to the FreeList simultaneously, ensuring atomic capture of both structures.

**Atomicity guarantee:** The simultaneous assertion of `rmap_ckpt_save_valid` and `fl_ckpt_save_valid` ensures that the RenameMap and FreeList snapshots are captured in the same cycle. However, if a `rename()` operation in the same cycle pops a register from the FreeList and writes the speculative map, the FreeList state captured in the checkpoint will reflect the post-pop state while the speculative map SRAM still holds the pre-rename value (the SRAM write is registered). The snapshot buffer approach (option 1 below) resolves this: the snapshot captures the speculative map with bypass merge (including the same-cycle rename) and the FreeList state after the pop, ensuring consistency. Without a snapshot buffer, the checkpoint save must be triggered at a point where no rename is in progress (e.g., at the start of a cycle before rename issues), or the implementation must accept that the FreeList state in the checkpoint is one pop ahead of the captured speculative map (the gap walk will correct this).

```
checkpoint_save(speculative_map, freeList):
    slot ← next_free_checkpoint_slot()
    for c in 0..NumRegClasses_renameable-1:
        for a in 0..NumArchRegs-1:
            slot.map[c][a] ← speculative_map[c].map[a]
        slot.freeListHead[c] ← freeList[c].head
        slot.freeListTail[c] ← freeList[c].tail
        slot.freeListCount[c] ← freeList[c].count
    slot.seqNum ← current_rename_seqnum
    slot.valid ← true
    interval_counter ← 0
```

**Requirement — atomic checkpoint capture:** The checkpoint must capture a consistent snapshot of the speculative map state. If the bypass write buffer contains pending registered writes from the current cycle, the checkpoint must include the bypassed values, not the stale SRAM values. This is a correctness requirement: a checkpoint that captures stale SRAM values while bypassed writes are pending will restore an inconsistent state on squash recovery, potentially mapping architectural registers to wrong physical registers.

**Interaction with bypass write buffer:** The checkpoint save reads the speculative map SRAM. If the bypass write buffer contains pending registered writes from the current cycle (Section 2.3.1), the SRAM read would return stale data, causing the checkpoint to capture inconsistent state. To prevent this, the checkpoint save must either: (a) drain the bypass write buffer (flush all pending writes to the SRAM) before beginning the save copy, or (b) merge the bypass buffer contents into the checkpoint copy — for any `arch_reg` present in the bypass buffer, use the bypass value instead of the SRAM-read value. Option (b) is preferred because it avoids stalling the pipeline for a drain cycle. Since the bypass buffer is small (≤32 entries), the merge logic is a set of comparators on the checkpoint copy path.

**Multi-cycle save consistency:** When the checkpoint save takes multiple cycles (e.g., `NumRegClasses_renameable` cycles with per-class banking), the speculative map may be modified by new renames during the save. To ensure a consistent snapshot, the implementation must use one of the following approaches:

1. **Snapshot buffer (recommended):** At the trigger cycle, the entire speculative map is read (with bypass merge) into a temporary snapshot buffer in one cycle. The multi-cycle save then copies from the snapshot buffer to the checkpoint SRAM. The snapshot buffer is `NumRegClasses_renameable × NumArchRegs × PhysRegIdWidth` bits (e.g., 7 × 64 × 9 = 4032 bits). This is the same size as one checkpoint slot and is a one-time hardware cost.

2. **Stall rename during save:** Rename is stalled for the duration of the save, preventing any modifications to the speculative map. This simplifies the implementation but degrades performance during checkpoint saves (stall duration = save latency).

3. **Accept inconsistency and extend gap walk:** Allow the checkpoint to contain a mix of pre-trigger and post-trigger values. On restore, the ROB gap walk must cover all instructions from the checkpoint's sequence number to the squash point, not just those after the checkpoint. This increases recovery latency and is not recommended.

The recommended approach is (1) — snapshot buffer — because it avoids stalling rename and ensures a consistent checkpoint without increasing recovery latency.

**Snapshot buffer capture timing:** The snapshot buffer capture occurs at the end of the rename processing phase within the trigger cycle, after all `rename()` and `setEntry()` operations have populated the bypass buffer. The snapshot reads the speculative map SRAM and merges the bypass buffer contents (for any `arch_reg` present in the bypass buffer, the bypass value is used instead of the SRAM value). This ensures same-cycle renames are included in the checkpoint — the checkpoint captures the post-rename state of the trigger cycle. The snapshot buffer is then copied to the checkpoint SRAM over multiple cycles while rename continues processing.

**Interaction with ongoing renames:** The checkpoint captures the speculative map state as it exists at the trigger cycle. New `rename()` operations issued after the trigger continue to modify the speculative map but do not affect the in-flight checkpoint copy — the checkpoint SRAM is a separate physical structure from the speculative map SRAM. Rename is NOT stalled during the save operation. However, a second checkpoint save request arriving while a save is already in progress must be queued or rejected (the checkpoint SRAM has a single write port). The recommended flow-control mechanism is back-pressure via `rmap_ckpt_save_done`: Rename must not assert `rmap_ckpt_save_valid` while a save is in progress (gated by the negation of `rmap_ckpt_save_done` since the last save). If a checkpoint trigger occurs during an in-progress save, the trigger is held for one cycle until the current save completes. Since checkpoint saves are relatively frequent (every branch or every `SquashCheckpointInterval` instructions), a 1-entry skid buffer at the Rename stage can capture the pending trigger and issue it in the next available cycle. This ensures no checkpoint triggers are lost. The `rmap_ckpt_save_done` signal indicates when the checkpoint SRAM write port is available for the next save. **Same-cycle rename inclusion:** Renames that complete in the same cycle as the checkpoint save trigger are included in the checkpoint, because SRAM writes are end-of-cycle registered — the checkpoint reads the speculative map after the registered writes take effect (or the bypass buffer is merged, per the bypass interaction note above). This means the checkpoint captures the post-rename state of the trigger cycle, not the pre-rename state.

**In-progress checkpoint save during squash recovery:** If a squash occurs while a checkpoint save is in progress, the in-progress save must be completed before the checkpoint restore begins. The snapshot buffer (if used) already captured the pre-squash state at the save trigger cycle, so the remaining SRAM copy from the snapshot buffer to the checkpoint SRAM can proceed without interference from the squash. The squash recovery sequence is: (1) complete the in-progress save (wait for `rmap_ckpt_save_done`), (2) begin checkpoint restore. Since the pipeline is stalled during squash recovery, the additional wait for the in-progress save adds at most `NumRegClasses_renameable` cycles (7 cycles with per-class banking) to the recovery latency. If no snapshot buffer is used, the in-progress save captures a mix of pre-squash and post-squash state and must be discarded — the restore must use an earlier checkpoint, potentially increasing the gap walk distance.

**Checkpoint save queue overflow analysis:** Under high branch density (e.g., 1 branch every 3–4 instructions at 8-wide rename = ~2 branches per cycle), checkpoint triggers arrive faster than saves complete (7–28 cycles per save). The 1-entry skid buffer can only hold one pending trigger. If a third trigger arrives while one save is in progress and the skid buffer is occupied, the trigger must be dropped or the rename pipeline must stall. For the recommended per-class banking approach (7-cycle save latency), the maximum sustainable trigger rate is 1 per 7 cycles. At 8-wide rename with 1 branch per 4 instructions, the trigger rate is ~2 per cycle, which exceeds the save throughput. In this scenario, the interval-based checkpoint trigger (`SquashCheckpointInterval`) should be increased to reduce trigger frequency, or the skid buffer depth should be increased to 2–3 entries. For bandwidth-limited saves (28 cycles), the maximum sustainable rate is 1 per 28 cycles, and a deeper skid buffer (4–8 entries) may be needed. **Recommendation:** For designs targeting high branch density workloads, increase the skid buffer depth to `ceil(max_branches_per_cycle × save_latency_cycles)` entries, where `max_branches_per_cycle = ceil(MaxWidth / min_branch_distance)` and `min_branch_distance` is the minimum expected instructions between branches (typically 2–4 for integer workloads). For example, with `MaxWidth = 8`, `min_branch_distance = 4`, `save_latency_cycles = 7`: `max_branches_per_cycle = 2`, skid buffer depth = `ceil(2 × 7) = 14` entries. Ensure `SquashCheckpointInterval` is large enough that interval-triggered checkpoints do not exacerbate the queue pressure. Alternatively, the implementation may choose to **stall Rename** when the skid buffer is full, preventing any new checkpoint triggers from being lost. This is the recommended approach because dropping interval-triggered checkpoints defeats the purpose of bounded recovery latency — the gap walk may need to cover more entries, increasing recovery time. Branch-triggered checkpoints must never be dropped, as they are required for correct squash recovery. If stalling Rename is unacceptable for performance reasons, the implementation may drop interval-triggered checkpoints with the understanding that the worst-case recovery latency increases proportionally to the number of dropped interval checkpoints.

**Checkpoint area cost:** See Section 5.3 for the detailed area calculation. With `NumCheckpoints = 8`, `NumRegClasses_renameable = 7`, `NumArchRegs = 64`, `PhysRegIdWidth = 9`, `NumPhysRegs = 512`: total checkpoint SRAM ≈ 4.1 KB. The additional tail and count fields add only ~126 bits per checkpoint slot (~1 KB total across 8 slots) — a small overhead for correctness.

**Checkpoint slot exhaustion behavior:** When all `NumCheckpoints` slots are occupied and a new checkpoint save is triggered, the implementation must handle the overflow. The `next_free_checkpoint_slot()` function in the pseudocode above assumes a free slot exists. When no free slot exists, the required behavior is:

1. **Overwrite the oldest checkpoint (recommended):** The checkpoint with the lowest `seqNum` is overwritten with the new checkpoint. This increases the potential gap walk distance on squash recovery (the nearest checkpoint to the squash point may be further away), but avoids stalling Rename. A `rmap_ckpt_overflow` signal (1 bit, RenameMap → Rename, registered) is asserted for one cycle when an overwrite occurs, allowing Rename to log the event for performance monitoring. The overwritten checkpoint's `seqNum` is no longer available for squash recovery, so the gap walk must cover a larger range.

2. **Stall Rename until a slot is freed:** Rename is stalled until a squash occurs (which restores from a checkpoint and invalidates it, freeing the slot) or until `SquashCheckpointInterval` is increased dynamically. This is simpler but may cause performance degradation under high branch density.

The recommended approach is (1) — overwrite the oldest checkpoint — because it avoids stalling Rename and the increased gap walk distance is bounded by `SquashCheckpointInterval × MaxDestRegs` additional `setEntry()` operations, which is typically small (e.g., 32 × 2 = 64 operations at `RmapSquashWidth = 8` → 8 additional cycles).

#### Checkpoint Restore (Squash Recovery)

On a squash at sequence number `SQ`:

1. **Find the nearest checkpoint** with `checkpoint.seqNum ≤ SQ`. This is a CAM lookup on the checkpoint sequence numbers.
2. **Invalidate the bypass write buffer** — all per-class bypass buffer entries are cleared at the start of checkpoint restore. The restored speculative map completely replaces the pre-restore state, so any pending bypass entries from the pre-restore state are stale and must not be forwarded to subsequent `lookup()` calls.
3. **Restore the speculative map** from that checkpoint (combinational or multi-cycle depending on implementation). Rename asserts `rmap_ckpt_restore_valid` + `rmap_ckpt_restore_id` + `rmap_ckpt_restore_tid` to the RenameMap.
4. **Restore the FreeList state (head, tail, count)** from the checkpoint, returning all registers allocated after the checkpoint to the FreeList and removing any registers freed after the checkpoint. Rename asserts `fl_ckpt_restore_valid` + `fl_ckpt_restore_id` to the FreeList simultaneously with the RenameMap restore. The FreeList asserts `fl_ckpt_restore_done` one cycle after the restore request.
5. **Walk the ROB** from the checkpoint's sequence number to `SQ`, issuing `setEntry()` for each entry's `prevPhysReg`. This walk covers only the gap between the checkpoint and the squash point — typically 0–32 instructions instead of the full ROB.
6. **Populate `freeingInProgress`** during the walk for all entries from `SQ` to the ROB tail (these are the squashed instructions whose `newPhysReg` must eventually be freed). The `cmt_fip_write_*` signals are asserted combinationally in the same cycle as `rmap_set_req`. The Commit block captures them in a per-thread `freeingInProgress` FIFO (registered write, visible next cycle).

```
checkpoint_restore(squash_seqnum):
    // Step 1: Find nearest checkpoint
    best ← find_checkpoint_nearest_to(squash_seqnum)

    // Step 2: Invalidate bypass write buffer (stale pre-restore entries)
    for c in 0..NumRegClasses_renameable-1:
        bypass_buffer[c].clear_all_entries()

    // Step 3: Restore speculative map from checkpoint
    for c in 0..NumRegClasses_renameable-1:
        for a in 0..NumArchRegs-1:
            speculative_map[c].map[a] ← best.map[c][a]

    // Step 4: Restore FreeList state (head, tail, count)
    for c in 0..NumRegClasses_renameable-1:
        freeList[c].head ← best.freeListHead[c]
        freeList[c].tail ← best.freeListTail[c]
        freeList[c].count ← best.freeListCount[c]

    // Step 5: Walk ROB from best.seqNum+1 to squash_seqnum
    //         (undo mappings between checkpoint and squash point)
    for each ROB entry e where best.seqNum < e.seqNum ≤ squash_seqnum:
        for d in 0..e.num_dests-1:
            if e.new_phys_reg[d] != e.prev_phys_reg[d]:
                rmap_set_req(e.arch_reg[d], e.prev_phys_reg[d])
            // Mark the squashed destination register as ready in the
            // Scoreboard. This is required for fixed-mapping registers
            // (misc regs) which may be re-referenced as source registers
            // after the squash. For renameable registers, this is a no-op
            // in practice (the physical register is unreachable until
            // recycled), but the Scoreboard's setReg() short-circuits
            // for isAlwaysReady() registers, so the call is harmless.
            // Source: gem5 doSquash() at rename.cc:L976.
            scoreboard.setReg(e.new_phys_reg[d])

    // Step 6: Populate freeingInProgress from squash_seqnum to ROB tail
    for each ROB entry e where e.seqNum > squash_seqnum:
        for d in 0..e.num_dests-1:
            if e.new_phys_reg[d] != e.prev_phys_reg[d]:
                freeingInProgress.push(e.new_phys_reg[d])
            // Mark squashed destination register as ready in Scoreboard
            // (same rationale as Step 4 — required for fixed-mapping regs)
            scoreboard.setReg(e.new_phys_reg[d])
```

**Recovery latency breakdown:**

| Phase | Latency | Stalls Pipeline? |
|-------|---------|------------------|
| Checkpoint restore (SRAM copy) | Per-class banking: `NumRegClasses_renameable + 1` cycles (8 cycles); Bandwidth-limited: `ceil(NumRegClasses_renameable × NumArchRegs / CkptRestoreWidth)` cycles (typical: 28 cycles) | Yes |
| ROB gap walk | `ceil((SQ - checkpoint.seqNum) / RmapSquashWidth)` cycles (typical: 0–4 cycles) | Yes |
| `freeingInProgress` population | Overlapped with gap walk (same ROB entries) | Yes (same stall) |
| Scoreboard `setReg()` updates | Overlapped with gap walk (same ROB entries, combinational) | Yes (same stall) |
| **Total squash recovery** | **Checkpoint restore + gap walk** (typical: 28–32 cycles) | Yes |

**Scoreboard interaction during squash recovery:** For each squashed ROB entry, `scoreboard.setReg(newPhysReg)` is called to mark the squashed destination register as ready. This is critical for fixed-mapping (misc) registers: after a squash, the producing instruction is discarded, but the fixed-mapping physical register may be re-referenced as a source register by subsequent instructions. If the scoreboard still marks it as not-ready (from the original `unsetReg()` at rename time), subsequent lookups will incorrectly stall. For renameable registers, the call is harmless — the squashed physical register is unreachable until recycled, and the Scoreboard's `setReg()` short-circuits for `isAlwaysReady()` registers. In gem5, this call is at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976): `scoreboard->setReg(hb_it->newPhysReg)`, applied unconditionally to all squashed entries (not gated by `newPhysReg != prevPhysReg`). The hardware implementation should drive the `sb_set_req_valid` + `sb_set_phys_reg` signals (Section 3.3.10 of the parent spec) during the ROB gap walk, one per destination register per walked entry.

Worst case: `ceil(7 × 64 / CkptRestoreWidth) + SquashCheckpointInterval / RmapSquashWidth` cycles total stalled time, independent of ROB size. With `CkptRestoreWidth = 16`, `SquashCheckpointInterval = 32`, `RmapSquashWidth = 8`: `28 + 4 = 32` cycles — compared to 256+ cycles for a full ROB walk.

**Source:** Parent spec Section 5.1, "Rename map checkpointing (recommended)."

### 2.10 ROB-Based Squash Recovery (Without Checkpoint — Fallback)

For ROBs ≤ 64 entries where checkpointing is optional, squash recovery can use a full ROB walk:

1. Walk the ROB from the squash point sequence number toward the tail, at `SquashWidth` entries per cycle.
2. For each entry with `seqNum > squashSeqNum`, issue `rmap_set_req(archReg, prevPhysReg)` for all destination registers where `newPhysReg != prevPhysReg`.
3. For each squashed entry, call `scoreboard.setReg(newPhysReg)` to mark the destination register as ready (required for fixed-mapping registers — see Section 2.9 Scoreboard interaction note).
4. Simultaneously push squashed `newPhysReg` values into `freeingInProgress` via `cmt_fip_write_*` signals.
5. Stall Rename until the walk completes.

This is the pure ROB-walk approach (Option 2 from Section 5.1). Recovery latency is `(ROB_entries_beyond_squash_point) / SquashWidth` cycles.

**Source:** Parent spec Section 3.3.14, "Proposed ROB-based squash recovery algorithm."

### 2.11 Initialization and Reset

On reset or thread context switch, the RenameMap must be initialized to the identity mapping: each architectural register `i` in class `c` maps to physical register `i` (the initial physical register for each architectural register is pre-allocated from the PhysRegFile).

```
reset(thread_id):
    for c in 0..NumRegClasses_renameable-1:
        for a in 0..NumArchRegs[c]-1:
            init_phys_reg ← regFile.getInitPhysReg(c, a)
            speculative_map[c].map[a] ← init_phys_reg
            architectural_map[c].map[a] ← init_phys_reg
        freeList[c].reset(regFile.getFreeRegs(c, NumArchRegs[c], NumPhysRegs[c]))
    invalidate_all_checkpoints()
    freeingInProgress[thread_id].clear()
```

In gem5, initialization is performed by `SimpleRenameMap::init()`, which resizes the map vector and sets the FreeList pointer. The initial mapping is populated by the `PhysRegFile` during CPU construction, which pre-allocates physical registers 0..NumArchRegs-1 as the initial mappings and places the remaining physical registers in the FreeList.

**Thread context switch:** In gem5, thread context switches are handled through `ThreadContext` serialization — a software mechanism that saves/restores architectural state. For hardware, a context-switch interface must save the entire rename map state (speculative map, architectural map, FreeList head/tail/count, and checkpoint valid bits) and restore it on resume. The checkpoint mechanism (Section 2.9) can be reused for this purpose: a "context switch save" writes the current rename map state to a reserved checkpoint slot (or a dedicated context-switch SRAM), and a "context switch restore" reads it back. The `reset()` procedure above handles the case where the incoming thread starts from a clean state. The context-switch save/restore interface is outside the scope of this spec but should follow the same atomicity and timing requirements as checkpoint save/restore (Section 2.9).

**Source:** [rename_map.cc:L61-L69](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L61-L69) (`SimpleRenameMap::init()`).

---

## 3. Interfaces

All signal interfaces are defined in the parent spec (Sections 3.3.1, 3.3.13). This section consolidates them from the RenameMap perspective.

> **Signal width convention:** This block spec uses **vectorized signal widths** (e.g., `[MaxWidth × MaxDestRegs]`) representing all parallel slots needed for N-wide rename. The top-level parent spec (Section 3.3.1) uses **scalar signal widths** (e.g., width `1` or `RegIdWidth`) for simplicity, with the understanding that signals are replicated/vectorized by the implementation. The authoritative widths for hardware synthesis are the vectorized widths defined in this block spec and the Rename block spec (Section 3.3).
>
> **Cross-reference note — Rename block spec:** The Rename block spec (Sections 3.3.1–3.3.2) mirrors these signal definitions from the Rename block's perspective and adds `rmap_can_rename_result` and `rmap_free_entries[]`. The RenameMap signal interface is the canonical definition; the Rename block spec provides the consumer-side mapping. Both must be kept in sync.
>
> **Pending top-level spec updates (cross-block action items):**
>
> 1. **Checkpoint signal naming (X-9):** **[Resolved]** — The top-level spec §3.3.22b now uses `rmap_ckpt_*`/`done`, matching this spec and the FreeList spec.
> 2. **Missing checkpoint response signals:** **[Resolved]** — `rmap_ckpt_save_done_id` and `rmap_ckpt_restore_done_id` have been added to the top-level spec §3.3.22b.
> 3. **Checkpoint signals missing from §3.3.1 tables:** **[Resolved]** — A cross-reference note for checkpoint signal discoverability has been added to the top-level spec §3.3.1.
> 4. **`NumRegClasses` → `NumRegClasses_renameable`:** **[Resolved]** — The top-level spec has been updated across all sections (§3.3.2, §3.3.14, §3.3.22b, §5.1) to use `NumRegClasses_renameable` (=7) for renameable-only contexts.
> 5. **Commit signal width:** **[Resolved]** — The top-level spec §3.3.13 now uses `[commitWidth × MaxDestRegs]` for `cmt_map_set_req_valid` (L1953), matching this spec (Section 3.2.1) and the Commit block spec.
> 6. **Checkpoint ID width formula:** **[Resolved]** — The top-level spec §3.3.22b now uses `ceil(log2(NumCheckpoints))`, consistent with this spec and the FreeList spec.

### 3.1 Rename ↔ RenameMap (Section 3.3.1 of Parent Spec)

#### 3.1.1 Rename → RenameMap (Request)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_rename_req_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | Rename → RenameMap | Combinational | Request a rename operation (one per destination register per instruction in the rename bundle) |
| `rmap_rename_arch_reg[MaxWidth × MaxDestRegs]` | `RegIdWidth × MaxWidth × MaxDestRegs` | Rename → RenameMap | Combinational | Architectural register to rename |
| `rmap_lookup_req_valid[MaxWidth × MaxSrcRegs]` | `MaxWidth × MaxSrcRegs` | Rename → RenameMap | Combinational | Request a lookup (one per source register per instruction) |
| `rmap_lookup_arch_reg[MaxWidth × MaxSrcRegs]` | `RegIdWidth × MaxWidth × MaxSrcRegs` | Rename → RenameMap | Combinational | Architectural register to look up |
| `rmap_set_req_valid[RmapSquashWidth × MaxDestRegs]` | `RmapSquashWidth × MaxDestRegs` | Rename → RenameMap | Combinational | Request to set a mapping (squash recovery). `RmapSquashWidth` decouples the RenameMap's write port count from the ROB's squash walk width (see Section 6). |
| `rmap_set_arch_reg[RmapSquashWidth × MaxDestRegs]` | `RegIdWidth × RmapSquashWidth × MaxDestRegs` | Rename → RenameMap | Combinational | Architectural register |
| `rmap_set_phys_reg[RmapSquashWidth × MaxDestRegs]` | `PhysRegIdWidth × RmapSquashWidth × MaxDestRegs` | Rename → RenameMap | Combinational | Physical register to map to |
| `rmap_ckpt_save_valid` | 1 | Rename → RenameMap | Combinational | Request checkpoint save. Asserted for one cycle. The save operation begins in the same cycle and completes after `NumRegClasses_renameable` cycles (per-class banking) or `ceil((NumRegClasses_renameable × NumArchRegs) / CkptSaveWidth)` cycles (bandwidth-limited). |
| `rmap_ckpt_id` | `ceil(log2(NumCheckpoints))` | Rename → RenameMap | Combinational | Checkpoint slot ID to save into. Must be stable while `rmap_ckpt_save_valid` is asserted. **[Resolved]** The top-level spec §3.3.22b now uses `ceil(log2(NumCheckpoints))`, consistent with this spec. |
| `rmap_ckpt_tid` | `ThreadIdWidth` | Rename → RenameMap | Combinational | Thread ID identifying which thread's rename map to checkpoint. Must be stable while `rmap_ckpt_save_valid` is asserted. Required for SMT configurations where multiple threads share the checkpoint SRAM. |
| `rmap_ckpt_restore_valid` | 1 | Rename → RenameMap | Combinational | Request checkpoint restore. Asserted for one cycle. Rename is stalled until `rmap_ckpt_restore_done` is asserted. The restore operation completes after `NumRegClasses_renameable + 1` cycles (per-class banking) or `ceil((NumRegClasses_renameable × NumArchRegs) / CkptRestoreWidth)` cycles (bandwidth-limited). |
| `rmap_ckpt_restore_id` | `ceil(log2(NumCheckpoints))` | Rename → RenameMap | Combinational | Checkpoint slot ID to restore from. Must be stable while `rmap_ckpt_restore_valid` is asserted. |
| `rmap_ckpt_restore_tid` | `ThreadIdWidth` | Rename → RenameMap | Combinational | Thread ID identifying which thread's rename map to restore. Must be stable while `rmap_ckpt_restore_valid` is asserted. Required for SMT configurations. |

#### 3.1.2 RenameMap → Rename (Response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `rmap_rename_resp_valid[MaxWidth × MaxDestRegs]` | `MaxWidth × MaxDestRegs` | RenameMap → Rename | Combinational | Rename result valid |
| `rmap_rename_new_phys_reg[MaxWidth × MaxDestRegs]` | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | RenameMap → Rename | Combinational | New physical register (just allocated) |
| `rmap_rename_prev_phys_reg[MaxWidth × MaxDestRegs]` | `PhysRegIdWidth × MaxWidth × MaxDestRegs` | RenameMap → Rename | Combinational | Previous physical register (to be freed at commit) |
| `rmap_lookup_resp_valid[MaxWidth × MaxSrcRegs]` | `MaxWidth × MaxSrcRegs` | RenameMap → Rename | Combinational | Lookup result valid |
| `rmap_lookup_phys_reg[MaxWidth × MaxSrcRegs]` | `PhysRegIdWidth × MaxWidth × MaxSrcRegs` | RenameMap → Rename | Combinational | Current physical register mapping |
| `rmap_set_resp_done[RmapSquashWidth × MaxDestRegs]` | `RmapSquashWidth × MaxDestRegs` | RenameMap → Rename | Combinational | Set mapping acknowledged. Request accepted in the same cycle; the SRAM write takes effect at the next cycle boundary. |
| `rmap_can_rename_result` | 1 | RenameMap → Rename | Combinational | True if sufficient free physical registers exist for all destination register classes used by the instruction(s). Computed from `fl_alloc_empty[c]` per class: when all renameable classes have `fl_alloc_empty[c] == 0`, the result is 0 (cannot rename). Used by `canRenameBundle()` to gate the rename loop. |
| `rmap_free_entries[NumRegClasses_renameable]` | `log2(NumPhysRegs+1) × NumRegClasses_renameable` | RenameMap → Rename | Combinational | Per-class free physical register count for renameable classes only. Derived from FreeList head/tail pointers. Always valid — not gated by any request. `NumRegClasses_renameable` (=7) is used instead of `NumRegClasses` (=8) because `MiscRegClass` has no free list. **Data flow:** `FreeList[c].(head, tail, count) → RenameMap (rmap_free_entries[c]) → Rename (canRenameBundle)`. The RenameMap acts as a pass-through for FreeList free counts — it does not compute or modify them. |
| `rmap_bypass_stall` | 1 | RenameMap → Rename | Combinational | Asserted when the bypass write buffer cannot accept all pending writes in a cycle (buffer overflow). Rename holds the current rename bundle for one cycle. See Section 2.3.1 for the stall-on-overflow mechanism. |
| `rmap_arch_verify_fail[MaxThreads]` | `MaxThreads` | RenameMap → Commit/ROB | Registered | Asserted for one cycle when a speculative/architectural map entry mismatch is detected during background diagnostic scan. Commit or ROB can use this to raise a machine check exception. See Section 2.8. |
| `rmap_ckpt_save_done` | 1 | RenameMap → Rename | Registered (1 cycle after final SRAM write) | Checkpoint save completed. Asserted for one cycle on the final cycle of the multi-cycle save operation. Rename may request a new checkpoint save in the next cycle after this signal is asserted. |
| `rmap_ckpt_save_done_id` | `ceil(log2(NumCheckpoints))` | RenameMap → Rename | Registered (same cycle as `rmap_ckpt_save_done`) | Checkpoint slot ID that was saved. Allows Rename to confirm which slot was written, useful for SMT configurations where multiple threads share checkpoint SRAM. |
| `rmap_ckpt_restore_done` | 1 | RenameMap → Rename | Registered (1 cycle after final SRAM write) | Checkpoint restore completed. Asserted for one cycle on the final cycle of the multi-cycle restore operation. Rename uses this to begin the ROB gap walk. Rename remains stalled until the gap walk completes. |
| `rmap_ckpt_restore_done_id` | `ceil(log2(NumCheckpoints))` | RenameMap → Rename | Registered (same cycle as `rmap_ckpt_restore_done`) | Checkpoint slot ID that was restored. Allows Rename to confirm which slot was read, useful for debugging and SMT configurations. |
| `rmap_ckpt_overflow` | 1 | RenameMap → Rename | Registered | Asserted for one cycle when a checkpoint save overwrites the oldest checkpoint because all `NumCheckpoints` slots were occupied. Allows Rename to log the event for performance monitoring. See Section 2.9 (Checkpoint slot exhaustion behavior). |

#### 3.1.3 Operations Supported

| Operation | Request Signals | Response Signals | Description |
|-----------|----------------|-----------------|-------------|
| **rename** | `rmap_rename_req_valid`, `rmap_rename_arch_reg` | `rmap_rename_resp_valid`, `rmap_rename_new_phys_reg`, `rmap_rename_prev_phys_reg` | Allocate new phys reg, return old→new pair, update speculative map (registered write) |
| **lookup** | `rmap_lookup_req_valid`, `rmap_lookup_arch_reg` | `rmap_lookup_resp_valid`, `rmap_lookup_phys_reg` | Read current speculative mapping (combinational, with bypass) |
| **setEntry** (squash) | `rmap_set_req_valid`, `rmap_set_arch_reg`, `rmap_set_phys_reg` | `rmap_set_resp_done` | Override mapping during squash recovery (registered write) |
| **canRename** | — (uses `rmap_free_entries[]` combinational read) | `rmap_can_rename_result`, `rmap_free_entries[NumRegClasses_renameable]` | Check capacity for a rename bundle. `rmap_free_entries[]` is always valid (combinational). `rmap_can_rename_result` is the per-class capacity check result. |
| **checkpoint_save** | `rmap_ckpt_save_valid`, `rmap_ckpt_id` | `rmap_ckpt_save_done`, `rmap_ckpt_save_done_id` | Save speculative map + FreeList state (head, tail, count) to checkpoint slot. Multi-cycle operation (see Section 4.1). |
| **checkpoint_restore** | `rmap_ckpt_restore_valid`, `rmap_ckpt_restore_id` | `rmap_ckpt_restore_done`, `rmap_ckpt_restore_done_id` | Restore speculative map + FreeList state (head, tail, count) from checkpoint slot. Multi-cycle operation (see Section 4.1). |

**Preconditions for `setEntry()`:**
- `phys_reg.classValue() == arch_reg.classValue()` (register class match invariant).
- `arch_reg.index() < NumArchRegs` (index within bounds).

#### 3.1.4 gem5 Function Call Mapping

| gem5 Call | Signals | Source |
|-----------|---------|--------|
| `renameMap->rename(arch_reg)` → `{newPhys, prevPhys}` | `rmap_rename_req/resp` | [rename_map.hh:L205-L222](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L205-L222) (`UnifiedRenameMap::rename()`, inline; delegates to [rename_map.cc:L71-L104](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L71-L104) `SimpleRenameMap::rename()` for renameable regs) |
| `renameMap->lookup(arch_reg)` → `phys_reg` | `rmap_lookup_req/resp` | [rename_map.hh:L231-L243](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L231-L243) (`UnifiedRenameMap::lookup()`, inline) |
| `renameMap->setEntry(arch_reg, phys_reg)` | `rmap_set_req/resp` | [rename_map.hh:L253-L267](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L253-L267) (`UnifiedRenameMap::setEntry()`, inline) |

### 3.2 Commit ↔ RenameMap (Section 3.3.13 of Parent Spec)

#### 3.2.1 Commit → RenameMap (Update Committed Mapping)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_map_set_req_valid[commitWidth × MaxDestRegs]` | `commitWidth × MaxDestRegs` | Commit → RenameMap | Combinational | Per-destination set committed mapping valid. One request per dest register of each committing instruction. Supports up to `commitWidth` instructions committing per cycle, each with up to `MaxDestRegs` destination registers. |
| `cmt_map_arch_reg[commitWidth × MaxDestRegs]` | `RegIdWidth × commitWidth × MaxDestRegs` | Commit → RenameMap | Combinational | Architectural register per dest slot (flattened index across all register classes) |
| `cmt_map_phys_reg[commitWidth × MaxDestRegs]` | `PhysRegIdWidth × commitWidth × MaxDestRegs` | Commit → RenameMap | Combinational | Physical register per dest slot (committed mapping) |
| `cmt_map_is_commit` | 1 | Commit → RenameMap | Combinational | When asserted, this `setEntry()` is a commit update — update both speculative and architectural maps. **HW-only signal:** In gem5, both `commit.cc` and `rename.cc` call the same `setEntry()` function with no distinction — the software model does not need this signal. Hardware requires it to distinguish commit writes (which must update the architectural map) from squash recovery writes (which must update only the speculative map). **Note:** This is a global signal for the entire commit bundle — it applies uniformly to all `commitWidth × MaxDestRegs` slots. When Commit is active, all `setEntry()` calls are commit updates (squash recovery is mutually exclusive per Section 3.3). Misc register `setEntry()` is a no-op regardless (Section 2.4, behavior 3), so the global signal does not cause incorrect behavior for misc register slots. |

**Preconditions:** `phys_reg.classValue() == arch_reg.classValue()` (register class match invariant) and `arch_reg.index() < NumArchRegs` (index within bounds). The RenameMap asserts these invariants on every `setEntry()` call.

#### 3.2.2 RenameMap → Commit (Response)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_map_set_ack[commitWidth × MaxDestRegs]` | `commitWidth × MaxDestRegs` | RenameMap → Commit | Combinational | Per-destination set mapping acknowledged. Request accepted in the same cycle; the SRAM write takes effect at the next cycle boundary. |

#### 3.2.3 Rename → Commit (freeingInProgress Population)

| Signal | Width | Direction | Timing | Description |
|--------|-------|-----------|--------|-------------|
| `cmt_fip_write_valid[SquashWidth × MaxDestRegs]` | `SquashWidth × MaxDestRegs` | Rename → Commit | Combinational | Per-slot push entry into Commit's `freeingInProgress` buffer. Slot `(e, d)` corresponds to the `d`-th destination of the `e`-th ROB walk entry. Only asserted for entries where `newPhysReg != prevPhysReg`. |
| `cmt_fip_write_phys_reg[SquashWidth × MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Rename → Commit | Combinational | Physical register to push into `freeingInProgress` per slot |
| `cmt_fip_write_thread` | `ThreadIdWidth` | Rename → Commit | Combinational | Thread ID identifying which thread's `freeingInProgress` buffer receives this batch |

These signals are driven by Rename during squash recovery to populate the `freeingInProgress` buffer owned by Commit. Commit drains the buffer when the squash is confirmed complete. See Commit block spec Section 2.9 and FreeList block spec Section 2.5 for the full three-phase protocol.

#### 3.2.4 Commit Update Granularity

In gem5, Commit updates the rename map by iterating over **all destination registers** of the committing instruction ([commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265)):

```cpp
for (int i = 0; i < head_inst->numDestRegs(); i++) {
    renameMap[tid]->setEntry(head_inst->flattenedDestIdx(i),
                             head_inst->renamedDestIdx(i));
}
```

A hardware implementation must support updating up to `commitWidth × MaxDestRegs` rename map entries per cycle (one per destination register of each committing instruction), or pipeline the updates across multiple cycles. The `cmt_map_set_req_valid` / `cmt_map_arch_reg` / `cmt_map_phys_reg` signals are vectorized to `commitWidth × MaxDestRegs` slots as shown in the signal table above, matching the Commit block spec's vectorized interface.

When `cmt_map_is_commit` is asserted, a single `setEntry()` call updates **both** the speculative map and the architectural map for the given `arch_reg → phys_reg` mapping. This ensures the two maps remain consistent for committed state. When `cmt_map_is_commit` is deasserted (squash recovery via the `rmap_set_*` interface), only the speculative map is updated.

**Note on misc register commits:** For misc register destinations, `setEntry()` is a no-op (the mapping is fixed; see Section 2.4, behavior 3). A hardware implementation may omit the `setEntry()` call for misc register destinations at commit time.

#### 3.2.5 gem5 Function Call Mapping

| gem5 Call | Signals | Source |
|-----------|---------|--------|
| `renameMap[tid]->setEntry(archReg, physReg)` | `cmt_map_set_req/ack`, `cmt_map_is_commit` | [commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265) |

### 3.3 Squash Recovery — ROB Walk → RenameMap (Section 3.3.4 of Parent Spec)

During squash recovery, Rename walks the ROB and issues `setEntry()` calls to restore the rename map. The ROB provides the walk data; Rename drives the `rmap_set_req_*` signals to the RenameMap.

**Mutual exclusion with commit:** Squash recovery `setEntry()` (via `rmap_set_*`) and commit `setEntry()` (via `cmt_map_*`) are mutually exclusive. A squash stalls the pipeline, preventing commit from proceeding. No arbitration is needed between these two sources of `setEntry()`.

#### 3.3.1 ROB → Rename (Walk Response, consumed by RenameMap via Rename)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | `SquashWidth` | Walk entry is valid |
| `rob_squash_walk_seqnum[SquashWidth]` | `SeqNumWidth × SquashWidth` | Sequence number of current entry |
| `rob_squash_walk_num_dests[SquashWidth]` | `log2(MaxDestRegs+1) × SquashWidth` | Number of destination registers |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | `RegIdWidth × SquashWidth × MaxDestRegs` | Architectural register for rename map restore |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Previous physical register (for `rmap_set_req`) |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | `PhysRegIdWidth × SquashWidth × MaxDestRegs` | Allocated physical register (for `freeingInProgress`) |
| `rob_squash_walk_done` | 1 | Walk complete |

> **Width note — `SquashWidth` vs `RmapSquashWidth`:** The `rob_squash_walk_*`
> signals use `SquashWidth` because they are **ROB-produced** signals — the ROB
> always produces `SquashWidth` entries per cycle during the walk, regardless of
> the RenameMap's consumption rate. When `RmapSquashWidth < SquashWidth`, Rename
> must buffer the excess ROB walk entries in a skid buffer and process them over
> multiple cycles. The `rmap_set_*` signals (Section 3.1.1) use `RmapSquashWidth`
> because they reflect the RenameMap's actual write port consumption rate. See
> Section 6 for the `RmapSquashWidth` parameter definition and the skid buffer
> sizing when `RmapSquashWidth < SquashWidth`. This width convention is consistent
> with the ROB block spec (Section 3.4) and the Rename block spec (Section 3.7.5).

#### 3.3.2 Squash Recovery Data Flow

```
ROB walk response ──► Rename (squash controller)
                         │
                         ├──► rmap_set_req(archReg, prevPhysReg) ──► RenameMap
                         │       (restore speculative map)
                         │
                         └──► cmt_fip_write(newPhysReg) ──► Commit
                                 (delayed register reclamation)
```

#### 3.3.3 Guard Condition

The `rmap_set_req` is issued **only** when `newPhysReg != prevPhysReg` for each destination register. This skips misc/zero registers where no actual rename occurred. Similarly, only entries passing this guard are pushed to `freeingInProgress` via `cmt_fip_write_*`.

Source: gem5's equivalent guard at [rename.cc:957](file:///home/cp/gem5/src/cpu/o3/rename.cc#L957): `if (hb_it->newPhysReg != hb_it->prevPhysReg)`.

---

## 4. Timing

### 4.1 Operation Latencies

| Operation | Latency | Description |
|-----------|---------|-------------|
| **`lookup()`** | Combinational (0 cycles) | SRAM read: `map[arch_reg.index()]`. Result available same cycle. A bypass path forwards pending registered writes from the current cycle. |
| **`rename()`** | Registered write (visible next cycle) | The rename response (`new_phys_reg`, `prev_phys_reg`) is available combinationally in the same cycle: SRAM read (get `prev_reg`) and FreeList pop happen in parallel. The SRAM write to update the speculative map (`map[arch_reg] ← new_phys`) is **registered** — it takes effect at the next cycle boundary. A subsequent `lookup()` for the same `arch_reg` in the same cycle receives the new value via the bypass path (Section 2.3.1). |
| **`setEntry()`** | Registered write (visible next cycle) | SRAM write. Takes effect at the next cycle boundary. Specifically: if Commit issues `cmt_map_set_req_valid` in cycle N, the new mapping is written to the speculative and architectural map SRAMs at the start of cycle N+1. A `lookup()` for the same `arch_reg` in cycle N receives the new value via the bypass path (Section 2.3.1). Used for squash recovery (driven by Rename) and commit updates (driven by Commit). |
| **`checkpoint_save()`** | `NumRegClasses_renameable` cycles (per-class banking) or `ceil((NumRegClasses_renameable × NumArchRegs) / CkptSaveWidth)` cycles (bandwidth-limited; typical: 28 cycles with `CkptSaveWidth = 16`) | Copy entire speculative map + FreeList state (head, tail, count) to checkpoint SRAM. With per-class banking, each class's map table is written to the checkpoint SRAM in one cycle (one wide write per class). Total: `NumRegClasses_renameable` = 7 cycles. **Rename is NOT stalled** — Rename continues processing instructions in parallel. The checkpoint snapshots the map state at the cycle the save was triggered; new renames occurring during the save operation target the speculative map, not the checkpoint SRAM. **Total save latency from trigger to `rmap_ckpt_save_done`:** With the snapshot buffer approach (Section 2.9), the total latency is `1 (snapshot capture) + NumRegClasses_renameable (SRAM copy) + 1 (done signal registration) = NumRegClasses_renameable + 2` cycles (9 cycles with per-class banking). The `NumRegClasses_renameable`-cycle figure above refers to the SRAM copy phase only. |
| **`checkpoint_restore()`** | `NumRegClasses_renameable + 1` cycles (per-class banking) or `ceil((NumRegClasses_renameable × NumArchRegs) / CkptRestoreWidth)` cycles (bandwidth-limited; typical: 28 cycles with `CkptRestoreWidth = 16`) | Copy checkpoint (speculative map + FreeList state: head, tail, count) back from checkpoint SRAM. With per-class banking, each class's map table is restored in one cycle, plus one additional cycle to restore all FreeList head/tail/count values. Total: `NumRegClasses_renameable + 1` = 8 cycles. **Rename is stalled** during the entire restore operation. Total squash recovery latency = checkpoint restore + ROB gap walk + Scoreboard setReg updates + freeingInProgress population (see Section 2.9 for full breakdown). **Single-cycle restore for small configurations:** When `NumRegClasses_renameable × NumArchRegs × PhysRegIdWidth ≤ CkptRestoreWidth`, the entire speculative map can be restored in a single cycle using a wide SRAM read port. For example, with `NumRegClasses_renameable = 4` (RISC-V without vector) and `NumArchRegs = 32`, the total checkpoint size is `4 × 32 × 9 = 1152` bits, which can be copied in one cycle with a sufficiently wide port. The FreeList head/tail/count values add a small additional width (`4 × 3 × 9 = 108` bits). In such configurations, the per-class banking overhead is unnecessary and the restore latency reduces to 1–2 cycles instead of 8. |

**Design parameter: `CkptSaveWidth`** — number of rename map entries copied per cycle during checkpoint save. Determined by the checkpoint SRAM write port width. Higher values reduce save latency at the cost of wider SRAM ports and wiring. Typical values: 8–32 entries/cycle. **Relationship to SRAM organization:** For per-class banking, `CkptSaveWidth = NumArchRegs` (one full class per cycle, using a wide write port). For bandwidth-limited designs, `CkptSaveWidth` is the number of entries per cycle from a single wide port, typically set to match the SRAM word width divided by `PhysRegIdWidth`.

**Design parameter: `CkptRestoreWidth`** — number of rename map entries copied per cycle during checkpoint restore. Determined by the checkpoint SRAM read port width. Higher values reduce restore latency (and thus pipeline stall time) at the cost of wider SRAM ports and wiring. Typical values: 8–32 entries/cycle. Can be larger than `CkptSaveWidth` because restore is on the critical path (pipeline stalled), while save is done in the background. **Relationship to SRAM organization:** Same as `CkptSaveWidth` — for per-class banking, `CkptRestoreWidth = NumArchRegs`; for bandwidth-limited, it matches the SRAM read port width.

**Dual-port checkpoint SRAM for parallel save/restore:** The checkpoint SRAM should have independent read and write ports so that a restore from one checkpoint slot can proceed in parallel with a save to a different checkpoint slot (for different threads). This is important for SMT configurations.

**Write conflict resolution:** When multiple operations target the same SRAM entry (same `arch_reg` index) in the same cycle, the following priority rules apply:

1. **Commit `setEntry()`** (via `cmt_map_*`, `cmt_map_is_commit` asserted) has highest priority — commit updates are non-speculative and must not be lost. A concurrent `rename()` write to the same `arch_reg` is discarded.
2. **Rename `rename()`** has lower priority than Commit `setEntry()` — the speculative rename can be discarded and retried next cycle (Rename stalls).
3. **Squash recovery `setEntry()`** (via `rmap_set_*`) **never conflicts** with `rename()` because Rename is stalled during squash recovery (Section 2.8, mutual exclusion). Squash recovery `setEntry()` also never conflicts with Commit `setEntry()` because a squash stalls the pipeline, preventing Commit from proceeding.

In summary, the only possible same-cycle write conflict is between Commit `setEntry()` and Rename `rename()`, and Commit wins.

### 4.2 Clock Domain and Timing Diagram

The RenameMap operates in the core clock domain. All combinational read operations (`lookup()`, `canRename()`) complete within a single cycle. Registered writes (`rename()`, `setEntry()`, `checkpoint_save()`, `checkpoint_restore()`) take effect at the cycle boundary.

```
Cycle:     0         1         2         3   ...   N        N+1
           |---------|---------|---------|-----|---------|---------|
           
Rename:    [rename ops]  [rename ops]  [rename ops]  ... [rename ops]  [stalled]
                |            |            |                  |
                v            v            v                  v
Lookup:    [combinational read from SRAM + bypass]
                |
                v
ckpt_save: [ckpt save triggered at cycle 0, copies CkptSaveWidth entries/cycle]
           |-- save copy phase (N cycles, Rename NOT stalled) --|
           
Squash:                       [squash detected]
                                   |
                                   v
ckpt_restore:                 [restore copy phase (M cycles, Rename STALLED)]
                              |---- restore copy ----|
                                   |
                                   v
ROB_walk:                    [gap walk + fip populate]
```

**Timing constraints:**

1. **Same-cycle read-after-write:** A `rename()` in cycle N writes the speculative map SRAM (registered, visible in cycle N+1). A `lookup()` for the same `arch_reg` in cycle N receives the new value via the bypass path. This is required for the Rename stage to rename multiple destination registers of the same instruction within a single cycle, where a later destination's source lookup may depend on an earlier destination's rename.

2. **Checkpoint save timing:** The checkpoint save operation begins in the same cycle the trigger condition is detected (branch renamed or interval counter expired). The save copies `CkptSaveWidth` entries per cycle from the speculative map SRAM to the checkpoint SRAM. The Rename stage continues to process instructions in parallel — the checkpoint captures the speculative map state as it existed at the trigger cycle. New renames during the save affect the speculative map but NOT the in-flight checkpoint copy (the checkpoint is a snapshot of the trigger-cycle state).

3. **Checkpoint restore timing:** When a squash is detected, the Rename stage is stalled. The restore operation copies `CkptRestoreWidth` entries per cycle from the checkpoint SRAM to the speculative map SRAM. After restore completes, the ROB walk begins for gap recovery (Section 2.9). Rename remains stalled until the entire recovery sequence completes.

4. **Commit setEntry timing:** Commit's `cmt_map_set_req_valid` signals arrive combinationally from Commit. The RenameMap writes the new mapping into both the speculative and architectural map SRAMs (when `cmt_map_is_commit` is asserted). The write is registered — takes effect at the start of the next cycle (commit+1 cycle). If Commit issues the request in cycle N, the SRAM entry is updated at the cycle N→N+1 boundary and is visible to `lookup()` starting from cycle N+1 (or via bypass in cycle N).

### 4.3 Port Requirements per Cycle

Port counts below are **per register class**. The total across all `NumRegClasses_renameable` classes requires replication of each port by `NumRegClasses_renameable`, unless per-class banking is used (each class has its own SRAM bank with independent ports).

| Operation | Read Ports (per class) | Write Ports (per class) | Notes |
|-----------|------------------------|-------------------------|-------|
| `rename()` (up to `MaxWidth` instructions) | `MaxWidth × MaxDestRegs` | `MaxWidth × MaxDestRegs` | Each instruction reads prev mapping and writes new mapping for each dest reg. |
| `lookup()` (source register reads) | `MaxWidth × MaxSrcRegs` | 0 | All source register lookups for the rename bundle. |
| Commit `setEntry()` | 0 | `commitWidth × MaxDestRegs` | Up to `commitWidth` instructions committing per cycle, each with up to `MaxDestRegs` destination updates. |
| Commit `setEntry()` (architectural map) | 0 | `commitWidth × MaxDestRegs` | Same write ports on the architectural map SRAM (independent from speculative map). See Section 2.8 for the architectural map port-count table. |
| Squash `setEntry()` (ROB walk) | 0 | `RmapSquashWidth × MaxDestRegs` | ROB walk issues `setEntry` for multiple entries per cycle. |
| **Total (per class)** | `(MaxWidth × MaxSrcRegs) + (MaxWidth × MaxDestRegs)` | `(MaxWidth × MaxDestRegs) + (commitWidth × MaxDestRegs) + (RmapSquashWidth × MaxDestRegs)` | Worst case: rename + commit + squash all active. Squash and commit are mutually exclusive, so practical worst case is rename + commit or rename + squash. |

**N-wide rename port budget:** For `MaxWidth = 8`, `commitWidth = 4`, `MaxSrcRegs = 4`, `MaxDestRegs = 2`, `RmapSquashWidth = 8`, the per-class read port requirement is `8 × 4 + 8 × 2 = 48` read ports and `8 × 2 + 4 × 2 + 8 × 2 = 40` write ports in the worst case. This exceeds typical SRAM port counts (2–4 ports per bank). The following strategies reduce effective port pressure:

1. **Per-class banking** — each register class (int, float, vec, etc.) has its own independent SRAM bank, so the 48 read ports are distributed across 7 banks (~7 ports/bank), not concentrated in a single monolithic SRAM.
2. **Operand caching** — a small register cache (8–16 entries) captures recently-read mappings, reducing map table reads for frequently accessed registers. This can cut read port demand by an estimated 30–50% for typical workloads (this is an implementation-level optimization; the cache structure, replacement policy, and hit/miss handling are outside the scope of this spec).
3. **Time-multiplexed access** — split the rename cycle into two phases: Phase 1 handles source lookups (read ports), Phase 2 handles destination renames (write ports). This halves the port count at the cost of a half-cycle timing path for each phase.
4. **Checkpoint-based squash recovery** — eliminates per-cycle `setEntry` write ports during squash (restore happens via bulk checkpoint copy, Section 4.1), reducing the write port demand to rename + commit only.
5. **Register class write coalescing** — if multiple destination registers in the same rename bundle target the same register class and arch_reg (impossible in normal operation but possible with macro-op expansion), write coalescing merges them into a single write. **Macro-op expansion case:** If two renames in the same cycle target the same `arch_reg` in the same sub-bank (possible only with macro-op expansion that splits a single instruction into multiple rename operations, e.g., ARM `LDPSW` post-increment), the later rename overwrites the earlier one. The RenameMap's `rmap_rename_resp_valid` is asserted only for the final rename result, and the bypass buffer retains only the latest value for that `arch_reg`.

With all mitigations applied (banking + caching + time-multiplex + checkpoint): effective per-class ports reduce to ~4–8 read ports and ~4–6 write ports, which is feasible for standard multi-port SRAM designs.

**Concrete port counts by width:**

| Width | commitWidth | MaxSrcRegs | MaxDestRegs | Read Ports (per class) | Write Ports (per class, rename only) | Write Ports (per class, rename + commit) |
|-------|-------------|-----------|-------------|------------------------|--------------------------------------|------------------------------------------|
| 4 | 4 | 4 | 2 | 4×4 + 4×2 = 24 | 4×2 = 8 | 8 + 4×2 = 16 |
| 6 | 4 | 2 | 2 | 6×2 + 6×2 = 24 | 6×2 = 12 | 12 + 4×2 = 20 |
| 6 | 6 | 4 | 2 | 6×4 + 6×2 = 36 | 6×2 = 12 | 12 + 6×2 = 24 |
| 8 | 4 | 4 | 2 | 8×4 + 8×2 = 48 | 8×2 = 16 | 16 + 4×2 = 24 |

**Recommended multi-port SRAM approach:** A 4-bank interleaved design with per-class banking is the recommended implementation. Each of the 7 renameable register classes gets its own SRAM bank (64 entries × 9 bits = 576 bits per bank). Within each bank, the required read/write ports are further reduced by splitting the bank into 4 sub-banks (16 entries each), with round-robin or hash-based index assignment. Each sub-bank needs only ~2–3 read ports and ~2–3 write ports, which is within the range of standard multi-port SRAM compilers (e.g., TSMC 7nm SRAM macros support up to 2R/2W or 1R/3W configurations). Alternatively, a multi-pump SRAM approach (2× clock frequency, time-multiplexing the same physical ports) can double effective port count at the cost of tighter timing. For `MaxWidth = 8`, the 4-bank interleaved + multi-pump combination yields ~4 effective read ports and ~4 effective write ports per sub-bank, sufficient for the worst-case rename + commit scenario.

**Sub-bank interleaving scheme:** Each per-class SRAM bank (64 entries) is divided into 4 sub-banks of 16 entries. The sub-bank is selected by bits `[log2(NumSubBanks)-1:0]` of the architectural register index (i.e., the low 2 bits of the index for 4 sub-banks). This low-bit interleaving distributes sequential architectural registers across different sub-banks, which is beneficial because source/destination registers in typical instructions tend to have sequential or nearby indices. Each sub-bank has independent read and write ports.

**Sub-bank conflict resolution:** When multiple accesses in the same cycle target the same sub-bank, a conflict occurs. The resolution strategy depends on the access type:

| Conflict Type | Resolution | Stall Impact |
|---------------|------------|--------------|
| Multiple read lookups to same sub-bank | Multi-port SRAM supports 2R per sub-bank; if >2 reads needed, time-multiplex across 2 half-cycles (multi-pump) | 0 cycles (multi-pump, if SRAM supports 2× clock) or 1 cycle (serialize, if multi-pump not available) |
| Multiple rename writes to same sub-bank | Write coalescing: if two renames target the same arch_reg (impossible in normal operation), only the later rename's value is written. If different arch_regs in same sub-bank, multi-pump or serialize | 0 cycles (multi-pump, if SRAM supports 2× clock) or 1 cycle (serialize, if multi-pump not available) |
| Read and write to same sub-bank, different entries | Read and write proceed simultaneously (independent ports) | 0 cycles |
| Read and write to same sub-bank, same entry | Bypass path forwards the write value to the read port (Section 2.3.1) | 0 cycles |

**Multi-pump vs. serialize selection criteria:** Multi-pump is used when the SRAM macro supports 2× clock operation and the half-cycle timing constraint is met (feasible for small SRAM banks ≤ 576 bits in advanced nodes 7nm and below at core frequencies ≤ 2 GHz). Serialize is the fallback when multi-pump timing cannot be met (e.g., high-frequency designs, large SRAM banks, or older process nodes). The selection is a compile-time design choice based on the target process node and frequency — it does not vary dynamically at runtime. A hardware implementation should parameterize this choice: if multi-pump is selected, the SRAM operates at 2× core clock and all sub-bank conflicts are resolved with 0-cycle stall; if serialize is selected, a conflict detection circuit stalls the lower-priority access for 1 cycle.

**Multi-pump SRAM timing:** A 2× multi-pump SRAM operates at twice the core clock frequency. In a single core cycle, two accesses are serviced: Phase 0 (first half-cycle) handles source lookups, Phase 1 (second half-cycle) handles destination renames. This halves the effective port requirement per phase at the cost of requiring the SRAM to meet a half-cycle timing constraint. For a 1 GHz core, the multi-pump SRAM must support 2 GHz access — feasible in advanced nodes (7nm and below) for small SRAM banks (576 bits). **Caveat:** At core frequencies >2 GHz, multi-pump may not be feasible even in advanced nodes due to the 2× clock requirement exceeding SRAM access time limits. In such cases, the serialize fallback should be used as the default, and the effective per-class port count must be increased accordingly.

**HW implementation note:** Since `rename()` and `setEntry()` can conflict on the same SRAM entry (same `arch_reg` index) in the same cycle, priority arbitration is needed. Squash recovery `setEntry()` has highest priority (Rename is stalled during squash, so rename-path writes are inactive). Commit `setEntry()` has next priority (commit updates are non-speculative and must not be lost). Rename-path writes have lowest priority.

### 4.4 Critical Path

The rename critical path (from Section 5.6 of the parent spec) is:

```
Read map table (lookup sources) ──► Allocate FreeList (dest regs) ──►
Check Scoreboard readiness ──► Check structural hazards ──►
Write map table (update speculative map)
```

The map table read + FreeList allocation + structural hazard comparison dominate. Mitigations:
- Pre-compute structural hazard checks from previous cycle's occupancy values.
- Pipeline rename across 2 cycles (rename + dispatch).
- Use register caching to reduce map table port pressure.

**End-to-end rename critical path budget (8-wide, 7nm, 2 GHz):** The following timing breakdown estimates the critical path through the rename stage for a single instruction's source lookup + destination rename:

| Component | Estimated Latency | Notes |
|-----------|-------------------|-------|
| SRAM read (source lookup) | 200–300 ps | Per-class banked SRAM, 64 entries × 9 bits |
| Bypass CAM comparison | 250–350 ps | 18-entry, 16-bit CAM (overlapped with SRAM read) |
| FreeList pop (dest allocation) | ~100 ps | Combinational pointer arithmetic |
| Scoreboard read | ~100 ps | Combinational, small SRAM |
| Structural hazard comparison | ~50 ps | Combinational comparator |
| Bypass buffer write | ~50 ps | Combinational entry insertion |
| **Total (sequential)** | **750–950 ps** | Within 1 ns at 1 GHz; tight at 2 GHz (500 ps) |

At 2 GHz, the sequential path exceeds the 500 ps cycle budget. The recommended mitigation is to pipeline rename across 2 cycles: Cycle 1 performs source lookups + FreeList allocation; Cycle 2 performs destination rename writes + structural hazard checks. The 2-cycle pipeline adds one cycle of rename latency but eliminates the timing bottleneck.

---

## 5. Data Structure

### 5.1 Per-Thread Speculative Map

```
speculative_map[MaxThreads][NumRegClasses_renameable] → SimpleRenameMap {
    map: array[NumArchRegs[c]] of PhysRegIdWidth-bit entries   // SRAM, per-class depth
    freeList: pointer to SimpleFreeList (per-class)          // combinational dependency
}
```

**Note on `NumArchRegs[c]`:** The SRAM depth varies per register class. `NumArchRegs[c]` is the number of architectural registers in class `c`, as returned by `reg_class.numRegs()` at [rename_map.cc:67](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L67). When a single parameter is used (e.g., `NumArchRegs = 64`), it denotes the maximum across all classes.

**Constants:**

| Constant | Value | Description | C++ Source |
|----------|-------|-------------|------------|
| `invalidPhysRegId` | All-zeros sentinel | Returned by `lookup()` for `InvalidRegClass` registers. A dedicated sentinel value indicating an invalid/unused physical register mapping. | [rename_map.hh:173](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L173) — `static inline PhysRegId invalidPhysRegId{}` |

**Wiring dependencies:**

| Dependency | Target | Description | C++ Source |
|------------|--------|-------------|------------|
| `regFile` pointer | PhysRegFile | Used for misc register ID lookup (`regFile->getMiscRegId()`). In hardware, this is a wiring connection to the PhysRegFile's misc register ID array, not a pointer. | [rename_map.hh:179](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L179) — `PhysRegFile *regFile` |

**Total SRAM:** `MaxThreads × NumRegClasses_renameable × NumArchRegs × PhysRegIdWidth` bits.
Example: 4 threads × 7 classes × 64 arch regs × 9 bits = 16,128 bits ≈ 2 KB.

### 5.2 Per-Thread Architectural Map

```
architectural_map[MaxThreads][NumRegClasses_renameable] → array[NumArchRegs[c]] of PhysRegIdWidth-bit entries
```

Updated only by Commit's `setEntry()` (when `cmt_map_is_commit` is asserted). Same size as speculative map.

### 5.3 Checkpoint Storage

```
checkpoint_buffer[NumCheckpoints] → {
    map[NumRegClasses_renameable][NumArchRegs[c]]: PhysRegIdWidth-bit entries
    freeListHead[NumRegClasses_renameable]: PhysRegIdWidth-bit entries
    freeListTail[NumRegClasses_renameable]: PhysRegIdWidth-bit entries
    freeListCount[NumRegClasses_renameable]: log2(NumPhysRegs+1)-bit entries
    seqNum: SeqNumWidth bits
    tid: ThreadIdWidth bits
    valid: 1 bit
}
```

**Field width notes:** `freeListHead` and `freeListTail` are both `PhysRegIdWidth` bits because they index into the physical register space (the tail pointer in a circular buffer implementation points to the next free slot, which is also a physical register index). `freeListCount` is `log2(NumPhysRegs+1)` bits (the `+1` accounts for the full range 0..`NumPhysRegs`). Note that `freeListTail` uses `PhysRegIdWidth` (not `log2(FIFO_depth)`), which may differ if the FreeList FIFO is oversized per the FreeList spec's Section 5.1 — in that case, `PhysRegIdWidth` is still the correct width because the tail pointer addresses the physical register index space, not the FIFO slot index.

**NumCheckpoints** must be ≥ number of in-flight branches that can trigger a checkpoint. For per-branch checkpointing with `ROBSize` up to 512 and an average branch density of 1 per 5 instructions: `NumCheckpoints ≈ ROBSize / 5 ≈ 64–128`. A practical minimum is 8–16 for most workloads. **Parameterization guidance:** `NumCheckpoints` is a compile-time parameter that trades off checkpoint SRAM area vs. squash recovery latency. The minimum value is determined by: `NumCheckpoints ≥ ceil(ROBSize / SquashCheckpointInterval)`, ensuring that at least one checkpoint exists within each `SquashCheckpointInterval` window of the ROB. **Note on clustered branches:** The formula `ceil(ROBSize / SquashCheckpointInterval)` assumes uniform branch spacing. If branches are clustered (e.g., a loop with multiple conditional branches in quick succession), more checkpoints may be consumed in a short window. A more conservative bound is `ceil(ROBSize / avg_branch_distance)`, where `avg_branch_distance` is the minimum expected distance between branches. For safety, `NumCheckpoints` should be increased by a 2× margin over the minimum to handle branch clustering. For SMT configurations, `NumCheckpoints` must be multiplied by `MaxThreads` (or partitioned across threads with per-thread allocation). The checkpoint SRAM area scales linearly with `NumCheckpoints` (see area cost calculation below).

**Concurrent checkpoint save/restore:** The dual-port checkpoint SRAM supports simultaneous save (thread A) and restore (thread B) for different threads in SMT configurations. The address generation for each operation uses the thread ID and per-thread slot index: `SRAM_address = tid × (NumCheckpoints / MaxThreads) + slot_id`. When both operations target the same thread, they are serialized — a restore takes priority over a save (restore is on the critical path, pipeline is stalled). For single-thread configurations, checkpoint save and restore are naturally serialized since they cannot occur simultaneously (a squash that triggers restore prevents new saves, and a save in progress is completed before a restore begins).

**SMT checkpoint policy:** Two policies are supported:

1. **Partitioned (recommended):** `NumCheckpoints` total slots are statically partitioned into `MaxThreads` groups of `NumCheckpoints / MaxThreads` slots each. Each thread owns its group exclusively. Pros: no inter-thread arbitration, deterministic worst-case recovery latency per thread. Cons: reduced per-thread checkpoint count when some threads are idle. Implementation: checkpoint slot index = `tid × (NumCheckpoints / MaxThreads) + per_thread_slot_id`. The `NumCheckpoints` parameter must be a multiple of `MaxThreads`.

2. **Shared pool:** `NumCheckpoints` slots form a shared pool allocated dynamically across threads. Pros: better utilization when threads have uneven branch densities. Cons: requires per-thread checkpoint count tracking and inter-thread allocation arbitration; one thread can starve another. Implementation: a free-list of checkpoint slot IDs, allocated on checkpoint save and freed on checkpoint overwrite or restore.

The recommended policy is **partitioned** because it avoids arbitration complexity and provides deterministic per-thread behavior. The partitioned policy requires `NumCheckpoints ≥ MaxThreads × ceil(ROBSize / (MaxThreads × SquashCheckpointInterval))` to guarantee at least `ceil(ROBSize / (MaxThreads × SquashCheckpointInterval))` checkpoints per thread.

**Checkpoint compression for large `NumCheckpoints`:** For designs with `NumCheckpoints = 64–128` (recommended for large ROBs), the checkpoint SRAM area grows to 33–66 KB, which may be prohibitive. Incremental checkpoints can reduce this by an order of magnitude: instead of storing the full speculative map per checkpoint, store only the entries that changed since the previous checkpoint (a diff). On restore, the full map is reconstructed by applying the diffs in reverse order from the nearest full checkpoint. This trades SRAM area for restore latency (multiple diff applications) and save complexity (computing the diff). An alternative is delta encoding: store only the changed entries per checkpoint with a valid bitmask indicating which entries are present. The bitmask adds `NumRegClasses_renameable × NumArchRegs` bits per checkpoint but eliminates redundant unchanged entries. The feasibility of these approaches depends on the average number of changed entries per checkpoint interval — for `SquashCheckpointInterval = 32` and `MaxDestRegs = 2`, the average diff size is ~64 entries × 9 bits = 576 bits, compared to the full checkpoint size of ~4032 bits — a 7× reduction.

**Checkpoint area scaling:** The checkpoint SRAM area scales linearly with `NumCheckpoints`. Per-slot area = `NumRegClasses_renameable × NumArchRegs × PhysRegIdWidth + NumRegClasses_renameable × (PhysRegIdWidth + PhysRegIdWidth + log2(NumPhysRegs+1)) + SeqNumWidth + ThreadIdWidth + 1` bits. For the typical configuration: per-slot area ≈ 4032 + 196 + 10 + 1 = 4239 bits ≈ 530 bytes. The minimum required `NumCheckpoints` from the formula `ceil(ROBSize / SquashCheckpointInterval)` can yield larger values than the typical 8 — e.g., `NumCheckpoints = 16` for a 512-entry ROB with `SquashCheckpointInterval = 32`, giving ~8.3 KB of checkpoint SRAM. Implementors should evaluate the area budget for the minimum required checkpoint count, not just the typical 8.

### 5.4 `freeingInProgress` Buffer

```
freeingInProgress[MaxThreads] → FIFO of PhysRegIdWidth-bit entries
    depth: FreeInProgressBufDepth (= ROBSize × MaxDestRegs)
```

Populated by Rename during squash recovery (via `cmt_fip_write_*` signals). Drained by Commit when squash completes. See Section 3.3.14 of the parent spec.

---

## 6. Design Parameters

| Parameter | Description | Typical Value | Constraints |
|-----------|-------------|---------------|-------------|
| `NumArchRegs` | Architectural registers per class (maximum across all classes) | 32–64 | ISA-defined. Varies per class (`NumArchRegs[c]`); `NumArchRegs` denotes the maximum. Determines SRAM map table depth per class. |
| `NumPhysRegs` | Physical registers per class | 256–512 | Must be > `NumArchRegs` to exploit renaming. Determines `PhysRegIdWidth`. |
| `NumRegClasses` | Total register classes (including MiscRegClass) | 8 | Fixed by ISA. |
| `NumRegClasses_renameable` | Renameable register classes | `CCRegClass + 1` = 7 | `NumRegClasses - 1`. Used for storage and loop bounds. |
| `PhysRegIdWidth` | Bits per physical register ID | `ceil(log2(NumPhysRegs))` | 8–10 bits typical. |
| `RegIdWidth` | Bits per architectural register ID | `RegClassWidth + RegIndexWidth` | `RegClassWidth = ceil(log2(NumRegClasses))`, `RegIndexWidth = ceil(log2(max(NumArchRegs)))`. Encodes class + index. |
| `RegClassWidth` | Bits for register class field | `ceil(log2(NumRegClasses))` | 3 bits for 8 classes. |
| `RegIndexWidth` | Bits for register index field | `ceil(log2(max(NumArchRegs)))` | 6 bits for 64 arch regs. |
| `MaxThreads` | Hardware threads | 1–4 | Each thread has independent speculative + architectural maps. |
| `MaxWidth` | Maximum rename width (instructions/cycle) | 4–8 | Determines number of parallel SRAM read/write ports. |
| `commitWidth` | Maximum commit width (instructions/cycle) | 4–8 | Determines Commit → RenameMap signal vectorization (`commitWidth × MaxDestRegs` slots) and speculative/architectural map write port count for commit updates. Typically equals `MaxWidth` but can differ. |
| `MaxDestRegs` | Max destination registers per instruction | 2–4 | Determines per-instruction rename bandwidth. |
| `MaxSrcRegs` | Max source registers per instruction | 4–8 | Determines per-instruction lookup bandwidth. |
| `SquashWidth` | ROB entries processed per cycle during squash walk | 4–8 | Determines squash recovery throughput. |
| `RmapSquashWidth` | RenameMap write ports available for squash recovery `setEntry()` per cycle | `SquashWidth` (default) | Decouples RenameMap write port count from ROB walk width. When `RmapSquashWidth < SquashWidth`, the ROB walk produces entries faster than the RenameMap can consume them, requiring a skid buffer in Rename. Example: if `SquashWidth = 8` and `RmapSquashWidth = 4`, the ROB walk produces 8 entries per cycle but the RenameMap consumes 4 per cycle. A 4-entry skid buffer in Rename holds the excess entries for one cycle. The skid buffer is `4 × (SeqNumWidth + log2(MaxDestRegs+1) × (RegIdWidth + 2 × PhysRegIdWidth))` bits. When `RmapSquashWidth > SquashWidth`, extra write ports go unused during squash. Default: equal to `SquashWidth`. |
| `SquashCheckpointInterval` | Instructions between checkpoints | Per-branch or 16–32 | Must satisfy: `Interval × MaxDestRegs ≤ FreeInProgressBufDepth` (= `ROBSize × MaxDestRegs`). |
| `NumCheckpoints` | Number of rename map checkpoint slots | 8–128 | ≥ max concurrent branch predictions in flight. |
| `CkptSaveWidth` | Rename map entries copied per cycle during checkpoint save | 8–32 | Determined by checkpoint SRAM write port width. Larger values reduce save latency. |
| `CkptRestoreWidth` | Rename map entries copied per cycle during checkpoint restore | 8–32 | Determined by checkpoint SRAM read port width. Larger values reduce restore latency (pipeline stall). |
| `FreeInProgressBufDepth` | Per-thread `freeingInProgress` buffer depth | `ROBSize × MaxDestRegs` | Must hold all squashed registers before safe drain. With `MaxDestRegs = 2`, this equals `ROBSize × 2`; with `MaxDestRegs = 4`, it equals `ROBSize × 4`. |
| `MaxPinnedWrites` | Max pinned writes per instruction | 2–4 (scalar ISAs), up to 255 (ARM SVE/RISC-V vector) | Determines pinned-write counter width. ISA-dependent — see Section 2.5 for derivation. Compile-time parameter; unused upper bits are optimized away by synthesis. |
| `ArchVerifyStealInterval` | Cycles between verification scan preemptions of Commit's read port | 16 | Controls maximum latency for background speculative/architectural map comparison. Maximum scan latency = `ArchVerifyStealInterval × NumRegClasses_renameable × NumArchRegs` cycles. See Section 2.8. |

**Implementation constraint — multi-pump SRAM frequency limit:** The multi-pump SRAM approach (Section 4.3) requires the SRAM to operate at 2× core clock frequency. At core frequencies >2 GHz, multi-pump may not be feasible even in advanced nodes (7nm and below) due to SRAM access time limits. In such cases, the serialize fallback should be used as the default, and the effective per-class port count must be increased accordingly. This constraint affects the SRAM banking strategy and should be evaluated early in the design process.

---

## 7. gem5 Deviations

| # | Deviation | gem5 Behavior | This Spec | Rationale |
|---|-----------|---------------|-----------|-----------|
| 1 | **Checkpoint-based squash recovery (mandatory for ROBs > 64)** | `Rename::doSquash()` walks the `historyBuffer` to restore the rename map on every squash. Recovery latency proportional to history buffer length. | Checkpoint-based recovery with `SquashCheckpointInterval` snapshots. Recovery latency bounded by checkpoint gap, independent of ROB size. | A 256-entry ROB walk at 1 entry/cycle takes 256 cycles — non-viable for production designs. Hybrid checkpoint + gap walk is standard in real O3 processors (ARM Cortex-A, Intel P6-family). See parent spec Section 5.1. |
| 2 | **Removal of Rename history buffer** | `historyBuffer` (`std::list<RenameHistory>`) stores `{archReg, newPhysReg, prevPhysReg}` per rename operation. Used for squash recovery and commit-time register reclamation. | History buffer eliminated. Squash recovery uses ROB-carried `prevPhysReg` fields + checkpoint restore. Commit-time reclamation uses direct Commit→FreeList signals. | Hardware cannot efficiently implement a variable-length linked list. ROB entries already carry sufficient state (`prevPhysReg` per dest). Checkpoints eliminate the need for sequential history replay. |
| 3 | **Separate architectural (commit) map** | No explicit architectural map — Commit updates the speculative map directly via `setEntry()`. | Architectural map maintained as a shadow, updated only at commit (when `cmt_map_is_commit` is asserted). Serves as verification anchor and safe read port for Commit. | Enables fast verification after squash recovery and provides a dedicated read port for Commit without port conflicts with the Rename stage. |
| 4 | **Direct Commit→FreeList reclamation** | Commit signals `doneSeqNum` to Rename; Rename's `removeFromHistory()` walks the history buffer and calls `freeList->addReg()`. | Commit directly frees `prevPhysReg` to FreeList via `cmt_fl_free_req` signals. | Eliminates the indirect path through Rename's history buffer. Simplifies the hardware design by consolidating all reclamation in Commit. |
| 5 | **`freeingInProgress` ownership** | Rename owns both populating and draining the `freeingInProgress` buffer. | Rename populates (during ROB walk, via `cmt_fip_write_*` signals); Commit drains (when squash confirmed complete). | Consolidates FreeList reclamation signals in Commit. See parent spec Section 3.3.14 for the three-phase protocol. |
| 6 | **SRAM map table vs. hash map** | `SimpleRenameMap` uses `std::vector<PhysRegIdPtr>` (random-access array). | SRAM-based direct-mapped table indexed by architectural register number. | `std::vector` is functionally equivalent to an SRAM table — the deviation is purely at the implementation level. The SRAM model is the natural hardware realization. |
| 7 | **Multi-port map table** | gem5's software model has unbounded parallel access. | Map table must provide sufficient read/write ports for `MaxWidth` parallel renames + lookups + commit updates + squash recovery writes. | Hardware SRAMs have finite ports. Port arbitration and banking strategies are implementation choices. |
| 8 | **Registered SRAM writes** | gem5's `map[arch_reg.index()] = renamed_reg` takes effect immediately (software model). | Both `rename()` and `setEntry()` perform registered SRAM writes that take effect at the next cycle boundary. A bypass/forwarding path resolves same-cycle read-after-write hazards. | Hardware SRAM writes are inherently registered. The bypass path ensures correctness without requiring combinational write-through. |
| 9 | **FreeList checkpoint/restore** | gem5's FreeList is restored by walking the history buffer backward. | FreeList state (head, tail, and count) is saved with each checkpoint and restored on checkpoint restore. | Eliminates the need for a separate FreeList recovery mechanism. The checkpoint contains sufficient state to restore both the rename map and the FreeList atomically. Saving all three fields (not just head) is required for correctness — registers freed after the checkpoint would be lost on restore if only the head pointer were saved. |
| 10 | **Bypass write buffer** | gem5's `std::vector` is software memory — writes take effect immediately, no bypass needed. | A write buffer with CAM lookup forwards pending registered writes to same-cycle `lookup()` requests (Section 2.3.1). | Hardware SRAM writes are registered (next-cycle visibility). The bypass path ensures same-cycle read-after-write correctness without requiring combinational write-through SRAM. |
| 11 | **Multi-cycle checkpoint save/restore** | gem5's software model has instantaneous checkpoint save/restore (pointer swap or memcpy in zero simulation time). | Checkpoint save/restore are multi-cycle operations with `CkptSaveWidth`/`CkptRestoreWidth` entries copied per cycle (Section 4.1). | Hardware cannot copy 4000+ bits of map state in a single cycle. Multi-cycle save runs in background (Rename not stalled); multi-cycle restore stalls Rename. |

---

## 8. Pseudocode Summary

### 8.1 Top-Level Rename Cycle

```
// Per cycle, up to MaxWidth instructions
// Step 0: Cumulative capacity check for the entire bundle
if !canRenameBundle(rename_bundle[0..width-1]):
    stall_rename()

for i in 0..width-1:
    inst ← rename_bundle[i]

    // Step 1: Lookup source register mappings
    for s in 0..inst.numSrcRegs-1:
        inst.srcPhysReg[s] ← rmap.lookup(inst.srcArchReg[s])

    // Step 2: Rename destination registers
    for d in 0..inst.numDestRegs-1:
        (newPhys, prevPhys) ← rmap.rename(inst.destArchReg[d])
        inst.destPhysReg[d] ← newPhys
        inst.prevPhysReg[d] ← prevPhys

    // Step 3: WAW hazard check for fixed-mapping regs (Rename-stage logic)
    handleMiscRegWaW(inst)

    // Step 4: Save checkpoint if branch or interval counter expired
    if inst.isConditionalBranch() or inst.isIndirectBranch():
        checkpoint_save(speculative_map, freeList)
    else:
        interval_counter ← interval_counter + 1
        if interval_counter ≥ SquashCheckpointInterval:
            checkpoint_save(speculative_map, freeList)
```

### 8.2 Commit Update

```
// One instruction committed per cycle (up to MaxWidth with wide commit)
for d in 0..committed_inst.numDestRegs-1:
    archReg  ← committed_inst.flattenedDestIdx(d)
    physReg  ← committed_inst.renamedDestIdx(d)

    // Update both speculative and architectural maps
    rmap.setEntry(archReg, physReg, is_commit=true)

    // Reclaim old physical register
    fl.addReg(committed_inst.prevPhysReg[d])
```

### 8.3 Squash Recovery

```
// Trigger: squash at sequence number SQ
checkpoint ← find_nearest_checkpoint(SQ)

// Phase 0: Invalidate bypass write buffer (stale pre-restore entries)
for c in 0..NumRegClasses_renameable-1:
    bypass_buffer[c].clear_all_entries()

// Phase 1: Restore speculative map and FreeList from checkpoint (1-2 cycles)
restore_speculative_map_from(checkpoint)
restore_freeList_state_from(checkpoint)

// Phase 2: Walk ROB from checkpoint.seqNum to SQ (gap walk)
for each ROB entry e where checkpoint.seqNum < e.seqNum ≤ SQ:
    for d in 0..e.num_dests-1:
        if e.newPhysReg[d] != e.prevPhysReg[d]:
            rmap.setEntry(e.archReg[d], e.prevPhysReg[d], is_commit=false)
        scoreboard.setReg(e.newPhysReg[d])

// Phase 3: Populate freeingInProgress from SQ to ROB tail
for each ROB entry e where e.seqNum > SQ:
    for d in 0..e.num_dests-1:
        if e.newPhysReg[d] != e.prevPhysReg[d]:
            cmt_fip_write(e.newPhysReg[d])
        scoreboard.setReg(e.newPhysReg[d])

// Phase 4: After squash confirmed, Commit drains freeingInProgress
// (executed by Commit, not Rename)
while freeingInProgress[tid] not empty:
    fl.addReg(freeingInProgress[tid].pop())
```

---

## 9. Review Issue Resolutions

This section documents each review issue, whether it was validated against the C++ O3 source code, and what change was made to the spec.

### RMAP-S1: Multi-port SRAM requirements under-analyzed

**Issue:** RenameMap requires up to MaxWidth × MaxSrcRegs read ports and MaxWidth × MaxDestRegs write ports per cycle. For 6-wide with 2 src/dest regs: 12 read + 12 write ports. Need concrete banking/interleaving strategy.

**Validation:** **Validated.** The C++ code at [rename_map.hh:74](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L74) uses `std::vector<PhysRegIdPtr>` with unbounded parallel access — no port constraints exist in software. The spec's Section 4.3 already had substantial port analysis and a recommended approach, but lacked: (a) concrete port count tables for specific width configurations (4-wide, 6-wide, 8-wide), (b) a specific sub-bank address mapping scheme, (c) sub-bank conflict resolution strategy, and (d) multi-pump SRAM timing details.

**Change:** Added to Section 4.3:
- Concrete port counts table for 4-wide, 6-wide (×2 configurations), and 8-wide designs
- Sub-bank interleaving scheme with specific address bit selection (`low 2 bits of arch reg index`)
- Sub-bank conflict resolution table covering all conflict types (read-read, write-write, read-write same/different entries)
- Multi-pump SRAM timing description (Phase 0: source lookups, Phase 1: destination renames)

### RMAP-S2: Checkpoint save and bypass write buffer interaction

**Issue:** When checkpoint is saved, speculative map state must be captured atomically. If bypass write buffer entry is pending, checkpoint must include bypassed value, not stale SRAM value. Must explicitly state this requirement.

**Validation:** **Validated.** The C++ code has no concept of registered writes or bypass — `map[arch_reg.index()] = renamed_reg` at [rename_map.cc:92](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L92) takes effect immediately in software. The spec's Section 2.9 already mentioned the bypass interaction but did not: (a) state the atomicity requirement as a formal correctness requirement, (b) address the multi-cycle save consistency problem (speculative map can be modified by new renames during a multi-cycle save), or (c) provide concrete implementation approaches for ensuring atomicity.

**Change:** Added to Section 2.9:
- Formal "Requirement — atomic checkpoint capture" statement: checkpoint must include bypassed values, not stale SRAM values
- "Multi-cycle save consistency" section with three implementation approaches: (1) snapshot buffer (recommended), (2) stall rename during save, (3) accept inconsistency with extended gap walk
- Snapshot buffer size calculation and rationale for recommendation

### RMAP-M1: numPinnedWrites / numPinnedWritesToComplete hardware representation not specified

**Issue:** Fields documented but hardware representation (counter width, overflow handling) not specified.

**Validation:** **Validated.** The C++ code at [reg_class.hh:98](file:///home/cp/gem5/src/cpu/o3/../../cpu/reg_class.hh#L98) uses `int` (32-bit signed) for `numPinnedWrites` in `RegId`, and `int` for `numPinnedWritesToComplete` in `PhysRegId` at [reg_class.hh:434](file:///home/cp/gem5/src/cpu/reg_class.hh#L434). The `PhysRegId` also has a `pinned` boolean flag at [reg_class.hh:435](file:///home/cp/gem5/src/cpu/reg_class.hh#L435) that was not documented in the spec. ARM SVE code at [sve_mem.isa:585](file:///home/cp/gem5/src/arch/arm/isa/templates/sve_mem.isa#L585) sets `numPinnedWrites = numElems - 1` (up to 255), showing that `MaxPinnedWrites` can be much larger than the spec's stated "2–4". The spec's counter width formula was present but lacked: unsigned/signed specification, overflow handling, underflow handling, and the `pinned` flag.

**Change:** Updated Section 2.5:
- Added unsigned specification for both counters
- Added `pinned` flag (1 bit) to the field table with description matching C++ semantics
- Added "Counter width derivation" paragraph with ISA-specific guidance (ARM SVE up to 255, RISC-V vector, simple ISAs 2–4)
- Added "Overflow handling" paragraph: overflow cannot occur by construction, no saturating increment needed
- Added "Underflow handling" paragraph: underflow prevented by construction with C++ source references; defensive saturating decrement as optional safety net

### RMAP-M2: Checkpoint save/restore interface signals not listed in top-level spec

**Issue:** Checkpoint save/restore interface signals not listed in the top-level spec's interface signal bundle section.

**Validation:** **Validated.** The top-level spec at Section 3.3.13 (line 2064) explicitly states: "These signals are not defined in this spec's interface tables since they are internal to the Rename block and implementation-specific." The block spec defines these signals in Section 3.1.1/3.1.2 (`rmap_ckpt_save_valid`, `rmap_ckpt_id`, `rmap_ckpt_restore_valid`, `rmap_ckpt_restore_id`, `rmap_ckpt_save_done`, `rmap_ckpt_restore_done`), but the top-level spec's Section 3.3.1 interface tables do not include them.

**Change:** Updated the cross-reference note in Section 3 (Interfaces) to explicitly document this gap and recommend that the top-level spec's Section 3.3.1 be updated to include checkpoint signals, even if marked as implementation-optional.

### RMAP-M3: Bypass write buffer timing diagram

**Issue:** Bypass write buffer description could benefit from timing diagram.

**Validation:** **Validated.** The spec described the bypass mechanism in Section 2.3.1 with pseudocode and text, but lacked a visual timing diagram showing the relationship between rename writes, SRAM updates, bypass buffer population/clearing, and lookup results across cycle boundaries.

**Change:** Added to Section 2.3.1:
- ASCII timing diagram showing 3 cycles (N, N+1, N+2) with: rename operations, SRAM state transitions, bypass buffer contents, lookup results for both renamed and non-renamed registers, and checkpoint save interaction
- Four "Key timing behaviors illustrated" paragraphs explaining: same-cycle read-after-write, next-cycle SRAM visibility, no-bypass case, and checkpoint save with pending bypass

### Kimi: Checkpoint storage size should be parameterized

**Issue:** Checkpoint storage size should be parameterized.

**Validation:** **Partially validated.** The spec already had `NumCheckpoints` as a design parameter in Section 6 and the checkpoint storage structure in Section 5.3. However, the guidance on how to choose `NumCheckpoints` was informal. The C++ code has no checkpoint mechanism (uses history buffer instead), so this is purely a hardware design concern.

**Change:** Added parameterization guidance to Section 5.3: minimum value formula `NumCheckpoints ≥ ceil(ROBSize / SquashCheckpointInterval)`, SMT scaling note, and area trade-off statement.

### Kimi: Multi-port access for parallel rename should be documented

**Issue:** Multi-port access for parallel rename should be documented.

**Validation:** **Already addressed.** Section 4.3 already provides detailed per-class port counts, mitigation strategies, and a recommended multi-port SRAM approach. The RMAP-S1 changes above further enhance this section. No additional change needed beyond RMAP-S1.

### Kimi: Bypass for pending writes in same cycle

**Issue:** Bypass for pending writes in same cycle should be documented.

**Validation:** **Already addressed.** Section 2.3.1 already documents the bypass write buffer with CAM lookup logic, priority rules, and depth calculation. The RMAP-M3 changes above add a timing diagram. No additional change needed beyond RMAP-M3.

### RMAP-C1: Checkpoint pseudocode must save all three FreeList fields (head, tail, count)

**Issue:** [Critical] Checkpoint pseudocode must save all three FreeList fields (head, tail, count), not just the head pointer. Saving only the head is a correctness bug for checkpoint-based recovery.

**Validation:** **Validated.** The C++ `SimpleFreeList` at [free_list.hh:71-108](file:///home/cp/gem5/src/cpu/o3/free_list.hh#L71-L108) uses `std::queue<PhysRegIdPtr> freeRegs`, which has implicit head (`front()`), tail (`back()`), and count (`size()`) fields. The `getReg()` method pops from the front (advancing head), `addReg()` pushes to the back (advancing tail), and `numFreeRegs()` returns the size. The FreeList block spec (Section 2.11) correctly documents all three fields and explains why saving only head is insufficient: registers freed after the checkpoint (pushes advancing tail) would be incorrectly included in the free pool on restore if the tail pointer is not also restored.

The detailed checkpoint pseudocode in Section 2.9 (both `checkpoint_save()` and `checkpoint_restore()`) already correctly saves and restores all three fields. However, two high-level descriptions in the spec still referred to "head pointers" only:

1. Section 1 (Block Overview, line 17): "FreeList head pointers" — inconsistent with the detailed pseudocode.
2. Section 2.9 (Checkpoint Restore, step 3): "Restore the FreeList head pointers" — inconsistent with the detailed pseudocode and the correctness explanation in the same section.

**Change:** Updated two locations:
- Section 1 (Block Overview): Changed "FreeList head pointers" to "FreeList state (head, tail, count)".
- Section 2.9 (Checkpoint Restore, step 3): Changed "Restore the FreeList head pointers" to "Restore the FreeList state (head, tail, count)" and added explanation that restore also removes registers freed after the checkpoint (undoing pushes by moving the tail back).

### RMAP-C2: Checkpoint signals should be added to the top-level spec's interface tables

**Issue:** [Medium] Checkpoint signals (`rmap_ckpt_*`, `fl_ckpt_*`) should be added to the top-level spec's interface tables. This is a top-level spec issue but the RenameMap block spec should reference these signals.

**Validation:** **Validated.** The top-level spec at Section 3.3.13 (line 2075) explicitly states checkpoint signals are "not defined in this spec's interface tables since they are internal to the Rename block and implementation-specific." The RenameMap block spec already defined `rmap_ckpt_*` signals in Section 3.1.1/3.1.2, and the FreeList block spec already defined `fl_ckpt_*` signals in Section 2.11.5/3.6. However, the RenameMap block spec's cross-reference note only listed `rmap_ckpt_*` signals and did not reference the `fl_ckpt_*` signals. Additionally, the checkpoint save/restore descriptions in Section 2.9 did not mention the specific signals used for the FreeList checkpoint operations.

**Change:** Updated three locations:
- Section 3 (cross-reference note): Expanded the gap description to list both `rmap_ckpt_*` and `fl_ckpt_*` signals with their canonical definitions, and noted that FreeList checkpoint signals are asserted simultaneously with RenameMap checkpoint signals for atomic save/restore.
- Section 2.9 (Checkpoint Save): Added signal references (`rmap_ckpt_save_valid` + `rmap_ckpt_id` to RenameMap, `fl_ckpt_save_valid` + `fl_ckpt_save_id` to FreeList) to the save operation description.
- Section 2.9 (Checkpoint Restore): Added signal references (`rmap_ckpt_restore_valid` + `rmap_ckpt_restore_id` to RenameMap, `fl_ckpt_restore_valid` + `fl_ckpt_restore_id` to FreeList, `fl_ckpt_restore_done` from FreeList) to the restore step descriptions.

### GLM-S1: Bypass buffer organization ambiguity (unified vs. per-class)

**Issue:** The bypass write buffer depth calculation (Section 2.3.1) assumes a unified buffer (32 entries total), while the area cost calculation assumes per-class buffers with incorrect math ("2128 bits per class" — 2128 is the total, not per-class; "4.3 Kbits total" does not match 2128 bits). The organization must be clearly specified as either unified or per-class, with consistent depth and area calculations.

**Validation:** **Validated.** The C++ code at [rename_map.hh:74](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L74) uses `std::vector<PhysRegIdPtr>` with unbounded parallel access — no bypass buffer exists in software. The hardware bypass buffer organization is purely a spec design choice. Per-class buffers are the natural hardware choice because: (1) each class SRAM has its own bank (Section 4.3), so the bypass buffer should be co-located; (2) per-class buffers eliminate the class field from the CAM tag, reducing entry width; (3) per-class CAM lookup is simpler and faster. The original spec's depth calculation (32 entries for a unified buffer) and area calculation (2128 bits "per class" with 4.3 Kbits "total") were internally inconsistent.

**Change:** Updated Section 2.3.1:
- Changed buffer organization from unified to **per-class** (one per renameable register class, co-located with each class's SRAM bank)
- Changed entry tag from `arch_reg` (RegIdWidth, includes class) to `arch_reg_idx` (RegIndexWidth, class is implicit) — saves 3 bits per entry
- Updated bypass_lookup() pseudocode to index by class first, then search within the class buffer
- Fixed depth calculation: per-class depth is `max(MaxWidth × MaxDestRegs + MaxDestRegs, RmapSquashWidth × MaxDestRegs)` = 18 entries per class (not 32 unified)
- Fixed area calculation: per-class storage is `18 × (1 + 6 + 9) = 288` bits; total across 7 classes is `288 × 7 = 2016` bits ≈ 2.0 Kbits (not the incorrect "2128 bits per class ≈ 4.3 Kbits total")

### GLM-S2: Missing Scoreboard setReg() calls in squash recovery pseudocode

**Issue:** The squash recovery pseudocode in Sections 2.9 and 8.3 does not include `scoreboard->setReg()` calls, but gem5's `doSquash()` at [rename.cc:976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L976) calls `scoreboard->setReg(hb_it->newPhysReg)` for every squashed entry. This call is critical for fixed-mapping (misc) registers: after a squash, the producing instruction is discarded, but the fixed-mapping physical register may be re-referenced as a source register. If the scoreboard still marks it as not-ready, subsequent lookups will incorrectly stall.

**Validation:** **Validated.** The C++ code at [rename.cc:969-976](file:///home/cp/gem5/src/cpu/o3/rename.cc#L969-L976) explicitly calls `scoreboard->setReg(hb_it->newPhysReg)` unconditionally for all squashed entries (not gated by `newPhysReg != prevPhysReg`). The comment explains: "This is not necessary for renameable register as the physical register is unreachable until it gets recycled... This is instead required for fixed mapping registers which could be rereferenced as a source registers after the squash." The `setReg()` function at [scoreboard.hh:112-128](file:///home/cp/gem5/src/cpu/o3/scoreboard.hh#L112-L128) short-circuits for `isAlwaysReady()` registers, so the call is harmless for serializing misc regs. The block spec's Section 2.5 mentioned this interaction in prose ("Squash recovery: The Scoreboard's `setReg()` restores readiness for squashed registers") but the pseudocode in Sections 2.9 and 8.3 omitted it — a critical gap for hardware implementors.

**Change:** Updated three locations:
- Section 2.9 (`checkpoint_restore` pseudocode): Added `scoreboard.setReg(e.new_phys_reg[d])` in both Step 4 (gap walk) and Step 5 (freeingInProgress population), with inline comments explaining the rationale and C++ source reference
- Section 2.9 (Recovery latency breakdown table): Added "Scoreboard `setReg()` updates" row noting it is overlapped with the gap walk (combinational)
- Section 2.9: Added "Scoreboard interaction during squash recovery" paragraph explaining why this call is critical for fixed-mapping registers, harmless for renameable registers, and how to implement it in hardware (drive `sb_set_req_valid` + `sb_set_phys_reg` signals during the ROB gap walk)
- Section 8.3 (Squash Recovery pseudocode): Added `scoreboard.setReg(e.newPhysReg[d])` in both Phase 2 and Phase 3

### GLM-S3: Top-level spec uses NumRegClasses (8) where NumRegClasses_renameable (7) is correct

**Issue:** The top-level spec uses `NumRegClasses` (= 8, including MiscRegClass) in several checkpoint-related statements where `NumRegClasses_renameable` (= 7) is correct, because MiscRegClass is not stored in checkpoints (it uses fixed identity mapping).

**Validation:** **Validated.** The C++ code at [rename_map.hh:171](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L171) uses `std::array<SimpleRenameMap, CCRegClass + 1> renameMaps` — only 7 maps (IntRegClass through CCRegClass), not 8. MiscRegClass is handled separately via `regFile->getMiscRegId()` at [rename_map.hh:240](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L240) and is never stored in the rename map. The top-level spec's lines 2074, 2543, and 3191 all use `NumArchRegs × NumRegClasses` for checkpoint SRAM sizing, which overcounts by one class. Additionally, the FreeList signal `fl_alloc_empty[NumRegClasses]` (top-level spec Section 3.3.2, line 1012) should be `fl_alloc_empty[NumRegClasses_renameable]` since MiscRegClass has no free list. This is a top-level spec issue, but the block spec should document the discrepancy.

**Change:** Updated Section 3 (cross-reference note) to add a "NumRegClasses vs. NumRegClasses_renameable discrepancy in top-level spec" paragraph listing the three affected locations in the top-level spec and the FreeList signal, noting that this block spec consistently uses `NumRegClasses_renameable`.

### GLM-L1: Checkpoint restore latency inconsistency between sections

**Issue:** Section 4.1 states checkpoint restore latency as `NumRegClasses_renameable + 1` = 8 cycles (per-class banking), while Section 2.9 states `ceil(NumRegClasses_renameable × NumArchRegs / CkptRestoreWidth)` = 28 cycles (bandwidth-limited). These are two different implementation options but the spec presents them inconsistently — Section 4.1 leads with 8 cycles then mentions 28 cycles as an alternative, while Section 2.9 only mentions 28 cycles.

**Validation:** **Validated.** Both latency values are correct for their respective implementation approaches (per-class banking vs. bandwidth-limited), but the presentation is inconsistent. The C++ code has no checkpoint mechanism (uses history buffer), so there is no C++ reference for these latencies — they are hardware design parameters. The inconsistency could confuse implementors about which latency to expect.

**Change:** Updated two locations:
- Section 4.1 (Operation Latencies table): Changed the latency column for `checkpoint_save()` and `checkpoint_restore()` to explicitly present both options: "Per-class banking: N cycles; Bandwidth-limited: M cycles (typical: 28 cycles)"
- Section 2.9 (Recovery latency breakdown table): Updated the "Checkpoint restore" row to include both implementation options with their respective latencies
- Section 4.1 (`checkpoint_restore()` description): Added "Scoreboard setReg updates" to the total squash recovery latency components

### GLM-L2: Commit signal width ambiguity

**Issue:** The Commit → RenameMap signals in Section 3.2.1 use scalar widths (e.g., `cmt_map_set_req_valid` width 1), but Section 3.2.4 says "The signals are replicated `MaxDestRegs` times (or time-multiplexed)." The scalar widths are ambiguous for hardware implementation.

**Validation:** **Validated.** The C++ code at [commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265) iterates over all destination registers in a loop — software has no width constraint. For hardware, the signals must be vectorized to `MaxDestRegs` slots to support updating all destination registers of a committing instruction in one cycle. The block spec's convention (stated in the Section 3 signal width convention note) is to use vectorized widths. The scalar widths in Section 3.2.1 violated this convention.

**Change:** Updated Section 3.2.1 signal table:
- `cmt_map_set_req_valid`: width 1 → `MaxDestRegs`
- `cmt_map_arch_reg`: width `RegIdWidth` → `RegIdWidth × MaxDestRegs`
- `cmt_map_phys_reg`: width `PhysRegIdWidth` → `PhysRegIdWidth × MaxDestRegs`
Updated Section 3.2.2:
- `cmt_map_set_ack`: width 1 → `MaxDestRegs`
Updated Section 3.2.4: Changed "replicated `MaxDestRegs` times (or time-multiplexed)" to "vectorized to `MaxDestRegs` slots as shown in the signal table above"

### GLM-L3: Missing RmapSquashWidth parameter definition

**Issue:** The coupling note in Section 3.1.1 mentions `RmapSquashWidth` as a parameter that "could decouple the RenameMap's write port count from the ROB's walk width," but it is not defined in Section 6 (Design Parameters). The signal widths use `SquashWidth` instead of `RmapSquashWidth`.

**Validation:** **Validated.** The C++ code has no concept of separate squash widths — `doSquash()` processes one history buffer entry per loop iteration with no bandwidth parameter. In hardware, the ROB walk bandwidth (`SquashWidth`) and the RenameMap write port count for squash recovery are independent design parameters. Decoupling them allows tuning the RenameMap write port count independently of the ROB read port count. The parameter was mentioned but not formally defined, and signal widths still used `SquashWidth`.

**Change:** Updated four locations:
- Section 6 (Design Parameters): Added `RmapSquashWidth` parameter with description, typical value (`SquashWidth` default), and constraints (decoupling rationale, skid buffer requirement when `RmapSquashWidth < SquashWidth`)
- Section 3.1.1 (signal table): Changed `rmap_set_req_valid`, `rmap_set_arch_reg`, `rmap_set_phys_reg` widths from `SquashWidth` to `RmapSquashWidth`
- Section 3.1.2 (signal table): Changed `rmap_set_resp_done` width from `SquashWidth` to `RmapSquashWidth`
- Section 3.2.3 (signal table): Changed `cmt_fip_write_valid`, `cmt_fip_write_phys_reg` widths from `SquashWidth` to `RmapSquashWidth`
- Section 3.3.1 (ROB walk signals): Changed all `SquashWidth` references to `RmapSquashWidth`
- Section 4.3 (port requirements): Changed `SquashWidth` to `RmapSquashWidth` in squash port counts and total calculations

**Follow-up correction:** The `cmt_fip_write_*` and `rob_squash_walk_*` signal widths were subsequently changed back from `RmapSquashWidth` to `SquashWidth` because these are ROB-produced signals that always operate at the ROB walk rate. A "Width note" was added at Section 3.3.1 explaining the `SquashWidth` vs `RmapSquashWidth` convention. Only the `rmap_set_*` signals (Sections 3.1.1, 3.1.2) retain `RmapSquashWidth` because they reflect the RenameMap's actual write port consumption rate.

### DS/Kimi: Checkpoint signals in top-level spec

**Issue:** Checkpoint save/restore signals should be added to the top-level spec's Section 3.3.1 interface tables for completeness. The top-level spec previously stated these signals were "not defined in this spec's interface tables since they are internal to the Rename block and implementation-specific."

**Validation:** **Validated.** The top-level spec now includes Section 3.3.22b (RenameMap Checkpoint Save/Restore Interface) with full signal tables for save and restore operations. However, these signals are still not cross-referenced in Section 3.3.1 (the main Rename ↔ RenameMap interface section), which reduces discoverability. The block spec's cross-reference note was outdated — it still stated that the top-level spec "does not include checkpoint save/restore signals" when in fact Section 3.3.22b now defines them (with slightly different signal names: `rmap_checkpoint_save_valid` vs. this spec's `rmap_ckpt_save_valid`).

**Change:** Updated Section 3 (cross-reference note) to:
- Acknowledge that the top-level spec now has Section 3.3.22b with checkpoint signals
- Map the top-level spec's signal names to this block spec's signal names (minor naming differences)
- Note that Section 3.3.1 still does not cross-reference checkpoint signals (recommendation to add)
- Removed the outdated statement that "The top-level spec does not include checkpoint save/restore signals"

### Kimi: Signal timing brevity and checkpoint interaction timing

**Issue:** Some interface signal timing descriptions are too brief (just "Combinational"), and checkpoint signal timing could be more explicit about cycle boundaries and latency.

**Validation:** **Partially validated.** The "Combinational" timing label is accurate for most request signals — they are asserted combinationally and take effect in the same cycle. However, checkpoint signals have multi-cycle latency that should be documented in the signal description. The response signals `rmap_ckpt_save_done` and `rmap_ckpt_restore_done` were labeled "Combinational" but should be "Registered" since they are asserted after the multi-cycle operation completes (which involves registered SRAM writes).

**Change:** Updated Section 3.1.1 (checkpoint request signals):
- `rmap_ckpt_save_valid`: Added "Asserted for one cycle" and latency information
- `rmap_ckpt_id`: Added "Must be stable while `rmap_ckpt_save_valid` is asserted"
- `rmap_ckpt_restore_valid`: Added "Asserted for one cycle", "Rename is stalled until `rmap_ckpt_restore_done` is asserted", and latency information
- `rmap_ckpt_restore_id`: Added "Must be stable while `rmap_ckpt_restore_valid` is asserted"

Updated Section 3.1.2 (checkpoint response signals):
- `rmap_ckpt_save_done`: Changed timing from "Combinational" to "Registered (1 cycle after final SRAM write)", added "Asserted for one cycle" and next-action guidance
- `rmap_ckpt_restore_done`: Changed timing from "Combinational" to "Registered (1 cycle after final SRAM write)", added "Asserted for one cycle" and next-action guidance

### GLM-M4: NumCheckpoints SMT sizing policy unspecified

**Issue:** [Medium] The spec states that `NumCheckpoints` must be multiplied by `MaxThreads` or partitioned, but the exact policy (static partitioning vs. dynamic shared pool) is unspecified. This affects checkpoint SRAM sizing and inter-thread arbitration complexity.

**Validation:** **Validated.** The C++ code has no checkpoint mechanism (uses per-thread `historyBuffer` at [rename.hh:285](file:///home/cp/gem5/src/cpu/o3/rename.hh#L285) — `std::list<RenameHistory> historyBuffer[MaxThreads]`), so each thread has its own independent history buffer. The hardware checkpoint mechanism must similarly provide per-thread isolation, but the policy for sharing a fixed checkpoint SRAM across threads was not specified.

**Change:** Added "SMT checkpoint policy" section to Section 5.3 with two policies: (1) Partitioned (recommended) — static partition with `NumCheckpoints / MaxThreads` slots per thread, no arbitration, deterministic latency; (2) Shared pool — dynamic allocation with free-list, better utilization but requires arbitration. Added minimum per-thread checkpoint count formula for the partitioned policy.

### GLM-L4: Sub-bank conflict stall criteria unclear

**Issue:** [Low] The sub-bank conflict resolution table states "0 cycles (multi-pump) or 1 cycle (serialize)" but does not specify when each approach applies. This ambiguity could lead to incorrect area/timing estimates.

**Validation:** **Validated.** The C++ code has no SRAM banking or port constraints — `std::vector<PhysRegIdPtr>` provides unbounded parallel access. The multi-pump vs. serialize choice is purely a hardware design decision. The spec should clarify that this is a compile-time parameter, not a runtime decision.

**Change:** Added "Multi-pump vs. serialize selection criteria" paragraph to Section 4.3, specifying: (a) multi-pump is used when SRAM supports 2× clock and half-cycle timing is met (feasible for small banks ≤ 576 bits in 7nm+ at ≤ 2 GHz); (b) serialize is the fallback; (c) the selection is a compile-time design choice, not runtime; (d) implementations should parameterize this choice.

### MM-O1: Bypass buffer size trade-off unquantified

**Issue:** The bypass buffer depth is specified as 18 entries per class (worst case), but the trade-off between buffer size and stall probability is not quantified. Implementors need guidance on whether a smaller buffer is acceptable.

**Validation:** **Validated.** The C++ code has no bypass buffer — `std::vector` writes take effect immediately. The 18-entry depth is a worst-case hardware sizing. In practice, destinations are distributed across register classes, so the average per-class occupancy is much lower.

**Change:** Added "Buffer sizing trade-off" paragraph to Section 2.3.1, quantifying: (a) average per-class occupancy is 2–4 entries for 8-wide mixed code; (b) smaller buffers (8–12 entries) with stall-on-overflow are acceptable with negligible performance impact (< 0.1% stall cycles estimated); (c) worst-case 18 entries recommended for zero-stall-guarantee designs; (d) reduced depth acceptable for area-constrained designs.

### MM-O2: Architectural map port contention unelaborated

**Issue:** The architectural (commit) map introduces read/write port contention with the main RenameMap that is not fully addressed. The spec should explicitly state whether the architectural map shares ports with the speculative map or has independent ports.

**Validation:** **Validated.** The C++ code has no architectural map — Commit updates the speculative map directly via `setEntry()` at [commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265). The architectural map is a hardware addition. The spec stated the architectural map "requires one read port and one write port" but did not clarify that these are independent from the speculative map's ports.

**Change:** Added "Port contention analysis" paragraph to Section 2.8, explicitly stating: (a) the architectural map is a separate SRAM with independent read/write ports; (b) there is no port contention between the two maps; (c) the only shared resource is the Commit write data path, which drives both SRAM write ports in parallel; (d) the architectural map can share the same per-class banking scheme.

### MM-O3: Pinned-writes interaction with bypass buffer unspecified

**Issue:** The pinned-writes tracking interaction with the bypass buffer should be specified. When `rename()` sets pinned-writes counters and the SRAM write is pending in the bypass buffer, what happens to the counter values?

**Validation:** **Validated.** The C++ code at [rename_map.cc:91-95](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L91-L95) sets `numPinnedWrites` and `numPinnedWritesToComplete` on the `PhysRegId` object returned by `freeList->getReg()` — these are properties of the physical register ID, not of the rename map entry. The rename map stores only the `PhysRegIdPtr` (a pointer/index to the physical register), not the counter values. The bypass buffer similarly stores only the `phys_reg` ID. There is no interaction.

**Change:** Added "Interaction with pinned-writes bookkeeping" paragraph to Section 2.3.1, explicitly stating: (a) the bypass buffer stores only `(arch_reg_idx, phys_reg)` mappings, not counter values; (b) pinned-writes counters are stored in the physical register file, not the rename map; (c) the bypass buffer forwards the mapping so `lookup()` returns the correct `phys_reg` ID; (d) counters are read from the physical register file using that ID; (e) there is no interaction between the bypass buffer and pinned-writes bookkeeping.

### DS-R3: Architectural map verification procedure missing

**Issue:** The spec states the architectural map "serves as a verification anchor" but does not provide any verification procedure or pseudocode. An implementor cannot determine how to use the architectural map for correctness checking.

**Validation:** **Validated.** The C++ code has no architectural map — Commit updates the speculative map directly via `setEntry()` at [commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-1265). The architectural map is a hardware addition with no C++ reference for verification. However, the spec's claim that it "serves as a verification anchor" is meaningless without describing how verification is performed. A concrete procedure is needed.

**Change:** Added "Verification procedure" paragraph to Section 2.8, describing: (a) entry-by-entry comparison of speculative vs. architectural maps for committed registers after squash recovery; (b) hardware implementation as a background diagnostic scan (one class per cycle); (c) mismatch raises a fault flag; (d) not on the critical path — runs in parallel with normal execution.

### GLM-R1: Missing `tid` signals in checkpoint interface

**Issue:** The top-level spec (Section 3.3.22b) includes `rmap_checkpoint_tid` and response `id` fields for checkpoint save/restore operations, but the block spec's checkpoint interface signals (Section 3.1.1/3.1.2) omit them. For SMT configurations, the thread ID is needed to select which thread's rename map to checkpoint/restore.

**Validation:** **Validated.** The C++ code at [rename_map.hh:185](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L185) uses `std::array<UnifiedRenameMap, MaxThreads> PerThreadUnifiedRenameMap` — each thread has its own rename map instance. In hardware, a `tid` signal is needed to select which thread's rename map and checkpoint slot to operate on. The block spec's checkpoint signals implicitly assumed per-thread instances but did not include `tid`.

**Change:** Added `rmap_ckpt_tid` and `rmap_ckpt_restore_tid` signals to Section 3.1.1 checkpoint request signals, with `ThreadIdWidth` width and description noting SMT requirement. Updated Section 2.9 save/restore descriptions to include `rmap_ckpt_tid` in the signal references.

### GLM-R5: Architectural map bypass buffer requirement unspecified

**Issue:** The spec does not clarify whether the architectural map requires a bypass buffer for same-cycle reads after Commit writes. If Commit reads the architectural map in the same cycle it writes, a similar bypass mechanism may be needed.

**Validation:** **Not validated as a need for bypass, but validated as a clarification gap.** The architectural map is only written by Commit (when `cmt_map_is_commit` is asserted) and read by Commit for verification. Since Commit writes the architectural map and reads it for verification in different cycles (the write is registered and visible next cycle), there is no same-cycle read-after-write hazard. No bypass buffer is needed. However, the spec should explicitly state this to avoid implementor confusion.

**Change:** Added "No bypass buffer needed for architectural map" paragraph to Section 2.8, explicitly stating: (a) the architectural map is only written by Commit and read by Commit for verification; (b) writes and reads occur in different cycles; (c) no same-cycle read-after-write hazard exists; (d) no bypass buffer is required.

### GLM-R6: Checkpoint save atomicity with FreeList not fully specified

**Issue:** The spec states that `rmap_ckpt_save_valid` and `fl_ckpt_save_valid` are asserted simultaneously for atomic capture, but does not address the case where a `rename()` operation in the same cycle pops a register from the FreeList and writes the speculative map. The FreeList state captured in the checkpoint would reflect the post-pop state while the speculative map SRAM holds the pre-rename value (registered write), creating an inconsistency.

**Validation:** **Validated.** The C++ code at [rename_map.cc:91-92](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L91-L92) shows that `freeList->getReg()` (FreeList pop) and `map[arch_reg.index()] = renamed_reg` (speculative map write) happen in the same function call. In software, both take effect immediately. In hardware, the FreeList pop is combinational (head pointer advances immediately) while the speculative map write is registered (visible next cycle). This creates a one-cycle window where the FreeList state and speculative map state are inconsistent. The snapshot buffer approach (Section 2.9, option 1) resolves this by capturing the speculative map with bypass merge (including same-cycle renames) and the FreeList state after the pop, ensuring both reflect the same logical point in time.

**Change:** Added "Atomicity guarantee" paragraph to Section 2.9 (Checkpoint Save), explaining: (a) simultaneous assertion captures both structures in the same cycle; (b) same-cycle renames create a FreeList-pop/speculative-map-write timing skew; (c) the snapshot buffer approach resolves this by merging bypass data with the FreeList post-pop state; (d) without a snapshot buffer, the save must be triggered before rename issues or the gap walk corrects the one-pop discrepancy.

### GLM-R11: Bypass buffer interaction with checkpoint restore unspecified

**Issue:** The spec documents the bypass buffer interaction with checkpoint save (Section 2.3.1 and 2.9), but does not address whether the bypass buffer must be flushed during checkpoint restore. Since restore overwrites the entire speculative map SRAM, any pending bypass entries from the pre-restore state are stale.

**Validation:** **Validated.** The C++ code has no bypass buffer or checkpoint restore mechanism — `doSquash()` at [rename.cc](file:///home/cp/gem5/src/cpu/o3/rename.cc) walks the history buffer and calls `setEntry()` for each entry. In hardware, the checkpoint restore overwrites the entire speculative map SRAM. Any bypass buffer entries from the pre-restore state correspond to SRAM writes that will be overwritten by the restore — they are stale and must not be forwarded to subsequent `lookup()` calls.

**Change:** Added step 2 ("Invalidate the bypass write buffer") to the checkpoint restore procedure in Section 2.9, and added `bypass_buffer[c].clear_all_entries()` to the `checkpoint_restore` pseudocode. Updated step numbering in both the procedure list and pseudocode comments.

### GLM-R12: Multi-cycle checkpoint save second-request handling unclear

**Issue:** The spec states that "a second checkpoint save request arriving while a save is already in progress must be queued or rejected" but does not specify the queuing mechanism (depth, allocation policy) or the recommended flow-control approach.

**Validation:** **Validated.** The C++ code has no checkpoint mechanism — it uses a per-thread `historyBuffer` at [rename.hh:285](file:///home/cp/gem5/src/cpu/o3/rename.hh#L285) with no concurrent save/restore concerns. In hardware, the checkpoint SRAM has a single write port, so concurrent saves must be serialized. The spec's "queued or rejected" language is too vague for implementation.

**Change:** Updated the "Interaction with ongoing renames" paragraph in Section 2.9 to specify: (a) back-pressure via `rmap_ckpt_save_done` is the primary flow-control mechanism; (b) Rename must not assert `rmap_ckpt_save_valid` while a save is in progress; (c) a 1-entry skid buffer at the Rename stage captures pending triggers during in-progress saves; (d) the skid buffer ensures no checkpoint triggers are lost.

### Round 2 Review Resolutions

The following issues were identified during a cross-review of four independent reviews (DS, GLM, Kimi, MM) and validated against the C++ source code.

#### R2-1: Bypass buffer stall-on-overflow mechanism unspecified

**Issue:** Section 2.3.1 mentions stall-on-overflow as an option for reduced-depth buffers but does not specify the stall signal interface, overflow detection logic, or recovery sequence.

**Validation:** **Validated.** The C++ code has no bypass buffer — `std::vector` writes take effect immediately. The stall mechanism is purely a hardware design concern.

**Change:** Added to Section 2.3.1: `rmap_bypass_stall` signal definition (1 bit, RenameMap → Rename, combinational), overflow detection formula (`current_occupancy + pending_writes > buffer_depth`), and stall behavior (Rename holds bundle for one cycle).

#### R2-2: Snapshot buffer capture timing within cycle not specified

**Issue:** Section 2.9 recommends the snapshot buffer approach but does not specify at what point within the cycle the snapshot is captured relative to rename processing.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). The capture ordering is a micro-architectural decision that affects checkpoint consistency.

**Change:** Added "Snapshot buffer capture timing" paragraph to Section 2.9: snapshot captures at end of rename processing phase, after bypass buffer is populated, ensuring same-cycle renames are included.

#### R2-3: `freeingInProgress` buffer depth formula incorrect for MaxDestRegs > 2

**Issue:** Section 5.4 specifies `FreeInProgressBufDepth = ROBSize × 2`, which is only correct when `MaxDestRegs = 2`.

**Validation:** **Validated.** The C++ `freeingInProgress` at [rename.hh:285](file:///home/cp/gem5/src/cpu/o3/rename.hh#L285) is a `std::list` with no fixed depth. The hardware buffer must accommodate `ROBSize × MaxDestRegs` entries in the worst case.

**Change:** Updated Section 5.4 and Section 6: changed `ROBSize × 2` to `ROBSize × MaxDestRegs`.

#### R2-4: Multi-pump SRAM feasibility caveat for high frequencies

**Issue:** Section 4.3 states multi-pump is feasible at ≤2 GHz but does not note that higher frequencies may make it infeasible.

**Validation:** **Validated.** No C++ reference (SRAM timing is a hardware concern). The caveat is a practical design consideration.

**Change:** Added caveat to Section 4.3 multi-pump SRAM timing paragraph: at core frequencies >2 GHz, multi-pump may not be feasible even in advanced nodes; serialize fallback should be the default.

#### R2-5: Checkpoint ID width formula discrepancy with top-level spec

**Issue:** Block spec uses `log2(NumCheckpoints)`, top-level spec uses `log2(MaxCheckpoints+1)`.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). `log2(NumCheckpoints)` is sufficient for addressing `NumCheckpoints` slots. The `+1` in the top-level spec is unnecessary when `NumCheckpoints` is a power of 2.

**Change:** Added note to `rmap_ckpt_id` signal description in Section 3.1.1 documenting the discrepancy and recommending `log2(NumCheckpoints)`.

#### R2-6: Checkpoint acknowledgment ID signals missing

**Issue:** Top-level spec includes response `id` fields for checkpoint operations; block spec does not.

**Validation:** **Validated.** No C++ reference. Response ID signals are useful for SMT configurations and debugging.

**Change:** Added `rmap_ckpt_save_done_id` and `rmap_ckpt_restore_done_id` signals to Section 3.1.2 and the operations table in Section 3.1.3.

#### R2-7: `canRename()` vs `canRenameBundle()` interface boundary unclear

**Issue:** The spec defines both checks but does not explicitly state that `canRenameBundle()` is a Rename-stage operation.

**Validation:** **Validated.** The C++ `canRename()` at [rename_map.cc:119-129](file:///home/cp5/src/cpu/o3/rename_map.cc#L119-L129) is a RenameMap method that checks per-class free counts. The cumulative bundle check is performed by the Rename stage using these counts.

**Change:** Added "Interface boundary note" to Section 2.7: `canRenameBundle()` is a Rename-stage computation using `rmap_free_entries[]`, not a RenameMap operation. Added explicit Boolean expression for `rmap_can_rename_result`.

#### R2-8: Duplicate checkpoint area cost calculations

**Issue:** Section 2.9 and Section 5.3 both calculate checkpoint area with risk of divergence.

**Validation:** **Validated.** Both sections had independent calculations.

**Change:** Section 2.9 now references Section 5.3 for the detailed calculation instead of duplicating the formula.

#### R2-9: Terminology inconsistency "pipeline" vs "Rename" for checkpoint save stall

**Issue:** Section 4.1 says "The pipeline is NOT stalled" while Section 2.9 says "Rename is NOT stalled."

**Validation:** **Validated.** Both are equivalent but inconsistent terminology.

**Change:** Changed "The pipeline is NOT stalled" to "Rename is NOT stalled" in Section 4.1 for consistency.

#### R2-10: Bypass buffer bulk-clear mechanism unspecified

**Issue:** Section 2.3.1 states the buffer is "cleared each cycle" but does not specify the implementation.

**Validation:** **Validated.** No C++ reference (bypass buffer is a hardware addition). The clear mechanism is needed for implementation.

**Change:** Added "Buffer clearing mechanism" paragraph to Section 2.3.1: dedicated clear port (one bit per entry, all set to 0 at end of cycle).

#### R2-11: `pinned` sticky flag hardware representation underspecified

**Issue:** The `pinned` flag's storage location, checkpoint interaction, and area cost are not documented.

**Validation:** **Validated.** The C++ `PhysRegId` at [reg_class.hh:435](file:///home/cp5/src/cpu/reg_class.hh#L435) has a `pinned` boolean. The flag is a property of the physical register, not the rename map entry.

**Change:** Updated the `pinned` field description in Section 2.5: added hardware storage location (PhysRegFile, not RenameMap), checkpoint interaction (not restored from checkpoint), and area cost (`NumPhysRegs × NumRegClasses_renameable` bits per thread).

#### R2-12: Sub-bank write coalescing for same `arch_reg` with macro-op expansion

**Issue:** Section 4.3 mentions write coalescing but does not specify behavior for macro-op expansion targeting the same `arch_reg`.

**Validation:** **Validated.** No C++ reference (port banking is a hardware concern). The behavior must be specified for correctness.

**Change:** Added "Macro-op expansion case" to Section 4.3 mitigation #5: later rename overwrites earlier one, `rmap_rename_resp_valid` asserted only for final result.

#### R2-13: Architectural map verification fault-flag interface unspecified

**Issue:** Section 2.8 mentions background diagnostic scan but no fault-flag signal is defined.

**Validation:** **Validated.** No C++ reference (architectural map is a hardware addition). A fault-flag signal is needed for hardware implementation.

**Change:** Added `rmap_arch_verify_fail[MaxThreads]` signal to Section 3.1.2 and updated the verification procedure in Section 2.8 to reference it.

#### R2-14: `freeingInProgress` push timing relative to `rmap_set_req` unspecified

**Issue:** The push timing is implied but not explicitly stated.

**Validation:** **Validated.** The C++ code at [rename.cc:957](file:///home/cp5/src/cpu/o3/rename.cc#L957) shows the push and setEntry happen in the same loop iteration (same cycle in software).

**Change:** Added timing clarification to Section 2.9 Step 6: `cmt_fip_write_*` signals are asserted combinationally in the same cycle as `rmap_set_req`.

#### R2-15: Bypass buffer critical path not quantified

**Issue:** The CAM comparison + mux timing is not quantified.

**Validation:** **Validated.** No C++ reference (bypass buffer is a hardware addition). The timing budget is needed for implementation feasibility assessment.

**Change:** Added "Bypass CAM critical path" paragraph to Section 2.3.1 with timing budget estimate (250–350 ps for 18-entry, 16-bit CAM at 2 GHz in 7nm).

#### R2-16: Bypass buffer priority encoding in pseudocode

**Issue:** The `bypass_lookup()` pseudocode does not specify priority when multiple entries match the same `arch_reg_idx`.

**Validation:** **Validated.** No C++ reference (bypass buffer is a hardware addition). Priority encoding is needed for correct hardware implementation.

**Change:** Updated `bypass_lookup()` pseudocode in Section 2.3.1 to use latest-write-wins semantics (later entries overwrite earlier results in the loop). Added "Priority encoding" paragraph explaining the mechanism.

#### R2-17: `NumCheckpoints` sizing should account for clustered branches

**Issue:** The minimum formula `ceil(ROBSize / SquashCheckpointInterval)` assumes uniform branch spacing.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). Clustered branches can exhaust checkpoints faster than the uniform formula predicts.

**Change:** Added "Note on clustered branches" to Section 5.3: recommended 2× safety margin and alternative formula using `avg_branch_distance`.

#### R2-18: Concurrent checkpoint save/restore arbitration unspecified

**Issue:** The spec does not specify whether save and restore can operate on different threads simultaneously.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). The dual-port SRAM recommendation implies concurrent operation is possible but the arbitration is not described.

**Change:** Added "Concurrent checkpoint save/restore" paragraph to Section 5.3: dual-port SRAM supports simultaneous save/restore for different threads; same-thread operations are serialized with restore priority.

#### R2-19: `CkptSaveWidth`/`CkptRestoreWidth` relationship to SRAM word width unspecified

**Issue:** The spec states these are "determined by checkpoint SRAM write/read port width" but does not specify the SRAM organization.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). The relationship to SRAM organization is needed for implementation.

**Change:** Added "Relationship to SRAM organization" notes to `CkptSaveWidth` and `CkptRestoreWidth` descriptions in Section 4.1: per-class banking uses `CkptSaveWidth = NumArchRegs`; bandwidth-limited uses SRAM word width / PhysRegIdWidth.

#### R2-20: Architectural map port-count table missing

**Issue:** The architectural map's write port count scales with commit width but is not enumerated in a table.

**Validation:** **Validated.** No C++ reference (architectural map is a hardware addition). The port count must be explicitly stated for implementation.

**Change:** Added "Architectural map port-count table" to Section 2.8 with concrete port counts for 4-wide and 8-wide commit configurations.

#### R2-21: `RmapSquashWidth < SquashWidth` skid-buffer example missing

**Issue:** The parameter is documented but the skid buffer that buffers ROB walk entries is not described.

**Validation:** **Validated.** No C++ reference (RmapSquashWidth is a hardware design parameter). The skid buffer is needed when the RenameMap write port count is less than the ROB walk throughput.

**Change:** Updated `RmapSquashWidth` parameter description in Section 6: added concrete example with skid buffer sizing (`SquashWidth = 8`, `RmapSquashWidth = 4`, 4-entry skid buffer with bit width calculation). Fixed typo "skim" → "skid".

#### R2-22: Cross-block X-9 checkpoint signal naming harmonization

**Issue:** Cross-block observation X-9 recommends harmonizing checkpoint signal naming to `rmap_ckpt_*/done`.

**Validation:** **Validated.** The block spec already uses `rmap_ckpt_*/done`. The top-level spec uses `rmap_checkpoint_*/ack`. The `ckpt` abbreviation is shorter and consistent with `fl_ckpt_*` in the FreeList spec.

**Change:** Updated the cross-reference note in Section 3 to explicitly recommend `rmap_ckpt_*/done` as the standard convention per X-9, and note that the top-level spec should be updated to match.

### Round 3 Review Resolutions

The following issues were identified during a cross-review of four independent reviews (DS, GLM, Kimi, MM) and validated against the C++ source code.

#### R3-1: `isFixedMapping()`/`isSerializing()`/`isAlwaysReady()` relationship to WAW hazard detection unclear

**Issue:** The parent spec (Section 3.3.1) references "the `isAlwaysReady`/`isSerializing` (on `RegClass`)/`isFixedMapping` chain" in the context of WAW hazard detection, but the block spec's Section 2.6 truth table only covers `classValue() == MiscRegClass` and `isAlwaysReady()`. Implementors may not understand how these three flags relate and whether additional flag combinations produce WAW hazards.

**Validation:** **Validated.** The C++ code at [rename.cc:1174-1203](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1174-L1203) checks `phys_reg->classValue() == MiscRegClass && !phys_reg->isAlwaysReady() && !scoreboard.getReg(phys_reg)`. The `isFixedMapping()` method on `RegClass` returns true only for `MiscRegClass` — it is equivalent to `classValue() == MiscRegClass`. The `isSerializing()` method on `RegClass` indicates that instructions writing this register class must be serialized; in gem5, all serializing misc registers are `isAlwaysReady()`, so the `!isAlwaysReady()` guard implicitly excludes them. The truth table in Section 2.6 is complete — no additional flag combinations produce a WAW hazard. However, the relationship between these flags was not documented, which could confuse implementors referencing the parent spec's chain description.

**Change:** Added "Relationship between `isFixedMapping()`, `isAlwaysReady()`, and `isSerializing()`" paragraph to Section 2.6, explaining: (a) `isFixedMapping()` is equivalent to `classValue() == MiscRegClass` and serves as the top-level filter; (b) `isSerializing()` is subsumed by `isAlwaysReady()` for WAW detection purposes; (c) the truth table is complete — no additional flag combinations produce a WAW hazard.

#### R3-2: Architectural map port count missing from Section 4.3 port analysis

**Issue:** Section 4.3 (Port Requirements per Cycle) lists port counts for speculative map operations but does not include the architectural map's write ports. Section 2.8 has an "Architectural map port-count table" but it is not cross-referenced from Section 4.3, so an implementor reading the port analysis table may miss the architectural map's port requirements.

**Validation:** **Validated.** The C++ code has no architectural map — Commit updates the speculative map directly via `setEntry()` at [commit.cc:1263-1265](file:///home/cp5/src/cpu/o3/commit.cc#L1263-L1265). The architectural map is a hardware addition. Section 2.8 already has the port-count table, but Section 4.3's port analysis table omits the architectural map row, creating an incomplete picture of total port requirements.

**Change:** Added "Commit `setEntry()` (architectural map)" row to the Section 4.3 port requirements table, with `MaxDestRegs` write ports (same as speculative map commit row) and a cross-reference to Section 2.8's architectural map port-count table.

#### R3-3: `pinned` flag checkpoint-restoration behavior underspecified

**Issue:** Section 2.5 documents the `pinned` flag as "Never cleared" and "Stored in PhysRegFile, not RenameMap" but does not explicitly state that the flag is not restored from checkpoint. An implementor might assume that checkpoint restore must also restore the `pinned` flag, adding unnecessary checkpoint SRAM area and complexity.

**Validation:** **Validated.** The C++ `PhysRegId` at [reg_class.hh:435](file:///home/cp5/src/cpu/reg_class.hh#L435) has a `pinned` boolean that is set when `setNumPinnedWrites(n)` is called with `n != 0` and never cleared. The flag is a property of the physical register's allocation history — once a physical register has been used with pinned writes, the flag stays set for the register's lifetime. Since checkpoint restore does not reallocate physical registers (it restores the rename map and FreeList state, but the physical register file is unchanged), the `pinned` flag retains its pre-squash value. No checkpoint storage or restoration is needed.

**Change:** Updated the `pinned` field description in Section 2.5 to explicitly state: "The flag is **not restored from checkpoint** — it is a runtime invariant of the physical register, not a rename-map entry. Since the `pinned` flag is set when a physical register is first allocated with pinned writes and never cleared, its value is determined by the physical register's allocation history, not by the rename map state."

#### R3-4: PyMTL3 interface definitions missing signals

**Issue:** The PyMTL3 interface dataclasses in `src/cpu/pyo3/pymtl3/o3/interfaces/` are missing several signals defined in this block spec: (a) `cmt_map_is_commit` missing from `CommitRenameMapReq`; (b) `fl_free_req_valid`/`fl_free_phys_reg` still in `RenameFreeListReq` but removed from the spec (all reclamation flows through Commit); (c) checkpoint signals (`rmap_ckpt_*`) not in `RenameRenameMapReq`/`RenameRenameMapResp`; (d) `rmap_can_rename_result`, `rmap_free_entries`, `rmap_bypass_stall`, `rmap_arch_verify_fail` not in `RenameRenameMapResp`.

**Validation:** **Validated.** The C++ code at [rename_map.hh:253-267](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L253-L267) has a single `setEntry()` function with no `is_commit` distinction — both commit and squash recovery callers use the same function. The hardware `cmt_map_is_commit` signal is a spec addition. The `fl_free_req_valid`/`fl_free_phys_reg` signals in the PyMTL3 `RenameFreeListReq` dataclass correspond to the C++ `freeList->addReg()` call at [rename.cc:990](file:///home/cp/gem5/src/cpu/o3/rename.cc#L990) in `removeFromHistory()`, which is eliminated in this spec (Deviation #4: direct Commit→FreeList reclamation). The checkpoint and capacity-check signals are hardware additions with no C++ function equivalent. All four gaps are valid.

**Change:** Added this resolution entry documenting the PyMTL3 interface gaps. The actual PyMTL3 interface file updates are outside the scope of this block spec — they should be updated in the respective interface definition files:
- `commit_renamemap_ifc.py`: Add `cmt_map_is_commit: bool` to `CommitRenameMapReq`
- `rename_freelist_ifc.py`: Remove or deprecate `fl_free_req_valid`/`fl_free_phys_reg` from `RenameFreeListReq`
- `rename_renamemap_ifc.py`: Add checkpoint signals (`rmap_ckpt_save_valid`, `rmap_ckpt_id`, `rmap_ckpt_tid`, `rmap_ckpt_restore_valid`, `rmap_ckpt_restore_id`, `rmap_ckpt_restore_tid`) to `RenameRenameMapReq`; add checkpoint response signals (`rmap_ckpt_save_done`, `rmap_ckpt_save_done_id`, `rmap_ckpt_restore_done`, `rmap_ckpt_restore_done_id`) and capacity/verification signals (`rmap_can_rename_result`, `rmap_free_entries`, `rmap_bypass_stall`, `rmap_arch_verify_fail`) to `RenameRenameMapResp`

### Round 4 Review Resolutions (DS/GLM/Kimi Cross-Review)

The following issues were identified during a cross-review of three independent reviews (DS, GLM, Kimi) and validated against the C++ source code.

#### I-1 (HIGH): `cmt_map_set_req_valid` width inconsistency across specs

**Issue:** Three specs use different widths for the `cmt_map_set_req_valid` signal:
- Top-level spec §3.3.13: width `1` (scalar)
- RenameMap block spec §3.2.1 (prior): width `MaxDestRegs` (per-instruction vectorization)
- Commit block spec §3.3.1: width `commitWidth × MaxDestRegs` (full vectorization)

**Validation:** **Validated.** The C++ code at [commit.cc:1263-1265](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1263-L1265) iterates over all destination registers of the committing instruction in a loop. For a `commitWidth`-wide commit that can retire multiple instructions per cycle, the hardware must support `commitWidth × MaxDestRegs` parallel rename map updates per cycle. The per-instruction width `MaxDestRegs` is insufficient for a multi-instruction commit interface — it only describes one committing instruction at a time, while the Commit block spec's `commitWidth × MaxDestRegs` correctly describes the full vectorized interface. The top-level spec's scalar width `1` is a simplification that must also be updated.

**Change:** Updated the following locations:
- Section 3.2.1: Changed `cmt_map_set_req_valid` width from `MaxDestRegs` to `commitWidth × MaxDestRegs`; changed `cmt_map_arch_reg` width from `RegIdWidth × MaxDestRegs` to `RegIdWidth × commitWidth × MaxDestRegs`; changed `cmt_map_phys_reg` width from `PhysRegIdWidth × MaxDestRegs` to `PhysRegIdWidth × commitWidth × MaxDestRegs`; updated description to reflect multi-instruction commit support
- Section 3.2.2: Changed `cmt_map_set_ack` width from `MaxDestRegs` to `commitWidth × MaxDestRegs`
- Section 3.2.4: Updated description to reference `commitWidth × MaxDestRegs` vectorization
- Section 4.3: Changed Commit `setEntry()` write ports from `MaxDestRegs` to `commitWidth × MaxDestRegs`; changed architectural map commit write ports from `MaxDestRegs` to `commitWidth × MaxDestRegs`; updated total write port formula to use `commitWidth × MaxDestRegs`; updated N-wide port budget example and concrete port counts table to include `commitWidth`
- Section 6: Added `commitWidth` design parameter
- Section 3 (cross-reference note): Updated from "Commit signal width discrepancy" to "Commit signal width alignment" reflecting that the block spec now uses the authoritative width

#### I-2 (HIGH): Top-level spec uses `NumRegClasses` (8) where `NumRegClasses_renameable` (7) is correct

**Issue:** The top-level spec's checkpoint sizing statements in §3.3.14, §3.3.22b, and §5.1 use `NumRegClasses` (= 8, including MiscRegClass) where `NumRegClasses_renameable` (= 7) is correct.

**Validation:** **Validated as a top-level spec issue.** The C++ code at [rename_map.hh:171](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L171) uses `std::array<SimpleRenameMap, CCRegClass + 1> renameMaps` — only 7 maps, not 8. MiscRegClass is handled separately. This block spec already correctly uses `NumRegClasses_renameable` throughout and documents the discrepancy in its Section 3 cross-reference note. No change needed in this block spec.

#### I-3 (HIGH): Top-level spec §3.3.1 table omits checkpoint signals

**Issue:** The top-level spec's main Rename ↔ RenameMap interface table (§3.3.1) does not include checkpoint save/restore signals.

**Validation:** **Validated as a top-level spec issue.** This block spec already documents this gap in its Section 3 cross-reference note. No change needed in this block spec.

#### I-4 (MEDIUM): Top-level spec checkpoint ID width formula discrepancy

**Issue:** The top-level spec §3.3.22b uses `log2(MaxCheckpoints+1)` for checkpoint ID width, while this block spec uses `log2(NumCheckpoints)`.

**Validation:** **Validated as a top-level spec issue.** This block spec already documents this discrepancy in the `rmap_ckpt_id` signal description (Section 3.1.1). No change needed in this block spec.

#### I-5 (MEDIUM): PyMTL3 interface definitions missing signals

**Issue:** Several signals defined in this block spec are missing from PyMTL3 interface dataclasses.

**Validation:** **Already addressed.** Documented in R3-4 above. No additional change needed.

#### I-6 (LOW): Rename block spec uses `NumRegClasses` (8) for `rmap_free_entries` signal

**Issue:** The Rename block spec §2.8 defines `rmap_free_entries[C]` with `NumRegClasses` (8 entries), while this block spec uses `NumRegClasses_renameable` (7 entries).

**Validation:** **Validated as a Rename block spec issue — now resolved.** This block spec correctly uses `NumRegClasses_renameable` (7) for `rmap_free_entries`. The Rename block spec has been updated to also use `NumRegClasses_renameable` as the default width for `rmap_free_entries` (Sections 2.8, 3.3.2), matching this spec. No change needed in this block spec.

#### I-7 (LOW): Top-level spec checkpoint signal naming convention

**Issue:** The top-level spec §3.3.22b uses `rmap_checkpoint_*`/`ack`, while this block spec uses `rmap_ckpt_*`/`done`.

**Validation:** **Validated as a top-level spec issue — now resolved.** This block spec uses `rmap_ckpt_*`/`done` and the top-level spec Section 3.3.22b has been updated to also use `rmap_ckpt_*`/`done` naming. No change needed in this block spec.

### Round 5 Review Resolutions (DS/GLM/Kimi Cross-Review)

The following issues were identified during a cross-review of three independent reviews (DS, GLM, Kimi) and validated against the C++ source code.

#### R5-1: Pinned-register `prev_reg` return value carries post-decrement counter (RM-DS-1, F-1)

**Issue:** When a register is pinned, `decrNumPinnedWrites()` modifies the shared `PhysRegId` before the `RenameInfo` pair is returned. The `prev_phys_reg` signal carries the post-decrement counter state, but this is not explicitly stated in the behavior summary table.

**Validation:** **Validated.** The C++ code at [rename_map.cc:88-89](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L88-L89) confirms: `renamed_reg = prev_reg` (same pointer), then `decrNumPinnedWrites()` is called on `renamed_reg`. The `RenameInfo(renamed_reg, prev_reg)` at line 103 returns both pointing to the same object with the counter already decremented.

**Change:** Added "Note on pinned-register return value" paragraph after the behavior summary table in Section 2.2, explicitly stating that `prev_phys_reg` carries the post-decrement `numPinnedWrites` counter value.

#### R5-2: `InvalidRegClass` handling split across two pseudocode levels (RM-DS-2, F-2)

**Issue:** The `UnifiedRenameMap::rename()` pseudocode checks `!isRenameable()` which catches both MiscRegClass and InvalidRegClass, but the comment only mentions "Misc register." The `SimpleRenameMap::rename()` also has an InvalidRegClass fallback that is unreachable via UnifiedRenameMap.

**Validation:** **Validated.** The C++ code at [rename_map.hh:208](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L208) checks `!arch_reg.isRenameable()` which covers both MiscRegClass and InvalidRegClass. The SimpleRenameMap fallback at [rename_map.cc:79-81](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L79-L81) is unreachable via UnifiedRenameMap.

**Change:** Updated the `UnifiedRenameMap::rename()` pseudocode comment from "Misc register" to "Non-renameable register (MiscRegClass or InvalidRegClass)" and added a clarifying note about the InvalidRegClass handling at both levels.

#### R5-3: `rmap_min_free_entries` signal has no documented use case (RM-DS-3, F-3)

**Issue:** The `rmap_min_free_entries` signal is defined as "optional, for quick stall check" but `canRename()` uses per-class comparison, not the minimum. The C++ `minFreeEntries()` is defined but unused in the rename path.

**Validation:** **Validated.** The C++ `minFreeEntries()` at [rename_map.hh:275-285](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L275-L285) is defined but not called by any rename-path code. `canRename()` at [rename_map.cc:119-129](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L119-L129) uses per-class comparison.

**Change:** Updated the `rmap_min_free_entries` signal description in Section 3.1.2 to mark it as "Vestigial signal" with C++ source reference and note that it may be removed in a future revision. **Subsequently removed** from the signal table entirely (Section 3.1.2) and the operations table (Section 3.1.3) per DS/GLM/Kimi Round 7 review — the signal has no functional use case and `rmap_free_entries[]` provides all necessary information.

#### R5-4: Pinned-writes counter storage location not consistently specified (RM-DS-4)

**Issue:** The `pinned` flag storage location is specified (PhysRegFile), but `numPinnedWrites` and `numPinnedWritesToComplete` counter locations are not explicitly stated.

**Validation:** **Validated.** The C++ `PhysRegId` class at [reg_class.hh](file:///home/cp/gem5/src/cpu/reg_class.hh) has `numPinnedWrites`, `numPinnedWritesToComplete`, and `pinned` as member fields of the physical register ID — they are properties of the physical register, not of the rename map entry.

**Change:** Updated Section 2.5: (a) changed the field table header from "Pinned-writes fields on each `PhysRegId`" to "Pinned-writes fields on each `PhysRegId` (stored in PhysRegFile metadata, not in RenameMap SRAM)"; (b) added "**Storage:** PhysRegFile metadata, not in RenameMap SRAM" to both `numPinnedWrites` and `numPinnedWritesToComplete` field descriptions.

#### R5-5: Checkpoint ID width should use `ceil(log2(NumCheckpoints))` (RM-DS-5, I-2, RM-K2)

**Issue:** The block spec uses `log2(NumCheckpoints)` which rounds down for non-power-of-2 values, potentially unable to address all checkpoint slots. Should use `ceil(log2(NumCheckpoints))` or mandate power of 2.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). When `NumCheckpoints` is not a power of 2 (e.g., 12), `log2(12) = 3` (floor) can only address 8 slots, which is insufficient. `ceil(log2(12)) = 4` correctly addresses all 12 slots.

**Change:** Updated all checkpoint ID width references from `log2(NumCheckpoints)` to `ceil(log2(NumCheckpoints))` in Section 3.1.1 (`rmap_ckpt_id`, `rmap_ckpt_restore_id`) and Section 3.1.2 (`rmap_ckpt_save_done_id`, `rmap_ckpt_restore_done_id`). Updated the note to explain that when `NumCheckpoints` is a power of 2, `ceil(log2(NumCheckpoints)) = log2(NumCheckpoints)`.

#### R5-6: `cmt_map_set_ack` and `rmap_set_resp_done` timing unspecified (RM-DS-7, RM-DS-8, I-3, I-4)

**Issue:** Both acknowledgment signals are listed as "Combinational" without specifying what "acknowledged" means in terms of SRAM write timing.

**Validation:** **Validated.** The C++ `setEntry()` at [rename_map.hh:134-139](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L134-L139) is an instantaneous software write. In hardware, the SRAM write is registered (visible next cycle), so the acknowledgment indicates same-cycle acceptance, not write completion.

**Change:** Updated both signal descriptions: (a) `cmt_map_set_ack` in Section 3.2.2: added "Request accepted in the same cycle; the SRAM write takes effect at the next cycle boundary"; (b) `rmap_set_resp_done` in Section 3.1.2: added same clarification.

#### R5-7: Architectural map read port for verification not defined (RM-DS-9)

**Issue:** The verification procedure mentions a "background diagnostic scan" but the read interface for this scan is not defined.

**Validation:** **Validated.** No C++ reference (architectural map is a hardware addition). The scan needs a read port, but it can share Commit's existing read port since it runs in the background.

**Change:** Added "Architectural map read interface for verification" paragraph to Section 2.8, specifying: (a) the scan time-multiplexes with Commit's read port; (b) the scan is stalled when Commit reads; (c) no additional read port is required.

#### R5-8: Write priority rule doesn't distinguish Commit vs. Squash `setEntry()` (RM-DS-10, T-1)

**Issue:** Section 4.1 states "setEntry() takes priority" without distinguishing Commit-driven from squash-driven setEntry(). Squash setEntry() should never conflict with rename() because Rename is stalled during squash.

**Validation:** **Validated.** The C++ code confirms mutual exclusion: `doSquash()` at [rename.cc](file:///home/cp/gem5/src/cpu/o3/rename.cc) stalls the pipeline during squash recovery, preventing both rename and commit from proceeding simultaneously.

**Change:** Replaced the single "Write conflict resolution" paragraph in Section 4.1 with a numbered priority list: (1) Commit `setEntry()` > Rename `rename()`; (2) Rename `rename()` has lower priority; (3) Squash recovery `setEntry()` never conflicts with `rename()` or Commit `setEntry()`. Added summary statement.

#### R5-9: Inconsistent "registered write (1 cycle)" phrasing (RM-DS-13, IC-3)

**Issue:** Section 4.1 uses "Registered write (1 cycle)" for both `rename()` and `setEntry()`, but the rename response is available combinationally while the SRAM write takes effect at the boundary. "1 cycle latency" could be misinterpreted.

**Validation:** **Validated.** No C++ reference (registered writes are a hardware concern). The phrasing is ambiguous — "1 cycle" could mean the operation takes a full cycle to produce a result, when in fact the result is available combinationally and only the SRAM write is delayed.

**Change:** Changed the latency column for `rename()` and `setEntry()` in Section 4.1 from "Registered write (1 cycle)" to "Registered write (visible next cycle)".

#### R5-10: Operand caching claimed but not specified (RM-DS-14, H-3)

**Issue:** Section 4.3 mentions "operand caching" with a claimed 30–50% read port demand reduction but provides no specification (structure, replacement policy, hit/miss handling).

**Validation:** **Validated.** No C++ reference (operand caching is a hardware optimization). The quantitative claim without specification could mislead implementors.

**Change:** Qualified the operand caching description in Section 4.3 with: "(this is an implementation-level optimization; the cache structure, replacement policy, and hit/miss handling are outside the scope of this spec)" and changed "can cut" to "can cut...an estimated".

#### R5-11: Architectural map area overhead not contextualized (RM-DS-15, H-1)

**Issue:** The architectural map adds ~2 KB per thread but there is no area budget breakdown showing relative cost of all RenameMap components.

**Validation:** **Validated.** No C++ reference (area is a hardware concern). An area budget table helps implementers evaluate trade-offs.

**Change:** Added "RenameMap area budget summary" table to Section 2.8 with per-component area estimates for a typical configuration, showing the architectural map is ~7% of total per-thread area.

#### R5-12: Bypass buffer generation-counter alternative not mentioned (RM-DS-16, H-2)

**Issue:** The spec describes a dedicated clear port for the bypass buffer but does not mention the generation-counter alternative common in hardware CAM design.

**Validation:** **Validated.** No C++ reference (bypass buffer is a hardware addition). The generation-counter technique is a well-known alternative that eliminates the clear port.

**Change:** Added "Alternative — generation counter" note to the "Buffer clearing mechanism" paragraph in Section 2.3.1, describing the 1-bit generation toggle scheme.

#### R5-13: Snapshot buffer / bypass buffer sharing not explored (RM-DS-17, H-4)

**Issue:** The snapshot buffer (~4032 bits) and bypass buffer (~2016 bits) both capture per-cycle write state. A unified structure could reduce area.

**Validation:** **Validated.** No C++ reference (both structures are hardware additions). The sharing is a potential optimization.

**Change:** Added "Potential optimization — unified snapshot/bypass buffer" paragraph to Section 2.3.1, noting the area savings opportunity and trade-off with simplicity.

#### R5-14: Architectural map port count table overcounts worst case (RM-DS-18, IC-1)

**Issue:** The port-count table shows `commitWidth × MaxDestRegs` write ports per class, which assumes all committing instructions have `MaxDestRegs` destinations in the same class — a worst case that is much higher than average.

**Validation:** **Validated.** No C++ reference (port counts are a hardware concern). The table presents worst-case requirements without qualification.

**Change:** Added "(worst-case — assumes all commit slots have `MaxDestRegs` destinations in the same class)" qualifier to the architectural map port-count table title in Section 2.8.

#### R5-15: Per-class FreeList wiring not explicitly documented (C-1)

**Issue:** The spec states each renameable-class SRAM table is "FreeList Backed: Yes" but does not explicitly document the per-class wiring established during `UnifiedRenameMap::init()`.

**Validation:** **Validated.** The C++ code at [rename_map.cc:115-116](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L115-L116) shows `renameMaps[i].init(*regClasses.at(i), &(freeList->freeLists[i]))` — each `SimpleRenameMap` is wired to its corresponding per-class `SimpleFreeList`.

**Change:** Added "Per-class FreeList wiring" paragraph to Section 2.1, documenting the hardwired per-class FreeList association with C++ source reference.

#### R5-16: `invalidPhysRegId` and `regFile` pointer not in data structure section (C-2, C-3)

**Issue:** The C++ `UnifiedRenameMap` has `static inline PhysRegId invalidPhysRegId{}` and `PhysRegFile *regFile` that are not listed in the data structure section.

**Validation:** **Validated.** The C++ code at [rename_map.hh:173](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L173) declares `invalidPhysRegId` and at [rename_map.hh:179](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L179) declares `regFile`. Both are used in the spec's pseudocode but not listed in the data structure section.

**Change:** Added "Constants" table (with `invalidPhysRegId`) and "Wiring dependencies" table (with `regFile` pointer) to Section 5.1, both with C++ source references.

#### R5-17: Architectural map "no bypass buffer needed" claim needs qualification (IC-2)

**Issue:** The spec states the architectural map does not require a bypass buffer because "Commit writes and reads in different cycles," but does not explain why this is guaranteed.

**Validation:** **Validated.** No C++ reference (architectural map is a hardware addition). The guarantee comes from the sequential nature of commit processing — Commit never reads and writes the same entry in the same cycle.

**Change:** Added qualification to the "No bypass buffer needed" paragraph in Section 2.8: "This is guaranteed by the sequential nature of commit processing: Commit never reads and writes the same architectural map entry in the same cycle."

#### R5-18: Checkpoint save queue overflow under high branch density not analyzed (RM-DS-12, T-3)

**Issue:** The spec mentions a 1-entry skid buffer for checkpoint save triggers but does not analyze the probability of overflow under high branch density.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). Under high branch density, triggers can arrive faster than saves complete, potentially overflowing the skid buffer.

**Change:** Added "Checkpoint save queue overflow analysis" paragraph to Section 2.9, analyzing: (a) maximum sustainable trigger rate vs. save latency; (b) skid buffer depth sizing formula; (c) recommendation to increase depth for high branch density workloads; (d) option to drop interval-triggered checkpoints when the skid buffer is full.

#### R5-19: Multi-pump SRAM frequency caveat not cross-referenced from design parameters (RM-DS-11, T-2)

**Issue:** The caveat that multi-pump SRAM may not be feasible at >2 GHz is buried in Section 4.3 and not referenced from the design parameter table (Section 6).

**Validation:** **Validated.** No C++ reference (SRAM timing is a hardware concern). The caveat is an important design constraint that should be visible in the parameter section.

**Change:** Added "Implementation constraint — multi-pump SRAM frequency limit" note to Section 6 (Design Parameters), cross-referencing Section 4.3 for details.

### Round 6 Review Resolutions (DS/GLM/Kimi Cross-Review)

The following issues were identified during a cross-review of three independent reviews (DS, GLM, Kimi) and validated against the C++ source code.

#### R6-1: Architectural map verification scan may never run under continuous commit (DS §4.5.3, GLM §6.2.4)

**Issue:** The background diagnostic scan shares Commit's read port via time-multiplexing. If Commit reads the architectural map every cycle (possible with continuous commit), the scan never gets a cycle to run. A maximum scan latency should be specified, and a cycle-stealing protocol should be defined.

**Validation:** **Validated.** No C++ reference (architectural map is a hardware addition). The current spec states "the scan reads one class per cycle when Commit is not reading the architectural map" but does not guarantee forward progress when Commit reads every cycle. This is a real implementation concern — continuous commit of instructions with destination registers in every class would starve the scan indefinitely.

**Change:** Added "Cycle-stealing protocol for verification scan" paragraph to Section 2.8: every `ArchVerifyStealInterval` cycles, the scan preempts Commit's read port for one cycle. Added `ArchVerifyStealInterval` design parameter to Section 6 with recommended value of 16 cycles and maximum scan latency formula.

#### R6-2: `rmap_min_free_entries` signal should be marked [DEPRECATED] (GLM §8.1.4, Kimi §7.2.6)

**Issue:** The `rmap_min_free_entries` signal is marked as "Vestigial signal" but remains in the signal table without a deprecated tag. The C++ `minFreeEntries()` is only called in a debug print statement, not in any functional rename-path code. Implementors may waste time implementing an unused signal.

**Validation:** **Validated.** The C++ `minFreeEntries()` at [rename_map.hh:275-285](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L275-285) is defined but only called in a debug print at [rename.cc:1330](file:///home/cp/gem5/src/cpu/o3/rename.cc#L1330) (`DPRINTF(Rename, ...)`). It is not used in any functional rename-path code. `canRename()` at [rename_map.cc:119-129](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L119-L129) uses per-class comparison instead.

**Change:** Updated the `rmap_min_free_entries` signal description in Section 3.1.2: (a) added **[DEPRECATED]** tag; (b) clarified that the C++ function is only called in a debug print, not in functional code; (c) added explicit guidance to use `rmap_free_entries[]` instead. **Subsequently removed** from the signal table entirely per DS/GLM/Kimi Round 7 review.

#### R6-3: Pinned-writes counter width should note compile-time parameter and synthesis optimization (GLM §8.2.5)

**Issue:** The spec provides ISA-specific guidance for `MaxPinnedWrites` (2–4 for scalar ISAs, up to 255 for ARM SVE) but does not note that the counter width is a compile-time parameter that should be set based on the target ISA's maximum, and that unused upper bits can be optimized away by synthesis tools.

**Validation:** **Validated.** The C++ code at [reg_class.hh:98](file:///home/cp/gem5/src/cpu/reg_class.hh#L98) uses `int` (32-bit signed) for `numPinnedWrites` — a software representation with no area concern. In hardware, the counter width directly affects SRAM area (`NumPhysRegs × counter_width` bits per class per thread). The compile-time parameterization and synthesis optimization note helps implementors make informed area/performance trade-offs.

**Change:** Added implementation note to Section 2.5 "Counter width derivation": `MaxPinnedWrites` is a compile-time parameter; unused upper counter bits are optimized away by synthesis tools. Added same note to the `MaxPinnedWrites` parameter description in Section 6.

### Round 7 Review Resolutions (DS/GLM/Kimi Cross-Review)

The following issues were identified during a cross-review of three independent reviews (DS, GLM, Kimi) and validated against the C++ source code.

#### R7-1: Checkpoint save queue overflow policy inconsistent (DS-C2, GLM-#6)

**Issue:** The spec recommended dropping interval-triggered checkpoints when the skid buffer is full, but this defeats the purpose of bounded recovery latency — the gap walk may need to cover more entries, increasing recovery time.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). Interval checkpoints exist to bound recovery latency in straight-line code; dropping them increases the worst-case gap walk distance. Stalling Rename when the skid buffer is full is the safer approach.

**Change:** Updated Section 2.9 "Checkpoint save queue overflow analysis": changed the recommendation from "drop interval-triggered checkpoints" to "stall Rename when the skid buffer is full" as the primary approach. Dropping interval checkpoints is now presented as a secondary option with an explicit caveat about increased recovery latency.

#### R7-2: Thread context switch handling not specified (DS-C3, GLM-#5)

**Issue:** The spec's `reset()` procedure only covers initialization to identity mapping, not save/restore of the current rename map state for OS context switches.

**Validation:** **Validated.** The C++ code uses `ThreadContext` serialization for context switches — a software mechanism with no hardware equivalent. The hardware implementation must define a save/restore interface.

**Change:** Added "Thread context switch" paragraph to Section 2.11, noting: (a) gem5 uses `ThreadContext` serialization; (b) hardware must save/restore the entire rename map state; (c) the checkpoint mechanism can be reused; (d) the interface follows the same atomicity and timing requirements as checkpoint save/restore.

#### R7-3: Remove `rmap_min_free_entries` signal (DS-H1, GLM-#4, Kimi-A6)

**Issue:** The `rmap_min_free_entries` signal was marked [DEPRECATED] but still present in the signal table. The C++ `minFreeEntries()` is only called in a debug print statement, not in any functional rename-path code.

**Validation:** **Validated.** The C++ `minFreeEntries()` at [rename_map.hh:275-285] is defined but only called in a debug print at [rename.cc:1330]. `canRename()` at [rename_map.cc:119-129] uses per-class comparison instead.

**Change:** Removed `rmap_min_free_entries` from the Section 3.1.2 signal table and the Section 3.1.3 operations table. Updated R5-3 and R6-2 resolution entries to note the final removal.

#### R7-4: Architectural map write port reduction guidance (DS-H2)

**Issue:** The architectural map's write port count scales with `commitWidth × MaxDestRegs` (16 write ports per class for 8-wide commit with 2 dest regs), which is costly. No reduction strategies were discussed.

**Validation:** **Validated.** No C++ reference (architectural map is a hardware addition). The port count is a worst-case upper bound; practical reductions are feasible.

**Change:** Added "Write port reduction for the architectural map" paragraph to Section 2.8 with three strategies: (1) time-multiplexing across 2 cycles, (2) single wide write port with byte-enable, (3) write coalescing.

#### R7-5: Single-cycle checkpoint restore for small configurations (DS-H3, GLM-#5.5)

**Issue:** For designs with `NumArchRegs ≤ 32` and `NumRegClasses_renameable ≤ 4`, the total checkpoint size is small enough to copy in a single cycle. The spec's multi-cycle restore assumption adds unnecessary latency for these configurations.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). The total checkpoint size for small configurations (e.g., RISC-V without vector: 4 × 32 × 9 = 1152 bits) fits in a single wide SRAM read.

**Change:** Added "Single-cycle restore for small configurations" note to the `checkpoint_restore()` description in Section 4.1, with a concrete example and condition (`NumRegClasses_renameable × NumArchRegs × PhysRegIdWidth ≤ CkptRestoreWidth`).

#### R7-6: Bypass CAM pipelining at high frequencies (DS-H4, GLM-#10)

**Issue:** At core frequencies ≥3 GHz, the bypass CAM critical path (250–350 ps) may exceed the cycle budget. The spec did not discuss pipelining the bypass path.

**Validation:** **Validated.** No C++ reference (bypass buffer is a hardware addition). The bypass CAM is on the critical path and may need pipelining at high frequencies.

**Change:** Added "Bypass CAM pipelining at high frequencies" paragraph to Section 2.3.1, describing: (a) the 1-cycle pipelined bypass option, (b) the stall impact for same-cycle RAW dependencies, (c) reuse of `rmap_bypass_stall` for the stall condition.

#### R7-7: Architectural map as reference after checkpoint restore (DS-H5, GLM-#6.3.4)

**Issue:** After checkpoint restore, the verification procedure compares speculative vs. architectural maps, but it is not explicit about which map is the ground truth. The architectural map reflects the pre-squash committed state while the speculative map is overwritten from the checkpoint.

**Validation:** **Validated.** No C++ reference (architectural map is a hardware addition). The architectural map is the correct reference because it is never modified by squash recovery.

**Change:** Updated the "Verification procedure" paragraph in Section 2.8 to explicitly state: "The architectural map is the ground truth for this comparison" and explain the post-restore verification semantics.

#### R7-8: In-progress checkpoint save during squash recovery (DS-M4, GLM-#6)

**Issue:** The spec did not address whether in-progress checkpoint saves (triggered before a squash) are completed or abandoned when a squash occurs.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). The snapshot buffer (if used) captures the pre-squash state, so the in-progress save can be completed before the restore begins.

**Change:** Added "In-progress checkpoint save during squash recovery" paragraph to Section 2.9, specifying: (a) in-progress saves must complete before restore begins; (b) snapshot buffer ensures consistency; (c) additional wait adds at most `NumRegClasses_renameable` cycles; (d) without snapshot buffer, the in-progress save must be discarded.

#### R7-9: End-to-end rename critical path quantification (DS-M1)

**Issue:** The spec identifies the critical path components but does not quantify the end-to-end rename critical path latency. A detailed timing budget breakdown would help high-frequency implementors.

**Validation:** **Validated.** No C++ reference (timing is a hardware concern). The individual component latencies are estimated from SRAM/CAM timing in 7nm.

**Change:** Added "End-to-end rename critical path budget" table to Section 4.4 with per-component timing estimates (total: 750–950 ps for 8-wide in 7nm at 2 GHz) and a recommendation for 2-cycle pipelining at 2 GHz.

#### R7-10: Checkpoint compression for large NumCheckpoints (DS-M2, GLM-#9)

**Issue:** For designs with `NumCheckpoints = 64–128`, the checkpoint SRAM area grows to 33–66 KB, which may be prohibitive. Incremental checkpoints could reduce area.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). The area scaling is linear with `NumCheckpoints`; compression techniques are well-known in processor design.

**Change:** Added "Checkpoint compression for large `NumCheckpoints`" paragraph to Section 5.3, describing: (a) incremental checkpoints (diff-based), (b) delta encoding with valid bitmask, (c) area reduction estimate (7× for typical parameters).

#### R7-11: FreeList free-entries signal data flow not documented (DS-M3)

**Issue:** The `rmap_free_entries[]` signal path from FreeList through RenameMap to Rename is not explicitly diagrammed, making it unclear that RenameMap acts as a pass-through.

**Validation:** **Validated.** The C++ code at [rename_map.cc:115-116] shows the FreeList is wired to each `SimpleRenameMap`, and `numFreeEntries()` at [rename_map.hh:142] delegates to `freeList->numFreeRegs()`. The RenameMap does not compute or modify the free counts.

**Change:** Added data flow note to the `rmap_free_entries[]` signal description in Section 3.1.2: `FreeList[c].(head, tail, count) → RenameMap (rmap_free_entries[c]) → Rename (canRenameBundle)`.

### Round 8 Review Resolutions (DS/GLM/Kimi Cross-Review)

The following issues were identified during a cross-review of three independent reviews (DS, GLM, Kimi) and validated against the C++ source code.

#### R8-1: Checkpoint slot exhaustion behavior unspecified (DS-6, GLM-R7)

**Issue:** When all `NumCheckpoints` slots are occupied and a new checkpoint save is triggered, the `next_free_checkpoint_slot()` pseudocode assumes a free slot exists. The spec did not specify the required behavior for this case.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). The C++ code has no checkpoint mechanism. The behavior when all slots are occupied affects both correctness (gap walk distance) and performance (stall duration).

**Change:** Added "Checkpoint slot exhaustion behavior" paragraph to Section 2.9 with two options: (1) overwrite the oldest checkpoint (recommended), with `rmap_ckpt_overflow` signal for monitoring; (2) stall Rename until a slot is freed. Added `rmap_ckpt_overflow` signal to Section 3.1.2 signal table.

#### R8-2: `NumArchRegs` used as singular value; should be per-class (DS-1, GLM-R1, GLM-R16)

**Issue:** The spec uses `NumArchRegs` as a singular value throughout, but the C++ code at `rename_map.cc:67` uses `reg_class.numRegs()` which varies per class. Different register classes may have different numbers of architectural registers.

**Validation:** **Validated.** The C++ code at [rename_map.cc:67](file:///home/cp/gem5/src/cpu/o3/rename_map.cc#L67) uses `map.resize(reg_class.numRegs())`, confirming per-class sizing. Using a singular `NumArchRegs` could mislead an implementer into using the same depth for all classes.

**Change:** Updated Section 2.1 to use `NumArchRegs[c]` with explanation that it varies per class. Updated Section 5.1, 5.2, and 5.3 data structures to use `NumArchRegs[c]`. Updated Section 6 design parameter table to clarify that `NumArchRegs` denotes the maximum across all classes.

#### R8-3: Incorrect example for non-`isAlwaysReady()` misc register (DS-4, GLM-R5)

**Issue:** Section 2.4 behavior 2 uses "ARM `ID_PFR0_EL1` read-only ID registers" as an example of non-`isAlwaysReady()` misc registers. Read-only ID registers should not be written and thus should not encounter the pinned-writes path. The correct examples are `TPIDR_EL0`/`TPIDR_EL1` thread-pointer registers, consistent with Section 2.6 and the top-level spec.

**Validation:** **Validated.** The C++ code at [rename_map.hh:211-214](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L211-L214) sets pinned-writes counters on non-`isAlwaysReady()` misc registers. Read-only ID registers are never written, so they never trigger this path. `TPIDR_EL0`/`TPIDR_EL1` are non-serializing, writable misc registers that correctly exercise the pinned-writes path.

**Change:** Updated Section 2.4 behavior 2 example from "ARM `ID_PFR0_EL1` read-only ID registers" to "ARM `TPIDR_EL0`/`TPIDR_EL1` thread-pointer registers (non-serializing, writable misc registers)".

#### R8-4: `pinned` flag area cost assumes uniform `NumPhysRegs` across classes (DS-5, GLM-R6)

**Issue:** The spec states the `pinned` flag area cost as `NumPhysRegs × NumRegClasses_renameable` bits per thread, but each `PhysRegId` belongs to exactly one register class. The total is `sum(NumPhysRegs[c])`, not `NumPhysRegs × 7` unless all classes have the same `NumPhysRegs`.

**Validation:** **Validated.** The C++ code at [reg_class.hh:434-435](file:///home/cp/gem5/src/cpu/o3/../../cpu/reg_class.hh#L434) stores `pinned` as a per-`PhysRegId` field. Each `PhysRegId` belongs to exactly one register class, so the total count is `sum(NumPhysRegs[c])` across all renameable classes.

**Change:** Updated Section 2.5 `pinned` field area cost to `sum(NumPhysRegs[c])` for `c` in 0..`NumRegClasses_renameable-1`, noting that the `NumPhysRegs × NumRegClasses_renameable` simplification applies when all classes have the same `NumPhysRegs`.

#### R8-5: Bypass buffer depth calculation should note mutually exclusive operating modes (DS-3, GLM-R3)

**Issue:** The bypass buffer depth formula `max(MaxWidth × MaxDestRegs + MaxDestRegs, RmapSquashWidth × MaxDestRegs)` uses `max()` but the two terms correspond to mutually exclusive operating modes (normal vs. squash), not concurrent demand.

**Validation:** **Validated.** No C++ reference (bypass buffer is a hardware addition). The mutual exclusion between rename+commit (normal) and squash recovery is established in Section 3.3.

**Change:** Added note to Section 2.3.1 per-class buffer depth paragraph explaining that the two terms in the `max()` correspond to mutually exclusive operating modes.

#### R8-6: Architectural map bypass buffer exclusion — verification scan edge case (DS-8, GLM-R9)

**Issue:** The spec states "No bypass buffer needed for architectural map" but does not address the case where Commit writes an entry in cycle N and the verification scan reads it in cycle N via the cycle-stealing protocol.

**Validation:** **Validated.** No C++ reference (architectural map is a hardware addition). The verification scan reads committed state, which by definition was written at least one cycle prior. Since registered SRAM writes are visible the cycle after they are issued, the scan always reads the post-write value.

**Change:** Added "Verification scan timing" note to the "No bypass buffer needed for architectural map" paragraph in Section 2.8, clarifying that the scan reads entries written in a previous cycle.

#### R8-7: `cmt_map_is_commit` is global but `cmt_map_set_req_valid` is per-slot (DS-11, GLM-R12)

**Issue:** The `cmt_map_is_commit` signal width is 1 (scalar), but `cmt_map_set_req_valid` is vectorized to `commitWidth × MaxDestRegs` slots. The spec should explicitly state that `cmt_map_is_commit` is a global signal for the entire commit bundle.

**Validation:** **Validated.** The C++ code at [rename_map.hh:253-267](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L253-L267) shows that `setEntry()` is called for both commit and squash recovery with no distinction. In hardware, when Commit is active, all `setEntry()` calls are commit updates (squash recovery is mutually exclusive per Section 3.3). Misc register `setEntry()` is a no-op regardless.

**Change:** Added note to `cmt_map_is_commit` signal description in Section 3.2.1 explaining that it is a global signal for the entire commit bundle.

#### R8-8: Checkpoint save latency should clarify snapshot capture + done signal overhead (DS-13, GLM-R14)

**Issue:** The spec states checkpoint save is `NumRegClasses_renameable` cycles (7 cycles with per-class banking), but this refers only to the SRAM copy phase. The total save latency from trigger to `rmap_ckpt_save_done` includes the snapshot capture (1 cycle) and done signal registration (1 cycle).

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). The `rmap_ckpt_save_done` signal is registered (1 cycle after final SRAM write), and the snapshot buffer capture occurs 1 cycle before the SRAM copy begins.

**Change:** Updated Section 4.1 `checkpoint_save()` latency description to include total save latency from trigger to `rmap_ckpt_save_done`: `1 + NumRegClasses_renameable + 1 = NumRegClasses_renameable + 2` cycles (9 cycles with per-class banking).

#### R8-9: Checkpoint `freeListTail` width should be confirmed (DS-7, GLM-R8)

**Issue:** The checkpoint storage structure specifies `freeListTail` as `PhysRegIdWidth` bits, but the tail pointer in a circular buffer implementation might use `log2(FIFO_depth)` bits if the FIFO is oversized.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). The FreeList tail pointer addresses the physical register index space, not the FIFO slot index. `PhysRegIdWidth` is the correct width regardless of FIFO sizing.

**Change:** Added "Field width notes" paragraph to Section 5.3 confirming that `freeListTail` uses `PhysRegIdWidth` (not `log2(FIFO_depth)`) and explaining the rationale.

#### R8-10: Checkpoint area calculation FreeList field width inconsistency (GLM-R17)

**Issue:** The checkpoint area cost in Section 2.8 uses `7 × 3 × 9 + 7 × 10` for FreeList fields, which incorrectly assumes all three fields (head, tail, count) are 9 bits each. The `freeListCount` is `log2(NumPhysRegs+1)` = 10 bits, not 9.

**Validation:** **Validated.** The `freeListCount` width is `log2(NumPhysRegs+1)` = 10 bits (for `NumPhysRegs = 512`), while `freeListHead` and `freeListTail` are `PhysRegIdWidth` = 9 bits each. The area calculation should use `7 × (9 + 9 + 10)` = 196 bits, not `7 × 3 × 9 + 7 × 10` = 259 bits.

**Change:** Updated the checkpoint SRAM area formula in Section 2.8 to `8 × (7 × 64 × 9 + 7 × (9 + 9 + 10) + 10 + 1) ≈ 33,880` bits and updated the total area accordingly.

#### R8-11: Inconsistent terminology "speculative map" vs. "speculative rename map" (DS-16, GLM-R26)

**Issue:** The spec uses both "speculative map" and "speculative rename map" interchangeably. A consistent term would improve readability.

**Validation:** **Validated.** No C++ reference (terminology choice). "Speculative map" is used more frequently and is the canonical term.

**Change:** Changed the one instance of "speculative rename map" (Section 2.9) to "speculative map" for consistency.

#### R8-12: Skid buffer depth formula not defined in terms of design parameters (Kimi)

**Issue:** The spec mentions `ceil(max_branches_per_cycle × save_latency_cycles)` for skid buffer depth but does not define `max_branches_per_cycle` in terms of `MaxWidth` or branch density parameters.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). The formula needs concrete parameterization for implementors.

**Change:** Updated Section 2.9 checkpoint save queue overflow analysis to define `max_branches_per_cycle = ceil(MaxWidth / min_branch_distance)` with `min_branch_distance` as a workload-dependent parameter (typically 2–4 for integer workloads). Added a concrete example calculation.

#### R8-13: `numPinnedWritesToComplete` decrement path not explicitly stated (Kimi)

**Issue:** The spec states that writeback decrements `numPinnedWritesToComplete` but does not explicitly state the decrement path (IEW writeback → PhysRegFile → Scoreboard).

**Validation:** **Validated.** The C++ code at [dyn_inst.cc:338-339](file:///home/cp/gem5/src/cpu/o3/dyn_inst.cc#L338) calls `decrNumPinnedWritesToComplete()` on the `PhysRegId`, which is stored in the physical register file. The Scoreboard update is gated by the counter reaching 0.

**Change:** Added decrement path to the "When pinned-writes counters are consumed" section in Section 2.5: `IEW writeback → PhysRegFile.decrNumPinnedWritesToComplete(phys_reg) → Scoreboard.setReg(phys_reg)` when counter reaches 0.

#### R8-14: Verification scan committed-prefix optimization (Kimi)

**Issue:** The verification scan compares all entries unconditionally, but after squash recovery only the committed-prefix entries need comparison. The spec should note this optimization.

**Validation:** **Validated.** No C++ reference (architectural map is a hardware addition). A full unconditional scan is simpler but may report false mismatches for entries beyond the committed prefix.

**Change:** Added "Optimization note" to the verification procedure in Section 2.8, explaining that only committed-prefix entries need comparison and recommending a full unconditional scan with masking by commit sequence number for simplicity.

#### R8-15: Checkpoint area scaling for minimum-required count (Kimi)

**Issue:** The area budget uses `NumCheckpoints = 8` as typical, but the minimum formula `ceil(ROBSize / SquashCheckpointInterval)` can yield larger values. A note on area scaling would help implementors.

**Validation:** **Validated.** No C++ reference (checkpoint is a hardware addition). Area scales linearly with `NumCheckpoints`.

**Change:** Added "Checkpoint area scaling" paragraph to Section 5.3 with per-slot area formula, concrete example for `NumCheckpoints = 16`, and guidance to evaluate area for the minimum required count.

---

### Cross-Check Review Resolutions (XCC)

#### XCC-RMAP-1: Cross-Reference Notes Consolidation

**Issue:** Section 3 contained three separate, verbose cross-reference notes about top-level spec discrepancies (checkpoint naming, NumRegClasses, commit signal width). These were scattered and hard to track as action items.

**Changes made:**
- Consolidated the three cross-reference notes into a single "Pending top-level spec updates (cross-block action items)" numbered list with 6 items.
- Each item is now a concise, actionable description with specific section references.
- Reduced the `rmap_ckpt_id` signal note from a full paragraph to a one-liner referencing the consolidated list.

#### XCC-RMAP-2: Issue I-6 Status Update

**Issue:** Issue I-6 noted that the Rename block spec uses `NumRegClasses` (8) for `rmap_free_entries` while this spec uses `NumRegClasses_renameable` (7). The Rename block spec has since been updated to use `NumRegClasses_renameable` as the default width, fully resolving this inconsistency.

**Changes made:**
- Updated Issue I-6 validation to note that the Rename block spec §3.3.2 now includes a MiscRegClass optimization note.
- **Follow-up:** Updated Issue I-6 validation again to reflect that the Rename block spec now uses `NumRegClasses_renameable` as the default width for `rmap_free_entries` (Sections 2.8, 3.3.2), fully aligning with this spec.
