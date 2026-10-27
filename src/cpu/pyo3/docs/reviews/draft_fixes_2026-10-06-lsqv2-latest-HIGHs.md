# Draft fixes — latest-spec LSQv2 review HIGHs (2026-10-06)

**Status: DRAFTS ONLY — nothing applied.** Fixes verified verbatim against
spec text at HEAD `eabc1d9e62`. Each entry: current text (file:line),
replacement, verification note. Source: the defect list in
`review_2026-10-06-lsqv2-spec-latest-fidelity-coherence.md` (Parts B/E).

---

## H-A — invert the `is_before` formula (Block §0:57, RAW §0:23)

### Site 1 — `docs/block_spec_cl/LSQv2_Block_Spec.md:57` (the set's ONLY predicate definition)

**Current (verbatim):**
```
`is_before(a, b)` ≡ `0 < ((a − b) mod 2·N) < N` — `a` is strictly **older** than `b`;
```
**Replace with:**
```
`is_before(a, b)` ≡ `0 < ((b − a) mod 2·N) < N` — `a` is strictly **older** than `b`;
```

**Same row, the ADR-0042 citation (same line, later in the row):**

**Current (verbatim):**
```
(ADR 0042 discipline — the same form ADR 0042 §"HW shape" states as `0 < ((a − b) mod 2·N) < N`),
```
**Replace with:**
```
(ADR 0042 discipline — the same form ADR 0042 §"HW shape" states as
`0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize`, i.e. second-operand-minus-first,
`0 < ((b − a) mod 2·N) < N` in the generic `(a, b)` spelling),
```
Flag for the architect: Block §0's genericization of ADR 0042's HW shape into
`(a − b)` is the inversion — ADR 0042's named form is `(sq_snap − store_sq_alloc)`
(load-side minus store-side) for "store O older than the load", which is the
`(b − a)` direction. Re-confirm against ADR 0042's actual text when applying.

**Verification (counter-case, computed, not cited):** frontier F=12, `sq_snap` S=11.
Old formula: `(12−11) mod 256 = 1 ∈ (0,128)` ⇒ `is_before(F, S)` TRUE ⇒
`is_not_before(F, S)` FALSE — contradicts the row's own prose ("the frontier
has advanced **to or past** `sq_snap`"). New formula: `(11−12) mod 256 = 255 ∉
(0,128)` ⇒ `is_before` FALSE ⇒ `is_not_before` TRUE. Matches prose; matches
ADR 0042's HW shape.

### Site 2 — `docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md:23` (the replication)

**Current (verbatim):**
```
`is_before(a,b)` ≡ `0 < ((a−b) mod 2N) < N`, `a` strictly *older*; `is_not_before := ¬is_before`),
```
**Replace with:**
```
`is_before(a,b)` ≡ `0 < ((b−a) mod 2N) < N`, `a` strictly *older*; `is_not_before := ¬is_before`),
```

Scope note: the row also states "This spec cites that row and redefines
nothing", so after the fix the RAW side needs no further change — the
mechanism rows follow the prose convention already (~71 use sites set-wide).

---

## M-G — define `is_after` (companion to H-A)

`is_after` is used but never defined (RAR §3.1/§3.3/§3.5, Replay §3.2,
StoreSetCL §3.4; Block §0 calls it "the distinct `is_after`" with no formula).
Once H-A lands, add to Block §0's predicate row:

**Proposed (new text for Block §0, appended to the predicate row):**
```
`is_after(a, b) := is_before(b, a)` — equivalently `0 < ((a − b) mod 2·N) < N` —
`a` is strictly **younger** than `b` (the non-strict complement is
`is_not_after`). Used over VSQ ids, VLQ `lq_idx` space, and the RAR oldest-first scans.
```

---

## H-B — RAR §0's g-P3 bullet still names `rob_idx` (RAR:19)

### `docs/block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md:19`

**Current (verbatim):**
```
- **g-P3 (age matrix — not RAR's):** RAR's only age key is the registered entry's `rob_idx` (cyclic
  half-range compare, §3.4) plus the VLQ's `ld_wb_ptr` filter (§3.3). ...
```
**Replace with:**
```
- **g-P3 (age matrix — not RAR's):** RAR's only age key is the registered entry's `lq_idx` (cyclic
  half-range compare over `2·VLQSize`, §3.4 — the H18 re-key) plus the VLQ's `ld_wb_ptr` filter (§3.3).
  `rob_idx` is the squash key and the violation payload's anchor field only — NOT the violation age key.
  ...
```
(rest of the bullet unchanged — the VSQ age-matrix sentence already reads correctly)

**Verification:** the H18 re-key already landed at RAR:71 (§3.4 row:
"`**NOT the violation age key (H18)**` … The age key is `entries[i].lq_idx`")
and RAR:74 ("The violation AGE key (H18)"). The §0 summary is the only stale
site; §3.4 contradicts it today. Counter-risk of leaving it: an implementer
building the violation age compare off §0 writes `is_after(entries[i].rob_idx,
Q.rob_idx)`, which is vacuously false for two sibling uops of one instruction
(every sibling shares `rob_idx` under D-1=B) — the intra-instruction RAR
violation never fires.

---

## H-C — `execute_vec_load` payload: add `mb_index, lq_idx` at Parent:55 and VectorLSQ:47

The ruled g-L15 10-arg form (ADR §16) — verified verbatim at
Block:355 and LoadU:59:
```
(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN], mb_index, lq_idx)
```

### Site 1 — `docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:55` (W2, the issue-router edge)

**Current (verbatim):**
```
`execute_vec_load(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])`
```
**Replace with:**
```
`execute_vec_load(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN], mb_index, lq_idx)`
```

### Site 2 — `docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:47`

**Current (verbatim):**
```
| `execute_vec_load` | Issue router (W2) | `(tid, rob_idx, **uop_idx**, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])` — the Block §3.5(a) E4a operand set **with the M18 per-uop selector** |
```
**Replace with:**
```
| `execute_vec_load` | Issue router (W2) | `(tid, rob_idx, **uop_idx**, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN], mb_index, lq_idx)` — the Block §3.5(a) E4a operand set **with the M18 per-uop selector**, plus the g-L15-ruled dispatch-latched echoes (ADR §16): `mb_index` = the uop's MergeBuffer merge-slot handle (`alloc_slot` echo, written into the LRQ entry's `mb_link` at cflow generation), `lq_idx` = the VLQ entry (the load-side record-key bridge) |
```

**Verification:** `execute_vec_store` is consistent everywhere (9-arg incl.
`uop_idx`, no missing fields) — the defect is load-side only. Missing
`mb_index`/`lq_idx` on the W2 router edge means the ruled dispatch-latched
echoes never reach the coalesce stage — breaking the `lq_idx` record-key
bridge and the `mb_link` join (LoadU:59 documents both consumers).

---

## Not drafted (architect decisions, not text fixes)

- **g-store-pc-carrier wiring** (M-E): title says CLOSED, body says open —
  either land §18's "StoreSetCL resolves `pc` from `storeList`" (document the
  `pc` retention field + PSQ-side wire) or downgrade the closure to the honest
  predictor-quality residual. Needs an architect choice.
- **R4 ring-distance bound provability** (Q3): either state the reference
  enumeration + the two pinning lemmas, or rule the generation-tag alternative.
  Needs an architect choice.

*Drafts prepared at HEAD `eabc1d9e62`; upstream verified unchanged
(`git ls-remote origin pycpu` = `eabc1d9e62`, 2026-10-07T00:2xZ). Docs-only —
no spec file was modified.*
