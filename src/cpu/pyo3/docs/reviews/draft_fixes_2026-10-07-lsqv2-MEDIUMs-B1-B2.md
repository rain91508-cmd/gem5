# Draft fixes — 2026-10-07 latest-spec LSQv2 review, the two correctness-relevant MEDIUMs

**Status: DRAFTS ONLY — nothing applied.** Fixes verified verbatim against
spec text at HEAD `9953171463` (the commit the 10-07 review was written
against; working tree clean). Each entry: current text (file:line),
replacement, verification note. Source: the defect list in
`review_2026-10-07-lsqv2-spec-latest-fidelity-coherence.md` (Parts B/E, action
#1). This draft covers B-1 (RAW §0:19) and B-2 (PSQ §3.9:237 + siblings).

**Supersession note:** the 2026-10-06 HIGH-fix draft
(`draft_fixes_2026-10-06-lsqv2-latest-HIGHs.md`) is now STALE — the 10-07
review confirms all its HIGHs (H-A/H-B/H-C) and the carried-over M-3/M-7/M-8
FIXED. This draft supersedes it for the live defects.

---

## B-1 — add the `sta_done` conjunct to RAW's R5 sentence/formula (M1)

ADR §20 M1 (the §20:221 ruling): §13 R5's claim "an addr-unknown store has no
PSQ entry yet … so it is *outside the PSQ*" is falsified by empty-set
universals — a pre-STA store has zero cflows, so `cflow-resident` and
`raw_check_complete` both read TRUE vacuously. **RULED:** both facts gain an
explicit **`sta_done`** conjunct — the PSQ sets `sta_done` on the VSQ entry at
the `write_addr` edge — and both facts read **false** until it is set. The
producer (PSQ §3.1a/§3.4/§3.8) and publisher (Block §0 fact rows, parent §3.4)
are correct; the RAW consumer's governing prose is not (`grep -c sta_done`
in the RAW spec = 0).

### Site 1 — `docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md:19` (the flagged site)

**Current (verbatim), the visibility-condition sentence:**

```
The visibility condition is: *an older store that is **neither (PSQ-resident ∧ its RAW check complete) nor drained***. **It subsumes the addr-ready condition** — an **addr-unknown store has NO PSQ entry yet** (allocation is at STA) and is therefore *outside the PSQ*, exactly like an ORB-resident store: one condition covers **both** the TLB-miss store and the ORB-evicted store.
```

**Replace with:**

```
The visibility condition is: *an older store that is **neither ((PSQ-resident ∧ its RAW check complete ∧ `sta_done`) — both facts read FALSE until `sta_done` is set at the `write_addr` edge, ADR §20 M1) nor drained***. **It subsumes the addr-ready condition** — but a pre-STA store is **not** "outside the PSQ" the way an ORB-resident one is: with **zero cflows** its residency/check universals read FALSE (not vacuously true), so the entry **HOLDS** this frontier (it is live — §3.4's three cases: pre-STA HOLDS · drained LEAVES via `¬drained` · excepting-at-STA passes). One condition still covers **both** the TLB-miss store (held by the `sta_done` conjunct) and the ORB-evicted store (held by the residency/check conjuncts) — the TLB-miss half is what M1's conjunct adds.
```

**Current (verbatim), the per-entry equivalence formula (same bullet, later):**

```
A per-entry VSQ check (`entry.psq_resident ∧ entry.raw_check_complete ∨ entry.drained` over all VSQ entries `< sq_snap`) is **equivalent** to the published frontier
```

**Replace with:**

```
A per-entry VSQ check (`(entry.psq_resident ∧ entry.raw_check_complete ∧ entry.sta_done) ∨ entry.drained` over all VSQ entries `< sq_snap`) is **equivalent** to the published frontier
```

(rest of the sentence unchanged — the frontier consumption stays as written.)

**Verification:** matches PSQ §3.8's settled reading — "no older store that is
(PSQ-resident ∧ check-complete ∧ `sta_done`) and not drained" — and §3.8's
frontier-walk stop condition ("a pre-STA holder (`sta_done = 0`)").
**Counter-risk of leaving it:** a reader implementing RAW §0's registration
from the old sentence releases the registration when the frontier passes a
pre-STA store — reproducing the unrecoverable pre-STA stale-read M1 closed
(retired load, nothing in flight to nuke).

### Site 2 — `docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md:65` (§1.4 `visibility_frontier` row, same M1 strike)

**Current (verbatim):**

