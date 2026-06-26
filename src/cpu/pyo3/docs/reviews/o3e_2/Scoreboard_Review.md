# Scoreboard CL Block Spec — Review

**Spec under review:** `block_spec_cl/Scoreboard_Block_Spec.md` (319 lines)
**References:**
- gem5 spec: `block_spec_gem5/Scoreboard_Block_Spec.md`
- Upper-level spec: `block_spec_cl/O3_Execution_Spec.md`
- C++ source: `src/cpu/o3/scoreboard.hh`, `src/cpu/o3/scoreboard.cc`, `src/cpu/o3/rename.cc`, `src/cpu/o3/iew.cc`, `src/cpu/o3/inst_queue.cc`

---

## Summary Table of Issues

| # | Severity | Category | Line(s) | Issue |
|---|----------|----------|---------|-------|
| 1 | **Critical** | Correctness | 29, 138, 222–223 | Same-cycle `pending_unset` not bypassed to `getReg` — intra-rename-group RAW dependencies invisible to Rename, causing incorrect `readySrcIdx=1` and missed IQ dependency registration |
| 2 | **Major** | Correctness | 147 | Undefined signal `s.reset` in `@update_ff` reset condition — not declared in interface Section 1.3 |
| 3 | **Major** | Correctness | 279–296 | State-machine diagram malformed: `setReg(p)` arrow drawn as self-loop on `ready(1)` instead of `busy→ready` transition; contradicts Section 6 prose (line 298) |
| 4 | **Major** | Coverage | (entire spec) | SMT/multi-threaded operation entirely omitted — no mention of signal multiplexing, per-thread muxing, or cross-thread conflict avoidance |
| 5 | **Major** | Hardware-friendly | 180 | `pending_*` buffer clearing semantics ambiguous: spec says `@update_ff` clears pending slots, but Layer 1 methods write to them; unclear whether pending buffers are state or combinational, and no `@update_once` default-value block is provided |
| 6 | **Minor** | Correctness | 98, 109, 120 | Pseudocode uses undefined variables `call_arg_index` and `dest_idx`; should match the positional naming convention from Section 2.2 (`i`/`wb_slot`/`sq_slot` and `d`) |
| 7 | **Minor** | Correctness | 133–134 | Type mismatch in bypass comparison: `pending_sq_set[j].phys_reg == phys_reg` compares `PhysRegId` objects directly; should compare flat indices (`pending_sq_set[j].phys_reg.flatIndex() == idx`) |
| 8 | **Minor** | Correctness | 29 vs 315 | `getReg` interface bandwidth listed as `MaxRenameWidth × MaxSrcRegs` (line 29), but `NumRenameReadPorts` includes WAW reads adding `MaxRenameWidth × MaxDestRegs` — interface bandwidth is understated |
| 9 | **Minor** | Correctness | 21, 485 (gem5 spec) | Caller-side filtering for `setRegSquash` stated as fact but not marked as a **requirement**; gem5 spec Section 3.4 states filter "must" be applied at producer |
| 10 | **Minor** | Consistency | 21 vs 117–121 | `setRegSquash` caller filtering claim (line 21) is not enforced in the method pseudocode (lines 117–121) — relies on caller discipline with no Scoreboard-side bandwidth assertion |
| 11 | **Minor** | Consistency | 241–246 | Lifecycle diagram distinguishes "Ready (ready=1)" from "Free (ready=1)" as separate states, but the Scoreboard has no state bit distinguishing them — this is a pipeline-level concept, not a Scoreboard state |
| 12 | **Minor** | Hardware-friendly | 37 | Reset clause says "queries/writes are ignored during the reset cycle" but no reset gating is present in method pseudocode (Sections 3.1–3.4) |
| 13 | **Minor** | Conciseness | 319 | Storage implementation note is reasonable but the phrase "For `NumPhysRegs > 256`, a multi-ported register-file implementation is preferred" could reference banking (from gem5 spec) as the primary strategy for wide configurations |

---

## 1. Coverage

### 1.1 Items Covered

The CL spec correctly covers the core Scoreboard functionality:

