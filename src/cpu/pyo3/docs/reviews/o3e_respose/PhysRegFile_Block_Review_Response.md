# PhysRegFile Block — Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e/PhysRegFile_Block_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/PhysRegFile_Block_Spec.md`
> Evidence base: gem5 C++ (`src/cpu/o3/regfile.hh`, `src/cpu/o3/regfile.cc`, `src/cpu/o3/iew.cc`, `src/cpu/o3/inst_queue.cc`, `src/cpu/o3/scoreboard.hh`), sibling CL specs (IEW, Scoreboard), parent `O3_Execution_Spec.md`.

## Verdict

**ACCEPT WITH FIXES.** The CL PhysRegFile spec is well-structured, appropriately concise for a CL model (~380 lines vs. ~2600 in the gem5 spec), and correctly captures the essential functionality: per-class SRAM arrays, dual-index `PhysRegId`, combinational read / registered-write timing, and the data/ready-bit split with the Scoreboard. The gem5 C++ PhysRegFile is a thin storage class — `getReg` is a direct array read (`regfile.hh:181` `intRegFile.reg(idx)`), `setReg` is a direct array write (`regfile.hh:272` `intRegFile.reg(idx) = val`), with no bypass, no buffering, and no reset in C++ (these are HW constructs the CL spec correctly adds). The CL spec's registered-write refinement (buffer to `pending_*` → commit at `@update_ff`) is a correct and HW-friendly adaptation of gem5's instantaneous C++ write.

The review raises one **Blocker** (bypass contradiction with IEW §1.3) and one **Major** (three-way writeback ordering inconsistency). Both are **cross-block conflicts flagged for main-agent arbitration** — neither is unilaterally resolvable within the PhysRegFile spec. The key finding from gem5 verification: **the two "conflicts" dissolve once value-bypass is decomposed from readiness-bypass** (gem5 has no value bypass in the regfile, but the Scoreboard bit and IQ shadow flip combinationally). The remaining Minor/Nit findings are all valid, internally resolvable, and have concrete proposed fixes below.

---

## Issue-by-Issue Analysis

### Issue 1: Bypass contradiction with IEW spec (Blocker — CROSS-BLOCK, flagged for arbitration)

- **Review claim**: PhysRegFile §5.3 mandates *no* same-cycle write→read bypass; IEW §1.3 (line 55) *requires* the bypass ("PhysRegFile must forward same-cycle writeback data … Required when `RF_READ_LATENCY = 0` and back-to-back dependent issues occur"). Mutually exclusive.
- **Validity**: **Partially valid — but the conflict is a wording artifact, not a real semantic contradiction.** gem5 C++ evidence:
  - **PhysRegFile has NO bypass in C++.** `getReg` (`regfile.hh:172-203`) is a plain array read; `setReg` (`regfile.hh:263-294`) is a plain array write. There is no forwarding MUX, no comparators, no `pending_*` — both are direct `vector::operator[]` accesses.
  - **The PhysRegFile write happens at EXECUTE, not Writeback.** `iew.cc:1266` calls `inst->execute()` inside `executeInsts()`; this writes the regfile via the ExecContext. `writebackInsts()` (`iew.cc:1380-1427`) does **not** touch the PhysRegFile — it only calls `wakeDependents` (line 1407) and `scoreboard->setReg` (line 1416).
  - **The Scoreboard bit flips combinationally.** `scoreboard.hh:127` `regScoreBoard[phys_reg->flatIndex()] = true;` — immediate C++ assignment, no buffering.
  - **The IQ shadow scoreboard also flips combinationally inside `wakeDependents`.** `inst_queue.cc:1168` `regScoreboard[dest_reg->flatIndex()] = true;` runs inside the `wakeDependents` loop, in the same cycle as the dependency-graph walk (`inst_queue.cc:1143-1160`) and `addIfReady` (`inst_queue.cc:1155`).
  - **Net gem5 timing**: producer writes PhysRegFile at cycle N (Execute); wakeDependents + Scoreboard setReg at cycle N+1 (Writeback); consumer issues at cycle N+2 earliest and reads PhysRegFile at cycle N+2 (Execute). By cycle N+2 the producer's cycle-N write is long committed. **No same-cycle value bypass is ever exercised.**
