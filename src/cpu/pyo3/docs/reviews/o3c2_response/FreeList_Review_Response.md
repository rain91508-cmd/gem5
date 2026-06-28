# FreeList CL Block Spec — Round 2 Review Response

**Review under response:** `/home/cp/gem5/src/cpu/pyo3/docs/reviews/o3c_2/FreeList_Review.md`
**Spec under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/FreeList_Block_Spec.md`
**Validator:** independent sub-agent (validated against gem5 C++, gem5 reference spec, sibling CL specs, ADRs 0001–0004, CONTEXT.md, round-1 resolutions)

---

## 1. Executive Summary

**Overall verdict: ACCEPT WITH MODIFICATIONS.** Of the 14 issues raised (C1, C2, M1–M8, m1–m6), 11 are valid as stated, 2 are partially valid (the spec defect is real but the proposed remedy over-reaches), and 1 is conditional on a user architectural decision. No issue was found fully invalid, but several review claims overstate the problem or mis-cite the established record.

**Two genuine bugs that must be fixed before implementation:**
- **C1 (count double-write)** is a real RTL correctness bug in §4.1/§4.2 pseudocode. Confirmed by reading both pseudocode blocks: they independently read the registered `count[c]` and each issue a separate write, so under registered-update semantics the second write clobbers the first and the net `+pushes − pops` term is never realised. **ACCEPT.**
- **C2 (FIP depth contradiction)** is a real internal inconsistency: §7/§8.7 specify `2 × SquashWidth × MaxDestRegs` (ADR 0002 backpressure model) while §6.4 bounds the buffer at `ROBSize × MaxDestRegs` (no-backpressure worst case). **ACCEPT WITH MODIFICATION** — the resolution is to reconcile §6.4 with ADR 0002 and complete the backpressure spec, **not** to abandon ADR 0002.

**The pivotal cross-block conflict — "checkpoints MANDATORY for CL":**
The review's central thesis is that checkpoints are now mandatory (not deferred to RTL) and that CL squash recovery is "checkpoint restore + forward replay" with FIP free collection bypassed on the checkpoint path. This thesis **directly contradicts** the round-1 record:
- `CONTEXT.md` Known Gap #17: *"CL model does not initiate checkpoints … Deferred to RTL."*
- `CONTEXT.md` "O3C Review Resolutions" → Checkpoint save trigger conditions: *"Deferred to RTL — CL model does not initiate checkpoints (Known Gap #17). Spec to note checkpoint as a deferred RTL feature."*
- `Rename_Block_Spec.md` §3.9 is titled *"Checkpoint Save / Restore (Optional, deferred to RTL)"* and describes the active recovery path as the ROB-walk gap walk.
- `O3_Control_Spec.md` §3.4 (Squash and Speculative Restore Workflow) describes the active recovery as Stage 1 backward undo (`renameMap->setEntry(archReg, prevPhysReg)` + `freeingInProgress.push(newPhysReg)`) — **not** forward replay.
- `O3_Control_Spec.md` §2.3 describes checkpoint maps as a *"hardware optimization; gem5 uses historyBuffer instead."*

Making checkpoints mandatory is therefore a **new architectural proposal**, not a validation of an existing decision. It would require (a) implementing checkpoint initiation in the CL model (branch/interval detection, currently absent), (b) specifying a forward-replay mechanism that no CL spec currently describes beyond a one-line mention in Rename §3.9, and (c) rewriting O3_Control §3.4. **Recommendation: keep the round-1 position (checkpoints optional / deferred to RTL), but accept the documentation improvements that clarify checkpoint-path behaviour as conditional/optional.** The user must decide (see §5, Decision D1).

**FIP-bypass-on-checkpoint semantics:** Logically sound **under the forward-replay model**. If checkpoint restore retreats `head` to `ckpt_head`, every register allocated after the checkpoint (including all squashed instructions' `newPhysReg`) is already back in the free pool, so pushing those `newPhysReg` to FIP would double-free. The review's model is in fact *cleaner* than gem5 reference §2.11.4, which claims checkpoint restore and FIP drain are "complementary" while also stating head retreats to `ckpt_head` — an internal tension in the gem5 text that the review's framing resolves. **This semantics is correct and should be documented as the behaviour when checkpoints are used**, regardless of whether checkpoints are mandatory.

**Hardware-friendliness of the review's reframings:** The "snapshot restore for forward replay" framing (M8) is more hardware-friendly than backward undo *if* checkpoints are the primary path — the FreeList only snapshots/restores 3 pointers per class and needs no per-instruction undo records. But this advantage is realised only by paying the cost of mandatory checkpoint initiation and replay machinery. Under the current optional-checkpoint model, the ROB-walk backward-undo path is the active one and is already specified across O3_Control/Rename/Commit.

---

## 2. Issue-by-Issue Analysis

### C1 — Count register double-write on same-cycle alloc + free
**Validity: VALID. Recommendation: ACCEPT.**

**Evidence.** §4.1 (lines 150–153) commits `count[c] = pops_remaining[c]` (i.e. `prev_count − pops`). §4.2 (lines 166–180) reads `next_count[c] = count[c]`, computes `next_count[c] += 1` per push, then commits `count[c] = next_count[c]` (i.e. `prev_count + pushes`). Per §3.1, `count[c]` is a registered `Counter`. Under registered (non-blocking) update semantics both reads observe the *old* `count[c]` and both writes target the same register at the same clock edge; the last writer wins, yielding either `prev_count + pushes` or `prev_count − pops`, never `prev_count + pushes − pops`. The bug is independent of whether §4.1/§4.2 are interpreted as one combined block or two separate update blocks — the pseudocode structure itself invites the race because the two "Commit updated pointers" loops are textually separate and each writes `count[c]`.

**C++ cross-check.** gem5 C++ does not exhibit this because `SimpleFreeList` (`free_list.hh:71–108`) wraps `std::queue<PhysRegIdPtr>` (`free_list.hh:76`); `numFreeRegs()` returns `freeRegs.size()` (`free_list.hh:104`), which is maintained atomically by `push()`/`pop()`. There is no separate `count` register to double-write. The bug is introduced by the CL spec's decomposition into a registered `count[c]` plus two combinational update paths.

**Spec edit required.** Restructure §4.1 and §4.2 so that per-class `num_pops[c]` and `num_pushes[c]` are accumulated first, then a single "Commit updated state" loop writes `head`, `tail`, and `count = prev_count + num_pushes − num_pops` atomically. (See §6 inventory.)

---

### C2 — FIP buffer depth contradiction (re-scoped to no-checkpoint fallback path)
**Validity: VALID (the contradiction is real). Recommendation: ACCEPT WITH MODIFICATION — keep ADR 0002, complete the backpressure spec, reconcile §6.4.**

**Evidence of contradiction.**
- §7 (line 347): `FreeInProgressBufDepth = 2 × SquashWidth × MaxDestRegs` ("streaming-drain with back-pressure per ADR 0002").
- §8 constraint 7 (line 359): "must be at least `2 × SquashWidth × MaxDestRegs` … (streaming-drain with back-pressure per ADR 0002), **or** the implementation must throttle the ROB squash walk to prevent overflow."
- §6.4 (line 325): "bounding `FreeInProgressBufDepth` at `ROBSize × MaxDestRegs` (only one squash per thread in flight)."

§6.4 states the *no-backpressure* worst case (one squash in flight ⇒ buffer must absorb a full-ROB walk ≈ `ROBSize × MaxDestRegs` ≈ 1024 entries). §7/§8.7 state the *with-backpressure* design point (≈64 entries). These are two different design points; §6.4 fails to acknowledge the backpressure alternative that ADR 0002 already selected.

**Where the review over-reaches.** The review claims the backpressure mechanism is "not specified" and "streaming-drain" is "misleading." This is partially incorrect:
- `cmt_fip_full` (Commit → Rename) IS defined: `Commit_Block_Spec.md` §1.5 (line 93) and §2.3 line 217 ("Overflow handling: `cmt_fip_full` back-pressures the ROB walk").
- The stall behaviour IS specified: ADR 0002 "Negative Consequences" — "ROB walk FSM must support stall (hold `walk_ptr` and `rob_squash_walk_valid[]` stable across the stall cycle)."
- `Rename_Block_Spec.md` §1.8 consumes `cmt_fip_full`.
What is genuinely missing is (a) the explicit near-full threshold formula, (b) a one-paragraph sufficiency proof that `2 × SquashWidth × MaxDestRegs` cannot overflow under the stall protocol, and (c) reconciliation of §6.4 with ADR 0002.

**Sufficiency argument the spec should add.** With `cmt_fip_full` asserted when `entries ≥ depth − SquashWidth × MaxDestRegs` (one-beat headroom), the walk stalls before the next beat can overflow. Drain bandwidth is `N_free − commit_frees ≥ 0` per cycle; the buffer therefore never exceeds `depth = 2 × SquashWidth × MaxDestRegs`. The walk resumes when `entries < threshold`. Forward progress is guaranteed because commit frees are bounded (`commitWidth × MaxDestRegs`/cycle), so drain slots become available and the buffer drains below the threshold.

**Re-scoping under the checkpoint decision.** If checkpoints remain optional (round-1 position), FIP is the *primary* recovery path and ADR 0002 sizing applies to the primary path — no re-scoping needed, only the §6.4 reconciliation. If checkpoints become mandatory (review's position), FIP is fallback-only and ADR 0002 sizing applies to the fallback path; the spec must additionally state the FIP-bypass-on-checkpoint semantics. Either way, the §6.4 reconciliation and the backpressure completion are required; the re-scoping is conditional on D1.

---

### M1 — Checkpoint restore availability timing (N+1 vs N+2)
**Validity: PARTIALLY VALID. Recommendation: ACCEPT WITH MODIFICATION — keep N+1 (per ADR 0003), add a qualification note.**

**Evidence.** §4.4 (line 215) and §5.3b (line 262) state restored registers are available at N+1. The review re-raises the SRAM registered-output latency argument (N+2).

**Reconciliation with the established record.** This issue was already resolved in round 1:
- `CONTEXT.md` Known Gap #21: *"Checkpoint timing: Spec says registers available at N+2. Implementation makes them available at N+1. [RESOLVED 2026-06-25]: Spec aligned to N+1."*
- ADR 0003 Decision: *"Restore timing aligned to N+1 (1-cycle registered restore) — symmetric with the registered save decision. Resolves CONTEXT.md item 21."*

The CL FreeList uses the **Pure Passive Pattern** (`CONTEXT.md` "State Update Patterns": *"Pure Passive Pattern (used by FreeListCL, RenameMapCL): Only CalleeIfcCL methods + `@update_ff`. These are passive storage components that respond combinationally to requests."*). Under this pattern, `head`/`tail`/`count` are registers updated at the clock edge, and the FIFO storage read `freeLists[c][head[c]]` is combinational in the CL model — so N+1 is correct for the CL model and matches the implementation. This is directly analogous to ADR 0004 (ROB WB→commit 1-cycle, Pure Pending-Process Pattern), which rejected the two-phase SRAM model in favour of the CL convention.

**Where the review is right.** For an RTL target with registered-output SRAM (block RAM), the read of `freeLists[c][head[c]]` after the pointer restore would incur one extra cycle → N+2. The spec should *qualify* N+1 as assuming combinational (register-file / distributed-RAM) FIFO read, and note that registered-output SRAM adds one cycle. This is a documentation improvement, not a reversal of ADR 0003. The review's claim that N+1 is "incorrect" is too strong given the established CL convention.

**Spec edit required.** Add a note to §4.4/§5.3b: "N+1 availability assumes the per-class FIFO storage has combinational read (Pure Passive Pattern, matching the CL model and ADR 0003). RTL implementations using registered-output SRAM incur one additional read cycle (N+2); the Restore→forward-replay handoff must then be delayed by one cycle."

---

### M2 — Missing Rename stall during checkpoint restore (elevated)
**Validity: VALID. Recommendation: ACCEPT.**

**Evidence.** §2.4 (line 92) mandates the stall for *save* ("Rename is stalled during the save cycle") but says nothing about *restore*. gem5 reference §2.11.2 explicitly requires it: *"Rename must be stalled during checkpoint restore to prevent inconsistent FIFO state … The `fl_ckpt_restore_done` signal informs Rename when it is safe to resume."* `Rename_Block_Spec.md` §3.9 (line 488) already implies the stall: *"stall until `rmap_ckpt_restore_done` / `fl_ckpt_restore_done`."* The FreeList spec should state it for completeness and to match gem5.

**Note on "elevated" framing.** The review elevates severity on the premise that checkpoints are mandatory. Under the round-1 position (checkpoints optional/deferred), the restore path is rare and the elevation is not warranted. The fix is still required regardless of severity, because the spec is silent where gem5 is explicit.

**Spec edit required.** Add to §2.4 and §4.4: "Rename is stalled from `fl_ckpt_restore_valid` assertion through `fl_ckpt_restore_done` (and, for registered-output-SRAM RTL, through the N+2 data-availability cycle per M1), consistent with the save stall. Concurrent allocation/free during pointer restore is forbidden."

---

### M3 — Per-class write-port limits for reclamation not addressed
**Validity: VALID. Recommendation: ACCEPT WITH MODIFICATION.**

**Evidence.** §4.1 (line 160) states Rename is responsible for read-port serialization on allocation. §4.2 has no equivalent statement for reclamation write ports. gem5 reference §2.10 ("Reclamation Port Arbitration") and §2.10.5 cover this. When multiple reclamation slots target the same class and exceed per-class write ports, either Commit must serialize or sufficient ports must exist.

**Spec edit required.** Add to §4.2 a paragraph mirroring §4.1: "When per-class reclamation demand exceeds available write ports, **Commit** is responsible for serializing across cycles (cumulative-demand algorithm, symmetric to Rename's read-port serialization). The FreeList performs no truncation — it accepts whatever `cmt_fl_free_req_*` it receives; Commit must not assert more valid slots for a single class than the per-class write-port budget." Cross-reference Commit spec §2.10.

---

### M4 — SMT FIP drain thread arbitration policy not specified (fallback-only)
**Validity: VALID (scoped to the no-checkpoint fallback path). Recommendation: ACCEPT WITH MODIFICATION.**

**Evidence.** §1.3 and §8.8 do not specify which thread's FIP to drain when multiple are ready. gem5 reference §2.10.4 ("SMT Interactions") provides this. Correctly scoped by the review to the fallback path (the checkpoint path bypasses FIP).

**Spec edit required.** Add to §8.8 (or §1.3): "When multiple threads have non-empty FIP buffers and `!squash_in_progress[tid]`, Commit selects the drain thread using a starvation-free policy (round-robin recommended; matches Commit §2.4 SMT arbiter). Only one thread's FIP is drained per cycle."

---

### M5 — FIP drain start timing not explicitly specified (fallback-only)
**Validity: VALID (scoped to the no-checkpoint fallback path). Recommendation: ACCEPT WITH MODIFICATION.**

**Evidence.** §6.3 says drain happens after the walk completes but does not state the registered N+1 timing. gem5 reference §2.5 Phase 3 is explicit: *"Drain begins in the cycle following `rob_squash_walk_done` assertion (registered timing)."* `Commit_Block_Spec.md` §3.10 implements this ("when `commitStatus[tid] != ROBSquashing`") but the FreeList spec doesn't surface the timing.

**Spec edit required.** Add to §6.3: "Drain begins in the cycle following `rob_squash_walk_done` assertion (registered timing): `squash_in_progress[tid]` is cleared at the rising edge of the walk-done cycle, and drain logic evaluates the flag combinationally in the next cycle. Drain cadence: every cycle when `!squash_in_progress[tid]` and the buffer is non-empty, up to `N_free − commit_frees` entries per cycle (strict priority per §8.8)."

---

### M6 — Checkpoint save pre-rename capture timing not specified
**Validity: VALID but PARTIALLY ADDRESSED elsewhere. Recommendation: ACCEPT WITH MODIFICATION (cross-reference, do not duplicate).**

**Evidence.** `Rename_Block_Spec.md` §3.9 already states the key facts:
- Line 487: *"The checkpoint captures the architectural state **before** the trigger instruction's destination registers are renamed."*
- Line 482: *"Per ADR 0003, Rename is stalled during the registered save (Rename does not process new instructions for this thread until `rmap_ckpt_save_done` / `fl_ckpt_save_done` is asserted next cycle)."*

So the ordering (detect → stall → save → resume → trigger's dest regs allocated from unchanged FreeList) is already documented at the Rename level. The FreeList spec is silent on it.

**Spec edit required.** Add a one-sentence note to §2.4 / §4.3 cross-referencing Rename §3.9: "The save captures FreeList state BEFORE the trigger instruction's destination registers are allocated; the required ordering (Rename stall → save → resume → trigger rename) is specified in `Rename_Block_Spec.md` §3.9 and is Rename's responsibility. The FreeList simply snapshots whatever `head`/`tail`/`count` it observes during the stalled save cycle." Do not duplicate the full ordering protocol in the FreeList spec — it is Rename's procedure.

---

### M7 — `fe_branch_confidence_high[tid]` gating of checkpoint save
**Validity: PARTIALLY VALID. Recommendation: ACCEPT WITH MODIFICATION — add an agnosticism note; defer signal definition to Frontend/Rename.**

**Evidence.** The confidence-gating *concept* already exists in the specs: `Rename_Block_Spec.md` §3.9 line 487 references *"gem5 ref §2.11 for `SkipUnconditional`/`SkipLowConfidence` policies."* The specific signal name `fe_branch_confidence_high[tid]` is **new** — it does not appear in any CL spec (verified by search of Rename, Commit, FreeList, O3_Control specs). It is the review's proposed name for the Frontend signal that drives the `SkipLowConfidence` policy.

**FreeList's role is agnostic.** The FreeList save interface responds to `fl_ckpt_save_valid` regardless of *why* Rename asserted it. The gating decision (high-confidence branch → skip save) is a Frontend/Rename responsibility. Defining `fe_branch_confidence_high` in the FreeList spec would be a scope violation; the signal belongs in the Frontend or Rename spec (driven by the branch predictor's confidence counter).

**Spec edit required.** Add to §2.4: "The FreeList save interface is agnostic to the save-trigger decision (branch type, interval counter, confidence gating — see `Rename_Block_Spec.md` §3.9 and gem5 ref §2.11 `SkipUnconditional`/`SkipLowConfidence`). The FreeList responds to whatever `fl_ckpt_save_valid` it receives; the gating policy and any `fe_branch_confidence_high[tid]` signal are owned by Frontend/Rename and defined in those specs." Do **not** define `fe_branch_confidence_high` in the FreeList spec.

---

### M8 — Forward-replay recovery model and FIP-bypass-on-checkpoint not stated
**Validity: CONDITIONAL on Decision D1 (checkpoints mandatory vs optional). Recommendation: ACCEPT WITH MODIFICATION as a conditional/optional-path clarification.**

**Evidence.** §6.3 currently describes FIP drain as the recovery mechanism and §6.4 uses "undo" framing ("the restore moves the FreeList `tail` back, undoing partially-drained entries"). The review proposes reframing as "checkpoint restore + forward replay" with FIP bypassed on the checkpoint path.

**Reconciliation.**
- The "undo" framing is **not a bug** — it matches gem5 reference §2.11.2 verbatim (*"This effectively 'undoes' all allocations and frees that occurred after the checkpoint"*). The review's claim that "undo" is "misleading" is a style preference, not a correctness defect.
- The forward-replay model is cleaner *if checkpoints are the primary path*. Under the round-1 position (checkpoints optional/deferred), the active recovery path is the ROB-walk backward undo (O3_Control §3.4 Stage 1), and FIP is the primary reclamation mechanism — not bypassed.
- The FIP-bypass-on-checkpoint semantics are logically correct under forward replay (head retreat to `ckpt_head` already returns all post-checkpoint allocations, including squashed `newPhysReg`, so FIP push would double-free). This is in fact a *better* resolution of the gem5 §2.11.4 tension than gem5's own "complementary" wording.

**Spec edit required (conditional).** Regardless of D1, add to §6.3 a short orienting paragraph distinguishing the two paths:
> "Squash recovery has two paths. **Primary (no-checkpoint) path:** ROB walk from the squash point toward the tail; squashed instructions' `newPhysReg` are pushed to FIP (Commit-owned) and drained to the FreeList after `rob_squash_walk_done` (§6.3 phases below). **Checkpoint path (optional, per `Rename_Block_Spec.md` §3.9):** checkpoint restore returns all post-checkpoint allocations to the free pool (head retreats to `ckpt_head`); surviving instructions are then re-renamed (forward replay) drawing allocations from the restored free pool; FIP free collection is **bypassed** on this path because the squashed instructions' `newPhysReg` are already in the free pool courtesy of the head retreat — pushing them to FIP would double-free. The no-checkpoint fallback is required when no usable checkpoint exists (all slots exhausted or squash point predates the oldest checkpoint)."

This documents the review's correct FIP-bypass semantics as the *optional checkpoint-path* behaviour without mandating checkpoints. If D1 decides checkpoints are mandatory, the paragraph is promoted to "Primary (checkpoint) path" and the ROB-walk becomes "Fallback."

---

### m1 — `fl_ckpt_save_done` generation not shown in §4.3 pseudocode
**Validity: VALID. Recommendation: ACCEPT.** §4.3 captures `ckpt_head/tail/count` and sets `ckpt_valid` but does not show `fl_ckpt_save_done` assertion. Add a line: `fl_ckpt_save_done <= 1  // registered 1-cycle pulse, asserted next cycle` and a note that it is a registered version of `fl_ckpt_save_valid`.

