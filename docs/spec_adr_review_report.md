# CL Block Spec vs ADR Outdated Content Review

**Generated:** 2026-07-23
**Scope:** All CL block specs in `src/cpu/pyo3/docs/block_spec_cl/` cross-referenced against all ADRs in `src/cpu/pyo3/docs/changes/`.
**Method:** Three parallel reviews by area (Frontend, Control, Execute). Each spec section compared against every ADR; ADR `## Status:` checked before treating as authoritative.

## Executive Summary

| Area | Specs Reviewed | ADRs Cross-checked | Findings |
|------|----------------|--------------------|----------|
| Frontend | 7 | 10 | 5 (2 High, 3 Medium) |
| Control | 6 | 9 | 23 (12 High, 7 Medium, 2 Low) |
| Execute | 12 | 33 | 22 (8 High, 8 Medium, 6 Low) |
| **Total** | **25** | **52** | **50** |

> **Correction (2026-07-23, after user review):** H-E4 was a false positive caused by misreading ADR 0033 §10. The ADR does **NOT** move `rf_write` (PhysRegFile value write) to FU/LSQ — WriteBack keeps `rf_write`, `wb_rob_update`, `wb_fault`, `wb_csr_write`. Only `sb_setReg` (Scoreboard ready-bit) and the IQ dealloc/wakeup signal (`fu_real_complete`) move to FU/LSQ. H-E4 is reclassified from High to Medium (M-E8) and rewritten to flag the *real* missing piece: the new WriteBack→ReadOperand `bypass_query` interface that ADR 0033 §10 introduces to resolve the value-bypass hazard. The High count drops from 9 to 8; Medium rises from 7 to 8.

**Clean specs** (no outdated content): BAC, FTQ, Decode, Commit, ROB, MemDepUnit (properly deprecated).

**Dominant stale-ADR themes:**
1. **ADR o3_control 0006 (Remove FreeList Checkpoints)** — 10 findings; FreeList spec itself was updated but RenameMap and Rename specs retain stale "atomic with FreeList" references.
2. **ADR o3_execute 0033 (Global IQ ID + consumer_mask)** — 6+ findings; eliminates phys-reg-indexed dependGraph and seqnum CAM, moves `sb_setReg` (Scoreboard ready-bit) and IQ dealloc/wakeup to FU/LSQ. **WriteBack KEEPS `rf_write`** (PhysRegFile value write), `wb_rob_update`, `wb_fault`, `wb_csr_write` — see H-E4 correction note. Largest source of High-severity execute staleness.
3. **ADR o3_core 0003 (Skip I-Cache)** — 3 findings; Frontend/Fetch/ICache specs still reference I-Cache as a composed child.
4. **ADR o3_execute 0028 (Combined IQ Entry)** + **0025 (WriteBack no-CAM)** — 6 findings; eliminate `wb_wake_seqnum`, `fu_or_lsq_done_idx`, in-flight CAM.
5. **ADR o3_execute 0020 (LSQ owns re-execution, removes MemDepUnit)** — 2 High findings in `O3_Execution_Spec.md` and `IQ_Block_Spec.md`.

---

## HIGH Severity Findings (spec would mislead a fix)

### Frontend

#### H-F1 — Frontend_Block_Spec.md: ICache listed as child spec
- **Spec:** Header line 3, §9 (line 928) — lists `ICache_Block_Spec.md` as a child spec.
- **ADR:** `o3_core/adr/0003-skip-icache.md` (Accepted) — "I-Cache is NOT instantiated" in FrontendCL.
- **Type:** Direct contradiction. The §1.2 hierarchy diagram and §1.4 sub-block table were already updated (no I-Cache), but the header and §9 cross-reference list were missed.

#### H-F2 — Fetch_Block_Spec.md: ITLB translation attributed to I-Cache component
- **Spec:** §1.5 (line 79), §1.5 Note (line 114), §3.2 (line 454), §5.2 (line 994), §5.5 (line 1029) — "The I-cache handles ITLB translation internally"; "Translation faults are reported by the I-cache".
- **ADR:** `o3_core/adr/0003-skip-icache.md` (Accepted) — Fetch's `icache_req` carries VA directly to external memory system; no I-Cache component exists.
- **Type:** Direct contradiction. Interface signal names (`icache_req`, `icache_resp`) are still correct; only the claim that an I-Cache component handles ITLB is outdated.

### Control

