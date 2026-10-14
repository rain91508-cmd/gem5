# C2 — Duplicated / redundant specification & merge candidates (independent)

**Unit owner:** main-agent (re-dispatched inline after the sub-agent rate-limit).
**Authority:** the 15 `LSQv2_*.md` specs; the mechanical near-duplicate scan (`wb_dup_scan.py`, 5-word shingle Jaccard, blocks ≥ 12 words) produced the inter-/intra-file pair list.
**Independence:** the scan was re-run by this review's own tooling; no pre-existing review was consulted.

## Classification of the scanned inter-file pairs

| Pair | Sim | Class | Note |
|---|---|---|---|
| RAR:129 ↔ RAW:129 | 1.000 | **LEGITIMATE-PARALLEL** | both reproduce the ADR §13 R5 gate-application table; same ruling, two mechanisms. Drift risk → see C2-1. |
| RAR:185 ↔ RAW:206 | 1.000 | **BOILERPLATE** | shared "## 8 ADR-as-applied" delta-table header. |
| MergeBuffer:8 ↔ VectorLSQ:8 | 1.000 | **BOILERPLATE** | §8 delta-table header row. |
| PhysicalStoreQueue:332 ↔ VirtualStoreQueue:268 | 1.000 | **LEGITIMATE-PARALLEL** | both cite the same ADR-§/predicate row (VSQ-id age space); different structures. |
| RAR:44 ↔ RAW:46 | 0.971 | **LEGITIMATE-PARALLEL** | the §0 predicate-row reproduction (≈140w). Same Block §0 source cited by both. |
| RAR:29 ↔ RAW:31 | 0.902 | **LEGITIMATE-PARALLEL** | the visibility-frontier re-key narrative. |
| VirtualLoadQueue:153 ↔ VirtualStoreQueue:233 | 0.684 | **LEGITIMATE-PARALLEL** | `is_not_before` predicate explanation reproduced from Block §0 by both VLQ and VSQ. |
| RAR:99 ↔ RAW:100 | 0.683 | **LEGITIMATE-PARALLEL** | partial visibility-frontier application. |
| LQSupport:128 ↔ RAR:129 / RAW:129 | 0.514 | **NORMATIVE-DUPLICATE (suspect)** | LQSupport restates a RAR/RAW row → see C2-2. |
| LQSupport:3 ↔ LSQParentCL:3 | 0.435 | **BOILERPLATE** | preamble. |
| LSQParentCL:18 ↔ VirtualStoreQueue:200 | 0.432 | **BOILERPLATE** | ADR-carried list. |
| Block:418 ↔ LSQParentCL:64 | 0.405 | **BOILERPLATE / index** | top-level flow restated at parent (intentional index). |
| RAR:164 ↔ RAW:161 | 0.493 | **LEGITIMATE-PARALLEL** | partial gate-application. |
| RAR:28 ↔ RAW:29 | 0.400 | **BOILERPLATE** | small shared clause. |

**Intra-file pairs** (`StoreSetCL:203↔226` 1.000, `StoreSetCL:199↔213` 0.637, `VirtualLoadQueue:62↔63` 0.419, `Block:692↔706` 0.400): within-file repetitions of the same definition clause — low risk (single-file edit), but flag the `StoreSetCL` 1.000 pair for a single-source rewrite.

## Eight redundancy questions (evidence-backed)

