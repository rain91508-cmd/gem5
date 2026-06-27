# Scoreboard CL Spec — Round 3 Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e_3/Scoreboard_review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/Scoreboard_Block_Spec.md` (333 lines, post-round-2-updates)
> Evidence base: gem5 C++ (`src/cpu/o3/scoreboard.hh`, `scoreboard.cc`, `rename.cc`, `iew.cc`, `inst_queue.cc`, `cpu.cc`), parent `O3_Execution_Spec.md`, `CONTEXT.md`, ADRs 0001/0009, sibling `WriteBack_Block_Spec.md`, round-2 response `reviews/o3e2_response/Scoreboard_Review_Response.md`.

## Verdict

**ACCEPT WITH FIXES (minor).** The round-3 review raises one Medium-severity issue (Issue 1: `setReg` WriteBack same-cycle bypass) and six Low/Nit issues. After rigorous verification against gem5 C++ source:

- **Issue 1 (Medium) is INVALID.** The review's central factual claim — that `rename.cc:1099` runs *after* `iew.cc:1416` within a tick — is contradicted by the gem5 O3CPU tick order at `cpu.cc:386,388`, where `rename.tick()` runs *before* `iew.tick()`. The CL spec's 1-cycle WriteBack→Rename latency is a faithful match of gem5's tick ordering, not a bug. CONTEXT.md's "same-cycle wakeup→select" refers to the IQ's internal wakeup path (via `wakeDependents` / `wb_wake_seqnum` and the IQ's own `regScoreboard` shadow), NOT Rename's `getReg` path. The asymmetry (sq_set/unset bypassed, wb_set not) is correct: sq_set/unset happen inside `rename.tick()` (same stage as `getReg`), while wb_set happens inside `iew.tick()` (a later stage).
- **Issues 2, 3, 7 are VALID (Low/Nit), internal to the Scoreboard spec** — lifecycle example correction, `NumWritePorts` description clarification, and `MaxDispatchWidth` cleanup.
- **Issue 5 is VALID (Nit), cross-block** — WriteBack spec references a nonexistent §3.7.
- **Issues 4, 6 are PARTIALLY VALID (Low/Nit)** — optional clarifications only.

No cross-block conflicts require main-agent arbitration. Two cross-block documentation alignment notes are flagged (Issues 1 and 5), both non-arbitrary: the Scoreboard spec is correct; the alignment is in sibling/parent docs.

---

## Issue-by-Issue Analysis

### Issue 1 [Medium] — `setReg` (WriteBack) same-cycle bypass contradicts CONTEXT.md and WriteBack spec

**Review claim (§1.1 line 20, §3.4 line 146, §4.4 line 202):** The CL spec marks `setReg` from WriteBack as having NO same-cycle bypass to `getReg`, contradicting CONTEXT.md line 10 ("The Scoreboard's combinational `setReg` flips a readiness bit within the same cycle, enabling same-cycle wakeup→select") and WriteBack spec lines 89/311 ("Same-cycle wakeup is via Scoreboard `setReg` (readiness-bypass)"). The review asserts that "Rename's `scoreboard->getReg()` later in the same tick sees the updated value (`rename.cc:1099` runs after `iew.cc:1416` within a tick)" and proposes adding `pending_wb_set` to the `getReg` bypass.

**Validity: INVALID.** The review's factual claim about the gem5 tick order is wrong, and the review conflates two separate readiness paths (IQ wakeup vs Rename getReg).

**C++ evidence:**

1. **gem5 O3CPU tick order (`cpu.cc:380-390`):**
   ```cpp
   bac.tick();
   fetch.tick();     // line 382
   decode.tick();    // line 384
   rename.tick();    // line 386  ← Rename runs HERE (getReg at rename.cc:1099)
   iew.tick();       // line 388  ← IEW runs HERE, AFTER Rename (setReg at iew.cc:1416)
   commit.tick();    // line 390
   ```
   `rename.tick()` runs **before** `iew.tick()` in the same tick. Therefore `rename.cc:1099` (`getReg`) runs **before** `iew.cc:1416` (`setReg`) — the **opposite** of what the review claims. Rename in cycle N sees the scoreboard state committed by cycle N-1's IEW writeback, not cycle N's. This is exactly the 1-cycle WriteBack→Rename latency that the CL spec describes.

