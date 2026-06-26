# PhysRegFile CL Block Spec — Review (o3e_2)

> **CL spec:** `src/cpu/pyo3/docs/block_spec_cl/PhysRegFile_Block_Spec.md` (410 lines)
> **gem5 spec:** `src/cpu/pyo3/docs/block_spec_gem5/PhysRegFile_Block_Spec.md`
> **Upper-level spec:** `src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`
> **C++ reference:** `src/cpu/o3/regfile.hh`, `src/cpu/o3/regfile.cc`, `src/cpu/regfile.hh`
> **Sibling specs cross-checked:** `IEW_Block_Spec.md`, `Scoreboard_Block_Spec.md`
>
> This review covers the CL spec after the o3e review cycle. All line numbers reference the CL spec unless prefixed with "gem5 spec", "O3 spec", or "IEW spec".

---

## Summary

**APPROVED WITH MINOR REVISIONS.** The PhysRegFile CL spec is significantly improved from the o3e review cycle. The Blocker bypass contradiction with IEW has been resolved (IEW §1.3 line 55 now explicitly states "PhysRegFile does NOT provide a value-bypass" and the readiness-bypass vs value-bypass decomposition is well-explained in §5.3 and IEW §1.3). The three-way writeback ordering inconsistency has also been resolved — all three specs (O3 §3.4, IEW, PhysRegFile §6.2) now agree on `wakeDependents → setReg → rf_write → wb_rob_update`. Most Minor issues from o3e have been addressed (reset polarity, pending-slot fixed mapping, byte_enable wire width, SMT note, RF_WRITE_LATENCY cross-block note, port overflow invariant, MaxThreads annotation, HW-implementation note relabeling, byte_enable rationale). Coverage of core functionality, register classes, dual-index scheme, timing model, and Phase A/C integration is accurate and matches the gem5 C++ source well. The remaining issues are predominantly Minor/Nit: one implementation-breaking gap in the `writeReg` pseudo-code (undefined slot variable), a byte_enable storage-width inconsistency, a PyMTL3 `Wire` misnomer for state arrays, and a handful of presentation/consistency nits. No Critical functionality gaps or correctness errors remain that would prevent CL implementation.

### Changes Since o3e Review (Verified Resolved)

| o3e # | Issue | Resolution |
|-------|-------|------------|
| 1 | Blocker: bypass contradiction with IEW | **Resolved.** IEW §1.3 line 55 now matches PhysRegFile §5.3 (no value-bypass; readiness-bypass in Scoreboard). |
| 2 | Major: three-way ordering inconsistency | **Resolved.** All specs now use `wakeDependents → setReg → rf_write → wb_rob_update` (CL §6.2 line 341; O3 §3.4 line 347). |
| 3 | Minor: missing `getWritableReg()`/RMW rationale | **Resolved.** §2.2 line 61 explains `byte_enable` as HW equivalent of `getWritableReg()`. |
| 4 | Minor: missing SMT discussion | **Resolved.** §1 lines 17, §7 line 395 note SMT/MaxThreads. |
| 5 | Minor: reset polarity unspecified | **Resolved.** §4.4 line 238 specifies active-low async reset, sync deassertion. |
| 6 | Minor: pending-slot allocation ambiguous | **Resolved.** §4.2 line 191-200 specifies fixed port mapping (slot w ↔ writeback slot w). |
| 7 | Minor: byte_enable wire width unspecified | **Resolved.** §2.2 line 63 specifies uniform `MaxDataWidth/8`. |
| 8 | Minor: RF_WRITE_LATENCY cross-block note | **Resolved.** §5.2 line 272 notes Scoreboard timing dependency. |
| 9 | Minor: port overflow as fatal invariant | **Resolved.** §5.4 line 295 states overflow is fatal. |
| 10 | Nit: MaxThreads in parameter table | **Resolved.** §7 line 395 annotates "Not used by PhysRegFile logic." |
| 11 | Nit: "Critical CL rule" mislabeled | **Resolved.** §3.2 line 102 relabeled "Critical HW-implementation note." |
| 12 | Nit: verbose optional bypass paragraph | Acceptably condensed; the C++ evidence and CONTEXT.md reference are valuable for verification. |

