# Scoreboard Block — Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e/Scoreboard_Block_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/Scoreboard_Block_Spec.md`
> Evidence base: gem5 C++ (`src/cpu/o3/scoreboard.hh`, `scoreboard.cc`, `inst_queue.hh`, `inst_queue.cc`, `rename.cc`), sibling CL specs (IQ, PhysRegFile), parent `O3_Execution_Spec.md`.

## Verdict

**ACCEPT WITH FIXES.** The CL Scoreboard spec is well-structured, concise (305 lines vs gem5's 1066), and faithfully captures the cycle-level behavior of the centralized readiness tracker. The gem5 C++ Scoreboard is minimal — a `std::vector<bool> regScoreBoard` initialized all-`true` (`scoreboard.cc:40`) with `getReg`/`setReg`/`unsetReg` short-circuiting on `isAlwaysReady()` (`scoreboard.hh:97,114,134`) and no reset/arbitration/bypass in C++ (these are HW constructs added by the spec). The CL decomposition of gem5's single `setReg` into `setReg` (writeback) + `setRegSquash` (squash recovery, with same-cycle bypass) is a correct and well-motivated CL refinement — gem5 uses the same `setReg` for both paths (`rename.cc:976` calls `scoreboard->setReg(hb_it->newPhysReg)` during squash recovery), and only the squash-recovery path needs same-cycle forwarding to Rename's `renameSrcRegs` `getReg`.

The only **Major** finding (Issue 1) is a cross-block consistency conflict with the IQ spec over the `getReg` caller relationship; this is **flagged for main-agent arbitration** and is not unilaterally resolvable. All other findings are Minor/Nit and are cleanly resolvable within the Scoreboard spec. The recommended fixes are concrete and localized.

---

## Issue-by-Issue Analysis

### Issue 1: IQ `getReg` caller inconsistency (Major — CROSS-BLOCK, flagged for arbitration)
- **Review claim**: CL SB §1.2 lists "IQ (dispatch-time init)" as a definite `getReg` caller with bandwidth `MaxDispatchWidth × MaxSrcRegs`, but the sibling IQ CL spec §2.10 states the IQ does **not** query the main Scoreboard (it uses Rename-initiated propagation via `iqii_src_ready[]`). The two specs disagree on whether the IQ→Scoreboard dispatch query exists.
- **Validity**: **Valid.** The IQ spec's view matches gem5 C++; the SB spec's §1.2 is incorrect.
  - The IQ C++ has its **own internal** `regScoreboard` (`src/cpu/o3/inst_queue.hh:533`), explicitly documented as *"a secondary scoreboard, and should pretty much mirror the scoreboard that exists in the rename map."*
  - `inst_queue.cc:1475` checks `regScoreboard[src_reg->flatIndex()]` (the IQ shadow) inside `addToDependents` — **not** the main Scoreboard.
  - `inst_queue.cc:1466` reads `new_inst->readySrcIdx(src_reg_idx)` for the initial readiness snapshot. This snapshot is populated by **Rename**, not by the IQ: `rename.cc:1099` calls `scoreboard->getReg(renamed_reg)` and `rename.cc:1106` calls `inst->markSrcRegReady(src_idx)`.
  - The IQ never holds a `Scoreboard*` and never calls `Scoreboard::getReg()` anywhere in `inst_queue.hh`/`inst_queue.cc` (Grep confirms only the internal `regScoreboard` references).
  - Therefore the IQ→Scoreboard `getReg` interface does **not** exist in gem5. Rename is the sole `getReg` caller for source-readiness; it propagates the result into the inst's `readySrcIdx[]` (CL's `iqii_src_ready[]`), which the IQ consumes.
- **HW adaptation assessment**: The IQ spec's model (per-IQ-entry shadow + Rename-propagated `iqii_src_ready[]`) is **more HW-friendly** than the SB spec's implied model (IQ combinational query of the central Scoreboard at dispatch). Rationale: (a) it avoids a wide `MaxDispatchWidth × MaxSrcRegs` combinational read-port fanout into the central Scoreboard bit-array on the dispatch critical path; (b) the IQ shadow is a small local structure updated only by `addToProducers`/`wakeDependents` (set/clear one bit per producer event), with no per-dispatch query traffic to a shared structure; (c) it matches the established O3 convention of a "wake CAM + ready-bit shadow" inside the scheduler. This is exactly the design gem5 chose.
- **Recommendation**: **Flag for main-agent arbitration.** Recommend the Scoreboard spec be revised to match the IQ spec (Option C: IQ is **not** a `getReg` caller). This requires editing SB §1.2, §1 intro, §2.2, §3.4, §4.6, and §7 (`NumIQReadPorts`), plus aligning the parent `O3_Execution_Spec.md` §2.7 Operations table (which also lists "IQ" as a `getReg` caller). See Cross-Block Conflicts §1 below.
- **Proposed spec change**: See Cross-Block Conflicts section — not unilaterally applied.

