# PhysRegFile Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [IEW_Block_Spec.md](IEW_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) (supersedes ~~[LSQ_Block_Spec.md](LSQ_Block_Spec.md)~~ — ADR 0043 LSQv2 cutover), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), ~~[MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md)~~ (eliminated per ADR 0020), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/regfile.hh`, `src/cpu/o3/regfile.cc`
> **gem5 block spec (source of truth for HW details):** [../block_spec_gem5/PhysRegFile_Block_Spec.md](../block_spec_gem5/PhysRegFile_Block_Spec.md)

---

## 1. Overview

The PhysRegFile is a **thread-agnostic, purely combinational-read / registered-write storage block** holding actual data values for all renameable physical registers. It is composed of **per-class SRAM arrays**: Integer, Floating-point, Vector, Vector-element, Predicate, Matrix, and Condition-code. It does **not** store Miscellaneous (control/CSR) registers — those live in a separate ThreadContext CSR file.

**Thread-agnostic by construction (gem5 cross-reference):** The gem5 C++ `PhysRegFile` constructor (`regfile.cc:52-83`) takes no thread-count parameter and has no per-thread state; `getReg`/`setReg` (`regfile.hh:172-333`) carry no `tid` field. Thread isolation is provided entirely by disjoint per-thread RenameMaps ensuring non-overlapping physical register allocations. The CL model inherits this property directly.

**SMT:** The default CL model assumes `MaxThreads = 1`. Because the PhysRegFile is thread-agnostic (above), a multi-threaded CL model would share this PhysRegFile unchanged, but must revisit write-port oversubscription prevention (the Writeback stage must arbitrate across threads) and post-reset init ordering. See gem5 spec §1, §5.5.

The block is purely storage: it has no notion of speculation, sequence number, pipeline stage, or readiness (those concerns belong to the Scoreboard, FreeList, and IQ). It exposes read ports (consumed by Issue/Execute **Phase A**) and write ports (driven by Writeback **Phase C**), indexed by `PhysRegId`.

CL modeling follows the standard PyMTL3 register-file pattern: reads are combinational `CalleeIfcCL` methods returning the current `state_*` SRAM contents; writes are `CalleeIfcCL` methods that buffer into `pending_*` (Layer 1), committed to `state_*` by `@update_ff` (Layer 5) at the next clock edge — i.e., write visibility is **next-cycle**, with **no same-cycle write→read bypass** (HW-friendly registered-write model).

---

## 2. Interfaces and Signals

All interfaces are method-based (`CalleeIfcCL`). The PhysRegFile is a **callee**: callers (Issue/Execute for reads; Writeback for writes, plus the direct partial-write callers of §4.2) invoke its methods. Per-class arrays are accessed via a single parameterized interface; the `classValue()` field of the `PhysRegId` selects the SRAM array.

**Interface decomposition note:** At the block boundary, the method arguments decompose into signal bundles as defined in ReadOperand_Block_Spec.md §1.2 (read) and WriteBack_Block_Spec.md §1.5 (write). A `PhysRegId` is a `BitStruct` containing `classValue()` and `index()` fields; `rf_read_reg_class[]` and `rf_write_reg_class[]` carry `classValue()` while `rf_read_phys_reg[]` and `rf_write_phys_reg[]` carry `index()`. The `flatIndex()` field is construction-time-only (§3.2) and is not carried on the signal bundle. The `byte_enable` argument (§2.2) defaults to all-1s (full write) and is omitted from the WriteBack signal bundle; wide-partial-write instructions (if any) drive it explicitly via a separate side-band signal.

### 2.1 Read Interface (Issue / Execute → PhysRegFile)

Combinational read. Returns the current `state_*[index]` value in the same cycle the method is invoked. One method invocation per source operand; up to `NumReadPorts` simultaneous invocations per class are supported (multi-ported SRAM model).

| Signal / Method Arg | Width | Direction | Description |
|---------------------|-------|-----------|-------------|
| `readReg(phys_reg_id)` | — | Caller → PhysRegFile | `CalleeIfcCL` method. Returns the data value stored at `phys_reg_id.index()` in the SRAM array selected by `phys_reg_id.classValue()` |
| `phys_reg_id.classValue()` | RegClassWidth (3) | in | Register class selector (see §3.2) — selects SRAM array |
| `phys_reg_id.index()` | log2(NumPhysRegsPerClass) | in | Per-class SRAM row index |
| return value | DataWidth[class] | out | Stored data; for scalar classes (Int, Float, VecElem, CC) = `RegVal` width; for wide classes (Vec, VecPred, Mat) = `MaxDataWidth` |
| `rf_read_ready` (optional) | 1 | PhysRegFile → Caller | Combinational backpressure: asserted when all valid read requests can be serviced by per-class read ports this cycle. **Default configuration: permanently asserted (tied to 1); the IQ structurally prevents port overflow (§5.4) so backpressure is never exercised.** The signal always exists in the `CalleeIfcCL` return channel; "permanently asserted" means the CL model ties it to 1 rather than computing it from per-class port pressure. |

**Read port budget per class:** `ReadPorts[class]` simultaneous combinational reads. **When the optional `rf_read_ready` safety-net signal is implemented**, requests exceeding the per-class port budget cause `rf_read_ready` to deassert and excess reads are rejected (re-issued next cycle). In the default CL model (no safety net), exceeding the budget is a fatal invariant violation prevented structurally by the IQ.

**InvalidRegClass / MiscRegClass read behavior:** `readReg` must never be invoked for these classes in correct operation — the ReadOperand stage gates them at the source (§5.4 structural prevention). A defensive CL/RTL implementation may return zero for invalid-class reads to avoid propagating X values; this matches the gem5 block spec §9.5 defensive recommendation. (gem5 C++ behavior: `getReg()` panics via the `default` arm at `regfile.hh:200-201` (scalar) and `regfile.hh:240` (wide) — `InvalidRegClass` and `MiscRegClass` both reach this arm.) The CL model's structural-prevention invariant is the primary correctness mechanism; the defensive zero-return is secondary.

**Wide register reads (Vec, VecPred, Mat):** For CL modeling, the read method returns the full wide value in one call (`MaxDataWidth`-wide return). A HW implementation may decompose this into a multi-beat protocol (see gem5 spec §2.3); the CL model abstracts this as a single-cycle wide read. The CL-wide-read assumption is valid because the IQ must anyway stall dependent instructions until the full operand is assembled.

### 2.2 Write Interface (Writeback → PhysRegFile)