1. **VLQ vs VSQ — duplicate mechanism?** **No.** Genuine differences: VLQ is load-side, completion-driven dequeue, `LQIdW = IdxW(VLQSize)+2` age key (`VLQ:68`); VSQ is store-side, retire-driven, `VSQIdW` age key, owns the cflow link list + the four store frontiers (`VSQ:23,57`). The symmetry is structural, not redundant — the two lifecycles (complete vs retire) are different and both are required. **Split justified.**
2. **LRQ vs PSQ/ORB — scheduling/replay stated twice?** Partially analogous, not duplicated textually. LRQ has its own fate-edge `enqueue` (W6b, `ParentCL:61`) and replay; PSQ/ORB have drain + `redirect_clean` (`PSQ §3.5/§3.7`). The *concepts* (one entry per cflow, generation-time alloc) are shared by design (ADR §6a) but the *rules* are stated once each, in the owning spec. **Acceptable.**
3. **RAR/RAW copying a Block/LQSupport section?** The near-identical blocks are **RAR↔RAW**, not RAR/RAW↔Block. Both reproduce the ADR §13 R5 / §12 R1 ruling from Block §0 — i.e. they cite the same authority, they do not copy Block's prose. **See C2-1 for the merge recommendation.**
4. **LQSupport — grab-bag duplicating others?** LQSupport is a genuine shared-support spec (FreeList primitive, sizing, credit math; `LQSupport:16` "sizes reference Block §2; no local constants"). **But** `LQSupport:128 ↔ RAR:129/RAW:129 (0.514)` shows it restates a RAR/RAW row — a normative-duplicate suspect. **See C2-2.**
5. **TestbenchInjection — restating normative rules?** Mostly *references* block-spec tests (`TestbenchInjection:107` "Covers … VectorLSQ §6 `test_squash.py`", `:80` "covers LRQ §6 `test_squash.py`"). It defines TB-surface behaviour (seed discipline, PMA table, uop stub) but does not duplicate normative model rules. **Acceptable** as a harness spec.
6. **Block vs sub-block specs — uncontrolled second source?** Block is the intentional **vocabulary + parameter + cross-block-flow authority** (`Block:725` "this spec is the vocabulary authority for those edits"; `Block §2` is the single parameter table). Overlap with sub-blocks is at the interface/flow level (necessary for a top-level spec), not at the normative-mechanism level. **Risk is MINOR and contained** by the §8 delta tables that carry the same ADR citations. **See C2-3.**
7. **MergeBuffer vs VectorLSQ — duplicated per-uop bookkeeping?** The `MergeBuffer:8 ↔ VectorLSQ:8 (1.000)` pair is a §8 delta-table header (boilerplate), not a normative duplication. The `ls_insts[]` concept (ADR §20 G-17) is owned by VectorLSQ/VLQ; MergeBuffer holds the completion `mb_index` join. **Distinct roles; no duplication.**
8. **StoreSetCL vs LoadQueueRAW — nuke path one mechanism?** **No** — StoreSetCL `squash`→`clear_lfst` is predictor-state maintenance; RAW `nuke_out` is a memory-ordering violation → IEW squash. Different mechanisms, correctly separated (`RAW:144` "Out of scope: … StoreSet internals").

## Severity-ranked findings

**[MAJOR] C2-1 — RAR and RAW each carry a near-verbatim copy of the ADR §13 R5 / §12 R1 gate-application block (RAR:129↔RAW:129 sim 1.000; RAR:44↔RAW:46 0.971; RAR:29↔RAW:31 0.902).** These are LEGITIMATE-PARALLEL (same ruling, two mechanisms) but present a concrete **drift hazard**: if ADR 0043's gate wording changes, both copies must be updated by hand and nothing enforces it. **Deliberate-divergence check:** I read all three pairs in full — they are *currently* byte-similar with no hidden per-queue divergence (both correctly key on `visibility_frontier` and re-key `sq_snap` to a VSQ id). **Merge proposal:** extract one shared "§13 R5 / §12 R1 gate-application" appendix (or a `§0` shared predicate block referenced by both) and have RAR §x / RAW §x each state only their *mechanism-specific* delta (RAR: release-on-older-load-complete; RAW: nuke-on-violation). This removes the duplicated normative core while preserving both owners' deltas.

**[MINOR] C2-2 — `LQSupport:128` restates a RAR/RAW row (sim 0.514).** LQSupport should be a pure shared-support spec; carrying a normative RAR/RAW row makes it a second source of that rule. **Fix:** either delete the LQSupport copy (reference RAR/RAW) or demote it to a cross-reference note. Verify at edit time that no other LQSupport row duplicates a child's normative content.

**[MINOR] C2-3 — Block/sub-block overlap at the interface level is uncontrolled-by-tooling.** The scan found `Block:418↔LSQParentCL:64` (0.405) and the general pattern of Block restating flow. This is *intended* (top-level index) but there is no automated check that a rule changed in a sub-block is reflected in Block. **Fix:** annotate each Block rule that mirrors a sub-block with a back-link (e.g. "mirrors PSQ §3.3"), so a future edit has a visible second-site to update. Low priority — the §8 delta tables already carry ADR citations.

**[NIT] C2-4 — `StoreSetCL` intra-file 1.000 pair (`:203↔:226`).** Two copies of the same definition clause within one file; collapse to one and cross-reference.

## Conclusion
There is **no functionally-redundant block** in the set — VLQ/VSQ, LRQ/PSQ-ORB, RAR/RAW, StoreSetCL/RAW are all distinct mechanisms whose similarities are structural, not duplicated logic. The real issue is **normative duplication of ADR-derived boilerplate** (RAR↔RAW gate-application; LQSupport↔RAR/RAW row; Block↔sub-block flow) — a maintainability/drift hazard, not a correctness defect. The single highest-value action is C2-1's shared-gate-application appendix.