### Issue 2: §4.6 lifecycle diagram contradicts its own text (Minor)
- **Review claim**: The "SB state" row shows `p12=1` at cycle N+4 labeled "(wb setReg committed)", but the bullet text says `state_*` = 1 in N+5. Per §4.3 registered-write semantics, `setReg` in N+4 buffers to `pending_wb_set` and commits at the N+4→N+5 edge, so `state_*` is still `0` during N+4.
- **Validity**: **Valid.** Evidence: the CL spec's own §4.1 states `@update_ff` runs first (commits previous cycle's `pending_*`), then flip, then Layer 1 methods are callable — so a `setReg` call in cycle N+4 writes `pending_wb_set` in N+4 and is committed at the N+4→N+5 edge, becoming visible via `state_*` only in N+5. The bullet at line 218 explicitly says "committed at edge → `state_*` = 1 in N+5", contradicting the N+4 cell. The C++ has no such timing (single-tick `setReg` writes the vector directly), so this is purely an internal CL-spec diagram error.
- **HW adaptation assessment**: The registered-write semantics (§4.3) are a correct and HW-friendly refinement of gem5's instantaneous `setReg` — a registered bit-array with per-entry write-enable is the natural RTL implementation. The diagram simply fails to reflect the spec's own stated semantics.
- **Recommendation**: **Fix the diagram** (internal to Scoreboard). Keep the "IQ wakeup p12→1" at N+4 in the `getReg` row — that is correct because IQ wakeup is driven by IEW `wakeDependents` on the IQ shadow, not by the SB `state_*` value.
- **Proposed spec change**: Replace the §4.6 diagram and add an N+5 column:
  ```
  Cycle:   N-1      N         N+1       N+2        N+4         N+5
           │        │         │         │          │           │
  Rename   │        │alloc    │         │          │           │
           │        │dest→p12 │         │          │           │
           │        │unsetReg │         │          │           │
           │        │(pending)│         │          │           │
  SB state │p12=1   │p12=1    │p12=0    │p12=0     │p12=0       │p12=1
           │(ready) │(old,    │(commit  │(busy)    │(busy, wb   │(wb setReg
           │        │ RBW)    │ visible)│          │ buffered)  │ committed)
  getReg   │        │Rename   │IQ query │          │            │
  (p12)    │        │src→1    │p12→0    │          │            │IQ wakeup
           │        │(dep)    │(init    │          │            │p12→1
           │        │         │ deps)   │          │            │(IQ shadow)
  ```
  And update the N+4 bullet to: "Cycle N+4: Writeback calls `setReg(p12)` → `pending_wb_set`; `state_*` still `0` during N+4. Cycle N+5: `@update_ff` commits → `state_*` = 1. IQ wakeup (driven by IEW `wakeDependents` on the IQ shadow, not the Scoreboard) fires in N+4."

### Issue 3: SMT considerations not covered (Minor)
- **Review claim**: gem5 §2.8 documents the Scoreboard as shared across threads with producer-side `tid` muxing; the CL spec is silent on SMT.
- **Validity**: **Valid.** Evidence: the gem5 C++ `Scoreboard` class (`scoreboard.hh:66-150`) has no `tid` member, no per-thread state, and operates solely on `flatIndex()`. `regScoreBoard` is a single flat vector (`scoreboard.hh:75`). All `tid` muxing happens at the producer side (Rename per-thread, IEW per-thread). The IQ CL spec carries per-thread state (`state_count[tid]`, etc.), so the asymmetry is real but reflects the underlying hardware reality.
- **HW adaptation assessment**: Thread-agnostic flat indexing is the correct HW design — the readiness bit-array is a shared structure, and thread isolation is provided by disjoint physical-register assignments (per-thread RenameMaps), not by scoreboard partitioning. The omission is a documentation gap, not a correctness gap.
- **Recommendation**: **Add a one-line note** to §1 (intro) or §2.1.
- **Proposed spec change**: Append to §2.1 (after the all-`1` invariant paragraph):
  > **SMT:** The Scoreboard is a thread-agnostic shared structure. It carries no per-thread state; all `tid` muxing happens at the producer side (Rename/IEW issue per-thread `unsetReg`/`setReg` calls). Thread isolation is provided by disjoint physical-register assignments across per-thread RenameMaps, not by scoreboard partitioning.

