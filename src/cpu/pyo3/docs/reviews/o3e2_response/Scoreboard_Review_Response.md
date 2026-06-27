# Scoreboard CL Spec — Round-2 Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e_2/Scoreboard_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/Scoreboard_Block_Spec.md` (319 lines, post-round-1-updates)
> Evidence base: gem5 C++ (`src/cpu/o3/scoreboard.hh`, `scoreboard.cc`, `rename.cc`, `inst_queue.cc`), parent `O3_Execution_Spec.md`, round-1 resolutions `docs/changes/o3_execute/0001-o3-execute-review-resolutions.md`, PyMTL3 CL checker conventions (`src/cpu/pyo3/pymtl3/cl_checker/CONTEXT.md`), existing CL implementations (`src/cpu/pyo3/pymtl3/o3/scoreboard_cl.py`, `o3_core_cl.py`, `decode_cl.py`, `btb_cl.py`).

## Verdict

**ACCEPT WITH FIXES.** Round 1 successfully removed the IQ-as-`getReg`-caller error (C1), fixed the timing diagram, and added the SMT/drain/slot/WAW notes — but several of those notes did not fully land in the spec text, and one new correctness issue (Critical #1) survives from the parallel-rename model. Of the 13 issues raised in round 2:

- **1 Critical (VALID):** Same-cycle `pending_unset` not bypassed to `getReg` — intra-rename-group RAW hazard is a real correctness bug.
- **1 Major VALID + 1 Major PARTIALLY VALID + 1 Major INVALID:** State-machine diagram still malformed (round-1 fix was incomplete); `pending_*` semantics need a one-line CL-pattern clarification; `s.reset` is a standard PyMTL3 construct and the review is wrong.
- **1 Major VALID (documentation):** SMT note from round 1 is not present in the current spec text — must be (re-)applied.
- **8 Minor VALID / PARTIALLY VALID:** Naming, type, bandwidth, requirement-strength, and edge-case documentation gaps.

The Critical issue has a clean, localized fix (extend the existing `pending_sq_set` bypass pattern to `pending_unset`), with one cross-block alignment note for the Rename spec (RenameMap must be updated sequentially within the group). No cross-block conflicts require main-agent arbitration.

---

## Issue-by-Issue Analysis

### Issue 1 [Critical] — Same-cycle `pending_unset` not bypassed to `getReg`

**Review claim (§2.1, lines 29/138/222–223):** With `MaxRenameWidth` instructions renamed in one cycle, if instruction A unsets phys_reg P (A's dest) and instruction B reads P as source in the same rename group, B's `getReg` does not see A's `pending_unset` (spec §3.4 explicitly excludes it). B incorrectly observes `state_*=1` (old), sets `readySrcIdx=1`, and the IQ skips dependency registration.

**Validity: VALID — real correctness bug.** Verified against gem5 C++:

- `rename.cc:744–746` — the rename loop is **sequential per instruction**, calling `renameSrcRegs(inst)` (which calls `scoreboard->getReg()` at `rename.cc:1099`) **before** `renameDestRegs(inst)` (which calls `scoreboard->unsetReg()` at `rename.cc:1139`) for each instruction in the group:
  ```cpp
  renameSrcRegs(inst, inst->threadNumber);   // getReg for sources
  renameDestRegs(inst, inst->threadNumber);  // unsetReg for destinations
  ```
- `scoreboard.hh:147` — C++ `unsetReg` writes the vector **immediately** (`regScoreBoard[phys_reg->flatIndex()] = false`); there is no buffering. So when `inst_1.renameSrcRegs()` runs after `inst_0.renameDestRegs()`, `inst_1`'s `getReg` sees `inst_0`'s `unsetReg` effect.
- `rename.cc:1099–1106` — `getReg` returning true triggers `inst->markSrcRegReady(src_idx)`, which sets `readySrcIdx[src_idx]=1`.
- `inst_queue.cc:1466` — `addToDependents` **skips dependency graph insertion** when `readySrcIdx` is true:
  ```cpp
  if (!new_inst->readySrcIdx(src_reg_idx)) {
      // ... add to dependency graph
  }
  ```
  So an incorrect `readySrcIdx=1` causes the IQ to **miss the dependency** — the consumer can issue before the producer writes back, reading stale PhysRegFile data.
- The gem5 spec's timing example (gem5 spec line 726) confirms the expectation: "Rename query for instruction I+1's source=r5 returns `busy` → dependency registered." This is the sequential intra-group visibility that the CL pending-buffer model breaks.

The CL spec's `pending_unset` buffer (§2.2) decouples Layer-1 method calls from Layer-5 commit — a correct HW refinement — but the side effect is that `getReg` (§3.4) loses same-cycle visibility of `unsetReg`. The existing `pending_sq_set` bypass (§3.4, §4.4) proves the CL model can support same-cycle forwarding when needed; `pending_unset` simply was not added to the bypass.

**HW adaptation assessment:** Adding a `pending_unset` bypass is HW-friendly and consistent with the existing `pending_sq_set` bypass pattern. The bypass is a flat-index CAM OR-reduction over `MaxRenameWidth × MaxDestRegs` slots — small (typically 8–32 entries) and feedforward. The combinational critical path becomes: `is_always_ready` → `state_*` read → `sq_bypass` OR → `unset_bypass` AND-NOT → output. No combinational loop is introduced (the existing `M(setRegSquash) < M(getReg)` constraint pattern extends naturally).

The fix does **not** require serializing Rename to one instruction per cycle (the review's option 3), and is preferable to requiring Rename to maintain a separate intra-group dependency CAM (option 2), because:
- The Scoreboard already holds the readiness state and already has a bypass path for `pending_sq_set`; extending it to `pending_unset` is a uniform, localized change.
- Pushing intra-group RAW resolution into Rename would duplicate the readiness-tracking concern across two blocks and require Rename to maintain a CAM of group destinations — a less clean separation of concerns.

**Cross-block alignment note (not a conflict):** The fix assumes CL Rename updates the RenameMap **sequentially within the rename group** (so `inst_1`'s source lookup for arch reg `r5` resolves to `p12` after `inst_0`'s destination allocation, matching gem5's sequential `renameDestRegs` at `rename.cc:1135`). This is a Rename-block concern; the Scoreboard fix is self-contained. The Rename CL spec should document that intra-group RenameMap updates are sequential (matching gem5's `for`-loop semantics). Flagged in Cross-Block Conflicts §1 below.

**Recommendation:** Apply the bypass fix (internal to Scoreboard) + add the cross-block alignment note for Rename.

**Proposed spec change:**

1. **§1.1 table (line 19):** Change the "Same-cycle bypass to `getReg`" column for `unsetReg` from `No` to `Yes (intra-group RAW)`.
2. **§3.4 `getReg` pseudocode (lines 128–135):** Extend the bypass:
   ```python
   def getReg(phys_reg):
       if is_always_ready[phys_reg.flatIndex()]:
           return 1
       idx = phys_reg.flatIndex()
       # Same-cycle squash-recovery forwarding (Section 4.4)
       sq_bypass = OR_j( pending_sq_set[j].valid
                         && (pending_sq_set[j].idx == idx) )
       # Same-cycle intra-group RAW forwarding: if any earlier instruction
       # in this rename group unset phys_reg, it is busy THIS cycle
       unset_bypass = OR_j( pending_unset[j].valid
                            && (pending_unset[j].idx == idx) )
       return (state_regScoreBoard[idx] | sq_bypass) & ~unset_bypass
   ```
   (Also applies the Issue 7 fix — compare flat indices, not `PhysRegId` objects.)
3. **§4.4 (after line 196):** Add a parallel constraint and explanation:
   > **Constraint:** `s.add_constraints( M(unsetReg) < M(getReg) )` — within a rename group, all `unsetReg` calls (Layer 1) must be evaluated before any `getReg` call so that intra-group RAW dependencies (a later instruction's source reading an earlier instruction's freshly-allocated destination) are visible to `getReg`. This mirrors gem5's sequential `renameSrcRegs → renameDestRegs` per-instruction loop (`rename.cc:744–746`), where C++ `unsetReg` writes the vector immediately (`scoreboard.hh:147`).
4. **§4.4 (after the new constraint):** Add an intra-group RAW note:
   > **Intra-group RAW visibility:** When Rename processes a rename group sequentially (matching gem5's per-instruction `renameSrcRegs → renameDestRegs` loop), a later instruction's source lookup resolves to an earlier instruction's freshly-allocated destination via the RenameMap. The `pending_unset` bypass ensures `getReg` for that source returns `0` (busy), so `readySrcIdx` is cleared and the IQ registers the dependency. Without this bypass, the IQ would skip dependency registration (`inst_queue.cc:1466`) and the consumer could issue before the producer writes back — a correctness violation.
5. **§3.4 line 138:** Update the exclusion note to:
   > `getReg` does **not** consult `pending_wb_set` — writeback takes effect next cycle (read-before-write for cross-stage accesses). `getReg` **does** consult `pending_unset` and `pending_sq_set` via same-cycle bypass (Section 4.4) for intra-group RAW and squash-recovery forwarding, respectively.

---

### Issue 2 [Major] — Undefined reset signal `s.reset`

**Review claim (§2.2, line 147):** `s.reset` is not declared in interface §1.3 and its meaning is unclear (global power-on reset? typo for `sb_reset_valid`? parent-block signal?).

**Validity: INVALID — reviewer is wrong.** `s.reset` is the standard implicit PyMTL3 reset signal available inside any `@update_ff` block. It is not a custom signal and is not declared in component interfaces — it is a built-in provided by the PyMTL3 framework, exactly like `s.clk`.

Evidence:
- `src/cpu/pyo3/pymtl3/cl_checker/CONTEXT.md:14,18` — documents the canonical pattern: *"update_ff: A function decorated with `@update_ff`, **excluding** the `if s.reset:` branch."* and *"Reset write: Any write inside a `@update_ff`'s `if s.reset:` branch."* The CL checker explicitly recognizes `if s.reset:` as the standard reset idiom.
- The pattern is used pervasively in the existing CL codebase: `o3_core_cl.py:188`, `per_thread_fetch_cl.py:337`, `decode_cl.py:1521`, `btb_cl.py:298`, `bpred_unit_cl.py:437`, `bimodal_cl.py:315`, `frontend_cl.py:350`, `bac_cl.py:1147`, and the existing stub `scoreboard_cl.py:50`.
- The spec's usage `if s.reset or sb_reset_valid:` (line 147) is the correct way to combine the implicit PyMTL3 power-on reset with the explicit Scoreboard-level reset pulse from CPU control. Both trigger the same reset behavior.

**HW adaptation assessment:** N/A — `s.reset` is a framework primitive, not a HW deviation.

**Recommendation:** Reject the review's "define or remove" suggestion. Add a one-line clarifying note in §1.3 so future readers (and reviewers) don't repeat this confusion.

**Proposed spec change:** Append to §1.3 (after the table):
> `s.reset` in `@update_ff` (§3.5) is the implicit PyMTL3 power-on reset signal — a framework built-in, not declared in the interface table. The `sb_reset_valid` pulse is the explicit Scoreboard-level reset from CPU control. Both trigger the same all-`1` reset behavior.

---

### Issue 3 [Major] — State-machine diagram malformed

**Review claim (§2.3, lines 279–296):** The `setReg(p)` arrow is drawn as a self-loop on `ready(1)` rather than a `busy(0) → ready(1)` transition, contradicting the prose at line 298.

**Validity: VALID — round-1 fix was incomplete.** The round-1 resolutions document (`0001-o3-execute-review-resolutions.md` line 42) says: *"Fix FSM arrow — `setRegSquash` arrow drawn backwards (should point from squash state to cleared state)."* That fix addressed only `setRegSquash`. The current spec (lines 285–289) draws `setReg(p)` as a `▲` arrow in the `ready(1)` column with no visible origin from `busy(0)`:

```
   │  ready (1)                  busy (0) │
   │      ▲                         │      │
   │      │                         │      │
   │   setReg(p)                    │      │
   │      ▲                         │      │
   │      │                         │      │
   │      └◄──setRegSquash(p)───────┘      │
```

The `setReg(p)` label and its `▲` arrowheads sit entirely in the left column, visually implying a self-loop on `ready(1)`. The `setRegSquash(p)` arrow correctly spans `busy → ready` (the `◄` arrowhead terminates in the `ready` column, originating from the `busy` column). The prose at line 298 correctly states both originate at `busy(0)` and terminate at `ready(1)`, so the diagram contradicts the spec's own text.

**HW adaptation assessment:** N/A — diagram clarity only.

**Recommendation:** Fix the diagram so `setReg(p)` is drawn as a parallel `busy → ready` transition alongside `setRegSquash(p)`.

**Proposed spec change:** Replace the §6 per-entry diagram (lines 279–296) with:
```
              unsetReg(p)
                 │
                 ▼
   ┌────────────────────────────────────────┐
   │  ready (1)                       busy (0) │
   │      ▲                              │     │
   │      │                              │     │
   │   setReg(p) ◄───────────────────────┘     │
   │      ▲                              │     │
   │      │                              │     │
   │   setRegSquash(p) ◄─────────────────┘     │
   │      (squash recovery:                   │
   │       busy → ready reversal)              │
   │                                            │
   │  getReg→1                  getReg→0       │
   └────────────────────────────────────────┘
```
Both `setReg(p)` and `setRegSquash(p)` now visually originate at `busy(0)` (right column) and terminate at `ready(1)` (left column), matching the prose at line 298.

---

### Issue 4 [Major] — SMT/multi-threaded operation omitted

**Review claim (§1.2 / §4, entire spec):** The spec has no mention of threads, `tid`, or multi-threaded operation; the gem5 spec §2.8 describes signal multiplexing by `tid`.

**Validity: VALID — round-1 note did not land in the spec text.** The round-1 resolutions document (line 43) claims: *"Add SMT note — C++ Scoreboard is thread-agnostic (`scoreboard.hh:75`, no `tid` parameter)."* But the current spec text contains no SMT note — searching the 319-line spec finds zero occurrences of "SMT", "thread", or "tid". The note was either never applied or was lost in a later edit.

Evidence the note is correct in substance:
- `scoreboard.hh:66–150` — the `Scoreboard` class has no `tid` member, no per-thread state, no `ThreadID` parameter on any method.
- `scoreboard.hh:75` — `regScoreBoard` is a single flat `std::vector<bool>`, not partitioned by thread.
- `scoreboard.cc:40` — constructed once as `regScoreBoard(_numPhysicalRegs, true)`, no per-thread instantiation.
- All `tid` muxing happens at the producer side: `rename.cc:1047,1120` take `tid` but only use it to select the per-thread `RenameMap`; the resulting `PhysRegIdPtr` is passed to `scoreboard->getReg/unsetReg` which is thread-agnostic.

**HW adaptation assessment:** Thread-agnostic flat indexing is the correct HW design — the readiness bit-array is a shared structure, and thread isolation is provided by disjoint physical-register assignments across per-thread RenameMaps (each thread's FreeList allocates from a disjoint pool, or the same pool with exclusive reservation), not by scoreboard partitioning. A full SMT discussion (signal muxing, cross-thread conflict avoidance) is **not** needed for CL — the gem5 spec's SMT section describes producer-side muxing that is out of scope for the Scoreboard block itself.

**Recommendation:** Add the round-1-intended SMT note (one paragraph). No full SMT discussion needed.

**Proposed spec change:** Append to §2.1 (after the all-`1` invariant paragraph, line 65):
> **SMT:** The Scoreboard is a thread-agnostic shared structure. It carries no per-thread state and accepts no `tid` parameter — verified by `scoreboard.hh:75` (single flat `std::vector<bool>`) and the absence of `ThreadID` on any `Scoreboard` method. All `tid` muxing happens at the producer side: Rename and IEW issue per-thread `unsetReg`/`setReg`/`setRegSquash` calls, and the resulting `PhysRegIdPtr` is thread-agnostic. Thread isolation is provided by disjoint physical-register assignments across per-thread RenameMaps/FreeLists, not by scoreboard partitioning. Cross-thread conflicts (two threads writing the same phys_reg) are prevented by the FreeList's exclusive-allocation invariant, not by the Scoreboard.

---

### Issue 5 [Major] — `pending_*` buffer clearing semantics ambiguous

**Review claim (§4.2, lines 67–79/160/180):** The spec says `@update_ff` clears pending slots and Layer 1 methods write to them, but doesn't say whether pending buffers are state or combinational; the "no `@update_once` required" claim is questioned.

**Validity: PARTIALLY VALID — the spec's claim is correct under the canonical CL pattern, but the pattern itself is not documented.** The reviewer's concern ("state vs combinational?") is answered by the PyMTL3 CL checker conventions documented in `src/cpu/pyo3/pymtl3/cl_checker/CONTEXT.md`:

- **Line 5:** *"`pending_*`: Written by CalleeIfcCL methods (Layer 1), consumed by `@update_ff` (Layer 3). Buffered request data entering the component."*
- **Line 19 (Clear write rule):** *"Assigning a `pending_*` variable back to its initial state (None, 0, or the exact value declared in `construct`). Allowed in non-callee methods without triggering multi-context errors."*
- **Line 30 (R19):** *"CalleeIfcCL methods may only write `pending_*` variables."*
- **Line 34 (R17):** *"All `state_*`, `next_*`, `pending_*` variables must appear in `@update_ff` reset with exact literal match to construct initial values."*

So the canonical PyMTL3 CL pattern is:
1. `pending_*` are **combinational wires** (not state registers). They are written by CalleeIfcCL methods with `=` (R19 forbids methods from writing `state_*`/`next_*`).
2. `@update_ff` **clears** `pending_*` to their construct-time initial values as part of its reset/commit processing (R17 + clear-write rule). This clearing happens at the start of the next cycle, after the previous cycle's `pending_*` values have been consumed for commit.
3. **No `@update_once` block is needed** for defaulting `pending_*` — the `@update_ff` clearing handles it. An `@update_once` is only needed for `next_*` wires (Layer 4 → Layer 3 commit), which the Scoreboard does not use.

The spec's claim at line 180 (*"No `@update_once` block is required — the Scoreboard makes no external calls and has no inter-block caller logic"*) is **correct in conclusion** but **wrong in justification** — the real reason no `@update_once` is needed is that `pending_*` defaults are handled by `@update_ff` clearing (per the CL checker rules), not because the Scoreboard makes no external calls. A callee-only block with `pending_*` buffers never needs `@update_once`.

The spec at line 77 (*"The last consumer clears each slot: `@update_ff` clears all three after committing; `getReg` only reads `pending_sq_set` (does not clear it)."*) correctly describes the clearing location but does not name the CL pattern.

**HW adaptation assessment:** The canonical CL pattern (combinational `pending_*` wires, cleared by `@update_ff`) maps cleanly to RTL: `pending_*` become hold latches or single-cycle valid+payload registers with a per-cycle clear; the CalleeIfcCL method writes are muxed writes gated by the method call; `@update_ff` is the always-block that both commits to `state_*` and asserts the per-slot clear. This is a standard RTL pattern.

**Recommendation:** Add a one-paragraph CL-pattern note. Do **not** add an `@update_once` block — the reviewer's option (2) would violate the canonical CL checker conventions (R19 forbids `@update_once` from writing `pending_*`).

**Proposed spec change:** Replace the line 180 paragraph with:
> No `@update_once` block is required. Per the PyMTL3 CL checker conventions (`cl_checker/CONTEXT.md`), `pending_*` variables are **combinational wires** written by `CalleeIfcCL` methods (Layer 1) with `=` and **cleared by `@update_ff`** (Layer 5) to their construct-time initial values after the commit pass — not state registers and not defaulted by `@update_once`. The clearing happens in the same `@update_ff` block that commits to `state_*` (see §3.5, "clear all consumed pending_* slots"). `@update_once` is only required for `next_*` wires (Layer 4 → Layer 3 commit), which the Scoreboard does not use. The Scoreboard is purely a callee/storage block — it makes no external `CallerIfcCL` calls.

Also add to §2.2 table (line 71) a "Type" column entry clarifying each `pending_*` is a combinational wire (not state).

---

### Issue 6 [Minor] — Undefined pseudocode variables `call_arg_index` and `dest_idx`

**Review claim (§2.4, lines 98/109/120):** All three write-method pseudocode blocks use `slot = call_arg_index * MaxDestRegs + dest_idx` but neither variable is defined.

**Validity: VALID.** §2.2 (line 79) defines the positional slot indexing using `i`/`wb_slot`/`sq_slot` and `d`, but the §3.1–3.3 pseudocode uses the generic `call_arg_index`/`dest_idx` without binding them to the §2.2 names.

**HW adaptation assessment:** N/A — naming consistency only.

**Recommendation:** Use the §2.2 named variables in each method.

**Proposed spec change:**
- §3.1 `unsetReg`: `slot = i * MaxDestRegs + d   # positional (§2.2): i = Rename inst index, d = dest index`
- §3.2 `setReg`: `slot = wb_slot * MaxDestRegs + d   # positional (§2.2): wb_slot = Writeback slot, d = dest index`
- §3.3 `setRegSquash`: `slot = sq_slot * MaxDestRegs + d   # positional (§2.2): sq_slot = Squash slot, d = dest index`

---

### Issue 7 [Minor] — Type mismatch in bypass comparison

**Review claim (§2.5, lines 133–134):** `pending_sq_set[j].phys_reg == phys_reg` compares `PhysRegId` objects; should compare flat indices after `idx = phys_reg.flatIndex()`.

**Validity: VALID.** Line 131 extracts `idx = phys_reg.flatIndex()` (an integer), but line 134 compares against `pending_sq_set[j].phys_reg` (a `PhysRegId` struct). For HW synthesis, this must be an integer index comparison. The same issue applies to the new `pending_unset` bypass added in Issue 1's fix.

**HW adaptation assessment:** Flat-index comparison is the synthesizable form — `PhysRegId` equality would require a deep-struct comparator. This is a correctness-for-synthesis issue.

**Recommendation:** Store flat indices in `pending_*` slots and compare integers.

**Proposed spec change:**
- §2.2 table: Change `phys_reg: PhysRegIdWidth` field name to `idx: PhysRegIdWidth` (or `flat_idx`) in all three `pending_*` rows — the stored value is the flat index, not the full `PhysRegId`.
- §3.1–3.3 pseudocode: `pending_unset[slot] = {valid: 1, idx: phys_reg.flatIndex()}`
- §3.4 `getReg` (with Issue 1 fix applied): `pending_sq_set[j].idx == idx` and `pending_unset[j].idx == idx`.

---

### Issue 8 [Minor] — `getReg` interface bandwidth vs parameter inconsistency

**Review claim (§2.6, lines 29 vs 315):** §1.2 lists bandwidth as `MaxRenameWidth × MaxSrcRegs`, but `NumRenameReadPorts` (§7) adds `+ WAW: × MaxDestRegs`. The "(+ WAW: × MaxDestRegs)" notation is ambiguous (multiply vs add).

**Validity: VALID.** §1.2 (line 29) and the §1.2 WAW note (line 31) confirm that Rename calls `getReg(prev_dest)` for non-serializing misc dest regs — these are **additional** read ports beyond the source-readiness ports, not multiplexed onto them. The §7 notation "(+ WAW: × MaxDestRegs)" reads as multiplication rather than addition.

**HW adaptation assessment:** For ISAs with non-serializing misc regs (e.g., x86), the WAW reads are separate combinational read ports on the `state_*` array. For RISC-V baseline (no non-serializing misc regs), the WAW term is zero. The spec should make this conditional on ISA.

**Recommendation:** Update §1.2 bandwidth and clarify §7 notation.

**Proposed spec change:**
- §1.2 table (line 29): Change bandwidth to `MaxRenameWidth × MaxSrcRegs` and add a footnote: *"+ WAW hazard reads: `MaxRenameWidth × MaxDestRegs` additional ports, only for ISAs with non-serializing misc regs (see §7, `NumRenameReadPorts`). The WAW reads are separate from source-readiness reads — they query `prev_dest`, not sources."*
- §7 (line 315): Change to `NumRenameReadPorts = MaxRenameWidth × MaxSrcRegs + (MaxRenameWidth × MaxDestRegs if ISA has non-serializing misc regs else 0)`.

---

### Issue 9 [Minor] — `setRegSquash` filtering stated as fact, not requirement

**Review claim (§3.2, lines 21 vs 117–121):** Line 21 says the caller filters, but it's stated as fact; the gem5 spec §3.4 uses "must".

**Validity: VALID.** The gem5 spec uses normative "must" language. The CL spec's statement-of-fact framing doesn't enforce anything — if a caller violates the filter, the Scoreboard silently processes the request, consuming a `pending_sq_set` slot and a write-port arbitration slot.

**HW adaptation assessment:** A Scoreboard-side filter (drop `setRegSquash` for renameable regs) would require knowing the reg class — feasible (the `isAlwaysReady` LUT already encodes class info) but adds logic. The cleaner HW pattern is to enforce the filter at the producer (Rename) and leave the Scoreboard simple.

**Recommendation:** Strengthen to MUST language; do not add a Scoreboard-side filter (YAGNI — the producer-side filter is simpler and matches gem5).

**Proposed spec change:** Change line 21 to:
> Caller **MUST** filter out renameable registers (the `setRegSquash` is redundant for them — Rename's `unsetReg` already marked the new dest busy, and the rolled-back `prev_dest` will be freed by the FreeList at commit). The caller **MUST** assert `setRegSquash` only for non-serializing fixed-mapping registers (where `unsetReg` was a no-op due to `isAlwaysReady`). Scoreboard behavior is **undefined** if this requirement is violated.

---

### Issue 10 [Minor] — `setRegSquash` filtering not enforced in pseudocode

**Review claim (§3.2, lines 21 vs 117–121):** Pseudocode only short-circuits on `isAlwaysReady`, doesn't enforce the renameable-register filter.

**Validity: VALID (duplicates Issue 9).** Same root cause. The pseudocode's `isAlwaysReady` short-circuit does not filter renameable registers (renameable regs have `isAlwaysReady = false`).

**Recommendation:** Resolve via Issue 9's MUST language. Do **not** add a Scoreboard-side filter.

**Proposed spec change:** See Issue 9. No additional spec change beyond the line 21 strengthening.

---

### Issue 11 [Minor] — Lifecycle diagram "Ready" vs "Free" state distinction

**Review claim (§3.3, lines 231–244):** The diagram distinguishes "Ready (ready=1)" and "Free (ready=1)" as separate states, but both have Scoreboard bit = 1 — the distinction is pipeline-level (FreeList allocation state), not Scoreboard state.

**Validity: VALID but very minor.** The Scoreboard has only one bit per entry; it cannot distinguish "Ready (allocated, has valid data)" from "Free (unallocated, has reset data)". The distinction is a FreeList/ROB concept. The §6 per-entry FSM correctly shows only two states (`ready`/`busy`).

**HW adaptation assessment:** N/A — diagram clarity.

**Recommendation:** Add a one-line clarifying note; do not collapse the diagram (the pipeline-level lifecycle is useful context).

**Proposed spec change:** Append to §5.1 (after the diagram, line 244):
> **Note:** "Ready" and "Free" are indistinguishable from the Scoreboard's perspective (both have `state_*=1`). The distinction is a FreeList/ROB concept — "Free" means the register is on the FreeList and available for reallocation; "Ready" means the register is allocated and holds valid data for its current mapping. The per-entry FSM (§6) has only two states (`ready`/`busy`); the lifecycle above is the pipeline-level view.

---

### Issue 12 [Minor] — No reset gating in method logic

**Review claim (§4.3, line 37 vs §3.1–3.4):** §1.3 says queries/writes during reset are ignored, but the method pseudocode doesn't check for reset.

**Validity: VALID but edge case.** Per §1.3, the pipeline must be fully drained before `sb_reset_valid` is pulsed, so no method calls should arrive during the reset cycle. But the spec doesn't enforce this in the methods — if a stray call arrives, it would write to `pending_*` and the write would be committed next cycle (after reset deasserts), violating the "ignored" requirement.

The `@update_ff` reset clause (lines 147–151) returns early without processing `pending_*`, but does **not** clear `pending_*` slots before new method calls can populate them — and per the canonical CL pattern (Issue 5), `pending_*` clearing happens in `@update_ff`, so any writes during the reset cycle would persist into the post-reset cycle.

**HW adaptation assessment:** In RTL, reset gating of method writes is a one-line `& ~sb_reset_valid` on each method's write-enable. Cheap and good practice.

**Recommendation:** Add reset gating to the `@update_ff` clearing (clear `pending_*` first in the reset branch) OR add a method-side guard note. Since the drain precondition makes this an edge case, a note is sufficient; full gating is optional.

**Proposed spec change:** Update §3.6 (line 167) to:
> On `s.reset` or `sb_reset_valid` pulse, `@update_ff` sets every `state_regScoreBoard[e]` to `1` at the next clock edge and **clears all `pending_*` slots to their initial (invalid) values** — this ensures any stray method calls arriving during the reset cycle (which should not happen per the drain precondition, but are defensively handled) do not persist into the post-reset cycle. The all-`1` reset state is consistent with PhysRegFile: architectural registers mapped at reset have valid data, and free registers are not referenced until Rename allocates them.

This makes the existing §3.5 pseudocode's "clear all pending_* slots" line (line 150) explicit and complete.

---

### Issue 13 [Minor] — Storage implementation note could reference banking

**Review claim (§5.3, line 319):** The note recommends multi-ported register-file for `NumPhysRegs > 256` but doesn't reference banking (from gem5 spec).

**Validity: VALID but very minor.** Banking is the standard strategy for wide scoreboard bit-arrays in HW.

**HW adaptation assessment:** N/A — implementation note.

**Recommendation:** Add a one-line banking reference.

**Proposed spec change:** Append to line 319:
> For wide configurations, **banking** by register class (or by flat-index ranges) is the preferred strategy to reduce per-bank write-port fanout — see gem5 spec §2.6.1 for the banking tradeoff analysis.

---

## Cross-Block Conflicts

### 1. Rename ↔ Scoreboard — Intra-group RenameMap sequentiality (alignment, not conflict)

**Context:** The Critical #1 fix (pending_unset bypass) assumes CL Rename updates the RenameMap **sequentially within the rename group** — so that `inst_1`'s source lookup for arch reg `r5` resolves to `p12` (the physical reg just allocated by `inst_0`'s destination rename), matching gem5's sequential `for`-loop at `rename.cc:744–746` and the immediate `map->rename()` at `rename.cc:1135`.

**Status:** Not a conflict — both specs agree on the semantics. The Rename CL spec must document that intra-group RenameMap updates are sequential (matching gem5's `renameDestRegs` updating the map before the next instruction's `renameSrcRegs` reads it). The Scoreboard's pending_unset bypass then correctly handles the readiness side.

**Action:** Flag for the main agent to verify the Rename CL spec documents this sequentiality. No arbitration needed — this is a documentation alignment, not a design disagreement.

**C++ evidence:**
- `rename.cc:744` — `renameSrcRegs(inst, ...)` (per-instruction, inside the group loop)
- `rename.cc:746` — `renameDestRegs(inst, ...)` (per-instruction, immediately after srcs)
- `rename.cc:1135` — `map->rename(flat_dest_regid)` updates the RenameMap immediately (C++ `UnifiedRenameMap::rename` returns the new mapping and updates the internal map in-place)
- `rename.cc:1061` — `map->lookup(flat_reg)` reads the current mapping — so `inst_1`'s lookup sees `inst_0`'s rename

No other cross-block conflicts found. All other issues are internal to the Scoreboard spec.

---

## Summary Table

| # | Sev | Issue | Validity | Action | Scope |
|---|-----|-------|----------|--------|-------|
| 1 | Critical | Same-cycle `pending_unset` not bypassed to `getReg` | **VALID** | Add `pending_unset` bypass + `M(unsetReg) < M(getReg)` constraint | Internal + cross-block alignment note for Rename |
| 2 | Major | Undefined `s.reset` in `@update_ff` | **INVALID** | Reject; add clarifying note that `s.reset` is the implicit PyMTL3 reset | Internal (doc only) |
| 3 | Major | State-machine diagram `setReg(p)` arrow malformed | **VALID** | Redraw `setReg(p)` as `busy → ready` (round-1 fix was incomplete) | Internal |
| 4 | Major | SMT/multi-threaded operation omitted | **VALID** | Add the round-1-intended SMT note (was lost between round 1 and round 2) | Internal |
| 5 | Major | `pending_*` buffer clearing semantics ambiguous | **PARTIALLY VALID** | Spec's "no `@update_once`" conclusion is correct; add CL-pattern note documenting that `pending_*` are combinational wires cleared by `@update_ff` | Internal (doc only) |
| 6 | Minor | `call_arg_index` / `dest_idx` undefined | **VALID** | Use §2.2 named variables (`i`/`wb_slot`/`sq_slot` and `d`) | Internal |
| 7 | Minor | Type mismatch in bypass comparison | **VALID** | Store flat indices in `pending_*`; compare integers | Internal |
| 8 | Minor | `getReg` bandwidth vs `NumRenameReadPorts` | **VALID** | Update §1.2 bandwidth + clarify §7 notation (add, not multiply) | Internal |
| 9 | Minor | `setRegSquash` filtering as fact not requirement | **VALID** | Strengthen to MUST language | Internal |
| 10 | Minor | `setRegSquash` filtering not enforced in pseudocode | **VALID (dup of #9)** | Resolve via #9's MUST language; no Scoreboard-side filter | Internal |
| 11 | Minor | Lifecycle "Ready" vs "Free" distinction | **VALID (very minor)** | Add one-line note that both have `state_*=1` | Internal (doc only) |
| 12 | Minor | No reset gating in methods | **VALID (edge case)** | Make `@update_ff` clear `pending_*` in reset branch explicit | Internal (doc only) |
| 13 | Minor | Storage note could reference banking | **VALID (very minor)** | Add one-line banking reference | Internal (doc only) |

**Totals:** 1 Critical (valid, fixable internally), 4 Major (1 invalid, 1 partial, 2 valid), 8 Minor (all valid/partial, all internal). 1 cross-block alignment note (Rename sequentiality, no arbitration needed). No cross-block conflicts requiring main-agent arbitration.