Registered write. The method buffers the write into `pending_*` (Layer 1); `@update_ff` (Layer 5) commits it to `state_*` at the next clock edge. The written value is **visible to reads starting the next cycle** — no same-cycle bypass.

| Signal / Method Arg | Width | Direction | Description |
|---------------------|-------|-----------|-------------|
| `writeReg_<cls>[w](phys_reg_id, value)` for `w = 0 .. WritePorts[class]-1` | — | Caller → PhysRegFile | Per-port `CalleeIfcCL` methods. Each `writeReg_<cls>[w]` element is hardwired to pending slot `w` (fixed port mapping); no runtime slot parameter. Buffers a write to `pending_*[cls][w]` for commit by `@update_ff` at the next clock edge. |
| `phys_reg_id.classValue()` | RegClassWidth (3) | in | Register class selector — selects SRAM array |
| `phys_reg_id.index()` | log2(NumPhysRegsPerClass) | in | Per-class SRAM row index |
| `value` | DataWidth[class] | in | Data to write |
| `byte_enable` (optional, wide classes and Int) | MaxDataWidth/8 | in | Per-byte write strobe for partial wide-register updates (and for Int on the LoadUnit's split-load partial write, §4.3). Default: all-1s (full write). Other scalar classes ignore this argument. |

**Write port budget per class:** `WritePorts[class]` simultaneous buffered writes per cycle. The Writeback stage must not assert more than `WritePorts[class]` writes to a given class in one cycle. The LoadUnit's split-load partial writes are Int write-port invocations too (LoadUnit §1.2 — bounded by the LoadUnit's per-cycle arrival bound there); the per-cycle Int total (WriteBack's + the LoadUnit's) must fit `WritePorts[Int]`, so `WritePorts[Int]` is re-derived to cover both (the §7 `WritePorts_Int` row carries the sum). The Vec class has the same two-writer shape: the MergeBuffer's direct vector-load writes (its `vrf_partial_write` port — §4.2's third caller; MergeBuffer §1.2) are Vec write-port invocations bounded by the MergeBuffer's own port bound (`LoadPorts`/cycle, through its write queue); the per-cycle Vec total (WriteBack's + the MergeBuffer's) must fit `WritePorts[Vec]`, so `WritePorts[Vec]` is re-derived to cover both (the §7 `WritePorts_Vec` row carries the sum; U-007, RULED 2026-11-22). Multiple writeback slots targeting the **same** `phys_reg_id` in the same cycle is a fatal invariant violation — the Writeback stage enforces prevention at the source.

**`WritePorts[class]` derivation (ADR 0010):** `WritePorts[class]` is derived per-class — not uniformly set to `WritebackWidth` — based on which FU clusters can produce writes to each class. The derivation formula is:

> `WritePorts[class] := WritebackWidth_<class>` (the WriteBack stream; direct streams are added outside it, below)

**Amendment (ADR-0057, landed 2026-11-26):** ADR 0010's original derivation capped each class at the global `WritebackWidth` — `min(WritebackWidth, Σ IssueWidth_c for clusters writing to class)`. ADR-0057 deleted that global as a processing cap and restated the mapping as a producer-bound assertion: the WriteBack stream's per-class bound is the class's own per-class writeback width `WritebackWidth_<class>` (per-class formulas at §7; WriteBack §1.5/§3.2 carry the table). **The class width governs the WriteBack stream only:** a direct partial-write stream that does not ride WriteBack completions (the LoadUnit's Int writes; the MergeBuffer's Vec writes, U-007, RULED 2026-11-22) is added **outside** it at its own port bound — §7's `WritePorts_Int`/`WritePorts_Vec` rows carry the sums. The per-class derivation superseded the round-2 uniform `WritePorts[*] = WritebackWidth` approach (which over-provisioned single-cluster classes such as VecElem/VecPred/Mat and could under-provision multi-cluster classes such as IntReg written by Int+Branch+Mem). See [ADR 0010](../changes/o3_execute/adr/0010-per-class-writeports.md) for the cluster→class mapping table and full rationale, and §7 for the resulting per-class parameter values. The WriteBack → PhysRegFile interface is per-class with a crossbar router that maps completing instructions' destination register classes to the appropriate per-class write ports.

**CB-1 subsumption (round-3 cross-block resolution).** The round-3 M-2 cross-block flag concerned a WriteBack-internal ambiguity: WriteBack §1.5 defines `rf_write_req_valid[WritebackWidth]` (per-dest interpretation, total writes capped at `WritebackWidth`), while WriteBack §3.2 pseudocode iterates `WritebackWidth` instructions × up to `MaxDestRegs` dests (per-instruction interpretation, up to `WritebackWidth × MaxDestRegs` writes/cycle). This ambiguity is **subsumed by the per-class WritePorts decision**: `WritePorts[class]` is capped at `WritebackWidth` per class (the §1.5 per-dest interpretation), so the Writeback stage must not assert more than `WritePorts[class]` writes to a given class per cycle regardless of how WriteBack §3.2 is reconciled. The PhysRegFile assumes the per-dest interpretation (matching WriteBack §1.5); if WriteBack §3.2 is later reconciled to per-instruction semantics, the WriteBack crossbar must still rate-limit per-class writes to `WritePorts[class]`. No PhysRegFile change is required for either interpretation — the per-class cap is the binding constraint. **(Amended 2026-11-26, ADR-0057: the binding per-class cap is now `WritePorts[class] := WritebackWidth_<class>`; the global `WritebackWidth` this paragraph names as the cap no longer exists.)**

**InvalidRegClass / MiscRegClass:** `writeReg` must never be invoked for these classes. The Writeback stage gates them at the source — Misc register data lives in the CSR file (written only at commit via a separate interface), and `InvalidRegClass` writes are no-ops in gem5 but must not reach the PhysRegFile in HW.

**`byte_enable` rationale (gem5 cross-reference):** gem5's `getWritableReg()` (`regfile.hh:244-260`) returns a `void*` pointer into the Vec/VecPred/Mat array for partial wide-register updates (read-modify-write in software). The CL/HW model replaces this non-synthesizable pointer with a per-byte write strobe (`byte_enable`): full-width writeback with `byte_enable = ALL_ONES` is the default; partial writes set only the relevant bytes. Scalar classes (Int, Float, VecElem, CC) use the scalar `setReg(phys_reg, RegVal)` overload (`regfile.hh:263-294`) and always write full-width — `byte_enable` is ignored for them. See gem5 spec §2.3.4.