### Issue 4: Drain handshake protocol only briefly mentioned (Minor)
- **Review claim**: §1.3 says "The pipeline must be fully drained first" but does not describe the `pipeline_drained` handshake (gem5 §2.7.2).
- **Validity**: **Valid.** Evidence: the gem5 C++ `Scoreboard` has **no reset method at all** (no `reset()`, no destructor-driven reset) — `regScoreBoard` is constructed once all-`true` (`scoreboard.cc:40`) and never bulk-reset. The `sb_reset_valid`/`s.reset` pulse and the drain handshake are HW constructs added by the CL spec (legitimately, for RTL feasibility). Since the C++ has no handshake to cite, the spec's brief note is adequate for CL, but a cross-reference improves traceability.
- **HW adaptation assessment**: Adding an explicit reset pulse is a sensible HW construct (a registered bit-array needs a clear/init path). The drain precondition is correct HW practice (avoid clobbering in-flight writes).
- **Recommendation**: **Add a cross-reference** to the CPU control block spec; no detailed handshake needed in the SB spec.
- **Proposed spec change**: Append to §1.3:
  > The drain precondition and `pipeline_drained` → `sb_reset_valid` ordering are defined by the CPU control block (see `O3_Control_Spec.md`); the Scoreboard only requires that the pipeline be fully drained (no in-flight `pending_*` writes) before `sb_reset_valid` is pulsed.

### Issue 5: "Allocate next free pending_* slot" pseudocode ambiguity (Minor)
- **Review claim**: §3.1–3.3 use `<allocate next free pending_* slot for this cycle>`, which could imply a runtime allocator for RTL.
- **Validity**: **Valid.** Evidence: the gem5 C++ `setReg`/`unsetReg` take a single `PhysRegIdPtr` and write the vector directly (`scoreboard.hh:127,147`) — there is no slot concept at all. The `pending_*` buffers are a CL/RTL construct for registered commit. For RTL, the slot indexing must be deterministic and positional.
- **HW adaptation assessment**: The `pending_*` buffers are a correct HW refinement (decouple Layer-1 method calls from Layer-5 commit). But "allocate next free" is misleading — a free-list implies runtime search, which is not synthesizable-friendly for a wide vectorized interface.
- **Recommendation**: **Clarify positional allocation** (internal to Scoreboard).
- **Proposed spec change**: In §2.2, add after the table:
  > **Slot allocation is positional, not dynamic.** Each `pending_*` slot is statically indexed by the method-call argument position: for an `unsetReg` call from Rename instruction `i` (`0..MaxRenameWidth-1`) destination `d` (`0..MaxDestRegs-1`), the slot index is `i * MaxDestRegs + d`. Same for `pending_wb_set` (`wb_slot * MaxDestRegs + d`), `pending_sq_set` (`sq_slot * MaxDestRegs + d`). There is no runtime free-list; the caller-to-slot mapping is a fixed wiring.
  And update §3.1–3.3 pseudocode comments to: `slot = call_arg_index * MaxDestRegs + dest_idx  # positional`.

### Issue 6: §6 per-entry FSM diagram `setRegSquash` arrow muddled (Minor)
- **Review claim**: The `└──setRegSquash(p)────┘` arrow appears to originate under `ready` and terminate under `busy`, suggesting a ready→busy transition — the opposite of the intended busy→ready squash-recovery reversal.
- **Validity**: **Valid.** Evidence: the gem5/CL semantics are unambiguous — `setRegSquash` reverses an allocation (busy→ready), restoring the prior ready state. The diagram's arrow direction visually contradicts this. The C++ has only `setReg` (used for both paths, `rename.cc:976`), so the issue is purely in the CL spec's ASCII art.
- **HW adaptation assessment**: N/A (diagram clarity only).
- **Recommendation**: **Redraw the diagram** so `setRegSquash` visibly originates at `busy(0)` and points to `ready(1)`.
- **Proposed spec change**: Replace the §6 ASCII art with:
  ```
                 unsetReg(p)
                    │
                    ▼
    ┌──────────────────────────────┐
    │  ready (1)                busy (0) │
    │      ▲                       │      │
    │      │                       │      │
    │   setReg(p)                  │      │
    │      ▲                       │      │
    │      │                       │      │
    │      └──setRegSquash(p)──────┘      │
    │         (squash recovery:           │
    │          busy → ready reversal)     │
    │                                     │
    │  getReg→1         getReg→0          │
    └──────────────────────────────┘
  ```
  Here `setReg(p)` and `setRegSquash(p)` both terminate at `ready(1)` (both are busy→ready transitions); `unsetReg(p)` is the only ready→busy transition. This matches the intent and gem5 §2.2.4.

