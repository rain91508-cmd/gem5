# PhysRegFile CL Spec — Round 3 Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e_3/PhysRegFile_review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/PhysRegFile_Block_Spec.md`
> Evidence base: gem5 C++ (`src/cpu/o3/regfile.hh`, `src/cpu/o3/regfile.cc`, `src/cpu/regfile.hh`); gem5 block spec (`src/cpu/pyo3/docs/block_spec_gem5/PhysRegFile_Block_Spec.md` §9.5); sibling CL specs (`ReadOperand_Block_Spec.md` §1.2, `WriteBack_Block_Spec.md` §1.5); ADRs 0001, 0006, 0007, 0009.

## Verdict

**AGREE — APPROVED WITH MINOR REVISIONS.** All six round-3 issues (M-1, M-2, M-3, N-1, N-2, N-3) are valid in substance. The review's overall classification ("APPROVED WITH MINOR REVISIONS", no Critical/Major) is correct, and the round-2 per-port `writeReg_<w>` CalleeIfcCL fix, the `byte_enable` storage-width unification, the conditional-omission notes, and the `rf_read_ready` two-mode wording are all confirmed intact in the current spec text. No round-2 regression was introduced.

C++ verification confirms the substance of every issue, with one evidence correction (M-1: the cited line `regfile.hh:180-183` is the `IntRegClass` case, not the panic — the actual panic for `InvalidRegClass`/`MiscRegClass` is at `regfile.hh:200-201` for the scalar `getReg` and `regfile.hh:240` for the wide `getReg`, both via the `default:` arm).

**Issue disposition:**
- **5 issues are internal to PhysRegFile** (M-1, M-3, N-1, N-2, N-3) — directly fixable in this spec.
- **1 issue is partially internal with a cross-block dependency** (M-2) — the port-sizing paragraph is internal, but the proposed bound `WritebackWidth × MaxDestRegs` is inconsistent with both the existing PhysRegFile §7 parameterization (`WritePorts[class] = WritebackWidth`) and the WriteBack §1.5 interface (`rf_write_req_valid[WritebackWidth]`). The correct internal fix uses `WritePorts[class] = WritebackWidth`; the multi-dest sizing question is flagged for main-agent arbitration against the WriteBack spec (which has its own internal ambiguity about whether `WritebackWidth` is per-instruction or per-dest in §3.2 vs §1.5).

No cross-block architectural conflicts remain from round-2; the only cross-block item this round is the M-2 multi-dest port-budget bound, which is a parameter-derivation clarification, not an architectural conflict.

---

## Issue-by-Issue Analysis

### M-1: Missing specification for invalid-class read behavior (review: Minor)

- **Location:** CL spec §2.1 (line 31-41), §4.1 (lines 176-180).
- **Review claim:** The write interface (§2.2 line 59) explicitly gates `InvalidRegClass`/`MiscRegClass` at the source, but the read interface (§2.1) and read pseudocode (§4.1) do not specify behavior for these classes. The gem5 spec §9.5 recommends "reads return zero" as a defensive HW behavior; the CL spec should state this.
- **C++ verification:**
  - The scalar `getReg` (`regfile.hh:172-203`) switch has explicit cases for `IntRegClass`, `FloatRegClass`, `VecElemClass`, `CCRegClass` only; both `InvalidRegClass` and `MiscRegClass` fall through to `default: panic("Unsupported register class type %d.", type)` at **`regfile.hh:200-201`** (NOT `regfile.hh:180-183` as the review cites — lines 180-183 are the `case IntRegClass:` block).
  - The wide `getReg` (`regfile.hh:205-242`) similarly panics at **`regfile.hh:240`** (`default: panic("Unrecognized register class type %d.", type)`); neither `InvalidRegClass` nor `MiscRegClass` has a case.
  - Asymmetry on the write side: the scalar `setReg` (`regfile.hh:262-294`) has an explicit `case InvalidRegClass: break;` no-op at `regfile.hh:269-270`, but the wide `setReg` (`regfile.hh:296-333`) does NOT — `InvalidRegClass` would panic at `regfile.hh:330-331`. The CL spec §2.2 line 59 correctly gates both overloads at the source (WriteBack prevents `rf_write_req_valid` assertion for these classes), so the no-op vs. panic asymmetry is not exposed.
  - The gem5 spec §9.5 (`block_spec_gem5/PhysRegFile_Block_Spec.md:2375-2385`) explicitly states: "If a defensive hardware implementation chooses to handle InvalidRegClass requests gracefully rather than preventing them structurally, the behavior should be: writes are silently ignored (no SRAM access), reads return zero." This is a **defensive HW recommendation**, distinct from the C++ panic behavior.