---

## 1. Coverage

**Verdict: PASS.** All core gem5 functionality relevant to a CL model is covered. HW-only features (ECC, BIST, clock gating, multi-beat protocol, SRAM banking, power management) are deliberately and correctly abstracted or flagged as out of scope for CL. The WIDE_BUS abstraction for wide registers is appropriate for CL.

- ✓ **Register classes (§3.1, §3.4):** All 8 classes with correct `classValue()` encoding matching `regfile.hh:179-201` and `regfile.cc:59-83`. Misc correctly has no SRAM.
- ✓ **Read/write interfaces (§2.1, §2.2):** `readReg`/`writeReg` methods, per-class port budgets, `byte_enable` for wide writes, `rf_read_ready` safety net — all present.
- ✓ **Dual-index scheme (§3.2):** `classValue()`/`index()`/`flatIndex()` correctly described; `flatIndex()` correctly identified as construction-time-only.
- ✓ **Flat-index offset table (§3.3):** Matches C++ construction order (`regfile.cc:86-140`).
- ✓ **Reset/init (§4.4):** Undefined SRAM, `pending_*` valid-bit clear, post-reset FreeList/Scoreboard/arch-state sequence — correct.
- ✓ **InvalidRegClass/MiscRegClass gating (§2.2 line 59):** Correctly states writes must never reach PhysRegFile for these classes.
- ✓ **Vector-element sizing (§7 line 360):** `NumPhysVecElemRegs = NumPhysVecRegs × ElemsPerVec` matches `regfile.cc:62-65`.
- ✓ **Phase A/C integration (§6.1, §6.2):** Correctly maps to O3 spec §3.3.1 phased execution.
- ✓ **Phase C rf_write relocation (§6.2 line 343, ADR 0001):** Correctly notes gem5 writes at execute time while CL moves to Phase C, with functional equivalence argument.
- ✓ **`byte_enable` rationale (§2.2 line 61):** Correctly explains replacement of gem5's non-synthesizable `getWritableReg()` pointer.
- ✓ **CC register handling (§3.1 line 90):** Correctly notes CC uses scalar path, `getWritableReg()` not used for CC.
- ○ **`getMiscRegId()`** (`regfile.hh:168-170`): Not exposed as a CL interface method. This is acceptable for CL — `PhysRegId`s are constructed statically at initialization, and the CSR file is out of scope. No runtime lookup is needed.
- ○ **`initFreeList()`** (`regfile.cc:144-194`): Correctly described as system-level initialization (§4.4 line 249-252), not a runtime interface.
- ○ **`totalNumPhysRegs()`** (`regfile.hh:165`): Provided as a derived parameter (§7, `totalNumRegs` in §3.3 line 121).
- ○ **Multi-beat transfer protocol (gem5 spec §4.6-§4.7, §5.5-§5.8):** Correctly abstracted as single-cycle wide read/write in CL (§2.1 line 43). Appropriate for CL level.
- ○ **ECC/BIST/clock gating (gem5 spec §10):** Out of scope for CL. Correctly omitted.
- ○ **`RF_DEDUP_READS` parameter (§7 line 397):** Listed but not discussed in functionality. This is an IQ-side behavior (gem5 spec §7.1 line 1825-1832 places dedup in IQ select logic). Acceptable as a cross-block parameter note, but could mention that dedup is performed by the IQ, not PhysRegFile.

---

## 2. Correctness (Control/Data Flow vs C++ and gem5 spec)

**Verdict: PASS WITH ONE MAJOR ISSUE.** The read, commit, and reset flows are correct. The write flow has a specification gap that would block implementation: the `writeReg` pseudo-code references an undefined variable `w`, and the method signature does not include a slot/port index.