**Wire width convention:** `byte_enable` is sized uniformly as `MaxDataWidth/8` across all classes (matching gem5 spec §4.3's uniform write-bus width). Scalar classes (Int, Float, VecElem, CC) ignore the upper bits; only the lower `DataWidth[class]/8` bits are meaningful. This avoids a per-class variable-width bus in the writeback routing.

### 2.3 Optional CSR File Interface (Out of Scope — Cross-Reference)

Misc register data is stored in a **separate CSR file**, not in the PhysRegFile. The CSR file is written only at Commit time and read by Execute for CSR-reading instructions. Its interface is defined in the gem5 block spec §6.3 and is **out of scope** for the PhysRegFile CL model. The CL PhysRegFile model does not instantiate or interface with the CSR file.

---

## 3. Internal Data Structures

### 3.1 Per-Class SRAM Arrays

Each renameable register class has a dedicated SRAM array modeled as a **Python list of `Bits`** (stateful storage; written by `@update_ff` from `pending_*`, read combinationally by `readReg`). Reads see `state_*` directly; writes are latched into `pending_*` and committed by `@update_ff`.

| Class | `classValue()` | SRAM Array (`state_*`) | Pending Buffer (`pending_*`) | Data Width | Capacity |
|-------|:---:|--------------------------|------------------------------|------------|----------|
| Integer | 0 | `state_int[N_int]` | `pending_int[WritePorts_Int]` | `IntDataWidth` | `NumPhysIntRegs` |
| Floating-point | 1 | `state_float[N_float]` | `pending_float[WritePorts_Float]` | `FltDataWidth` | `NumPhysFloatRegs` |
| Vector | 2 | `state_vec[N_vec]` | `pending_vec[WritePorts_Vec]` | `VecDataWidth` | `NumPhysVecRegs` |
| Vector-element | 3 | `state_vecelem[N_vecelem]` | `pending_vecelem[WritePorts_VecElem]` | `VecElemDataWidth` | `NumPhysVecElemRegs` |
| Predicate | 4 | `state_vecpred[N_vecpred]` | `pending_vecpred[WritePorts_VecPred]` | `VecPredDataWidth` | `NumPhysVecPredRegs` |
| Matrix | 5 | `state_mat[N_mat]` | `pending_mat[WritePorts_Mat]` | `MatDataWidth` | `NumPhysMatRegs` |
| Condition-code | 6 | `state_cc[N_cc]` | `pending_cc[WritePorts_CC]` | `CCDataWidth` | `NumPhysCCRegs` (may be 0 for RISC-V) |
| Miscellaneous | 7 | **none** | **none** | N/A | No data SRAM — CSR file lives elsewhere |

**`pending_*` buffer sizing (ADR 0010):** each `pending_*` buffer is sized to `WritePorts[class]` entries — the per-class write-port count derived per ADR 0010 as amended by ADR 0057 (e.g., `pending_int[WritePorts_Int]` where `WritePorts_Int = WritebackWidth_Int` (= `NumFUs_Int + DcacheReadPorts + 1`) + the LoadUnit's split-load partial-write bound (LoadUnit §1.2)). The full per-class derivation table and cluster→class mapping are in §7 and [ADR 0010](../changes/o3_execute/adr/0010-per-class-writeports.md). This supersedes the round-2 uniform `pending_*[WritebackWidth]` sizing; the slot count per class now matches the per-class `WritePorts[class]` (see §3.5 for the slot layout).

**Classes with `NumPhysRegs = 0`** (e.g., `NumPhysCCRegs = 0` for RISC-V): the corresponding `state_*` array, `pending_*` buffer, and read/write interfaces are **not instantiated**. When `NumPhysCCRegs = 0` (e.g., RISC-V), the CC class contributes **no entries** to the flat-index space and no SRAM is instantiated. The class ordering is preserved; no bits are allocated.

**CC register class handling (gem5 cross-reference):** The condition-code class is a separate scalar array (`ccRegFile` at `regfile.hh:99`), accessed through the same `classValue()`/`index()` dispatch as the other classes. CC writes go through the scalar `setReg(phys_reg, RegVal)` overload (`regfile.hh:286-287` `ccRegFile.reg(idx) = val`) and always write full-width — `getWritableReg` (`regfile.hh:244-260`) is **not** used for CC. The CL model treats CC identically to Int/Float/VecElem: a scalar `state_cc[]` array, full-width `writeReg`, no `byte_enable`. When `NumPhysCCRegs = 0` (RISC-V), the entire CC array, pending buffer, and ports are omitted as noted above.

### 3.2 PhysRegId Dual-Index Scheme

Each physical register is identified by a `PhysRegId` carrying three derived fields:

| Field | Width | Description |
|-------|-------|-------------|
| `classValue()` | RegClassWidth (3) | `RegClassType` enum — selects SRAM array (0=Int … 7=Misc) |
| `index()` | log2(NumPhysRegs[class]) | Per-class SRAM row index — used by PhysRegFile read/write path |
| `flatIndex()` | log2(totalNumRegs) | Globally unique across all classes — used by Scoreboard and FreeList, **NOT** by the PhysRegFile read/write path |

**Critical HW-implementation note:** The PhysRegFile read/write methods consume only `classValue()` and `index()`. The `flatIndex()` is a construction-time-only value consumed by the Scoreboard and FreeList — it need not be carried on the PhysRegId signal bundle as a separate wire (it is derivable from `(classValue, index)` via the offset table in §3.3).

**No thread-ID field.** The PhysRegFile is thread-agnostic. Thread isolation is provided entirely by per-thread RenameMaps ensuring disjoint physical register allocations.

### 3.3 Flat Index Offset Table

The flat index space is partitioned across classes for Scoreboard bit-vector indexing. The PhysRegFile itself does not use flat indices, but exposes the offset table for cross-block consistency.

| Class | Offset | Count | Flat Index Range |
|-------|--------|-------|------------------|
| IntReg | 0 | `NumPhysIntRegs` | `[0, NumPhysIntRegs - 1]` |
| FloatReg | `NumPhysIntRegs` | `NumPhysFloatRegs` | `[offset, offset + NumPhysFloatRegs - 1]` |
| VecReg | `+ NumPhysFloatRegs` | `NumPhysVecRegs` | `[offset, offset + NumPhysVecRegs - 1]` |
| VecElemReg | `+ NumPhysVecRegs` | `NumPhysVecElemRegs` | `[offset, offset + NumPhysVecElemRegs - 1]` |
| VecPredReg | `+ NumPhysVecElemRegs` | `NumPhysVecPredRegs` | `[offset, offset + NumPhysVecPredRegs - 1]` |
| MatReg | `+ NumPhysVecPredRegs` | `NumPhysMatRegs` | `[offset, offset + NumPhysMatRegs - 1]` |
| CCReg | `+ NumPhysMatRegs` | `NumPhysCCRegs` | `[offset, offset + NumPhysCCRegs - 1]` |
| MiscReg | `+ NumPhysCCRegs` | `NumMiscRegs` | `[offset, offset + NumMiscRegs - 1]` |

`totalNumRegs` = sum of all per-class counts (including Misc, even though Misc has no SRAM). This is the Scoreboard bit-vector length.

### 3.4 RegClassType Enum Encoding

| Value | Class | Renameable | Has SRAM |
|:---:|-------|:---:|:---:|
| 0 | IntReg | ✓ | ✓ |
| 1 | FloatReg | ✓ | ✓ |
| 2 | VecReg | ✓ | ✓ |
| 3 | VecElemReg | ✓ | ✓ |
| 4 | VecPredReg | ✓ | ✓ |
| 5 | MatReg | ✓ | ✓ |
| 6 | CCReg | ✓ | ✓ (unless `NumPhysCCRegs = 0`) |
| 7 | MiscReg | ✗ | ✗ (CSR file, separate) |

### 3.5 Per-Class Pending-Write Slot Layout

Each `pending_*` buffer is a small array of `WritePorts[class]` entries, one per write port. Each entry records:

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | Write pending for this cycle |
| `index` | log2(NumPhysRegs[class]) | Target SRAM row |
| `data` | DataWidth[class] | Data to commit |
| `byte_enable` (wide classes only; stored uniformly) | MaxDataWidth/8 | Per-byte strobe. Matches the §2.2 write-bus width; Int stores the LoadUnit's `byte_enable` on a split-load partial write (§4.3); other scalar classes store `ALL_ONES` and the upper bits are ignored at commit (the commit loop iterates only `DataWidth[cls]/8` bytes — §4.3). |

The `@update_ff` block iterates over all valid `pending_*` entries and writes them to `state_*[index]`. Same-index conflicts within a single cycle are prevented by the Writeback stage invariant (§2.2); the CL model assumes at most one write per SRAM row per cycle.

---

## 4. Functionalities

### 4.1 Read (`readReg`)

**Description:** Combinational read of a physical register value. Invoked by Issue/Execute Phase A for each source operand.

**Trigger:** Caller (IQ/Execute) invokes the `readReg` CalleeIfcCL method.

**Conditional omission:** The `CCReg` case is present only when `NumPhysCCRegs > 0`. When `NumPhysCCRegs = 0` (e.g., RISC-V), the `state_cc`/`pending_cc` arrays and the CC case in the dispatch switch are not instantiated (see §3.1). The same applies to any class with `NumPhysRegs[class] = 0`.

**Pseudo-code:**
```
def readReg(phys_reg_id):
    cls = phys_reg_id.classValue()
    idx = phys_reg_id.index()
    case cls:
        IntReg:    return state_int[idx]
        FloatReg:  return state_float[idx]
        VecReg:    return state_vec[idx]
        VecElemReg:return state_vecelem[idx]
        VecPredReg:return state_vecpred[idx]
        MatReg:    return state_mat[idx]
        CCReg:     return state_cc[idx]
        default:   panic("readReg: invalid class for PhysRegFile read")
```

**Properties:**
- Pure / side-effect-free.
- Returns the value committed by the most recent `@update_ff` (i.e., state as of the start of the current cycle). Writes buffered in `pending_*` this cycle are **not** visible (no bypass — see §5.3).
- Read port budget enforced by caller; the PhysRegFile does not arbitrate.

### 4.2 Write (`writeReg`)

**Description:** Buffers a write for commit at the next clock edge. Invoked by Writeback Phase C for each destination register.

**Trigger:** Caller (Writeback) invokes the `writeReg_<cls>[w]` CalleeIfcCL method for the destination register's writeback slot `w` (one method per port; no runtime slot parameter). **Second caller (LoadUnit, split-load partial write — (B-high) (a), RULED 2026-11-19):** the LoadUnit invokes `writeReg_<cls>[w]` for a split-load half's masked partial write (LoadUnit §1.2 — the `rf_partial_write` call), following the MergeBuffer's `vrf_partial_write` precedent (MergeBuffer §1.2); the PhysRegFile-side writer-caller naming for direct partial-write callers is stated in this section (the neighbor item MergeBuffer §8 #14 recorded is closed by U-007, RULED 2026-11-22). **Third caller (MergeBuffer, vector-load destination writes — U-007, RULED 2026-11-22):** the MergeBuffer invokes `writeReg_<cls>[w]` for the VecReg class directly — its `vrf_partial_write` port (MergeBuffer §1.2) in both forms: the data form (a beat's keyed bytes) and the initialising form (policy-fill ranges: the first-arrival fill, the vacuous fill, the fault re-initialisation, the completion-time restore) — with `byte_enable` = the write's byte-key set and `value` = the scattered `VLENB` data. The MergeBuffer bounds its own stream at its port (≤ `LoadPorts` grants/cycle through its write queue, MergeBuffer §1.2/§2); `WritePorts[Vec]` is derived to carry that stream in addition to WriteBack's (§7).

**Pseudo-code:**
```
# Per-class, per-port method: writeReg_<cls>[w](phys_reg_id, value, byte_enable=ALL_ONES)
# w is the port index, fixed at construction; no runtime slot parameter.
# Fixed port mapping: writeback slot w ↔ pending slot w (no runtime arbitration;
# the Writeback stage structurally guarantees ≤ WritePorts[class] writes/cycle)
def writeReg(phys_reg_id, value, byte_enable=ALL_ONES):   # the [w] element of the class's writeReg_<cls> array; w ∈ [0, WritePorts[class])
    cls = phys_reg_id.classValue()
    idx = phys_reg_id.index()
    pending_*[cls][w].valid       = 1
    pending_*[cls][w].index       = idx
    pending_*[cls][w].data        = value
    pending_*[cls][w].byte_enable = byte_enable   # stored for all classes; meaningful for wide classes and for Int on a split-load partial write (the LoadUnit drives byte_enable; WriteBack's scalar writes use ALL_ONES, ignored at commit — §4.3)
```

**Pending-slot allocation policy:** Fixed port mapping (writeback slot `w` ↔ pending slot `w`). The CL model assumes no port oversubscription (§2.2); runtime arbitration is unnecessary. This maps directly to a fixed wiring of writeback slots to SRAM write ports and is consistent with the structural-prevention approach in §5.4.

**Properties:**
- Side effect is confined to Layer 1 (`pending_*`); the `state_*` SRAM is **not** modified by this method.
- Caller must not exceed `WritePorts[class]` invocations per cycle per class. The LoadUnit's split-load partial writes are Int invocations bounded by the LoadUnit's per-cycle arrival bound (LoadUnit §1.2); the per-cycle Int total (WriteBack's + the LoadUnit's) must fit `WritePorts[Int]`. The MergeBuffer's vector-load writes are Vec invocations bounded by its own port bound (≤ `LoadPorts`/cycle, MergeBuffer §1.2); the per-cycle Vec total (WriteBack's + the MergeBuffer's) must fit `WritePorts[Vec]`.
- Caller must not target the same `(cls, idx)` from two slots in the same cycle.

### 4.3 Commit (`@update_ff`, Layer 5)

**Description:** Commit all valid `pending_*` writes to the `state_*` SRAM at the clock edge. Runs **before** `@update_once` per PyMTL3 CL semantics.

**Conditional omission:** The `CCReg` case is present only when `NumPhysCCRegs > 0`. When `NumPhysCCRegs = 0` (e.g., RISC-V), the `state_cc`/`pending_cc` arrays and the CC case in the dispatch switch are not instantiated (see §3.1). The same applies to any class with `NumPhysRegs[class] = 0`.

**Pseudo-code:**
```
@update_ff
def updl():
    for cls in renameable_classes:
        for slot in range(WritePorts[cls]):
            if pending_*[cls][slot].valid:
                idx = pending_*[cls][slot].index
                if (cls is wide or cls is Int) and byte_enable != ALL_ONES:
                    # Per-byte merge (byte-write strobe)
                    for b in range(DataWidth[cls]/8):
                        if pending_*[cls][slot].byte_enable[b]:
                            state_*[cls][idx].bytes[b] = pending_*[cls][slot].data.bytes[b]
                else:
                    state_*[cls][idx] = pending_*[cls][slot].data
                pending_*[cls][slot].valid = 0     # clear for next cycle
```

**Properties:**
- No interface calls inside `@update_ff` (PyMTL3 rule).
- Single-cycle commit: writes buffered in cycle N are visible to `readReg` in cycle N+1.
- **Value/readiness split (LoadUnit split-load partial write):** a partial write buffers the value at the half's s3; the Scoreboard `setReg` for the uop fires only at the single completion (LoadUnit §3.8) — the value and the readiness are deliberately not simultaneous for a split load (unlike WriteBack's same-cycle `setReg`+`writeReg`, §6.4).
- All `pending_*` valid bits are cleared after commit (one-shot buffering).
- **CL model invariant assertion (round-3 N-2):** the CL model should assert that no two valid `pending_*[cls]` entries share the same `(cls, index)` in a single cycle. This catches WriteBack-stage invariant violations (§2.2) before the silent drop corrupts architectural state (§5.4 port-overflow invariant). Suggested assertion form:
  ```python
  for cls in renameable_classes:
      for w0 in range(WritePorts[cls]):
          if pending_*[cls][w0].valid:
              for w1 in range(w0+1, WritePorts[cls]):
                  if pending_*[cls][w1].valid:
                      assert pending_*[cls][w0].index != pending_*[cls][w1].index
  ```