- **Deviation analysis:** The CL spec's structural-prevention approach (ReadOperand gates invalid/Misc reads at the source, §2.1 line 41 / §5.4) is the primary correctness mechanism and matches the gem5 spec's "must never be asserted" interface contract. The defensive "reads return zero" is a secondary X-propagation guard for RTL robustness — it is a HW-implementation adaptation, not a gem5 deviation. Adding it to the CL spec brings it into parity with the gem5 spec §9.5 and improves RTL convertibility.
- **Validity:** **VALID.** The substance is correct; the only inaccuracy is the cited C++ line number (`regfile.hh:180-183` should be `regfile.hh:200-201` for the scalar `getReg` panic, plus `regfile.hh:240` for the wide `getReg` panic). The round-2 finding PRF-R7-M1 already established that `MiscRegClass` joins `InvalidRegClass` in the panic-class list — the CL spec's M-1 fix should mention both classes (the review's proposed text already does).
- **Decision:** Internal. Adopt the review's suggested fix with corrected C++ references.
- **Proposed spec change:** Add the following sentence at the end of §2.1 (after line 41, before "Wide register reads"):

  > **InvalidRegClass / MiscRegClass read behavior:** `readReg` must never be invoked for these classes in correct operation — the ReadOperand stage gates them at the source (§5.4 structural prevention). A defensive CL/RTL implementation may return zero for invalid-class reads to avoid propagating X values; this matches the gem5 block spec §9.5 defensive recommendation. (gem5 C++ behavior: `getReg()` panics via the `default` arm at `regfile.hh:200-201` (scalar) and `regfile.hh:240` (wide) — `InvalidRegClass` and `MiscRegClass` both reach this arm.) The CL model's structural-prevention invariant is the primary correctness mechanism; the defensive zero-return is secondary.

- **Owner:** PhysRegFile spec (internal).

---

### M-2: Port budget parameters not derived from microarchitectural parameters (review: Minor)

- **Location:** CL spec §2.1 (line 41), §2.2 (line 57), §3.1 (lines 79-85), §7 (lines 380-393).
- **Review claim:** `ReadPorts[class]` and `WritePorts[class]` are parameters but their derivation from `MaxWidth × MaxSrcRegs` (read) and `WritebackWidth × MaxDestRegs` (write) is not stated; implementers must reverse-engineer from sibling specs.
- **C++ verification:** gem5 C++ has **no port limits** — `setReg` (`regfile.hh:262-294`, `regfile.hh:296-333`) and `getReg` (`regfile.hh:172-203`, `regfile.hh:205-242`) are unbounded direct `vector::operator[]` / `memcpy` accesses. The per-class port budgets are purely CL/HW enrichments (the spec already says so at §5.4 line 298). Therefore the port-sizing constraint cannot be derived from C++ — it must be derived from the sibling spec interfaces.
- **Sibling spec verification:**
  - **Read side:** ReadOperand §1.2 (line 38) defines `rf_read_req_valid[MaxWidth × MaxSrcRegs]` — the per-cycle read-request array is sized `MaxWidth × MaxSrcRegs` total (distributed across classes). The round-3 review's read-side bound "`ReadPorts[class]` must be ≥ the maximum number of source operands of `class` that can be issued in a single cycle (bounded by `MaxWidth × MaxSrcRegs`)" is consistent with this interface.
  - **Write side:** WriteBack §1.5 (lines 82-85) defines `rf_write_req_valid[WritebackWidth]`, `rf_write_phys_reg[WritebackWidth]`, `rf_write_data[WritebackWidth]`, `rf_write_reg_class[WritebackWidth]` — the per-cycle write-request array is sized `WritebackWidth` total (across all dests and all classes). The WriteBack §1.5 multi-dest note says: "WriteBack asserts `rf_write_req_valid` for each valid entry in `fu_complete_result_data[MaxDestRegs]`, up to the writeback width. All dests are written in a single Phase C cycle."