#### H-C1 — O3_Control_Spec.md §2.4: `prevPhysReg` still listed as ROB entry field
- **Spec:** §2.4 (line 167) — `prevPhysReg | Rename | Previous physical mapping`.
- **ADR:** `o3_control/adr/0005-checkpoint-mandate-forward-replay.md` (Accepted) — `prev_phys_reg` removed; `allocated_new` flag added; commit derives prev via `arch_map[arch]`.
- **Type:** Implemented-not-reflected.

#### H-C2 — O3_Control_Spec.md §3.4: Phase 1 header still says "atomic with FreeList"
- **Spec:** §3.4 Phase 1 header (line 286) — "Checkpoint Restore (1 cycle, atomic with FreeList, same slot ID, per ADR 0003)".
- **ADR:** `o3_control/adr/0006-remove-freelist-checkpoints.md` (Accepted) — "Remove 'atomic with FreeList' from Phase 1 description."
- **Type:** Implemented-not-reflected. Internal contradiction: §3.4 step 2 (line 288) was correctly updated to say "RenameMap only", but the header was missed.

#### H-C3 — RenameMap_Block_Spec.md: 8 stale "atomic with FreeList" references
- **Spec sections:** §2.3 (lines 110, 112), §3.4 (line 195), §4.6 Phase 1 header (line 315), §4.6 Phase 1 step 2 (line 317), §4.8 (line 367), §5 (line 389), §6.3 (lines 430, 432), §8 Constraint 5 (line 479).
- **ADR:** `o3_control/adr/0006-remove-freelist-checkpoints.md` (Accepted) — FreeList no longer has checkpoints; ADR 0003's atomicity applies to RenameMap only.
- **Type:** Superseded-not-updated. The FreeList spec itself was correctly updated (says "Removed per ADR 0006"), but RenameMap retains stale cross-references asserting FreeList checkpoint save/restore exists.

#### H-C4 — Rename_Block_Spec.md §5.2: `fl_ckpt_restore` and "RenameMap/FreeList restored"
- **Spec:** §5.2 (line 626) — "Phase 1: rmap_ckpt_restore + fl_ckpt_restore (atomic, same slot) → RenameMap/FreeList restored".
- **ADR:** `o3_control/adr/0006` (Accepted) — "Phase 1 restores ONLY the RenameMap"; `fl_ckpt_restore` removed.
- **Type:** Superseded-not-updated.

### Execute

#### H-E1 — IQ_Block_Spec.md: phys-reg-indexed dependGraph described as active
- **Spec:** §2.5.6, §4.1, §4.8 — describes `dependGraph[phys_reg_flatIndex]` and shared seqnum CAM as active.
- **ADR:** `o3_execute/adr/0033-global-iqid-consumer-mask.md` (Draft, all questions resolved) — eliminates phys-reg dependGraph and seqnum CAM; replaces with global IQ ID + per-entry `consumer_mask` bitvector + counter-based wakeup.
- **Type:** Superseded-not-updated. Header ADR list references 0002/0007/0008/0009/0020/pyisa-0002 but NOT 0025, 0028, or 0033.

#### H-E2 — IQ_Block_Spec.md: `wb_wake_seqnum` and `fu_or_lsq_done_idx` still described as active interfaces
- **Spec:** §2.3, §3.2, §3.7, §3.8.
- **ADR:** `o3_execute/adr/0028-combined-iq-entry-wb-wake-destreg.md` (Accepted) supersedes with `wb_wake_destreg`; `0033` further supersedes with `fu_real_complete` direct from FU/LSQ.
- **Type:** Superseded-not-updated.

#### H-E3 — Scoreboard_Block_Spec.md: setReg caller listed as "Writeback / IEW"
- **Spec:** §1.1 (line 20), §3.2 (line 110), §4.6 (lines 245, 277), §5.2.
- **ADR:** `o3_execute/adr/0033` (resolved Draft) §10 + §15 — moves `sb_setReg` (Scoreboard ready-bit) caller to FU/LSQ; WriteBack is no longer a `sb_setReg` caller. **Note: only `sb_setReg` moves — `rf_write` (PhysRegFile value write) STAYS with WriteBack (see H-E4 correction).**
- **Type:** Implemented-not-reflected.

