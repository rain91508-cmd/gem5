# Fix log — family S (store), 2026-10-06 fix pass (wave-2 rulings + verified defects)

**Files edited (only these three):**
- `block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (PSQ) — 297 → 308 lines
- `block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (VSQ) — 239 → 265 lines
- `block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md` (SU) — 277 → 281 lines

**Authority applied:** ADR 0043 §15 R1–R5 + §14's four AMENDMENTS (G-1 payload re-key, G-3 settled escape,
R4 ring-distance bound, F1-B epoch rule) + the six verified text defects. **Read-only elsewhere:** Block §0/§2/§4,
RAW, RAR, LRQ, LoadUnit, parent, VectorLSQ, CONTEXT, the register — never edited.

**Verification:** CR = 0 in all three files; zero ragged table rows; every strike leaves a tombstone naming its
ruling. `grep` sweep for the retired terms is tabulated at the end.

---

## 1. R4 — the UnalignQueue DELETION (the largest change)

**Ruling.** A cross-line scalar store = **TWO ordinary cflows** under one VSQ entry. `uq`/`uq_pending`/`xhold`, the
high-side `is_frag1` translate pass, the UQ drain sequencing and **ADR §14 G-13's entire "the high side is a pipeline
half" rule** are deleted. `nsLsElem = 2` for **every** scalar store; `is_frag1` becomes **load-only**.

| # | Home | What changed |
|---|---|---|
| R4-1 | PSQ §0 §7 bullet, §1.1 `write_addr`, §2 (`paddr`, `in_flight`), §3.1, §3.5, §5, §6, §7 | The §7 bullet rewritten as "single address; NO UnalignQueue"; `write_addr` states a line-crossing store arrives as **two slots in one call**, each with its own `line_paddr` + `memory_type`; `paddr` row = "this cflow's own line PA, no second-PA field"; **`uq_pending` struck**; §3.5's "cross-line scalar (UnalignQueue)" drain bullet replaced by "no special case — two ordinary entries, VSQ link-list order" |
| R4-2 | PSQ §0 §2-credits bullet + §3.0/§3.1/§3.5 credit statements | `nsLsElem = 2` for every scalar store; the lifetime arithmetic stated explicitly (aligned `−2/+1/+1`, line-crossing `−2/0/+1/+1`); §3.0's assert now carries both |
| R4-3 | PSQ §8 | **`[g-6]` and `[g-12]` tombstoned as CLOSED by construction**; F-62's `memory_type2` need recorded as met |
| R4-4 | VSQ §0 I1 | Scalar store = 2 credits (was "Scalar = 1 credit"); scalar load = no credit |
| R4-5 | VSQ §3.1 #1 | The admission conjunction's scalar req carries `nsLsElem = 2` |
| R4-6 | SU §0 §7 bullet, §1.0, §1.1/§1.2, §2, §3.1 #2/#3, §3.6, §4, §5, §6, §7, §8 | **§3.6 rewritten end-to-end** (see §5 below); the §1.0 **priority-1 "misaligned tail" row deleted**; `uq`/`xhold` rows struck; `is_frag1 = 0` stated on every store request and on the tag |

**The one judgement call (flagged, not invented) — `[g-cc-split]`, SU §3.6 #2.** With the UQ, `xhold` and the
injected second pass gone, **no authority states the cross-line pass's structure**. SU adopts the read that follows
from the deletions: both line addresses are known at s0 from EA + size, so **one STA pass issues both `translate_req`s
and collects both results at s1** — no second pass, no holding state, nothing to re-inject. Two consequences are
**unsettled by any authority** and are recorded rather than decided: (i) the **tag space** (two outstanding
`ReqTagW` tags for one pass), and (ii) the **`DTLBPorts` census** (Block §2.2 charges `storeAddrPorts` = 2 requesters,
one per pass). Both are **Block §2 / ADR 0022 edits**. The slot/drain semantics do not depend on the answer.

---

## 2. R1 — the PSQ computes `credit_return`