- Three operations: `setReg`, `unsetReg`, `getReg` with `isAlwaysReady` short-circuit (matching C++ `scoreboard.hh:95–148`)
- All-ready reset state (matching `scoreboard.cc:40`)
- Flat bit-vector indexed by `flatIndex()` (matching C++ storage model)
- Write-port arbitration with priority: squash > unset > wb-set (matching gem5 spec Section 2.5)
- Same-cycle squash-recovery bypass (matching gem5 spec Section 4.4)
- Rename as sole reader of the Scoreboard; IQ uses propagated `iqii_src_ready[]` (matching C++ evidence: `inst_queue.cc` never calls `scoreboard->getReg()`)
- WAW hazard detection for non-serializing misc regs (matching `rename.cc:1195–1201`)
- Pinned-writes/precondition gating noted as caller-side concern (line 20)

### 1.2 Missing Items

| Missing Item | Source | Impact |
|-------------|--------|--------|
| **SMT support** | gem5 spec Section 2.8 | The gem5 spec describes signal multiplexing by `tid`, per-thread muxing, and cross-thread conflict avoidance. The CL spec has no mention of threads, `tid`, or multi-threaded operation. If SMT is supported by the CL O3 model, this is a significant gap. |
| **Squash filter bandwidth saving** as a hardware requirement | gem5 spec Section 3.4 | The gem5 spec states a hardware implementation "**must** filter `sq_sb_set_req_valid`" to non-serializing fixed-mapping registers at the producer side. The CL spec states it as a fact (line 21) but not as a requirement. Not a correctness bug if the filter is applied, but under-specified. |
| **`isAlwaysReady` ISA override mechanism** | gem5 spec Section 7 | The CL spec says "ISA overrides may clear specific misc regs" (line 85) but gives no mechanism (LUT/ROM vs per-class). For CL implementation, a static LUT is assumed but not explicitly required. |

### 1.3 Items Correctly Omitted (CL Adaptation)

The following items from the gem5 spec are implementation-options/exhaustive analysis that are appropriately omitted from a concise CL block spec:

- Banking analysis (gem5 spec Section 2.6.1) — microarchitectural choice
- Multi-cycle query options (gem5 spec Section 2.6.2, Option B) — not recommended
- Remapping table for excluding always-ready regs (gem5 spec Section 2.3, option b) — not recommended
- Parity/error detection (gem5 spec Section 5) — optional for CL
- `std::vector<bool>` packing note (gem5 spec Section 2.1) — C++ implementation detail
- `numPhysRegs` bounds checking (`assert`) — debug-only in C++ (scoreboard.hh:105,122,142)
- DPRINTF debug calls — simulation-only
- Detailed bypass CAM cost analysis (gem5 spec Section 4.4) — physical-design concern
- Per-ISA misc register enumeration (gem5 spec Section 7.1–7.2) — ISA configuration concern

The choice to set `NumIQReadPorts = 0` (IQ does not query the main Scoreboard) is **correct and matches the C++ code**: `inst_queue.cc` never calls `scoreboard->getReg()`. The IQ uses `_readySrcIdx[]` from Rename plus its own internal `regScoreboard` shadow (inst_queue.cc:1466–1475). The gem5 spec presents IQ read ports as a hardware option (Option 2 in Section 2.6), but Option 3 (Rename-initiated propagation) is what the C++ code actually implements, and the CL spec correctly adopts Option 3.

---

## 2. Correctness

### 2.1 [Critical] Same-Cycle `pending_unset` Not Bypassed to `getReg` — Intra-Rename-Group RAW Hazard

**Lines:** 29, 138, 222–223

The CL spec states (line 138):

> `getReg` does **not** consult `pending_unset` or `pending_wb_set` — those take effect next cycle (read-before-write for cross-stage accesses).

And the lifecycle example (lines 222–223):

> Cycle N: Rename calls `unsetReg(p12)` → buffered in `pending_unset`. Same-cycle Rename `getReg` for p12 still returns old `state_*` = 1 (read-before-write); the result is propagated into the inst's `iqii_src_ready[]` for IQ dispatch.

**Problem:** In gem5's sequential rename loop (`rename.cc:744–746`), `renameSrcRegs()` and `renameDestRegs()` are called per-instruction in sequence:

```cpp
// rename.cc:744-746
renameSrcRegs(inst, inst->threadNumber);  // calls scoreboard->getReg()
renameDestRegs(inst, inst->threadNumber); // calls scoreboard->unsetReg()
```

This means for instructions `inst_0` then `inst_1` renamed in the same cycle/tick:
1. `inst_0.renameSrcRegs()` → getReg for sources (sees pre-cycle state)
2. `inst_0.renameDestRegs()` → unsetReg for destinations (immediately updates regScoreBoard)
3. `inst_1.renameSrcRegs()` → getReg for sources **sees inst_0's unsetReg** (because C++ writes are immediate)