#### H-E4 — PhysRegFile_Block_Spec.md: missing the WriteBack→ReadOperand `bypass_query` interface (ADR 0033 §10)
- **Spec:** §2.2 (line 19), §4.2 (lines 198-200), §6.2 (lines 354-373), §7 — describe WriteBack as the PhysRegFile writer.
- **ADR:** `o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md` §10 (resolved Draft).
- **Correction note:** An earlier draft of this report falsely claimed ADR 0033 moves `rf_write` to FU/LSQ. That was a misreading. ADR 0033 §10 explicitly states WriteBack's role is "narrowed to: PhysRegFile write (`rf_write`) — the actual value, committed at cycle N+1 (buffered through WriteBack's pending WB queue)" plus `wb_rob_update`, `wb_fault`, `wb_csr_write`. Only `sb_setReg` (Scoreboard ready-bit) and the IQ dealloc/wakeup signal are moved to FU/LSQ. The PhysRegFile spec is CORRECT that WriteBack remains the writer — that is not a finding.
- **Real gap (Medium):** ADR 0033 §10 introduces a value-bypass hazard: FU/LSQ fires `sb_setReg` at cycle N (Scoreboard marks dest ready), but WriteBack's `rf_write` commits at N+1, so a consumer issuing at N+1 would read stale PhysRegFile data. The ADR resolves this by adding a new WriteBack→ReadOperand `bypass_query(phys_reg_flat) -> (hit, value)` CalleeIfcCL (CAM over WriteBack's pending-write buffer). Neither PhysRegFile_Block_Spec.md nor WriteBack_Block_Spec.md documents this new bypass interface. Downgraded from High to Medium — the spec is not wrong about ownership, just missing the new bypass requirement.
- **Type:** Implemented-not-reflected (missing interface, not wrong ownership).

#### H-E5 — IEWControl_Block_Spec.md: entire spec is STALE per ADR 0032, no banner
- **Spec:** Entire file (~820 lines) — describes IEWControl as separate active block. Grep for "STALE", "ADR 0032", "merged", "DEPRECATED" returned no matches.
- **ADR:** `o3_execute/adr/0032-iewcontrol-merged-into-iewcl.md` (Accepted) — IEWControl merged into IEWCL; spec explicitly marked STALE.
- **Type:** Implemented-not-reflected. Should add a DEPRECATED banner like MemDepUnit_Block_Spec.md correctly does.

#### H-E6 — O3_Execution_Spec.md: MemDepUnit described as active throughout
- **Spec:** §1.2 (line 27), §1.4 (line 89), §2.3 (line 133), §3.1 (lines 233, 235), §5.5 (lines 491-492).
- **ADR:** `o3_execute/adr/0020-lsq-owns-re-execution.md` (Accepted) — eliminates MemDepUnit; LSQ owns re-execution.
- **Type:** Superseded-not-updated. MemDepUnit_Block_Spec.md carries a DEPRECATED banner, but the top-level O3_Execution_Spec.md still references it as an active child.

#### H-E7 — O3_Execution_Spec.md: "Monolithic Execution (Fallback)" described as active
- **Spec:** §3.3.2 (line 253, 335), §4.2, §5.6 (line 551).
- **ADR:** `o3_execute/adr/0012-pure-compute-for-all-fu-ops.md` (Accepted) — all FU ops use pure `compute()`; monolithic fallback eliminated.
- **Type:** Superseded-not-updated.

#### H-E8 — WriteBack_Block_Spec.md: in-flight tracking CAM described as active
- **Spec:** §2.1 (line 220), §2.3, §1.3.
- **ADR:** `o3_execute/adr/0025-writeback-no-cam.md` (Accepted) — eliminates CAM; WBInfo bundle carries all metadata.
- **Type:** Superseded-not-updated.

#### H-E9 — WriteBack_Block_Spec.md: `wb_wake_seqnum` described as IQ wakeup interface
- **Spec:** §1.7 (lines 133, 140), §3.7 (lines 382-383).
- **ADR:** `o3_execute/adr/0028` (Accepted) → `wb_wake_destreg`; `0033` (resolved) → `fu_real_complete` direct. Spec has an ADR 0028 notice at §3.2 step 7 (for `new_csr_val`) but NOT at §1.7 or §3.7 for the wakeup interface.
- **Type:** Superseded-not-updated (incomplete update pass).

---

## MEDIUM Severity Findings (spec is stale but not directly misleading)

### Frontend

#### M-F1 — ICache_Block_Spec.md: Parent spec reference is stale
- **Spec:** Header line 3 — `Parent spec: Frontend_Block_Spec.md`.
- **ADR:** `o3_core/adr/0003-skip-icache.md` (Accepted) — header "no longer accurate".
- **Note:** ICache spec itself remains valid as standalone; only the parent ref is stale.