```
The registration and release key (ADR 0043 §13 R5). The oldest VSQ entry that is neither (PSQ-resident ∧ check-complete) nor drained, plus the barrier clause (Block I18). Registration: `is_before(visibility_frontier, sq_snap)` — an older store is still invisible (ORB-resident, stale/Nacked, or not yet STA'd) ⇒ this cflow is at risk (§3.1 #1). Release: `is_not_before(visibility_frontier, sq_snap)` — every older store is PSQ-resident-and-checked or drained ⇒ no future writeback can violate it (§3.2 #1). **Subsumes `st_addr_ready_frontier`** (an addr-unknown store has no PSQ entry ⇒ outside the PSQ, same as an ORB-evicted one).
```

**Replace with:**

```
The registration and release key (ADR 0043 §13 R5). The oldest VSQ entry that is neither (PSQ-resident ∧ check-complete ∧ `sta_done`) nor drained, plus the barrier clause (Block I18). Registration: `is_before(visibility_frontier, sq_snap)` — an older store is still invisible (ORB-resident, stale/Nacked, or not yet STA'd) ⇒ this cflow is at risk (§3.1 #1). Release: `is_not_before(visibility_frontier, sq_snap)` — every older store is PSQ-resident-and-checked-and-STA'd or drained ⇒ no future writeback can violate it (§3.2 #1). **Subsumes `st_addr_ready_frontier`** (a pre-STA store HOLDS this frontier — its residency/check facts read false until `sta_done`, ADR §20 M1 — it is not "outside the PSQ" like an ORB-evicted one; the `sta_done` conjunct is what makes the release test sound).
```

### Site 3 — `docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md:167` (§8 Gate-2 follow-up, same M1 strike)

**Current (verbatim):**

```
- **Gate-2 follow-up (§13 R5 — the visibility key):** the registration and release key is **re-keyed from the addr-ready frontier to the VISIBILITY condition** (`visibility_frontier`) — the older store must be **neither (PSQ-resident ∧ check-complete) nor drained**; the rule **subsumes** the addr-ready form (an addr-unknown store has no PSQ entry ⇒ outside the PSQ, like an ORB-evicted one) and closes the missed-violation case (the addr-ready form released registrations while an ORB-resident or not-yet-STA'd older store was still invisible).
```

**Replace with:**

```
- **Gate-2 follow-up (§13 R5 — the visibility key):** the registration and release key is **re-keyed from the addr-ready frontier to the VISIBILITY condition** (`visibility_frontier`) — the older store must be **neither (PSQ-resident ∧ check-complete ∧ `sta_done` — ADR §20 M1) nor drained**; the rule **subsumes** the addr-ready form (a pre-STA store HOLDS this frontier — it is not "outside the PSQ" the way an ORB-evicted one is — as does an ORB-resident store by the residency/check conjuncts) and closes the missed-violation case (the addr-ready form released registrations while an ORB-resident or not-yet-STA'd older store was still invisible).
```

---

## B-2 — reword the `is_frag1` sentences to M5's line-index semantics

ADR §20 M5 (the §20:225 ruling): reuse the dead store-side `is_frag1` bit as
the **line index** — `is_frag1 = 0` ⇒ low line, `is_frag1 = 1` ⇒ high line,
`idx` unchanged. A high-line `translate_req`, **including a PSQ-entry-driven
re-issue**, must present `is_frag1 = 1` (the `idx` is the VSQ id — one value
for both cflows — and `translate_result` echoes no vaddr, so the bit is the
*only* discriminator).

### Site 1 (correctness-relevant) — `docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:237` (§3.9 tag construction)

**Current (verbatim):**

```
(tag = ADR 0022 `is_sq=1`/`is_frag1=0` — the store side never sets `is_frag1`, ADR §15 R4; vaddr, tid, cmd ∈ {st, atom_w})
```

**Replace with:**

```
(tag = ADR 0022 `is_sq=1` + `is_frag1` = the cross-line LINE INDEX (ADR §20 M5: `0` ⇒ low line, `1` ⇒ high line; a single-line access presents `0` — `idx` is the VSQ id, identical for the entry's cflows, so the bit is the *only* discriminator since `translate_result` echoes no vaddr); vaddr, tid, cmd ∈ {st, atom_w})
```

**Verification:** matches the settled form for the identical payload at
StoreUnit §1.2:66 and §3.1 #3:116. **Counter-risk of leaving it:** a model
built from §3.9's tag form gives the high-line re-issue `is_frag1 = 0`,
making its response indistinguishable from the low line's — re-opening on
the re-issue path the indistinguishability M5 closed.