### Issue 7: `state_regScoreBoard` vs `state_regScoreboard` casing mismatch (Nit — CROSS-BLOCK, minor)
- **Review claim**: CL SB §2.1 uses `state_regScoreBoard` (capital B); CL IQ §3.2 uses `state_regScoreboard` (lowercase b). Different structures, no functional conflict, but inconsistent casing.
- **Validity**: **Valid.** Evidence: gem5 C++ uses `regScoreBoard` (capital B) for **both** the main Scoreboard (`src/cpu/o3/scoreboard.hh:75`) and the IQ shadow (`src/cpu/o3/inst_queue.hh:533`) — the same identifier. The CL SB spec matches gem5's casing; the CL IQ spec diverges to lowercase.
- **HW adaptation assessment**: N/A (naming only). The two are distinct storage structures (central SB vs IQ-internal shadow), so a deliberate rename could be justified, but gem5's precedent is to use the same name.
- **Recommendation**: **Align the IQ spec to `state_regScoreBoard`** (capital B) to match gem5 and the SB spec. This is an IQ-spec edit, so it requires IQ-spec cooperation; it is trivial enough to recommend directly rather than flag for formal arbitration. If the IQ spec deliberately wants to distinguish the shadow, it should use a clearly different name (e.g., `state_iq_regScoreBoard`) rather than differing only by case.
- **Proposed spec change**: N/A for the SB spec (it already matches gem5). Recommend the IQ spec §3.2 rename `state_regScoreboard` → `state_regScoreBoard` (or `state_iq_regScoreBoard` for clarity).

### Issue 8: §4.5 / §6 redundancy (Nit)
- **Review claim**: §4.5 restates the arbitration priority from §3.5; §6 restates the per-entry state machine from §3.5/§5.1.
- **Validity**: **Valid.** Both sections restate prior content.
- **HW adaptation assessment**: N/A. The redundancy aids readability (a reader landing on §4 Timing or §6 FSM gets a self-contained summary).
- **Recommendation**: **Keep as-is** (optional cross-references only). The redundancy is mild and improves usability; not worth churning the spec.
- **Proposed spec change** (optional): In §4.5, prepend "_(Restates §3.5 priority for the timing discussion.)_". In §6, prepend "_(Per-entry view of §3.5/§5.1.)_".

### Issue 9: Bypass CAM cost / critical-path guidance absent (Nit)
- **Review claim**: §3.4/§4.4 specify the bypass OR but do not quantify the CAM cost or give width-dependent implementation strategies (gem5 §4.4 has detailed tables).
- **Validity**: **Valid.** The bypass is `OR_j(pending_sq_set[j].valid && pending_sq_set[j].phys_reg == phys_reg)` over `SquashWidth × MaxDestRegs` slots, fanned out across `MaxRenameWidth × MaxSrcRegs` `getReg` calls — a CAM of size `(SquashWidth × MaxDestRegs) × (MaxRenameWidth × MaxSrcRegs)` comparators. gem5 §4.4 quantifies this.
- **HW adaptation assessment**: For a CL spec, omitting gate-level CAM cost is appropriate (CL is cycle-level, not gate-level). The spec correctly captures the *cycle* behavior (same-cycle bypass via `pending_sq_set` OR). A pointer to the gem5 spec for RTL teams is sufficient.
- **Recommendation**: **Add a one-line pointer** (optional).
- **Proposed spec change**: Append to §4.4:
  > **RTL cost note:** The bypass implements a CAM of `(SquashWidth × MaxDestRegs) × (MaxRenameWidth × MaxSrcRegs)` equality comparators ORed per `getReg` port. For width-dependent implementation strategies (full CAM ≤4-wide, partitioned 6-wide, speculative ≥8-wide), see the gem5 reference spec §4.4.