#### M-F2 — BPredUnit_Block_Spec.md §3.2: Update walk processes commitWidth entries per cycle
- **Spec:** §3.2 (line 402) — "Process up to `commitWidth` entries per cycle" + single-call while-loop pseudo-code.
- **ADR:** `cl_model_checklist_review/adr/0002-multi-cycle-history-walk-fsm.md` (Implemented) — one entry per cycle via FSM.
- **Note:** §1.2 header and §4.2 already say "multi-cycle" (consistent), but §3.2 pseudo-code is pre-ADR.

#### M-F3 — Frontend_Block_Spec.md §2.2.2: StorageManager operations as direct mutations
- **Spec:** §2.2.2 (lines 190-294) — direct mutation; "1 cycle" latency claims.
- **ADR:** `cl_model_checklist_review/adr/0004-storage-manager-pending-buffer-all.md` (Implemented) — pending-buffer-all pattern; 1 extra cycle latency.
- **Note:** Logical effect of operations is still correct; only the implementation framing is outdated.

### Control

#### M-C1 — O3_Control_Spec.md §2.1/§2.4: `prevPhysReg` in ROB walk record (line 110)
- **ADR:** `o3_control/adr/0005` (Accepted).

#### M-C2 — O3_Control_Spec.md §2.4: `rob_youngest_seqnum` missing from ROB→Commit outputs table
- **ADR:** `o3_control/adr/0001-rob-owns-youngest-seqnum.md` (Accepted). Commit §1.2 and ROB §1.7 have it; parent O3_Control §2.4 does not.

#### M-C3 — O3_Control_Spec.md §1.4: `youngestSeqNum` listed as Commit data structure
- **ADR:** `o3_control/adr/0001` (Accepted) — ROB owns it; Commit consumes as input.

#### M-C4 — RenameMap_Block_Spec.md §2.4/§4.8: old per-thread `fe_branch_confidence_high` signal name
- **ADR:** `Rename_Block_Spec.md` §1.10 (review 2026-07-05) — replaced by per-instruction `dr_inst_branch_confidence_high`.

#### M-C5 — Rename_Block_Spec.md §3.9: old per-thread confidence signal name
- **ADR:** Same as M-C4 (internal contradiction with §1.10).

#### M-C6 — Rename_Block_Spec.md §7: `NumCheckpoints` "Must equal FreeList NumCheckpoints"
- **ADR:** `o3_control/adr/0006` (Accepted) — FreeList has no checkpoints.

#### M-C7 — FreeList_Block_Spec.md §4.5: Reset step 3 references removed checkpoint storage
- **ADR:** `o3_control/adr/0006` (Accepted) — `ckpt_valid`, `ckpt_head/tail/count` removed. FreeList §3.2 itself correctly says "Removed per ADR 0006", but §4.5 reset step was not cleaned up.

### Execute

#### M-E1 — FUPool_Block_Spec.md: `ro_inst_executed`, `fu_or_lsq_done_idx`, eager-free, non-pipelined down-counter
- **Spec:** §1.2, §1.3, §1.7, §1.9, §2.5, §3.6.
- **ADRs:** 0025 (eliminates `ro_inst_executed`), 0028 (eliminates `fu_or_lsq_done_idx`), CONTEXT.md (all FUs pipelined), pyisa 0002 (lazy squash).

#### M-E2 — LSQ_Block_Spec.md: `dcache_req_retry`, `fu_or_lsq_done_idx`, MemDepUnit refs, IEWControl refs
- **Spec:** §1.5, §1.10, §3.5, §3.11, §3.12, §5.2, §5.3.
- **ADRs:** 0024 (rdy() replaces `dcache_req_retry`), 0028, 0020, 0032.

#### M-E3 — ReadOperand_Block_Spec.md: `inst_list_idx` passthrough, `ro_inst_issued` width
- **Spec:** §1.1, §1.3, §1.5.
- **ADRs:** 0028 (eliminates `inst_list_idx`), 0025 (narrows `ro_inst_issued` to `{seqnum, tid}` + WBInfo).

#### M-E4 — Dispatch_Block_Spec.md: `scheduleNonSpec` references
- **ADR:** `o3_core/adr/0006-iew-nonspecinstready-internal-fanout.md` (Accepted) — refactored to `nonSpecInstReady`.