### m2 — Reset does not cross-reference FIP/squash-flag clearing
**Validity: VALID. Recommendation: ACCEPT.** §4.5 correctly focuses on FreeList state but should add: "Commit's reset independently clears its own `fip_fifo[tid]` buffers and `squash_in_progress[]` flags (see `Commit_Block_Spec.md` §8); the FreeList reset does not touch Commit state."

### m3 — `cmt_fip_write_*` interface referenced but not defined
**Validity: VALID. Recommendation: ACCEPT.** §6.3 references `cmt_fip_write_*` with a forward pointer to Rename §1.8 / Commit §1.5. Those specs DO define it (`Commit_Block_Spec.md` §1.5 lines 90–93: `cmt_fip_write_valid[N_fip]`, `cmt_fip_write_phys_reg[N_fip]`, `cmt_fip_write_thread`, `cmt_fip_full`). Add a brief inline summary table or one-line signal list to §6.3 for readability.

### m4 — Checkpoint slot invalidation lifecycle (`ckpt_valid` clearing)
**Validity: VALID. Recommendation: ACCEPT.** §3.2 sets `ckpt_valid[slot]` on save and §4.5 clears it on reset, but no mechanism for runtime invalidation is described. Add to §3.2: "`ckpt_valid[slot]` is managed by Rename: set on save (§4.3), cleared when Rename deallocates the slot (committed-past, overwritten, or invalidated by a squash to an older checkpoint). The FreeList does not self-invalidate slots."