- ✓ **Read flow (§4.1):** Combinational return of `state_*[idx]` dispatched by `classValue()`. Pseudo-code matches the `getReg(PhysRegIdPtr)` switch at `regfile.hh:172-203`, with the CL-appropriate addition of Vec/VecPred/Mat cases (returning wide values, which in gem5 use the `void*` overload at `regfile.hh:205-242`). Pure/side-effect-free property correct.
- ✓ **Commit flow (§4.3):** `@update_ff` iterates valid `pending_*` entries, writes `state_*`, handles byte_enable merge for wide classes, clears valid bits. Correctly notes "runs before `@update_once`" per PyMTL3 semantics. Single-cycle commit (N buffer → N+1 visible) is accurate.
- ✓ **Reset flow (§4.4):** Clears `pending_*.valid`; leaves `state_*` undefined. Matches gem5 spec §2.6 Phase 1 and gem5 spec §9.4 (no HW `RegFile::clear()` equivalent).
- ✓ **No-bypass timing (§5.3):** Same-cycle write returns old value; new value visible N+1. Correctly justified by Scoreboard/IQ wakeup→select latency and the readiness-bypass decomposition. Consistent with IEW §1.3 line 55.
- ✓ **Wide class byte_enable merge (§4.3 line 219-225):** Per-byte merge correctly models byte-write strobes, matching the recommended HW approach in gem5 spec §2.3.4 (Approach 1: full-width writeback with byte strobes).
- ✓ **Phase ordering (§5.5):** Layer 1 (interface) → Layer 5 (`@update_ff`) → Layer 3+ (`@update_once` observers) is correct PyMTL3 CL sim_tick order.
- ✓ **InvalidRegClass/Misc panic (§4.1 line 172 default):** Matches `regfile.hh:200-201` (scalar getReg panics on unsupported classes) and `regfile.hh:330-331` (void* setReg panics).
- ✗ **MAJOR — `writeReg` pseudo-code uses undefined variable `w` (§4.2 line 193).** The method signature at line 188 is `writeReg(phys_reg_id, value, byte_enable=ALL_ONES)`, but the body at line 193 uses `slot = w` with no definition of `w`. For a multi-ported CL implementation with `WritePorts[class]` simultaneous writes, the method must either (a) be instantiated as `WritePorts[class]` separate CalleeIfcCL method ports (e.g., `writeReg_0`, `writeReg_1`, ...), each mapped to a fixed pending slot, or (b) include a port/slot index parameter. As written, a CL implementer cannot determine how pending slots are allocated across concurrent `writeReg` calls. *Suggested fix:* Either change the interface description to use per-writeback-slot CalleeIfcCL ports (consistent with the "fixed port mapping" stated in line 191-200), or add a `slot` parameter to the method signature and document that the Writeback stage passes the slot index. The per-port method approach is more idiomatic for PyMTL3 multi-ported CL blocks.
- ⚠ **MINOR — `byte_enable` storage width inconsistency (§2.2 line 63 vs §3.5 line 145).** Line 63 states "`byte_enable` is sized uniformly as `MaxDataWidth/8` across all classes" for the write-bus wire. Line 145 specifies the pending-slot field width as `DataWidth[class]/8` with a "wide only" tag. If the wire is `MaxDataWidth/8` and scalar classes ignore upper bits, the pending buffer must either (a) store `MaxDataWidth/8` bits uniformly (wasting bits for scalars but simplest), or (b) store `DataWidth[class]/8` per-class bits with explicit truncation at the input. The commit pseudo-code (line 221) iterates `for b in range(DataWidth[cls]/8)`, which is consistent with per-class storage, but then the interface width (line 63) is uniform. The spec should pick one convention and state it explicitly. *Suggested fix:* Change line 145 to `MaxDataWidth/8` (uniform) to match line 63, since the wire is already `MaxDataWidth/8` and the upper bits are simply ignored for scalars. This avoids implicit truncation logic.
- ⚠ **MINOR — `state_*` arrays described as "PyMTL3 Wire" (§3.1 line 75).** Line 75 says "Each renameable register class has a dedicated SRAM array modeled as a PyMTL3 `Wire`/list of `Bits`." In PyMTL3, a `Wire` is a combinational signal that does not hold state across clock edges. SRAM state that persists across cycles must be modeled as state updated by `@update_ff` — typically a Python list of `Bits` (not MTL `Wire` objects) or a list of registered signals. Calling it a `Wire` is misleading because: (1) Wires are assigned from `@update` (combinational), not `@update_ff`; (2) writing to a Wire from `@update_ff` would give registered behavior, but this is not the typical PyMTL3 CL pattern for memory arrays. *Suggested fix:* Replace "PyMTL3 `Wire`/list of `Bits`" with "Python list of `Bits` (stateful, written by `@update_ff`, read combinationally)" or equivalent language that accurately describes the CL modeling pattern.
- ⚠ **MINOR — CC case always present in pseudo-code despite conditional instantiation (§3.1 line 88 vs §4.1 line 171, §4.3).** Line 88 states that when `NumPhysCCRegs = 0`, "the corresponding `state_*` array, `pending_*` buffer, and read/write interfaces are **not instantiated**." However, the readReg pseudo-code (line 171) and commit loop (line 215-226) unconditionally include CCReg. An implementer generating code from the pseudo-code would not know the CC case is conditionally compiled. *Suggested fix:* Add a note to §4.1 and §4.3 pseudo-code stating that the CC case is omitted when `NumPhysCCRegs = 0` (matching §3.1).
- ⚠ **MINOR — `rf_read_ready` semantics slightly contradictory (§2.1 line 39 vs line 41).** Line 39 says "`rf_read_ready` (optional) ... Default: tied to 1 (the IQ structurally prevents port overflow)." Line 41 says "Requests exceeding the per-class port budget are rejected (`rf_read_ready` deasserted)." If the signal is optional and tied to 1 by default, it cannot deassert on overflow. *Suggested fix:* Clarify that in the default CL model (structural prevention), `rf_read_ready` may be omitted (tied to 1), and the deassertion behavior describes the optional safety-net implementation when the signal is present.
- ○ **NIT — `pending_*[cls][slot].byte_enable` assignment unconditional (§4.2 line 197).** Line 145 marks `byte_enable` as "wide only" but line 197 assigns it for all classes. Since scalar classes always use `byte_enable = ALL_ONES` and the commit logic (line 219) only uses it for wide partial writes, this is harmless, but the "wide only" tag on the field definition should align with usage.

