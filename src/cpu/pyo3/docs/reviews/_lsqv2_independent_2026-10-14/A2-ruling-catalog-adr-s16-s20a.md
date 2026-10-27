# A2 — Machine-checkable RULING CATALOG: ADR 0043, lines 179–258 (§16, §17, §18, §19, §20a)

Unit: **A2** (independent review, 2026-10-14). Scope: ADR
`src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
lines **179–258** only (§16 `[g-*]` batches 1–2, §17 `[g-*]` batches 3–4 + singletons,
§18 three architect rulings, §19 two final rulings, §20 bullets 1–25 = M1–M6 + the id-less
reconciliation bullets).

Authoritative sources used: ADR 0043 (the range above) and, for file-name resolution only,
the directory listing of `src/cpu/pyo3/docs/block_spec_cl/`. **No pre-existing review,
audit or status document was read** (independence constraint).

---

## 0. Conventions used by this catalog

### 0.1 Home alias map (ADR token → spec file)

| ADR token | alias (file stem under `block_spec_cl/`) |
|---|---|
| Block | `LSQv2_Block_Spec.md` |
| Parent / parent | `LSQv2_LSQParentCL_SubBlock_Spec.md` |
| PSQ | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` |
| VSQ | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` |
| LRQ | `LSQv2_LoadQueueReplay_SubBlock_Spec.md` |
| RAR | `LSQv2_LoadQueueRAR_SubBlock_Spec.md` |
| RAW | `LSQv2_LoadQueueRAW_SubBlock_Spec.md` |
| LoadUnit | `LSQv2_LoadUnit_SubBlock_Spec.md` |
| StoreUnit | `LSQv2_StoreUnit_SubBlock_Spec.md` |
| VLQ | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` |
| MergeBuffer | `LSQv2_MergeBuffer_SubBlock_Spec.md` |
| VectorLSQ | `LSQv2_VectorLSQ_SubBlock_Spec.md` |
| StoreSetCL | `LSQv2_StoreSetCL_SubBlock_Spec.md` |
| LQSupport | `LSQv2_LQSupport_SubBlock_Spec.md` |
| TB | `LSQv2_TestbenchInjection_Spec.md` |

Non-LSQv2 (outside the alias set — flagged inline): `DTLBProbeCL_SubBlock_Spec.md`,
`IQ_Block_Spec.md`, `ReadOperand_Block_Spec.md`, `WriteBack_Block_Spec.md`,
`Rename_Block_Spec.md` (cited text only).

### 0.2 `must:` vs `should:` split rule

- §16/§17/§18/§19: the `Homes:` clause is a flat list whose separators are `·`; the ADR
  states **no priority tier**, so every listed home is recorded as `must:` and `should:`
  is recorded as `(none stated)`.
- §20: every bullet has the shape `Homes: <primary>. · <secondary>` or
  `Homes: <primary> · <secondary>`. I read the list **before** the period/`·` break as
  `must:` and the list **after** it as `should:` (the ADR's own phrasing for the tail is
  "plus …", "· <files>", "· Plus the id-less §20 bullets …"). Where the ADR appends
  `NOT a dependent: X`, X is recorded as excluded (not a home).
- Where the ADR's `Homes:` clause is missing, malformed, or points at the ADR itself,
  that is flagged in the entry and repeated in the "suspect Homes" list.

### 0.3 Closure-status notation

Each `[g-*]` entry records `Status:` = one of **RULED** (ADR says "RULED"), **STATED**
(ADR mandates but does not use the word RULED), **CLOSED** (ADR says "Closes `g-x`"),
**TOMBSTONED**, **STRUCK**, or **SILENT** (no closure statement found in the range).

---

## RC-A2-01 — the PSQ→VSQ drained fact gets its own parent W-row (`g-P5`)
- **Source**: ADR 0043 §16 `g-P5`
- **Line**: 183
- **Mandate**: Add a NEW parent W-row **`PSQ → VSQ: uop_drained(tid, vsq_id)`**, fired by the PSQ's drain pop (the same event that frees the credit and advances the drain frontier). It must be an **event edge, not a combinational read** (matches R4 "FREE is a distinct event") and must be **monotone**. Without it the VSQ FREE/DEALLOC cannot settle and the ROB-head walk wedges (the F1-A failure G-3 exists to prevent). `[g-dealloc-source]`'s residual is the same event.
- **Key identifiers**: `uop_drained(tid, vsq_id)`, `[g-dealloc-source]`, `G-3`, "SETTLED"
- **Homes**: `must:` LSQv2_LSQParentCL §1.2b/§3.4 · LSQv2_PhysicalStoreQueue §3.5/§3.8/§7 · LSQv2_VirtualStoreQueue §1.2/§2/§3.2 · Block §8 · LSQv2_StoreSetCL §1.1/§7.1. `should:` (none stated)
- **Status**: RULED (ADR: "**RULED:** add a parent W-row …")
- **asserts**: none
- **Check hint**: LSQv2_LSQParentCL §1.2b W-row table → literal `uop_drained`; LSQv2_VirtualStoreQueue §3.2 #1a → `uop_drained`.

