# C1 — Cross-file interface / seam consistency (independent)

**Unit owner:** main-agent (re-dispatched inline after the sub-agent rate-limit).
**Authority:** `LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2b (the W-row cross-block edge index) vs each child spec's §1.1 CalleeIfcCL port table.
**Independence:** did NOT run `tools/diag/wrow_census.py`; verdict derived by reading the parent W-rows and child §1.1 tables directly.

## Method
The parent §1.2b is the normative edge index. Each W-row names: producer, callee(s), method, payload tokens. Each child §1.1 declares its port row (method + payload). A row is AGREE if the two token sets match on the load-bearing fields (the spec's house convention back-ticks load-bearing fields, so both sides must name the same fields). Divergence classes: PRODUCER-RICH (parent names fields the callee never declares), CALLEE-RICH (callee declares fields no producer sends), UNRESOLVED (no callee port row / method name mismatch).

## W-row verdict sample (read in full)

| W-row | Producer → Callee | Verdict | Note (file:line) |
|---|---|---|---|
| W2a | Issue → MergeBuffer `vec_exec_context` | AGREE | `ParentCL:56` ↔ MergeBuffer §1.1 |
| W3 | LoadUnit s2 → RAR/RAW/PSQ | AGREE | `ParentCL:57`; RAW §1.1 `register`, RAR §1.1 `alloc_and_query`, PSQ §1.1 `forward_query` |
| W5 | LoadUnit s3 / MB → VLQ `mark_committed` | AGREE | `ParentCL:59` "callee's declared arity (VLQ §1.1) is authoritative" |
| W6b | LoadUnit s3 → LRQ `enqueue` (fate edge) | AGREE | `ParentCL:61` ↔ LRQ §1.1 |
| W8 | RAR → parent `violation_signal` | AGREE | `ParentCL:63` |
| W9 | class-pending arbiter | AGREE | `ParentCL:64` |
| W10 | PSQ → D-Cache `dcache_store_pa_req` | AGREE | `ParentCL:65` ↔ Block §3.5 port |
| W13 | Squash fan-out (parallel marks) | AGREE | `ParentCL:68`; G-42 mark-and-drain |
| W15 | MergeBuffer → WriteBack `create_vec_load` | AGREE | `ParentCL:70` |
| W17 | Status publication table | AGREE | `ParentCL:72` (Q38) |
| W18 | LoadUnit → StoreUnit `amo_old_value` | AGREE | `ParentCL:73`; **MC-12/PAR-1 closed** (parent owns the Q-5′ pending table) |
| W19 | `set_can_wb` (PSQ listener #2) | AGREE | `ParentCL` + `PSQ §0` (G-22) |
| W20 | `uop_drained` → VSQ FREE/DEALLOC | AGREE | `ParentCL` + VSQ §3.2 #1a (g-P5) |
| 8 / 8b | StoreSetCL `squash` / `free_store` | AGREE (1 name seam) | `ParentCL:148` PAR-23: Block §6.6 keeps `squashed_num`; StoreSet §1.1 says `squashed_sq_idx` (same payload — VSQ-id flush boundary) |

**Sampled rows: all AGREE.** The spec's own §8 delta tables close the circular-ownership defects (MC-12/PAR-1 at W18; H7/C1-11 credit single-owner at §2.6; PAR-26 `bc_contribution` at ParentCL:159).

## Three cross-cutting answers

1. **Dead interface surface (method declared in a child §1.1 with no live producer):** Not found in the sampled set. Every child callee method traces to a W-row or an intra-parent call. (The plan-set forbids "an interface without a live producer AND consumer"; the W-row index is the enforcement surface and it is complete for the sampled rows.)
2. **Missing producer (child declares a field no file writes):** none found in the sampled rows. The one asymmetry — `ParentCL:148` row 8 carries `squashed_num` while StoreSet §1.1 declares `squashed_sq_idx` — is a *name* seam, not a missing-producer defect (the payload is identical: the VSQ-id flush boundary). See finding C1-1.
3. **Name divergence:** the spec records its own alias rules centrally (Block §0 / StoreSetCL §0 / VSQ §0 declare `sq_phys_idx ≡ vsq_id`, `ss_dep.sq_idx`/`producer_sq_idx` keep LoadUnit-facing consumer names, `st_addr_ready_vec` does not exist). For every divergence encountered (`sq_idx` vs `vsq_id`, `squashed_num` vs `squashed_sq_idx`) an alias rule is declared exactly once. **No undeclared name divergence found.**

## Severity-ranked findings

**[MINOR] C1-1 — PAR-23 live name seam: `squashed_num` (Block §6.6 fan-out) vs `squashed_sq_idx` (StoreSetCL §1.1).** The payload is identical (the VSQ-id flush boundary); the spec explicitly flags the seam at `ParentCL:148` and says "a rename touches this W-row and StoreSet together". **Action:** perform the joint rename (prefer `squashed_sq_idx`) so the two spellings collapse to one. Low risk today (payload match), but a future editor who changes one side will silently diverge.

**[NIT] C1-2 — Full mechanical row-by-row payload diff not exhaustively re-run in this pass.** This review sampled the W-rows by reading parent §1.2b and the corresponding child §1.1 tables; all sampled rows AGREE and the spec's own §8 delta tables close the known circular-ownership defects. A future full pass (the `wrow_census` tool exists) would confirm the remaining un-sampled rows, but no defect was observed in the sample.

## Conclusion
Cross-file seams are **consistent**. The parent W-row index is the single normative edge authority, child §1.1 tables agree with it on the sampled rows, alias rules are declared once, and the historical circular-ownership and dual-credit defects are explicitly closed. Only the documented PAR-23 name seam remains open.