#### M-E5 — IQ_Block_Spec.md: §3.3 mdu_wakeup, §3.5 fuSquash, §4.10 MemDepUnit sub-component
- **ADRs:** 0020 (partial update notices present), pyisa 0002 (lazy squash, no notice), 0033 (no notice).

#### M-E6 — WriteBack_Block_Spec.md §1.9: `ic_sc_complete` / `ic_sc_fault` outputs
- **ADRs:** CONTEXT.md (obsolete), 0032 (IEWControl merged).

#### M-E7 — IEW_Block_Spec.md §2.6/§3.3: unified retry mechanism, IEWControl as separate block
- **ADRs:** 0020 (eliminates unified retry), 0024, 0032.

### Low Severity (omitted for brevity — 8 findings)
6 in Execute (partial updates, acknowledged gaps, ambiguous wording), 2 in Control (TC squash listed as conceptual source in O3_Control_Spec overview).

---

## Specs With No Outdated Content

| Spec | Verification |
|------|--------------|
| BAC_Block_Spec.md | No `bac_backward_ctrl` external input; consistent with ADR 0004 |
| FTQ_Block_Spec.md | Already references `_pending_reset_state[tid]` (ADR cl_0004) |
| Decode_Block_Spec.md | §1.2 self-identifies pending rewrite; ADR cl_0003 is Deferred |
| Commit_Block_Spec.md | Correctly reflects ADRs 0001, 0002, 0005; TC squash removed |
| ROB_Block_Spec.md | Correctly reflects ADRs 0001, 0002, 0004, 0005 |
| MemDepUnit_Block_Spec.md | Properly carries DEPRECATED banner (model for IEWControl) |

---

## Cross-Cutting Observations

1. **ADR 0033 is the largest source of execute staleness.** Marked Draft (all questions resolved) but treated as live in CONTEXT.md. 6 High findings hinge on it. Recommend confirming ADR 0033 status and, if live, doing a sweep of IQ/Scoreboard/PhysRegFile/WriteBack/O3_Execution specs.

2. **IEWControl_Block_Spec.md (H-E5) is the easiest fix** — one-line DEPRECATED banner, mirroring MemDepUnit_Block_Spec.md. Should be applied immediately.

3. **O3_Execution_Spec.md propagates staleness downward.** As the top-level execute spec, its stale references to MemDepUnit (H-E6) and monolithic fallback (H-E7) give child spec readers no top-level signal these features are gone.

4. **WriteBack_Block_Spec.md has internally-inconsistent update state.** §3.2 step 7 has an ADR 0028 notice (for `new_csr_val`) but §1.7 and §3.7 (wakeup interface) lack it — suggesting an incomplete update pass.

5. **The "atomic with FreeList" pattern (H-C3) is the most repeated stale text** — 8 separate locations in RenameMap_Block_Spec.md all carry the same superseded claim. A single find-and-replace pass would fix all of them.

6. **No findings conflict with project memory.** Memory entries about ADR 0033 (FU/LSQ-owned sb_setReg, consumer_mask, fu_real_complete), ADR 0028 (Combined IQ Entry), ADR 0025 (WBInfo bundle), and ADR 0020 (no MemDepUnit) all corroborate the High-severity findings.

---

## Recommended Fix Priority

1. **IEWControl_Block_Spec.md** — add DEPRECATED banner (H-E5, 1 line)
2. **RenameMap_Block_Spec.md** — remove all "atomic with FreeList" references (H-C3, 8 locations)
3. **O3_Control_Spec.md** — fix Phase 1 header + remove `prevPhysReg` (H-C1, H-C2)
4. **Rename_Block_Spec.md** — remove `fl_ckpt_restore` from §5.2 (H-C4)
5. **O3_Execution_Spec.md** — mark MemDepUnit and monolithic fallback as removed (H-E6, H-E7)
6. **IQ_Block_Spec.md** — add ADR 0025/0028/0033 update notices (H-E1, H-E2)
7. **Scoreboard_Block_Spec.md + PhysRegFile_Block_Spec.md** — update setReg/writeReg ownership (H-E3, H-E4)
8. **WriteBack_Block_Spec.md** — complete the ADR 0025/0028 update pass (H-E8, H-E9)
9. **Frontend/Fetch/ICache specs** — remove I-Cache-as-child references (H-F1, H-F2, M-F1)

Items 1-4 are control-area and independent of ADR 0033's Draft status. Items 5-8 depend on confirming ADR 0033 is live (CONTEXT.md suggests it is).