- **Conflict with the review's proposed bound:** The review's proposed fix states "`WritePorts[class]` must be ≥ ... bounded by `WritebackWidth × MaxDestRegs`." This bound is **inconsistent with both**:
  1. The existing PhysRegFile §7 parameterization: `WritePorts_Int = WritebackWidth` (typical: 2-4), and similarly for all other classes — `WritePorts[class] = WritebackWidth`, NOT `WritebackWidth × MaxDestRegs`.
  2. The WriteBack §1.5 interface: `rf_write_req_valid[WritebackWidth]` caps the per-cycle total writes at `WritebackWidth`, not `WritebackWidth × MaxDestRegs`.
- **Cross-block concern (WriteBack-internal ambiguity):** The WriteBack §3.2 pseudocode (`for inst in pendingWBQueue_head[:WritebackWidth]:` then `for d in 0..inst.dest_count-1:`) iterates `WritebackWidth` instructions per cycle and writes up to `inst.dest_count` dests per instruction — generating up to `WritebackWidth × MaxDestRegs` writes per cycle. This **contradicts** the §1.5 interface array (`rf_write_req_valid[WritebackWidth]`). Either `WritebackWidth` is per-dest (§1.5 interpretation, consistent with PhysRegFile §7) or per-instruction (§3.2 interpretation, requiring `WritePorts[class]` to scale with `MaxDestRegs`). This is a WriteBack-internal inconsistency that affects the PhysRegFile port-sizing derivation.
- **Validity:** **PARTIALLY VALID.** The internal gap is real — the spec needs an explicit port-sizing paragraph. However, the review's proposed bound `WritebackWidth × MaxDestRegs` is incorrect; the correct bound (consistent with both the existing PhysRegFile §7 parameterization and the WriteBack §1.5 interface) is `WritePorts[class] = WritebackWidth` per class, with the implicit constraint `MaxDestRegs ≤ WritebackWidth` for the "all dests in one Phase C cycle" claim to hold. The `WritebackWidth × MaxDestRegs` bound would require either resizing the WriteBack interface array or the PhysRegFile `WritePorts[class]` parameter — both are inconsistent with the current specs.
- **Decision:** Internal fix for the port-sizing paragraph (using `WritePorts[class] = WritebackWidth`), plus a cross-block flag for the WriteBack §3.2 vs §1.5 `WritebackWidth` ambiguity.
- **Proposed spec change (PhysRegFile-side, internal):** Add the following paragraph after §2.2 line 57 (and reference it from §2.1 line 41):

  > **Port sizing constraint:** `ReadPorts[class]` must be ≥ the maximum number of source operands of `class` that can be issued in a single cycle. The total read-request bandwidth is bounded by `MaxWidth × MaxSrcRegs` (per ReadOperand §1.2); the per-class distribution depends on the ISA's source-operand class mix. `WritePorts[class]` must be ≥ the maximum number of destinations of `class` that can be written back in a single cycle. The total write-request bandwidth is bounded by `WritebackWidth` (per WriteBack §1.5, `rf_write_req_valid[WritebackWidth]`); the safe per-class provisioning is `WritePorts[class] = WritebackWidth` (any class could in principle receive all `WritebackWidth` writes in one cycle if all dests happen to be that class). The IQ and WriteBack stage structurally guarantee these bounds are never exceeded. **Multi-dest constraint:** for the WriteBack §1.5 "all dests in one Phase C cycle" claim to hold, the ISA-level constraint `MaxDestRegs ≤ WritebackWidth` must be satisfied; otherwise multi-dest writes must split across cycles (see WriteBack §3.2 — flag for cross-block reconciliation).

  No change to the §7 parameter table (`WritePorts[class] = WritebackWidth` is already correct).