## RC-A2-02 — the pacing pair: 1 cflow/cycle per pipeline + `alloc_width = MaxFlowNum` (`g-1` / `g-P6`)
- **Source**: ADR 0043 §16 `g-1` / `g-P6` (recorded lower-case `g-1`, `g-P6`)
- **Line**: 184
- **Mandate**: cflow generation is paced at **1 cflow/cycle per pipeline** — `FlowIssueRate = 1` stays as the generation pacer; the LRQ FreeList `alloc_width = MaxFlowNum` (one uop's whole set reserved atomically, `free_count ≥ k` with `k ≤ the generation width`); LQSupport's `alloc_width = MaxFlowNum`. One ruling moves all three sites; it closes I12's no-cycle argument's only unproven premise.
- **Key identifiers**: `FlowIssueRate = 1`, `alloc_width`, `MaxFlowNum`, `free_count ≥ k`, `I12`
- **Homes**: `must:` Block §2.3/§7 · LSQv2_LQSupport §1.1/§3.5 · LSQv2_LoadQueueReplay §1.1/§7/§8 · LSQv2_LoadUnit §1.0/§1.2/§7 · LSQv2_LSQParentCL §1.2b · LSQv2_StoreUnit §1.2 · LSQv2_VirtualStoreQueue §7. `should:` (none stated)
- **Status**: RULED
- **asserts**: `free_count ≥ k` with `k ≤ the generation width`
- **Check hint**: LSQv2_LQSupport §1.1 → `alloc_width`; LSQv2_LoadQueueReplay §1.1 → FreeList `alloc_width`.

## RC-A2-03 — the element→cflow map builder is the StoreUnit STA (`g-15`)
- **Source**: ADR 0043 §16 `g-15`
- **Line**: 185
- **Mandate**: The element→cflow map builder **is the StoreUnit STA** (StoreUnit §3.1a — it computes the cflows, knows each element's line, holds `nsLsElem`); VectorLSQ only **carries** the record. Block §4 row 13's wording must be fixed to match §3.1a.
- **Key identifiers**: `nsLsElem`, §3.1a, "Block §4 row 13"
- **Homes**: `must:` LSQv2_StoreUnit §3.1a · LSQv2_VectorLSQ §0/§3.3 · Block §4. `should:` (none stated)
- **Status**: STATED (no "RULED"/"Closes" token in §16); §17's register-integrity bullet (line 201) records `g-15` as a **register-vs-spec disagreement** (register said closed, spec still open).
- **asserts**: none
- **Check hint**: LSQv2_Block_Spec.md §4 row 13 → must name the StoreUnit STA, not VectorLSQ.

## RC-A2-04 — new parent W-row `W4a` carries the entry-driven `translate_req` re-issue (`g-16`)
- **Source**: ADR 0043 §16 `g-16`
- **Line**: 186
- **Mandate**: A NEW parent W-row **`W4a`** carries the PSQ/ORB **entry-driven** `translate_req` re-issue — distinct from W16's TLBI event and from W4's SU→RAW/PSQ edge.
- **Key identifiers**: `W4a`, `W4`, `W16`, `translate_req`
- **Homes**: `must:` LSQv2_LSQParentCL §1.2b · LSQv2_PhysicalStoreQueue §1.3/§3.9 · LSQv2_StoreUnit §1.2/§3.8 · Block §0. `should:` (none stated)
- **Status**: STATED; later **amended** — see RC-A2-28 (§20 strikes "the PSQ's two RAW-fire port owners are `g-16`'s"; `W4a` keeps ONLY the DTLB re-issue).
- **asserts**: none
- **Check hint**: LSQv2_LSQParentCL §1.2b → rows `W4a` and `W4b` both present and disjoint.

## RC-A2-05 — `reader_guard` is PSQ-internal; the ADR-0022 tag is swap-invariant (`g-PE`)
- **Source**: ADR 0043 §16 `g-PE`
- **Line**: 187
- **Mandate**: `reader_guard` is **PSQ-internal**: the PSQ sets the per-site guard bit when a swap targets an entry with a mid-flight reader (the nine sites) and clears it when that reader's cycle completes; **no publication**. A translate/D-Cache response is matched to its entry by the **ADR-0022 tag whose `idx` is the VSQ id** (swap-invariant: a swap moves the slot, never the VSQ id), with the **epoch** naming the generation (re-translate-invariant) and the reader-guard covering the **same-cycle** swap race. Three mechanisms, three churn classes.
- **Key identifiers**: `reader_guard`, `idx`, `epoch`, `block_ref`, `C_SMF`, `VSQ id`, "nine sites"
- **Homes**: `must:` LSQv2_PhysicalStoreQueue §2/§3.6/§7 · LSQv2_LSQParentCL §1.2a · LSQv2_LoadQueueRAW §0 · LSQv2_LoadQueueRAR §0 · LSQv2_StoreSetCL §5. `should:` (none stated)
- **Status**: STATED (framed as an architect-question clarification, not "RULED")
- **asserts**: site **(6)** `C_SMF` `block_ref` is **swap-invariant** (`block_ref` is a VSQ id, not a PSQ/ORB slot id) → needs no same-cycle guard; the load-bearing same-cycle members remain **(2–5), the RAW P0–P3**; the site count stays **NINE**.
- **Check hint**: LSQv2_PhysicalStoreQueue §3.6 → nine-site enumeration with sites (2–5) marked same-cycle and (6) marked swap-invariant.

## RC-A2-06 — `mb_index` and the vector `lq_idx` ride `execute_vec_load` (`g-L15`)
- **Source**: ADR 0043 §16 `g-L15`
- **Line**: 188
- **Mandate**: `mb_index` and the vector `lq_idx` ride `execute_vec_load`. `mb_index` = the uop's **MergeBuffer merge-slot handle** (allocated at dispatch, needed by the coalesce stage at generation to write the LRQ entry's `mb_link`); the vector `lq_idx` producer is the same dispatch-latched echo. Add both to Block §3.5(a) + LoadUnit §1.1.
- **Key identifiers**: `mb_index`, `lq_idx`, `lq_idx_of`, `mb_link`, `execute_vec_load`
- **Homes**: `must:` Block §3.5/§3.6/§7 · LSQv2_LoadUnit §1.1/§2/§3.1a · LSQv2_VectorLSQ §1.1/§1.2 · LSQv2_LoadQueueReplay §2 · LSQv2_MergeBuffer §1.1 · LSQv2_LSQParentCL §1.2b · **`ReadOperand_Block_Spec.md` §1.4** (non-LSQv2). `should:` (none stated)
- **Status**: CLOSED (ADR: "closes g-L15 + its id-less `lq_idx_of` sibling")
- **asserts**: none
- **Check hint**: LSQv2_Block_Spec.md §3.5(a) → `mb_index` and `lq_idx` both listed on `execute_vec_load`.

## RC-A2-07 — two ordinary tags for the cross-line pair; `DTLBPorts = 7` holds (`g-cc-split`)
- **Source**: ADR 0043 §16 `g-cc-split`
- **Line**: 189
- **Mandate**: The two cross-line cflows are **two ordinary cflows with two ordinary ADR-0022 tags** (`is_frag1 = 0`, distinct `idx`) — **no new tag space**. The census charges **one translate per pass = one per line**, so a cross-line store is **two translates across cycles**, not two same-cycle requesters → **no extra DTLB port**; `DTLBPorts = 7` holds.
- **Key identifiers**: `is_frag1`, `idx`, `DTLBPorts = 7`, "one translate per pass = one per line"
- **Homes**: `must:` **`DTLBProbeCL_SubBlock_Spec.md` §0/§7** (non-LSQv2) · Block §8 · LSQv2_StoreUnit §3.1/§3.6/§7 · LSQv2_PhysicalStoreQueue §3.5 · LSQv2_LSQParentCL §1.2b. `should:` (none stated)
- **Status**: STATED; later **amended in part** by §20 M5 (RC-A2-26), which repurposes the store-side `is_frag1` bit as the line index.
- **asserts**: `DTLBPorts = 7`
- **Check hint**: LSQv2_Block_Spec.md §2.1/§8 → `DTLBPorts` = 7; LSQv2_StoreUnit §3.6 → "two translates across cycles".

## RC-A2-08 — a below-`vstart` re-issued uop SKIPS the value write (`g-V6`)
- **Source**: ADR 0043 §16 `g-V6`
- **Line**: 190
- **Mandate**: A below-`vstart` re-issued uop **skips the value write** (scoreboard-ready edge only; the destination is already correct from the first execution; `vstart` semantics preserve it). The deferred Q40 pin, closed. Carrier: §20 **`G-15`** — `create_vec_load.squashed`, redefined to cover this case.
- **Key identifiers**: `vstart`, `create_vec_load.squashed`, `isSquashed`, `ic_squash`, `G-15`, `G-15a`
- **Homes**: `must:` Block §3.5/§7 · LSQv2_MergeBuffer §3.5 · **`WriteBack_Block_Spec.md` §3.4** (non-LSQv2) · LSQv2_VectorLSQ §1.1. `should:` (none stated)
- **Status**: CLOSED (Q40 pin closed)
- **Supersedes:** **SUPERSEDED IN PART by §20 `G-15a`** — `squashed` carries the **below-`vstart` case only**; the redirect-squash case keeps `isSquashed` (set by `ic_squash`, which predates the ruling), so one condition never gains two carriers. (Struck text: `~~the redirect-squash case~~`.)
- **asserts**: none
- **Check hint**: LSQv2_MergeBuffer §3.5 → skip-value-write branch; WriteBack §3.4 → `create_vec_load.squashed` definition scope.

## RC-A2-09 — `C_FF` wakes on a NEW 5th frontier `data_ready_frontier` (`g-L11`)
- **Source**: ADR 0043 §16 `g-L11`
- **Line**: 191
- **Mandate**: `C_FF` wakes on a NEW 5th frontier **`data_ready_frontier`**: a load whose covering store's data is not yet ready re-forwards the moment that data lands in the PSQ, not at drain. This is a **fifth instance of an existing pattern** (the PSQ already produces the per-entry data-ready fact via `dataValid`; the parent already folds four such facts into VSQ-id prefix pointers), not a new mechanism. `C_FF`'s wake becomes `is_not_before(data_ready_frontier, block_ref) ∨ sq_empty` — **the drain disjunct drops**.
- **Key identifiers**: `data_ready_frontier`, `block_ref`, `sq_empty`, `dataValid`, `is_not_before`, `C_FF`
- **Homes**: `must:` Block §0/§2.6/§3.6/§7 · LSQv2_LSQParentCL §1.2a/§3.4 · LSQv2_LoadQueueReplay §1.2/§3.2 · LSQv2_PhysicalStoreQueue §1.2/§3.8 · LSQv2_VirtualStoreQueue §0/§1.3 · LSQv2_LoadUnit §3.4. `should:` (none stated)
- **Status**: STATED
- **asserts**: `is_not_before(data_ready_frontier, block_ref) ∨ sq_empty`
- **Check hint**: LSQv2_LoadQueueReplay §3.2 → `C_FF` wake row must contain `data_ready_frontier` and must NOT contain the drain disjunct.

## RC-A2-10 — Sizing: ORB/NSQ/`MaxThreads`/VLEN tiers (`g-2`, `g-3`, `g-4`, `g-V3`, `S1a`)
- **Source**: ADR 0043 §17 "Sizing (g-2, g-3, g-4, g-V3, S1a)"
- **Line**: 195
- **Mandate**: `ORBSize = PSQSize/4` (16 at parity — sized to satisfy §2.6's per-uop **liveness** bound `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum`, which holds at every tier; it is NOT sized to "absorb one uop's over-reservation", which is a **performance** expectation that does NOT hold at `MinimalLsqV2Config` where `ORBSize = 4 < MaxFlowNum = 16` — reconciled at §20); `NSQSize = MaxFlowNum` (16); `VecUopEntries = uopNum_max` (8); `MaxThreads` parameterized (state the value); **VLEN tiers:** XS sizes at 128, PSQ/LRQ/ORB derived as functions of `MaxFlowNum` above 128.
- **Key identifiers**: `ORBSize`, `PSQSize`, `NSQSize`, `MaxFlowNum`, `VecUopEntries`, `uopNum_max`, `MaxThreads`, `PSQCredits`, `MinimalLsqV2Config`
- **Homes**: `must:` Block §2/§2.1/§2.2/§2.4/§2.6/§3.5 · LSQv2_PhysicalStoreQueue §8 · LSQv2_VectorLSQ §0/§2/§7 · LSQv2_VirtualStoreQueue §7 · LSQv2_LSQParentCL §2/§3.1. `should:` (none stated)
- **Status**: STATED for the batch; `VecUopEntries` explicitly **SUPERSEDED / DELETED** (see below).
- **Supersedes:** `VecUopEntries = uopNum_max` is **SUPERSEDED by §20, which DELETES the parameter** — the record is the per-instruction `ls_insts[]` (RC-A2-33). `ORBSize ≥ MaxFlowNum` ("holds at every tier") is struck at §20 (RC-A2-29).
- **asserts**: `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` (liveness, every tier)
- **ADR-GAP:** `MaxThreads` is mandated as "parameterized (**state the value**)" but **no value is stated anywhere in lines 179–258** — the mandate is unsatisfiable from this range alone (value may live outside the assigned window; not verifiable here).
- **ADR-GAP:** the `(8)` on `VecUopEntries` and the `16 at parity` on `ORBSize` are given, but the minimal-tier `PSQSize` is not stated in-range (only inferred: `ORBSize = 4` ⇒ `PSQSize = 16`).
- **Check hint**: LSQv2_Block_Spec.md §2.2/§2.4/§2.6 → `ORBSize`, `NSQSize`, `MaxThreads`, `PSQCredits`.

## RC-A2-11 — StoreSet sizing constants land in Block §2.2 (`g-22`)
- **Source**: ADR 0043 §17 `g-22` (StoreSet sizes)
- **Line**: 196
- **Mandate**: Block §2.2 gains four rows — `SSITEntries = 1024`, `LFSTEntries = 64`, `strictResetPeriod = 8192`, `StoreSetClearThreshold` (value from gem5's MDU clear period) — with XS/gem5 provenance, honoring "Block §2 is the single source of every constant."
- **Key identifiers**: `SSITEntries = 1024`, `LFSTEntries = 64`, `strictResetPeriod = 8192`, `StoreSetClearThreshold`
- **Homes**: `must:` Block §2/§2.2/§7 · LSQv2_StoreSetCL §0/§2/§5/§7.1. `should:` (none stated)
- **Status**: STATED
- **asserts**: none
- **ADR-GAP:** `StoreSetClearThreshold` has **no numeric value** — the ADR only says "value from gem5's MDU clear period"; the constant is mandated into the single-source-of-constants table without a value.
- **Check hint**: LSQv2_Block_Spec.md §2.2 → four StoreSet rows present with provenance column.

## RC-A2-12 — Behaviour batch: retire/`sc_release`, VSQ head walk, ORB free, mixed hit/Nack, `rar_reg` (`g-11`, `g-13`, `g-17`, `g-19b`, `g-L13`)
- **Source**: ADR 0043 §17 "Behaviour (g-11, g-13, g-17, g-19b, g-L13)"
- **Line**: 197
- **Mandate**: **g-11** — `sc_released`/`non_spec_release` are **FULLY RETIRED** (no release-ordering role beyond `barrier_processed` + `sc_eval`). **g-13** — the **VSQ head walk** owns the R2/R3 drain-then-trap and computes `elem` from the faulting cflow's identity (`vstart = uop_idx·(VLEN/EEW) + elem`). **g-17** — the two-event ORB data-only free rule (STA-consumed or squash) confirmed + the test. **g-19b** — the **safe per-slot** mixed hit/Nack reading ratified (hit slots register under #1b, Nacked slots take #3 — never under-register). **g-L13** — **delete** `rar_reg` (RAR's `lrq_idx` carries the association).
- **Key identifiers**: `sc_released`, `non_spec_release`, `barrier_processed`, `sc_eval`, `vstart = uop_idx·(VLEN/EEW) + elem`, `rar_reg`, `lrq_idx`
- **Homes**: `must:` Block §0/§2/§3.1/§3.6/§7 · LSQv2_StoreUnit §1.1/§1.2/§2/§4/§7 · LSQv2_PhysicalStoreQueue §2/§7 · LSQv2_VirtualStoreQueue §3.6/§7 · LSQv2_LoadQueueReplay §2/§7 · LSQv2_LoadQueueRAR §2/§3.3 · LSQv2_LSQParentCL §1.2b/§3.3. `should:` (none stated)
- **Status**: `g-11` RETIRED; `g-17` confirmed + test; `g-19b` ratified; `g-13` / `g-L13` STATED (no explicit closure token)
- **Supersedes:** `rar_reg` is **DELETED** (RAR's `lrq_idx` carries the association). `sc_released`/`non_spec_release` are **retired from release ordering** (kept only as `barrier_processed` + `sc_eval` inputs).
- **asserts**: none (g-19b's rule is "hit slots register under #1b, Nacked slots take #3 — never under-register")
- **Check hint**: LSQv2_LoadQueueRAR §2/§3.3 → `rar_reg` absent, `lrq_idx` present; LSQv2_VirtualStoreQueue §3.6 → `vstart` formula.

## RC-A2-13 — MergeBuffer/V16 batch (`g-V7`, `g-V8`, `g-V9`, `g-V10`)
- **Source**: ADR 0043 §17 "MergeBuffer/V16 (g-V7, g-V8, g-V9, g-V10)"
- **Line**: 198
- **Mandate**: **g-V7** — a fault's key set maps to the truncating slice's element range via the **min-faulted-element rule** (V16 unchanged; only its carrier becomes the cflow key set). **g-V8** — `seqnum` is the dispatch pass-through on `alloc_slot`. **g-V9** — only the **truncating uop** fires `vl_new`. **g-V10** — a replayed cflow's re-read **disagreeing with already-gathered bytes is a HARD ERROR** (idempotence is an invariant; assert).
- **Key identifiers**: `seqnum`, `alloc_slot`, `vl_new`, `V16`, "min-faulted-element rule"
- **Homes**: `must:` LSQv2_MergeBuffer §1.1/§3.1/§3.4/§6 · Block §3.5/§3.6/§7 · LSQv2_VectorLSQ §1.2 · LSQv2_VirtualLoadQueue §1.1 · **`WriteBack_Block_Spec.md` §1.2** (non-LSQv2). `should:` (none stated)
- **Status**: STATED
- **asserts**: "a replayed cflow's re-read disagreeing with already-gathered bytes is a **HARD ERROR** … (idempotence is an invariant; assert)" — g-V10
- **Check hint**: LSQv2_MergeBuffer §6 (assert/obligation table) → idempotence assert row; §3.1 → min-faulted-element rule.

## RC-A2-14 — Call shapes batch (`g-V4`, `g-V5`, `g-P4`, `g-P9`)
- **Source**: ADR 0043 §17 "Call shapes (g-V4, g-V5, g-P4, g-P9)"
- **Line**: 199
- **Mandate**: **g-V4** — the STA-ack/STD-trigger notification is a Block §3.6 free-internal interface **`set_store_delivery_done(tid, uop_id)`**. **g-V5** — the operand tuple `(tid, rob_idx, uop_idx, operands)` rides the **Q-5′ dispatch-latched pending table** (keyed `lq_idx`) — the same home as G-12's marks. **g-P4** — `tlb_walk_done` = the **epoch LEVEL** + latched `stale_epoch` (ratified); the walk-drain signal's **name** is the DTLBProbeCL E2 addendum's. **g-P9** — add the `EEW = 64` domain to Block §3.5(a) #1's `UNIT_STRIDE_WHOLE` row.
- **Key identifiers**: `set_store_delivery_done(tid, uop_id)`, `lq_idx`, `tlb_walk_done`, `stale_epoch`, `EEW = 64`, `UNIT_STRIDE_WHOLE`, `Q-5′`
- **Homes**: `must:` Block §3.5/§3.6/§7 · LSQv2_LSQParentCL §1.2b/§3.4 · LSQv2_VectorLSQ §1.3/§2/§3.4/§4 · LSQv2_StoreUnit §1.2/§3.1a/§7 · LSQv2_PhysicalStoreQueue §7 · **`DTLBProbeCL_SubBlock_Spec.md` §0/§3.5** (non-LSQv2) · LSQv2_LoadQueueReplay §1.1/§1.2/§2/§3.2/§7 · LSQv2_LoadUnit §1.1. `should:` (none stated)
- **Status**: `g-P4` ratified; others STATED
- **asserts**: none
- **Check hint**: LSQv2_Block_Spec.md §3.6 → `set_store_delivery_done` row; §3.5(a) #1 `UNIT_STRIDE_WHOLE` row → `EEW = 64`.

## RC-A2-15 — Singletons batch (`g-P7`, `g-P2`, `g-18`, `g-L14`, `g-L12`, `g-frag1`, `g-21`, `g-testplan`, `g-15`, `g-V4-adjacent`)
- **Source**: ADR 0043 §17 "Singletons"
- **Line**: 200
- **Mandate**: **g-P7** — the removal callee is `free_store(tid, vsq_id)`, parent fan-out row **8b**. **g-P2** — ratify the `updateLFST` → `mark_store_addr_ready` rename. **g-18** — **approve** the `barrier`-field widening of the v1-frozen `execute_store_addr` (dispatch-latched extension of the STA payload). **g-L14** — the `retranslate` flag is a **1-bit field on `reissue_out`'s payload** (LRQ §1.3) + the `lrq_reissue` row. **g-L12** — the element→byte-key map is **re-derived from the stored `mb_index` + `bank_map`** (not a stored set). **g-frag1** — **keep** the store-side `is_frag1` bit in `ReqTagW` for encoding stability (do not shrink) — **and, per §20 M5, USE it as the cross-line low/high line index (0 = low line, 1 = high line)**; the store-side role changes from "class discriminator, always 0" to "line index"; width, tag-space count and `DTLBPorts = 7` unaffected. **g-21** — accept `test_frontier_monotone.py` as the frontier-advance + min-rule proof obligation. **g-testplan** — the 15 `docs/block_testplan/` files are **deferred** to their batch. **g-15** — see §16. **g-V4-adjacent** — split: the `set_executed` call shape is g-V4's.
- **Key identifiers**: `free_store(tid, vsq_id)`, `updateLFST`, `mark_store_addr_ready`, `barrier`, `execute_store_addr`, `retranslate`, `reissue_out`, `lrq_reissue`, `mb_index`, `bank_map`, `is_frag1`, `ReqTagW`, `test_frontier_monotone.py`, `set_executed`
- **Homes**: `must:` Block §2/§2.1/§3.1/§3.5/§7 · LSQv2_StoreSetCL §1.0/§1.1/§2/§4/§5 · LSQv2_StoreUnit §1.1/§1.2/§3.1/§5 · **`DTLBProbeCL_SubBlock_Spec.md` §0/§1.1/§1.6/§7** (non-LSQv2) · LSQv2_LoadQueueReplay §1.1/§1.3/§2/§3.6 · LSQv2_LoadUnit §1.1/§3.10 · LSQv2_PhysicalStoreQueue §1.1/§2/§3.5 · LSQv2_LSQParentCL §1.2b. `should:` (none stated)
- **Status**: `g-P2` ratified; `g-18` approved; `g-frag1` "keep" (later amended by §20 M5); `g-21` accepted; `g-testplan` **deferred**; **`g-V4-adjacent` STRUCK at §20** (see below)
- **Supersedes:** **STRUCK at §20** — `~~the PSQ's two RAW-fire port owners are g-16's~~`; both PSQ-side RAW-fire port owners are **`W4b`'s**; `W4a` is the entry-driven `translate_req` re-issue → DTLB alone (RC-A2-28). `g-P2`'s `updateLFST` → `mark_store_addr_ready` rename is a **rename** (the old token is superseded); §20 further shrinks `mark_store_addr_ready` (RC-A2-39).
- **asserts**: none
- **Check hint**: LSQv2_Block_Spec.md §2.1 → `is_frag1` row with the "line index" role; LSQv2_LoadQueueReplay §1.3 → `retranslate` 1-bit field.

## RC-A2-16 — Register integrity: double-booked ids split, `g-8` tombstoned, 6 register-vs-spec disagreements recorded
- **Source**: ADR 0043 §17 "Register integrity"
- **Line**: 201
- **Mandate**: Close the 3 double-booked IDs (`g-21`, `g-22`, `g-V4-adjacent` — each splits into its two subjects with distinct IDs); **tombstone the absent `g-8`**; record the 6 register-vs-spec disagreements (register said closed, spec still open: `g-15`, `g-18`, `g-P4`, `g-V5`, `g-P2`, plus `g-19`/`g-19b` grouping).
- **Key identifiers**: `g-21`, `g-22`, `g-V4-adjacent`, `g-8`, `g-15`, `g-18`, `g-P4`, `g-V5`, `g-P2`, `g-19`/`g-19b`
- **Homes**: `must:` Block §7 · LSQv2_StoreSetCL §7/§8 · LSQv2_PhysicalStoreQueue §3.6/§3.9/§7/§8 · LSQv2_LoadQueueRAW §7 · LSQv2_LoadQueueRAR §7 · LSQv2_VirtualStoreQueue §1.1/§7/§8 · LSQv2_StoreUnit §1.2/§3.2/§7 · LSQv2_LSQParentCL §8. `should:` (none stated)
- **Status**: `g-8` **TOMBSTONED**; the 3 double-booked ids CLOSED by split
- **asserts**: none
- **ADR-GAP:** the mandate says "**each splits into its two subjects with distinct IDs**" but **never states the new IDs** for `g-21`, `g-22`, `g-V4-adjacent` (the `g-V4-adjacent` split is partly named later — `set_executed` call shape / PSQ RAW-fire owners — but the two new IDs are not minted in-range).
- **Check hint**: every LSQv2 §7/§8 register → `g-8` tombstone row present; no flag id appears twice.

## RC-A2-17 — the vector-LFST CSR is `slvpredctl.VEC_LFST_ENABLE` = bit 9 (`g-9`)
- **Source**: ADR 0043 §18 ruling 1, `g-9`
- **Line**: 208
- **Mandate**: The vector-LFST enable is **`slvpredctl.VEC_LFST_ENABLE` = bit 9** (next free bit; bits 0–8 allocated), address **`0x5C2`** (XS `CSRCustom.scala:27–28`), reset value **0** (vector LFST entries **disabled by default** — conservative: the LFST path is performance-only for vectors and is backstopped by the per-cflow RAW query). It is **NOT a new register**. The LSQ reads **one bit, combinationally**, as a **static configuration input `VEC_LFST_ENABLE`** on the StoreSetCL — not a per-instruction operand, no CSR-file round trip, no speculation; a write takes effect at the next `alloc_store`.
- **Key identifiers**: `slvpredctl`, `0x5C2`, `VEC_LFST_ENABLE`, bit 9, `alloc_store`, `LVPRED_DISABLE`(0), `NO_SPEC_LOAD`(1), `STORESET_WAIT_STORE`(2), `STORESET_NO_FAST_WAKEUP`(3), `LVPRED_TIMEOUT`(8:4)
- **Homes**: `must:` Block §2.2/§2.3/§7 · LSQv2_StoreSetCL §1.0/§1.1/§5/§7.1 · LSQv2_StoreUnit §1.2 · LSQv2_LSQParentCL §1.2a/§1.2b. `should:` (none stated)
- **Status**: **RULED** — "**Closes `g-9`**" (StoreSetCL §8's last open flag; TB §8's cross-ref)
- **asserts**: none
- **Check hint**: LSQv2_StoreSetCL §5 → interface row `VEC_LFST_ENABLE` (static config input); LSQv2_Block_Spec.md §2.3 → "Vector-store LFST enable" row naming `slvpredctl` bit 9.

## RC-A2-18 — `accept_vec_uop` naming pin: a CONVENTION, both names kept
- **Source**: ADR 0043 §18 ruling 2, `accept_vec_uop` pin
- **Line**: 210
- **Mandate**: A structure's **local port name** and the parent's **W-row route name** are **different namespaces** and need not agree; the parent's W-row names the **route** (its subject is the wire, not the callee's port). Precedent: LRQ declares `enqueue` while the parent's W6b describes the same edge in prose. VectorLSQ §1.1 already states both ("this block's local port name is `accept_vec_uop`, the parent's W1 route is named `enq_alloc(uop)`") — that statement **is** the resolution; the pin's remaining work is to make it a **stated convention** rather than a local aside. **Renaming is rejected in both directions.**
- **Key identifiers**: `accept_vec_uop`, `enq_alloc(uop)`, `enqueue`, `W1`, `W6b`
- **Homes**: `must:` LSQv2_VectorLSQ §1.0/§1.1/§2/§8 · LSQv2_LSQParentCL §1.2b · Block §2.3 · LSQv2_MergeBuffer §1.0/§1.1 · LSQv2_VirtualLoadQueue §1.1 · LSQv2_VirtualStoreQueue §1.1. `should:` (none stated)
- **Status**: **RULED** — "**Closes the `accept_vec_uop` pin**" (VectorLSQ §8 #7)
- **asserts**: none
- **Check hint**: LSQv2_VectorLSQ §1.1 → both `accept_vec_uop` and `enq_alloc(uop)` named in one sentence; §8 #7 closed.

## RC-A2-19 — `[g-store-pc-carrier]`: PSQ-side fires re-key on `vsq_id`, StoreSetCL resolves `pc`
- **Source**: ADR 0043 §18 ruling 3, `g-store-pc-carrier`
- **Line**: 212
- **Mandate**: The PSQ holds **neither `pc` nor `rob_idx`** as a live field. **RULED:** the PSQ-side fires (the promotion-time fire and the §3.9 deferred fire) present **`vsq_id`**, and the **StoreSetCL resolves `store_pc` from its own per-`vsq_id` `storeList`**, already populated from `alloc_store(tid, pc, vsq_id, rob_idx, …)` (StoreSetCL §1.1:45). Same **re-key-on-`vsq_id`** pattern as G-1's amendment, applied to the training operand. No new PSQ state, no payload growth, no `pc` plumbing. Impact is **predictor-quality only** (correctness unaffected), but the training call becomes formable on the TLB-miss path.
- **Key identifiers**: `nuke_out`, `store_pc`, `store_rob_idx`, `vsq_id`, `storeList`, `alloc_store(tid, pc, vsq_id, rob_idx, …)`
- **Homes**: `must:` LSQv2_StoreSetCL §1.1/§3.1/§3.2 · LSQv2_LoadQueueRAW §1.3/§3.4/§8 · LSQv2_LSQParentCL §1.2b · LSQv2_PhysicalStoreQueue §3.6/§3.9 · LSQv2_StoreUnit §1.2. `should:` (none stated)
- **Status**: **RULED** — "**Closes `[g-store-pc-carrier]`**" (RAW §8)
- **asserts**: none
- **ADR-GAP (cross-range tension, recorded not resolved):** this ruling says "**no payload growth**", while §20's later `nuke_out` ruling (RC-A2-44, line 255) **changes the payload itself** (`nuke_out` store operand becomes `store_vsq_id`, dropping `store_rob_idx`/`store_pc`). §18 leaves `nuke_out`'s payload shape untouched while §20 rewrites it — the two are consistent in direction but §18 does not anticipate the later payload edit.
- **Check hint**: LSQv2_LoadQueueRAW §3.4 → PSQ-side fire sites present `vsq_id`; LSQv2_StoreSetCL §3.2 → `storeList` resolution row.

## RC-A2-20 — `bc_free_sq_entries` publishes `min(VSQ-free, floor(free_credits / 2))` (`g-7`)
- **Source**: ADR 0043 §19 ruling 1, `g-7`
- **Line**: 216
- **Mandate**: Publish **`min(VSQ-free, floor(free_credits / 2))`** — the number of further **scalar** stores the conjunction admits, which is what Rename's structural gate (`if inst.isStore/atomic and bc_free_sq_entries[tid] <= 0: break`, `Rename_Block_Spec.md:334`) actually needs. Credit cost: **scalar = exactly 2**, **vector = `flowNum(...)`, up to `MaxFlowNum`**. The vector case is deliberately **loose** and is sound via the §3.1 #1/#2 asymmetry (a credit-short scalar **stalls**; a credit-short vector **parks in the NSQ**, `free_credits ≥ nsLsElem ∨ NSQ-slot-free`). Where the NSQ is also full, the authoritative gate is parent §3.1 #3's conjunction, read **combinationally on the live `free_credits`** (never a latched broadcast). The bus is an **early-indication** gate; its contract is only `publish == 0 ⟺ rdy()` refuses one more scalar store uop.
- **Key identifiers**: `bc_free_sq_entries`, `free_credits`, `floor(free_credits / 2)`, `nsLsElem`, `MaxFlowNum`, `flowNum(...)`
- **Homes**: `must:` Block §3.1/§7 · LSQv2_LSQParentCL §2/§3.4/§8 · LSQv2_PhysicalStoreQueue §3.5/§7/§8 · LSQv2_VirtualStoreQueue §7/§8. `should:` (none stated)
- **Status**: **RULED** — "Closes `g-7`" (parent §2/§3.4, Block §2.3, PSQ §1.2/§8)
- **asserts**: `publish == 0 ⟺ rdy() refuses a scalar store` (boundary assertion, **added to parent §6's `test_status_aggregation.py` row**); `free_credits ≥ nsLsElem ∨ NSQ-slot-free` (vector park condition)
- **Supersedes:** the test carrier is corrected — the originally-cited `test_backward_bus_sq.py` **does not exist** ("no such file was ever declared"); the obligation moves to the parent's existing **`test_status_aggregation.py`** row (parent §6).
- **Check hint**: LSQv2_LSQParentCL §3.4 → `bc_free_sq_entries` formula; §6 → `test_status_aggregation.py` row carries the `== 0 ⟺ rdy()` assertion.

## RC-A2-21 — `barrier_processed`'s setter rides the parent's existing ROB-head walk (`g-10`)
- **Source**: ADR 0043 §19 ruling 2, `g-10`
- **Line**: 218
- **Mandate**: **No new lookup state.** The parent's **rob-keyed ROB-head walk** — which already visits entries in program order and drives `commit_stores` + `set_can_wb` (R1's walk) — is the resolver: when it reaches a placeholder whose anchor `rob_idx` matches and `nonSpecInstReady` holds for that rob entry, it fires **`set_barrier_processed(tid, vsq_id)`**. Resolution comes free from the walk's order and the entry's carried `rob_idx` (a placeholder carries its anchor's `rob_idx`; an aq-load anchor **shares the load's**, C-12) — **no CAM, no `rob_idx → vsq_id` map, no new parent state**. Port, payload and next-cycle release (VSQ §5) unchanged.
- **Key identifiers**: `barrier_processed`, `set_barrier_processed(tid, vsq_id)`, `nonSpecInstReady`, `commit_stores`, `set_can_wb`, `rob_idx`, `vsq_id`, `C-12`
- **Homes**: `must:` LSQv2_VirtualStoreQueue §1.1/§3.6/§7 · LSQv2_LSQParentCL §1.2b/§3.3/§8 · Block §3.6/§6.5 · LSQv2_StoreUnit §1.2 · LSQv2_PhysicalStoreQueue §3.8. `should:` (none stated)
- **Status**: **RULED** — "Closes `g-10`" (VSQ §1.1/§3.6, parent §2/§8, Block §6.5)
- **asserts**: none
- **Check hint**: LSQv2_LSQParentCL §3.3 → ROB-head walk fires `set_barrier_processed`; no `rob_idx → vsq_id` map anywhere in the set.

## RC-A2-22 — §20 M1: the pre-STA vacuity of the retire facts (correctness hole)
- **Source**: ADR 0043 §20 M1
- **Line**: 226
- **Mandate**: Both retire facts (`cflow-resident`, `raw_check_complete`) gain an explicit **`sta_done`** conjunct: **the PSQ sets `sta_done` on the VSQ entry at the `write_addr` edge** (the PSQ owns that edge and already retains `sta_nsLsElem[vsq_id]`), and **both facts read FALSE until `sta_done` is set**. The `has_exception`/NC carve-out therefore applies **at or after STA** ("no address to check"), and **not** pre-STA ("no address yet" — which must HOLD both frontiers). Rationale: both facts are **empty-set universals**, so a pre-STA store (zero cflows) reads TRUE and PSQ §3.8's `visibility` frontier passes it ⇒ a retired load reading stale memory, unrecoverable; the same vacuity defeats `retire_ready`, so both of R5's pillars fail on the same input.
- **Key identifiers**: `sta_done`, `cflow-resident`, `raw_check_complete`, `retire_ready`, `visibility` frontier, `write_addr`, `sta_nsLsElem[vsq_id]`, `has_exception`
- **Homes**: `must:` Block §0 (the two fact rows) · LSQv2_PhysicalStoreQueue §1.2 (the two facts' definitions), §2 (the `sta_done` record), §3.1 (the set edge), §3.4, §3.8 · LSQv2_LSQParentCL §3.4 (the frontier rows). `should:` LSQv2_LoadQueueRAW §1 · LSQv2_LoadQueueReplay §6/§0 · LSQv2_StoreSetCL §8 · LSQv2_StoreUnit §1/§4 · LSQv2_VirtualStoreQueue §1/§2
- **Status**: **RULED**
- **asserts**: `cflow-resident` = "**every** cflow linked to the VSQ entry holds a real PSQ entry" **∧ `sta_done`**; `raw_check_complete` = "**every one** of its cflow slots has been presented to RAW … or is vacuous" **∧ `sta_done`**
- **Supersedes:** the **former `PSQ §3.1a` cite was phantom** — that spec has no §3.1a; the set edge is **§3.1**.
- **ADR-GAP:** the ruling states the **set** edge for `sta_done` (`write_addr`) but states **no clear/reset edge** (dealloc? squash? per-entry free?). A machine check on "read false until set" cannot be closed without it.
- **Check hint**: LSQv2_PhysicalStoreQueue §1.2 → both fact definitions contain `sta_done`; §2 → `sta_done` field row; §3.1 → set edge.

## RC-A2-23 — §20 M2: the pre-STA cancel credit return is keyed by `vsq_id`
- **Source**: ADR 0043 §20 M2
- **Line**: 227
- **Mandate**: **Key `reserve_credits` by `vsq_id`** — the payload becomes **`(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`**, matching the slot-list convention `write_addr` (§20 M6) and `forward_query` already use and the `write_addr` return's own keying. The PSQ **latches the reservation at the admission edge** and keeps the single `free_credits` owner (§12 R2 stands — no parent-side credit FF is re-introduced). A **not-yet-STA'd** uop returns its whole `nsLsElem` from that record; a **STA'd** uop returns `+1` per allocated entry as before.
- **Key identifiers**: `reserve_credits`, `vsq_id`, `nsLsElem`, `psLsElem`, `sta_nsLsElem[vsq_id]`, `StoreInsertPorts`, `free_credits`
- **Homes**: `must:` LSQv2_PhysicalStoreQueue §1.1/§2/§3.0/§3.7 · LSQv2_VirtualStoreQueue §1.1 · LSQv2_LSQParentCL §W1. `should:` Block §2/§3 · LSQv2_LQSupport §5/§1 · LSQv2_LoadQueueRAW §0 · LSQv2_LoadUnit §1 · LSQv2_StoreSetCL §5 · LSQv2_StoreUnit §1/§3 · LSQv2_VectorLSQ §1/§2
- **Status**: **RULED** (this **amends §15 R1's text**, which assumed a key that has never existed)
- **asserts**: PSQ §6's "**zero net drift**" assertion (must now be passable)
- **Supersedes:** amends **§15 R1** ("the PSQ computes the whole cancel return — it knows `nsLsElem` … and `psLsElem` …") — for a uop squashed before STA **neither term is available**, so the leak G-10 was created to close survives.
- **Check hint**: LSQv2_PhysicalStoreQueue §1.1 → `reserve_credits` signature `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`; §3.0 → admission-edge latch row.

## RC-A2-24 — §20 M3: a zero-cflow placeholder gets a second FREE/DEALLOC trigger
- **Source**: ADR 0043 §20 M3
- **Line**: 228
- **Mandate**: The VSQ FREE/DEALLOC advance (§3.2 #1a) takes **two triggers**: the `uop_drained` edge for drainable entries (unchanged), **and the retire edge for an entry with no cflow link list**, whose free condition (link list drained ∧ freed ∧ ORB-empty) is **vacuously satisfied**. The two accountings stay distinct (R4's RETIRE vs FREE split preserved). **`uop_drained` keeps its strict meaning — "the PSQ popped a real entry" — and is NOT overloaded**, because that same edge is the **settling event** of the `retire_ready` frontier (§14 G-3 amendment).
- **Key identifiers**: `uop_drained`, `vsq_free`, `allocated`, §3.2 #1a, §3.6 #4, `retire_ready`, "placeholder", "FENCE", "aq-load anchor"
- **Homes**: `must:` LSQv2_VirtualStoreQueue §3.2 #1a/§3.6 #4 · LSQv2_PhysicalStoreQueue §3.5. `should:` Block §2/§3 · LSQv2_LSQParentCL §1/§3 · LSQv2_LoadQueueRAW §7 · LSQv2_LoadQueueReplay §0 · LSQv2_StoreSetCL §1
- **Status**: **RULED**
- **asserts**: VSQ §3.6 #4 — a placeholder's free "completes in the same cycle the retire fires"
- **ADR-GAP:** the ruling names "**an entry with no cflow link list**" as the second trigger but gives **no predicate for testing "no cflow link list"** in the VSQ — the `link_head` field that would express it is only created two bullets later (RC-A2-37, line 247), and the two rulings are **never cross-referenced**. Ordering dependency is implicit.
- **Check hint**: LSQv2_VirtualStoreQueue §3.2 #1a → two trigger bullets; §3.6 #4 → placeholder free completes at retire.

## RC-A2-25 — §20 M4: the uop shape rides the two vector execute ports
- **Source**: ADR 0043 §20 M4
- **Line**: 229
- **Mandate**: The shape fields ride the **two vector execute ports** — `execute_vec_load` and `execute_vec_store` **each gain `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`**. Precedent: `g-18` (already ratified widening a v1-frozen port with a dispatch-latched field) and Q-2's own boundary (the shape is **not** a register value, so it belongs on the port, not in the pending table). **G-11's free-at-accept is preserved** (nothing downstream reads the VectorLSQ record after the accept); the three "role discharged at that accept" claims are corrected either way.
- **Key identifiers**: `vecMode`, `eew`, `nf`, `vl`, `vstart`, `nsLsElem`, `field_idx`, `chunk_idx`, `execute_vec_load`, `execute_vec_store`, `uop_idx`, `VecLSQUop`
- **Homes**: `must:` Block §3.5(a) · LSQv2_LoadUnit §1.1 · LSQv2_StoreUnit §1.1 · LSQv2_VectorLSQ §1.1. `should:` **`IQ_Block_Spec.md` §4** (non-LSQv2) · LSQv2_LSQParentCL §1/§2 · LSQv2_LoadQueueReplay §2 · LSQv2_MergeBuffer §5/§1 · LSQv2_PhysicalStoreQueue §1/§2 · LSQv2_StoreSetCL §5 · LSQv2_VirtualStoreQueue §0 · **`ReadOperand_Block_Spec.md` §1** (non-LSQv2)
- **Status**: **RULED**
- **asserts**: LoadUnit §3.1a #1 participation = `[vstart, min(vl, vl_eff)) ∩ mask`; StoreUnit §3.1a must release `nsLsElem − psLsElem`
- **ADR-GAP:** **`field_idx` and `chunk_idx` are introduced by this ruling and are never defined** anywhere in lines 179–258 — no width, no producer, no consumer, and they are absent from the "shape" enumeration (`vecMode`, `eew`, `nf`, `vl`, `vstart`, `nsLsElem`) that precedes them in the same sentence.
- **Check hint**: LSQv2_Block_Spec.md §3.5(a) → `execute_vec_load` / `execute_vec_store` payload rows list all eight fields.

## RC-A2-26 — §20 M5: the dead store-side `is_frag1` bit becomes the line index
- **Source**: ADR 0043 §20 M5
- **Line**: 230
- **Mandate**: **Reuse the dead store-side `is_frag1` bit as the line index** — `is_frag1 = 0` ⇒ **low line**, `is_frag1 = 1` ⇒ **high line**; **`idx` unchanged**. The bit is already in `ReqTagW`, already `0` on every store request and on the store drain. **Zero width change; no new tag space; `DTLBPorts = 7` unaffected; the drain path unaffected.** Problem: under §15 R4 a cross-line scalar store emits two ordinary cflows under ONE VSQ entry, each translated by its own `translate_req`, but `StoreUnit §3.1 #3` fixes `idx` = the VSQ id (one value for both) while `translate_result = (tag, paddr, fault, l1_hit, l1_data, memory_type, epoch)` carries **no vaddr echo** ⇒ the two responses are indistinguishable. Trigger is the **64 B line** boundary (not a page boundary).
- **Key identifiers**: `is_frag1`, `idx`, `ReqTagW`, `translate_req`, `translate_result`, `DTLBPorts = 7`
- **Homes**: `must:` LSQv2_StoreUnit §3.1 #3/§3.6 #2 · Block §2.1 (`g-frag1` row) · LSQv2_PhysicalStoreQueue §1.3/§2/§3.9/§5/§6/§7 · LSQv2_LSQParentCL §W4a. `should:` **`DTLBProbeCL_SubBlock_Spec.md` §1/§3** (non-LSQv2) · LSQv2_LoadQueueRAW §7 · LSQv2_LoadQueueReplay §1/§2 · LSQv2_LoadUnit §1/§4
- **Status**: **RULED** (with a nested correction: the homes list was corrected by **§20 `G-9`**)
- **asserts**: StoreUnit §3.1 #3's "distinct `idx`" assertion is **contradicted by its own keying** and is resolved by this ruling (ADR-GAP noted at RC-A2-07/§16 `g-cc-split`: §16 asserts `is_frag1 = 0` + distinct `idx`, §20 M5 sets `is_frag1 ∈ {0,1}`)
- **Supersedes:** **amends §17 `g-frag1`'s stated store-side role** from "class discriminator, always 0" to "**line index**". **`Block §2.3` DROPPED** from the homes list (**phantom: 0 `is_frag1` occurrences**). "collects both results at s1" corrected to "**two translates across cycles**".
- **ADR-GAP (internal contradiction):** §16 `g-cc-split` (line 189) states the two cross-line tags have **`is_frag1 = 0`, distinct `idx`**; §20 M5 (line 230) states **`is_frag1 ∈ {0,1}`** and **`idx` unchanged (one value for both)**. Both are presented as live. The reconciliation is that `is_frag1` replaces distinctness, but **no bullet says so** — a checker keying on "`is_frag1 = 0`" from §16 will fail §20 M5's store side.
- **Check hint**: LSQv2_StoreUnit §3.1 #3 → tag row with `is_frag1` = line index; `idx` = VSQ id only.

## RC-A2-27 — §20 M6: `write_addr` is a per-cflow call
- **Source**: ADR 0043 §20 M6
- **Line**: 231
- **Mandate**: `write_addr` becomes **per-cflow**: **`(tid, vsq_id, nsLsElem, slot: (vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, is_sc))`, one slot per call**, bound **`≤ storeAddrPorts + VStoreAddrPorts` calls/cycle** — because the STA feeds **1 cflow/cycle per pipeline** (`FlowIssueRate = 1`, §16 `g-1`/`g-P6`). Consequences: (a) the credit release `nsLsElem − psLsElem` fires **once, at the call that begins the uop's allocation** (no counter, no partial-release rule); (b) `sta_nsLsElem[vsq_id]` is latched on the first call ("written once per uop"); (c) the `[g-19]` structure-qualified return becomes **one id per call**; (d) a uop occupies its STA pipeline for `psLsElem` cycles (≤2 scalar, up to `MaxFlowNum` for a vector uop) — **an accepted cost**.
- **Key identifiers**: `write_addr`, `vaddr`, `line_paddr`, `bank_map`, `xlate_epoch`, `has_exception`, `cbo_class`, `is_sc`, `storeAddrPorts`, `VStoreAddrPorts`, `nsLsElem`, `psLsElem`, `sta_nsLsElem[vsq_id]`
- **Homes**: `must:` LSQv2_PhysicalStoreQueue §1.1/§3.1/§3.2 (**the callee's signature — authoritative for the payload's shape**) · LSQv2_StoreUnit §1.2 (caller row: `tid` prefix + single-tuple `slot:`)/§3.1a/§3.2 · LSQv2_LSQParentCL §1.2b **W4** · Block §0 (`PSQCredits` + `sta_done` rows)/§2.6/§6.2 step 4/§7/§8 (its own M6 ledger row) · LSQv2_LQSupport §1.1/§3.5/§6 (`test_psq_orb_freelist.py`). `should:` **`DTLBProbeCL_SubBlock_Spec.md` §1**, **`IQ_Block_Spec.md` §4/§3**, LSQv2_LoadQueueReplay §1/§2, LSQv2_LoadUnit §1/§5, LSQv2_MergeBuffer §1/§2, LSQv2_StoreSetCL §1/§2, LSQv2_VectorLSQ §2/§3, LSQv2_VirtualLoadQueue §7, LSQv2_VirtualStoreQueue §1/§2, **`ReadOperand_Block_Spec.md` §1**, LSQv2_LoadQueueRAW §2
- **Status**: **RULED**
- **asserts**: PSQ §6's "**zero net drift**" assertion (M2); `≤ storeAddrPorts + VStoreAddrPorts` calls/cycle
- **Supersedes:** **supersedes `PSQ:122`'s `[g-5-adjacent]` paragraph**, which claimed "G-2's ruling lists g-5a among the flags it closes, so chunking is out, the single wide call is the interface". §14 **G-2 rules only the BEAT WIDTH** (`StoreToDCacheReq` gains the `VLENB` data field + bank map; "one cflow **beat** rides one call" — the *dcache* call) and says nothing about `write_addr`'s call granularity; that inference is **struck**, and `g-5a`'s record at `PSQ:315`/`StoreUnit:292` is corrected to point here. **`Block §2.3` pointer was phantom** (§2.3 is the Ports section, 0 `write_addr`).
- **ADR-GAP:** M6 says "**Plus the id-less §20 bullets that follow this one in the record (they parse into this ruling body, so their homes land here)**" — yet each of those bullets (lines 232–257) **states its own `Homes:` clause**. The ADR does not say which wins; a checker will double-count homes for M6 vs RC-A2-28…RC-A2-45.
- **Check hint**: LSQv2_PhysicalStoreQueue §1.1 → `write_addr` signature with single `slot:`; caller sites in LSQv2_StoreUnit §1.2 must match order + `tid`.

## RC-A2-28 — §20: `W4a`/`W4b` attribution reconciled
- **Source**: ADR 0043 §20 (id-less bullet 1 of the reconciliation set)
- **Line**: 232
- **Mandate**: **`W4a` keeps ONLY the DTLB re-issue** (its actual subject — the entry-driven `translate_req` re-issue → DTLB; one row, one direction). **`W4b` owns BOTH PSQ-side RAW fires** — site 2 (the promotion fire) and site 3 (§3.9's `G-1` deferred fire) — since both go out on `W4`'s RAW interface in the same payload shape and are distinguished only by their settle event. **`W4` retains its site-1-only scope** (the StoreUnit's STA-s1 fire).
- **Key identifiers**: `W4a`, `W4b`, `W4`, `translate_req`, `G-1`
- **Homes**: `must:` LSQv2_LSQParentCL §1.2b (`W4a`/`W4b` rows) · LSQv2_StoreUnit §1.2/§3.2 #1b · LSQv2_PhysicalStoreQueue §1.3/§3.6/§3.9 · LSQv2_VirtualStoreQueue §8. `should:` (none stated)
- **Status**: **RULED**
- **Supersedes:** §17's sentence "**the PSQ's two RAW-fire port owners are `g-16`'s**" is **STRUCK**; with it the `StoreUnit:82`/`PSQ:191` attribution of both PSQ-side fires to `W4a`, and the `g-V4-adjacent` split (RC-A2-15).
- **asserts**: none
- **Check hint**: LSQv2_LSQParentCL §1.2b → `W4a` row mentions only DTLB; `W4b` row names both PSQ-side fires.

## RC-A2-29 — §20: `ORBSize = PSQSize/4` is the SIZE; §2.3's sentence is the RATIONALE
- **Source**: ADR 0043 §20 (id-less bullet 2)
- **Line**: 233
- **Mandate**: **`ORBSize = PSQSize/4` is the size** (§17 `g-2`), and §2.3's independence claim is corrected to name the **rationale** — the dispatch→STA window — as what does not scale with `PSQSize`, not the resulting number. **"The ORB must absorb one uop's over-reservation (≤ `MaxFlowNum`)" is a PERFORMANCE expectation, not a liveness constraint** — it does **not** hold at `MinimalLsqV2Config` (`ORBSize = 4 < MaxFlowNum = 16`), so Block §2.2/§2.4's claim that it "holds at every tier" is **struck**. The actual liveness bound is Block §2.6's per-uop `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` (parity 128: 80 ≥ 16; minimal: 20 ≥ 16).
- **Key identifiers**: `ORBSize`, `PSQSize`, `MaxFlowNum`, `PSQCredits`, `MinimalLsqV2Config`, `orb_free_list`
- **Homes**: `must:` ADR §17 `g-2` (the ADR's own text) · Block §2.2/§2.3/§2.4/§2.6 · LSQv2_PhysicalStoreQueue §8 (`[g-2]` tombstone) and §2 (`orb_free_list` row). `should:` LSQv2_LQSupport §1 · LSQv2_LSQParentCL §2/§1 · LSQv2_LoadQueueRAW §1/§2 · LSQv2_VirtualStoreQueue §7/§0
- **Status**: **RULED**
- **asserts**: `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` (parity 128: `80 ≥ 16`; minimal: `20 ≥ 16`)
- **Supersedes:** Block §2.2/§2.4's "**holds at every tier**" claim is **STRUCK**; the former "this section" pointer to **ADR §2.3** was **phantom** ("the ADR has **no** §2.3").
- **ADR-GAP:** the ruling cites "**§2.3**" ambiguously — it corrects "§2.3 says the ORB's sizing is …" (that is **Block** §2.3) while simultaneously stating "the ADR has **no** §2.3". Two different documents share the token `§2.3` in the same bullet. Note also that Block §2.3 **does** exist elsewhere in this range (`g-1`/`g-P6` homes "Block §2.3/§7", `g-9` homes "Block §2.3", `accept_vec_uop` homes "Block §2.3") yet M5 and M6 both call `Block §2.3` **phantom for their tokens**. A naive "§2.3 is phantom" rule would delete live homes.
- **Check hint**: LSQv2_Block_Spec.md §2.2/§2.4 → "holds at every tier" removed; §2.6 → `PSQCredits` inequality with both tier numbers.

## RC-A2-30 — §20: the `UnalignQueue` tombstone reaches this document
- **Source**: ADR 0043 §20 (id-less bullet 3)
- **Line**: 234
- **Mandate**: §15 R4 **deleted** the UnalignQueue, but this ADR still describes it as live in **three places** — §7's heading and body, §11's "Scalar misaligned: in-line native, cross-line UnalignQueue" bullet, §14 G-13's boundary note. **All three gain the §15 R4 supersession marker.** "The specs were right; the authority was wrong."
- **Key identifiers**: `UnalignQueue`, `§15 R4`, `G-13`
- **Homes**: `must:` **this ADR's own three live mentions** — §7 heading and body, §11's scalar-misaligned bullet, §14 G-13's boundary note — each gaining the §15 R4 marker, with §15 R4 itself as the authority. `should:` LSQv2_LoadUnit §0/§7 · LSQv2_StoreUnit §1/§2 (the ADR states the spec set **needs no edit**: "the specs were right and cite it only as deleted")
- **Status**: **RULED** (marker obligation, not a mechanism change)
- **Supersedes:** the ADR's own three live `UnalignQueue` mentions are **superseded by §15 R4** (mechanism deleted).
- **ADR-GAP:** the mandated homes are **inside lines 1–178 of this ADR, outside unit A2's assigned range** (§7, §11, §14) — this catalog can flag but not verify them; ownership belongs to another unit.
- **Check hint**: ADR 0043 §7 heading/body, §11 scalar-misaligned bullet, §14 G-13 → each must carry a "§15 R4" supersession marker.

## RC-A2-31 — §20: the case-collision ids are disambiguated (`G-n` vs `g-n`)
- **Source**: ADR 0043 §20 (id-less bullet 4)
- **Line**: 235
- **Mandate**: **Standing rule: `G-n` = the §14 closure-review batch; `g-n` = the `[g-*]` grill.** Collisions: `G-1` (third RAW fire site, §14) vs `g-1` (pacing pair, §16); `G-10` (cancel-return carrier, §14) vs `g-10` (`barrier_processed`'s setter, §19); `G-13` (cross-line high-side `xhold`, §14) vs `g-13` (the VSQ head walk, §17). Capitalization carries the whole distinction; **the lower-case `g-n` ids are the grill's and are the live ones**. The Status line's "55 flags (36 open / 15 closed / 3 double-booked)" is arithmetically inconsistent (36+15+3 = 54) and is corrected in place.
- **Key identifiers**: `G-1`/`g-1`, `G-10`/`g-10`, `G-13`/`g-13`, `xhold`, "55"→"54"
- **Homes**: `must:` the ADR **Status line** (flag-count arithmetic) · the spec registers citing the collided pairs (`G-13/g-13`, `G-10/g-10`): Block §3, LSQv2_LSQParentCL §3/§1, LSQv2_PhysicalStoreQueue §5, LSQv2_StoreUnit §1/§2, LSQv2_VirtualStoreQueue §1/§2, LSQv2_LoadUnit. `should:` (none stated)
- **Status**: **RULED** (standing rule)
- **Supersedes:** **`G-13` (capital) is superseded by §15 R4**; the Status line's "55" is corrected to the arithmetic 54 (already corrected at §16's header, line 181).
- **asserts**: `36 + 15 + 3 = 54`
- **Check hint**: grep for `\bG-13\b` and `\bg-13\b` in the spec set → both appear, never used interchangeably; Block §3 register distinguishes them.

## RC-A2-32 — §20: `mdp_wakeup`'s payload field is `vsq_ids`
- **Source**: ADR 0043 §20 (id-less bullet 5)
- **Line**: 237
- **Mandate**: **RULED: `vsq_ids` wins.** The producer (`StoreSetCL §1.2`, `(tid, vsq_ids ≤ DependentBroadcastWidth)`) used `vsq_ids`; both consumers (parent **W14**, LRQ §1.2) used `sq_idxs`; the value is identical (`Block §0`: `sq_phys_idx ≡ VSQ id`), so this is a pure naming collision. Rationale: §17 `g-P2` already renamed `mark_store_addr_ready`'s `sq_idx` argument **to `vsq_id`** precisely because `sq_idx` was the ambiguous v1 spelling. **Sites:** parent W14 and LRQ §1.2 change to `vsq_ids`; StoreSetCL §1.2 is already correct and is now the **normative spelling**. `DependentBroadcastWidth` and the call's bound are unchanged.
- **Key identifiers**: `mdp_wakeup`, `vsq_ids`, `sq_idxs`, `sq_idx`, `sq_phys_idx`, `DependentBroadcastWidth`, `W14`, `mark_store_addr_ready`
- **Homes**: `must:` Block §3/§2 · LSQv2_LSQParentCL §1/§2 · LSQv2_LoadQueueReplay §1/§3 · LSQv2_StoreSetCL §1/§4 · LSQv2_StoreUnit §1/§2 · LSQv2_VirtualStoreQueue §1/§5. `should:` (none stated)
- **Status**: **RULED** ("resolved 2026-10-07")
- **Supersedes:** `sq_idxs` (both consumer sites) and, by the cited rationale, the `sq_idx` spelling generally.
- **asserts**: `sq_phys_idx ≡ VSQ id`
- **Check hint**: LSQv2_LSQParentCL §1.2b **W14** → `vsq_ids`; LSQv2_LoadQueueReplay §1.2 → `vsq_ids`; zero `sq_idxs` occurrences.

## RC-A2-33 — §20: the VectorLSQ uop record is split by LIFETIME; `VecUopEntries` is DELETED
- **Source**: ADR 0043 §20 (id-less bullet 6, with three sub-bullets)
- **Line**: 239 (sub-bullets 240, 241, 242)
- **Mandate**: The §17 sizing `VecUopEntries = uopNum_max` is a **category error** and is **SUPERSEDED**: `uopNum_max` is a **per-instruction** constant (decode split, Block §2.1) while the table sized held **one record per in-flight uop across all instructions** (they coincided numerically at 8). The record is also not homogeneous — ten of ~22 fields are **cross-uop** (instruction encoding `vecMode/sew/eew/nf/fof/sext`; CSR snapshot `vl/vstart/vma/vta`) replicated into every sibling. **RULED, the three-way split:** (1) **`ls_insts[]` — the per-INSTRUCTION record (replaces `uops[]`)**, keyed `rob_idx`, one per vector instruction, holding **only** the cross-uop config, sized by in-flight vector **instructions**; each uop references it by `rob_idx`; the field is **not** replicated per-uop. (2) **The IQ entry carries the per-uop, dispatch→issue state** (`entry_id`, `mb_index`, `dest_vec_reg` + the reservation-echo validation) — bounded by the IQ's own depth **if and only if** §20 G-5's two halves exist: (i) the dispatch echo (W1) writes `{entry_id, mb_index, dest_vec_reg}` into the IQ entry, **and** (ii) both vector execute ports carry `cluster_id`/`iq_local_id`; a **load** needs nothing further (its record frees at `execute_vec_load` accept, which fires at issue); this is an **interface the LSQ requires of the IQ** (external block — a requirement, not an edit here). (3) **The store's post-issue state needs no new home** — the LSQ already tracks STA progress (`executed` on the VSQ entry), and `elem_to_cflow` moves into the PSQ/ORB entry's own data buffer; **the store's post-issue per-uop record is therefore empty**.
- **Key identifiers**: `ls_insts[]`, `uops[]`, `VecUopEntries`, `uopNum_max`, `rob_idx`, `entry_id`, `mb_index`, `dest_vec_reg`, `cluster_id`, `iq_local_id`, `elem_to_cflow`, `executed`, `G-5`
- **Homes**: `must:` **`IQ_Block_Spec.md` §4/§3** (non-LSQv2) · Block §2/§4 · LSQv2_LSQParentCL §1/§3 · LSQv2_LoadQueueReplay §1/§2 · LSQv2_LoadUnit §2/§1 · LSQv2_MergeBuffer §1/§2 · LSQv2_PhysicalStoreQueue §1/§2 · LSQv2_StoreUnit §1/§2 · LSQv2_VectorLSQ §1/§2 · LSQv2_VirtualLoadQueue §1/§2 · LSQv2_VirtualStoreQueue §4/§2 · **`ReadOperand_Block_Spec.md` §1** (non-LSQv2). `should:` (none stated)
- **Status**: **RULED**; `VecUopEntries` **DELETED**
- **Supersedes:** **§17's `VecUopEntries = uopNum_max` sizing is SUPERSEDED and the parameter DELETED** (RC-A2-10).
- **asserts**: none
- **ADR-GAP:** the `Homes:` clause is emitted **before** the ruling body ("**RULED, the three-way split:** **Homes:** … " then the three sub-bullets), so the mandate and its homes are separated by the homes list — machine parsing must treat lines 239–242 as one entry.
- **ADR-GAP:** `ls_insts[]` is mandated to be "sized by in-flight vector **instructions**" but **no number, parameter name, or derivation is given** in-range (the deleted `VecUopEntries` was the only sizing token).
- **Check hint**: LSQv2_VectorLSQ §1/§2 → `uops[]` renamed `ls_insts[]`, keyed `rob_idx`; Block §2 → `VecUopEntries` absent.

## RC-A2-34 — §20: `elem_to_cflow` reuses the PSQ/ORB entry's data buffer, per-ENTRY not per-uop
- **Source**: ADR 0043 §20 (id-less bullet 7)
- **Line**: 243
- **Mandate**: Each **PSQ/ORB entry stores its own element set** (which elements this cflow carries) in its **data buffer** during the address-ready → data-ready window; the STD routing loop reads its entry's set, routes the bytes, and the buffer becomes the data. Consequences: (i) the map is **decomposed per entry**, so there is **no uop-level map to house** — `elem_to_cflow` **leaves the uop record entirely**; (ii) **sizing works and scales** (VLEN=128: ≤16 element indices fit in 8 B of the 16 B buffer; VLEN=512: ≤64 indices need 48 B of 64 B); (iii) the routing loop reads **only its own entry**, so the former "reach via the VSQ link head" indirection disappears.
- **Key identifiers**: `elem_to_cflow`, `dataValid`, `link_head`, "element set"
- **Homes**: `must:` Block §2/§3 · LSQv2_PhysicalStoreQueue §2/§1 · LSQv2_VectorLSQ §2/§1. `should:` (none stated)
- **Status**: **RULED**
- **Supersedes:** the **uop-level `elem_to_cflow` field** is deleted from the uop record (folded into RC-A2-33's "store's post-issue per-uop record is empty"); the **"reach via the VSQ link head" indirection** is deleted.
- **asserts**: `dataValid = false` gates both forwarding and the drain beat (so no reader may touch the buffer early)
- **ADR-GAP:** the sizing arithmetic is given only for **VLEN = 128 and 512**; nothing states the fit for intermediate tiers, nor whether an **ORB** entry's buffer is the same width as a PSQ entry's (the ruling asserts PSQ/ORB parity without citing it).
- **Check hint**: LSQv2_PhysicalStoreQueue §2 → entry field table carries the element set; LSQv2_VectorLSQ §1/§2 → `elem_to_cflow` gone from the uop record.

## RC-A2-35 — §20: `xlate_epoch` is STORED on the PSQ entry
- **Source**: ADR 0043 §20 (id-less bullet 8; review tag `XC-2`)
- **Line**: 245
- **Mandate**: The PSQ entry ctrl gains **`xlate_epoch`**, **written by `write_addr`**, read by §3.9's fresh epoch-stamped-result handler. **One FF per entry; the payload already carries it.** Rationale: it rode `write_addr`'s per-cflow slot payload but was kept nowhere, although §14 **G-1's deferred RAW fire (`once per (cflow, epoch)`)** and **F1-B's re-fire on re-promotion** both key on it — both rules rested on an unobservable.
- **Key identifiers**: `xlate_epoch`, `write_addr`, `G-1`, `F1-B`, `XC-2`
- **Homes**: `must:` **`DTLBProbeCL_SubBlock_Spec.md` §1** (non-LSQv2) · LSQv2_LSQParentCL §1/§3 · LSQv2_PhysicalStoreQueue §1/§2 · LSQv2_StoreUnit §1/§2. `should:` (none stated)
- **Status**: **RULED**
- **asserts**: "once per (cflow, epoch)" (G-1's deferred RAW fire)
- **ADR-GAP:** **no width/type is stated** for the new `xlate_epoch` FF (no `EpochW`, no reset value), even though the ruling mandates "one FF per entry".
- **Check hint**: LSQv2_PhysicalStoreQueue §2 entry ctrl table → `xlate_epoch` row; §3.9 → read by the epoch-stamped-result handler.

## RC-A2-36 — §20: the PSQ EXPORTS `stale_count[tid]`/`has_stale[tid]`
- **Source**: ADR 0043 §20 (id-less bullet 9; review tags `F-12` / `C1-8`)
- **Line**: 246
- **Mandate**: `tlbi_sync_comp` asserts "zero stale entries across LRQ/**PSQ/ORB**" (Block §6.7, parent W16) but only the LRQ exported a count (`H14`), so the store-side half had **no producer** and the aggregation was one-sided. **RULED:** the PSQ declares the same pair (`stale_count[tid]`/`has_stale[tid]` — the marks already live on its PSQ/ORB entries, §3.9; only the export was missing); the parent's **W16** aggregation reads **both**.
- **Key identifiers**: `stale_count[tid]`, `has_stale[tid]`, `tlbi_sync_comp`, `H14`, `W16`, `PSQ/ORB`
- **Homes**: `must:` Block §3 · LSQv2_LSQParentCL §1/§3 · LSQv2_LoadQueueReplay §1/§4 · LSQv2_LoadUnit §1 · LSQv2_PhysicalStoreQueue §1. `should:` (none stated). **NOT a dependent:** LSQv2_StoreUnit (its only match is the `H6`/`C1-8` `sq_phys_idx` re-key — a different review tag), LSQv2_VirtualStoreQueue (same `H6`/`C1-8` collision, §7 register row, `sq_phys_idx` re-key).
- **Status**: **RULED**
- **asserts**: `tlbi_sync_comp` → "zero stale entries across LRQ/PSQ/ORB"
- **Check hint**: LSQv2_PhysicalStoreQueue §1 → `stale_count`/`has_stale` export rows; LSQv2_LSQParentCL §1.2b **W16** → aggregation reads LRQ + PSQ.

## RC-A2-37 — §20: the cflow LINK LIST is explicit state (`next` on PSQ/ORB entries, `link_head` on VSQ entries)
- **Source**: ADR 0043 §20 (id-less bullet 10; architect, 2026-10-07)
- **Line**: 247
- **Mandate**: Each **PSQ/ORB entry gains a successor pointer** (named **`link_next`** in the PSQ's field tables); each **VSQ entry gains `link_head`**; each PSQ/ORB entry's **parent link is its existing `vsq_id`** (re-documented as the parent pointer, not only the age key). Because §20 **M6** delivers a uop's cflows **one per `write_addr` call**, the chain is threaded **incrementally in arrival order**: the first arrival sets `link_head`, each subsequent arrival links its predecessor's `next`; the drain follows `link_head → next → …`. This makes ADR §3's "the VSQ entry holds the link head" **true as written** (no reword) and gives the drain an **O(1) successor**.
- **Key identifiers**: `link_next`, `next`, `link_head`, `vsq_id`, `write_addr`, `M6`
- **Homes**: `must:` LSQv2_PhysicalStoreQueue §2/§4 · LSQv2_StoreUnit §4/§3 · LSQv2_VirtualStoreQueue §2/§4 · **Block §0 (I20 — the VSQ's four set-or-cleared fields, `link_head` among them)** and **§3.5(c)/§3** (the link head chains the cflows for the drain — not a map path). `should:` (none stated)
- **Status**: **RULED** (architect, 2026-10-07)
- **asserts**: none
- **ADR-GAP:** no **null/empty sentinel value** is defined for `link_head`/`link_next`, and — combined with RC-A2-24 (M3's "entry with no cflow link list") — nothing states what `link_head` holds for a **placeholder** (FENCE / aq-load anchor). M3 and this ruling are never cross-referenced.
- **Check hint**: LSQv2_PhysicalStoreQueue §2 field table → `link_next`; LSQv2_VirtualStoreQueue §2 → `link_head`; Block §0 I20 → `link_head` among the four fields.

## RC-A2-38 — §20: `entries[i].fault` is KEPT and gains its producer
- **Source**: ADR 0043 §20 (id-less bullet 11; review tag `R1`/`VSQ-5`)
- **Line**: 248
- **Mandate**: The removal proposal is **WRONG and the field stays**: `entries[i].fault` is **not** redundant with the PSQ's `has_exception`. `has_exception` is the **address-translation fault** (written at `write_addr`, drives the no-op drain); `entries[i].fault` is **a LATER uop's fault record**, and its consumer already exists — §3.2 #3's VSQ head walk owns R2's drain-then-trap and reads it to compute `vstart = uop_idx·(VLEN/EEW) + elem`. **The CONSUMER was present; the PRODUCER was the gap.** The uop completion/fault path writes it, paired with the existing `set_executed` completion input on that entry.
- **Key identifiers**: `entries[i].fault`, `has_exception`, `set_executed`, `vstart = uop_idx·(VLEN/EEW) + elem`
- **Homes**: `must:` Block §2/§3 · LSQv2_LSQParentCL §1/§3 · LSQv2_LoadQueueRAW §1 · LSQv2_LoadQueueReplay §6 · LSQv2_PhysicalStoreQueue §1/§2 · LSQv2_StoreUnit §1/§2 · LSQv2_VirtualStoreQueue §1/§2. `should:` (none stated). **NOT a dependent:** LSQv2_VirtualLoadQueue (its `set_executed` occurrence is a cross-reference inside its completion-mark row; the VLQ marks load completion, it does not consume this fault leg).
- **Status**: **RULED** (proposal rejected)
- **asserts**: none
- **Check hint**: LSQv2_VirtualStoreQueue §3.2 #3 → head walk reads `entries[i].fault`; §1/§2 → producer edge paired with `set_executed`.

## RC-A2-39 — §20: `mark_store_addr_ready` SHRINKS to `(vsq_id)`; `ssid` and `storeSetHit` are DELETED
- **Source**: ADR 0043 §20 (id-less bullet 12)
- **Line**: 249
- **Mandate**: Verified in the handler's own body (§3.3 steps 1–4): **`ssid` is read NOWHERE** (step 1 CAM-looks-up by `vsq_id`, step 2 emits `mdp_wakeup(tid, [vsq_id…])`, step 4 explicitly does not touch the LFST), and **`storeSetHit = False` is *exactly* "the CAM lookup missed"**, i.e. derivable. The `execute_store_addr` payload's own `ssid` field is dead with it (its only named consumer was this argument) and is **deleted**. **The reason to state is "the handler reads only `vsq_id`" — NOT "the LRQ wake doesn't need it"** (that path is separate: `C_MA` keys `block_ref = lfst.vsq_id` and wakes on the `st_addr_ready` frontier, with `mdp_wakeup` a spurious-benign fast path).
- **Key identifiers**: `mark_store_addr_ready`, `vsq_id`, `ssid`, `storeSetHit`, `mdp_wakeup`, `execute_store_addr`, `C_MA`, `block_ref`, `lfst.vsq_id`, `st_addr_ready`
- **Homes**: `must:` Block §3/§2 · LSQv2_LSQParentCL §1/§2 · LSQv2_LoadQueueRAW §1/§2 · LSQv2_LoadQueueReplay §1/§3 · LSQv2_StoreSetCL §1/§2 · LSQv2_StoreUnit §1/§2 · LSQv2_VirtualStoreQueue §1/§2. `should:` (none stated)
- **Status**: **RULED**
- **Supersedes:** `ssid` (argument **and** the `execute_store_addr` payload field) and `storeSetHit` are **DELETED**; `mark_store_addr_ready`'s payload shrinks to `(vsq_id)` (building on §17 `g-P2`'s rename, RC-A2-15).
- **asserts**: none
- **Check hint**: LSQv2_StoreSetCL §1.1/§3.3 → `mark_store_addr_ready(vsq_id)`; zero `ssid` / `storeSetHit` occurrences in the LSQv2 set.

## RC-A2-40 — §20: NSQ HEAD PRIORITY closes the starvation
- **Source**: ADR 0043 §20 (id-less bullet 13)
- **Line**: 250
- **Mandate**: §6 promotes parked uops in VSQ order when credits free, but admission of a *new* vector store tested only credits/NSQ-free, and back-pressure stopped at NSQ-**full** rather than NSQ-**non-empty** — so younger arrivals could take the freed credits the parked head needed, indefinitely. **RULED:** vector-store admission gains **`∧ (NSQ empty ∨ the head's promotion fits this cycle)`** — a parked head has **first claim** on freed credits. Under §6's in-order promotion the head promotes within a bounded window.
- **Key identifiers**: `NSQ`, `NSQ empty`, "the head's promotion fits this cycle", VSQ order
- **Homes**: `must:` Block §3 (the admission conjunction) · LSQv2_LSQParentCL §1.2b **W1** / §3 (the admission edge) · LSQv2_VirtualStoreQueue §1 (the NSQ non-empty back-pressure) · LSQv2_VectorLSQ §1 (the vector-store admission gate). `should:` (none stated)
- **Status**: **RULED**
- **asserts**: admission predicate `∧ (NSQ empty ∨ the head's promotion fits this cycle)`
- **ADR-GAP:** "**fits this cycle**" is **not defined** (presumably `free_credits ≥ nsLsElem` of the head, but the ruling never says so) and the "bounded window" is claimed with **no bound given**.
- **Check hint**: LSQv2_VectorLSQ §1 → vector-store admission gate carries the NSQ-empty disjunct; LSQv2_VirtualStoreQueue §1 → back-pressure is NSQ-non-empty, not NSQ-full.

## RC-A2-41 — §20: LRQ `scheduled` is set at GENERATION and cleared at the s3 FATE
- **Source**: ADR 0043 §20 (id-less bullet 14; review tag `F-04`)
- **Line**: 251
- **Mandate**: The bit was set by *selection* and cleared by *replay-return*, so a **first-pass** cflow already in the pipeline (which never went through selection) had `scheduled = 0` — the selection predicate `allocated ∧ ¬scheduled ∧ ¬blocking` **re-selected a cflow that already had a pass in flight** ⇒ two passes for one cflow, duplicated completion/release; the `H13` kill split rested on the same false bit. **RULED:** set at **`generation_alloc`** (the birth edge), cleared at the **s3 fate edge** (complete → free / replay → reuse), so `¬scheduled` genuinely means "no pass in flight". The kill split is then sound.
- **Key identifiers**: `scheduled`, `generation_alloc`, `allocated`, `blocking`, `H13`, "s3 fate edge"
- **Homes**: `must:` Block §8 · LSQv2_LSQParentCL §1/§3 · LSQv2_LoadQueueRAR §0/§6 · LSQv2_LoadQueueReplay §1/§2 · LSQv2_LoadUnit §3/§1. `should:` (none stated). **NOT a dependent:** **`WriteBack_Block_Spec.md`** (its `scheduled` is no-pending-WritebackEvent (§3.8), not the LRQ bit — token collision) · LSQv2_VirtualStoreQueue (its only `scheduled` hit is the prose "parent-scheduled steps" inside §3.3's `recovery_step` mark row).
- **Status**: **RULED**
- **asserts**: selection predicate `allocated ∧ ¬scheduled ∧ ¬blocking`
- **ADR-GAP:** no **reset value** for `scheduled` is stated (a cflow allocated at reset with `scheduled = 0` would be immediately selectable, which is the desired behavior, but the ruling never says it).
- **Check hint**: LSQv2_LoadQueueReplay §1/§2 → `scheduled` set edge is `generation_alloc`, clear edge is the s3 fate; §2 selection row keeps `allocated ∧ ¬scheduled ∧ ¬blocking`.

## RC-A2-42 — §20: MergeBuffer `has_mask` is NOT a second field; the completion-fire loser re-arbitrates
- **Source**: ADR 0043 §20 (id-less bullet 15; review tags `F-10a`, `F-10b`)
- **Line**: 252
- **Mandate**: (a) `has_mask` and `has_exec_context` are **one field under two names**; **keep `has_exec_context`** and state the encoding: an unmasked instruction (`vm = 1`) presents `vma_mask = all-ones`, so participation is `[vstart, min(vl, vl_eff))` alone. (b) `VLoadPorts = 1` against up to 8 sibling uops means the completion arbiter has losers with nowhere to be held; **RULED: a losing slot is NOT dropped** — it keeps `has_exec_context` true and its bitmap full and **re-arbitrates next cycle** (**oldest `(rob_idx, entry_id)` first**). **No pending-fire queue is added: the slot IS the holding state.** The §15 R2 zero-participation branch is an explicit arbiter input.
- **Key identifiers**: `has_mask`, `has_exec_context`, `vma_mask`, `vm = 1`, `VLoadPorts = 1`, `(rob_idx, entry_id)`, `entry_id`
- **Homes**: `must:` Block §3/§2 · LSQv2_MergeBuffer §1/§2 · **`ReadOperand_Block_Spec.md` §1** (non-LSQv2). `should:` (none stated). **NOT dependents (recorded so the extractor can be refined):** `Parent` — its two `VLoadPorts = 1` hits are G-27's dispatch-bundle cap argument (§3.1 #2 and §6's reset-edge bundle test), not this ruling's completion-arbiter loser case; the parent states no MergeBuffer-arbiter rule.
- **Status**: **RULED**
- **Supersedes:** the `has_mask` name is **deleted** (merged into `has_exec_context`).
- **asserts**: participation = `[vstart, min(vl, vl_eff))` for `vm = 1`; `VLoadPorts = 1`
- **Check hint**: LSQv2_MergeBuffer §1 → one field named `has_exec_context` (no `has_mask`); §2 → re-arbitration rule with oldest-`(rob_idx, entry_id)` ordering.

## RC-A2-43 — §20: the R4 ring-distance bound is CONSTRUCTED, not merely asserted
- **Source**: ADR 0043 §20 (id-less bullet 16; review tag `R6`, class-B)
- **Line**: 253
- **Mandate**: `VSQ §3.3b` asserted *surviving-reference span < VSQSize/2* with only "`VSQSize=128` vs `PSQSize=64` … comfortable in practice" as justification. **RULED:** (i) **enumerate what a live reference IS** — an in-flight `sq_snap`, a live RAW registration, a live RAR registration (derived compare keys excluded); (ii) **state the two pinning lemmas** — **Lemma R**: RETIRE is head-ordered (R1) and FREE follows the drain (which requires `canWB`, set by the head walk), so the dealloc pointer cannot pass an unretired load's `sq_snap`; **Lemma V**: a live registration holds while `is_before(visibility_frontier, sq_snap)` and the frontier never passes a non-(PSQ-resident ∧ check-complete) entry, so the dealloc pointer cannot pass a registered `sq_snap`. **Status: the enumeration and the two lemmas LAND; the `< VSQSize/2` assertion remains an ASSERT with a named residual, not a theorem.** The residual is registered at VSQ §8's **`[ring-distance-sizing]`** as an **architect sizing item**; the honest resolution is a proof for the two unpinned classes or the generation-tag alternative on `sq_snap`.
- **Key identifiers**: `sq_snap`, `visibility_frontier`, `canWB`, `VSQSize`, `PSQSize`, `block_ref`, `ss_dep.sq_idx`, `[ring-distance-sizing]`, "generation-tag alternative"
- **Homes**: `must:` Block §3/§2 · LSQv2_LSQParentCL §1/§2 · LSQv2_LoadQueueRAR §0 · LSQv2_LoadQueueRAW §1/§2 · LSQv2_LoadQueueReplay §1/§2 · LSQv2_PhysicalStoreQueue §1/§5 · LSQv2_StoreSetCL §3/§1 · LSQv2_VirtualStoreQueue §1/§3. `should:` (none stated). **NOT a dependent:** **`DTLBProbeCL_SubBlock_Spec.md`** (its `VSQSize` is `ReqTagW` IdxW width — unchanged by this ruling).
- **Status**: **RULED, explicitly PARTIAL** — lemmas land, the `< VSQSize/2` assert is **not derived**; two classes remain **unpinned**: (a) the **cancel-then-survive free** (VSQ §3.2 #1a/§3.3) and (b) the **predicted-store carriers** (`block_ref`, `ss_dep.sq_idx`); the derived bound is "**below `VSQSize`**", which is **weaker** than `< VSQSize/2`.
- **Supersedes:** **the former "128 vs 64 headroom" derivation is WITHDRAWN** (placeholders take a VSQ entry at 0 credit and cancel-then-survive frees with no retire, so the allocated window is **not** credit-bounded); **an earlier draft's overclaim** ("the lemmas bound the span below `VSQSize`, making the assertion derived") is **replaced** by the corrected paragraph.
- **asserts**: `is_before(visibility_frontier, sq_snap)` (Lemma V); `surviving-reference span < VSQSize/2` (VSQ §3.3b — **ASSERT with named residual**)
- **ADR-GAP:** the ruling **mandates a still-unproven assert** and defers the resolution to an architect sizing item; any spec-side "proof" text claiming derivation of `< VSQSize/2` would contradict this ruling.
- **Check hint**: LSQv2_VirtualStoreQueue §3.3b → two lemmas + residual note; §8 → `[ring-distance-sizing]` row exists and is marked an open architect item.

## RC-A2-44 — §20: `nuke_out`'s store operand becomes `store_vsq_id`
- **Source**: ADR 0043 §20 (id-less bullet 17)
- **Line**: 255
- **Mandate**: RAW's `nuke_out` payload `(valid, load_rob_idx, load_sre_id, load_pc, store_rob_idx, store_pc)` becomes **`(valid, load_rob_idx, load_sre_id, load_pc, store_vsq_id)`**; the parent routes **`violation(store_vsq_id, load_pc)`**; StoreSetCL resolves `store_pc` from `storeList[store_vsq_id]`. This is the **same re-key as G-1's age operand (`rob_idx`→`vsq_id`) and §18's training operand — the third instance of one pattern**; `store_rob_idx` need not survive on this payload either.
- **Key identifiers**: `nuke_out`, `store_vsq_id`, `store_rob_idx`, `store_pc`, `load_rob_idx`, `load_sre_id`, `violation(store_vsq_id, load_pc)`, `storeList`
- **Homes**: `must:` LSQv2_LoadQueueRAW §1.1/§3.4/§6 · LSQv2_StoreSetCL §3.2 #0 · LSQv2_LSQParentCL §W7. `should:` LSQv2_StoreUnit §4/§1
- **Status**: **RULED**
- **Supersedes:** `store_rob_idx` and `store_pc` are **deleted from `nuke_out`'s payload** (RC-A2-19's §18 ruling kept the payload but changed what the fire sites present; this ruling changes the payload itself).
- **asserts**: none
- **Check hint**: LSQv2_LoadQueueRAW §1.1 → `nuke_out` payload with `store_vsq_id` and without `store_rob_idx`/`store_pc`; LSQv2_LSQParentCL §1.2b **W7** → `violation(store_vsq_id, load_pc)`.

## RC-A2-45 — §20: `write_data`'s signature is PSQ §1.1's `(tid, entry_id, byte_lanes, data)`
- **Source**: ADR 0043 §20 (id-less bullet 18; review tag `R6`/`M-B`)
- **Line**: 257
- **Mandate**: Four spellings existed set-wide (the callee's plus three caller forms, one with the argument order reversed and none with `tid`). **RULED: the callee (PSQ) is authoritative**; the StoreUnit's three caller sites adopt its argument order and `tid` prefix, with caller-only extras (**`sc_outcome`**, **`cbo_zero`**) trailing. **One callee, one order.**
- **Key identifiers**: `write_data`, `tid`, `entry_id`, `byte_lanes`, `data`, `sc_outcome`, `cbo_zero`
- **Homes**: `must:` Block §2/§3 · LSQv2_LSQParentCL §1 · LSQv2_PhysicalStoreQueue §1/§2 · LSQv2_StoreUnit §1/§2 · LSQv2_VectorLSQ §0. `should:` (none stated). **NOT a dependent:** LSQv2_LoadUnit (its `cbo_zero` is the D-Cache source-select class, not the `write_data` argument) · **`WriteBack_Block_Spec.md`** (its `write_data` is `rf_write_data` / `create_vec_load.data`, not the PSQ callee).
- **Status**: **RULED**
- **asserts**: none
- **ADR-GAP:** the ruling says caller-only extras trail, but never states whether the **PSQ callee signature accepts/ignores them** — the callee is "authoritative" for order, yet the trailing extras have no home in the authoritative signature.
- **Check hint**: LSQv2_PhysicalStoreQueue §1.1 → `write_data(tid, entry_id, byte_lanes, data)`; all LSQv2_StoreUnit caller sites match that order with `sc_outcome`/`cbo_zero` trailing.

## RC-A2-46 — §19's own header correction: the "flag list is EMPTY" claim was FALSE as a spec-text claim
- **Source**: ADR 0043 §19 header, `[CORRECTED at §20 …]` bracket + §19's closing "Net:" paragraph
- **Line**: 214 (bracket), 220 (Net paragraph)
- **Mandate**: The two §19 rulings are **sound and applied**, but the claim "the flag list is now EMPTY" was **false in the spec text**: six independent reviews of `eabc1d9e62` found **~21 live "STILL OPEN" presentations across 7 files** for flags §14–§19 had already ruled, **plus `[g-P1]` and `[g-14]`** (both since closed at §20 — `g-P1` as a factoring statement, `g-14` as a register action). Read the sentence as a claim about **this document's ruling record**, not about the 15 specs, which are what an implementer reads.
- **Key identifiers**: `eabc1d9e62`, `[g-P1]`, `[g-14]`, "STILL OPEN", "~21"
- **Homes**: `must:` the **15 spec §7/§8 registers** (no flag already ruled by §14–§19 may be presented as open) — inferred, since the ADR names no files here. `should:` (none stated)
- **Status**: **CORRECTION** (not a mechanism ruling); flagged because it changes what a checker must assert about the spec set.
- **asserts**: "an audit now finds **no §8 register presenting a ruled flag as open**" (line 220)
- **ADR-GAP:** the correction names **7 files / ~21 presentations** but **identifies none of them**; and the §19 header claims `[g-P1]` and `[g-14]` were "closed at §20", yet **neither `g-P1` nor `g-14` appears as a bullet anywhere in lines 222–257** (the §20 range assigned to this unit) — both closures are outside the assigned window and cannot be verified here.
- **Check hint**: grep the LSQv2 spec set for `STILL OPEN` → must be zero for any flag id ruled in §14–§19; grep for `[g-P1]` / `[g-14]` → both closed, neither open.

---

## Cross-cutting ADR-GAP summary (all items in full)

1. **RC-A2-10** — `MaxThreads` is mandated as "parameterized (**state the value**)" but **no value is stated anywhere in lines 179–258**; the mandate is unsatisfiable from this range.
2. **RC-A2-10** — the minimal-tier `PSQSize` is never stated in-range (only inferable from `ORBSize = 4` ⇒ `PSQSize = 16`).
3. **RC-A2-11** — `StoreSetClearThreshold` is mandated into the single-source-of-constants table **with no numeric value** ("value from gem5's MDU clear period").
4. **RC-A2-16** — the 3 double-booked ids (`g-21`, `g-22`, `g-V4-adjacent`) are to "split into two subjects **with distinct IDs**", but **no new IDs are minted** anywhere in the range.
5. **RC-A2-19 / RC-A2-44** — §18 says "**no payload growth**" for the `nuke_out` training operand, while §20 **rewrites `nuke_out`'s payload** (drops `store_rob_idx`/`store_pc`). Consistent in direction but §18 does not anticipate the later edit; a checker reading only §18 will expect a payload §20 forbids.
6. **RC-A2-22** — M1 mandates `sta_done` be **set** at `write_addr` and read false until set, but states **no clear/reset edge**.
7. **RC-A2-24 / RC-A2-37** — M3's second trigger needs an "entry with **no cflow link list**" predicate, but the `link_head`/`link_next` fields that would express it are created two bullets later (line 247); **the two rulings are never cross-referenced** and no null/empty sentinel is defined for a placeholder.
8. **RC-A2-25** — **`field_idx` and `chunk_idx` are introduced and never defined** (no width, producer or consumer) and are absent from the shape enumeration in the same sentence.
9. **RC-A2-26 / RC-A2-07** — **direct internal contradiction on `is_frag1`**: §16 `g-cc-split` (line 189) says the two cross-line tags have **`is_frag1 = 0` + distinct `idx`**; §20 M5 (line 230) says **`is_frag1 ∈ {0,1}`** and **`idx` unchanged for both**. No bullet reconciles them.
10. **RC-A2-27** — M6 says "**the id-less §20 bullets that follow … parse into this ruling body, so their homes land here**", yet each of those bullets (lines 232–257) states its **own** `Homes:` clause; the ADR never says which wins ⇒ double-counting risk for any home checker.
11. **RC-A2-29** — the token **`§2.3` is used for two different documents in one bullet** ("§2.3 says the ORB's sizing is …" = **Block** §2.3, vs "the ADR has **no** §2.3"). Further, `Block §2.3` is a live home for `g-1`/`g-P6`, `g-9` and `accept_vec_uop`, yet M5 and M6 both call `Block §2.3` **phantom** for their own tokens — a blanket "§2.3 is phantom" rule would delete live homes.
12. **RC-A2-30** — the three mandated `UnalignQueue` markers live at **ADR §7/§11/§14, i.e. outside unit A2's assigned line range**; flagged, not verified.
13. **RC-A2-33** — the `Homes:` clause is emitted **before** the ruling body (line 239 vs sub-bullets 240–242), so mandate and homes are separated; and `ls_insts[]` is mandated "sized by in-flight vector **instructions**" with **no number, parameter or derivation** (the deleted `VecUopEntries` was the only sizing token).
14. **RC-A2-34** — the element-set fit is shown only for **VLEN = 128 and 512**; nothing covers intermediate tiers, and **ORB-entry/PSQ-entry data-buffer parity is asserted without citation**.
15. **RC-A2-35** — `xlate_epoch` is mandated as "**one FF per entry**" with **no width/type and no reset value**.
16. **RC-A2-40** — "**the head's promotion fits this cycle**" is **undefined**, and "promotes within a bounded window" gives **no bound**.
17. **RC-A2-41** — no **reset value** is stated for the LRQ `scheduled` bit.
18. **RC-A2-43** — the ruling **mandates a still-unproven assert** (`surviving-reference span < VSQSize/2`) and defers it to the `[ring-distance-sizing]` architect item; the derived bound ("below `VSQSize`") is **weaker** than the assert. Two classes remain unpinned.
19. **RC-A2-45** — caller-only extras (`sc_outcome`, `cbo_zero`) are to trail the authoritative callee signature, but nothing states whether the **PSQ callee accepts or ignores them**.
20. **RC-A2-46** — §19's header correction names **7 files / ~21 "STILL OPEN" presentations** but **identifies none**; and `[g-P1]` / `[g-14]` are said to be "closed at §20", yet **neither appears anywhere in lines 222–257** — both closures are outside this unit's window.
21. **Range-level (§16/§17) closure-status silence** — of the nine §16 flags, only `g-P5`, `g-1`/`g-P6` carry the word **RULED** and only `g-L15` carries an explicit **"closes"**; `g-15`, `g-16`, `g-PE`, `g-cc-split`, `g-V6` (closed via the Q40 pin) and `g-L11` carry **no closure token**. §17 likewise states no closure status per flag (only `g-P2` "ratify", `g-18` "approve", `g-21` "accept", `g-P4` "ratified", `g-19b` "ratified", `g-17` "confirmed"). §19's own correction (RC-A2-46) then reports ~21 spec-side "STILL OPEN" presentations for exactly this class of flags — the missing per-flag closure tokens are the plausible root cause. **The ADR never states, for §16/§17 as a batch, that the listed flags are CLOSED.**
22. **Cross-range retro-reference (ordering) gap** — §16/§17 are dated **2026-10-06** but already cite rulings dated **2026-10-07/08/09** (`§20 G-15`/`G-15a` in `g-V6`, line 190; `§20 M5` in `g-frag1`, line 200; `§20` for `VecUopEntries`, line 195; "STRUCK at §20" in `g-V4-adjacent`, line 200). The document was retro-edited; a reader applying §16/§17 in document order will hit references to rulings that appear later. No bullet flags this.

---

## Suspect / missing `Homes:` clauses

- **RC-A2-30 (line 234)** — `Homes:` points at **this ADR's own §7/§11/§14**, i.e. **no spec file at all**; it then adds LoadUnit/StoreUnit only to say the specs "**need no edit**". This is the only entry in the range with **no mandatory spec-side home**.
- **RC-A2-31 (line 235)** — `Homes:` includes the **ADR Status line** (a non-spec target) mixed with spec registers; partially non-spec.
- **RC-A2-33 (line 239)** — `Homes:` is emitted **before** the three-part mandate (misordered clause); also its `must:` list is dominated by **`IQ_Block_Spec.md`**, an external block the same bullet admits is "**recorded as a requirement, not an edit here**" — so the primary home is not editable under this ruling.
- **RC-A2-27 (line 231)** — `Homes:` absorbs **all following id-less bullets' homes** ("they parse into this ruling body, so their homes land here"), which conflicts with those bullets' own `Homes:` clauses (see ADR-GAP 10).
- **RC-A2-46 (lines 214/220)** — **no `Homes:` clause at all**; the mandated sweep target ("the 15 specs' §7/§8 registers") is **inferred**, not stated.
- **Phantom-home corrections inside `Homes:` clauses** (all must be applied by any home checker): RC-A2-22 `PSQ §3.1a` → **§3.1**; RC-A2-26 `Block §2.3` → **DROPPED**; RC-A2-27 `Block §2.3` → **DROPPED**; RC-A2-29 the ADR's own `§2.3` → **does not exist** (but Block §2.3 does — see ADR-GAP 11).