### 4.4 Reset

**Description:** On reset, all `state_*` SRAM contents are **undefined** (matching real SRAM behavior). The PhysRegFile does **not** provide a content-clear mechanism.

**Reset definition (HW enrichment not in C++):** `rst_n` is active-low, asserted asynchronously, deasserted synchronously to the clock (matching gem5 spec §2.6). The CL `@update_ff` reset block below models the synchronous deassertion phase. gem5 C++ has no reset at all (the `PhysRegFile` class has no `reset()` method, no `rst_n` parameter — `regfile.hh`/`regfile.cc` contain zero reset logic); reset is purely a HW construct the CL spec adds deliberately.

**Reset actions:**
```
on rst_n asserted:
    for cls in renameable_classes:
        for slot in range(WritePorts[cls]):
            pending_*[cls][slot].valid = 0
    # state_*[cls][*] = UNDEFINED — do not read until written
```

**Post-reset initialization (system-level, not in PhysRegFile):**
1. FreeList is populated with all renameable-class PhysRegIds (CPU init firmware).
2. Scoreboard is initialized all-ready (`1`).
3. Architected register initial values are loaded through the normal `writeReg` path before any instruction issues.

The PhysRegFile is always ready to accept reads/writes once reset is deasserted. The system guarantees no read occurs to an unwritten register (Rename marks destinations not-ready; IQ will not issue dependents).