If `inst_1` reads an architectural register that `inst_0` writes in the same rename group, `inst_1`'s source gets renamed to the same physical register that `inst_0` just allocated. The C++ `getReg` returns `false` (busy) because `unsetReg` already executed, setting `readySrcIdx = false`. This causes the IQ to correctly register a dependency.

In the CL spec's model, with `MaxRenameWidth` instructions renamed in parallel (all getRegs issued simultaneously, all unsetRegs buffered but not bypassed), `inst_1`'s `getReg(p12)` would return `1` (old state) instead of `0`, because `pending_unset` from `inst_0` is not consulted. This produces `readySrcIdx = 1` (incorrectly "ready"), and at IQ dispatch (inst_queue.cc:1466):

```cpp
if (!new_inst->readySrcIdx(src_reg_idx)) {
    // ... check IQ shadow, add to dependency graph
}
```

The IQ skips dependency registration entirely when `readySrcIdx` is true. The instruction would be incorrectly marked as ready, potentially issuing before its producer writes back — a **correctness bug** (reading stale data from the PhysRegFile).

The gem5 spec's timing example (gem5 spec line 726) confirms that same-cycle visibility of `unsetReg` within Rename is expected:

> Rename query for instruction I+1's source=r5 returns `busy` → dependency registered

**Required fix:** Either:
1. Add same-cycle bypass for `pending_unset` to `getReg` (similar to `pending_sq_set` bypass), so that Rename source reads see same-cycle allocations from earlier instructions in the same rename group; OR
2. Specify that Rename implements intra-group dependency resolution internally (e.g., a CAM comparing group destinations against group sources) and overrides `readySrcIdx` to 0 for matches, independently of the Scoreboard; OR
3. Serialize Rename to process one instruction per cycle (contradicting `MaxRenameWidth > 1`).

Option (1) is the most straightforward Scoreboard-level fix. Option (2) is valid (the Rename block spec must document this), but the Scoreboard spec should note that `getReg` does not see same-cycle `unsetReg` and that Rename must independently handle intra-group dependencies. Without either fix, the design is incorrect.

### 2.2 [Major] Undefined Reset Signal `s.reset`

**Line:** 147

The `@update_ff` pseudocode uses:

```python
if s.reset or sb_reset_valid:
```

Section 1.3 (Reset Interface) defines only `reset()` / `sb_reset_valid`. The signal `s.reset` is not declared in any interface table, internal data structure, or parameter list. It is unclear whether `s.reset` is:
- A global power-on reset separate from `sb_reset_valid`
- A typo for `sb_reset_valid`
- A reference to a parent-block reset signal

This will cause implementation confusion. It should either be removed (use only `sb_reset_valid`) or defined in Section 1.3.

### 2.3 [Major] State-Machine Diagram Error

**Lines:** 279–296 (specifically lines 285–289)

The per-entry state machine diagram draws the `setReg(p)` arrow incorrectly:

```
   │  ready (1)                  busy (0) │
   │      ▲                         │      │
   │      │                         │      │
   │   setReg(p)                    │      │
   │      ▲                         │      │
   │      │                         │      │
   │      └◄──setRegSquash(p)───────┘      │
```

The `setReg(p)` arrow points to `ready(1)` but appears to originate from within the `ready(1)` state itself (a self-loop), rather than from `busy(0)`. The prose on line 298 correctly states:

> `setReg(p)` and `setRegSquash(p)` both originate at `busy(0)` and terminate at `ready(1)` (both are busy→ready transitions)

The diagram contradicts the prose. The `setReg(p)` arrow should be drawn as a `busy(0) → ready(1)` transition, matching `setRegSquash(p)`. Compare with the gem5 spec's correct diagram (gem5 spec lines 154–161), which shows both `setReg` and `setReg` (squash) as `busy→ready` arrows.

### 2.4 [Minor] Undefined Pseudocode Variables `call_arg_index` and `dest_idx`

**Lines:** 98, 109, 120

All three write-method pseudocode blocks use:

```python
slot = call_arg_index * MaxDestRegs + dest_idx
```

But `call_arg_index` and `dest_idx` are not defined as method parameters or local variables. Section 2.2 (line 79) defines the positional slot indexing:

> for an `unsetReg` call from Rename instruction `i` (`0..MaxRenameWidth-1`) destination `d` (`0..MaxDestRegs-1`), the slot index is `i * MaxDestRegs + d`. Same for `pending_wb_set` (`wb_slot * MaxDestRegs + d`), `pending_sq_set` (`sq_slot * MaxDestRegs + d`).

The pseudocode should use the named variables (`i`/`wb_slot`/`sq_slot` and `d`) or define `call_arg_index`/`dest_idx` as parameters of each method. The generic naming obscures the fact that the instruction index variable differs per interface.

### 2.5 [Minor] Type Mismatch in Bypass Comparison

**Lines:** 133–134

```python
sq_bypass = OR_j( pending_sq_set[j].valid
                  && (pending_sq_set[j].phys_reg == phys_reg) )
```

After extracting `idx = phys_reg.flatIndex()` on line 131, the comparison should be on flat indices (integers), not on `PhysRegId` objects:

```python
sq_bypass = OR_j( pending_sq_set[j].valid
                  && (pending_sq_set[j].phys_reg == idx) )
```

Or `pending_sq_set[j].phys_reg` should store a flat index rather than a full `PhysRegId`. As written, the comparison is between a `PhysRegId` (in the slot) and a `PhysRegId` (the argument), which requires `PhysRegId` equality comparison. For hardware synthesis, this should be an integer index comparison.

### 2.6 [Minor] `getReg` Interface Bandwidth vs Parameter Inconsistency

**Lines:** 29 vs 315

- The `getReg` interface table (line 29) states bandwidth as `MaxRenameWidth × MaxSrcRegs`.
- The `NumRenameReadPorts` parameter (line 315) states: `MaxRenameWidth × MaxSrcRegs (+ WAW: × MaxDestRegs for ISAs with non-serializing misc)`.

The WAW hazard check (line 31) calls `getReg(prev_dest)` for destination registers, which are separate from source registers. The interface bandwidth should be `MaxRenameWidth × (MaxSrcRegs + MaxDestRegs)` for ISAs with non-serializing misc registers, or the WAW reads should be listed as a separate sub-interface. The notation "(+ WAW: × MaxDestRegs)" is ambiguous — it reads as multiplying by `MaxDestRegs` rather than adding `MaxRenameWidth × MaxDestRegs` read ports.

---

## 3. Consistency

### 3.1 Internal Consistency

The spec is largely internally consistent. Key consistencies verified:

- **All-ready reset invariant:** Line 65 (free registers = 1), line 37 (reset to 1), line 149 (reset pseudocode sets 1), line 167 (reset to 1) — all consistent.
- **Priority arbitration:** Section 2.5.2 rationale, Section 3.5 pseudocode (squash > unset > wb), and Section 4.5 priority statement are consistent.
- **`isAlwaysReady` short-circuit:** All four methods (Sections 3.1–3.4) include the check, consistent with Section 1.4/2.3.
- **IQ does not read Scoreboard:** Line 7 (intro), line 29 (only Rename calls getReg), line 316 (NumIQReadPorts = 0), line 223 (IQ reads iqii_src_ready from Rename) — all consistent.
- **Write bandwidth:** Interface tables (lines 19–21) match Section 2.2 buffer declarations (lines 73–75) and parameter table (lines 309–314).

### 3.2 [Minor] `setRegSquash` Filtering: Claim vs Enforcement

**Lines:** 21 vs 117–121

Line 21 states:

> Caller filters out renameable registers (redundant) and asserts only for non-serializing fixed-mapping registers.

This is presented as a statement of fact about the caller. However, the `setRegSquash` method pseudocode (lines 117–121) does not enforce this filtering — it only short-circuits on `isAlwaysReady`, which does not filter renameable registers (renameable registers have `isAlwaysReady = false`). If a caller violates the claimed filtering (e.g., asserts `setRegSquash` for a renameable register), the Scoreboard would process it, consuming a pending slot and a write-port arbitration slot. The spec should either:
- State the filtering as a **requirement** (MUST/SHALL) that the caller must satisfy, and note that Scoreboard behavior is undefined if violated; OR
- Add a Scoreboard-side filter to drop `setRegSquash` for renameable registers.

The gem5 spec (Section 3.4) uses "must" language: "A hardware implementation **must** filter `sq_sb_set_req_valid` to assert only for non-serializing fixed-mapping registers."

### 3.3 [Minor] Lifecycle Diagram: "Ready" vs "Free" State Distinction