2. **gem5 `setReg` writes immediately (`scoreboard.hh:127`):** `regScoreBoard[phys_reg->flatIndex()] = true` — no buffering. Since `iew.tick()` runs after `rename.tick()`, the immediate write is visible to Rename's `getReg` only in the **next** tick (cycle N+1). This matches the CL spec's `pending_wb_set → @update_ff → state_*` model (1-cycle commit latency).

3. **IQ wakeup path is SEPARATE from the main Scoreboard (`inst_queue.cc:1074-1170`):** `wakeDependents` walks the IQ's OWN dependency graph (`dependGraph.pop()` at line 1143) and updates the IQ's OWN `regScoreboard` shadow (`regScoreboard[dest_reg->flatIndex()] = true` at line 1168) — it does NOT call `scoreboard->setReg()` or `scoreboard->getReg()`. The IQ does not query the main Scoreboard (confirmed by `O3_Execution_Spec.md` §2.7, IQ spec §2.10, and round-2 CONTEXT.md "IQ regScoreboard shadow" entry). In the CL model (ADR 0009), the IQ wakeup is via `wb_wake_seqnum` → IQ dependency-graph CAM, which is same-cycle.

4. **CONTEXT.md line 10 refers to the IQ path, not Rename's getReg:** "enabling same-cycle **wakeup→select**" — "wakeup→select" is the IQ's scheduling pipeline (wakeDependents → ready queue → select), not Rename's source-readiness query. The IQ achieves same-cycle wakeup via its internal shadow + `wb_wake_seqnum` (ADR 0009), NOT via the main Scoreboard's `getReg`. The "readiness-bypass" is the IQ's own readiness bit flip (`inst_queue.cc:1168`), which is combinationally visible to the IQ's select logic in the same cycle.

5. **WriteBack spec lines 89/311 are about the IQ path, not Rename:** "Same-cycle wakeup is via Scoreboard `setReg` (readiness-bypass), NOT via PhysRegFile value-bypass" — this contrasts readiness-tracking (fast, bit-flip) vs value-forwarding (slow, SRAM bypass). The "wakeup" is the IQ's wakeDependents, not Rename's getReg. The WriteBack spec line 311 explicitly ties this to `IQ_WAKE_SELECT_CYCLES = 1`, confirming it's about the IQ scheduling path.

6. **ADR 0001 confirms 1-cycle latency:** "the value is available next cycle either way (registered write commits at the clock edge; the dependent reads next cycle)." The canonical Phase C ordering `wakeDependents → setReg → rf_write` (ADR 0001) is "non-semantic in CL since all buffer to `pending_*` and commit at `@update_ff`" — meaning the 1-cycle commit latency applies uniformly.

7. **The bypass asymmetry is correct and intentional:**
   - `setRegSquash` bypass: squash recovery (`doSquash`) and source renaming (`renameSrcRegs`) both happen inside `rename.tick()` (`rename.cc` squash path precedes `renameSrcRegs` in the same tick). Same-stage → needs same-cycle bypass.
   - `unsetReg` bypass: `renameDestRegs` (unsetReg) and the next instruction's `renameSrcRegs` (getReg) both happen inside `rename.tick()` (`rename.cc:744-746` sequential per-instruction loop). Same-stage → needs same-cycle bypass (round-2 Critical fix).
   - `setReg` from WriteBack: happens in `iew.tick()` which runs AFTER `rename.tick()`. Different stage → 1-cycle latency is correct. NO bypass needed.

