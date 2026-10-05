# Gate-A/B/C fix record — the two Gate-2 cflow spec reviews (2026-10-05)

**Scope:** applied the fixes for the two independent Gate-2 reviews (`review_2026-10-05-lsqv2-gate2-cflow-spec-audit.md` Review A: H1–H13/M1–M22/L1–L10; `review_2026-10-05-lsq-v2-gate2-cflow-spec-fidelity.md` Review B: F1-1/F1-2/misstatement/C1-1…C1-12/F3/S1/Q1). Mechanism authority: **ADR 0043 §12 (R1–R4)** for the four design questions; the rest are translation defects under rules already made. Adjudication: `docs/reviews/response_2026-10-05-gate2-cflow-spec-reviews.md`. Docs-only; all 15 `LSQv2_*` specs edited; nothing committed.

## Structure (same two-wave shape as Gate 2)

| Wave | Agent | Files | Log |
|---|---|---|---|
| 1 | Block (solo — vocabulary authority) | `LSQv2_Block_Spec.md` | `fixlog_2026-10-05-gateABC-block.md` |
| 2-S | store | PSQ, VSQ, StoreUnit | `fixlog_2026-10-05-gateABC-S-store.md` |
| 2-L | load | VLQ, LRQ, LoadUnit | `fixlog_2026-10-05-gateABC-L-load.md` |
| 2-V | vector | VectorLSQ, MergeBuffer | `fixlog_2026-10-05-gateABC-V-vector.md` |
| 2-P | parent/support | Parent, LQSupport, RAR, RAW, StoreSetCL, TestbenchInjection | `fixlog_2026-10-05-gateABC-P-parent-support.md` |
| — | main-agent | the 4 cross-family leftovers + the record corrections | this file |

## The four rulings (ADR 0043 §12) — now in the text

- **R1 `sq_snap` = pre-own-reserve** — Block §3.5(a)/§6.3, LoadUnit §3.9 (the *proof*), VSQ §3.3a, RAW §1.1. Closes H2 (the AMO-DRAIN cycle) and M9 (the empty window is now proven).
- **R2 `PSQCredits` owned by the PSQ** — parent's `state_psq_credits` FF deleted; every credit test is a combinational read of PSQ `free_credits`. Closes H7/C1-11.
- **R3 LRQ slots allocate at GENERATION** — LoadUnit §1.2/§3.1a, LRQ §3.1 (`generation_alloc`; `free_count ≥ k` atomic prealloc); the s3 edge is the fate edge. Closes H9/C1-3/C1-4.
- **R4 VSQ RETIRE vs FREE/DEALLOC** — VSQ §2/§3.2 (three-pointer table), PSQ §3.5. Closes H3.

## Cross-family leftovers (main-agent, applied in this pass)

Four items each family flagged "not mine to edit"; all four fixed directly (Block/RAW are now unowned):

| Item | Fix |
|---|---|
| **Block §6.6 "keep-window"** still live (M13-adjacent, P flagged) | Replaced with the PSQ `redirect_clean` selection (struck the v1 positional language) |
| **`field_idx`/`chunk_idx` absent from Block §3.5(a)'s `VecLSQUop`** (V + L flagged; Q-4 ruled them) | Added both fields to the payload listing |
| **Block §3.1 "signatures unchanged" vs the execute ports' v2 extension fields** (L flagged) | Added the "Frozen-vs-extended" note: v1 args retained; vector variants append the operand set + `uop_idx` + `barrier` |
| **`RAW:38` `store_addr_writeback ≤ storeAddrPorts`** — the last bound too small for a maximal uop (S flagged) | Bound → ≤ `MaxFlowNum` per call, one slot per cflow (aligned with PSQ §1.1 H10/C1-9) |

## Verified closed (main-agent sweep, all 15 files)

- **CRLF = 0, CR = 0 on all 15** (per-file check).
- **All superseded terms have zero live uses**: `state_psq_credits`, `ByteMaskW`, `sc_released` (parent), `st_addr_ready_ptr`/`st_addr_ready_vec`, `numLsElem`, `mark_range_committed`, `set_can_wb_range`, `paddr2`, `reg_offset`, `flow_map`, `vec_inactive`, `is_fence_store` (frozen arg excepted) — every remaining occurrence is a strike-through, an explicit `FIX` note, or a census assert.
- **Shared names uniform across the set**: `uop_id := (entry_id, uop_idx)` (stores `(vsq_id,uop_idx)`, loads `(lq_idx,uop_idx)`) in all 8 files that key per-uop records; `sq_phys_idx` ≡ VSQ id (PSQ + StoreUnit agree); `sq_snap` = VSQ id (LoadUnit/LRQ/RAW/VSQ agree); `st_addr_ready_frontier` (no `_ptr`/`_vec`).
- **The I18 visibility gate is now wired both sides**: parent publishes (P), LRQ §3.2a + §1.2 read + LoadUnit §3.4 row 6b consume (L). F1-1 closed.
- **`C_SMF` promo-or-drain** stated PSQ-side and LRQ-side.
- **`atom_w`** on LoadUnit's translate (F1-2 closed).
- **M16/C1-6 MB W5 payload** `(tid, [(lq_idx, rob_idx)])` (V fixed; VLQ matches).
- **H13 beat byte-key set** — PSQ drain (S), MB beat (V), LoadUnit §3.1a (L) all aligned.

## Carried flags (genuinely ADR-silent — the next grill's open list)

Pre-existing g-list (28) carried; **new/modified this pass**: g-5a (chunking not adopted), g-16 (PSQ/StoreUnit M8 W-row), g-17 (data-only ORB release), g-18 (`barrier` carrier's frozen-signature widening), g-19/g-19b (residency notice; mixed hit/Nack per-slot), g-V10 (wrong-value resume), g-dealloc-source (VSQ dealloc-input routing), g-P4 (`tlb_walk_done` carrier), S1a (`MaxThreads` owner). Gaps now **answered by text** (candidates to close at the next grill): g-14 (three-file `sq_phys_idx` agreement), g-15 (Block §4 row 13 attribution fixed in Wave 1).

## Two items that genuinely need an architect ruling (surfaced, not resolved)

1. **The I18 gate's LRQ-side exact form.** L wired the non-inventive reading (LRQ withholds the *free*; LoadUnit s3 withholds the *completion*; no §3.3 candidate conjunct) and flagged that the gate's precise form is unruled. It is the sole correctness pillar of the ORB swap — worth an explicit ruling to pin `visibility_frontier`'s comparison and the wake.
2. **The `nf=0` segment case.** V stated `nf ∈ 0..7` = field-count − 1 and the `nf=0` meaning, but flagged whether `nf=0` hard-raises or is `UNIT_STRIDE`-equivalent needs a ruling.

## Verdict

Every one of the ~44 valid findings is either **fixed** (the ~34 text/wiring items across all 15 files), **closed by a ruling** (the 4 R-items), or **carried as a flagged gap** (the ADR-silent set). The two reviews' own overstatements (Review A's "Block §7 has ZERO LFST"; Review B's "audit record is honest") and the one dispute (H12) were adjudicated in the response doc, not propagated. The set is now internally consistent at the seams the reviews found broken; **two ruling items remain** before it is fully closed.