- **HW-friendliness analysis (value-bypass vs readiness-bypass decomposition)**:
  - **VALUE bypass (PhysRegFile read seeing a same-cycle write)**: NOT needed and NOT HW-friendly. A real SRAM macro cannot combinational-write-then-read the same row in one cycle; the write data is captured at the clock edge and the read output reflects the pre-edge state. The PhysRegFile spec §5.3's no-bypass position is the correct HW model. gem5 happens to not need it either, because the write is staged one cycle earlier (Execute) than the wakeup (Writeback).
  - **READINESS bypass (Scoreboard bit flip + IQ wakeDependents)**: This **is** combinational in gem5 (`scoreboard.hh:127`, `inst_queue.cc:1168`) and **must** be combinational to support `IQ_WAKE_SELECT_CYCLES = 1` (same-cycle wakeup→select). But this is a small bit-array + dependency-graph walk, not an SRAM read — it is physically realizable as a combinational CAM+bitflip. This is the Scoreboard's concern, not the PhysRegFile's.
  - **The IEW spec §1.3 conflates the two.** Its wording ("PhysRegFile must forward same-cycle writeback data to a same-cycle read of the same physical register") implies a VALUE bypass through the PhysRegFile, which is neither needed (the consumer reads next cycle) nor HW-friendly. The IEW spec's actual intent — same-cycle wakeup→select — is satisfied by the Scoreboard's combinational flip, not by a PhysRegFile value bypass.
- **Recommendation**: **Flag for main-agent arbitration.** Recommend:
  1. **PhysRegFile §5.3 no-bypass position is CORRECT — keep as-is.** It matches gem5's effective behavior (write staged one cycle before read) and is HW-friendly.
  2. **IEW §1.3 (line 55) must be reworded** to remove the "PhysRegFile must forward same-cycle writeback data" claim. Replace with: "Same-cycle wakeup→select is enabled by the Scoreboard's combinational `setReg` and the IQ's combinational `wakeDependents` (which flips the IQ shadow scoreboard). The PhysRegFile value need not be bypassed: the dependent instruction reads the PhysRegFile in its Execute cycle (≥1 cycle after the producer's Writeback), by which time the producer's registered write has committed."
  3. **Optional CL-model note**: the PhysRegFile spec's choice to call `writeReg` in Phase C (Writeback) rather than Phase B (Execute) — as gem5 does — is a valid CL simplification that batches all writeback activity. It introduces a 1-cycle value-visibility delay vs. gem5 (write visible at N+1 instead of N), but this is harmless because the IQ wakeup→select path also completes at N+1, so the consumer cannot read until N+2 at the earliest. The no-bypass invariant holds.
- **Proposed spec change**: See Cross-Block Conflicts §1 below — not unilaterally applied.

### Issue 2: Three-way writeback ordering inconsistency (Major — CROSS-BLOCK, flagged for arbitration)

- **Review claim**: Phase C operation order differs across three specs:
  - `O3_Execution_Spec.md` §3.4: `setReg → wakeDependents → writeReg → wbUpdate`
  - `IEW_Block_Spec.md` §3 (line 359), §5 (line 543): `wakeDependents → setReg → rf_write → wb_rob_update`
  - `PhysRegFile_Block_Spec.md` §6.2: `writeReg → setReg → wakeDependents`
- **Validity**: **Valid — all three differ from each other, and none matches gem5 exactly.** gem5 C++ evidence:
  - **PhysRegFile write (`rf_write`) happens at EXECUTE stage**, not Writeback. `iew.cc:1266` `inst->execute()` writes the regfile via the ExecContext during `executeInsts()`. `writebackInsts()` (`iew.cc:1380-1427`) never calls `physicalRegisterFile->setReg`.
  - **Writeback stage actual order** (`iew.cc:writebackInsts`, lines 1407-1426):
    1. `instQueue.wakeDependents(inst)` — line 1407 (also flips IQ shadow scoreboard at `inst_queue.cc:1168`)
    2. `scoreboard->setReg(inst->renamedDestIdx(i))` — line 1416 (main Scoreboard flip)
    3. ROB/Commit update — via the time buffer `toCommit->insts[inst_num] = inst` (set in `instToCommit`, consumed by Commit)
  - **So gem5's true order is**: `rf_write (Execute, cycle N) → wakeDependents (Writeback, cycle N+1) → setReg (Writeback, cycle N+1) → wb_rob_update (Writeback, cycle N+1)`.
  - The CL model deviates from gem5 by moving `rf_write` into Phase C (Writeback). This is a deliberate CL simplification (batch all writeback activity in one phase). Given that deviation, the in-cycle ordering of the four operations becomes non-semantic in CL (all buffer to `pending_*` and commit at the `@update_ff` edge; no same-cycle data dependency between them — `wakeDependents` reads the dependency graph, not the regfile; `setReg` reads `phys_reg`, not the regfile; `rf_write` writes the regfile; `wb_rob_update` writes the ROB).
