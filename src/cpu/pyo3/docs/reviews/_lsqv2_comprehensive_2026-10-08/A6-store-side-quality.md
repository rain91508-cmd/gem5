# A6 — Per-File Quality of the Store-Side Specs

**Unit:** A6 (Phase-1, read-only comprehensive review — no implementation)
**Scope:** the four store-side SubBlock specs under `src/cpu/pyo3/docs/block_spec_cl/`
**Baseline:** git HEAD `27a31556db`, working tree clean, review date 2026-10-08.
This review assesses *delivered state*, not history. No files under `docs/` were modified; this report is the only write.

## Summary

- Four store-side specs are present and structurally template-complete: each carries §0 Inherited Frozen → §8 Open Items (verified by heading census).
- Internal logical coherence is high: every state field has a named writer+reader and every port a producer+consumer across the store set (PSQ/StoreUnit/VSQ/StoreSetCL).
- No **B** (cannot-implement) finding: the cflow/ORB/credit, VSQ frontier, and StoreSet mechanisms are mutually consistent and ADR-0043-wired.
- Two **M** findings: (1) VSQ ring-distance bound leaves an architect-only sizing proof open; (2) a cross-doc open/closed divergence for wiring ids sits in a read-only reviews register while the specs declare them CLOSED.
- Remaining issues are **m** (clarity/format/orphan text): super-long ADR header lines, struck-but-retained surfaces, pervasive tombstone clutter, and heavy external cross-refs that weaken store-only self-containment.
- Coverage limit: I did not open the Block/Parent/RAW/LRQ/LoadUnit/VectorLSQ sources; cross-references to them were taken at face value (the methodology permits Block/Parent pointers, but store-only readers lack full context).

## Per-file findings

### PSQ — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`

**B:** none.

**M:** none.

**m:**
- **A6-m1** `:9` — The §0 "ADRs carried" line is a single literal line >2000 chars (tooling truncates it). It is authoritative but unreadable as prose; a reader cannot scan which ADR § applies where without grep. *Clarity/format.* **verified.**
- **A6-m2** `:53` — `entry_ctrl(entry_id)` is retained in the §1.2 Responses table with its former "(LRQ `C_FF` per-entry wake polls)" attribution struck *inline*. The surface is real (consumer = W17 + testbench) and the correction is correct, but the struck clause sits in the normative table and can be misread as dead/ambiguous. *Orphan/clarity.* **verified.**

### StoreUnit — `LSQv2_StoreUnit_SubBlock_Spec.md`

**B:** none.
**M:** none.
**m:** none of standalone severity beyond the systemic items below. The file is internally coherent: `execute_store_addr` (`ssid` removed, RULED 2026-10-07), `barrier` widening (g-18), `execute_vec_store` shape (M4), `translate_req.is_frag1` re-keyed to cross-line LINE INDEX (M5), `write_addr` one-cflow-per-call (M6), cross-line scalar = two ordinary cflows (§3.6), and §8 all CLOSED. No field/port coherence gap found.

### VSQ — `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`

**B:** none.

**M:**
- **A6-M1** `:151-159` (§3.3b) + `:319` (§8 `[ring-distance-sizing]`) — The no-alias sufficient condition is a hard assert `max(span) < VSQSize/2`, but §8 declares the item **PARTLY CLOSED with an ARCHITECT residual**: the cancel-then-survive (STO-5) and zero-credit placeholder paths break the old credit-bounded sizing argument, so the owed ruling is either a sizing proof or a generation tag on `sq_snap` (ADR 0042 extended-counter form). Until that ruling lands, an implementer cannot justify the assert nor choose `VSQSize` safely; identical residual is deferred to Block §0 I19. *Substantive ambiguity requiring an architectural ruling.* **verified.**

**m:** none standalone beyond systemic items; the five-pointer count (G-3 four + g-L11 fifth `data_ready`) is explained and consistent with PSQ §1.2.

### StoreSetCL — `LSQv2_StoreSetCL_SubBlock_Spec.md`

**B:** none.

**M:**
- **A6-M2** `:233` (§8 item 4) — The spec asserts `g-22`/`g-P7`/`g-P5`/`g-dealloc-source`/`S1a`-class ids are CLOSED (ADR §16/§17), but notes the consolidated gap register `reviews/audit_2026-10-04-gate2-consolidated.md` *still lists `g-dealloc-source`/`S1a`/`g-22` as open*. The register is read-only here, so this is not a defect in the spec — but a Phase-2 implementer reading both will see contradictory open/closed states for **wiring-bearing ids** (`free_store`, `uop_drained`, `g-P7`). The ADR §20 census gate is meant to reconcile this; until the register pass runs, the resolution status of settled wiring is ambiguous to a downstream reader. *Substantive ambiguity (doc-hygiene/coordinator reconciliation).* **verified** (the divergence is stated verbatim in the spec itself).

**m:** none standalone beyond systemic items; all `[g-*]`/`[F-32]`/`[M11]` flags are CLOSED with coherent tombstones.

### Systemic (cross-file) — applies to all four

**m:**
- **A6-m3** (all files, e.g. PSQ `:23`/`:308-355`, VSQ `:306-323`, StoreUnit `:280-305`, StoreSetCL `:219-235`) — Pervasive struck/tombstone text records every superseded draft clause inline. Intentional as an audit trail, but it inflates each spec and blurs what is normative vs. historical; a reader must mentally filter strikes to extract the live contract. *Orphan/dead text dimension.* **verified** (sampled across all four).
- **A6-m4** (all files) — Heavy dependence on external specs outside the store set (RAW, LRQ, LoadUnit, VectorLSQ, Block, ParentCL). Cross-references to Block/Parent are methodology-permitted, but store-only self-containment is partial: ports/fields such as `raw_check_complete`, `data_ready`, `sq_snap` carriers, and the `W4a/W4b` attribution are only fully defined in sibling files. A reader confined to the four store specs cannot close these loops. *Self-containment / coverage.* **verified** (face-value; external files not opened).

## Coverage & limits

- **Read:** all four target specs in full (PSQ 0–357, StoreUnit 0–305, VSQ 0–323, StoreSetCL 0–234).
- **Not read:** `LSQv2_Block_Spec.md`, `LSQv2_LSQParentCL_SubBlock_Spec.md`, the `_TEMPLATE_CL_Block_Spec.md`, ADR `0043`/`0013`/`0014`/`0022`/`0041`/`0019`/`0017`/`0016`/`0018`/`0020` sources, and the sibling load-side/RAW/LRQ specs. ADR citations were taken at face value; I did not check that the cited ADR § text matches the spec's restatement.
- **Severity discipline:** B = cannot-implement contradiction (none found); M = substantive ambiguity needing an architectural ruling or coordinator reconciliation (2); m = wording/naming/reference/format/clarity (4). Self-containment was judged *within the four-file store set* plus permitted Block/Parent pointers; external pointers are noted as a limitation, not a defect.
- **What I could not verify:** (1) whether ADR §§ actually state what the specs claim (e.g. the §20 W4a/W4b split, §19 `g-7` min-formula, §18 CSR identity); (2) whether the consolidated gap register's still-open ids are truly stale vs. reflecting a real unresolved wiring gap; (3) whether the ring-distance sizing proof exists anywhere in the ADR/Block set (VSQ §8 defers it to Block §0 I19, which I did not open).

## Counts: B=0 M=2 m=4