---

## 3. Consistency (Internal + with O3_Execution_Spec and Sibling Specs)

**Verdict: PASS.** The Blocker and Major consistency issues from o3e have been resolved. The spec is internally consistent and consistent with O3_Execution_Spec and IEW_Block_Spec on all key points: no value-bypass, canonical writeback ordering, Scoreboard data/ready-bit split, Phase C placement of rf_write, and thread-agnostic design.

- ✓ **Bypass resolved:** PhysRegFile §5.3 (no same-cycle value-bypass) is consistent with IEW §1.3 line 55 ("PhysRegFile does NOT provide a value-bypass"). The readiness-bypass (Scoreboard/IQ) vs value-bypass (PhysRegFile) decomposition is clearly stated in both specs and matches the ADR resolution.
- ✓ **Writeback ordering resolved:** O3 §3.4 line 347, PhysRegFile §6.2 lines 332-334, and IEW §3 all agree on `wakeDependents → setReg → rf_write → wb_rob_update`. The non-semantic nature of the order in CL is correctly noted (line 341).
- ✓ **Scoreboard split is clean:** PhysRegFile holds data; Scoreboard holds ready bits. Both specs agree on flat-index space (PhysRegFile §3.3), `setReg`/`writeReg` concurrency in writeback (PhysRegFile §6.2), and PhysRegFile having no readiness logic.
- ✓ **Phase C rf_write placement:** Both PhysRegFile §6.2 (line 343) and O3 §3.4 describe rf_write in Phase C (writeback), not at execute time. ADR 0001 rationale is cited.
- ✓ **`PhysRegIdWidth` decomposition (§7 line 374):** `RegClassWidth + log2(MaxPhysRegsPerClass)` with no flat-index wire — consistent with gem5 spec §4.1 and §9.3.
- ✓ **Thread-agnostic design (§1 lines 15-17, §3.2 line 104):** Consistent with O3 §2.6 line 188 and IEW.
- ✓ **Consistency claims in §8:** All four bullet points (§2.6, §3.4, §3.6, §5.4 of O3 spec) are verified correct.
- ⚠ **MINOR — Zero-register-class flat-index wording (§3.1 line 88).** "The flat-index range for that class is still reserved (length 0)" is slightly misleading. When `NumPhysCCRegs = 0`, the C++ constructor (`regfile.cc:128-133`) executes 0 loop iterations and `flat_reg_idx` does not advance — meaning no flat-index bits are consumed and the Scoreboard bit-vector length is reduced accordingly (no space is "reserved" or wasted). The class position in the ordering is preserved (CC is always class 6, Misc class 7), but no entries are allocated. The gem5 spec §2.1 line 56-58 says "no flat index range is allocated for that class. The Scoreboard bit-vector length is reduced accordingly," which is clearer. *Suggested fix:* Rephrase to: "When `NumPhysCCRegs = 0`, the CC class contributes no entries to the flat index space and no SRAM is instantiated. The class ordering is preserved (CC remains class 6), so offset calculations for subsequent classes remain consistent; the Scoreboard bit-vector length simply excludes the zero-length CC range."
- ⚠ **MINOR — `RF_DEDUP_READS` parameter context (§7 line 397).** The parameter description says "Two source operands reading the same `(cls, idx)` share one SRAM read port." This dedup is performed by the **IQ select logic** (gem5 spec §7.1 line 1831-1832: "The IQ's issue select logic should detect duplicate source-register reads and count them as a single port request"), not by the PhysRegFile. Placing this parameter in the PhysRegFile table may cause an implementer to add dedup logic to the PhysRegFile. *Suggested fix:* Add a note: "(Dedup is performed by the IQ select logic; listed here for parameter-table completeness.)" Or move it to the IQ spec.