---

## 5. Timing

### 5.1 Read Latency

**Combinational (0-cycle):** `readReg` returns `state_*[idx]` in the same cycle the method is invoked. This matches gem5's synchronous `getReg()` pattern (direct array access) and the CL convention of combinational reads from `state_*`.

A HW implementation may insert 1 or 2 register stages (`RF_READ_LATENCY = 1` or `2`) to ease SRAM access timing for large arrays at high frequencies; the CL model does not model this and assumes the combinational default. If a future RTL conversion requires registered reads, the IQ wakeup→select timing must account for the additional latency.

### 5.2 Write Latency

**1-cycle (registered):** A `writeReg` call in cycle N buffers to `pending_*`; `@update_ff` commits to `state_*` at the cycle N→N+1 edge; the new value is visible to `readReg` starting cycle N+1.

This matches the standard HW register-file model: write commits at the clock edge; reads see the new value next cycle.

**`RF_WRITE_LATENCY > 0` note (HW enrichment not in C++):** The CL model assumes `RF_WRITE_LATENCY = 0` (write buffered in cycle N, committed at the N→N+1 edge, visible at N+1). gem5 C++ has no `RF_WRITE_LATENCY` parameter (writes are instantaneous). If a future RTL conversion uses `RF_WRITE_LATENCY = 1` (input register before the SRAM write), the value commits at N+2. The Scoreboard `setReg` timing must be delayed to match (N+2), otherwise the IQ would wake a dependent that reads stale data. This is a cross-block timing dependency requiring coordinated changes in the Scoreboard spec (see gem5 spec §5.2).

### 5.3 Write→Read Bypass Policy

**No same-cycle bypass (default, HW-friendly).** A `writeReg(phys_reg_id, V)` in cycle N and a `readReg(phys_reg_id)` in the same cycle N returns the **old** value (the value in `state_*` at the start of cycle N). The new value `V` is visible only starting cycle N+1.