### Site 2a — `docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:61` (§1.3 re-issue output declaration)

**Current (verbatim):**

```
`(tag = ADR 0022 `is_sq=1` + `is_frag1=0`, vaddr, tid, cmd ∈ {st, atom_w}, epoch-checked match)`
```

**Replace with:**

```
`(tag = ADR 0022 `is_sq=1` + `is_frag1` = the cross-line LINE INDEX (ADR §20 M5 — `0` ⇒ low line, `1` ⇒ high line; single-line presents `0`), vaddr, tid, cmd ∈ {st, atom_w}, epoch-checked match)`
```

### Site 2b — same file:61 (the drain hard-wire sentence)

**Current (verbatim):**

```
**The request's `is_frag1` field is hard-wired 0 on this structure's drain** (ADR §15 R4: `is_frag1` is **LOAD-ONLY**; the store side has no fragment concept — §3.5).
```

**Replace with:**

```
**The request's `is_frag1` field is hard-wired 0 on this structure's drain** (the bit is set only on a cross-line store's two `translate_req`s — ADR §20 M5; the drain is not a translate path, §3.5).
```

**Verification for 2b:** the hard-wired-0 **behavior** is correct and unchanged —
Block §2.1:139 settles it ("the drain tags every store request `is_frag1 = 0`
as before — the bit is set only on the two cross-line `translate_req`s");
only the "LOAD-ONLY / no fragment concept" rationale is stale post-M5.

### Site 2c — same file:61 (inbound `StoreDCacheResp` sentence)

**Current (verbatim):**

```
Inbound `StoreDCacheResp` routed by `idx` (the store side never sets `is_frag1`, so the field is 0 on every response this structure consumes; ADR 0022).
```

**Replace with:**

```
Inbound `StoreDCacheResp` routed by `idx` (the drain path always presents `is_frag1 = 0` — the bit is set only on a cross-line store's two `translate_req`s, ADR §20 M5; ADR 0022).
```

### Site 3 — `docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:266` (§3.6 "no UnalignQueue" row)

**Current (verbatim):**

```
**`is_frag1` is LOAD-ONLY** (Block §2.1); every store drain request and every store `translate_req` presents `is_frag1 = 0`.
```

**Replace with:**

```
**`is_frag1` on the store side is the cross-line LINE INDEX** (ADR §20 M5; Block §2.1): a non-cross-line store presents `is_frag1 = 0` on its drain request and its `translate_req`; a cross-line store's two `translate_req`s present `0` = low line / `1` = high line — the *only* discriminator, since `idx` is the shared VSQ id and `translate_result` echoes no vaddr.
```

### Site 4 — `docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:9` (§0 ADRs-carried)

**Current (verbatim):**

```
ADR 0022 (resp routing by idx; **store-side `is_frag1` is dead — R4**: the store drain always presents 0)
```

**Replace with:**

```
ADR 0022 (resp routing by idx; store-side `is_frag1` is the cross-line LINE INDEX per ADR §20 M5 — `0` = low line, `1` = high line — the store drain always presents `0`)
```

---

## Not drafted (other MEDIUMs — one-line fix descriptions)

- **B-3 (StoreUnit:9):** reword the §0 ADRs-carried bullet to the §20 `W4a`/`W4b`
  attribution — `W4b` owns both PSQ-side RAW fires; `W4a` is the DTLB re-issue
  only (its §1.2 already says this).
- **B-4 (ADR §17:195):** strike the sentence per §20:227 — the reconciliation
  rule itself was never applied in the authority document.
- **B-5 (VSQ:138):** withdraw or strike the "128 vs 64 headroom" derivation —
  §20 withdrew it at §3.3b(iii), two pages later in the same file.
- **B-6 (Block:573, StoreUnit:241, MergeBuffer:217):** delete the three false
  `grep = 0` attestations per the §20 closing-note ruling (deletion was ruled,
  not re-certification).
- **B-7 (StoreUnit:67, Parent:58):** `slot: [(vaddr, …)]` → `slot: (vaddr, …)`
  to match the PSQ callee (PSQ:40; M6's per-cflow form).

**LOWs not drafted** (see review Part E #5): RAW:118 `valid` restatement;
five `uops[]` prose sites → `ls_insts[rob_idx]`; Parent:245's missing boundary
assertion; RAW:37 `rob_idx` age-key list; Block:693's counts.

*Drafts prepared at HEAD `9953171463`; upstream verified unchanged (the push
`27a31556db..9953171463` was already in sync with origin at commit time).
Docs-only draft — no spec file was modified.*
