# L-load family review — LSQv2 spec set (2026-10-06, post-grill)

> **Authorship note.** The assigned Load reviewer died to repeated transient API
> errors (`400 All target providers failed`) leaving only a skeleton. This report is
> a **main-agent** pass covering the brief's load hunts and the headline items of the
> prior `LOD-1…LOD-16` list. It does not claim the exhaustive coverage the complete
> family reports have; the residual gap is recorded at the end.

**Files reviewed (main-agent pass):**
- `block_spec_cl/LSQv2_VirtualLoadQueue_SubBlock_Spec.md`
- `block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md`
- `block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md`
- `block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md` (LRQ-sizing parts)

**Authority read:** ADR 0043 §6a, §11(Q40), §12 R3, §13 R3-amendment/R5, §14 G-4/G-6/
G-7/G-11, §15 R2/R5, §16 `g-1`/`g-P6`/`g-L11`/`g-L12`/`g-L13`/`g-L14`/`g-L15`/`g-V6`.

## Verdict

**FAITHFULNESS — clean on everything checked.** The load-side rulings all landed:
LRQ entries allocate at **generation** (`generation_alloc`), the s3 `enqueue` is the
replay re-enqueue only, the visibility hold replaces the row-6b park, the nuke is
squash + refetch, LRQ is per-cflow and independent of `VLQSize`.

**SUPERSESSION — clean.** `rar_reg` is deleted (RAR owns `lrq_idx`); the "FreeList
empty at s3 ⇒ hard raise" moved to generation; the I18 load-completion gate and
row-6b park are struck in place; `tlb_miss`/`st_data_ready_vec` are retired.

**CONSISTENCY — clean.** `data_ready` is the fifth frontier and `C_FF` wakes on it
(LRQ §1.2 :53); the two `tlb_walk_done` carriers are distinct; `LRQSize` is
independent of `VLQSize`.

**SELF-CONTAINMENT — one residual.** The R5 **subsumption argument** (that the
visibility condition subsumes `st_addr_ready`, hence `C_TM`/`C_MA` need not also wait
on addr-ready) is stated in Block I18 but essentially absent from the L files
(`grep -c subsum`: VLQ 1, LRQ 0, LoadUnit 0) — prior finding **LOD-14**, still live,
LOW.

**COHERENCE — clean.** The generation-side backpressure (a stalled generator holds no
LRQ entry) and the ORB-no-drain liveness argument state their preconditions.

## Prior-review findings (headline re-checks)

| Prior ID | Fixed at HEAD? | Evidence |
|---|---|---|
| **LOD-2** (BLOCKER — the s3 fate edge cannot name the entry it must free) | **Fixed** | `LRQ:39` `generation_alloc` **returns `[(lq_idx, lrq_idx)]` combinationally** (ADR §15 R3 amendment); `LoadUnit:99` latches `lrq_entry_id` = that return; `LoadUnit:76` the s3 `enqueue` payload carries `(lrq_idx, cflow, cause, block_ref, tlb_hint_id)`; `LoadUnit:254`/`:285` state the LOD-2/LOD-7 fix. |
| **LOD-1** (`k ≤ LoadPorts` derived) | **Superseded** | `LoadUnit:290` marks it superseded by ADR §16 `g-1`/`g-P6`; the LRQ FreeList `alloc_width = MaxFlowNum`. |
| **LOD-5** (G-6's strike did not reach RAW) | **Fixed** | `RAW:179` "the repair is **NOT** a stored-VA replay (G-6)"; `RAW:187` the G-6 row; `RAW:195` records the fix. |
| **LOD-12** (the "RAW nuke + replay" shorthand) | **Fixed** | `LoadUnit:293` "a nuke **re-fetches** (fresh dynamic instance)"; `LoadUnit:225` "live-entry replay … a nuke **never** takes this path". |
| **LOD-16** (`tlb_hint_id`'s birth writer) | **Fixed** | `LRQ:91` — written by the s3 `enqueue`'s replay kind (**C_TM only**), "**not** `generation_alloc` (LOD-16 fix)". |
| **LOD-4** (the RAR association carrier) | **Fixed** | `LRQ:29`/`:92` the LRQ keeps **no** back-reference; `RAR:72` `entries[i].lrq_idx` written by `alloc_and_query` only. |
| **LOD-14** (the R5 subsumption argument absent from all three L files) | **Still live (LOW)** | VLQ 1 mention, LRQ 0, LoadUnit 0 — see Verdict §SELF-CONTAINMENT. |
| LOD-3, LOD-6…LOD-11, LOD-13, LOD-15 | Not individually re-verified in this shortened pass | open coverage |

## Items checked and found clean

- **ADR §13 R5** — the I18 load-completion gate is **STRUCK** at `LRQ:115` ("no
  row-6b park, no hold"), `LoadUnit:159` ("no other gate — the I18 visibility gate is
  STRUCK"), `LoadUnit:172` (the surviving park is scoped to the **D-Cache wait
  ONLY**), and `LoadUnit:270` (`test_visibility_gate.py` re-scoped to pin the
  replacement). The nuke-vs-live-entry distinction is stated at `LRQ:30` vs `RAW:179`.
- **ADR §16 `g-L11`** — `data_ready` is the fifth frontier at `LRQ:25`/`:53` and
  `LoadUnit`; `C_FF`'s wake is the `data_ready ∨ sq_empty` form with the `drain`
  disjunct dropped.
- **ADR §16 `g-L14`** — `retranslate` is a 1-bit field on `reissue_out`
  (`LRQ:67`), tombstoned at `LoadUnit:304`.
- **ADR §14 G-7** — the `tlb_hint_id` per-request wake and the per-tid epoch-level
  stale re-arm are distinct (`LRQ:91` vs the `stale_epoch` latch).
- **ADR §15 R2** — the zero-participation vacuous completion is stated in MergeBuffer
  §3.2 and referenced by VLQ.
- **`LRQSize` independent of `VLQSize`** — no live `LRQSize == VLQSize` tie.

## Residual coverage gap

The Load family's **secondary** prior findings (LOD-3, LOD-6–LOD-11, LOD-13, LOD-15)
and a full sweep of the four files' §8 registers were **not** completed. A full Load
pass remains the largest open coverage item in this review; it could add findings in
the same classes this report documents elsewhere (stale-open `[g-*]` rows,
self-refuting `grep = 0` claims, dead `§N` pointers).