**Ruling.** The PSQ computes the whole cancel return (`nsLsElem` for a not-yet-STA'd uop; `+1`/allocated entry for a
STA'd one). `redirect_clean`'s payload stays `(tid, boundary_vsq_id)`; the `credit_return` field and the `[g-20]`
composition flag are deleted; **the PSQ-side four-mutator invariant is restored**. No VSQ state.

| # | Home | What changed |
|---|---|---|
| R1-1 | PSQ §1.1 `redirect_clean` | Payload reduced to `(tid, boundary_vsq_id)`; the row now says the structure computes the return itself; field + `[g-20]` explicitly deleted |
| R1-2 | **PSQ §2 (new state)** | **`sta_nsLsElem[vsq_id]`** added — the retained `nsLsElem` record that makes the computation possible without any VSQ input. This is the *missing state* the S review flagged (STO-2/PT-H7): the arithmetic needs `nsLsElem` **and** `psLsElem`; `psLsElem` is already derivable here (it allocated those entries), so retaining one field closes the whole gap. |
| R1-3 | PSQ §3.0 | Mutator 4's amount is the locally computed outstanding credit; the not-yet-STA'd / STA'd split stated |
| R1-4 | PSQ §3.7 | Fully rewritten: computation here, both terms named, the deleted carrier recorded |
| R1-5 | PSQ §6 | `test_redirect_clean.py` asserts **no `credit_return` field** and no VSQ-supplied total; `test_credit_owner.py` extended |
| R1-6 | VSQ §0, §1.1 `cancel_after`, §1.2 `redirect_clean`, §2 `nsLsElem`, §3.3 step 3, §6, §7, §8 | `cancel_after` computes nothing credit-related; **`redirect_clean`'s payload loses the field**; the `nsLsElem` row states it is a dispatch record only (nothing reads it for credits); step 3 rewritten; `[g-20]` tombstoned; the `test_redirect_cancel.py` obligation inverted to assert the field's **absence** |

**Note (cross-file check):** Block §2.6 (wave-1's edit, read-only here) already states R1's attribution and "no
`credit_return` field". The two children now agree with it verbatim; the PSQ's `sta_nsLsElem` is the field that
makes Block's statement *implementable* (Block says the PSQ "holds both terms" — before this pass it held only
`psLsElem`).

---

## 3. G-1's deferred fire payload (MC-13) — form (b) adopted, stated in both files

**PSQ §3.9** gains a paragraph "The fire's payload is formed from the entry's OWN fields, and its age key is the
`vsq_id`". It states: the PSQ holds **no `rob_idx`** (0 occurrences — not in the `write_addr` slot tuple, not in
either §2 field table), RAW's age compare is written in `rob_idx`, therefore the fire is unformable as keyed;
**resolution adopted = the ADR's recommended form (b): RAW re-keys its age compare on `vsq_id` for this site**
(VSQ ids are program-order, so the compare is equivalent; `vsq_id` is already in RAW's payload, so no new PSQ state
and **no VSQ reverse `rob_idx_of` export**). Form (a) is explicitly **not adopted**. The same key is stated for the
§3.6 promotion-time fire. **Cross-ref to RAW §3.3 named as the consumer-side edit** (RAW is another family's file).

---

## 4. G-3's AMENDMENT (settled escape) + F1-B + the R4 AMENDMENT

| Ruling | Where it landed |
|---|---|
| **G-3 AMENDMENT (settled escape)** | PSQ §3.4 (dedicated paragraph + the `cflow-resident` flip mentioned as the reason), §3.5 (the pop/free named as the **settling event**), §3.8 (`retire_ready` re-defined with the **"live"** clause); VSQ §3.2 #1b (the walk's live-candidate rule + "a reader must not add a settled entry back"), §2/§3.2 #1a (FREE/DEALLOC named as the settling event), §6 (`test_r4_retire_vs_free.py` obligation) |
| **F1-B (fire once per (cflow, epoch), re-fired on re-promotion)** | PSQ §3.6 (the once-per-entry block **rewritten to the ruling**: re-fire is intended and required, the sticky form rejected, the reader-guard's P0–P3 role restated), §3.9 (same rule at the deferred site); VSQ §1.2 row |
| **R4 AMENDMENT (ring-distance bound)** | **VSQ §3.3b — a new subsection**, the bound's home: the free-rule derivation stated as necessary-not-sufficient, the counterexample, the sufficient condition, and the **hard assert `surviving-reference span < VSQSize/2`**; the generation-tag alternative flagged as an architect choice. Echoed at VSQ §0 (R4 bullet), §3.2 #1b, §6, §7; PSQ §8 records it is the VSQ's home |
| **R2 (zero-participation load uop)** | Load-side; no S-family site needs it. PSQ §3.3's `incomplete`/`C_SMF` path already covers "no candidate" for the store side — **not cited, nothing to change** |

---

## 5. The verified text defects

| Defect | Fix |
|---|---|
| **PSQ:18 — third I16 site** ("RAW registration eligibility") | Deleted; §0 §4 bullet now states **"MATCH-SITE ONLY, TWO SITES (G-5)"** with the strike recorded (H12). |
| **SU:18 — same third site** ("the RAW query/registration sites") | Rewritten to the two match sites with the same strike note. |
| **PSQ:195 — `visibility` def: check-complete conjunct + the "near-equivalent" claim** | The conjunct **is** present (clause (b)) — untouched. The withdrawn claim is now recorded (rather than only alluded to) in §3.8 and asserted differentially in `test_frontiers.py` ("a PSQ-resident entry whose RAW check is in flight must HOLD `visibility` while it PASSES `st_addr_ready`"). |
| **PSQ:193/`:197` barrier clause; `:197` vs `:202` self-contradiction** | `st_addr_ready` redefined as **"all its cflows PSQ-resident AND none stale/Nacked, or drained"** + the barrier clause kept. The added **"none stale/Nacked"** term is what resolves the contradiction with `:202`: a stale/Nacked cflow **is** `allocated` and `ps_idx`-housed, so a residency-only reading let a stale store **pass** the frontier the next paragraph says it must not. (Same class as the audit's PT-H1.) |
| **PSQ:296 + VSQ:238 — stale `[g-21]` "the parent never published `retire_ready`"** | Both **struck and replaced by corrective notes** recording that the parent §3.4 carries the row, the barrier clause, and the `[g-R5-facts] CLOSED` marker. The genuine residual (the parent-side W-row that clocks the fact rows) is kept, in the `[g-dealloc-source]` class. |
| **`[g-21]`/`[g-22]` double-booked** | **Neither id is used in these three files any more.** PSQ §8 records each collision and the tombstone; the register action is named for the next consolidated pass. |
| **SU:80 vs SU:127 (RAW-fire owner) — `[g-19]`** | **Closed, not merely stated.** The discriminator is the `write_addr` **return**: one allocated id per slot, **structure-qualified** (`ps_idx` = PSQ-resident, `orb_idx` = ORB) — which the PSQ must return anyway for §3.1's linking. So this block fires site 1 **iff the slot came back as a `ps_idx`** and nothing for an `orb_idx`. Reading (β) is explicitly not adopted (it would fire a slot for a not-yet-forwardable entry). Both the §1.2 C1-10a note and §3.2 #1b now state the same rule; §8 `[g-19]` is a CLOSED tombstone with the residual (`[g-V4-adjacent]`/`[g-16]` W-row attribution + the id-encoding detail) named separately. |
| **SU:69 ragged row** | Re-checked: **not ragged** (per-row cell-count scan = 0). No edit. |
| **VSQ:103 — "FREE can only follow RETIRE" falsified by `cancel_after`** | The claim is **not** simply deleted: §3.2 #1a now states **the two classes that free without retiring** (a cancel-then-survive stopped NT/NC store; a vacuous placeholder), says the invariant is **`allocated`-lifetime, not pointer ordering**, and **scopes** the surviving "no pass" claim to the **drainable** class (where it is true, because `canWB` gates drain). §3.2 #5's assert and §3.3 step 2 are scoped to match. |
| **VSQ:60 — undefined `retired` field** | **Removed** from the export set (three fields: `{executed, barrier, barrier_processed}`), with the reason recorded (retire is a pointer advance, no port sets a bit). |
| **SU §3.4 #2 — `sc_eval` polls `PSQ-addrValid` (undeclared cross-child read)** | **Re-routed, and the field declared.** `sc_rec` gains a **local `addr_valid`** written at this block's own STA s1 effect edge (the same edge that writes the PSQ entry's `addrValid`); the poll gates on `sc_rec.valid ∧ sc_rec.addr_valid`. §1.3's read list is unchanged and now true; §2's `sc_rec` row is the declaration; §6 `test_sc.py` asserts the poll reads the local field. |
| **R2 cross-ref (zero-participation load uop)** | Load-side; not cited by these files — nothing to change (see §4). |

---

## 6. New inconsistencies introduced or left flagged (honest list)

1. **`[g-cc-split]` (new, SU §3.6 #2)** — the cross-line pass's **tag space** and the **`DTLBPorts` census** are
   unsettled by ADR §15 R4 (which rules the outcome, not the plumbing). Flagged, not invented; both are Block §2 /
   ADR 0022 edits. **This is the sharpest open item this pass created.**
2. **`psLsElem` still occurs in the VSQ (6×)** — every occurrence is inside a *corrective* sentence ("this structure
   holds no `psLsElem`", "the VSQ cannot compute…") or R1's own restatement. **No live normative use.** A grep-based
   sweep would flag it; the classification is "inside a deletion statement".
3. **`credit_return` still occurs in the VSQ (9×) and PSQ (9×)** — likewise all inside deletion/tombstone text.
4. **PSQ §0's `[g-19-carry]` note** — still says the SU side "leaves the residency notice open"; the SU side is now
   **closed** (`[g-19]`). PSQ's note says "this structure's side of it is now decidable" and "no new notice is
   needed for it" — which is consistent, but it does not mention that the SU half has since closed. **Left as is**
   (it is PSQ's cross-ref note, and its content is still true); named here for the reviewer.
5. **Block §2.1's `is_frag1` note** flags `[g-frag1]` as an architect choice (`ReqTagW`'s dead bit). These files
   present `is_frag1 = 0` on all store paths, which is **consistent with either** outcome of that flag.
6. **`[g-6]`/`[g-12]` are tombstones in these files but `open` in the consolidated register** — the register's next
   pass must close them (recorded in the Block fixlog's own note too).

---

## 7. Retired-term grep sweep (final state of the three files)

| Term | PSQ | VSQ | SU | Classification |
|---|---|---|---|---|
| `UnalignQueue` | 5 | 0 | 8 | all strike notes / deletion statements |
| `uq_pending` | 6 | 0 | 0 | all strike notes |
| `uq` (bare) | 5 | 0 | 10 | all strike notes |
| `xhold` | 3 | 0 | 12 | all strike notes |
| `is_frag1` / `frag1` | 10 | 0 | 8 | live where **load-only is asserted** (`= 0` on store paths); rest are strikes |
| `credit_return` | 9 | 9 | 0 | all deletion/tombstone statements |
| `Scalar = 1` / `scalar needs 1` | 0 | 0 | 0 | clean (the one VSQ occurrence replaced by `nsLsElem = 2`) |
| `[g-20]` | 4 | 6 | 0 | all tombstones |
| `[g-21]` | 1 | 1 | 0 | strike notes only (id relinquished) |
| `[g-22]` | 4 | 0 | 0 | strike notes only (id relinquished; StoreSet owns it) |
| `[g-6]` / `[g-12]` | tombstoned | — | tombstoned | CLOSED by construction |
| CR / ragged rows | 0 / 0 | 0 / 0 | 0 / 0 | clean |
