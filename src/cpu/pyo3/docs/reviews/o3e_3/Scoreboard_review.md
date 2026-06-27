# Scoreboard CL Block Spec — Review Report

**Reviewer:** Automated review (o3e_3)  
**Date:** 2025-04-26  
**CL Spec:** `block_spec_cl/Scoreboard_Block_Spec.md`  
**gem5 Spec:** `block_spec_gem5/Scoreboard_Block_Spec.md`  
**Upper-level:** `block_spec_cl/O3_Execution_Spec.md`  
**Context:** `changes/o3_execute/CONTEXT.md`  
**ADR:** `changes/o3_execute/adr/0001-phase-c-regfile-write.md`  
**Sibling specs:** `block_spec_cl/IQ_Block_Spec.md`, `block_spec_cl/WriteBack_Block_Spec.md`  
**C++ reference:** `src/cpu/o3/scoreboard.hh`, `src/cpu/o3/scoreboard.cc`, `src/cpu/o3/rename.cc`, `src/cpu/o3/iew.cc`

---

## Overall Assessment

The Scoreboard CL block spec is **well-structured, detailed, and largely correct**. It correctly models the Scoreboard as a flat bit-vector with 1=ready/0=busy convention, covers all three gem5 operations (`setReg`, `unsetReg`, `getReg`), adds the `setRegSquash` variant for squash recovery (a necessary CL/RTL distinction not present in the single-method gem5 C++ API), properly documents the `isAlwaysReady` bypass, and correctly states that the IQ does not query the main Scoreboard. The initial all-1s reset state, SMT thread-agnostic design, and write-port arbitration priority (squash > unset > wb-set) are all correct and consistent with gem5.

However, there is one **significant inconsistency** regarding `setReg` (WriteBack) same-cycle bypass semantics that contradicts CONTEXT.md and the WriteBack spec, plus several moderate/minor issues in HW-friendliness description, lifecycle example accuracy, and conciseness.

**Grade: B+** — solid spec with one notable correctness/consistency issue to resolve.

---

## Issues Found

### Issue 1: setReg (WriteBack) same-cycle bypass contradicts CONTEXT.md and WriteBack spec

**Severity: Medium** — inter-spec inconsistency; could lead to microarchitectural mismatch between CL model and intended hardware behavior.

**Location:**  
- CL spec §1.1 (line 20): `setReg(phys_reg)` from Writeback → "Same-cycle bypass to getReg: **No**"  
- CL spec §3.4 (line 146): "`getReg` does **not** consult `pending_wb_set` — writeback takes effect next cycle (read-before-write for cross-stage accesses)."  
- CL spec §4.4 (line 202): "`pending_wb_set` is **not** bypassed, so Rename reads in cycle N observe the pre-cycle `state_*` value for writeback sources (correct read-before-write behavior)."  
- CL spec §4.6 lifecycle example (line 237): "IQ wakeup (driven by IEW wakeDependents on the IQ shadow, not the Scoreboard) fires in N+4" while state_* commits in N+5.

**Contradicts:**  
- **CONTEXT.md line 10:** "Readiness-bypass: The Scoreboard's combinational `setReg` flips a readiness bit within the same cycle, enabling same-cycle wakeup→select. This is a small bit-array flip, physically realizable. Owned by the Scoreboard, NOT the PhysRegFile."  
- **WriteBack_Block_Spec.md line 89:** "Same-cycle wakeup is via Scoreboard `setReg` (readiness-bypass), NOT via PhysRegFile value-bypass."  
- **WriteBack_Block_Spec.md line 311:** "Same-cycle wakeup (when `IQ_WAKE_SELECT_CYCLES = 1`) is via Scoreboard readiness-bypass, NOT PhysRegFile value-bypass."

**Analysis:**  
The CL spec correctly implements same-cycle bypass for `setRegSquash` (squash recovery) and `unsetReg` (intra-group RAW), but explicitly omits it for `setReg` from WriteBack. Since (a) the IQ does not query the main Scoreboard (it uses `wb_wake_seqnum` → internal shadow), and (b) Rename is the only reader of `getReg`, the practical impact is that Rename sees writeback results with 1-cycle delay. In gem5 C++, `scoreboard->setReg()` writes immediately to `regScoreBoard[idx] = true` (`scoreboard.hh:127`), and Rename's `scoreboard->getReg()` later in the same tick sees the updated value (`rename.cc:1099` runs after `iew.cc:1416` within a tick).