### Issue 10: WAW hazard query thinly covered (Minor — from Coverage §1 prose)
- **Review claim**: §1.2 mentions `getReg` is used "to detect WAW hazards on non-serializing misc regs" and §7's `NumRenameReadPorts` includes `+ WAW: × MaxDestRegs`, but the WAW-specific behavior (serialize-before-rename when the previous dest misc reg is still busy) is not described.
- **Validity**: **Valid.** Evidence: `src/cpu/o3/rename.cc:1195-1201` shows the WAW-hazard check: for a `MiscRegClass` dest that is `!isAlwaysReady()`, if `!scoreboard->getReg(map->lookup(flat_reg))`, Rename calls `inst->setSerializeBefore()` and returns. This is a `getReg` caller in Rename (not the IQ), and the serialize-before logic lives in Rename.
- **HW adaptation assessment**: The SB spec correctly scopes this out (WAW handling logic lives in Rename). The port-count impact (`+ WAW: × MaxDestRegs`) is correctly noted in §7. A one-line cross-reference improves traceability.
- **Recommendation**: **Add a one-line note** to §1.2 (internal to Scoreboard).
- **Proposed spec change**: Append to the §1.2 `getReg` Description cell or add a note below the table:
  > **WAW hazard (Rename-only caller):** For non-serializing misc dest regs, Rename calls `getReg(prev_dest)` and, if busy, marks the instruction `serializeBefore` (see Rename spec). This is the source of the `+ WAW: × MaxDestRegs` term in `NumRenameReadPorts` (§7). The Scoreboard itself performs no WAW logic.