**HW-friendliness:** The CL spec's approach (no wb bypass) is MORE HW-friendly than the review's proposed fix:
- No wb bypass: `getReg` reads `state_*` only. Short critical path: `is_always_ready` ROM → storage read → sq_bypass OR → unset_bypass AND-NOT → output.
- wb bypass (review's fix): `getReg` reads `state_*` OR `pending_wb_set` hits. Adds an OR-reduction over `wbWidth × MaxDestRegs` slots (typically 8-32 comparators) to the Rename critical path — for no functional benefit, since gem5 doesn't provide same-cycle WriteBack→Rename visibility either.

**Deviation from gem5:** The CL spec's 1-cycle WriteBack→Rename latency is NOT a deviation — it faithfully matches gem5's tick ordering. The review's proposed fix WOULD be a deviation (making Rename see WriteBack's setReg in the same cycle, which gem5 does not do).

**Decision:** Reject the review's proposed fix. No Scoreboard spec change. Flag a cross-block documentation alignment note: CONTEXT.md line 10 and WriteBack spec lines 89/311 should clarify that "readiness-bypass" / "combinational setReg" refers to the **IQ wakeup path** (via `wakeDependents` / `wb_wake_seqnum` and the IQ's own shadow scoreboard), NOT the Rename `getReg` path (which has 1-cycle latency by design, matching gem5's `rename.tick()` before `iew.tick()` ordering).

**Proposed spec change (Scoreboard spec — clarifying note only, no behavioral change):** Add a note at the end of §4.4 to preempt future confusion:

> **Note on WriteBack→Rename latency:** `pending_wb_set` is intentionally NOT bypassed to `getReg`. WriteBack's `setReg` is asserted in `iew.tick()` which runs AFTER `rename.tick()` in the gem5 tick order (`cpu.cc:386,388`), so Rename's `getReg` in cycle N sees Writeback results from cycle N-1 (1-cycle latency). This matches gem5's behavior: `setReg` (`iew.cc:1416`) writes the vector immediately (`scoreboard.hh:127`), but Rename's `getReg` (`rename.cc:1099`) has already run earlier in the same tick. The "same-cycle wakeup→select" referenced in CONTEXT.md refers to the **IQ's** internal wakeup path (via `wakeDependents` / `wb_wake_seqnum` and the IQ's own `regScoreboard` shadow at `inst_queue.cc:1168`), NOT Rename's `getReg`. The IQ does not query the main Scoreboard (IQ spec §2.10).