**Lines:** 231–244 and 360–374 (O3_Execution_Spec)

The lifecycle diagram in Section 5.1 distinguishes "Ready (ready=1)" and "Free (ready=1)" as separate states with a transition between them. Both states have the Scoreboard bit = 1. The Scoreboard has no hardware state that distinguishes these — the distinction is a pipeline/FreeList-level concept (whether the register is allocated or on the FreeList). The per-entry state machine in Section 6 correctly shows only two states. The lifecycle diagram is not wrong (it shows the pipeline-level lifecycle), but it could be clearer that "Ready" and "Free" are identical from the Scoreboard's perspective.

### 3.4 Consistency with O3_Execution_Spec.md

The CL Scoreboard spec is largely consistent with `O3_Execution_Spec.md`:

| Aspect | O3_Execution_Spec | CL Scoreboard Spec | Consistent? |
|--------|-------------------|--------------------|-------------|
| Operations: unsetReg ← Rename | Line 213 | Line 19 | ✓ |
| Operations: setReg ← Writeback | Line 214 | Line 20 | ✓ |
| Operations: getReg ← Rename only | Line 215 ("The IQ does NOT query the main Scoreboard") | Line 7, 316 | ✓ |
| IQ internal shadow | Line 133 | Line 7 (referenced) | ✓ |
| Flat bit-vector 1=ready, 0=busy | Lines 198–199 | Line 51 | ✓ |
| Initial state all 1 (ready) | Line 201 | Lines 37, 65 | ✓ |
| Squash recovery by Rename | Line 524 | Line 21 (setRegSquash) | ✓ |
| Writeback ordering: wakeDependents → setReg | Line 349 | Line 225 (noted that IQ wakeup is separate) | ✓ |

One point of divergence: O3_Execution_Spec (line 214) shows only one `setReg` operation (from Writeback), while the CL spec splits `setReg` into `setReg` (WB) and `setRegSquash` (Rename squash). This is a valid CL adaptation due to different bypass requirements; both gem5 and the O3 spec acknowledge that Rename performs squash recovery `setReg`, but list it under the same method name. The CL separation is a reasonable timing-modeling choice.

---

## 4. Hardware-Friendly / CL Implementation-Friendly

### 4.1 Positive Aspects

- **Registered writes, combinational reads:** Write methods buffer into pending slots and commit via `@update_ff`; reads are combinational. This is a clean, synthesizable design pattern.
- **Clear state elements:** `state_regScoreBoard` is the only state register; `is_always_ready` is a ROM/LUT; pending buffers are clearly defined.
- **No combinational loops:** The only combinational bypass is `pending_sq_set → getReg`, which is a feedforward path from a CalleeIfcCL method to another CalleeIfcCL method. The method ordering constraint `M(setRegSquash) < M(getReg)` (line 196) prevents ambiguity.
- **Priority mux for arbitration:** The per-entry priority mux (lines 152–161) is straightforward to implement as combinational logic before the registered write.
- **Positional slot allocation (line 79):** Fixed wiring from method-call position to pending slot index avoids dynamic allocation logic (no free-list for slots).

### 4.2 [Major] Ambiguous `pending_*` Buffer Semantics

**Lines:** 67–79, 160, 180

The spec states (line 77):

> The last consumer clears each slot: `@update_ff` clears all three after committing; `getReg` only reads `pending_sq_set` (does not clear it).

And (line 180):

> No `@update_once` block is required — the Scoreboard makes no external calls and has no inter-block caller logic.

**Problem:** In PyMTL3 CL modeling, there is a tension:
- If `pending_*` buffers are **state registers** (written with `<<=` in `@update_ff`), then Layer 1 methods should not write to them with `=` (that would write state from a combinational context, which is not synthesizable RTL).
- If `pending_*` buffers are **combinational wires**, they need default values each cycle (valid=0), typically set by an `@update_once` block, which the spec explicitly says is not needed.

The spec needs to clarify the CL modeling pattern:
1. Are `pending_*` entries state registers (valid bit + data) that are set by method calls (via CL `CallerIfc`/`CalleeIfc` rdy/enable semantics) and cleared by `@update_ff` after commit? OR
2. Are `pending_*` combinational wires set by method calls, requiring an `@update_once` block to default them to invalid each cycle?

If (1), then method calls cannot directly `=` assign to state registers; the CL `CalleeIfcCL` method should set a "request" that is latched. If (2), the claim "no `@update_once` is required" is incorrect.