**Rationale:**
- This matches a real registered-write SRAM: the write data is captured at the clock edge, and the read SRAM output reflects the pre-edge state during cycle N.
- The Scoreboard's `setReg` (driven by Writeback in cycle N) marks the destination ready in cycle N+1 — so the IQ will not issue a dependent instruction until cycle N+1 at the earliest, by which time the write is visible. Same-cycle bypass is therefore unnecessary for correctness in the normal issue path.
- Avoiding the bypass MUX network (`(MaxWidth × MaxSrcRegs) × WritebackWidth` comparators + priority MUXes) significantly reduces CL model complexity and HW area.

**Value-bypass vs readiness-bypass decomposition (C4 resolution).** gem5 C++ confirms the PhysRegFile has **no value bypass**: `getReg` (`regfile.hh:172-203`) and `setReg` (`regfile.hh:263-294`) are plain `vector::operator[]` accesses — no forwarding MUX, no comparators, no `pending_*`. The same-cycle wakeup→select behavior seen in gem5 comes entirely from a **readiness-bypass** owned by the Scoreboard: `scoreboard.hh:127` flips the readiness bit combinationally, and `inst_queue.cc:1168` flips the IQ shadow scoreboard combinationally inside `wakeDependents`. This is a small bit-array + dependency-graph walk, physically realizable as a combinational CAM+bitflip, and is the Scoreboard's concern — **not** a value path through the PhysRegFile SRAM. See `CONTEXT.md` (Bypass Decomposition) for the canonical statement of this distinction. The PhysRegFile no-bypass position is correct and matches gem5's effective behavior (the producer's write is staged before the consumer's read by the IQ wakeup→select pipeline).

**Optional bypass (not modeled):** A same-cycle write→read value bypass is **not** in the default CL model. The no-bypass position is correct and HW-friendly (see the value-bypass vs readiness-bypass decomposition above). A future RTL conversion requiring back-to-back dependent issue without a 1-cycle bubble could add a combinational forwarding path comparing `pending_*` entries against `readReg` arguments, but this is not recommended unless a specific workload mandates it.

### 5.4 Port Arbitration

**Structural prevention (default).** The IQ select logic must limit per-cycle source-operand reads to `ReadPorts[class]` per class. The Writeback stage must limit per-cycle writes to `WritePorts[class]` per class. The PhysRegFile itself does not perform runtime arbitration.

If a CL testbench deliberately oversubscribes ports, the optional `rf_read_ready` signal deasserts and excess reads are rejected (must be re-issued next cycle). This is a safety net only.

**Port limits are HW enrichment not in C++:** gem5 C++ has no `ReadPorts[class]`/`WritePorts[class]` limits — writes are instantaneous and unbounded in C++ (`setReg` is a direct `vector::operator[]` write). The per-class port budgets, the `pending_*` buffer sizing, and the `rf_read_ready` backpressure signal are HW constructs the CL spec adds deliberately to model a real multi-ported SRAM macro.

**Port overflow invariant:** Exceeding `WritePorts[class]` writes to a given class in a single cycle is a **fatal invariant violation**. The `pending_*` buffer is sized to exactly `WritePorts[class]` entries; overflow would silently drop a writeback and corrupt the architectural state. The Writeback stage structurally prevents this (see §2.2). gem5 spec §4.1/§7.3.2 defines the same overflow as fatal.

### 5.5 Phase Ordering Per Cycle

```
Cycle N:
  Layer 1 (interface calls):  readReg() returns state_* (combinational)
                               writeReg() buffers into pending_* (Layer 1)
  Layer 5 (@update_ff):        commit pending_* → state_*  (runs BEFORE @update_once)
  Layer 3+ (@update_once):     other blocks observe new state_* starting cycle N+1
```

---

## 6. Major Data Flows

### 6.1 Phase A — Operand Read (Issue Stage)

```
IQ selects ready instructions (source operands ready per Scoreboard)
    ↓
Execute Phase A: for each source operand of each issued instruction:
    value = physRegFile.readReg(src_phys_reg_id)     # combinational
    ↓
Pack value into Operands dataclass (e.g., IntAluRROperands)
    ↓
Pass Operands to Phase B (compute)
```

**Key:** All `readReg` calls for an issue group happen in the same cycle. The IQ must ensure the total per-class read count does not exceed `ReadPorts[class]`.

### 6.2 Phase C — Result Write (Writeback Stage)

```
Phase B/B2 completes → Result dataclass ready
    ↓
Writeback Phase C: for each destination register of each completing instruction:
    iq.wakeDependents(dest_phys_reg_id)                    # wakeup, effective N+1
    scoreboard.setReg(dest_phys_reg_id)                    # marks ready, visible N+1
    physRegFile.writeReg(dest_phys_reg_id, result.value)   # buffers to pending_*
    ↓
@update_ff at N→N+1 edge: pending_* commits to state_*
    ↓
Cycle N+1: dependent instructions can issue and readReg returns the new value
```

**Canonical ordering (C5 resolution).** The in-cycle sub-step order is `wakeDependents → setReg → rf_write → wb_rob_update` (the `wb_rob_update` step is outside PhysRegFile scope and is shown for completeness; only the first three are observable from this block). This ordering matches gem5's `wakeDependents`-before-`setReg` sequence at `iew.cc:1407,1416`. The ordering is **non-semantic in CL**: all three operations target independent structures (IQ dependency graph + IQ shadow scoreboard, main Scoreboard bit-array, PhysRegFile SRAM), all buffer to `pending_*` and commit at the `@update_ff` edge, and there is no same-cycle data dependency among them. The canonical order is adopted across PhysRegFile, IEW, and `O3_Execution_Spec` for RTL-converter clarity only.

**Phase C write is a HW adaptation (D1 / ADR 0001).** gem5 C++ writes the PhysRegFile at **EXECUTE** time: `iew.cc:1266` `inst->execute()` writes the regfile via the ExecContext inside `executeInsts()`, and `writebackInsts()` (`iew.cc:1380-1427`) only calls `wakeDependents` + `scoreboard->setReg`. The CL model moves `rf_write` into Phase C (writeback). This is **functionally equivalent** — the value is available next cycle either way (the registered write commits at the clock edge; the dependent instruction reads next cycle once the Scoreboard `setReg` and IQ wakeup have completed at N+1) — and **more HW-friendly**: it consolidates regfile write-port usage to one phase instead of two and groups all writeback mutations together. See [ADR 0001](../changes/o3_execute/adr/0001-phase-c-regfile-write.md) for the full rationale.