- **Cross-block flag:** The WriteBack spec §3.2 pseudocode iterates `WritebackWidth` instructions per cycle (each writing up to `MaxDestRegs` dests), contradicting the §1.5 interface array `rf_write_req_valid[WritebackWidth]`. This is a WriteBack-internal ambiguity (per-instruction vs. per-dest `WritebackWidth`) that affects the PhysRegFile port-sizing derivation. Flag for main-agent arbitration: the WriteBack spec should clarify whether `WritebackWidth` is per-instruction (requiring `WritePorts[class]` to scale with `MaxDestRegs`) or per-dest (consistent with the current PhysRegFile §7 parameterization). The PhysRegFile spec assumes the per-dest interpretation (matching §1.5).
- **Owner:** PhysRegFile spec (internal fix) + main-agent arbitration for the WriteBack §3.2/§1.5 ambiguity.

---

### M-3: Interface signal/method decomposition not explicitly bridged to sibling specs (review: Minor)

- **Location:** CL spec §2 (lines 27-67).
- **Review claim:** The PhysRegFile spec uses method-based `CalleeIfcCL` calls (`readReg`, `writeReg_<w>`); sibling specs (ReadOperand §1.2, WriteBack §1.5) use flattened signal bundles. A bridging note would help implementers connect the two views.
- **C++ verification:** N/A — this is a CL-modeling presentation concern, not a C++ derivation. The gem5 C++ uses direct function calls (`getReg`/`setReg`), which map more naturally to the method-based CL view; the flattened signal bundles are a CL/HW-routing presentation.
- **Sibling spec verification:**
  - ReadOperand §1.2 (lines 36-42): defines `rf_read_req_valid[MaxWidth × MaxSrcRegs]`, `rf_read_phys_reg[MaxWidth × MaxSrcRegs]`, `rf_read_reg_class[MaxWidth × MaxSrcRegs]`, `rf_read_data[MaxWidth × MaxSrcRegs]`, `rf_read_ready` — flattened signal bundle. ✓ (matches the review's claim)
  - WriteBack §1.5 (lines 80-85): defines `rf_write_req_valid[WritebackWidth]`, `rf_write_phys_reg[WritebackWidth]`, `rf_write_data[WritebackWidth]`, `rf_write_reg_class[WritebackWidth]` — flattened signal bundle, no `byte_enable`. ✓ (matches the review's claim)
- **Consistency check:** The PhysRegFile spec §3.2 line 102 already states that `flatIndex()` is "construction-time-only" and "need not be carried on the PhysRegId signal bundle as a separate wire (it is derivable from `(classValue, index)` via the offset table in §3.3)." The review's proposed bridging text ("`rf_read_reg_class[]` and `rf_write_reg_class[]` carry `classValue()` while `rf_read_phys_reg[]` and `rf_write_phys_reg[]` carry `index()`") is consistent with this. The `byte_enable` omission in the WriteBack interface is consistent with the PhysRegFile §2.2 line 55 default-all-1s convention — wide-partial-write instructions (if any) would drive it explicitly, but the default interface omits it.
- **Validity:** **VALID.** The bridging note is a useful clarification for implementers; it does not introduce any new constraint or deviation.
- **Decision:** Internal. Adopt the review's suggested fix.
- **Proposed spec change:** Add the following paragraph after §2 line 28 (before §2.1):

  > **Interface decomposition note:** At the block boundary, the method arguments decompose into signal bundles as defined in ReadOperand_Block_Spec.md §1.2 (read) and WriteBack_Block_Spec.md §1.5 (write). A `PhysRegId` is a `BitStruct` containing `classValue()` and `index()` fields; `rf_read_reg_class[]` and `rf_write_reg_class[]` carry `classValue()` while `rf_read_phys_reg[]` and `rf_write_phys_reg[]` carry `index()`. The `flatIndex()` field is construction-time-only (§3.2) and is not carried on the signal bundle. The `byte_enable` argument (§2.2) defaults to all-1s (full write) and is omitted from the WriteBack signal bundle; wide-partial-write instructions (if any) drive it explicitly via a separate side-band signal.

- **Owner:** PhysRegFile spec (internal).

---

### N-1: Fragile line-number reference in §3.5 (review: Nit)

- **Location:** CL spec §3.5 (line 145).
- **Review claim:** The byte_enable field description references "§4.3 line 221" — line numbers are not stable across spec revisions. Section references are sufficient.
- **Verification:** Confirmed — the §3.5 line 145 text reads "(the commit loop iterates only `DataWidth[cls]/8` bytes — §4.3 line 221)". The §4.3 commit pseudocode is at lines 217-232 of the current spec; the `for b in range(DataWidth[cls]/8)` loop is at line 226. The line number "221" is stale (it likely pointed to the loop in an earlier revision).
- **Validity:** **VALID.** Trivial fix.
- **Decision:** Internal. Adopt the review's suggested fix.
- **Proposed spec change:** In §3.5 line 145, replace "§4.3 line 221" with "§4.3".
- **Owner:** PhysRegFile spec (internal).

---

### N-2: Missing assertion for same-index write conflict (review: Nit)

- **Location:** CL spec §4.3 (commit logic, line 147 / pseudocode lines 218-232), §2.2 (line 57).
- **Review claim:** The spec states the same-`(cls, idx)` write conflict invariant in prose (§2.2 line 57, §3.5 line 147) but the §4.3 commit pseudocode does not include a CL assertion. Adding one would improve debuggability.
- **C++ verification:** N/A — gem5 C++ has no `pending_*` buffer (writes are instantaneous `vector::operator[]`), so the same-cycle same-index write conflict is structurally impossible in C++. The invariant is purely a CL/HW construct (the spec already says so at §3.5 line 147: "the CL model assumes at most one write per SRAM row per cycle"). The assertion is a CL-modeling debuggability concern, not a C++ derivation.
- **Validity:** **VALID.** The assertion is appropriate for CL model debuggability — it catches WriteBack-stage invariant violations early (before the silent drop corrupts architectural state, per §5.4 line 300). The suggested pseudocode structure (per-class, per-pair check) is consistent with the per-class `pending_*` buffer layout (§3.5).
- **Decision:** Internal. Adopt the review's suggested fix (assertion bullet is preferred over inline pseudocode — keeps the commit pseudocode focused on the commit logic).
- **Proposed spec change:** Add a properties bullet to §4.3 (after the existing properties bullets, around line 237):

  > - **CL model invariant assertion:** the CL model should assert that no two valid `pending_*[cls]` entries share the same `(cls, index)` in a single cycle. This catches WriteBack-stage invariant violations (§2.2 line 57) before the silent drop corrupts architectural state (§5.4 line 300). Suggested assertion form:
    ```python
    for cls in renameable_classes:
        for w0 in range(WritePorts[cls]):
            if pending_*[cls][w0].valid:
                for w1 in range(w0+1, WritePorts[cls]):
                    if pending_*[cls][w1].valid:
                        assert pending_*[cls][w0].index != pending_*[cls][w1].index
    ```

- **Owner:** PhysRegFile spec (internal).

---

### N-3: `rf_read_ready` optional vs default — wording alignment (review: Nit)

- **Location:** CL spec §2.1 (line 39).
- **Review claim:** The current wording "Default configuration: omitted (tied to 1)" could be misread as the signal being absent from the interface entirely. The signal always exists in the method-based `CalleeIfcCL` interface (as a return-channel ready signal) but is permanently asserted in the default configuration.
- **C++ verification:** N/A — there is no `rf_read_ready` signal in gem5 C++ (`getReg` is a plain array access with no backpressure path). The signal is purely a HW enrichment the CL spec adds (§5.4 line 298 already states this). This is a presentation refinement of the round-2 Issue 5 fix.
- **Round-2 context:** The round-2 response Issue 5 already reworded §2.1 to separate the two modes (default structural-prevention vs. optional safety-net). The round-3 N-3 is a further refinement: replace "omitted (tied to 1)" with "permanently asserted (tied to 1)" to make explicit that the signal exists in the interface but is always 1 in the default config.
- **Validity:** **VALID (Nit).** The proposed rewording is more PyMTL3-idiomatic: a `CalleeIfcCL` return-channel ready signal always exists in the interface; "permanently asserted" is more precise than "omitted".
- **Decision:** Internal. Adopt the review's suggested fix.
- **Proposed spec change:** In §2.1 line 39, replace:

  > `rf_read_ready` (optional) | 1 | PhysRegFile → Caller | Combinational backpressure: asserted when all valid read requests can be serviced by per-class read ports this cycle. **Default configuration: omitted (tied to 1).** The IQ structurally prevents port overflow (§5.4), so backpressure is never exercised in normal operation.

  with:

  > `rf_read_ready` (optional) | 1 | PhysRegFile → Caller | Combinational backpressure: asserted when all valid read requests can be serviced by per-class read ports this cycle. **Default configuration: permanently asserted (tied to 1); the IQ structurally prevents port overflow (§5.4) so backpressure is never exercised.** The signal always exists in the `CalleeIfcCL` return channel; "permanently asserted" means the CL model ties it to 1 rather than computing it from per-class port pressure.

- **Owner:** PhysRegFile spec (internal).

---

## Cross-Block Conflicts

### CB-1: WriteBack `WritebackWidth` ambiguity (per-instruction vs. per-dest) — affects M-2

- **Source:** M-2 port-sizing derivation.
- **Conflict:** The WriteBack spec §1.5 defines `rf_write_req_valid[WritebackWidth]` (per-cycle total writes capped at `WritebackWidth`, consistent with the PhysRegFile §7 parameterization `WritePorts[class] = WritebackWidth`). However, the WriteBack spec §3.2 pseudocode iterates `for inst in pendingWBQueue_head[:WritebackWidth]:` (per-instruction) and then `for d in 0..inst.dest_count-1:` (per-dest within instruction), generating up to `WritebackWidth × MaxDestRegs` writes per cycle — contradicting the §1.5 interface array.
- **Impact on PhysRegFile:** The PhysRegFile `WritePorts[class]` parameterization depends on which interpretation is correct:
  - If `WritebackWidth` is per-dest (§1.5 interpretation): `WritePorts[class] = WritebackWidth` is correct (current PhysRegFile §7).
  - If `WritebackWidth` is per-instruction (§3.2 interpretation): `WritePorts[class]` must scale with `MaxDestRegs` (up to `WritebackWidth × MaxDestRegs` in the worst case), and the WriteBack §1.5 interface array must be resized to `[WritebackWidth × MaxDestRegs]`.
- **HW-friendliness comparison:** The per-dest interpretation (§1.5) is more HW-friendly — it gives a fixed, smaller write-port budget per class (`WritebackWidth`), avoiding over-provisioning. The per-instruction interpretation (§3.2) would require `WritePorts[class] = WritebackWidth × MaxDestRegs`, which is a significant over-provisioning for rare multi-dest instructions.
- **Recommendation for main-agent arbitration:** The WriteBack spec should be reconciled to use the per-dest interpretation consistently (§3.2 pseudocode should iterate over dests, not instructions, bounded by `WritebackWidth` total dests per cycle). This keeps the PhysRegFile §7 parameterization unchanged (`WritePorts[class] = WritebackWidth`) and matches the §1.5 interface. The PhysRegFile spec's M-2 fix (above) assumes this interpretation; if arbitration favors the per-instruction interpretation, the PhysRegFile §7 parameter table and the M-2 fix must be revisited.
- **Blocking?** No — the PhysRegFile-side M-2 fix is internally consistent with the current PhysRegFile §7 and the WriteBack §1.5 interface. The cross-block flag is for the WriteBack §3.2 inconsistency, which does not block the PhysRegFile revision.

No other cross-block conflicts were identified in this round.

---

## Summary Table

| # | Review Severity | Re-classified | Location | Validity (C++ verified) | Concrete Fix | Owner |
|---|-----------------|---------------|----------|--------------------------|--------------|-------|
| M-1 | Minor | Minor | §2.1, §4.1 | **VALID** — C++ `getReg` panics for `InvalidRegClass`/`MiscRegClass` via `default` arm at `regfile.hh:200-201` (scalar) and `regfile.hh:240` (wide). Review's cited line `regfile.hh:180-183` is incorrect (that's the `IntRegClass` case). gem5 spec §9.5 recommends defensive "reads return zero". | Add defensive "reads return zero" sentence to §2.1 with corrected C++ references (`regfile.hh:200-201`, `regfile.hh:240`) and note both `InvalidRegClass`/`MiscRegClass`. | PhysRegFile (internal) |
| M-2 | Minor | **PARTIALLY VALID** | §2.1, §2.2, §3.1, §7 | **PARTIALLY VALID** — internal gap real (need port-sizing paragraph); but review's proposed bound `WritebackWidth × MaxDestRegs` is inconsistent with PhysRegFile §7 (`WritePorts[class] = WritebackWidth`) and WriteBack §1.5 (`rf_write_req_valid[WritebackWidth]`). Correct bound is `WritePorts[class] = WritebackWidth`. WriteBack §3.2 pseudocode has internal ambiguity (per-instruction vs. per-dest `WritebackWidth`) — cross-block flag. | Add port-sizing paragraph to §2.2 using `WritePorts[class] = WritebackWidth` (matching existing §7); flag WriteBack §3.2/§1.5 ambiguity for main-agent arbitration. | PhysRegFile (internal) + main-agent arbitration (WriteBack §3.2) |
| M-3 | Minor | Minor | §2 | **VALID** — sibling specs (ReadOperand §1.2, WriteBack §1.5) use flattened signal bundles; PhysRegFile uses method-based `CalleeIfcCL`. Bridging note is consistent with §3.2 (flatIndex construction-time-only). `byte_enable` omission in WriteBack interface is consistent with §2.2 default-all-1s. | Add "Interface decomposition note" paragraph after §2 line 28, mapping method args to signal bundles. | PhysRegFile (internal) |
| N-1 | Nit | Nit | §3.5 line 145 | **VALID** — "§4.3 line 221" reference is stale (loop is now at line 226). | Replace "§4.3 line 221" with "§4.3". | PhysRegFile (internal) |
| N-2 | Nit | Nit | §4.3, §2.2 | **VALID** — invariant stated in prose (§2.2, §3.5) but not asserted in §4.3 pseudocode. C++ has no `pending_*` (instantaneous writes); assertion is CL-modeling debuggability only. | Add CL invariant assertion bullet to §4.3 properties (per-class, per-pair index-conflict check). | PhysRegFile (internal) |
| N-3 | Nit | Nit | §2.1 line 39 | **VALID** — refinement of round-2 Issue 5 fix. "Permanently asserted (tied to 1)" is more PyMTL3-idiomatic than "omitted (tied to 1)" (CalleeIfcCL return-channel ready signal always exists). | Reword §2.1 line 39: "Default configuration: permanently asserted (tied to 1) ... signal always exists in the CalleeIfcCL return channel". | PhysRegFile (internal) |

**Net assessment:** All six issues are valid in substance and internally resolvable, with one cross-block flag (M-2 → WriteBack §3.2/§1.5 `WritebackWidth` ambiguity) for main-agent arbitration. The PhysRegFile-side M-2 fix is internally consistent with the current §7 parameterization and does not block on the cross-block arbitration. Estimated revision effort: < 30 minutes (matches the review's estimate). The spec is ready to advance to "Approved" once M-1, M-2 (PhysRegFile-side), M-3, and the three nits are applied; the cross-block M-2 flag is a documentation item for the WriteBack spec, not a PhysRegFile blocker.