### Issue 11: Backward control bus indirect effects not covered (Minor — arguably out of scope)
- **Review claim**: gem5 §3.9 documents how `bc_rename_squash`/`bc_iew_squash` indirectly affect the Scoreboard via the producer stages. The CL spec omits this.
- **Validity**: **Valid** but out of scope. Evidence: the gem5 C++ `Scoreboard` has **no** backward-bus interface whatsoever — it has no `tid` member, no squash input, no drain signal beyond the spec-added `sb_reset_valid`. All squash effects reach the Scoreboard through Rename's `setRegSquash` calls (`rename.cc:976`) and through Writeback's `setReg`/`unsetReg`. The CL spec correctly captures these via the existing `setRegSquash`/`setReg`/`unsetReg` interfaces.
- **HW adaptation assessment**: The omission is correct HW scoping — the Scoreboard is a passive callee; backward-bus effects are entirely mediated by the producer stages. Adding backward-bus detail to the SB spec would be an unnecessary leak of control logic into a storage block.
- **Recommendation**: **Keep as-is** (optionally add a one-line note that all control effects are mediated by producers).
- **Proposed spec change** (optional): Append to §1 intro:
  > The Scoreboard has no direct backward-control-bus interface. All squash/drain effects are mediated by the producer stages (Rename issues `setRegSquash`/`unsetReg`; Writeback issues `setReg`; CPU control issues `sb_reset_valid`).

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1: IQ `getReg` caller relationship
- **Scoreboard view**: CL SB §1.2 lists "IQ (dispatch-time init)" as a **definite** `getReg` caller with bandwidth `MaxDispatchWidth × MaxSrcRegs`. §1 intro says the Scoreboard is "the authoritative source queried at dispatch time to initialize [the IQ] shadow." §2.2/§3.4/§4.6 imply IQ reads `pending_sq_set`/`state_*` at dispatch. §7 lists `NumIQReadPorts = MaxDispatchWidth × MaxSrcRegs` (with a parenthetical "0 if Rename-initiated propagation is used"). The parent `O3_Execution_Spec.md` §2.7 Operations table also lists "IQ" as a `getReg` caller. Net: the SB spec (and parent) present the IQ→SB `getReg` query as unconditional.
- **IQ view**: CL IQ §2.10 explicitly states: *"The IQ does **not** query the main Scoreboard on the scheduling critical path. Initial readiness comes from Rename via `iqii_src_ready[]`; subsequent readiness changes are tracked by the IQ-internal `regScoreboard` (Section 3.2)."* IQ §3.2 confirms the IQ maintains its own shadow (`state_regScoreboard`, init all-`0`, set at `wakeDependents`, cleared at `addToProducers`, no squash rollback). IQ §4.2 `addToDependents` consults `state_regScoreboard[inst.phys_src_reg[i]]` (the IQ shadow), not the main SB. Net: the IQ spec presents the IQ→SB `getReg` query as non-existent (Option C: Rename-initiated propagation).
- **gem5 C++ behavior**: The IQ spec is correct; the SB spec is wrong.
  - `src/cpu/o3/inst_queue.hh:527-533`: IQ declares its own `std::vector<bool> regScoreboard`, documented as *"a secondary scoreboard, and should pretty much mirror the scoreboard that exists in the rename map."*
  - `src/cpu/o3/inst_queue.cc:1475`: `addToDependents` checks `regScoreboard[src_reg->flatIndex()]` (the IQ shadow) — **not** the main Scoreboard.
  - `src/cpu/o3/inst_queue.cc:1466`: IQ reads `new_inst->readySrcIdx(src_reg_idx)` for the initial snapshot.
  - `src/cpu/o3/rename.cc:1099-1106`: Rename calls `scoreboard->getReg(renamed_reg)` and, if ready, `inst->markSrcRegReady(src_idx)` — this populates `readySrcIdx[]` (CL's `iqii_src_ready[]`).
  - `src/cpu/o3/inst_queue.cc:1168` and `:1531`: IQ's own `regScoreboard` is set `true` at `wakeDependents` and `false` at `addToProducers`.
  - `inst_queue.hh`/`inst_queue.cc` contain **zero** references to the main `Scoreboard` class (Grep confirms).
- **HW-friendliness analysis**:
  - **IQ spec (Option C — Rename-initiated propagation, per-IQ-entry shadow)**: Initial readiness is sourced from the central Scoreboard **once**, by Rename, at rename time (cycle N), and carried in the inst bundle (`iqii_src_ready[]`) into the IQ at dispatch (cycle N+1). Subsequent readiness transitions are tracked by the IQ-internal shadow, updated only by producer events (`addToProducers` clears; `wakeDependents` sets). **Pros**: (a) no wide combinational read-port fanout into the central SB bit-array on the dispatch critical path; (b) the IQ shadow is a small local structure with one bit-update per producer event, no per-dispatch query traffic to a shared structure; (c) matches the established O3 "wake CAM + ready-bit shadow" scheduler convention; (d) decouples IQ scheduling from SB read-port bandwidth, allowing the SB to be sized purely for Rename/Writeback needs. **Cons**: (a) requires Rename to perform the `getReg` query (which it does anyway for its own source-readiness marking — `rename.cc:1099` — so this is free); (b) the IQ shadow can transiently diverge from the central SB (acceptable — gem5 relies on convergence via `wakeDependents`/re-allocation).
  - **SB spec implied (IQ direct query of central SB at dispatch)**: The IQ would issue `MaxDispatchWidth × MaxSrcRegs` combinational `getReg` queries into the central SB at dispatch time. **Pros**: single source of truth (no shadow divergence). **Cons**: (a) wide combinational read-port fanout into the central SB on the dispatch critical path — expensive for wide machines (e.g., 8-wide × 4 srcs = 32 read ports into a 256–512-entry bit-array); (b) creates a long combinational path (SB read → IQ dep-graph insert → ready-queue update) that must fit in one cycle; (c) contradicts gem5's actual design and the IQ CL spec's registered-select model (§5.1), which deliberately splits wakeup from select across the `@update_ff`/`@update_once` boundary for RTL feasibility.
- **Recommendation**: **The IQ spec's proposal (Option C) is more HW-friendly and matches gem5 C++.** The Scoreboard spec should be revised to remove the IQ as a `getReg` caller. Concretely (to be applied by the main agent after arbitration):
  1. **SB §1.2**: Remove "IQ (dispatch-time init)" from the `getReg` Caller column; the sole `getReg` caller is Rename (source readiness + WAW hazard). Update the Bandwidth column to drop the `+ MaxDispatchWidth × MaxSrcRegs` (IQ) term.
  2. **SB §1 intro**: Revise "the Scoreboard is the authoritative source queried at dispatch time to initialize that shadow" → "the Scoreboard is the authoritative source **queried by Rename** to initialize the IQ's per-source readiness bits (`iqii_src_ready[]`), which the IQ carries into its dispatch-time dependency initialization. The IQ does not query the Scoreboard directly (see IQ spec §2.10)."
  3. **SB §2.2**: No structural change (the `pending_*` buffers are unaffected), but clarify that `getReg` callers are Rename-only.
  4. **SB §3.4 / §4.4 / §4.6**: These already describe `getReg` behavior generically; no functional change, but ensure no prose implies an IQ caller. The §4.6 lifecycle "IQ query p12→0 (init deps)" at N+1 should be clarified as "IQ reads `iqii_src_ready[]` (populated by Rename's cycle-N `getReg`)" — the timing is unaffected (Rename `getReg` in N → IQ dispatch in N+1).
  5. **SB §7**: Change `NumIQReadPorts` row to "`0` (IQ uses Rename-propagated `iqii_src_ready[]`; see IQ spec §2.10). The `MaxDispatchWidth × MaxSrcRegs` term is **not** instantiated." Drop the conditional "(0 if Rename-initiated propagation is used)" — make it unconditional.
  6. **Parent `O3_Execution_Spec.md` §2.7**: Update the Operations table `getReg` row Caller cell from "Rename, IQ" to "Rename (source readiness + WAW hazard; result propagated to IQ via `iqii_src_ready[]`)". The §2.7 prose already notes "The Rename queries could be routed through the IQ's shadow copy if desired" — strengthen this to state that the CL model adopts this routing.
- **Owner**: Main-agent arbitration (edits span SB spec + parent O3_Execution_Spec; IQ spec is already correct).

---

## Summary Table

| Issue | Severity | Validity | Action | Owner |
|-------|----------|----------|--------|-------|
| 1. IQ `getReg` caller inconsistency (§1.2 vs IQ §2.10) | Major | Valid — IQ spec matches gem5 (`inst_queue.hh:533`, `inst_queue.cc:1475`, `rename.cc:1099`); SB §1.2 is wrong | Flag for arbitration; recommend SB adopt Option C (IQ not a caller) | Main-agent (SB + parent spec) |
| 2. §4.6 lifecycle diagram contradicts text | Minor | Valid — contradicts §4.3/§4.1 registered-write semantics | Fix diagram: `p12=0` at N+4, add N+5 `p12=1` | Scoreboard |
| 3. SMT not covered | Minor | Valid — C++ SB is thread-agnostic (`scoreboard.hh:75`, no `tid`) | Add one-line SMT note to §2.1 | Scoreboard |
| 4. Drain handshake briefly mentioned | Minor | Valid — C++ has no reset method; spec-added HW construct | Add cross-reference to O3_Control_Spec | Scoreboard |
| 5. "Allocate next free slot" ambiguity | Minor | Valid — C++ has no slot concept; RTL needs positional indexing | Clarify positional allocation in §2.2/§3.1–3.3 | Scoreboard |
| 6. §6 FSM diagram `setRegSquash` arrow muddled | Minor | Valid — contradicts busy→ready squash-recovery semantics | Redraw diagram | Scoreboard |
| 7. `state_regScoreBoard` vs `state_regScoreboard` casing | Nit | Valid — gem5 uses `regScoreBoard` (capital B) for both (`scoreboard.hh:75`, `inst_queue.hh:533`) | Recommend IQ spec rename to `state_regScoreBoard` | IQ (trivial; not formal arbitration) |
| 8. §4.5/§6 redundancy | Nit | Valid — restates §3.5/§5.1 | Keep; optional cross-reference | Scoreboard (optional) |
| 9. Bypass CAM cost absent | Nit | Valid — gem5 §4.4 quantifies; CL spec omits (acceptable) | Add one-line pointer to gem5 §4.4 | Scoreboard (optional) |
| 10. WAW hazard query thinly covered | Minor | Valid — `rename.cc:1195-1201` shows serialize-before on busy misc dest | Add one-line note + cross-reference to Rename spec | Scoreboard |
| 11. Backward control bus indirect effects | Minor (out of scope) | Valid — C++ SB has no backward-bus interface | Keep as-is; optional one-line note | Scoreboard (optional) |

**Aggregate:** All issues except #1 are cleanly resolvable within the Scoreboard spec (or are trivial IQ-spec naming edits). Issue #1 (IQ `getReg` caller) is the only true cross-block conflict and is flagged for main-agent arbitration; the evidence and HW-friendliness analysis both favor the IQ spec's Option C (Rename-initiated propagation), which is what gem5 C++ actually implements.