- **HW-friendliness analysis**: The in-cycle ordering is **non-semantic in CL** and **non-semantic for HW** (the four updates target independent structures: IQ dependency graph, Scoreboard bit-array, PhysRegFile SRAM, ROB). The only ordering constraint that matters is gem5's `wakeDependents`-before-`setReg` (both touch readiness, and `wakeDependents` also updates the IQ shadow — but in CL both are combinational and order-independent since they write independent bits). For an RTL converter, consistency across specs is the only real requirement.
- **Recommendation**: **Flag for main-agent arbitration.** Canonical CL ordering: **`wakeDependents → setReg → rf_write → wb_rob_update`** (the IEW spec's order). Rationale:
  - Matches gem5's `wakeDependents`-before-`setReg` order (`iew.cc:1407` before `iew.cc:1416`).
  - Puts the critical-path operations (wakeup, readiness) first and the off-critical-path operations (value write, ROB update) last — matches IEW §3.5's own "ordered for wakeup-select critical path" comment.
  - The CL model's choice to put `rf_write` in Phase C (vs. gem5's Phase B) is preserved; only the in-cycle ordering is standardized.
  - **Specs to update**:
    - `O3_Execution_Spec.md` §3.4: change `setReg → wakeDependents → writeReg → wbUpdate` to `wakeDependents → setReg → writeReg → wbUpdate`. Also add a note that in the CL model `rf_write` is staged in Phase C (vs. gem5's Execute), and that the in-cycle order is non-semantic (all buffer to `pending_*`).
    - `PhysRegFile_Block_Spec.md` §6.2: change `writeReg → setReg → wakeDependents` to `wakeDependents → setReg → writeReg` (drop the explicit `wb_rob_update` since it's outside PhysRegFile's scope).
    - `IEW_Block_Spec.md` §3/§5: **already matches** the canonical order — no change needed.
- **Proposed spec change**: See Cross-Block Conflicts §2 below — not unilaterally applied.

### Issue 3: Missing `getWritableReg()` / RMW semantics (Minor)

- **Review claim**: §2.2 has `byte_enable` but never explains it replaces gem5's `getWritableReg()` for partial wide-register updates.
- **Validity**: **Valid.** gem5 evidence: `regfile.hh:244-260` defines `getWritableReg(phys_reg)` returning a `void*` pointer into the Vec/VecPred/Mat array — this is the RMW path for partial wide-register updates (the caller gets a writable pointer, modifies bytes in-place, no explicit byte strobe). The scalar `setReg(phys_reg, RegVal)` overload (`regfile.hh:263-294`) handles Int/Float/VecElem/CC with full-width writes; the `void*` overload (`regfile.hh:297-333`) handles Vec/VecPred/Mat via `set(idx, val)`. The CL spec's `byte_enable` is the HW-friendly equivalent of the `getWritableReg()` pointer model — it replaces a software pointer with a hardware byte-write strobe.
- **HW adaptation assessment**: `byte_enable` is the correct HW equivalent. A `void*` pointer is not synthesizable; a per-byte write strobe is. This is a sound CL→HW refinement.
- **Recommendation**: **Fix (internal to PhysRegFile).** Add a one-paragraph note in §2.2.
- **Proposed spec change**: Append to §2.2 (after the `byte_enable` row):
  > **`byte_enable` rationale (gem5 cross-reference):** gem5's `getWritableReg()` (`regfile.hh:244-260`) returns a `void*` pointer into the Vec/VecPred/Mat array for partial wide-register updates (read-modify-write in software). The CL/HW model replaces this pointer with a per-byte write strobe (`byte_enable`): full-width writeback with `byte_enable = ALL_ONES` is the default (Approach 1); partial writes set only the relevant bytes. This is the HW-equivalent of `getWritableReg()` and avoids the non-synthesizable pointer model. See gem5 spec §2.3.4.

### Issue 4: SMT considerations not discussed (Minor)

- **Review claim**: §7 lists `MaxThreads = 1` but no statement that the model is single-thread-only or that SMT would require revisiting port-lock/reset semantics.
- **Validity**: **Valid.** gem5 evidence: the `PhysRegFile` constructor (`regfile.cc:52-83`) takes no thread-count parameter — it is inherently thread-agnostic. There is no per-thread tagging in `getReg`/`setReg` (`regfile.hh:172-333`). Thread isolation is provided entirely by per-thread RenameMaps ensuring disjoint physical register allocations (matching spec §3.2). The CL spec correctly states this in §3.2 but §7's `MaxThreads = 1` entry is then misleading without context.
- **HW adaptation assessment**: Thread-agnostic storage is the correct HW design. The omission is a documentation gap, not a correctness gap.
- **Recommendation**: **Fix (internal to PhysRegFile).** Add a note in §1.
- **Proposed spec change**: Append to §1 (after the "thread-agnostic" sentence):
  > **SMT:** The default CL model assumes `MaxThreads = 1`. The PhysRegFile is thread-agnostic by construction (no per-thread state, no `tid` field on `PhysRegId` — see §3.2); SMT support is provided by disjoint per-thread RenameMaps. A multi-threaded CL model would share this PhysRegFile unchanged but must revisit write-port oversubscription prevention (Writeback stage must arbitrate across threads) and post-reset init ordering. See gem5 spec §1, §5.5.

### Issue 5: Reset signal polarity / async-vs-sync not specified (Minor)

- **Review claim**: §4.4 says "on `rst_n` asserted" but does not state async vs. sync, or deassertion synchronization. gem5 spec §2.6 specifies "active-low asynchronous reset, deasserted synchronously."
- **Validity**: **Valid.** gem5 C++ has no reset at all (the `PhysRegFile` class has no `reset()` method, no `rst_n` parameter — `regfile.hh` / `regfile.cc` contain zero reset logic). Reset is purely a HW construct the CL spec adds; the spec should pin down its behavior to match the gem5 block spec §2.6.
- **HW adaptation assessment**: Active-low async-assert / sync-deassert is the standard SRAM macro reset convention and the correct HW choice. The CL `@update_ff` reset block (§4.4) naturally maps to a synchronous reset; the async-assert is a HW-level detail that doesn't affect CL semantics but should be stated for the RTL converter.
- **Recommendation**: **Fix (internal to PhysRegFile).** Add one line to §4.4.
- **Proposed spec change**: Append to §4.4 (before the reset actions block):
  > **Reset definition:** `rst_n` is active-low, asserted asynchronously, deasserted synchronously to the clock (matching gem5 spec §2.6). The CL `@update_ff` reset block models the synchronous deassertion phase.

### Issue 6: Pending-slot allocation ambiguity (Minor)

- **Review claim**: §4.2 pseudo-code says "Locate a free pending slot (round-robin or fixed port mapping)" — underspecified for RTL.
- **Validity**: **Valid.** gem5 C++ has no `pending_*` buffer (writes are instantaneous), so gem5 provides no guidance. The CL spec's `pending_*` buffer is a HW-friendly addition, and the slot-allocation policy is a CL/HW modeling decision that must be pinned down.
- **HW adaptation assessment**: "Fixed port mapping" (slot `w` ↔ writeback slot `w`) is the more HW-friendly choice: it eliminates runtime arbitration, maps directly to a fixed wiring of writeback slots to SRAM write ports, and is consistent with the spec's structural-prevention approach (no port oversubscription). Round-robin would add a stateful arbiter with no benefit given the no-oversubscription invariant.
- **Recommendation**: **Fix (internal to PhysRegFile).** Specify "fixed port mapping" as the default.
- **Proposed spec change**: Replace the §4.2 pseudo-code comment `# Locate a free pending slot (round-robin or fixed port mapping)` with:
  ```
  # Fixed port mapping: writeback slot w → pending slot w (no runtime arbitration;
  # the Writeback stage structurally guarantees ≤ WritePorts[class] writes/cycle)
  slot = w
  ```
  And add a sentence after the pseudo-code: "Pending-slot allocation uses **fixed port mapping** (writeback slot `w` ↔ pending slot `w`). The CL model assumes no port oversubscription (§2.2); runtime arbitration is unnecessary."

### Issue 7: `byte_enable` wire width convention for scalar classes (Minor)

- **Review claim**: §2.2 says "Scalar classes ignore this argument" but does not specify whether the wire is physically `MaxDataWidth/8` (uniform, per gem5 spec §4.3) or `DataWidth[class]/8` (per-class).
- **Validity**: **Valid.** gem5 C++ uses distinct typed RegFile instances per class (`intRegFile`, `floatRegFile`, `vectorRegFile`, etc. — `regfile.hh:59-68`), so there is no single uniform wire in C++. This is purely a HW-port-sizing decision for the CL/RTL model.
- **HW adaptation assessment**: Uniform `MaxDataWidth/8` is the more HW-friendly choice for a unified write-port bundle (matches gem5 spec §4.3's uniform-width convention); per-class widths would require a variable-width bus that complicates the writeback routing. Upper bits are ignored for scalar classes — a trivial MUX tie-off.
- **Recommendation**: **Fix (internal to PhysRegFile).** State the convention explicitly.
- **Proposed spec change**: Append to §2.2 (after the `byte_enable` row):
  > **Wire width convention:** `byte_enable` is sized uniformly as `MaxDataWidth/8` across all classes (matching gem5 spec §4.3's uniform write-bus width). Scalar classes (Int, Float, VecElem, CC) ignore the upper bits; only the lower `DataWidth[class]/8` bits are meaningful. This avoids a per-class variable-width bus in the writeback routing.

### Issue 8: `RF_WRITE_LATENCY = 1` timing consequences not noted (Minor)

- **Review claim**: §7 lists `RF_WRITE_LATENCY` but §5.1/§5.2 don't note that `RF_WRITE_LATENCY = 1` would shift Scoreboard `setReg` timing — a cross-block timing dependency.
- **Validity**: **Valid.** gem5 C++ has no `RF_WRITE_LATENCY` parameter (writes are instantaneous). The gem5 block spec §5.2 introduces it as a HW timing option. If the write is registered (1-cycle input register), the value commits at N+2 instead of N+1, so the Scoreboard `setReg` must be delayed to match — otherwise the IQ wakes a dependent that reads stale data.
- **HW adaptation assessment**: This is a real cross-block timing dependency. The CL model correctly assumes `RF_WRITE_LATENCY = 0` (single-cycle commit via `@update_ff`), but the spec should document the assumption and its cross-block consequence.
- **Recommendation**: **Fix (internal to PhysRegFile, with cross-reference).** Add a note in §5.2.
- **Proposed spec change**: Append to §5.2:
  > **`RF_WRITE_LATENCY > 0` note:** The CL model assumes `RF_WRITE_LATENCY = 0` (write buffered in cycle N, committed at the N→N+1 edge, visible at N+1). If a future RTL conversion uses `RF_WRITE_LATENCY = 1` (input register before the SRAM write), the value commits at N+2. The Scoreboard `setReg` timing must be delayed to match (N+2), otherwise the IQ would wake a dependent that reads stale data. This is a cross-block timing dependency requiring coordinated changes in the Scoreboard spec (see gem5 spec §5.2).

### Issue 9: Per-class write-port overflow not stated as fatal invariant (Minor)

- **Review claim**: §5.4 doesn't state that exceeding `WritePorts[class]` per class per cycle is a fatal invariant violation (only same-index conflicts are, in §2.2). gem5 spec §4.1/§7.3.2 defines overflow as fatal.
- **Validity**: **Valid.** gem5 C++ has no `WritePorts[class]` limit (writes are instantaneous and unbounded in C++ — the limit is a HW construct). The CL spec's `pending_*` buffer is sized to `WritePorts[class]`, so overflow would silently drop a write — a fatal invariant violation that must be stated.
- **HW adaptation assessment**: Stating the fatal invariant is the correct HW stance — the `pending_*` buffer is fixed-size, and silent drop would corrupt the architectural state.
- **Recommendation**: **Fix (internal to PhysRegFile).** Add to §5.4.
- **Proposed spec change**: Append to §5.4:
  > **Port overflow invariant:** Exceeding `WritePorts[class]` writes to a given class in a single cycle is a **fatal invariant violation**. The `pending_*` buffer is sized to exactly `WritePorts[class]` entries; overflow would silently drop a writeback and corrupt the architectural state. The Writeback stage structurally prevents this (see §2.2). gem5 spec §4.1/§7.3.2 defines the same overflow as fatal.

### Issue 10: `MaxThreads` in §7 parameter table (Nit)

- **Review claim**: §7 lists `MaxThreads = 1` but the PhysRegFile is thread-agnostic and never uses the value. Slightly misleading.
- **Validity**: **Valid.** gem5's `PhysRegFile` constructor (`regfile.cc:52-83`) takes no thread-count parameter. The CL spec's §3.2 correctly states the PhysRegFile is thread-agnostic, making the §7 entry redundant.
- **HW adaptation assessment**: N/A — documentation nit.
- **Recommendation**: **Fix (internal to PhysRegFile).** Annotate the §7 entry.
- **Proposed spec change**: Change the §7 `MaxThreads` row description to: "Not used by PhysRegFile logic (thread-agnostic — see §3.2); listed for parameter-table completeness." (Or drop the row entirely.)

### Issue 11: §3.2 "Critical CL rule" label is misleading (Nit)

- **Review claim**: §3.2 "Critical CL rule" is phrased as a CL-modeling rule but is really a HW-implementation note (the flat index need not be a wire).
- **Validity**: **Valid.** The content ("`flatIndex()` is a construction-time-only value … it need not be carried on the PhysRegId signal bundle as a separate wire") is a HW-implementation observation, not a CL-scheduling rule. Mislabeling could confuse an RTL converter about whether this is a PyMTL3 CL constraint.
- **HW adaptation assessment**: N/A — clarity nit.
- **Recommendation**: **Fix (internal to PhysRegFile).** Relabel.
- **Proposed spec change**: Change the §3.2 label from "**Critical CL rule:**" to "**Critical HW-implementation note:**".

### Issue 12: §5.3 "Optional bypass" paragraph is verbose (Nit)

- **Review claim**: §5.3 "Optional bypass" paragraph is verbose for a feature explicitly not modeled.
- **Validity**: **Valid.** The paragraph (lines 266) restates the bypass mechanism in detail despite the spec's no-bypass default. Given Issue 1's reconciliation (no-bypass is correct), the paragraph should be condensed.
- **HW adaptation assessment**: N/A — conciseness nit.
- **Recommendation**: **Fix (internal to PhysRegFile).** Condense to 1–2 sentences cross-referencing Issue 1's reconciliation.
- **Proposed spec change**: Replace the §5.3 "Optional bypass" paragraph with:
  > **Optional bypass (not modeled):** A same-cycle write→read value bypass is **not** in the default CL model. The no-bypass position is correct and HW-friendly (see Cross-Block Conflicts §1 for reconciliation with the IEW spec). A future RTL conversion requiring back-to-back dependent issue without a 1-cycle bubble could add a combinational forwarding path comparing `pending_*` entries against `readReg` arguments, but this is not recommended unless a specific workload mandates it.

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1: Write→read bypass

- **PhysRegFile view** (§5.3): **No same-cycle value bypass.** `writeReg` in cycle N buffers to `pending_*`; `@update_ff` commits at the N→N+1 edge; `readReg` in cycle N returns the old value, new value visible starting cycle N+1. Rationale: matches registered-write SRAM behavior; avoids combinational write→read path through SRAM.
- **IEW view** (§1.3, line 55): **Bypass required.** "PhysRegFile must forward same-cycle writeback data to a same-cycle read of the same physical register (combinational forwarding mux per read port). Required when `RF_READ_LATENCY = 0` and back-to-back dependent issues occur."
- **gem5 C++ behavior**:
  - **PhysRegFile has NO value bypass.** `getReg` (`regfile.hh:172-203`) and `setReg` (`regfile.hh:263-294`) are plain vector array access/write — no forwarding logic.
  - **PhysRegFile write happens at EXECUTE, not Writeback.** `iew.cc:1266` `inst->execute()` writes the regfile via the ExecContext inside `executeInsts()`. `writebackInsts()` (`iew.cc:1380-1427`) does **not** write the PhysRegFile.
  - **Scoreboard bit flips combinationally.** `scoreboard.hh:127` `regScoreBoard[phys_reg->flatIndex()] = true;` — immediate C++ assignment.
  - **IQ shadow scoreboard flips combinationally inside `wakeDependents`.** `inst_queue.cc:1168` `regScoreboard[dest_reg->flatIndex()] = true;` runs in the same call as the dependency-graph walk (`inst_queue.cc:1143-1160`) and `addIfReady` (`inst_queue.cc:1155`).
  - **Net timing**: producer writes regfile at cycle N (Execute); wakeDependents + Scoreboard `setReg` at cycle N+1 (Writeback); consumer issues at cycle N+2 earliest, reads regfile at cycle N+2 (Execute) — by which time the write is committed. **No same-cycle value bypass is ever exercised in gem5.**
- **HW-friendliness analysis (value-bypass vs readiness-bypass decomposition)**:
  - **VALUE bypass (PhysRegFile read seeing a same-cycle write)**: NOT needed and NOT HW-friendly. A real SRAM macro cannot combinational-write-then-read the same row in one cycle. The PhysRegFile spec §5.3's no-bypass position is the correct HW model. gem5 also doesn't need it because the write is staged one cycle earlier (Execute) than the wakeup (Writeback).
  - **READINESS bypass (Scoreboard bit flip + IQ `wakeDependents`)**: This **is** combinational in gem5 (`scoreboard.hh:127`, `inst_queue.cc:1168`) and **must** be combinational to support `IQ_WAKE_SELECT_CYCLES = 1`. But this is a small bit-array + dependency-graph walk, not an SRAM read — physically realizable as a combinational CAM+bitflip. This is the Scoreboard's concern, not the PhysRegFile's.
  - **The IEW spec §1.3 conflates the two.** Its wording ("PhysRegFile must forward same-cycle writeback data") implies a VALUE bypass through the PhysRegFile, which is neither needed (the consumer reads next cycle) nor HW-friendly. The IEW spec's actual intent — same-cycle wakeup→select — is satisfied by the Scoreboard's combinational flip, not by a PhysRegFile value bypass.
- **Recommendation**: **The two specs are NOT actually in conflict once value-bypass is decomposed from readiness-bypass.** Recommend:
  1. **PhysRegFile §5.3 no-bypass position is CORRECT — keep as-is.** It matches gem5's effective behavior and is HW-friendly.
  2. **IEW §1.3 (line 55) must be reworded** to remove the "PhysRegFile must forward same-cycle writeback data" claim. Replace with: "Same-cycle wakeup→select is enabled by the Scoreboard's combinational `setReg` and the IQ's combinational `wakeDependents` (which flips the IQ shadow scoreboard at `inst_queue.cc:1168`). The PhysRegFile value need not be bypassed: the dependent instruction reads the PhysRegFile in its Execute cycle (≥1 cycle after the producer's Writeback), by which time the producer's registered write has committed."
  3. **Optional CL-model note**: the PhysRegFile spec's choice to call `writeReg` in Phase C (Writeback) rather than Phase B (Execute) — as gem5 does — is a valid CL simplification that batches all writeback activity. It introduces a 1-cycle value-visibility delay vs. gem5 (write visible at N+1 instead of N), but this is harmless because the IQ wakeup→select path also completes at N+1, so the consumer cannot read until N+2 at the earliest. The no-bypass invariant holds.

### Conflict 2: Writeback Phase C ordering

- **PhysRegFile view** (§6.2): `writeReg → setReg → wakeDependents`
- **IEW view** (§3 line 359, §5 line 543): `wakeDependents → setReg → rf_write → wb_rob_update`
- **O3_Execution_Spec view** (§3.4): `setReg → wakeDependents → writeReg → wbUpdate`
- **gem5 C++ behavior** (actual order):
  - **`rf_write` at EXECUTE stage** (cycle N): `iew.cc:1266` `inst->execute()` writes the PhysRegFile via the ExecContext. This is **outside** `writebackInsts()`.
  - **Writeback stage** (cycle N+1, `iew.cc:writebackInsts` lines 1407-1426):
    1. `instQueue.wakeDependents(inst)` — `iew.cc:1407` (also flips IQ shadow scoreboard at `inst_queue.cc:1168`)
    2. `scoreboard->setReg(inst->renamedDestIdx(i))` — `iew.cc:1416`
    3. ROB/Commit update — via time buffer `toCommit->insts[inst_num]` (set in `instToCommit` at `iew.cc:1249, 1273`)
  - **Net gem5 order**: `rf_write (Execute, N) → wakeDependents (Writeback, N+1) → setReg (Writeback, N+1) → wb_rob_update (Writeback, N+1)`.
  - Note: none of the three CL specs matches gem5 exactly, because all three place `rf_write` in Phase C (Writeback), whereas gem5 places it in Execute. This is a deliberate CL simplification (batch all writeback activity in one phase).
- **HW-friendliness analysis (is ordering semantic in CL?)**:
  - **Non-semantic in CL.** All four operations target independent structures: `wakeDependents` (IQ dependency graph + IQ shadow scoreboard), `setReg` (main Scoreboard bit-array), `rf_write` (PhysRegFile SRAM), `wb_rob_update` (ROB). In the CL model, all four buffer to `pending_*` and commit at the `@update_ff` edge — no same-cycle data dependency between them. The in-cycle call order is purely presentation.
  - **Non-semantic for HW.** The four updates write independent storage structures with no combinational dependency. An RTL implementation would schedule them as four independent registered writes at the clock edge.
  - **The only ordering that matters**: gem5's `wakeDependents`-before-`setReg` (`iew.cc:1407` before `iew.cc:1416`), which reflects that `wakeDependents` also updates the IQ shadow scoreboard (`inst_queue.cc:1168`) — but even this is non-semantic since the IQ shadow and main Scoreboard are independent bits.
  - **For RTL converter clarity**, consistency across specs is the only real requirement. An inconsistent presentation could mislead an RTL converter into thinking order matters and adding unnecessary sequential constraints.
- **Recommendation**: **Canonical CL ordering: `wakeDependents → setReg → rf_write → wb_rob_update`** (the IEW spec's order). Rationale:
  - Matches gem5's `wakeDependents`-before-`setReg` order (`iew.cc:1407` before `iew.cc:1416`).
  - Puts critical-path operations (wakeup, readiness) first; off-critical-path operations (value write, ROB update) last — matches IEW §3.5's own "ordered for wakeup-select critical path" comment.
  - The CL model's choice to stage `rf_write` in Phase C (vs. gem5's Execute) is preserved; only the in-cycle ordering is standardized.
  - **Specs to update**:
    - `O3_Execution_Spec.md` §3.4: change `setReg → wakeDependents → writeReg → wbUpdate` to `wakeDependents → setReg → writeReg → wbUpdate`. Add a note that in the CL model `rf_write` is staged in Phase C (vs. gem5's Execute at `iew.cc:1266`), and that the in-cycle order is non-semantic (all buffer to `pending_*`).
    - `PhysRegFile_Block_Spec.md` §6.2: change `writeReg → setReg → wakeDependents` to `wakeDependents → setReg → writeReg` (drop the explicit `wb_rob_update` since it's outside PhysRegFile's scope).
    - `IEW_Block_Spec.md` §3/§5: **already matches** the canonical order — no change needed.

---

## Summary Table

| Issue | Validity | Action | Owner |
|-------|----------|--------|-------|
| 1. Bypass contradiction with IEW §1.3 (Blocker) | Valid (wording artifact) | CROSS-BLOCK: keep PhysRegFile no-bypass; reword IEW §1.3 to decompose value-bypass (not needed) from readiness-bypass (Scoreboard combinational flip) | Main-agent arbitration |
| 2. Three-way writeback ordering (Major) | Valid (all three differ from gem5) | CROSS-BLOCK: canonical order `wakeDependents → setReg → rf_write → wb_rob_update`; update O3_Execution_Spec §3.4 and PhysRegFile §6.2; IEW already matches | Main-agent arbitration |
| 3. Missing `getWritableReg()`/RMW (Minor) | Valid (`regfile.hh:244-260`) | Fix: add §2.2 note cross-referencing gem5 spec §2.3.4 | PhysRegFile spec |
| 4. SMT not discussed (Minor) | Valid (`regfile.cc:52-83` thread-agnostic) | Fix: add §1 note | PhysRegFile spec |
| 5. Reset polarity unspecified (Minor) | Valid (no reset in gem5 C++) | Fix: add §4.4 one-line reset definition matching gem5 spec §2.6 | PhysRegFile spec |
| 6. Pending-slot allocation ambiguous (Minor) | Valid (no `pending_*` in gem5) | Fix: specify "fixed port mapping" in §4.2 | PhysRegFile spec |
| 7. `byte_enable` width convention (Minor) | Valid (gem5 uses typed RegFiles, no uniform wire) | Fix: state uniform `MaxDataWidth/8` in §2.2 | PhysRegFile spec |
| 8. `RF_WRITE_LATENCY = 1` timing (Minor) | Valid (no param in gem5 C++) | Fix: add §5.2 note on Scoreboard timing shift | PhysRegFile spec |
| 9. Write-port overflow fatal invariant (Minor) | Valid (no port limit in gem5 C++) | Fix: add §5.4 fatal-invariant statement | PhysRegFile spec |
| 10. `MaxThreads` in §7 (Nit) | Valid (`regfile.cc:52-83` no thread param) | Fix: annotate or drop §7 row | PhysRegFile spec |
| 11. §3.2 "Critical CL rule" label (Nit) | Valid (HW note, not CL rule) | Fix: relabel as "Critical HW-implementation note" | PhysRegFile spec |
| 12. §5.3 "Optional bypass" verbose (Nit) | Valid | Fix: condense to 1–2 sentences cross-referencing Conflict 1 | PhysRegFile spec |
