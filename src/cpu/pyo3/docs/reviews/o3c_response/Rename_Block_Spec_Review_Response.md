# Rename Block — Review Response

> **Response to:** `src/cpu/pyo3/docs/reviews/o3c/Rename_Block_Spec_Review.md`
> **CL spec under review:** `src/cpu/pyo3/docs/block_spec_cl/Rename_Block_Spec.md`
> **Evidence base:**
> - CL spec under review (`block_spec_cl/Rename_Block_Spec.md`)
> - gem5 reference spec (`block_spec_gem5/Rename_Block_Spec.md`)
> - gem5 C++ source: `src/cpu/o3/rename.hh` (line refs use file's own numbering) and `src/cpu/o3/rename.cc`
> - Sibling CL specs: `RenameMap_Block_Spec.md`, `FreeList_Block_Spec.md`, `ROB_Block_Spec.md`, `Commit_Block_Spec.md`
> - Upper-level: `block_spec_cl/O3_Control_Spec.md`
> - Implementation context: `docs/changes/o3_control/CONTEXT.md`
> - Template: `docs/reviews/o3e_respose/Scoreboard_Block_Review_Response.md`

## Verdict

**ACCEPT WITH FIXES.** The CL Rename spec is a well-structured 645-line distillation of the gem5 Rename stage that faithfully preserves the load-bearing hardware deviations documented in CONTEXT.md (ROB-owned history instead of `historyBuffer`, Rename-driven ROB insert, Commit-owned `freeingInProgress` drain, `bc_serialize_after_active` eliminating `serializeOnNextInst`, per-thread `resumeSerialize`/`resumeUnblocking`, half-cycle ROB boundary). The FSM, phase ordering, source-before-dest ordering, WAW / serialize ordering, and squash queue-clear ordering all match the gem5 C++ source. The review is accurate in its core findings: the four MAJOR issues are all real and worth fixing before RTL/CL implementation — three are cross-block signal-definition mismatches (`cmt_fip_full`, `rmap_bypass_stall`, the FIP-clear ownership violation) and one is a state-table coverage gap (LSQ shadow counters + cached free-entry state). All cross-block conflicts are **flagged for main-agent arbitration** rather than unilaterally resolved, with concrete recommendations. The 25+ MINOR/NIT findings are cleanly resolvable within the Rename spec itself; none are blockers.

Two findings deserve partial pushback: (a) the `bc_rename_rob_squashing` gating claim is structurally redundant with the existing FSM (the `Squashing` state already gates new-instruction processing — see Issue 1.1-b), and (b) the `rmap_free_entries` omission is a documented simplification that is defensible for the CL level (see Issue 1.2-c). Everything else in the review is correct.

---

## Issue-by-Issue Analysis

Issues are numbered to mirror the review's action items. Each subsection gives: review claim, validity verdict, evidence, HW adaptation assessment (where applicable), recommendation, and proposed spec change.

### Issue 1.1-a: LSQ in-flight shadow counters missing from §2.1 state table (MAJOR)

- **Review claim:** §2.1 lists only `instsInProgress[tid]`; gem5 also maintains `loadsInProgress[tid]` and `storesInProgress[tid]` (`rename.hh:383-388`), required for the LQ/SQ capacity formulas in the non-bypass path (gem5 ref §2.6.3/2.6.4). §3.2 note (line 339) gestures at them but does not declare them as state.
- **Validity:** **Valid.** Evidence:
  - `rename.hh:383` declares `int loadsInProgress[MaxThreads];`
  - `rename.hh:388` declares `int storesInProgress[MaxThreads];`
  - gem5 ref §2.13 (line 1365-1366) lists both as Rename state.
  - gem5 ref §2.15 (lines 1419-1421) explicitly tracks them, decremented by `bc_dispatched_to_lq` / `bc_dispatched_to_sq`.
  - CL Rename §3.2 line 339 only says "`loadsInProgress`/`storesInProgress` are maintained similarly" — declarative prose, not a state-table row.
  - CL Rename §3.6 line 392 references `instsInProgress[tid]==0` as the non-bypass SerializeStall exit clause — but the LSQ counters are equally required for the LQ/SQ per-instruction checks in §3.2 (lines 292-293), which currently use raw `bc_free_lq_entries` / `bc_free_sq_entries` only (i.e., they assume the bypass is always available).
- **HW adaptation assessment:** Correct omission only when the combinational readback+write-bypass prerequisite (§3.1) is satisfied. When the implementation falls back to shadow counters, both LSQ counters are functionally required (gem5 ref §2.6.5 confirms all three counters are eliminated together by the bypass — they form one unit).
- **Recommendation:** **ACCEPT.** Add both counters to §2.1 as optional/conditional rows.
- **Proposed spec change:** In §2.1, immediately after the `instsInProgress[tid]` row, add:
  ```
  | `loadsInProgress[tid]` | log2(LQSize+1) | Shadow count of loads renamed but not yet reflected in LQ free-entry count (used only if occupancy bypass is unavailable) |
  | `storesInProgress[tid]` | log2(SQSize+1) | Shadow count of stores/atomics renamed but not yet reflected in SQ free-entry count (used only if occupancy bypass is unavailable) |
  ```
  And tighten §3.2 line 339 to read: "`loadsInProgress[tid]`/`storesInProgress[tid]` (declared in §2.1) are maintained similarly for LSQ capacity, decremented by `bc_dispatched_to_lq[tid]`/`bc_dispatched_to_sq[tid]`."

### Issue 1.1-b: `bc_rename_rob_squashing` role under-specified (MINOR)

- **Review claim:** §3.8 (Squash Recovery) never states that `bc_rename_rob_squashing[tid]` gates new-instruction processing for the squashed thread during the walk.
- **Validity:** **Partially valid — the claim is technically correct but the gap is structurally redundant.** Evidence:
  - The CL Rename FSM already gates new-instruction processing via the `Squashing` state (§6.2 line 588: `Squashing | ROB walk in progress | Walk done → Running/SerializeStall/Unblocking`). The rename loop only runs when `renameStatus[tid] != Squashing` (the §6.2 state descriptions make this explicit). So the gating happens — just via FSM state, not via a direct `bc_rename_rob_squashing` test in the loop body.
  - The gem5 C++ uses BOTH mechanisms: `checkSignalsAndUpdate()` at `rename.cc:1395-1416` handles the FSM transition out of `Squashing`, and `renameInsts()` (the loop body) is gated by the FSM state. The `robSquashing` signal at `rename.cc:1366` is used for the **FIP drain** path, not for new-instruction gating. This matches the gem5 ref §2.12 (line 1242): "`bc_rename_rob_squashing` ... gates new instruction processing during squash walk" — but the gem5 ref's own table at line 1242 conflates the FIP-drain role with the gating role.
  - The CL spec's deviation moves FIP drain to Commit (§1.8). With FIP drain no longer in Rename, the **sole** role of `bc_rename_rob_squashing` in Rename is the FSM transition trigger (covered by §6.2). The signal is consumed in §1.9 (line 181) but its only documented use is implicit.
- **HW adaptation assessment:** The CL spec's choice to gate via FSM state (not via direct signal test) is a valid HW simplification — fewer combinational inputs to the rename loop, the FSM is the single source of truth. But the signal is consumed (§1.9) without a stated purpose, which is confusing.
- **Recommendation:** **ACCEPT WITH FIX — but the fix is documentation, not new gating logic.** State that `bc_rename_rob_squashing[tid]` is consumed by the FSM to detect squash completion (drives the `Squashing → Running/SerializeStall/Unblocking` transition in §6.2/§6.3); new-instruction processing is gated by the `Squashing` state itself, not by a direct test of this signal in the rename loop body. Do NOT add a redundant gating test.
- **Proposed spec change:** In §1.9, replace the `bc_rename_rob_squashing` row description with: "ROB squash walk in progress; drives the `Squashing` state transition (§6.2). New-instruction processing is gated by the FSM `Squashing` state, not by a direct test of this signal in the rename loop." And in §3.8, add a one-line note: "While `renameStatus[tid] == Squashing`, the rename loop is skipped (see §6.2); new instructions for this thread accumulate in `insts[tid]` / `skidBuffer[tid]` and are processed after the walk completes."

### Issue 1.1-c: Per-instruction `canRename()` mechanism ambiguous (MINOR)

- **Review claim:** §1.3 line 78 defines `rmap_can_rename_result` as "first instruction" pre-check, but §3.2 line 296 calls `renameMap.canRename(inst)` per-instruction inside the loop. No distinct signal is defined for the per-instruction check.
- **Validity:** **Valid.** Evidence:
  - The gem5 ref §2.8 (lines 619-647) explicitly distinguishes `canRenamePreCheck()` (pre-scan of the first instruction) from `canRename(inst)` (per-instruction check inside the loop), and documents that the per-instruction check reads the adjusted `rmap_free_entries[C]` count after same-cycle allocations via the bypass write buffer.
  - The CL RenameMap spec §2.1 line 76 says `rmap_can_rename_result` is "True when every renameable class has at least one free register (`AND_over_c fl_alloc_empty[c] == 0`)" — this is the pre-check semantics (single aggregated bit, no per-instruction adjustment).
  - The CL Rename §3.2 line 296 uses `renameMap.canRename(inst)` — a method call, not a signal. An RTL implementer cannot tell from §1.3 how the per-instruction check is wired.
- **HW adaptation assessment:** The mechanism is real and load-bearing (gem5 ref §2.8 "Same-cycle allocation accounting" at lines 633-647): the RenameMap bypass write buffer decrements the effective per-class count on each same-cycle allocation, and the per-instruction check reads the adjusted count. This is already required for intra-bundle dependency handling (§1.3 intra-bundle note, line 95). The CL spec simply doesn't tell the implementer that the per-instruction check rides on the same bypass mechanism.
- **Recommendation:** **ACCEPT.** Add a one-line clarification in §1.3.
- **Proposed spec change:** In §1.3, append to the `rmap_can_rename_result` Description cell: "(pre-check; the per-instruction `canRename(inst)` call inside the loop (§3.2 line 296) re-evaluates per-class availability after same-cycle allocations, using the same RenameMap bypass write buffer that handles intra-bundle source-lookup visibility — see §1.3 intra-bundle note and RenameMap spec §3.3)."

### Issue 1.1-d: Cached `freeEntries[tid]` / `emptyROB[tid]` state not in §2.1 (MINOR)

- **Review claim:** `freeEntries[tid]` and `emptyROB[tid]` are present in gem5 C++ (`rename.hh:409,415`) and needed for the non-bypass path; the CL spec assumes combinational readback as default but offers the shadow-counter fallback without listing the cached state.
- **Validity:** **Valid.** Evidence:
  - `rename.hh:398-404` declares `struct FreeEntries { unsigned iqEntries; unsigned robEntries; unsigned lqEntries; unsigned sqEntries; };`
  - `rename.hh:409` declares `FreeEntries freeEntries[MaxThreads];`
  - `rename.hh:415` declares `bool emptyROB[MaxThreads];`
  - gem5 ref §2.13 (lines 1367-1368) lists both.
  - gem5 ref §2.1 (lines 100-141) documents the `readFreeEntries` conditional-update protocol gated by `bc_used_*` signals — these cached counts are part of that protocol.
  - The CL Rename §3.1 prerequisite (line 247) says: "If the implementation uses delayed occupancy updates instead, Rename must maintain `instsInProgress`/`loadsInProgress`/`storesInProgress` shadow counters" — but the shadow-counter note does not mention `freeEntries`/`emptyROB`, which are the cached copies of the counts themselves (separate from the in-flight adjustment counters).
- **HW adaptation assessment:** Correctly omitted when combinational readback+write-bypass is in use (gem5 ref §2.6.5, line 451: "If the backward bus provides combinational (same-cycle) occupancy readback ... the `instsInProgress` / `loadsInProgress` / `storesInProgress` shadow counters are unnecessary"). The cached `freeEntries`/`emptyROB` is a separate fallback structure that is only needed when the backward bus does not provide combinational occupancy at all (only registered updates gated by `bc_used_*`). The CL spec assumes the bypass is the default, so the omission is defensible — but should be listed as optional.
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §2.1, add after the `instsInProgress` row (and the new `loadsInProgress`/`storesInProgress` rows from Issue 1.1-a):
  ```
  | `freeEntries[tid]` | struct {log2(ROBSize+1), log2(IQSize+1), log2(LQSize+1), log2(SQSize+1)} | Cached free-entry counts for ROB/IQ/LQ/SQ (used only if combinational occupancy readback is unavailable; updated from `bc_free_*_entries` when `bc_used_*` is asserted — see gem5 ref §2.1) |
  | `emptyROB[tid]` | 1 | Cached ROB-empty flag (used only if combinational readback is unavailable; updated from `bc_rob_empty` when `bc_used_rob` is asserted) |
  ```

### Issue 1.1-e: Drain handling not mentioned (MINOR)

- **Review claim:** gem5 C++ provides `isDrained()` / `drainSanityCheck()` (`rename.hh:182-186`, `rename.cc:341-370`); the CL Commit spec (§3.12) defines the drain protocol. The CL Rename spec does not state Rename's drain precondition.
- **Validity:** **Valid.** Evidence:
  - `rename.hh:182-186` declares `void drainSanityCheck() const;` and `bool isDrained() const;`
  - `rename.cc:342` defines `Rename::isDrained() const`.
  - `rename.cc:362` defines `Rename::drainSanityCheck() const`.
  - CL Commit §3.12 (line 386-388) defines the drain owner: Commit drives the drain via `cpu_drain_req`/`cpu_drain_resume`, recognises a drain boundary during `commitInsts()`, and invokes `squashAfter`. Rename is not the drain owner but is downstream of the squash that the drain triggers.
  - CONTEXT.md item 3 confirms: "Drain handling (Spec 3.12): drainPending/drainImminent state exists but undriven. No cpu_drain_req/cpu_drain_resume interface." — this is an implementation gap, not a spec-design gap; the spec designates Commit as the drain owner, which is correct.
- **HW adaptation assessment:** Rename's drain precondition is implicit: queues empty, status `Idle`/`Running`, no in-flight `Squashing`. A one-line cross-reference suffices.
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** Add a new subsection §3.11 "Drain Handling" (or append to §3.10):
  ```
  ### 3.11 Drain Handling

  Drain is owned by Commit (see Commit spec §3.12). Rename is not the drain owner;
  its drain-ready condition is: `insts[tid]` and `skidBuffer[tid]` empty for all
  threads, `renameStatus[tid] ∈ {Idle, Running}`, and no active squash walk
  (`bc_rename_rob_squashing` deasserted for all threads). When Commit initiates a
  drain-time `squashAfter`, Rename handles the resulting squash via the normal
  §3.8 path. (Implementation gap: see CONTEXT.md item 3 — drain interface not yet
  wired in the CL model.)
  ```

### Issue 1.1-f: Interrupt handling not mentioned (MINOR)

- **Review claim:** Interrupts are owned by Commit (CL Commit §3.11); the gem5 reference Rename does not handle interrupts either. A one-line note would prevent implementer confusion.
- **Validity:** **Valid (acknowledged out of scope).** Evidence:
  - CL Commit §3.11 (line 366-384) owns interrupt handling.
  - The gem5 ref Rename spec does not handle interrupts (no `propagateInterrupt` / `processInterrupt` references in `rename.hh`/`rename.cc`).
- **HW adaptation assessment:** Correct scoping. Rename is downstream of an interrupt-driven squash via the normal §3.8 path; no special handling needed.
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** Add a one-line note to §3.10 (Block / Unblock) or as a new §3.12:
  ```
  > **Interrupt handling:** Owned by Commit (Commit spec §3.11). Rename plays no
  > role in interrupt detection or processing; an interrupt-driven squash reaches
  > Rename via the normal `bc_rename_squash` path (§3.8). This matches the gem5
  > reference — Rename never calls `propagateInterrupt`/`processInterrupt`.
  ```

### Issue 1.1-g: Checkpoint save trigger conditions not stated (MINOR)

- **Review claim:** §3.9 describes the save/restore handshake but does not list the trigger conditions (every branch, `SquashCheckpointInterval` boundary, serialization points) that the gem5 ref §2.11 enumerates.
- **Validity:** **Valid.** Evidence:
  - gem5 ref §2.11 (lines 1123-1138) enumerates the triggers: every branch, `SquashCheckpointInterval` boundaries, serialization points, with the `SkipUnconditional`/`SkipLowConfidence` skip policy.
  - CL Rename §3.9 (lines 455-458) only describes the save/restore handshake protocol — no triggers.
  - CONTEXT.md item 17: "Checkpoint initiate by RenameCL (Rename_Block_Spec 3.9): Optional. Sub-component support (RenameMapCL + FreeListCL) exists but RenameCL never initiates checkpoint save/restore (no branch/interval boundary detection)." — the implementation does not initiate checkpoints at all, so the trigger list is currently moot for the CL model, but the spec should still document the intended triggers for future RTL.
- **HW adaptation assessment:** For an optional feature, a brief trigger list is appropriate. The gem5 ref's extensive analysis (lines 1123-1203) is too detailed for the CL spec; a one-row summary suffices.
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §3.9, after the "Save" bullet, add:
  ```
  **Checkpoint save triggers (when enabled):**
  - Every branch instruction (or any instruction that may cause a misprediction).
  - Every `SquashCheckpointInterval` instructions (bounds worst-case gap walk distance).
  - Serialization points (when Rename enters `SerializeStall` — ROB is draining, known-good state).

  The checkpoint captures the architectural state **before** the trigger instruction's
  destination registers are renamed. See gem5 ref §2.11 for the full trigger analysis
  and the `SkipUnconditional`/`SkipLowConfidence` policies that reduce save bandwidth
  pressure. (Implementation gap: see CONTEXT.md item 17 — checkpoint initiation not
  implemented in the CL model; the sub-component interfaces exist.)
  ```

### Issue 1.2-a: `cmt_fip_full` consumed by Rename but not defined in CL Commit spec (MAJOR — CROSS-BLOCK, FLAGGED FOR ARBITRATION)

- **Review claim:** `cmt_fip_full` is consumed by Rename (§1.8 line 171) but not defined in CL Commit §1.5 (lines 79-87) nor in O3_Control_Spec.
- **Validity:** **Valid.** Evidence:
  - CL Rename §1.8 line 171: `| cmt_fip_full | 1 | FIP buffer full — stall walk |`
  - CL Commit §1.5 (lines 84-87): only `cmt_fip_write_valid`, `cmt_fip_write_phys_reg`, `cmt_fip_write_thread` — no `cmt_fip_full`.
  - O3_Control_Spec §3.4 (lines 287-302) describes the FIP populate/drain ownership model but does not list `cmt_fip_full` as a signal.
  - gem5 ref §3.6 (line 2090) DOES define `cmt_fip_full`: "FIP buffer is full — back-pressure signal from Commit. When asserted, the ROB walk must stall until Commit drains entries."
  - gem5 ref §2.12 (lines 1292-1300) recommends the FIP buffer be a circular FIFO and describes the back-pressure semantics.
- **HW adaptation assessment:** The back-pressure signal is required for the streaming-drain-with-back-pressure approach (gem5 ref §2.12, line 1325: "the most area-efficient default"). Without it, the FIP buffer must be sized to `ROBSize × MaxDestRegs` worst-case (FreeList spec §7 `FreeInProgressBufDepth = ROBSize × MaxDestRegs`) — a substantial SRAM. With back-pressure, the buffer can be `2 × SquashWidth × MaxDestRegs` (small). The CL spec leaves the choice to the implementation but cannot do so if `cmt_fip_full` is not in the Commit interface.
- **Recommendation:** **FLAG FOR MAIN-AGENT ARBITRATION.** Two options:
  - **Option A (recommend):** Add `cmt_fip_full` to CL Commit §1.5 (and to O3_Control_Spec §5.3 backward-bus inventory). This unblocks the streaming-drain optimisation and matches the gem5 ref §3.6. Cost: one combinational signal from Commit to Rename.
  - **Option B:** Drop `cmt_fip_full` from CL Rename §1.8; mandate `FreeInProgressBufDepth = ROBSize × MaxDestRegs` (no back-pressure, larger SRAM). Cost: larger SRAM but simpler walk control.
  - Option A is more HW-friendly (smaller SRAM, matches gem5 ref, matches FreeList spec §7's stated recommendation). Option B is acceptable if the design team prioritises walk-control simplicity.
- **Proposed spec change:** See Cross-Block Conflicts §1.

### Issue 1.2-b: `rmap_bypass_stall` defined in RenameMap but missing from Rename §1.3 (MAJOR — CROSS-BLOCK, FLAGGED FOR ARBITRATION)

- **Review claim:** `rmap_bypass_stall` is defined in RenameMap §2.1 (line 78) but absent from CL Rename §1.3.
- **Validity:** **Valid.** Evidence:
  - CL RenameMap §2.1 line 78: `| rmap_bypass_stall | 1 | RenameMap → Rename | Combinational | Asserted when the bypass write buffer cannot accept all pending writes; Rename holds the current rename bundle for one cycle |`
  - CL Rename §1.3 (lines 69-93): no `rmap_bypass_stall` row.
  - CL Rename §3.2 (lines 272-339) rename loop: no test for `rmap_bypass_stall` — the loop assumes the RenameMap accepts all writes in the same cycle, which is the bypass-buffer-full violation case.
  - CONTEXT.md item 25: "Commit/squash mutual exclusion not enforced (RenameMap_Block_Spec 8.2): Both set_req and commit_set_req can be called in same cycle without error." — this is a related gap but not the same one.
- **HW adaptation assessment:** The signal is required for correctness when the bypass write buffer saturates (e.g., 8-wide bundle with 2 dest regs each = 16 writes; if the bypass buffer has fewer than 16 slots, the buffer fills mid-bundle). Without it, the RenameMap would silently drop or mis-order speculative writes. The CL RenameMap spec §3.3 line 148 says "The buffer is cleared every cycle after the SRAM write takes effect" — implying the buffer is sized for one cycle's worth of writes. If sizing matches the rename width, the stall never fires and the signal is harmless to add (always deasserted). If sizing is smaller (area optimisation), the stall is load-bearing.
- **Recommendation:** **FLAG FOR MAIN-AGENT ARBITRATION.** Recommend adding `rmap_bypass_stall` to CL Rename §1.3 consumed signals (RenameMap → Rename), and adding a test in §3.2's rename loop: "If `rmap_bypass_stall` is asserted, hold the current rename bundle for one cycle (do not advance `toIEWIndex`, do not pop the queue, set `blockThisCycle`, break)." Cost: one signal, one test. Alternatively, document in §1.3 that the RenameMap bypass buffer is sized to `MaxWidth × MaxDestRegs` entries so the stall never fires (architectural guarantee), making the signal a defensive back-pressure only.
- **Proposed spec change:** See Cross-Block Conflicts §2.

### Issue 1.2-c: `rmap_free_entries[NumRegClasses_renameable]` not listed in CL Rename §1.3 (MINOR — CROSS-BLOCK)

- **Review claim:** `rmap_free_entries` is defined in RenameMap §2.1 (line 77) but not listed in CL Rename §1.3 (only the aggregated `rmap_can_rename_result` is listed). The gem5 ref treats `rmap_free_entries` as authoritative per-class signal enabling a stronger `canRenameBundle()` pre-scan.
- **Validity:** **Valid but defensible as a simplification.** Evidence:
  - CL RenameMap §2.1 line 77 defines `rmap_free_entries[NumRegClasses_renameable]`.
  - CL Rename §1.3 line 78 only lists `rmap_can_rename_result` (the aggregated bit).
  - gem5 ref §2.8 (lines 614-620) treats `rmap_free_entries` as the authoritative per-class signal.
  - gem5 ref §2.8 (lines 678-686) distinguishes `canRenamePreCheck()` (first instruction) from `canRenameBundle()` (whole bundle, requires `rmap_free_entries`).
  - The CL Rename §3.2 (lines 278-281) uses only the pre-check; the per-instruction check is the same `rmap_can_rename_result` re-evaluated via the bypass write buffer (per Issue 1.1-c). The CL design does not implement `canRenameBundle()`.
- **HW adaptation assessment:** The simplification is reasonable at the CL level — `rmap_can_rename_result` is sufficient for `canRenamePreCheck()`, and the per-instruction check rides on the bypass write buffer (Issue 1.1-c). `rmap_free_entries` is an optional optimisation signal that enables the stronger `canRenameBundle()` pre-scan, which the CL design does not use. Listing it as optional (for future use) improves traceability without mandating it.
- **Recommendation:** **ACCEPT (MINOR — optional reference).**
- **Proposed spec change:** In §1.3, after the `rmap_can_rename_result` row, add:
  ```
  | `rmap_free_entries[NumRegClasses_renameable]` (optional) | log2(NumPhysRegs+1) × NumRegClasses_renameable | RenameMap → Rename | Per-class free physical register count (pass-through from FreeList). Optional; enables a stronger `canRenameBundle()` pre-scan that sums per-class destination counts across the whole bundle before entering the loop. Not used by the default `canRenamePreCheck()` path. See gem5 ref §2.8. |
  ```

### Issue 1.2-d: `rmap_set_thread` defined in CL Rename §1.3 but not in RenameMap §2.1 (MINOR — CROSS-BLOCK, FLAGGED FOR ARBITRATION)

- **Review claim:** `rmap_set_thread` is in CL Rename §1.3 line 82 but not in RenameMap §2.1's request table.
- **Validity:** **Valid.** Evidence:
  - CL Rename §1.3 line 82: `| rmap_set_thread | ThreadIdWidth | Rename → RenameMap | Thread for squash setEntry |`
  - CL RenameMap §2.1 (lines 56-64): request table lists `rmap_set_req_valid`, `rmap_set_arch_reg`, `rmap_set_phys_reg` — no `rmap_set_thread`.
  - gem5 ref §3.3.1 (line 1874) DOES list `rmap_set_thread`: "Thread ID for the set operation (selects which per-thread rename map to update during squash recovery)."
  - CONTEXT.md does not record a decision to drop this signal.
- **HW adaptation assessment:** The signal is required when there is a single shared RenameMap (not per-thread instantiated) — `setEntry` during squash recovery must target the squashed thread's speculative map. If the RenameMap is per-thread instantiated (each thread has its own RenameMap module), the thread is implied by the module instance and the signal is unnecessary. The CONTEXT.md does not state which model is used; the CL RenameMap §1 (line 12) says "shared resource" — suggesting a single shared RenameMap, which would require the signal.
- **Recommendation:** **FLAG FOR MAIN-AGENT ARBITRATION.** Two consistent options:
  - **Option A (recommend):** Add `rmap_set_thread` to CL RenameMap §2.1's request table, matching gem5 ref §3.3.1 and CL Rename §1.3. The RenameMap is a shared resource; the thread selector is required.
  - **Option B:** Drop `rmap_set_thread` from CL Rename §1.3 and document that the RenameMap is per-thread instantiated (the thread is implied by the module instance). This contradicts CL RenameMap §1's "shared resource" characterisation and would require updating the RenameMap spec's overview.
  - Option A is more consistent with the existing CL design and the gem5 ref. Cost: one signal.
- **Proposed spec change:** See Cross-Block Conflicts §3.

### Issue 1.2-e: `fl_ckpt_*` checkpoint signals referenced in §3.9 but not in §1.4 (MINOR — internal)

- **Review claim:** §3.9 (lines 457-458) references `fl_ckpt_save_valid`, `fl_ckpt_restore_valid`, `fl_ckpt_restore_done`, which are defined in FreeList §2.4 (lines 81-85). But CL Rename §1.4 (lines 101-107) only lists `fl_alloc_*` signals and omits the checkpoint interface.
- **Validity:** **Valid.** Evidence:
  - CL Rename §3.9 line 457: "Assert `rmap_checkpoint_save_valid` / `fl_ckpt_save_valid` at branch or interval boundaries."
  - CL Rename §1.4 (lines 101-107): only `fl_alloc_req_valid`, `fl_alloc_req_reg_class`, `fl_alloc_resp_valid`, `fl_alloc_resp_phys_reg`, `fl_alloc_empty` — no `fl_ckpt_*`.
  - CL FreeList §2.4 (lines 81-85): defines `fl_ckpt_save_valid`, `fl_ckpt_save_id`, `fl_ckpt_restore_valid`, `fl_ckpt_restore_id`, `fl_ckpt_restore_done`.
  - CL Rename §1.4 line 99 says: "FreeList allocation is normally encapsulated inside the RenameMap `rename()` operation. The signals below are the underlying allocation interface; in the PyMTL3 CL model they may be internal to the RenameMap module." — this scopes §1.4 to allocation only, but does not explicitly forward-reference §3.9 for checkpoint signals.
- **HW adaptation assessment:** The omission is a documentation gap, not a design gap. The signals exist in the FreeList spec and are referenced in §3.9.
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §1.4, append after the table:
  ```
  > **Checkpoint interface (optional):** The `fl_ckpt_save_valid` / `fl_ckpt_save_id` /
  > `fl_ckpt_restore_valid` / `fl_ckpt_restore_id` / `fl_ckpt_restore_done` signals are
  > defined in FreeList spec §2.4 and used by §3.9 of this spec. They are omitted from
  > the table above (which covers only the allocation sub-interface) for brevity; see
  > FreeList spec §2.4 for full definitions and §3.9 here for the save/restore protocol.
  ```

### Issue 1.2-f: Checkpoint signal naming diverges from gem5 reference (MINOR)

- **Review claim:** CL specs use `rmap_checkpoint_save_ack` / `rmap_checkpoint_restore_ack`; gem5 ref uses `rmap_ckpt_save_done` / `rmap_ckpt_restore_done`. CL Rename and CL RenameMap are internally consistent (both use `rmap_checkpoint_*`).
- **Validity:** **Valid (intentional divergence, no action required).** Evidence:
  - CL Rename §1.3 lines 86-92: `rmap_checkpoint_save_ack`, `rmap_checkpoint_restore_ack`, etc.
  - CL RenameMap §2.3 lines 104-114: same naming.
  - gem5 ref §3.3.2 (lines 1915-1916): `rmap_ckpt_save_done`, `rmap_ckpt_restore_done`.
  - The CL specs are internally consistent; the divergence is from the gem5 ref's naming only.
- **HW adaptation assessment:** N/A (naming only). The CL naming is more verbose but unambiguous.
- **Recommendation:** **NO ACTION REQUIRED.** The CL-internal consistency is sufficient. Naming alignment with the gem5 ref is optional and would require coordinated changes across both CL specs.
- **Proposed spec change:** None.

### Issue 1.3-a: §2.1 state table omits several gem5 state variables (MAJOR + MINOR)

- **Review claim:** Missing: `loadsInProgress[tid]`, `storesInProgress[tid]`, `freeEntries[tid]`, `emptyROB[tid]`, `freeingInProgress[tid]`, `serializeOnNextInst[tid]`. LSQ/freeEntries omissions are MAJOR; the documentation-only omissions (`freeingInProgress`, `serializeOnNextInst`) are MINOR.
- **Validity:** **Valid (decomposes into the issues above plus documentation-only items).** Evidence:
  - `loadsInProgress`/`storesInProgress`: see Issue 1.1-a (MAJOR).
  - `freeEntries`/`emptyROB`: see Issue 1.1-d (MINOR).
  - `freeingInProgress[tid]`: owned by Commit in this design (CL Rename §1.8, CL Commit §2.3, gem5 ref §2.12 line 1223: "freeingInProgress is drained by Commit when the squash is confirmed complete"). Its omission from Rename state is correct but should be stated explicitly.
  - `serializeOnNextInst[tid]`: intentionally eliminated by `bc_serialize_after_active` (CL Rename §3.6 note line 399, gem5 ref §2.7.2 line 551). Its omission is correct but should be listed as "eliminated" for traceability.
  - `stalls[tid].commit`: dead code in gem5 (gem5 ref §2.13 line 1370). Correctly omitted.
- **HW adaptation assessment:** The CL spec's omissions are mostly correct HW simplifications; the gap is documentation (traceability for the intentionally-eliminated variables).
- **Recommendation:** **ACCEPT.** Add the four functional state variables (Issues 1.1-a, 1.1-d) plus two documentation rows for the intentionally-omitted variables.
- **Proposed spec change:** In §2.1, after the existing rows, add:
  ```
  | `freeingInProgress[tid]` | — | **Commit-owned, not Rename state** (see §1.8 and Commit spec §2.3). Rename populates via `cmt_fip_write_*`; Commit drains via `cmt_fl_free_req_*`. Listed here for traceability — gem5 ref §2.13 has it as Rename state, this spec moves it to Commit. |
  | `serializeOnNextInst[tid]` | — | **Eliminated** by `bc_serialize_after_active` (Commit → IQ; see §3.6 note and gem5 ref §2.7.2). gem5 ref §2.13 has it as Rename state; this spec removes it. |
  ```

### Issue 1.3-b: Reset table (§6.4) incomplete (MINOR)

- **Review claim:** §6.4 omits reset values for `freeEntries[tid]`, `emptyROB[tid]`, `freeingInProgress[tid]` (Commit-owned, but Rename's view should be cleared), and the eliminated `serializeOnNextInst`.
- **Validity:** **Valid.** Evidence:
  - CL Rename §6.4 (lines 606-617): lists `renameStatus`, `insts`, `skidBuffer`, `serializeInst`, `resumeSerialize`, `resumeUnblocking`, `stalls[tid].iew`, `instsInProgress`, `toIEWIndex`, `blockThisCycle` — but not `loadsInProgress`/`storesInProgress`/`freeEntries`/`emptyROB`/`freeingInProgress`/`serializeOnNextInst`.
  - gem5 ref §2.17 (lines 1509-1528) gives the complete reset sequence, including `loadsInProgress[tid] ← 0`, `storesInProgress[tid] ← 0`, `freeEntries[tid] ← {0,0,0,0}`, `emptyROB[tid] ← false`, `serializeOnNextInst[tid] ← false`, `freeingInProgress[tid].clear()`.
- **HW adaptation assessment:** The reset values for the optional shadow counters (Issues 1.1-a, 1.1-d) should match the gem5 ref. The `freeingInProgress` reset is Commit's responsibility but Rename's view should be "drain complete / no pending drain" (which is the default after Commit reset). The `serializeOnNextInst` reset is moot (eliminated) but listing it for traceability helps.
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §6.4, add rows:
  ```
  | `loadsInProgress[tid]` | 0 |
  | `storesInProgress[tid]` | 0 |
  | `freeEntries[tid]` | `{0, 0, 0, 0}` (all cached counts zero; will be repopulated from `bc_free_*_entries` on the first `bc_used_*` assertion) |
  | `emptyROB[tid]` | false (will be repopulated from `bc_rob_empty` on the first `bc_used_rob` assertion) |
  | `serializeOnNextInst[tid]` | — (eliminated; see §2.1) |
  | `freeingInProgress[tid]` (Commit-owned) | empty (Commit's reset; Rename does not reset) |
  ```

### Issue 2-a: Squash-abort "clear freeingInProgress" violates Commit ownership (MAJOR — CROSS-BLOCK, FLAGGED FOR ARBITRATION)

- **Review claim:** §3.8 line 453 says on a new squash during the walk, Rename should "clear `freeingInProgress` entries accumulated for this thread." But Commit owns the FIP buffer; Rename cannot clear Commit's FIFO.
- **Validity:** **Valid.** Evidence:
  - CL Rename §3.8 line 453: "If a new squash arrives during the walk, abort the current walk, clear any speculative rename-map write buffer, clear `freeingInProgress` entries accumulated for this thread, and restart from the new squash point."
  - CL Rename §1.8 line 164: "During squash recovery, Rename writes squashed physical registers into Commit's `freeingInProgress` buffer. Commit drains the buffer to the FreeList after the squash completes." — Rename populates, Commit owns/drains.
  - CL Commit §2.3 (lines 188-199): FIP FIFO is Commit's per-thread state.
  - gem5 ref §2.12 (lines 1223-1232): "freeingInProgress is drained by Commit ... This flag is Commit-internal — Rename does not observe `bc_rename_rob_squashing` for drain purposes."
  - gem5 ref §3.7.5 (lines 2380-2396): On walk abort, "Physical registers accumulated in `freeingInProgress[tid]` during the aborted walk are **cleared** — the buffer is reset to empty before the new walk begins. This matches the FreeList block spec (Section 2.5, 'Superseding Squash Behavior')." — the gem5 ref mandates clearing, but does not specify who clears (in gem5, Rename owns both populate and drain, so Rename clears; in the CL design, Commit owns the FIP, so Commit must clear).
  - CL FreeList §8 (line 329): "FIP buffer overflow prevention: `FreeInProgressBufDepth` must be at least `ROBSize × MaxDestRegs` per thread, or the implementation must throttle the ROB squash walk to prevent overflow." — implies a back-pressure mechanism (Issue 1.2-a) but does not address the clear-on-abort case.
- **HW adaptation assessment:** The CL design's ownership split (Rename populates, Commit drains) creates a new requirement that does not exist in gem5: a request channel from Rename to Commit to clear the FIP on a superseding squash. Without it, the FIP would accumulate entries from the aborted walk, which the new walk would re-add (causing duplicates if not deduplicated, or breaking the FreeList spec §8 invariant that "the FIP buffer is always empty before a new walk begins").
- **Recommendation:** **FLAG FOR MAIN-AGENT ARBITRATION.** Two consistent options:
  - **Option A (recommend):** Add a `cmt_fip_clear` request signal from Rename to Commit (Rename asserts `cmt_fip_clear[tid]` for one cycle when a superseding squash arrives during a walk). Commit clears its `fip_fifo[tid]` on the next cycle. This matches the gem5 ref §3.7.5 "clear" resolution and preserves the FIP-ownership split. Cost: one signal, one Commit-side clear operation.
  - **Option B:** Specify that Commit autonomously clears `fip_fifo[tid]` whenever it asserts `bc_rename_squash[tid]` for a superseding squash (Commit is the squash initiator; it knows when a new squash supersedes an in-progress one via its own `commitStatus[tid] == ROBSquashing` state). No new signal needed. Cost: Commit must check its own `commitStatus` transition (ROBSquashing → ROBSquashing with new seqnum) and clear the FIFO. This is the simpler option and matches the gem5 ref's "drain on squash complete" model adapted to the superseding case.
  - Option B is simpler (no new signal) and is the recommended default. Option A is more general (Rename can request clear for any reason, e.g., a future checkpoint-restore shortcut that requires FIP reset) but is more than the current design needs.
- **Proposed spec change:** See Cross-Block Conflicts §4.

### Issue 2-b: Walk direction not restated in §3.8 pseudocode (MINOR)

- **Review claim:** §1.7 line 160 specifies "tail → squash point" with the last-write-wins rationale, but §3.8 pseudocode (lines 434-445) iterates "for each walked entry with seqNum > squash_seq_num" without restating the direction.
- **Validity:** **Valid.** Evidence:
  - CL Rename §1.7 line 160: "Walk direction: tail → squash point (youngest to oldest)."
  - CL Rename §3.8 line 434: "for each walked entry with seqNum > squash_seq_num:" — no direction stated.
  - gem5 ref §2.11 (lines 988-1019) gives the last-write-wins rationale and concrete example.
  - gem5 C++ `doSquash()` at `rename.cc:936` iterates `historyBuffer[tid].begin()` (newest, pushed via `push_front` at `rename.cc:1153`) → confirms tail → squash point.
  - The CL ROB spec §3.6 line 337: "The walk returns squashed entries from **youngest to oldest** so that Rename restores the rename map by applying `setEntry(archReg, prevPhysReg)` in the order received." — direction is stated in the ROB spec but not in CL Rename §3.8.
- **HW adaptation assessment:** The direction is correctness-critical for the `rmap_set_req` last-write-wins property (CL Rename §1.7 line 160). Restating it in the pseudocode block prevents an implementer from accidentally reversing it.
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §3.8, immediately above the `for each walked entry` pseudocode block (line 433), add:
  ```
  // Walk direction: tail → squash point (youngest to oldest), per §1.7.
  // This ensures the final `rmap_set_req` for each architectural register
  // carries the correct pre-squash `prev_phys_reg` (last-write-wins).
  ```

### Issue 2-c: Partial-insert / partial-rename semantics not stated (MINOR)

- **Review claim:** §3.2's loop handles `rob_insert_ack` deassertion by pushing back and breaking, and per-instruction `canRename()` failure similarly breaks after earlier instructions are renamed/inserted. The gem5 ref §2.8 "Partial rename handling" explicitly states earlier-in-the-cycle renamed instructions are committed with no rollback.
- **Validity:** **Valid.** Evidence:
  - CL Rename §3.2 lines 296-297 (canRename failure): `queue.push_front(inst); blockThisCycle = true; break` — earlier instructions in the cycle are not rolled back.
  - CL Rename §3.2 lines 327-330 (rob_insert_ack failure): `queue.push_front(inst); blockThisCycle = true; break` — earlier instructions are not rolled back.
  - gem5 ref §2.8 (lines 722-737): "When `canRenamePreCheck()` passes for the first instruction but a later instruction in the same cycle fails the per-instruction `canRename()` check, the earlier instructions that were already renamed in this cycle **are committed** — they have already been written to the `rename_to_iew` pipeline register and inserted into the ROB. The failing instruction is pushed back to the front of the rename queue, `blockThisCycle` is set, and Rename enters `Blocked` state. This partial-commit behavior matches gem5's rename loop (`rename.cc:625-770`): the loop processes instructions sequentially, and each successfully renamed instruction is immediately forwarded; there is no rollback mechanism for partially-renamed bundles."
  - gem5 C++ `rename.cc:625-770` confirms: the loop calls `renameSrcRegs`/`renameDestRegs` and `toIEW->insts[toIEWIndex] = inst` (line 325-equivalent) before the next iteration; on failure, `break` leaves earlier instructions in place.
- **HW adaptation assessment:** The implicit behaviour is correct (matches gem5). An explicit note prevents an implementer from adding erroneous rollback logic (which would be a real bug — rolling back a renamed instruction requires undoing the RenameMap write, FreeList allocation, Scoreboard unset, and ROB insert, which is expensive and incorrect mid-cycle).
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §3.2, after the rename loop (line 339, after the `Shadow counters` note), add:
  ```
  > **Partial rename/insert is retained (no rollback):** If `canRename(inst)` fails
  > for a later instruction in the bundle (line 296) or `rob_insert_ack` is
  > deasserted (line 327), the earlier instructions already renamed and inserted
  > in this cycle are **committed** to the pipeline (written to `rename_to_iew` and
  > the ROB). The failing instruction is pushed back to the front of the queue and
  > retried next cycle. There is no mid-cycle rollback — undoing a renamed
  > instruction's RenameMap write, FreeList allocation, Scoreboard unset, and ROB
  > insert mid-cycle is incorrect and not supported. Matches gem5 ref §2.8 "Partial
  > rename handling" and `rename.cc:625-770`.
  ```

### Issue 2-d: `rob_insert_ack` partial-bundle behaviour (MINOR)

- **Review claim:** ROB spec §1.2 line 32 says `rob_insert_ack` is deasserted if the slot is not requested or the ROB is full. The CL Rename loop treats a deasserted ack as a structural hazard and breaks. The spec does not address the case where the ROB reports `rob_free_entries >= N` at the bundle start but deasserts acks for later slots (e.g., SMT partitioning).
- **Validity:** **Valid (but speculative).** Evidence:
  - CL ROB §1.2 line 32: "De-asserted if the slot is not requested or the ROB is full."
  - CL ROB §3.1 (lines 211-233): the `full` check is `(count[tid] == maxEntries[tid]) or (robPolicy == Dynamic and sum(count[tid']) == ROBSize)`. Under Dynamic SMT, the per-cycle `full` re-evaluation after each insert can cause a later slot to fail even when the initial `rob_free_entries` reported enough room (another thread's insert in the same cycle consumed the last slot). This is the SMT free-entry contention case the review describes.
  - CL Rename §3.2 line 283 uses `bc_free_rob_entries[tid]` from the backward bus (Commit's view, which is per-thread). The ROB's per-slot `rob_insert_ack` is the authoritative per-slot accept/reject.
- **HW adaptation assessment:** The "break and retry next cycle" behaviour is correct (matches gem5 C++ `rename.cc:625-770` which breaks on insert failure). The SMT contention case is handled by the per-slot ack mechanism. The review's request to "confirm against the ROB spec's SMT free-entry policy" is reasonable documentation hygiene but not a correctness gap.
- **Recommendation:** **ACCEPT (minor clarification).**
- **Proposed spec change:** In §3.2, after the `rob_insert_ack` check (line 330), add a comment:
  ```
  // Note: under Dynamic SMT, `rob_free_entries` at bundle start may be
  // sufficient for N inserts, but a same-cycle insert from another thread
  // can deassert `rob_insert_ack` for later slots. The per-slot ack is
  // authoritative; break-and-retry-next-cycle is the correct response.
  // See ROB spec §3.1 (Dynamic policy: `sum(count[tid']) == ROBSize`).
  ```

### Issue 2-e: FSM table vs §3.6 SerializeStall exit condition mismatch (MINOR)

- **Review claim:** §3.6 line 392 gives the exit condition as "`bc_rob_empty[tid]` is true (with write-bypass) or `bc_rob_empty[tid] && instsInProgress[tid]==0` otherwise." The FSM table (§6.3 line 599) lists only "`bc_rob_empty` true" as the exit condition, omitting the `instsInProgress==0` clause for the non-bypass case.
- **Validity:** **Valid.** Evidence:
  - CL Rename §3.6 line 392: "Exit when `bc_rob_empty[tid]` is true (with write-bypass) or `bc_rob_empty[tid] && instsInProgress[tid]==0` otherwise."
  - CL Rename §6.3 line 599: `| SerializeStall | bc_rob_empty true | Running / Unblocking | Re-queue serializing instruction |` — omits the non-bypass clause.
  - gem5 ref §2.7.1 (lines 490-494): "The stall persists until **both** `bc_rob_empty[tid]` is asserted **and** `instsInProgress[tid] == 0`. HW deviation: When `instsInProgress` is eliminated (Section 7.5), the exit condition simplifies to `bc_rob_empty[tid]` alone."
  - The CL spec assumes the bypass is the default (§3.1 prerequisite), so the FSM table's `bc_rob_empty`-only condition is correct for the default. The mismatch is that §3.6 documents the non-bypass fallback but §6.3 does not.
- **HW adaptation assessment:** The FSM table is correct for the default (bypass) configuration. The mismatch is a documentation gap for the non-bypass fallback.
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §6.3, change the SerializeStall exit condition cell to:
  ```
  | SerializeStall | `bc_rob_empty` true (with write-bypass); or `bc_rob_empty && instsInProgress==0` (non-bypass — see §3.6) | Running / Unblocking | Re-queue serializing instruction |
  ```

### Issue 3.1-a: Bypass-mode selector parameter absent (MINOR)

- **Review claim:** §2.1 marks `instsInProgress` as "used only if occupancy bypass is unavailable," and §3.1/3.2 make the bypass assumption a prerequisite. But §7 (Design Parameters) has no parameter selecting bypass vs non-bypass mode.
- **Validity:** **Valid.** Evidence:
  - CL Rename §2.1 line 226: `instsInProgress[tid]` "(used only if occupancy bypass is unavailable)".
  - CL Rename §3.1 line 247: "Prerequisite: The hazard checks below assume the backward bus provides same-cycle occupancy readback with write-bypass ... If the implementation uses delayed occupancy updates instead, Rename must maintain `instsInProgress`/`loadsInProgress`/`storesInProgress` shadow counters."
  - CL Rename §7 (lines 623-645): no `CombinationalOccupancyReadback` parameter.
  - gem5 ref §2.6.5 (line 451) and §7.5 (line 2936) explicitly mark this as a design-time switch.
- **HW adaptation assessment:** The parameter is required for an implementer to know which path is mandated. Without it, the §3.1 prerequisite is ambiguous (is it a hard requirement or a default?).
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §7, add:
  ```
  | `CombinationalOccupancyReadback` | true | If true, the backward bus provides same-cycle occupancy readback with write-bypass (§3.1 prerequisite satisfied); shadow counters `instsInProgress`/`loadsInProgress`/`storesInProgress`/`freeEntries`/`emptyROB` are unused. If false, Rename maintains the shadow counters and the §3.6 SerializeStall exit condition includes the `instsInProgress==0` clause. |
  ```

### Issue 3.1-b: `fl_ckpt_*` referenced in §3.9 but absent from §1.4 (MINOR)

- **Validity:** **Valid — duplicate of Issue 1.2-e.** See Issue 1.2-e for the proposed spec change.

### Issue 3.1-c: `bc_rename_serialize_stall` marked optional (consistent)

- **Review claim:** §1.9 marks `bc_rename_serialize_stall` as optional, consistent with §6.2/6.3 and the gem5 ref's optional classification. The O3_Control_Spec does not mention this signal (see Issue 3.2-c).
- **Validity:** **Valid (consistent internally).** Evidence:
  - CL Rename §1.9 line 203: `bc_rename_serialize_stall[MaxThreads] (optional)`.
  - CONTEXT.md item 22: "`bc_rename_serialize_stall` not produced (Rename_Block_Spec 1.9): No separate signal distinguishes serialize stall from structural block." — implementation gap, not a spec-design gap.
  - gem5 ref §3.2.3 (line 1828): "The `bc_rename_serialize_stall` signal is optional — a minimal implementation can use `bc_rename_block` alone."
- **Recommendation:** **NO ACTION REQUIRED (internal consistency).** The cross-spec gap is Issue 3.2-c.

### Issue 3.2-a: `cmt_fip_full` not defined in O3_Control_Spec (MAJOR — CROSS-BLOCK, duplicate of 1.2-a)

- **Validity:** **Valid — same root cause as Issue 1.2-a.** See Issue 1.2-a and Cross-Block Conflicts §1.

### Issue 3.2-b: Scoreboard signal naming differs in abstraction (MINOR)

- **Review claim:** O3_Control_Spec §5.1 refers to the Rename→Scoreboard interface as `rename_sb_req` (for `unsetReg`). CL Rename uses detailed `sb_unset_req_valid` / `sb_unset_phys_reg` / `sb_rename_query_*` names.
- **Validity:** **Valid (high-level vs detailed naming, not a contradiction).** Evidence:
  - O3_Control_Spec §5.1 (line 405): `rename_sb_req | Control → Scoreboard | Mark destination register busy (unsetReg at allocation)`.
  - CL Rename §1.5 (lines 113-119): detailed `sb_unset_req_valid`, `sb_unset_phys_reg`, `sb_rename_query_valid`, etc.
- **HW adaptation assessment:** The O3_Control_Spec is a higher-level document; the CL Rename spec is the authoritative detailed interface. A mapping note improves cross-reference readability.
- **Recommendation:** **ACCEPT (optional mapping note).**
- **Proposed spec change:** In CL Rename §1.5, add a header note:
  ```
  > **Mapping to O3_Control_Spec:** The parent spec §5.1 refers to this interface
  > collectively as `rename_sb_req`. The detailed signals below (`sb_unset_req_valid`,
  > `sb_rename_query_*`, `sq_sb_set_req_*`) are the RTL-level decomposition.
  ```

### Issue 3.2-c: `bc_rename_serialize_stall` absent from O3_Control_Spec (MINOR — CROSS-BLOCK)

- **Review claim:** CL Rename §1.9 produces this optional signal, but O3_Control_Spec §5.3 backward-bus table does not list it.
- **Validity:** **Valid.** Evidence:
  - O3_Control_Spec §5.3 (lines 419-434): the backward-bus table does not list `bc_rename_serialize_stall`.
  - CONTEXT.md item 22: "`bc_rename_serialize_stall` not produced."
  - CONTEXT.md item 27: "`bc_rename_block`/`bc_rename_unblock`: Not injected into the exported bus by the bridge." — the bridge does not even inject the mandatory block/unblock signals, let alone the optional serialize-stall distinguisher.
- **HW adaptation assessment:** For an optional signal, the upper-level spec's omission is defensible (the upper-level spec lists only mandatory signals). But for completeness and to enable the implementation to be wired correctly when the signal is added, the upper-level spec should acknowledge it.
- **Recommendation:** **FLAG FOR MAIN-AGENT ARBITRATION (cross-spec, low priority).** Recommend O3_Control_Spec §5.3 add a one-line note acknowledging the optional `bc_rename_serialize_stall` distinguisher signal. This is a low-priority documentation gap; the more pressing issue is CONTEXT.md item 27 (the bridge does not inject `bc_rename_block`/`bc_rename_unblock` at all, which is a real implementation bug).
- **Proposed spec change:** See Cross-Block Conflicts §5.

### Issue 4-a: `queue.push_front()` on a "circular FIFO" is a software-ism (MINOR)

- **Review claim:** §2.1 types `insts[tid]` and `skidBuffer[tid]` as "circular FIFO," but the rename loop (§3.2 lines 297, 328) and SerializeStall resume (§3.6 step 5) use `push_front`. A circular FIFO supports `push_back`/`pop_front`; `push_front` requires deque semantics or a head-pointer manipulation. gem5 C++ uses `std::deque` (`rename.hh:85`).
- **Validity:** **Valid.** Evidence:
  - CL Rename §2.1 line 220: `insts[tid] | circular FIFO |`.
  - CL Rename §2.1 line 221: `skidBuffer[tid] | circular FIFO |`.
  - CL Rename §3.2 line 297: `queue.push_front(inst)`.
  - CL Rename §3.2 line 328: `queue.push_front(inst)`.
  - CL Rename §3.6 step 5 (line 393): "re-queue the instruction at the front of the rename input."
  - gem5 C++ `rename.hh:85`: `typedef std::deque<DynInstPtr> InstQueue;` — explicitly chosen for `push_front` support (the comment at line 81-84 says: "A deque is used to queue the instructions. Barrier insts must be added to the front of the queue, which is the only reason for using a deque instead of a queue.").
- **HW adaptation assessment:** A pure circular FIFO cannot support `push_front` in O(1). The HW implementation needs either: (a) a deque (doubly-linked list or two-stack structure), (b) a 1-entry head-bypass register in front of the FIFO (the head-bypass register holds the pushed-back instruction; the FIFO holds the rest), or (c) a circular buffer with a writable "head slot" (single-entry push-front supported via head-pointer decrement). Option (b) is the most HW-natural for the use case (push_front is rare — only on `canRename` failure, `rob_insert_ack` failure, and SerializeStall resume).
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §2.1, change the `insts[tid]` and `skidBuffer[tid]` Type cells from "circular FIFO" to "deque (or circular FIFO with 1-entry head-bypass register)" and add a note:
  ```
  > **`push_front` support:** The rename loop (§3.2) and SerializeStall resume
  > (§3.6) require `push_front` for the failing/resumed instruction. A pure
  > circular FIFO supports only `push_back`/`pop_front`. Implement as either:
  > (a) a deque (doubly-linked list or two-stack structure, matching gem5
  > `std::deque` at `rename.hh:85`); or (b) a circular FIFO with a 1-entry
  > head-bypass register that holds the pushed-back instruction (the FIFO holds
  > the rest). `push_front` is rare (only on `canRename` failure, `rob_insert_ack`
  > failure, and SerializeStall resume), so option (b) is the area-efficient
  > HW default.
  ```

### Issue 4-b: FIP clear-on-abort mechanism unspecified (MINOR)

- **Review claim:** Beyond the ownership issue in Issue 2-a, the spec does not define how the RenameMap's speculative bypass write buffer is cleared on abort.
- **Validity:** **Valid.** Evidence:
  - CL Rename §3.8 line 453: "clear any speculative rename-map write buffer" — but no mechanism specified.
  - CL RenameMap §3.3 (lines 138-151): "The buffer is cleared every cycle after the SRAM write takes effect" — implying the buffer self-flushes each cycle, so on abort the buffer would be empty by the next cycle. But this is implicit, not stated.
  - gem5 ref §3.7.5 (lines 2328-2346): the speculative write buffer approach is described in detail; on abort, "the speculative buffer is discarded (entries are invalidated without being written to the SRAM)."
- **HW adaptation assessment:** The CL RenameMap spec's per-cycle self-flush (line 148) makes the abort case trivial: by the next cycle, the buffer is empty regardless of abort. The CL Rename spec should state this explicitly rather than leave it implied.
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §3.8, replace "clear any speculative rename-map write buffer" with:
  ```
  clear any speculative rename-map write buffer (the RenameMap bypass write buffer
  self-flushes every cycle after the SRAM write takes effect — see RenameMap spec
  §3.3 — so on abort the buffer is empty by the next cycle without explicit action;
  if using the speculative write buffer approach of gem5 ref §3.7.5, explicitly
  invalidate the buffer entries on abort).
  ```

### Issue 4-c: FIP buffer sizing does not mention streaming-drain optimisation (MINOR)

- **Review claim:** §7 sets `FreeInProgressBufDepth = ROBSize × 2` (e.g., 512 entries). The gem5 ref §2.12 recommends a small FIFO with back-pressure (`2 × SquashWidth × MaxDestRegs`) as the area-efficient default, with the large buffer as the fallback.
- **Validity:** **Valid.** Evidence:
  - CL Rename §7 line 640: `FreeInProgressBufDepth | ROBSize × 2 | Per-thread FIP buffer depth`.
  - gem5 ref §2.12 (lines 1303-1338): recommends `FreeInProgressBufDepth = SquashCheckpointInterval × 2` when checkpoint-based recovery is enabled, with the streaming-drain-with-back-pressure approach (small FIFO + walk stall) as "the most area-efficient default."
  - CL FreeList §7 (line 317): `FreeInProgressBufDepth | Per-thread FIP buffer entries | ROBSize × MaxDestRegs (worst case)` — also the worst-case sizing, not the streaming-drain alternative.
- **HW adaptation assessment:** `ROBSize × 2` (e.g., 512 entries × 9 bits = 4.5 KB per thread) is a substantial SRAM. The streaming-drain alternative (`2 × SquashWidth × MaxDestRegs` = 32 entries × 9 bits = 288 bits) is ~150× smaller, with the trade-off of walk stalls when the FIFO is full (bounded by `FreeInProgressDrainWidth`). The CL spec's `ROBSize × 2` is the safe default; the streaming-drain alternative should be mentioned as an area optimisation.
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §7, change the `FreeInProgressBufDepth` row to:
  ```
  | `FreeInProgressBufDepth` | ROBSize × 2 (safe default) | Per-thread FIP buffer depth. **Area-optimised alternative:** `2 × SquashWidth × MaxDestRegs` with back-pressure via `cmt_fip_full` (Issue 1.2-a) — ~150× smaller SRAM, with walk stalls bounded by `FreeInProgressDrainWidth`. See gem5 ref §2.12 "Buffer depth alternatives". |
  ```

### Issue 4-d: `FreeInProgressDrainWidth` enforcement not stated (MINOR — CROSS-BLOCK)

- **Review claim:** §7 defines `FreeInProgressDrainWidth` (min drain slots/cycle), and CL Commit §3.10 mentions a `MaxDestRegs` minimum reservation, but neither spec states which block enforces the guarantee.
- **Validity:** **Valid.** Evidence:
  - CL Rename §7 line 641: `FreeInProgressDrainWidth | max(1, MaxWidth × MaxDestRegs / 4) | Min FIP drain slots per cycle`.
  - CL Commit §3.10 (line 364): "If `budget` would be zero, reserve at least `MaxDestRegs` slots for FIP drain to guarantee forward progress." — this is the Commit-side enforcement, but it does not reference `FreeInProgressDrainWidth`.
  - gem5 ref §2.12 (lines 1275-1287): "To bound the worst-case drain latency, a hardware implementation **must** reserve at least `FreeInProgressDrainWidth` FreeList free slots per cycle for `freeingInProgress` drain when the buffer is non-empty (see Section 6 for the parameter definition). This can be implemented as a dedicated drain port on the FreeList (separate from the commit-time free port) or as an arbitration policy that grants the drain at least `FreeInProgressDrainWidth` slots per cycle."
- **HW adaptation assessment:** The enforcer must be the block that arbitrates `cmt_fl_free_req_*` slots between commit-time frees and FIP drain — that is Commit (CL Commit §3.10). The CL Rename spec defines the parameter; the CL Commit spec should reference it. CONTEXT.md item 11: "FIP min reservation (Spec 3.10): No MaxDestRegs minimum reservation when budget is zero." — implementation gap; the spec designates Commit as the enforcer but the implementation does not enforce it.
- **Recommendation:** **FLAG FOR MAIN-AGENT ARBITRATION (cross-spec).** Recommend CL Commit §3.10 update its `MaxDestRegs` reservation to `max(MaxDestRegs, FreeInProgressDrainWidth)` and state explicitly that Commit is the enforcer (arbitration policy: commit-time frees priority, FIP drain fills remaining slots, minimum reservation when buffer non-empty). The Rename spec's §7 parameter definition should cross-reference Commit §3.10 as the enforcer.
- **Proposed spec change:** See Cross-Block Conflicts §6.

### Issue 4-e: Walk back-pressure vs ROB "must accept every beat" tension (MINOR — CROSS-BLOCK, FLAGGED FOR ARBITRATION)

- **Review claim:** ROB spec §1.4 line 50 states "Rename is stalled during recovery and **must accept every beat**." CL Rename §1.8 `cmt_fip_full` implies the walk can stall when the FIP buffer is full. Tension: if FIP is full, Rename cannot accept the beat.
- **Validity:** **Valid.** Evidence:
  - CL ROB §1.4 line 50: "Streaming multi-cycle response. Rename is stalled during recovery and must accept every beat."
  - CL Rename §1.8 line 171: `cmt_fip_full | 1 | FIP buffer full — stall walk`.
  - gem5 ref §2.12 (line 2097-2099, from earlier read): "If the FIP buffer is full (`cmt_fip_full` asserted), the ROB walk must stall until Commit drains entries."
  - gem5 ref §3.6 (line 2090): `cmt_fip_full | 1 | FIP buffer is full — back-pressure signal from Commit. When asserted, the ROB walk must stall until Commit drains entries.`
- **HW adaptation assessment:** The tension is real: if the FIP buffer fills mid-walk, the ROB cannot push more beats, but the ROB spec says Rename must accept every beat. The gem5 ref resolves this by having the ROB walk stall on `cmt_fip_full` (i.e., the ROB's "must accept every beat" is qualified by "unless `cmt_fip_full` is asserted"). The CL ROB spec's unqualified statement is incorrect for the streaming-drain configuration; it is correct only for the `FreeInProgressBufDepth = ROBSize × MaxDestRegs` configuration (no back-pressure, never fills).
- **Recommendation:** **FLAG FOR MAIN-AGENT ARBITRATION.** Two consistent options:
  - **Option A (recommend):** Qualify the CL ROB §1.4 statement to "Rename is stalled during recovery and must accept every beat, **unless `cmt_fip_full` is asserted** (in which case the walk stalls until Commit drains entries)." This requires `cmt_fip_full` to be defined (Issue 1.2-a) and routed to the ROB walk controller (or to Rename, which then back-pressures the ROB).
  - **Option B:** Move the back-pressure into the ROB walk controller itself (the ROB monitors `cmt_fip_full` and stalls its own walk). This requires `cmt_fip_full` to be visible to the ROB, which breaks the current interface where the ROB walk is initiated by Rename and the ROB only streams beats.
  - Option A is simpler and matches the gem5 ref.
- **Proposed spec change:** See Cross-Block Conflicts §7.

### Issue 5-a: `rmap_can_rename_result` description could cross-reference the loop (MINOR)

- **Review claim:** §1.3 line 78 describes `rmap_can_rename_result` as "for the first instruction," but a reader of §3.2's per-instruction `canRename(inst)` call will be confused.
- **Validity:** **Valid — duplicate of Issue 1.1-c.** See Issue 1.1-c for the proposed spec change.

### Issue 5-b: §3.5 WAW references `isAlwaysReady()` without definition (MINOR)

- **Review claim:** §3.5 uses `isAlwaysReady()` (load-bearing for distinguishing serializing from non-serializing fixed-mapping misc regs) but only defines it in the Scoreboard spec.
- **Validity:** **Valid.** Evidence:
  - CL Rename §3.5 line 379: `if !phys.isAlwaysReady() and !scoreboard.isReady(phys):` — no definition.
  - CL Scoreboard spec §2.3 (line 81): `### 2.3 isAlwaysReady LUT (internal, static)`.
  - gem5 ref §2.9 (line 746): "see Scoreboard block spec Section 2.3 for the `isAlwaysReady()` definition."
  - gem5 C++ `rename.cc:1196`: `!phys_reg->isAlwaysReady() && !scoreboard->getReg(phys_reg)` — confirms the term is load-bearing.
  - CONTEXT.md item 13: "WAW hazard detection for fixed-mapping registers (Rename_Block_Spec 3.5): `handleMiscRegWaW` is not implemented. Misc register WAW hazards are not detected, and WAW-induced SerializeBefore is never triggered." — implementation gap; the spec correctly describes the intended behavior.
- **HW adaptation assessment:** A one-line cross-reference improves traceability. The term is correctly scoped to the Scoreboard spec (it is a property of the physical register's class, exposed via the Scoreboard's per-class LUT).
- **Recommendation:** **ACCEPT.**
- **Proposed spec change:** In §3.5, after the pseudocode block (line 383), add:
  ```
  > **`isAlwaysReady()` definition:** See Scoreboard spec §2.3. A physical
  > register is "always ready" if its class is a serializing fixed-mapping class
  > (e.g., most misc registers on x86/RISC-V) — the Scoreboard short-circuits all
  > reads/writes on these registers. Non-serializing fixed-mapping misc regs (e.g.,
  > ARM `ID_PFR0_EL1`) have `isAlwaysReady() == false` and require WAW detection
  > via this function. (Implementation gap: see CONTEXT.md item 13 —
  > `handleMiscRegWaW` not implemented in the CL model.)
  ```

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1: `cmt_fip_full` definition missing from CL Commit and O3_Control_Spec
- **Rename view:** CL Rename §1.8 line 171 consumes `cmt_fip_full` for walk back-pressure during FIP population.
- **Commit view:** CL Commit §1.5 (lines 84-87) defines only `cmt_fip_write_valid`, `cmt_fip_write_phys_reg`, `cmt_fip_write_thread` — no `cmt_fip_full` output.
- **O3_Control_Spec view:** §3.4 describes the FIP populate/drain ownership model but does not list `cmt_fip_full` in the inter-block signal inventory.
- **gem5 reference view:** §3.6 (line 2090) defines `cmt_fip_full` as a back-pressure signal; §2.12 (lines 1292-1300) recommends the streaming-drain-with-back-pressure approach as the area-efficient default.
- **HW-friendliness analysis:**
  - **Option A (add `cmt_fip_full` to Commit §1.5 + O3_Control_Spec):** Enables the streaming-drain FIP buffer (`2 × SquashWidth × MaxDestRegs`, ~288 bits) with walk stalls bounded by `FreeInProgressDrainWidth`. Smaller SRAM, slightly more walk-control logic. Matches gem5 ref. Cost: one combinational signal from Commit to Rename.
  - **Option B (drop `cmt_fip_full` from Rename §1.8; mandate `FreeInProgressBufDepth = ROBSize × MaxDestRegs`):** Larger SRAM (~4.5 KB per thread), simpler walk control (never stalls). Acceptable if the design team prioritises walk-control simplicity over SRAM area.
  - **Option A is more HW-friendly** (smaller SRAM, matches gem5 ref, matches FreeList spec §7's stated recommendation, matches the streaming-drain optimisation in §7 of this spec). Option B is acceptable as a fallback if the design team explicitly chooses the larger SRAM for control simplicity.
- **Recommendation:** **Adopt Option A.** Add `cmt_fip_full` to:
  1. CL Commit §1.5 (output to Rename): `| cmt_fip_full | 1 | Commit → Rename | FIP buffer is full — walk must stall until Commit drains entries |`.
  2. O3_Control_Spec §5.3 backward-bus / inter-block signal inventory: add a row noting `cmt_fip_full` is a Commit → Rename point-to-point signal (not on the shared backward bus, since it is specific to the FIP interface).
  3. CL Rename §1.8: keep as-is (already correct).
  4. CL FreeList §8 (correctness constraint): update to reference the streaming-drain alternative as the recommended default.
- **Owner:** Main-agent arbitration (edits span Commit spec + O3_Control_Spec + FreeList spec).

### Conflict 2: `rmap_bypass_stall` defined in RenameMap but missing from Rename
- **RenameMap view:** CL RenameMap §2.1 line 78 defines `rmap_bypass_stall` (RenameMap → Rename, combinational): "Asserted when the bypass write buffer cannot accept all pending writes; Rename holds the current rename bundle for one cycle."
- **Rename view:** CL Rename §1.3 (lines 69-93) does not list `rmap_bypass_stall` in its consumed signals. §3.2 rename loop has no test for it.
- **gem5 reference view:** §2.10 (lines 796-815) describes the bypass write buffer; the buffer is sized for `MaxWidth × MaxDestRegs` entries (one cycle's worth), so the stall never fires if sizing matches. The signal is a defensive back-pressure for the case where the buffer is sized smaller (area optimisation).
- **HW-friendliness analysis:**
  - **Option A (add `rmap_bypass_stall` to Rename §1.3 + test in §3.2):** One signal, one test in the rename loop. Handles the area-optimised case where the bypass buffer is smaller than `MaxWidth × MaxDestRegs`. Cost: minimal.
  - **Option B (architectural guarantee: buffer sized to `MaxWidth × MaxDestRegs`, signal always deasserted):** No signal needed; document in §1.3 that the RenameMap bypass buffer is architecturally sized to the rename width so `rmap_bypass_stall` never fires. Cost: larger bypass buffer (but it is already required for intra-bundle dependency handling, so no incremental cost).
  - **Option A is more defensive** and matches the RenameMap spec's existing definition. Option B is simpler but locks in a sizing constraint.
- **Recommendation:** **Adopt Option A** (add the signal and the loop test). The signal already exists in the RenameMap spec; not consuming it in Rename is an inconsistency. The loop test is: "If `rmap_bypass_stall` is asserted, hold the current rename bundle for one cycle (do not advance `toIEWIndex`, do not pop the queue, set `blockThisCycle`, break)."
- **Owner:** Main-agent arbitration (Rename spec edit; RenameMap spec already correct).

### Conflict 3: `rmap_set_thread` defined in Rename but missing from RenameMap
- **Rename view:** CL Rename §1.3 line 82 defines `rmap_set_thread` (Rename → RenameMap, for squash `setEntry`).
- **RenameMap view:** CL RenameMap §2.1 (lines 56-64) request table lists `rmap_set_req_valid`, `rmap_set_arch_reg`, `rmap_set_phys_reg` — no `rmap_set_thread`.
- **gem5 reference view:** §3.3.1 (line 1874) defines `rmap_set_thread`: "Thread ID for the set operation (selects which per-thread rename map to update during squash recovery)."
- **HW-friendliness analysis:**
  - **Option A (add `rmap_set_thread` to RenameMap §2.1):** One signal, matches gem5 ref, consistent with CL Rename's existing definition. Required if the RenameMap is a shared resource (single module, multiple per-thread maps) — which is what CL RenameMap §1 (line 12) states.
  - **Option B (drop `rmap_set_thread` from Rename §1.3; document per-thread instantiation):** Contradicts CL RenameMap §1's "shared resource" characterisation. Would require updating the RenameMap spec's overview to "per-thread instantiated."
  - **Option A is more consistent** with the existing CL design (shared RenameMap) and the gem5 ref. Cost: one signal.
- **Recommendation:** **Adopt Option A.** Add `rmap_set_thread` to CL RenameMap §2.1's request table:
  ```
  | `rmap_set_thread` | `ThreadIdWidth` | Rename → RenameMap | Combinational | Thread ID for the set operation (selects which per-thread speculative map to update during squash recovery). Required because the RenameMap is a shared resource (§1) with per-thread speculative maps. |
  ```
- **Owner:** Main-agent arbitration (RenameMap spec edit; Rename spec already correct).

### Conflict 4: FIP clear-on-abort ownership (Rename cannot clear Commit's FIP)
- **Rename view:** CL Rename §3.8 line 453 says Rename "clears `freeingInProgress` entries accumulated for this thread" on a superseding squash during the walk.
- **Commit view:** CL Commit §2.3 (lines 188-199) owns the `fip_fifo[tid]`; Rename only populates via `cmt_fip_write_*`.
- **gem5 reference view:** §3.7.5 (lines 2380-2396) mandates "clear" (reset to empty before new walk), but does not specify who clears (in gem5, Rename owns both populate and drain, so Rename clears; in the CL design, Commit owns the FIP).
- **FreeList view:** §8 (line 329) implies the FIP buffer must be empty before a new walk begins (overflow prevention invariant).
- **HW-friendliness analysis:**
  - **Option A (add `cmt_fip_clear` request signal from Rename to Commit):** Rename asserts `cmt_fip_clear[tid]` for one cycle when a superseding squash arrives during a walk. Commit clears `fip_fifo[tid]` on the next cycle. Cost: one signal, one Commit-side clear operation. More general (Rename can request clear for any reason).
  - **Option B (Commit autonomously clears on superseding squash):** Commit detects the superseding squash via its own `commitStatus[tid]` transition (ROBSquashing → ROBSquashing with new seqnum) and clears `fip_fifo[tid]` autonomously. No new signal needed. Cost: Commit must check its own state transition. Simpler, matches the gem5 ref's "drain on squash complete" model adapted to the superseding case.
  - **Option B is simpler** (no new signal) and is the recommended default. Option A is more general but is more than the current design needs.
- **Recommendation:** **Adopt Option B.** Specify in CL Commit §3.10 (or a new subsection) that Commit clears `fip_fifo[tid]` whenever it initiates a superseding squash (i.e., when `commitStatus[tid] == ROBSquashing` and a new `bc_rename_squash[tid]` is asserted with a new seqnum). Update CL Rename §3.8 line 453 to remove "clear `freeingInProgress` entries accumulated for this thread" and replace with: "Commit autonomously clears the FIP buffer for this thread on the superseding squash (see Commit spec §3.10); Rename does not clear the FIP buffer (it is Commit-owned)."
- **Owner:** Main-agent arbitration (Rename spec edit + Commit spec edit).

### Conflict 5: `bc_rename_serialize_stall` absent from O3_Control_Spec
- **Rename view:** CL Rename §1.9 line 203 produces `bc_rename_serialize_stall` (optional).
- **O3_Control_Spec view:** §5.3 backward-bus table does not list `bc_rename_serialize_stall`.
- **CONTEXT.md view:** Item 22 confirms the signal is not produced by the implementation; item 27 confirms the bridge does not even inject `bc_rename_block`/`bc_rename_unblock`.
- **HW-friendliness analysis:** For an optional signal, the upper-level spec's omission is defensible. The more pressing issue is CONTEXT.md item 27 (the bridge does not inject `bc_rename_block`/`bc_rename_unblock` — a real implementation bug for the mandatory signals).
- **Recommendation:** **Low priority.** Add a one-line note to O3_Control_Spec §5.3 acknowledging the optional `bc_rename_serialize_stall` distinguisher signal. The higher-priority fix is CONTEXT.md item 27 (bridge injection of the mandatory block/unblock signals), which is an implementation bug, not a spec gap.
- **Owner:** Main-agent arbitration (O3_Control_Spec edit; implementation fix for CONTEXT.md item 27 is a separate task).

### Conflict 6: `FreeInProgressDrainWidth` enforcer not stated
- **Rename view:** CL Rename §7 line 641 defines `FreeInProgressDrainWidth` (min drain slots/cycle).
- **Commit view:** CL Commit §3.10 (line 364) reserves `MaxDestRegs` slots for FIP drain, not `FreeInProgressDrainWidth`.
- **gem5 reference view:** §2.12 (lines 1275-1287) mandates the minimum drain bandwidth as a correctness requirement for bounded drain latency.
- **CONTEXT.md view:** Item 11 confirms the FIP min reservation is not implemented.
- **HW-friendliness analysis:** The enforcer must be the block that arbitrates `cmt_fl_free_req_*` slots — that is Commit. The parameter is defined in Rename §7 (consumer perspective); Commit §3.10 is the enforcer (producer perspective). The two should be aligned.
- **Recommendation:** **Adopt:** (a) CL Commit §3.10 updates its reservation to `max(MaxDestRegs, FreeInProgressDrainWidth)` and states explicitly that Commit is the enforcer (arbitration policy: commit-time frees priority, FIP drain fills remaining slots, minimum reservation when buffer non-empty). (b) CL Rename §7 `FreeInProgressDrainWidth` row adds a cross-reference: "Enforced by Commit (Commit spec §3.10); see FreeList spec §8 constraint 7."
- **Owner:** Main-agent arbitration (Commit spec edit + Rename spec cross-reference; implementation fix for CONTEXT.md item 11 is a separate task).

### Conflict 7: Walk back-pressure vs ROB "must accept every beat"
- **ROB view:** CL ROB §1.4 line 50: "Rename is stalled during recovery and **must accept every beat**."
- **Rename view:** CL Rename §1.8 line 171: `cmt_fip_full` stalls the walk.
- **gem5 reference view:** §3.6 (line 2090): the ROB walk stalls on `cmt_fip_full`.
- **HW-friendliness analysis:**
  - **Option A (qualify ROB §1.4 statement):** "Rename is stalled during recovery and must accept every beat, **unless `cmt_fip_full` is asserted** (in which case the walk stalls until Commit drains entries)." Requires `cmt_fip_full` (Conflict 1) and routing to the walk controller.
  - **Option B (move back-pressure into ROB walk controller):** The ROB monitors `cmt_fip_full` and stalls its own walk. Requires `cmt_fip_full` to be visible to the ROB, breaking the current interface where the ROB walk is initiated by Rename and the ROB only streams beats.
  - **Option A is simpler** and matches the gem5 ref.
- **Recommendation:** **Adopt Option A** (contingent on Conflict 1 resolution). Qualify CL ROB §1.4 line 50 to add "unless `cmt_fip_full` is asserted." If Conflict 1 resolves to Option B (no `cmt_fip_full`), then this conflict is moot — the ROB's "must accept every beat" is unconditionally correct because the FIP buffer never fills.
- **Owner:** Main-agent arbitration (ROB spec edit; contingent on Conflict 1 resolution).

### Conflict 8: `rob_is_full` / `rob_is_empty` width mismatch
- **Rename view:** CL Rename §1.6 lines 139-140: `rob_is_full | 1` and `rob_is_empty | 1` (scalar).
- **ROB view:** CL ROB §1.2 lines 35-36: `rob_is_full[MaxThreads]` and `rob_is_empty[MaxThreads]` (per-thread). CL ROB §3.8 (line 382): "the scalar `rob_free_entries` returned to Rename is `rob_free_entries[rob_insert_thread]`" — the ROB already selects the per-thread bit for the consumer.
- **gem5 reference view:** §3.4 (not directly read, but consistent with the ROB spec's per-thread model).
- **HW-friendliness analysis:** The ROB spec already documents that the scalar returned to Rename is `rob_is_full[rob_insert_thread]` / `rob_is_empty[rob_insert_thread]` (the per-thread bit selected by the insert thread). The CL Rename §1.6 scalar width is correct for the consumer's view (Rename sees only its insert thread's bit). The mismatch is a documentation gap — the CL Rename §1.6 does not state that the scalar is the per-thread bit selected by `rob_insert_thread`.
- **Recommendation:** **Adopt (documentation fix).** In CL Rename §1.6, clarify the scalar width:
  ```
  | `rob_is_full` | 1 | ROB full (per-thread bit selected by `rob_insert_thread`; see ROB spec §1.2/§3.8) |
  | `rob_is_empty` | 1 | ROB empty (structural; per-thread bit selected by `rob_insert_thread`; see ROB spec §1.2/§3.8) |
  ```
- **Owner:** Main-agent arbitration (Rename spec edit; no ROB spec change needed — already correct).

---

## Action Items Summary

| # | Action | Severity | Verdict | Owner |
|---|--------|----------|---------|-------|
| 1 | Add `cmt_fip_full` to CL Commit §1.5 + O3_Control_Spec (or drop from Rename §1.8 with mandated large FIP buffer) | MAJOR | ACCEPT — FLAG FOR ARBITRATION (Conflict 1) | Main-agent |
| 2 | Add `rmap_bypass_stall` to CL Rename §1.3 consumed signals + loop test in §3.2 | MAJOR | ACCEPT — FLAG FOR ARBITRATION (Conflict 2) | Main-agent |
| 3 | Fix §3.8 squash-abort: remove "clear `freeingInProgress`" (Commit-owned); specify Commit autonomous clear on superseding squash | MAJOR | ACCEPT — FLAG FOR ARBITRATION (Conflict 4) | Main-agent |
| 4 | Add `loadsInProgress`/`storesInProgress`/`freeEntries`/`emptyROB` to §2.1 (optional/conditional); add corresponding reset values to §6.4 | MAJOR + MINOR | ACCEPT (Issues 1.1-a, 1.1-d, 1.3-a, 1.3-b) | Rename |
| 5 | State in §3.8 that `bc_rename_rob_squashing[tid]` drives the FSM transition (gating is via the `Squashing` state, not a direct loop test) | MINOR | ACCEPT WITH FIX (Issue 1.1-b) — fix is documentation, not new gating logic | Rename |
| 6 | Clarify per-instruction `canRename()` mechanism in §1.3 / §3.2 (rides on RenameMap bypass write buffer) | MINOR | ACCEPT (Issue 1.1-c) | Rename |
| 7 | Add `CombinationalOccupancyReadback` boolean parameter to §7 | MINOR | ACCEPT (Issue 3.1-a) | Rename |
| 8 | Reconcile ROB "must accept every beat" with `cmt_fip_full` walk back-pressure (qualify ROB §1.4 or move back-pressure into ROB walk controller) | MINOR | ACCEPT — FLAG FOR ARBITRATION (Conflict 7, contingent on Conflict 1) | Main-agent |
| 9 | Add `rmap_set_thread` to RenameMap §2.1 request table (or document per-thread instantiation) | MINOR | ACCEPT — FLAG FOR ARBITRATION (Conflict 3) | Main-agent |
| 10 | Add optional `fl_ckpt_*` checkpoint signals to §1.4 (or explicitly scope §1.4 to allocation interface and forward-reference §3.9) | MINOR | ACCEPT (Issue 1.2-e) | Rename |
| 11 | Restate walk direction (tail → squash point) in §3.8 pseudocode; add partial-rename/partial-insert no-rollback note to §3.2 | MINOR | ACCEPT (Issues 2-b, 2-c) | Rename |
| 12 | Reconcile FSM table (§6.3) SerializeStall exit condition with §3.6 (include `instsInProgress==0` non-bypass clause) | MINOR | ACCEPT (Issue 2-e) | Rename |
| 13 | Mention streaming-drain-with-back-pressure FIP sizing alternative in §7; state which block enforces `FreeInProgressDrainWidth` | MINOR | ACCEPT — FLAG FOR ARBITRATION (Conflicts 1, 6) | Main-agent |
| 14 | Type `insts`/`skidBuffer` as deque (or describe head-insert mechanism) to remove `push_front`-on-FIFO software-ism | MINOR | ACCEPT (Issue 4-a) | Rename |
| 15 | Add `freeingInProgress[tid]` / `serializeOnNextInst[tid]` documentation rows to §2.1 (intentionally omitted / eliminated, for traceability) | MINOR | ACCEPT (Issue 1.3-a) | Rename |
| 16 | Add `isAlwaysReady()` cross-reference to §3.5 (Scoreboard spec §2.3) | MINOR | ACCEPT (Issue 5-b) | Rename |
| 17 | Add drain handling subsection (§3.11) with cross-reference to Commit §3.12 | MINOR | ACCEPT (Issue 1.1-e) | Rename |
| 18 | Add interrupt handling note (out of scope, owned by Commit) | MINOR | ACCEPT (Issue 1.1-f) | Rename |
| 19 | Add checkpoint save trigger list to §3.9 | MINOR | ACCEPT (Issue 1.1-g) | Rename |
| 20 | Add `rmap_free_entries` optional reference to §1.3 | MINOR | ACCEPT (Issue 1.2-c) | Rename |
| 21 | Add `rob_insert_ack` partial-bundle comment to §3.2 (Dynamic SMT contention) | MINOR | ACCEPT (Issue 2-d) | Rename |
| 22 | Add Scoreboard signal mapping note to §1.5 (cross-reference O3_Control_Spec §5.1) | MINOR | ACCEPT (Issue 3.2-b) | Rename |
| 23 | Add FIP clear-on-abort RenameMap bypass self-flush note to §3.8 | MINOR | ACCEPT (Issue 4-b) | Rename |
| 24 | Clarify `rob_is_full`/`rob_is_empty` scalar is per-thread bit selected by `rob_insert_thread` in §1.6 | MINOR | ACCEPT — FLAG FOR ARBITRATION (Conflict 8) | Main-agent |
| 25 | Checkpoint naming divergence (`rmap_checkpoint_*` vs `rmap_ckpt_*`) | MINOR | NO ACTION REQUIRED (Issue 1.2-f) | — |
| 26 | `bc_rename_serialize_stall` absent from O3_Control_Spec | MINOR | ACCEPT — FLAG FOR ARBITRATION (Conflict 5, low priority) | Main-agent |

**Aggregate:** Of 26 action items, 14 are cleanly resolvable within the Rename spec (ACCEPT), 8 require main-agent arbitration because they span multiple specs (FLAG FOR ARBITRATION — Conflicts 1, 2, 3, 4, 5, 6, 7, 8), 1 is contingent on Conflict 1 resolution (Action 8), 1 requires no action (Action 25), and 2 are ACCEPT WITH FIX where the review's specific proposal is partially corrected (Actions 5, 14). The four MAJOR issues are all real and worth fixing before RTL/CL implementation: three are cross-block signal-definition mismatches (`cmt_fip_full`, `rmap_bypass_stall`, `rmap_set_thread`) and one is the FIP-clear ownership violation. The LSQ shadow counters and cached free-entry state (Issue 4) are functionally required for the non-bypass path and should be added to §2.1/§6.4. No findings are rejected; no review claims are wrong (two are partially corrected for technical accuracy: the `bc_rename_rob_squashing` gating is via FSM state, not a direct loop test, and the `rmap_free_entries` omission is a defensible simplification).