The WriteBack spec explicitly labels both `IQ.wakeDependents` and `Scoreboard.setReg` as "[critical path — readiness-bypass]" (line 554-555). While the IQ uses direct `wb_wake_seqnum` for wakeup (not Scoreboard reads), the Scoreboard's combinational `setReg` bypass to Rename's `getReg` enables back-to-back producer→consumer rename in the same cycle, which is what CONTEXT calls "same-cycle wakeup→select" from the Rename→dispatch perspective.

**Suggested fix:** Add `pending_wb_set` to the `getReg` bypass logic, following the same pattern as `pending_sq_set`:

```python
# In getReg() combinational read:
wb_bypass = OR_j( pending_wb_set[j].valid
                  && (pending_wb_set[j].idx == idx) )
return (state_regScoreBoard[idx] | sq_bypass | wb_bypass) & ~unset_bypass
```

And add a scheduling constraint:
```
s.add_constraints( M(setReg) < M(getReg) )
```

Update §1.1 line 20 to indicate "Yes (readiness-bypass)" for setReg, and update §4.4 to explain that wb_setReg IS combinationally forwarded to getReg (enabling same-cycle Rename visibility of writeback results, matching gem5's atomic ordering). The priority in §3.5 already correctly handles the case where wb_set and unset target the same register (unset wins, priority 2 > 3).

---

### Issue 2: Lifecycle example (§4.6) has incorrect cycle-N getReg return value

**Severity: Low** — diagram error; does not affect functional specification.

**Location:** CL spec §4.6 (lines 216-237), specifically line 234:

> "Cycle N: Rename calls `unsetReg(p12)` → buffered in `pending_unset`. Same-cycle Rename `getReg` for p12 still returns old `state_*` = 1 (read-before-write)"

**Problem:** The example shows `unsetReg(p12)` for a destination register p12, then claims a same-cycle `getReg(p12)` returns 1. But within the same instruction, Rename reads SOURCES before unsetting DESTINATIONS (`rename.cc:744-746` sequential loop: `renameSrcRegs` → `renameDestRegs`). A destination register p12 would not be read as a source by the SAME instruction that writes it (except for special cases like x0 in RISC-V). The `getReg(p12)` returning 1 would be for a DIFFERENT instruction's source, which reads p12 (an older mapping of some architectural register), not p12 as a fresh destination.

More importantly, the example says "getReg(p12) → src→1 (dep)" meaning "source returns 1 (ready), dependency." If a source returns 1 (ready), there is NO dependency to register — the IQ would NOT register a dependency for a ready source. The text on line 235 then says "the IQ reads `iqii_src_ready[]` (carried from Rename's cycle-N `getReg`, which returned 1) — but the IQ's own `regScoreboard` shadow is updated by `addToProducers` to mark p12 as a producer, registering the dependency." This is contradictory: if the source is ready (iqii_src_ready = 1), the IQ skips dependency registration per IQ spec §5.3 line 476: `if src_ready[i]: continue  # Rename said ready; skip`.

The example appears to confuse two different cases:
- **Case A (producer):** `unsetReg(p12)` marks p12 busy for the producing instruction's destination.
- **Case B (consumer):** A CONSUMER instruction's source that reads p12 should return 0 (busy), triggering dependency registration.

In the example, Rename calls `unsetReg(p12)` for the producer's dest, then later in the same rename group a consumer reads p12 as a source. Due to the `pending_unset` bypass (§3.4 line 141-143), `getReg(p12)` for the consumer should return `(1 | 0) & ~1 = 0` (busy), NOT 1. The diagram shows "src→1 (dep)" which is wrong — it should show "src→0 (busy)" for the consumer.

**Wait — re-examining:** The diagram shows `getReg(p12)` being called for p12, but it's ambiguous which instruction it's for. If it's the SAME instruction's source reading p12 before unsetReg of its own dest p12, that's unusual (self-dependency on x0/zero reg). If it's a CONSUMER later in the same group, pending_unset bypass makes it return 0. The diagram should clarify this.

**Suggested fix:** Correct the lifecycle example to show a producer-consumer pair within the same rename group. After `unsetReg(p12)` for the producer, a consumer's `getReg(p12)` should return 0 via the `pending_unset` bypass, correctly triggering dependency registration. The diagram should show "Rename src→0 (busy, dep)" not "src→1 (dep)".

---

### Issue 3: `NumWritePorts` description is slightly misleading

**Severity: Low** — terminology clarification.

**Location:** CL spec §7 (line 331):

> `NumWritePorts` | 1 (after priority mux) | Single committed write port per entry; 3 input sources arbitrated.

**Problem:** Describing this as "1 write port per entry" is confusing. In hardware, each entry has a write-enable, but the arbitration is per-entry across all pending slots. A more accurate description would clarify that the 3 write sources (squash/unset/wb) are muxed per-entry to produce a single write-enable + write-data per bit. The structure is a multi-write-port register file that arbitrates per-entry (i.e., 3 write ports with a priority mux reducing to 1 committed value per entry per cycle).

**Suggested fix:** Change description to: "Per-entry priority mux across 3 write sources (squash/unset/wb). Physically implemented as 3 write ports with a per-entry priority encoder; only the highest-priority write updates the bit. Total write-port budget: up to `SquashWidth×MaxDestRegs + MaxRenameWidth×MaxDestRegs + wbWidth×MaxDestRegs` concurrent writes to different entries, with same-entry conflicts resolved by priority."

---

### Issue 4: `is_always_ready` LUT described as per-physical-register but implemented per-class in gem5 (for RISC-V)

**Severity: Low** — spec is forward-looking but should note the ISA dependency.

**Location:** CL spec §2.3 (line 89):

> `is_always_ready[NumPhysRegs]` | `Bits1` ROM | `1` for serializing registers (default: all misc regs; ISA overrides may clear specific misc regs).

**Analysis:** The gem5 spec (§7.2-7.3, lines 860-877) explains that for RISC-V/x86 (default `serializing()` = `!isRenameable()`), a per-class check suffices. Only ARM requires per-misc-register granularity. The CL spec correctly allows per-register granularity via the ROM, which covers all ISAs, but it's worth noting that for the primary RISC-V target this reduces to a per-class check. The current spec is correct but slightly over-engineered for RISC-V.

This is NOT a bug — the per-register ROM approach is correct and ISA-generic. No fix required, but a note about the RISC-V optimization (per-class check is sufficient) would improve conciseness.

---

### Issue 5: Missing cross-reference to WriteBack spec § number

**Severity: Nit** — documentation reference accuracy.

**Location:** CL spec §1.6 (line 93, in WriteBack spec):

> See [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) §3.7 and §4.5 for port arbitration priority.

**Problem:** The Scoreboard CL spec does not have a §3.7 — §3 goes from §3.6 (Reset) directly to §4 (Timing). The arbitration is in §3.5. The reference "§3.7" appears to be a stale section number.

Wait — this reference is in the WriteBack spec, not the Scoreboard spec itself. Let me note this is a cross-spec reference issue in WriteBack, not in Scoreboard. The Scoreboard spec's write-port arbitration IS in §3.5 (correct). The WriteBack spec incorrectly references §3.7. This is a sibling spec issue but worth noting in this review.

**Suggested fix:** Fix WriteBack_Block_Spec.md to reference §3.5 instead of §3.7.

---

### Issue 6: `pending_*` buffers as "combinational wires" — HW implementation should clarify

**Severity: Low** — CL-to-RTL mapping clarity.

**Location:** CL spec §2.2 (line 73):

> Fixed-size per-slot buffers, populated by the write `CalleeIfcCL` methods and consumed by `@update_ff`.

And §4.1 (line 188):

> `pending_*` variables are **combinational wires** written by `CalleeIfcCL` methods (Layer 1) with `=` and **cleared by `@update_ff`** (Layer 5) to their construct-time initial values after the commit pass — not state registers and not defaulted by `@update_once`.

**Analysis:** Describing `pending_*` as "combinational wires" that are "cleared by @update_ff" is a CL modeling convention (representing method-call inputs that are valid for one cycle). In actual hardware, these are simply the method-call input ports (valid + index) connected directly to the write-port arbitration logic. They are not "buffers" in the storage sense — they are wires from the caller to the Scoreboard's write-port mux. The term "pending write buffer" could be misinterpreted as a storage element or queue (like a FIFO), when they're really just the combinational write-port inputs.

The spec does partially clarify this at line 83: "Slot allocation is positional, not dynamic... Each `pending_*` slot is statically indexed by the method-call argument position... there is no runtime free-list; the caller-to-slot mapping is a fixed wiring." This is correct. However, calling them "buffers" in §2.2 may cause confusion.

**Suggested fix:** Rename "Pending Write Buffers" (§2.2) to "Write-Port Inputs (per-slot)" or "Combinational Write Inputs" to better reflect that they are wires, not storage. Or simply clarify in §2.2 that "buffers" refers to the CL method-call buffering (Layer 1 → Layer 5 handoff), not a hardware storage buffer.

---

### Issue 7: `MaxDispatchWidth` parameter is unused/deprecated

**Severity: Nit** — parameter table cleanup.

**Location:** CL spec §7 (line 324):

> `MaxDispatchWidth` | 4–8 | Instructions dispatched per cycle (no longer an SB read-port driver; `NumIQReadPorts = 0`).

**Problem:** This parameter is listed but explicitly noted as "no longer an SB read-port driver." Since `NumIQReadPorts = 0` (line 330, correctly), `MaxDispatchWidth` is not used by the Scoreboard at all. It's a Dispatch/IQ parameter, not a Scoreboard parameter.

**Suggested fix:** Remove `MaxDispatchWidth` from the Scoreboard parameter table, or note it as a reference parameter from Dispatch (not consumed by Scoreboard logic).

---

## Criteria Assessment

### 1. Coverage ✅ (with minor notes)

All gem5 Scoreboard functionality is covered:
- **Flat bit-vector organization:** §2.1 correctly describes the contiguous flat layout with `flatIndex()` indexing across all 8 register classes (Int, Float, Vec, VecElem, VecPred, Mat, CC, Misc), consistent with RenameMap and FreeList CL specs. ✅
- **`setReg`/`unsetReg`/`getReg` operations:** §3.1-3.4 cover all three gem5 methods, plus `setRegSquash` as a distinguished variant for CL/RTL (separated by caller, bandwidth, and bypass behavior). ✅
- **Lifecycle:** §5.1 documents the Free→Busy→Ready→Free lifecycle, including squash-recovery reversal. ✅
- **`isAlwaysReady` bypass:** §1.4 and §2.3 correctly cover the serializing-register short-circuit, matching `scoreboard.hh:97-102,114-119,134-139`. ✅
- **Initial state:** §2.1, §3.5, §3.6 correctly specify all-1s reset, matching `scoreboard.cc:40` (`regScoreBoard(_numPhysicalRegs, true)`). ✅
- **WAW hazard detection:** §1.2 correctly documents the Rename-only misc-reg WAW read, matching `rename.cc:1195-1201`. ✅
- **SMT:** §2.1 correctly describes the thread-agnostic shared structure. ✅

Notable additions beyond gem5 spec: write-port arbitration priority (§3.5), same-cycle bypass logic (§4.4), CL layer mapping (§4.1), and bandwidth parameterization (§7) — all necessary for CL/RTL modeling.

### 2. Correctness ⚠️ (one issue)

- **`setReg` from WriteBack:** Correctly identified as marking ready (1). However, the spec makes this a *registered* write (visible next cycle) with no same-cycle bypass (lines 20, 146, 202), contradicting CONTEXT.md line 10 which states that `setReg` is combinational for readiness-bypass. The IQ wakeup path is correctly identified as NOT going through Scoreboard reads (line 237; IQ uses `wb_wake_seqnum` direct path per IQ spec §3.10 and §2.3), but the Rename `getReg` path should see wb_setReg combinationally for back-to-back rename to work correctly per gem5 semantics and CONTEXT. **See Issue 1.** ⚠️
- **`unsetReg` from Rename:** Correctly marks busy (0) at allocation. Same-cycle bypass to `getReg` correctly implemented via AND-NOT of `pending_unset` hits (line 143), enabling intra-group RAW dependency detection. ✅
- **`getReg` from Rename:** Correctly queries readiness with combinational response. Bypasses for `pending_sq_set` and `pending_unset` are correct. ❌ Missing bypass for `pending_wb_set` (see Issue 1).
- **Initial state all 1s:** Correct (line 53, 67, 157, 175). Free registers are ready. ✅
- **IQ does NOT query main Scoreboard:** Correctly stated (line 7; IQ spec §3.10 line 201 confirms). The IQ uses Rename-propagated `iqii_src_ready[]` and its own internal `regScoreboard` shadow. ✅
- **`setRegSquash` for fixed-mapping registers:** Correctly described (line 21, matching gem5 comment at `rename.cc:971-975`). ✅
- **Write-port arbitration priority (squash > unset > wb):** Correct priority rationale (line 171). ✅

### 3. Consistency ✅ (mostly)

- **`flatIndex()` indexing:** §2.1 uses contiguous per-class ranges consistent with O3_Execution_Spec §2.7, RenameMap spec, and FreeList spec. ✅
- **1=ready, 0=busy convention:** Consistently applied throughout (lines 53, 67, 143, 291, etc.). ✅
- **`setReg` from WriteBack (Phase C), `unsetReg` from Rename:** Correct caller assignment matching O3_Execution_Spec §2.7 (lines 213-215) and gem5 C++ (`rename.cc:1139` for unsetReg, `iew.cc:1416` for setReg). ✅
- **NO value tracking:** Correctly states that Scoreboard tracks readiness only (line 7: "holds one ready-bit per physical register"), not values. Values are in PhysRegFile. ✅
- **ADR 0001 compliance:** The canonical Phase C ordering `wakeDependents → setReg → rf_write` is consistent between WriteBack spec (line 272) and Scoreboard's position as a shared resource. ✅
- **Register classes:** 8 classes (Int, Float, Vec, VecElem, VecPred, Mat, CC, Misc) match RenameMap spec §1 (lines 25-32) and FreeList spec §1.2 (lines 37-44). ✅
- **Issue 1 (setReg bypass):** Inconsistent with CONTEXT.md and WriteBack spec as noted above. ⚠️

### 4. HW-friendliness ✅

The spec describes a simple hardware structure:
- Flat bit-vector with per-entry write-enable (§2.1, line 53). ✅
- Set/clear/test operations map directly to hardware: set=OR-mask, clear=AND-mask, test=direct read. ✅
- Priority mux per entry (§3.5) is standard for multi-write-port register files. ✅
- Same-cycle bypass via parallel index comparison (§3.4) is a small mux (comparing across ~16-32 slots maximum), not a CAM in the traditional sense — correctly modeled as OR-reduction of equality comparisons. ✅
- Storage is small: `NumPhysRegs` bits ≈ 32-84 bytes (line 333). ✅
- `is_always_ready` is a ROM LUT (line 89), which is efficient. ✅
- Banking suggestion for wide configurations (line 333) is appropriate. ✅

One minor concern: the `pending_*` slot description (§2.2) could be misinterpreted as requiring CAM-like associative buffers, but line 83 correctly clarifies they are positionally-mapped fixed wires. The `getReg` bypass logic (line 137-143) uses parallel comparison across all slots, which is a mux structure (O(slots) comparators), not a CAM. This is HW-appropriate.

### 5. Conciseness ✅ (minor nits)

- No legacy functions or interfaces present. The gem5 `Scoreboard` C++ class only has 3 methods (`getReg`, `setReg`, `unsetReg`); the CL spec adds `setRegSquash` (justified by different caller/bypass/timing semantics) and `reset` (standard hardware signal). ✅
- No change history or revision log embedded in the spec. ✅
- Spec is well-organized with clear sections. ✅
- Minor verbosity: §4.6 lifecycle example is somewhat lengthy; §4.1 CL layer mapping includes PyMTL3-specific implementation details that could be considered "CL boilerplate" but are appropriate for a CL spec. ✅
- Minor cleanup opportunities: unused `MaxDispatchWidth` parameter (Issue 7), potentially confusing "buffer" terminology (Issue 6).

---

## Summary Table

| # | Issue | Severity | Location |
|---|-------|----------|----------|
| 1 | `setReg` (WB) same-cycle bypass contradicts CONTEXT.md and WriteBack spec | Medium | §1.1 line 20, §3.4 line 146, §4.4 line 202 |
| 2 | Lifecycle example §4.6 has incorrect getReg return value for consumer | Low | §4.6 lines 227-235 |
| 3 | `NumWritePorts` "1 per entry" description is misleading | Low | §7 line 331 |
| 4 | `is_always_ready` per-register LUT vs per-class RISC-V optimization note | Low | §2.3 line 89 |
| 5 | WriteBack spec references §3.7 (doesn't exist); should be §3.5 | Nit | Cross-ref in WriteBack spec line 93 |
| 6 | "Pending Write Buffers" terminology may suggest hardware FIFOs | Low | §2.2 line 71-83 |
| 7 | `MaxDispatchWidth` parameter unused by Scoreboard | Nit | §7 line 324 |

---

## Positive Highlights

1. **Excellent `isAlwaysReady` coverage:** The spec correctly handles the serializing-register bypass (§1.4, §2.3), including WAW hazard detection for non-serializing misc regs (§1.2), which is a subtle gem5 behavior.
2. **SMT thread-agnostic design:** §2.1 correctly identifies that thread isolation is via FreeList/RenameMap, not Scoreboard partitioning, matching gem5's single `std::vector<bool>`.
3. **Clear CL layer mapping:** §4.1 provides a precise PyMTL3 CL implementation guide (Layer 1 vs Layer 5, `=` vs `<<=`, constraint ordering).
4. **Per-entry FSM:** §6 correctly models each register as an independent 2-state machine, with `setRegSquash` as an additional busy→ready transition.
5. **Write-port arbitration rationale:** §3.5 provides clear justification for the priority order, including why squash overrides everything.
6. **Correct IQ separation:** The spec consistently and correctly states that the IQ does NOT query the main Scoreboard, properly citing the IQ spec.