**Key:** The Scoreboard `setReg` and the PhysRegFile `writeReg` are invoked in the same cycle (N) by Writeback. Both take effect at the N→N+1 boundary — the Scoreboard bit flips to ready and the SRAM commits the value simultaneously, so a dependent instruction woken in cycle N+1 sees the new value when it reads. This is the no-bypass invariant.

### 6.3 Misc (CSR) Register Flow (Cross-Reference)

CSR-reading instructions (e.g., `CSRRS`) do **not** read from the PhysRegFile. They read from the CSR file via `ThreadContext::readMiscReg()` at execute time. CSR writes occur only at Commit via `ThreadContext::setMiscReg()`. The PhysRegFile is not involved. See gem5 spec §2.4 and §6.3.

### 6.4 Value-Bypass Query (WriteBack → ReadOperand) — ADR 0033

> **Update (ADR o3_execute 0033, 2026-07-23):** Per [ADR 0033](../changes/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) §10 ("Value-bypass hazard + resolution") (Draft, all questions resolved), a new **WriteBack → ReadOperand `bypass_query`** interface is introduced to resolve a value-bypass hazard created by the ADR 0033 ownership split. The PhysRegFile itself is **unchanged** — WriteBack remains the sole writer of PhysRegFile (`rf_write`), and the PhysRegFile still has no same-cycle write→read value bypass (§5.3). The bypass is a small CAM at WriteBack, NOT a combinational path through PhysRegFile SRAM.

**Hazard:** ADR 0033 §10 moves `sb_setReg` (Scoreboard ready-bit) to FU/LSQ, fired at the completion cycle N. But WriteBack's `rf_write` (PhysRegFile value write) **stays with WriteBack** and commits at N+1 (buffered through WriteBack's pending-WB queue). So the Scoreboard marks the dest ready at N, a consumer can be woken and issue at N+1, but `readReg` from the PhysRegFile at N+1 would return the **stale** pre-write value (the `rf_write` commits at the N+1→N+2 edge, visible at N+2).

**Resolution — `bypass_query` CalleeIfcCL (ReadOperand → WriteBack):**

```
bypass_query(phys_reg_flat: int) -> (hit: bool, value: int)
```

WriteBack exposes a combinational query interface over its `state_completion_buf` (the pending-write buffer holding completed-but-not-yet-committed `rf_write` values). ReadOperand queries this interface **before** reading the PhysRegFile:

```
def read_operand_value(src_phys_reg):
    (hit, value) = writeback.bypass_query(src_phys_reg.flatIndex())
    if hit:
        return value                       # bypassed value from WriteBack's pending buffer
    else:
        return physRegFile.readReg(src_phys_reg)   # normal PhysRegFile read
```

If `hit` (the producing instruction's completion is in WriteBack's pending buffer), ReadOperand uses the bypassed value; otherwise it reads PhysRegFile normally.

**This is NOT the PhysRegFile SRAM value-bypass rejected in `CONTEXT.md` (Bypass Decomposition).** The rejected bypass was a combinational forwarding MUX *inside* the PhysRegFile SRAM (`pending_*` compare against `readReg` arguments — the `(MaxWidth × MaxSrcRegs) × WritebackWidth` comparator network, §5.3 "Optional bypass (not modeled)"). The `bypass_query` interface is instead a small CAM lookup at WriteBack over its own `state_completion_buf`; the PhysRegFile read path is untouched and remains no-bypass. The Scoreboard's readiness-bypass (§5.3 "Value-bypass vs readiness-bypass decomposition") is also unchanged.