**Proposed cross-block alignment (CONTEXT.md / WriteBack spec — not enforced here, flagged for main agent):**
- CONTEXT.md line 10: Clarify that "same-cycle wakeup→select" refers to the IQ scheduling path (IQ's own shadow + `wb_wake_seqnum`), not the Rename `getReg` path.
- WriteBack spec lines 89, 311: Clarify that "Same-cycle wakeup is via Scoreboard `setReg`" means the IQ's readiness tracking is updated (via `wb_wake_seqnum` → IQ `wakeDependents`), not that Rename's `getReg` sees `setReg` combinationally.

---

### Issue 2 [Low] — Lifecycle example (§4.6) has incorrect cycle-N getReg return value

**Review claim (§4.6 lines 216-237):** The lifecycle example shows `getReg(p12) → src→1 (dep)` in cycle N after `unsetReg(p12)`, which is contradictory: (a) p12 is the producer's destination, not a source the producer reads; (b) "src→1 (dep)" is self-contradictory (if src=1/ready, there is no dependency); (c) a consumer reading p12 in the same rename group should see 0 (busy) via the `pending_unset` bypass (round-2 fix), not 1.

**Validity: VALID.** The lifecycle example is confused and predates (or was not updated for) the round-2 `pending_unset` bypass fix. Specific problems:

1. **Line 234:** "Same-cycle Rename `getReg` for p12 still returns old `state_*` = 1 (read-before-write)" — this describes the pre-round-2 behavior. After the round-2 fix, if a consumer in the same rename group reads p12 as a source, `getReg(p12)` returns 0 via the `pending_unset` bypass (§3.4 lines 141-143). If no consumer reads p12 in the same group, `getReg(p12)` is not called at all (p12 is a dest, not a source for the producer).

2. **Line 235:** "the IQ reads `iqii_src_ready[]` (carried from Rename's cycle-N `getReg`, which returned 1) — but the IQ's own `regScoreboard` shadow is updated by `addToProducers` to mark p12 as a producer, registering the dependency." — If `iqii_src_ready[]=1` for p12, the IQ skips dependency registration (`inst_queue.cc:1466`: `if (!new_inst->readySrcIdx(src_reg_idx))`). The example conflates the producer's dest marking (IQ shadow marks p12 busy via `addToProducers` at `inst_queue.cc:1501,1531`) with a consumer's source readiness — these are different instructions.

3. **Diagram label "getReg(p12) → src→1 (dep)":** The "(dep)" annotation is contradictory with "1" (ready). A ready source has no dependency.

**HW adaptation assessment:** N/A — diagram/example clarity only.

**Decision:** Internal fix to Scoreboard spec §4.6. Correct the example to show a producer-consumer pair where the consumer's `getReg(p12)` returns 0 (busy) via the `pending_unset` bypass, correctly triggering dependency registration.

**Proposed spec change:** Replace the §4.6 lifecycle example (lines 216-237) with a corrected producer-consumer pair:

```
Cycle:   N        N         N+1       N+2       N+4       N+5
         │        │         │         │         │         │
Rename   │producer│consumer │         │         │         │
         │alloc   │getReg   │         │         │         │
         │dest→p12│(p12)=0  │         │         │         │
         │unsetReg│(busy,   │         │         │         │
         │(pending│ pending │         │         │         │
         │ unset) │ _unset  │         │         │         │
         │        │ bypass) │         │         │         │
SB state │p12=1   │p12=1    │p12=0    │p12=0    │p12=0    │p12=1
         │(ready) │(old,    │(commit  │(busy)   │(busy,wb │(wb setReg
         │        │ RBW for │ visible)│         │ buffered)│ committed)
         │        │ state;  │         │         │         │
         │        │ 0 via   │         │         │         │
         │        │ bypass) │         │         │         │
getReg   │        │consumer │IQ reads │         │         │IQ wakeup
(p12)    │        │src→0    │iqii_src │         │         │p12→1
         │        │(busy,   │_ready[] │         │         │(IQ shadow,
         │        │ dep)    │=0 → dep │         │         │ via
         │        │         │ reg'd   │         │         │ wb_wake_seqnum)
```

- Cycle N: Producer's `unsetReg(p12)` → `pending_unset`. Consumer (later in same rename group) calls `getReg(p12)` → returns 0 (busy) via `pending_unset` bypass (§3.4, §4.4). `readySrcIdx`=0 → dependency will be registered. Rename's `getReg` for the consumer's OTHER sources (not p12) proceeds normally.
- Cycle N+1: `@update_ff` commits `pending_unset` → `state_regScoreBoard[p12] = 0`. IQ dispatches the consumer; reads `iqii_src_ready[]=0` for p12 → IQ registers the dependency in its dependency graph (`inst_queue.cc:1466,1481`). The IQ's own `regScoreboard` shadow is also marked busy for p12 via `addToProducers` (`inst_queue.cc:1501,1531`). (The IQ does NOT call `getReg` on the main Scoreboard.)
- Cycle N+4: Writeback calls `setReg(p12)` → `pending_wb_set`; `state_*` is still `0` during N+4. WriteBack simultaneously signals IQ via `wb_wake_seqnum` (ADR 0009) — IQ's `wakeDependents` fires same cycle, walking the dependency graph and marking the consumer's source ready.
- Cycle N+5: `@update_ff` commits → main Scoreboard `state_*[p12] = 1` (for future Rename `getReg` queries). The consumer was already woken in N+4 via the IQ-internal path.

---

### Issue 3 [Low] — `NumWritePorts` description is slightly misleading

**Review claim (§7 line 331):** "1 (after priority mux) | Single committed write port per entry; 3 input sources arbitrated" is confusing. The 3 write sources (squash/unset/wb) are muxed per-entry to produce a single write-enable + write-data per bit. More accurate: 3 write ports with a per-entry priority encoder.

**Validity: VALID.** The current description "1 write port per entry" could be misread as a single physical write port, when in reality there are 3 input write sources arbitrated per-entry by a priority mux. The review's suggested description is more precise.

**HW adaptation assessment:** The review's description is more HW-accurate. A multi-write-port register file with per-entry priority encoding is the standard implementation.

**Decision:** Internal fix to Scoreboard spec §7.

**Proposed spec change:** Replace the `NumWritePorts` row (line 331) with:

| `NumWritePorts` | 3 input ports (per-entry priority mux → 1 committed write) | Per-entry priority mux across 3 write sources (squash/unset/wb). Physically implemented as 3 write ports with a per-entry priority encoder; only the highest-priority write updates the bit. Total write-port budget: up to `SquashWidth×MaxDestRegs + MaxRenameWidth×MaxDestRegs + wbWidth×MaxDestRegs` concurrent writes to different entries, with same-entry conflicts resolved by priority (§3.5, §4.5). |

---

### Issue 4 [Low] — `is_always_ready` LUT per-register vs per-class for RISC-V

**Review claim (§2.3 line 89):** The per-register ROM is correct and ISA-generic, but for RISC-V (default `serializing() = !isRenameable()`), a per-class check suffices. Only ARM requires per-misc-register granularity. The spec is "slightly over-engineered for RISC-V" and a note about the RISC-V optimization would improve conciseness.

**Validity: VALID (nit, no fix required).** The per-register ROM approach is correct and covers all ISAs. For the primary RISC-V target, all misc regs are serializing (`isAlwaysReady = true`), so the LUT is uniform per-class. The spec is not wrong — it is forward-looking.

**HW adaptation assessment:** A per-register ROM is a small LUT (NumPhysRegs bits, ~32-84 bytes per §7). For RISC-V, the ROM contents are uniform (all 1s for misc regs), so synthesis optimizes it to a per-class check automatically. No HW cost.

**Decision:** Optional note. No required fix. The per-register approach is correct and ISA-generic.

**Proposed spec change (optional):** Append to §2.3 (line 89):

> **ISA-specific note:** For RISC-V (the primary target), all misc regs are serializing (`isAlwaysReady = true`), so the LUT is uniform per-class and synthesis optimizes it to a per-class check. Only ARM (with non-serializable misc regs) exercises the per-register granularity. The per-register ROM approach is retained for ISA-generality.

---

### Issue 5 [Nit] — Missing cross-reference to WriteBack spec § number

**Review claim (WriteBack spec line 93):** The WriteBack spec references "Scoreboard_Block_Spec.md §3.7 and §4.5 for port arbitration priority," but the Scoreboard spec has no §3.7 — §3 goes from §3.6 (Reset) directly to §4 (Timing). The arbitration is in §3.5 and §4.5.

**Validity: VALID.** Confirmed: the Scoreboard spec's §3 sections are §3.1 (`unsetReg`), §3.2 (`setReg`), §3.3 (`setRegSquash`), §3.4 (`getReg`), §3.5 (Write-Port Arbitration and Commit), §3.6 (Reset). There is no §3.7. The WriteBack spec line 93 reads: `See [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) §3.7 and §4.5 for port arbitration priority.` — the §3.7 reference is stale; it should be §3.5.

This is a cross-spec reference error in the WriteBack spec, not in the Scoreboard spec itself. The Scoreboard spec's §3.5 and §4.5 are correct.

**HW adaptation assessment:** N/A — documentation reference accuracy.

**Decision:** Cross-block fix in WriteBack spec (change §3.7 to §3.5). Not a Scoreboard spec change. Flagged for main-agent awareness.

**Proposed spec change (WriteBack spec line 93):** Change:
> See [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) §3.7 and §4.5 for port arbitration priority.

to:
> See [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) §3.5 and §4.5 for port arbitration priority.

---

### Issue 6 [Low] — `pending_*` buffers as "combinational wires" — terminology

**Review claim (§2.2 line 73, §4.1 line 188):** Describing `pending_*` as "buffers" could be misinterpreted as hardware storage (FIFO/queue), when they are really combinational write-port input wires from the caller to the Scoreboard's write-port mux.

**Validity: PARTIALLY VALID.** The spec already clarifies the nature of `pending_*` in multiple places:
- §2.2 line 77-79: Type column says "combinational wire — `{valid: 1, idx: PhysRegIdWidth}`" for all three `pending_*`.
- §2.2 line 83: "Slot allocation is positional, not dynamic... Each `pending_*` slot is statically indexed by the method-call argument position... There is no runtime free-list; the caller-to-slot mapping is a fixed wiring."
- §4.1 line 188: "`pending_*` variables are **combinational wires** written by `CalleeIfcCL` methods (Layer 1) with `=` and **cleared by `@update_ff`** (Layer 5)... not state registers and not defaulted by `@update_once`."

The round-2 response (Issue 5) already established this as the canonical PyMTL3 CL pattern. The term "buffer" is a CL modeling convention (Layer 1 → Layer 5 handoff), not a hardware storage element. The spec's existing clarifications are adequate, but the §2.2 header "Pending Write Buffers" could use a parenthetical to prevent misreading.

**HW adaptation assessment:** In RTL, `pending_*` map to method-call input ports (valid + index) connected directly to the write-port arbitration logic. The spec's line 83 ("fixed wiring") correctly describes this. No HW concern.

**Decision:** Optional terminology tweak to §2.2 header. Not required — the existing clarifications are sufficient.

**Proposed spec change (optional):** Change the §2.2 header (line 71) from:

> ### 2.2 Pending Write Buffers (Layer 1 → Layer 5)

to:

> ### 2.2 Pending Write Inputs (Layer 1 → Layer 5)

And append to the §2.2 intro paragraph (line 73):

> The term "pending" reflects the CL method-call buffering (Layer 1 write → Layer 5 commit handoff), not a hardware storage buffer or FIFO. In RTL, these are simply the combinational write-port input wires from the caller.

---

### Issue 7 [Nit] — `MaxDispatchWidth` parameter is unused

**Review claim (§7 line 324):** `MaxDispatchWidth` is listed but explicitly noted as "no longer an SB read-port driver; `NumIQReadPorts = 0`." Since `NumIQReadPorts = 0`, `MaxDispatchWidth` is not consumed by the Scoreboard at all — it's a Dispatch/IQ parameter.

**Validity: VALID.** The Scoreboard does not use `MaxDispatchWidth` for any computation. `NumIQReadPorts = 0` (line 330) confirms the IQ does not query the Scoreboard. `MaxDispatchWidth` is a Dispatch/IQ parameter that leaked into the Scoreboard parameter table.

**HW adaptation assessment:** N/A — parameter table cleanup.

**Decision:** Internal cleanup to Scoreboard spec §7. Remove `MaxDispatchWidth` from the Scoreboard parameter table (it belongs in the Dispatch/IQ specs).

**Proposed spec change:** Remove the `MaxDispatchWidth` row (line 324) from the §7 parameter table. The `NumIQReadPorts = 0` row (line 330) already documents that the IQ does not drive Scoreboard read ports.

---

## Cross-Block Conflicts

### 1. CONTEXT.md / WriteBack spec ↔ Scoreboard spec — "readiness-bypass" terminology ambiguity (Issue 1, alignment not conflict)

**Context:** The review's Issue 1 claims the Scoreboard spec's lack of WriteBack→getReg bypass contradicts CONTEXT.md line 10 and WriteBack spec lines 89/311. After verification, the Scoreboard spec is CORRECT (matches gem5's `rename.tick()` before `iew.tick()` ordering at `cpu.cc:386,388`). The contradiction is terminological: CONTEXT.md and WriteBack spec use "Scoreboard `setReg` (readiness-bypass)" language that could be misread as applying to Rename's `getReg` path, when it actually refers to the IQ's internal wakeup path (via `wakeDependents` / `wb_wake_seqnum` and the IQ's own `regScoreboard` shadow at `inst_queue.cc:1168`).

**Status:** Not a conflict — the Scoreboard spec's behavior is correct and matches gem5. The alignment is in the parent/sibling docs (CONTEXT.md, WriteBack spec) to clarify terminology.

**Action:** Flag for the main agent to update CONTEXT.md line 10 and WriteBack spec lines 89/311 to explicitly scope "readiness-bypass" / "combinational setReg" to the IQ wakeup path (IQ's own shadow + `wb_wake_seqnum`), NOT the Rename `getReg` path (which has 1-cycle latency by design). No arbitration needed — this is a documentation clarification, not a design disagreement.

**C++ evidence:**
- `cpu.cc:386` — `rename.tick()` (runs before IEW)
- `cpu.cc:388` — `iew.tick()` (runs after Rename; contains `setReg` at `iew.cc:1416`)
- `inst_queue.cc:1074-1170` — `wakeDependents` uses the IQ's OWN `regScoreboard` (line 1168) and dependency graph (line 1143), NOT the main Scoreboard
- `scoreboard.hh:127` — `setReg` writes immediately, but Rename has already run earlier in the tick

### 2. WriteBack spec ↔ Scoreboard spec — stale §3.7 reference (Issue 5, trivial)

**Context:** WriteBack spec line 93 references "Scoreboard_Block_Spec.md §3.7 and §4.5" but the Scoreboard spec has no §3.7. The correct reference is §3.5 (Write-Port Arbitration and Commit).

**Status:** Not a conflict — the Scoreboard spec's §3.5 is correct. The fix is in the WriteBack spec.

**Action:** Flag for the main agent to fix WriteBack spec line 93: change "§3.7" to "§3.5".

No other cross-block conflicts found. All other issues are internal to the Scoreboard spec.

---

## Summary Table

| # | Severity | Issue | Validity | Decision | Owner |
|---|----------|-------|----------|----------|-------|
| 1 | Medium | `setReg` (WB) same-cycle bypass contradicts CONTEXT.md/WriteBack spec | **INVALID** | Reject fix; add clarifying note to Scoreboard §4.4; flag cross-block doc alignment for CONTEXT.md/WriteBack spec | Internal (note) + Cross-block (doc alignment) |
| 2 | Low | Lifecycle example §4.6 has incorrect getReg return value | **VALID** | Correct example to producer-consumer pair with `getReg(p12)→0` via `pending_unset` bypass | Internal (Scoreboard §4.6) |
| 3 | Low | `NumWritePorts` "1 per entry" description misleading | **VALID** | Clarify as 3 input ports with per-entry priority mux → 1 committed write | Internal (Scoreboard §7) |
| 4 | Low | `is_always_ready` per-register LUT vs per-class RISC-V note | **VALID (nit)** | Optional note about RISC-V per-class optimization; no required fix | Internal (Scoreboard §2.3, optional) |
| 5 | Nit | WriteBack spec references §3.7 (doesn't exist); should be §3.5 | **VALID** | Fix WriteBack spec line 93: §3.7 → §3.5 | Cross-block (WriteBack spec) |
| 6 | Low | "Pending Write Buffers" terminology may suggest hardware FIFOs | **PARTIALLY VALID** | Optional header rename + clarifying note; existing clarifications are adequate | Internal (Scoreboard §2.2, optional) |
| 7 | Nit | `MaxDispatchWidth` parameter unused by Scoreboard | **VALID** | Remove from Scoreboard §7 parameter table | Internal (Scoreboard §7) |

**Totals:** 1 Medium (INVALID — review's factual claim about gem5 tick order is wrong), 3 Low (VALID — internal fixes), 1 Low (PARTIALLY VALID — optional), 1 Low (VALID nit — optional), 1 Nit (VALID — cross-block fix). 2 cross-block documentation alignment notes (neither requires arbitration — the Scoreboard spec is correct in both cases; the alignment is in sibling/parent docs). No cross-block conflicts requiring main-agent arbitration.
