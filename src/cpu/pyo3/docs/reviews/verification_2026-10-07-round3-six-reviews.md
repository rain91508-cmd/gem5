# Round-3 verification — the six reviews re-checked against the post-restructure state

**Task.** Third independent pass: for each of the six 2026-10-06/07 LSQv2 reviews, are its findings now addressed? Verified at commits `8f43ddc00f` (round-3 start) and after the round-3 fixes.

**Method.** One agent per review (R1 and R4 split into separate agents after repeated API failures on the combined scope), each given the **items still open at round 2** so they checked directly rather than re-enumerate. Every check was **by reading** the current text — a `~~struck~~` note is a tombstone, not a live claim. Four agents, all completed; no INVALID findings.

**Classification:** ADDRESSED / PARTIALLY (which half) / STILL OPEN / MADE MOOT (a superseding change removed the subject) / WRONG-FIX (the fix introduced a new problem).

---

## 1. The tally

| Review | Addressed | Partial | Open | Moot | Wrong-fix |
|---|---|---|---|---|---|
| **R1** (panel B) | 8 | 1 | 1 (`nuke_out` — fixed after this report) | 0 | 0 |
| **R2** (sibling panel) | 9 | 4 | 2 | 0 | 0 |
| **R3** (comprehensive) | 17 | 4 | 1 | 0 | 1 (mine) |
| **R4** (generation five) | 15 | 1 | 0 | 1 | 0 |
| **R5** (single-agent) | 6 | 1 | 0 | 0 | 0 |
| **R6** (latest-state) | 2 | 1 | 2 | 0 | 0 |
| **Total** | **57** | **12** | **6** | **1** | **1** |

Of the 6 remaining "open", most were **ruled and dispatched during this round** (`nuke_out`'s carrier, `write_data`'s arity, the TB load-req shape) and are fixed in the same batch. The rest are registered architect items, not text defects.

**R4's three F1s re-confirmed as holding** (F1-1 the M4 shape carrier; F1-2 `storeList.pc` + the §3.2 #0 resolver; F1-3 the `sta_done` conjunct).

**R3's F-17 walks:** 6 of 7 now bounded. The last — the PSQ frontier-fact walk — is *declared* out-of-scope in the file rather than silently unbounded, and its cross-reference to "VLQ §5" was stale (VLQ's walk was bounded in this cleanup).

---

## 2. The dominant round-3 finding: fixes that stop one file short

**Three of round 3's defects are artifacts of round 2's fixes**, and all three share one signature — the edit landed where the ruling was *named*, not where it was *referenced*:

| Round-2 fix | Applied at | Missed at | Consequence |
|---|---|---|---|
| `elem_to_cflow` → the PSQ/ORB buffer | PSQ, VectorLSQ | **StoreUnit — the map's own builder** | the producer still pointed at the old `vstd[u]` home, contradicting the consumer |
| the load-side beat shape (ADR §14 G-2/E5) | Block, LoadUnit | **TB `:127`** | the TB still typed `data_out?` with no `bank_map`, and **attested** it matched Block — false |
| the parent's `§1.2` → `§1.2b` | the bodies | **the "Wiring: parent §1.2 rows" banner** (10 files) | the citation class the fix was removing, in the file that recorded the fix |

Plus two more of the same shape caught in round 3: a **new** dangling `PSQ §3.1a` at `parent:152` (introduced while fixing Block's), and `Block §7`'s "re-measured" counts that were **restated from a stale measurement** rather than re-measured.

**This is the reviews' own thesis, now operating on the cleanup that was written to fix it:** a cross-file ruling propagates to the files that name it and stops there — and the referencing site is frequently the **producer**, which is the least obvious place to look. It is why every agent's "complete" is checked from the consumer side, and the reason each round's verification has found work the round before it missed.

**The corrective discipline, stated once:** before applying a cross-file ruling, **enumerate the consumers**; after applying it, **verify from the consumer side**. Neither is mechanical today, and that is the gap.

---

## 3. Wrong-fixes and overclaims of my own (all corrected)

Four statements I or the passes made that the text did not support — each caught by a verifier, not by me:

1. **ADR §20's R4 ruling** said the two pinning lemmas "bound the span below `VSQSize`, making the assertion **derived**". They do not: they are sound for the drainable and live-registration classes, but the spec names **two more classes they leave unpinned** (the cancel-then-survive free; the `block_ref`/`ss_dep.sq_idx` predicted-store carriers), and the derived bound is *weaker* than the assert's `< VSQSize/2`. The spec had this right; **my ADR paragraph contradicted it.** Corrected to "the lemmas land; the assertion remains an assert with a named residual".
2. **ADR §20's case-collision paragraph** claimed the "55 flags (36+15+3)" line was "corrected in place". It was not — the line still read 55. Now corrected to 54 with the arithmetic stated.
3. **`ls_insts[]` transferred a defect rather than closing it.** `uops[]` had no admission gate (review BLK-09); the restructure preserved the field set but **not the gate**. The successor table had no bound, no admission term, and no table-full case. Fixed by adding the term (depth stays an open parameterization item, but the gate must exist).
4. **Three "re-measured" counts** at `Block §7` were restated, not re-measured (`"bank map"` 53→54; `LqIdxW` 7→8; three stale `StoreSetCL` line numbers).

The unifying lesson: **"the ruling is applied" ≠ "the concern is addressed."** A restructure that re-homes a field set without re-homing the *constraint* the reviewer was asking about has moved the defect, not removed it — and a count labelled "re-measured" that was not is worse than an admitted guess.

---

## 4. Status after round 3

The 15 `LSQv2_*` specs: **15/15 LF-only, 0 malformed tables, 15/15 `§0–§9` skeletons**, no live open-markers. Six reviewer-items remain open, all registered architect items rather than defects — the `ls_insts[]` depth, the R4 sizing proof for the two unpinned classes, the G-7(ii) `stale_epoch` scope (resolved), `vstd[]`'s explicit back-pressure statement, and two naming/citation cleanups routed to the fix batch.

**No settled mechanism has been re-opened across all three rounds.** The architecture has now survived seven review generations unchanged; every defect in this round is an application, carrier, register or completeness gap.

*Verification-only round plus the fixes it triggered. The corrections to my own rulings (§3 items 1–4) were made in ADR 0043 §20 and the spec text.*