This is a critical implementation detail for anyone writing the PyMTL3 CL model.

### 4.3 [Minor] No Reset Gating in Method Logic

**Lines:** 37 (interfaces) vs 95–136 (methods)

Section 1.3 states: "Queries and writes arriving during the reset cycle are ignored." However, none of the four method pseudocode blocks (Sections 3.1–3.4) check for reset. If a method is called during reset, it will write to `pending_*` or read from `state_regScoreBoard` normally. The `@update_ff` reset clause (lines 147–151) returns early without processing pending writes, so pending writes during reset would not be committed in that cycle — but they would remain in pending buffers and be committed in the next cycle (after reset deasserts), violating the "ignored" requirement.

Since the pipeline must be fully drained before reset (line 37), this is an edge case, but the gating should be specified either in the methods or in the `@update_ff` reset clause (which should also clear pending entries before new method calls can populate them — but tick ordering matters here).

### 4.4 No Combinational Loops Verified

The bypass path `setRegSquash → pending_sq_set → getReg` is feedforward with an explicit ordering constraint (line 196). There are no feedback paths from `getReg` back to any write method. No combinational loops exist.

---

## 5. Conciseness

### 5.1 Assessment

The CL spec is **appropriately concise** at 319 lines. It avoids the extensive exploration/justification prose present in the gem5 spec (banking options, ISA-specific analysis, CAM cost tables, remapping table analysis, clock gating, SMT multiplexing, option tradeoffs). It focuses on the essential CL implementation: interfaces, state, operations, timing, arbitration, and parameters.

### 5.2 Appropriate Omissions

The following items from the gem5 spec are correctly omitted as unnecessary for CL implementation:

- Detailed read-port sharing options (shared vs separate ports, multi-cycle query) — CL spec picks one approach (Rename-initiated propagation) and specifies it
- Banking by register class — implementation choice
- ISA-specific misc register analysis (x86/RISC-V/ARM per-register breakdown) — ISA configuration
- Bypass CAM cost analysis and width-dependent recommendations — physical design
- Parity/error detection — optional reliability feature
- SMT signal multiplexing — should be present if SMT is in scope, but is an SMT feature
- `std::vector<bool>` packing note — C++ artifact
- Remapping table (option b) analysis — not recommended
- Cross-block resolution history (X-12 through X-15 notes) — process tracking

### 5.3 [Minor] Potentially Redundant Content

- **Storage implementation recommendation (line 319):** The note about flip-flop arrays vs multi-ported register files is useful, but could mention banking (from gem5 spec) as the preferred strategy for larger configurations, aligning with the gem5 spec's recommendation.

- **Section 5.2/5.3 data flow diagrams (lines 250–268):** These diagrams are consistent with the rest of the spec and not redundant — they provide useful cross-block context.

The spec contains **no legacy functions, change history, or irrelevant information** for CL implementation. It is significantly more concise than the gem5 spec (≈875 lines) while covering the essential functional behavior.

---

## 6. Recommendations

1. **[Critical]** Resolve the intra-rename-group dependency issue (Section 2.1): Either add same-cycle `pending_unset` bypass to `getReg`, or document that Rename must handle intra-group dependency resolution internally (and reference the Rename block spec).
2. **[Major]** Define or remove `s.reset` in the reset condition (line 147); ensure interface Section 1.3 lists all reset signals.
3. **[Major]** Fix the state-machine diagram (lines 279–296) so `setReg(p)` correctly shows a `busy→ready` transition.
4. **[Major]** Add SMT support (signal multiplexing, tid-mux) if the CL O3 model targets SMT; otherwise explicitly state that the Scoreboard is single-threaded.
5. **[Major]** Clarify `pending_*` buffer semantics (state vs combinational) and the CL modeling pattern for clearing them.
6. **[Minor]** Define `call_arg_index`/`dest_idx` in method pseudocode using the named variables from Section 2.2.
7. **[Minor]** Fix the bypass comparison to use flat integer indices rather than `PhysRegId` object comparison.
8. **[Minor]** Update `getReg` interface bandwidth (line 29) to include WAW read ports, or clarify that WAW reads are multiplexed onto the same physical ports and separate the bandwidth specification.
9. **[Minor]** Strengthen the caller-filtering language for `setRegSquash` (line 21) from a statement of fact to a requirement (MUST/SHALL).
10. **[Minor]** Add reset gating to method pseudocode or clarify that draining makes this unnecessary.