**Ownership note (ADR 0033 §10, do not misread):** only `sb_setReg` moves to FU/LSQ. `rf_write` (PhysRegFile value write) **stays with WriteBack** (committed at N+1). The `bypass_query` interface lives on WriteBack (the owner of `state_completion_buf`), queried by ReadOperand. See also Scoreboard_Block_Spec.md §1.1 and WriteBack_Block_Spec.md for the matching notices.

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `NumPhysIntRegs` | 256 | Integer physical register count (SRAM depth) |
| `NumPhysFloatRegs` | 256 | Floating-point physical register count |
| `NumPhysVecRegs` | 128 | Vector physical register count |
| `NumPhysVecElemRegs` | `NumPhysVecRegs × ElemsPerVec` | Vector-element count (derived; see gem5 spec §2.2) |
| `NumPhysVecPredRegs` | 32 | Predicate physical register count |
| `NumPhysMatRegs` | 2 | Matrix physical register count |
| `NumPhysCCRegs` | 0 (RISC-V) / 64 (other) | CC physical register count; 0 ⇒ no CC SRAM instantiated |
| `NumMiscRegs` | ISA-defined (256–1024) | Misc count for flat-index layout only; **no SRAM in PhysRegFile** |
| `IntDataWidth` | 64 | Integer register data width (`RegVal`) |
| `FltDataWidth` | 64 | Float register data width (`RegVal`) |
| `VecDataWidth` | 512–2048 | Vector register data width (ISA-specific) |
| `VecElemDataWidth` | 64 | Vector-element data width (`RegVal`) |
| `VecPredDataWidth` | 256–512 | Predicate register data width |
| `MatDataWidth` | 512–4096 | Matrix register data width |
| `CCDataWidth` | 64 | Condition-code data width (`RegVal`) |
| `MaxDataWidth` | max of above | Widest class; sizes wide return/buffer widths |
| `RegClassWidth` | 3 | `classValue()` field width (8 classes) |
| `PhysRegIdWidth` | `RegClassWidth + log2(MaxPhysRegsPerClass)` | `classValue()` + `index()` field bundle (no flat-index wire) |
| `ReadPorts_Int` | `IssueWidth × MaxIntSrcPerInst` | Integer read ports (typical: 8 for 4-wide) |
| `ReadPorts_Float` | `IssueWidth × MaxFltSrcPerInst` | Float read ports |
| `ReadPorts_Vec` | `IssueWidth × MaxVecSrcPerInst` | Vector read ports (typical: 2–4) |
| `ReadPorts_VecElem` | shares Vec or `IssueWidth × 1` | VecElem read ports |
| `ReadPorts_VecPred` | `IssueWidth × 1` | Predicate read ports |
| `ReadPorts_Mat` | `IssueWidth × 1` | Matrix read ports |
| `ReadPorts_CC` | `IssueWidth × 1` | CC read ports |
| `WritePorts_Int` | `WritebackWidth_Int` (= `NumFUs_Int + DcacheReadPorts + 1`) + the LoadUnit's split-load partial-write bound (LoadUnit §1.2) | Integer write ports (ADR 0010 as amended by ADR 0057; written by Int/Branch/Mem clusters via WriteBack, plus the LoadUnit's split-load partial writes) |
| `WritePorts_Float` | `WritebackWidth_Float` (= `NumFUs_Float + DcacheReadPorts`) | Float write ports (ADR 0010 as amended by ADR 0057; written by Float/Mem clusters) |
| `WritePorts_Vec` | `WritebackWidth_Vec` (= `NumFUs_Vector + VLoadPorts`) + `LoadPorts` | Vector write ports (ADR 0010 as amended by ADR 0057; written by Vector/Mem clusters via WriteBack, **plus the MergeBuffer's direct vector-load write stream at its port bound `LoadPorts` (MergeBuffer §1.2; LSQv2 Block §2.3) — U-007, RULED 2026-11-22**) |
| `WritePorts_VecElem` | `IssueWidth_Vector` | VecElem write ports (ADR 0010 as amended by ADR 0057; written by Vector cluster only) |
| `WritePorts_VecPred` | `IssueWidth_Vector` | Predicate write ports (ADR 0010 as amended by ADR 0057; written by Vector cluster only) |
| `WritePorts_Mat` | `IssueWidth_Vector` | Matrix write ports (ADR 0010 as amended by ADR 0057; written by Vector cluster only) |
| `WritePorts_CC` | 0 for RISC-V | CC write ports (ADR 0010 as amended by ADR 0057; written by Int/Float clusters; 0 for RISC-V) |
| `IssueWidth` (`MaxWidth`) | 4 | Max instructions issued per cycle (read port budget driver) |
| `MaxSrcRegs` | 3 | Max source operands per instruction |
| ~~`WritebackWidth`~~ | — | **DELETED as a global processing cap (ADR-0057, landed 2026-11-26)** — superseded by the per-class `WritebackWidth_<class>` widths (WriteBack §3.2); per-class PRF ports are the `WritePorts_*` rows above |
| `RF_READ_LATENCY` | 0 (CL default) | CL models combinational read. HW may use 1 or 2; see §5.1 |
| `RF_WRITE_LATENCY` | 0 (commit at next edge) | CL `@update_ff` model is single-cycle commit. HW may register input (1); see §5.2 |
| `WIDE_REGISTER_MODE` | `WIDE_BUS` (CL) | CL abstracts wide read/write as single-cycle. HW may use `MULTI_BEAT` or `DEDICATED_PORT`; see gem5 spec §2.3 |
| `MaxThreads` | 1 | Not used by PhysRegFile logic (thread-agnostic — see §1, §3.2); listed for parameter-table completeness. A multi-threaded CL model would share this PhysRegFile unchanged but must revisit write-port oversubscription prevention. |
| `RF_BACKPRESSURE_MODE` | `SINGLE_BIT` | Single `rf_read_ready` signal (default); see §2.1 |
| `RF_DEDUP_READS` | `TRUE` | Two source operands reading the same `(cls, idx)` share one SRAM read port. **(Dedup is performed by the IQ select logic, not by the PhysRegFile; listed here for parameter-table completeness because it affects effective read-port pressure.)** |

**Per-class WritePorts derivation (ADR 0010, decision B; as amended by ADR 0057, landed 2026-11-26).** Round 2 set all classes to a uniform `WritePorts[*] = WritebackWidth`. Round 3 replaced this with a per-class derivation capped at the global `WritebackWidth`; ADR-0057 deleted that global cap and restated the WriteBack stream's bound as the class's own per-class writeback width:

> `WritePorts[class] := WritebackWidth_<class>` (the WriteBack stream; direct streams are added outside it, below)

| Class | Writing Clusters | `WritePorts[class]` |
|-------|------------------|----------------------|
| IntReg | Int, Branch, Mem | `WritebackWidth_Int` (= `NumFUs_Int + DcacheReadPorts + 1`) |
| FloatReg | Float, Mem | `WritebackWidth_Float` (= `NumFUs_Float + DcacheReadPorts`) |
| VecReg | Vector, Mem (via WriteBack) + the MergeBuffer's direct stream | `WritebackWidth_Vec` (= `NumFUs_Vector + VLoadPorts`) + `LoadPorts` (the MergeBuffer stream, U-007) |
| CCReg | Int, Float | 0 for RISC-V |
| VecElem | Vector | `IssueWidth_Vector` |
| VecPred | Vector | `IssueWidth_Vector` |
| Mat | Vector | `IssueWidth_Vector` |

**The class width governs the WriteBack stream only:** a direct partial-write stream that does not ride WriteBack completions (the LoadUnit's Int writes; the MergeBuffer's Vec writes, U-007, RULED 2026-11-22) is added **outside** it at its own port bound — the table above carries the sums. This supersedes the round-2 uniform derivation (which over-provisioned single-cluster classes such as VecElem/VecPred/Mat and could under-provision multi-cluster classes such as IntReg written by Int+Branch+Mem). The WriteBack → PhysRegFile interface is per-class with a crossbar router that maps completing instructions' destination register classes to the appropriate per-class write ports. Classes with `NumPhysRegs = 0` (e.g., CCReg for RISC-V) get `WritePorts = 0` — no ports instantiated. See [ADR 0010](../changes/o3_execute/adr/0010-per-class-writeports.md) for the full rationale and alternatives considered.

---

## 8. Consistency with Top-Level Spec

This CL block spec is consistent with [O3_Execution_Spec.md](O3_Execution_Spec.md):

- **§2.6 (PhysRegFile Storage Organization):** per-class SRAM arrays, dual-index `PhysRegId` (`index()` / `flatIndex()` / `classValue()`), thread-agnostic shared pool — all reflected in §3.
- **§3.4 (Writeback Flow):** Writeback Phase C uses the canonical sub-step order `wakeDependents → setReg → rf_write` (Phase C placement of `rf_write` is a HW adaptation per ADR 0001) — reflected in §6.2.
- **§3.6 (PhysRegFile Read/Write Flow):** read uses `classValue()` to select array + `index()` to address; purely storage with no speculation/sequence/stage notion — reflected in §1, §4.
- **§5.4 (Instruction Completion / Writeback):** Phase C writes result to PhysRegFile and updates Scoreboard — reflected in §6.2.

The PhysRegFile's only callers are Issue/Execute (read, Phase A) and Writeback (write, Phase C), as required by the top-level spec. No interfaces are invented beyond these.