---

## 4. Hardware-Friendliness (CL/RTL Implementation)

**Verdict: PASS WITH MINOR ISSUES.** The spec is RTL-friendly: port widths are explicit, the CL layer mapping is unambiguous (combinational read / registered write / `@update_ff` commit), structures are bounded, and arbitration is deferred to callers (structural prevention). The few issues below are clarity items that could cause implementation confusion.

- ✓ **Port widths specified (§2.1, §2.2, §3.5):** `RegClassWidth = 3`, index width = `log2(NumPhysRegs[class])`, `DataWidth[class]` per class, `byte_enable` width. All concrete.
- ✓ **Bounded structures (§3.1, §3.5):** `state_*` depth = `NumPhysRegs[class]`; `pending_*` depth = `WritePorts[class]`. No unbounded structures.
- ✓ **Reset behavior clear (§4.4):** Defines what is cleared (`pending_*.valid`) and what is undefined (`state_*`). Active-low async reset, sync deassertion specified. Post-reset init sequence described.
- ✓ **No non-synthesizable constructs:** Pseudo-code uses only bounded `if`/`case`/`for` — all synthesizable. No dynamic memory, no division/modulo (the `DataWidth[cls]/8` in line 221 is a static constant division by 8, which is a bit slice).
- ✓ **Phase ordering clear (§5.5):** Explicit mapping of CL layers to cycle phases. An RTL designer can directly map `@update_ff` to a clocked process and CalleeIfcCL methods to input handlers.
- ✓ **No combinational loops:** The registered-write model (write buffers to `pending_*`, commits next cycle) and no-bypass policy prevent combinational loops through the SRAM. Reads are combinational from `state_*`; writes go through `pending_*` → `@update_ff`.
- ✓ **Registered outputs on write path:** `pending_*` → `@update_ff` → `state_*` ensures writes are registered. No combinational write-through.
- ✗ **MINOR — `writeReg` port mapping undefined (§4.2, see §2 #1 above):** The missing slot/port mechanism prevents direct implementation. This is the most HW-relevant issue.
- ⚠ **MINOR — `state_*` "Wire" misnomer (§3.1 line 75, see §2 #2 above):** Could lead an implementer to incorrectly model SRAM state as combinational Wires.
- ⚠ **MINOR — `byte_enable` width ambiguity (§2.2 line 63 vs §3.5 line 145):** An RTL converter needs to know the exact width of the pending-buffer field.
- ✓ **Structural arbitration (§5.4):** Correctly delegates port-budget enforcement to IQ/Writeback, eliminating runtime arbitration logic. The `rf_read_ready` safety net is clearly scoped.

---

## 5. Conciseness

**Verdict: PASS.** The spec is appropriately concise at ~410 lines (vs ~2600 in the gem5 spec). HW-only features are correctly abstracted or omitted. The WIDE_BUS single-cycle abstraction for wide registers is appropriate for CL. Pseudo-code is clear and maps directly to implementation.

- ✓ **Appropriate abstraction level:** Multi-beat protocol, SRAM banking, ECC, BIST, clock gating, power management, and wide-issue port scaling (gem5 spec §5.5-§5.8, §7.3.4, §10) are correctly omitted or summarized.
- ✓ **No legacy/change-history noise:** Review resolution history is not included.
- ✓ **Clear pseudo-code (§4.1-§4.4):** Read/write/commit/reset blocks are unambiguous (modulo the `w` variable issue).
- ✓ **Cross-references are accurate:** C++ line references, gem5 spec section references, and ADR references are helpful for verification without being verbose.
- ○ **§5.3 "Value-bypass vs readiness-bypass decomposition" paragraph (line 283):** This is a long paragraph (~10 lines) providing C++ evidence and cross-references. It is valuable for verification and justifying the no-bypass decision. Acceptable verbosity for a spec.
- ○ **§6.2 Phase C write HW adaptation paragraph (line 343):** Explains the gem5 deviation (execute-time write → Phase C write) with ADR reference. Important context for understanding why CL differs from C++.
- ○ **Interface/functionality redundancy:** §2.1/§2.2 (interface tables) and §4.1/§4.2 (functional descriptions) overlap slightly (port budget, same-index invariant), but this is standard spec organization and improves readability.
- ○ **No unnecessary information identified:** No C++ trivia, implementation history, or non-CL-relevant details are present.

---

## Issues Table

| # | Severity | Category | Location | Description | Suggested Fix |
|---|----------|----------|----------|-------------|---------------|
| 1 | **Major** | Correctness / HW-Friendliness | §4.2 line 193 | `writeReg` pseudo-code uses undefined variable `w` for slot selection; method signature lacks a slot/port parameter. With `WritePorts[class]` simultaneous writes per cycle, the interface must specify how calls map to pending slots. | Either (a) define per-port CalleeIfcCL methods (e.g., `writeReg_w0`, `writeReg_w1`, ...) each hardwired to a fixed pending slot, consistent with the "fixed port mapping" in line 200; or (b) add a `slot` parameter to `writeReg` and document that Writeback passes the slot index (0..WritePorts[class]-1). Option (a) is more idiomatic for PyMTL3 CL multi-ported blocks. |
| 2 | Minor | Correctness | §3.5 line 145 vs §2.2 line 63 | `byte_enable` pending-slot field width is `DataWidth[class]/8` ("wide only") but the wire interface is uniformly `MaxDataWidth/8`. Inconsistent. | Change line 145 to `MaxDataWidth/8` (uniform width matching the wire). Scalar classes simply ignore the upper bits. Alternatively, explicitly state truncation at the input. |
| 3 | Minor | HW-Friendliness | §3.1 line 75 | SRAM state arrays described as "PyMTL3 `Wire`/list of `Bits`." In PyMTL3, `Wire` is combinational and does not hold state across cycles; SRAM state should not be modeled as Wires. | Replace with "Python list of `Bits` (stateful; written by `@update_ff`, read combinationally)" or equivalent. |
| 4 | Minor | Consistency / Correctness | §3.1 line 88 vs §4.1 line 171 | CC case is always present in `readReg` pseudo-code and `@update_ff` commit loop, but §3.1 says CC array/buffer/ports are "not instantiated" when `NumPhysCCRegs = 0`. | Add a note in §4.1 and §4.3 pseudo-code that the CC case is conditionally omitted when `NumPhysCCRegs = 0`. |
| 5 | Minor | Correctness | §2.1 lines 39-41 | `rf_read_ready` is described as "optional, Default: tied to 1" but also described as deasserting on port overflow. Contradictory. | Clarify: in default CL model (structural prevention by IQ), `rf_read_ready` may be omitted (tied to 1); the deassertion behavior applies only when the safety-net signal is implemented. |
| 6 | Minor | Consistency | §3.1 line 88 | "Flat-index range for that class is still reserved (length 0)" is misleading — no bits are reserved/wasted when a class has 0 registers; the Scoreboard bit-vector length is reduced. | Rephrase: "When `NumPhysCCRegs = 0`, the CC class contributes no entries to the flat index space. The class ordering is preserved (CC remains class 6), but no flat-index bits are allocated." |
| 7 | Minor | Consistency | §7 line 397 | `RF_DEDUP_READS` parameter is in the PhysRegFile table but describes IQ-side behavior. | Add note: "(Dedup is performed by the IQ select logic; listed for parameter-table completeness.)" |
| 8 | Nit | Correctness | §4.2 line 197 vs §3.5 line 145 | `pending_*[cls][slot].byte_enable = byte_enable` assigned unconditionally, but field marked "wide only." | Either remove the "wide only" tag (scalar classes write ALL_ONES, harmless) or guard the assignment. |

---

## Verification Notes

The following C++ cross-references were verified:

| C++ Artifact | CL Spec Location | Status |
|-------------|-----------------|--------|
| `getReg(PhysRegIdPtr)` scalar switch (`regfile.hh:172-203`) | §4.1 line 164-172 | ✓ Match (CL adds wide-class returns for WIDE_BUS) |
| `getReg(PhysRegIdPtr, void*)` wide memcpy (`regfile.hh:205-242`) | §2.1, §4.1 (wide returns) | ✓ Abstracted correctly |
| `setReg(PhysRegIdPtr, RegVal)` scalar (`regfile.hh:262-294`) | §4.2, §4.3 | ✓ Match (registered-write CL adaptation) |
| `setReg(PhysRegIdPtr, const void*)` wide (`regfile.hh:296-333`) | §2.2 `byte_enable` | ✓ Match |
| `getWritableReg()` Vec/VecPred/Mat only (`regfile.hh:244-260`) | §2.2 line 61 | ✓ Match (byte_enable replaces pointer) |
| `InvalidRegClass` no-op for scalar setReg (`regfile.hh:269-270`) | §2.2 line 59 | ✓ Match (gated at source) |
| Constructor class/flat index order (`regfile.cc:86-140`) | §3.3 offset table | ✓ Match |
| VecElem sizing (`regfile.cc:62-65`) | §7 line 360 | ✓ Match |
| `totalNumRegs` includes Misc (`regfile.cc:79-83`) | §3.3 line 121 | ✓ Match |
| `initFreeList()` (`regfile.cc:144-194`) | §4.4 lines 249-252 | ✓ Match (system-level) |
| No reset/clear in C++ | §4.4 line 238 | ✓ Match (HW reset added deliberately) |