### m5 — Two-phase initialization not fully described
**Validity: VALID. Recommendation: ACCEPT.** §4.5 says FreeList init precedes RenameMap init but doesn't state the post-init count. Add: "After Phase A (FreeList load), `count[c] = NumPhysRegs[c]`. Phase B (RenameMap init, owned by RenameMap) consumes `NumArchRegs[c]` registers per class for initial architectural mappings, resulting in `count[c] = NumPhysRegs[c] − NumArchRegs[c]` at end of initialization. See `RenameMap_Block_Spec.md` §2.8.1."

### m6 — `fl_alloc_count[]` uniform width not justified
**Validity: VALID. Recommendation: ACCEPT.** §2.2 line 70 specifies uniform width `ceil(log2(NumPhysRegs_max + 1))` per class. Add: "Uniform width across all classes simplifies inter-block routing (single width for the `fl_alloc_count[]` bundle); smaller classes have unused upper bits zero-filled. Matches gem5 reference §3.1.3."

---

## 3. Cross-Block Conflict Resolutions

### Conflict 1 — Checkpoints mandatory (round-2 review) vs optional/deferred (round-1 record)
**Most hardware-implementation-friendly position:** This depends on the implementation target.
- **For the CL model (PyMTL3, current scope):** *optional/deferred* is more friendly. The CL model does not implement checkpoint initiation (CONTEXT Known Gap #17). Mandating checkpoints would require new branch-detection/interval-counter logic in Rename, plus a forward-replay mechanism that no spec describes in detail. The ROB-walk backward-undo path is already implemented and working.
- **For an RTL target:** *mandatory checkpoints + forward replay* is more friendly. The FreeList only snapshots/restores 3 pointers per class (~200 bits/slot) and needs no per-instruction undo records or FIP double-free guards. FIP can be a small fallback-only buffer.

**Recommendation:** Keep the round-1 position for the CL spec (optional/deferred). Document the forward-replay + FIP-bypass semantics as the optional checkpoint-path behaviour (per M8). If the user later decides the RTL target will mandate checkpoints, the CL spec is already forward-compatible because the checkpoint interfaces (ADR 0003) and the FIP-bypass semantics are documented.

### Conflict 2 — FIP-bypass-on-checkpoint (review) vs gem5 §2.11.4 "complementary"
**More hardware-friendly:** the review's FIP-bypass model. gem5 §2.11.4 says checkpoint restore and FIP drain are "complementary" (checkpoint handles [ckpt, SQ], FIP handles [SQ, tail]), but gem5 §2.11.2 also says head retreats to `ckpt_head` (returning *all* post-checkpoint allocations including squashed). Taken literally, pushing squashed `newPhysReg` to FIP after a head-retreating restore would double-free. The review's model (head retreat returns everything → FIP bypassed) is internally consistent and avoids the double-free. **Resolution: adopt the review's FIP-bypass semantics for the checkpoint path**, and note in the spec that this diverges from gem5 §2.11.4's "complementary" wording (which is internally tense). This is a sensible hardware adaptation, not a bug.

### Conflict 3 — FIP depth (ADR 0002 `2 × SquashWidth × MaxDestRegs`) vs §6.4 (`ROBSize × MaxDestRegs`)
**Resolution:** ADR 0002 (small FIFO + backpressure) is the selected design and stands. §6.4 is the outlier and must be reconciled: restate §6.4's bound as the *no-backpressure alternative*, and make §6.4 consistent with §7/§8.7's backpressure model. Do not re-litigate ADR 0002.

### Conflict 4 — Restore timing N+1 (ADR 0003 / CONTEXT #21) vs N+2 (review M1)
**Resolution:** N+1 stands (Pure Passive Pattern, combinational FIFO read, matches CL impl). Add the SRAM-registered-output qualification note. Do not re-litigate ADR 0003.

### Conflict 5 — `fe_branch_confidence_high` ownership (review M7)
**Resolution:** The signal is not owned by FreeList. FreeList is agnostic to the save-trigger decision. The signal (if added) belongs in Frontend/Rename specs. FreeList spec only notes the agnosticism.

### Conflict 6 — Pre-rename capture ordering (review M6) already in Rename §3.9
**Resolution:** Do not duplicate the ordering protocol in FreeList. Add a cross-reference to Rename §3.9, which already states "captures the architectural state before the trigger instruction's destination registers are renamed" and the ADR 0003 stall.

---

## 4. Hardware Adaptation Assessment (deviations from gem5)

| Deviation | gem5 C++ | CL spec | Assessment |
|-----------|----------|---------|------------|
| Per-class FIFO with registered `head`/`tail`/`count` | `std::queue<PhysRegIdPtr>` (`free_list.hh:76`), no separate count register | §3.1 registered pointers + count | **Sensible adaptation** — required for hardware FIFO; introduces C1 risk that the spec must fix. |
| Vectorized alloc/free interfaces (`N = MaxWidth × MaxDestRegs`) | single `getReg`/`addReg` (`free_list.hh:162`, `:173`) | §2.1–2.3 | **Sensible adaptation** — matches wide-issue hardware. |
| Class decode on reclamation via PhysRegId wire | `addReg` dispatches on `freed_reg->classValue()` (`free_list.hh:176`) | §2.3, §4.2 | **Matches gem5** (`free_list.hh:173–177`). |
| Explicit class on allocation | `getReg(RegClassType type)` (`free_list.hh:162`) | §2.1 | **Matches gem5**. |
| Checkpoint save/restore (pointers only) | **None** — gem5 uses history buffer, no FreeList checkpoint | §3.2, §4.3, §4.4 | **Sensible hardware adaptation** — checkpoint is a CL/hardware addition absent from gem5 C++. Pointer-only snapshot (~200 bits/slot) is area-efficient. |
| FIP buffer relocated to Commit | `freeingInProgress` is in Rename (`rename.hh:367`) | §1.3, Commit §2.3 | **Sensible adaptation** (already justified in gem5 ref §2.5 / §7.2) — consolidates reclamation in Commit. |
| Registered 1-cycle save (ADR 0003) | n/a (no checkpoint in gem5) | §4.3 | **Sensible adaptation** — matches RenameMap's registered save for atomicity. |
| N+1 restore availability (ADR 0003 / CONTEXT #21) | n/a | §4.4, §5.3b | **Sensible adaptation** for the Pure Passive Pattern (combinational FIFO read). RTL with registered-output SRAM would need N+2 — spec should note this. |
| FIP-bypass-on-checkpoint-path (review M8) | gem5 §2.11.4 says "complementary" (tense with §2.11.2 head retreat) | not stated | **Sensible adaptation** — resolves gem5's internal tension; avoids double-free. Should be documented as optional checkpoint-path behaviour. |
| Count double-write (C1) | n/a (gem5 has no separate count register) | §4.1/§4.2 | **Spec bug** — not an adaptation; must be fixed. |

**C++ references confirmed:**
- `reg_class.hh:59–72`: `RegClassType` enum (IntRegClass=0 … MiscRegClass=7, InvalidRegClass=−1) — matches §1.2 table exactly (0–6 renameable, 7 Misc excluded).
- `free_list.hh:132`: `std::array<SimpleFreeList, CCRegClass + 1> freeLists` — 7 per-class lists (indices 0–6), matches `NumRenameableRegClasses = 7`.
- `free_list.hh:76,83,95–101,104,162,173–177`: FIFO semantics, push-to-tail / read-head-then-advance, `numFreeRegs()`, explicit-class `getReg`, `classValue()`-dispatched `addReg` — all match §4.1/§4.2/§3.1.
- `free_list.cc:41–50`: `UnifiedFreeList` ctor calls `regFile->initFreeList(this)` — matches §4.5 bulk-init.

---

## 5. Architectural Decisions Requiring User Input

### D1 — Checkpoints: mandatory for CL, or remain optional/deferred to RTL?
**The pivotal decision. Affects C2, M2 (severity), M8, and the FIP sizing scope.**

- **Option A — Keep round-1 position (optional / deferred to RTL).** *Recommended.* Matches CONTEXT Known Gap #17, Rename §3.9 title, O3_Control §3.4. No new CL model work required. FIP remains the primary recovery path; ADR 0002 sizing applies to the primary path. The forward-replay + FIP-bypass semantics are documented as the *optional checkpoint-path* behaviour. C2 is resolved by reconciling §6.4 with ADR 0002; M2 severity stays at Major (not elevated); M8 is a conditional clarification.
- **Option B — Make checkpoints mandatory (review's position).** Requires: implementing checkpoint initiation in the CL model (branch/interval detection — currently absent); specifying the forward-replay mechanism in detail (re-issuing surviving instructions through rename — not currently specified beyond a one-line mention); rewriting O3_Control §3.4 and Rename §3.9. FIP becomes fallback-only; ADR 0002 sizing applies to the fallback path. M2 elevation is warranted; M8 becomes the primary framing.

**My recommendation: Option A.** The review has not shown that the current ROB-walk backward-undo recovery is broken; it has shown that the *checkpoint* path, when used, has cleaner semantics. Documenting those cleaner semantics (M8) captures the review's value without a scope-expanding architectural change. Option B is a legitimate future direction for the RTL target but should not be forced into the CL spec by a review round.

### D2 — FIP sizing: keep ADR 0002 small FIFO + backpressure, or adopt `ROBSize × MaxDestRegs` for fallback safety?
- **Option A — Keep ADR 0002 (`2 × SquashWidth × MaxDestRegs` + `cmt_fip_full` backpressure).** *Recommended.* Already decided in round 1; backpressure signal is defined (Commit §1.5, Rename §1.8). Requires completing the spec (near-full threshold, sufficiency proof) and reconciling §6.4. ~16× smaller SRAM.
- **Option B — Adopt `ROBSize × MaxDestRegs` (no backpressure).** Simpler walk FSM (no stall), but ~16× larger SRAM per thread. Matches the gem5 *block* spec §2.8.1 original. Reverses ADR 0002.
- **Option C — Hybrid.** Small FIFO + backpressure for the checkpoint-primary path (D1-Option A) or for the fallback when checkpoints are present (D1-Option B); `ROBSize × MaxDestRegs` only when checkpoints are entirely absent. Over-engineered.

**My recommendation: Option A.** Complete the backpressure spec rather than reversing ADR 0002. The sufficiency argument (§2 of this response under C2) shows `2 × SquashWidth × MaxDestRegs` is safe under the stall protocol.

### D3 — N+1 vs N+2 restore availability (M1)
Already decided by ADR 0003 / CONTEXT #21 (N+1). **No user input needed unless the user wants to revisit ADR 0003.** My recommendation: keep N+1, add the SRAM-registered-output qualification note.

---

## 6. Spec Change Inventory (concrete edits to `FreeList_Block_Spec.md`)

> Edits are grouped by section. "Unconditional" = required regardless of D1/D2. "Conditional" = depends on the user's decision.

### §2.2 (Allocation Response) — m6 (unconditional)
- Append to `fl_alloc_count[]` row Description: "Uniform width across all classes simplifies inter-block routing (single bundle width); smaller classes have unused upper bits zero-filled. Matches gem5 ref §3.1.3."

### §2.3 (Reclamation Request) — M3 (unconditional)
- Append a paragraph: "**Port serialization (Commit responsibility):** When per-class reclamation demand exceeds available write ports, **Commit** is responsible for serializing across cycles (cumulative-demand algorithm, symmetric to Rename's read-port serialization in §4.1). The FreeList performs no truncation; Commit must not assert more valid slots for a single class than the per-class write-port budget. See `Commit_Block_Spec.md` §2.10."

### §2.4 (Checkpoint Save/Restore) — M2, M6, M7 (unconditional)
- After the "Atomicity (ADR 0003)" paragraph, add:
  > "**Stall on restore (M2):** Rename is stalled from `fl_ckpt_restore_valid` assertion through `fl_ckpt_restore_done` (and, for registered-output-SRAM RTL, through the N+2 data-availability cycle per M1), consistent with the save stall. Concurrent allocation/free during pointer restore is forbidden.
  >
  > **Pre-rename capture (M6):** The save captures FreeList state BEFORE the trigger instruction's destination registers are allocated; the required ordering (Rename stall → save → resume → trigger rename) is specified in `Rename_Block_Spec.md` §3.9 and is Rename's responsibility. The FreeList snapshots whatever `head`/`tail`/`count` it observes during the stalled save cycle.
  >
  > **Save-trigger agnosticism (M7):** The FreeList save interface is agnostic to the save-trigger decision (branch type, interval counter, confidence gating — see `Rename_Block_Spec.md` §3.9 and gem5 ref §2.11 `SkipUnconditional`/`SkipLowConfidence`). The FreeList responds to whatever `fl_ckpt_save_valid` it receives; the gating policy and any `fe_branch_confidence_high[tid]` signal are owned by Frontend/Rename and defined in those specs."

### §3.2 (Checkpoint Storage) — m4 (unconditional)
- Append to the `ckpt_valid[slot]` row Description: "Managed by Rename: set on save (§4.3), cleared when Rename deallocates the slot (committed-past, overwritten, or invalidated by a squash to an older checkpoint). The FreeList does not self-invalidate slots."

### §4.1 (Allocation) + §4.2 (Reclamation) — C1 (unconditional, BLOCKER)
- Restructure into a combined update. Replace the two separate "Commit updated pointers" loops with a single unified commit. Concretely, restructure so that:
  1. §4.1 loop accumulates `num_pops[c]` (and advances `next_head[c]`, produces `fl_alloc_resp_*`).
  2. §4.2 loop accumulates `num_pushes[c]` (and advances `next_tail[c]`, writes FIFO entries).
  3. A **single** "Commit updated state" loop applies: `head[c] = next_head[c]`; `tail[c] = next_tail[c]`; `count[c] = count[c] + num_pushes[c] − num_pops[c]`.
- Add a note: "**Combined count update (C1):** The free-count is updated once per cycle as `prev_count + pushes − pops`. Separate allocation-only and reclamation-only count writes would race on the shared `count[c]` register; the two functionalities MUST share a single commit loop."

### §4.3 (Checkpoint Save) — m1 (unconditional)
- Add to the pseudocode: `fl_ckpt_save_done <= 1  // registered 1-cycle pulse` and a note: "`fl_ckpt_save_done` is a registered pulse asserted one cycle after `fl_ckpt_save_valid` (registered save per ADR 0003)."

### §4.4 (Checkpoint Restore) — M1, M2 (unconditional)
- Replace the closing sentence with: "Checkpoint restore is a registered 1-cycle operation. `fl_ckpt_restore_done` is asserted one cycle after the restore request. Restored registers are available for allocation at N+1 (Pure Passive Pattern: combinational FIFO read, per ADR 0003 and CONTEXT item 21). **RTL qualification (M1):** N+1 assumes the per-class FIFO storage has combinational read; RTL implementations using registered-output SRAM incur one additional read cycle (N+2), and the Restore→forward-replay handoff must then be delayed by one cycle. **Stall (M2):** Rename is stalled from `fl_ckpt_restore_valid` through `fl_ckpt_restore_done` (through N+2 for registered-output-SRAM RTL)."

### §4.5 (Reset) — m2, m5 (unconditional)
- Append: "**Two-phase init (m5):** After Phase A (FreeList load), `count[c] = NumPhysRegs[c]`. Phase B (RenameMap init, owned by RenameMap) consumes `NumArchRegs[c]` registers per class for initial architectural mappings, resulting in `count[c] = NumPhysRegs[c] − NumArchRegs[c]` at end of initialization. See `RenameMap_Block_Spec.md` §2.8.1."
- Append: "**Commit reset (m2):** Commit's reset independently clears its own `fip_fifo[tid]` buffers and `squash_in_progress[]` flags (see `Commit_Block_Spec.md` §8); the FreeList reset does not touch Commit state."

### §6.3 (Squash Recovery Flow) — M5, M8, m3 (unconditional, with conditional promotion per D1)
- Add an orienting paragraph at the top of §6.3 (per M8):
  > "Squash recovery has two paths. **Primary (no-checkpoint) path:** ROB walk from the squash point toward the tail; squashed instructions' `newPhysReg` are pushed to FIP (Commit-owned) and drained to the FreeList after `rob_squash_walk_done`. **Checkpoint path (optional, per `Rename_Block_Spec.md` §3.9):** checkpoint restore returns all post-checkpoint allocations to the free pool (head retreats to `ckpt_head`); surviving instructions are re-renamed (forward replay) drawing allocations from the restored free pool; **FIP free collection is bypassed on this path** because the squashed instructions' `newPhysReg` are already in the free pool courtesy of the head retreat (pushing them to FIP would double-free). The no-checkpoint fallback is required when no usable checkpoint exists (all slots exhausted or squash point predates the oldest checkpoint)."
  - *Conditional (D1-Option B):* if checkpoints are mandatory, swap "Primary" and "Checkpoint path" labels — checkpoint becomes primary, ROB-walk becomes "Fallback (no usable checkpoint)."
- Add FIP drain timing (M5): "Drain begins in the cycle following `rob_squash_walk_done` assertion (registered timing): `squash_in_progress[tid]` is cleared at the rising edge of the walk-done cycle, and drain logic evaluates the flag combinationally in the next cycle. Drain cadence: every cycle when `!squash_in_progress[tid]` and the buffer is non-empty, up to `N_free − commit_frees` entries per cycle (strict priority per §8.8)."
- Add `cmt_fip_write_*` summary (m3): "The `cmt_fip_write_*` interface (Rename → Commit) comprises `cmt_fip_write_valid[N_fip]`, `cmt_fip_write_phys_reg[N_fip]`, `cmt_fip_write_thread`, and backpressure `cmt_fip_full` (Commit → Rename). Full definition in `Commit_Block_Spec.md` §1.5 / `Rename_Block_Spec.md` §1.8."

### §6.4 (Superseding Squash FIP Behavior) — C2 (unconditional)
- Replace "bounding `FreeInProgressBufDepth` at `ROBSize × MaxDestRegs` (only one squash per thread in flight)" with: "bounding `FreeInProgressBufDepth` at `ROBSize × MaxDestRegs` in the **no-backpressure** case (only one squash per thread in flight). Under the ADR 0002 backpressure model (§7, §8.7), the bound is `2 × SquashWidth × MaxDestRegs` with `cmt_fip_full` throttling the ROB walk; the superseding-squash clear-then-restore ordering still holds and the one-squash-in-flight invariant still bounds the no-backpressure alternative."

### §7 (Design Parameters) — C2 (unconditional)
- `FreeInProgressBufDepth` row: keep `2 × SquashWidth × MaxDestRegs` (ADR 0002). Append to the note: "Near-full threshold = `depth − SquashWidth × MaxDestRegs` (one-beat headroom); `cmt_fip_full` asserts at threshold, throttling the ROB walk. Sufficiency: with the stall protocol, the buffer never exceeds `depth` because the walk holds before overflow and drain (≥0 entries/cycle, forward-progress guaranteed by bounded commit bandwidth) eventually frees space."

### §8 (Correctness Constraints) — C2, M4 (unconditional)
- Constraint 7: keep as-is (already mentions the backpressure alternative). Append: "Near-full threshold and sufficiency argument: see §7."
- Add Constraint 10 (M4): "**SMT FIP drain arbitration:** When multiple threads have non-empty FIP buffers and `!squash_in_progress[tid]`, Commit selects the drain thread using a starvation-free policy (round-robin recommended; matches Commit §2.4). Only one thread's FIP is drained per cycle."

---

## 7. Summary Table

| ID | Validity | Recommendation | Conditional on D1? |
|----|----------|----------------|--------------------|
| C1 | VALID | ACCEPT — restructure §4.1/§4.2 count update | No |
| C2 | VALID | ACCEPT WITH MODIFICATION — reconcile §6.4 with ADR 0002; complete backpressure spec | Re-scoping only |
| M1 | PARTIALLY VALID | ACCEPT WITH MODIFICATION — keep N+1 (ADR 0003), add SRAM qualification | No |
| M2 | VALID | ACCEPT — add restore stall to §2.4/§4.4 | Severity only |
| M3 | VALID | ACCEPT WITH MODIFICATION — add write-port note to §4.2 | No |
| M4 | VALID (fallback) | ACCEPT WITH MODIFICATION — add SMT drain arbitration | No |
| M5 | VALID (fallback) | ACCEPT WITH MODIFICATION — add drain start timing | No |
| M6 | VALID (partially addressed in Rename §3.9) | ACCEPT WITH MODIFICATION — cross-reference, don't duplicate | No |
| M7 | PARTIALLY VALID | ACCEPT WITH MODIFICATION — add agnosticism note; defer signal to Frontend/Rename | No |
| M8 | CONDITIONAL | ACCEPT WITH MODIFICATION — document FIP-bypass as optional checkpoint-path behaviour | Yes (framing) |
| m1 | VALID | ACCEPT | No |
| m2 | VALID | ACCEPT | No |
| m3 | VALID | ACCEPT | No |
| m4 | VALID | ACCEPT | No |
| m5 | VALID | ACCEPT | No |
| m6 | VALID | ACCEPT | No |

**Direct answers to the user's specific questions:**
- **Is "checkpoints MANDATORY for CL" correct?** No — it contradicts the round-1 record (CONTEXT Known Gap #17, ADR 0003 framing, Rename §3.9 title, O3_Control §3.4). It is a new architectural proposal. Recommendation: keep optional/deferred (Option A in D1).
- **Does FIP-bypass-on-checkpoint semantics make sense?** Yes, under the forward-replay model. It is logically correct (head retreat already returns squashed `newPhysReg` to the free pool; FIP push would double-free) and cleaner than gem5 §2.11.4's internally-tense "complementary" wording. Document it as the optional checkpoint-path behaviour regardless of D1.
