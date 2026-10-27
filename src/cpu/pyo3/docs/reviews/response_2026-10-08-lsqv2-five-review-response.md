# Response: the five 2026-10-07/08 LSQv2 reviews, adjudicated

**Task.** Read the five new reviews, validate each reported issue against the current spec text,
and propose a solution for every one that holds.

**State reviewed.** HEAD `27a31556db` plus the three commits pulled from `origin/pycpu`
(`9953171463`, `194c94aa9b`, `f65523f9e2` — which *carry* three of the five reviews).
No spec file was modified by this response.

**Method.** Each review read end-to-end; then **four independent verification agents** —
store/PSQ blockers, M1/M5/M6 propagation, load-side coherence, external obligations — each
instructed to return VALID / INVALID / PARTIAL with `file:line` quotes, and to flag claims whose
*direction* the reviewer got wrong even where the site is real. ~15 claims additionally checked
by hand. Line numbers were re-derived from content; a citation that does not carry its quoted
text is reported as anchor drift, which is itself a finding.

---

## 1. The five reviews

| | File | Scale | Headline |
|---|---|---|---|
| **V1** | `lsqv2-delivered-state-review-2026-10-07/REVIEW-lsqv2-delivered-state.md` (+16 `A*` sub-reports, `_main-agent-findings.md`, `_coverage-matrix.md`) | 16 reviewers, **634 requirement rows** | 3 blockers (B-1, B-2, B-6) + B-3…B-10; the `Homes:` instrument cannot find an unlisted dependent |
| **V2** | `review_2026-10-08-lsqv2-spec-adr0043-comprehensive-review.md` | 10 reviewers + 3 adversarial verifiers | converges on B-1/B-2; adds B-3…B-7; `O-1`…`O-13`; **two claims refuted, one fabricated quote caught** |
| **V3** | `review_2026-10-08-lsqv2-spec-comprehensive.md` (中文; 11 units in `_lsqv2_comprehensive_2026-10-08/`) | B = 6 · M ≈ 28 · m ≈ 60 | B-1 `is_frag1`, B-2 ORBSize, B-3 VSQ `sta_done`; B-4/B-5/B-6 are **authority-layer** |
| **V4** | `review_2026-10-08-lsqv2-spec-adr0043-full-fidelity-coherence.md` | single main agent, §12→§20 coverage matrix | F-1 the IQ split, F-2 the PSQ §8 tombstone, F-3, F-4 |
| **V5** | `review_2026-10-07-lsqv2-spec-latest-fidelity-coherence.md` | coordinator + 4 workers | 4 PARTIAL + **B-1…B-7 MEDIUM** + L-1…L-5; record-integrity audit |

**Independent corroboration, where it occurred.** V1 and V2 were written by different sessions
against the same commit and cite each other only as convergence, never as authority. V3 and V5
were written independently of both. Seven findings are reached by **two or more** reviews; four
by **three or more**.

---

## 2. Tally

| Verdict | Count |
|---|---|
| **Blocker** (machine cannot make progress, or a correctness hole re-opens) | **7** |
| **VALID, S1/major text defect** | ~30 |
| **VALID, but framed wrong or over-counted** (PARTIAL) | 8 |
| **INVALID / refuted** | 5 |
| **Moot or already registered elsewhere** | 4 |

**No finding re-opens a settled mechanism.** Every blocker is a *conjunct, a carve-out or a clear
edge* that a prior ruling added to three of four places — the same shape every round has found.

---

## 3. The seven blockers

### BLK-1 · a VSQ-only placeholder never leaves `retire_ready` — the ROB head wedges at the first FENCE
**VALID** — V1 **B-1**, V2 **B-1** (V2's "single most important finding"). Verified by hand at both ends.

`PSQ:230` defines `retire_ready` = *"the oldest VSQ entry that is **live** … and not yet
(`sta_done` ∧ all cflows **PSQ-resident** ∧ its **RAW check complete**)"*. A FENCE / aq-load
anchor takes no PSQ slot and no credit and **never calls `write_addr`** (`StoreUnit:117`), so
`sta_done` is permanently `0` (set only at that edge, `PSQ:77`), the inner conjunction is false,
and *"not yet false"* is always true — the placeholder is permanently in the candidate set, and
the pointer stops at it. `VSQ:46` gates `set_can_wb` on `executed ∧ retire_ready covers it`, so
the placeholder never retires, and everything behind it is unretirable.

**The decisive asymmetry is inside the set, not between files:** `PSQ:228` qualifies
`st_addr_ready` with **"(with store bytes)"**, `Block:391` qualifies `data_ready` the same way —
and `retire_ready` at `PSQ:230` / `Block:49` / `Parent:152` has neither the qualifier nor a
barrier clause. The consumer states the rule the producers do not: `VSQ:108` *"A placeholder
**was never a candidate** in that set"* and `VSQ:132` *"its retire gate is exactly
`barrier_processed`"*.

**Why no gate found it:** no flag names it, no seam disagrees (the parent publishes exactly what
`§3.8` says), and every per-file read of the *reading* file is correct.

**Solution.** Add the placeholder carve-out to `retire_ready` at the three sites — `PSQ §3.8`,
`Block §0` I17 / the §3.6 frontiers row, `Parent §3.4`. **Do not** fix it by letting
`set_barrier_processed` set `sta_done`: the PSQ owns that edge, no port exists, and it would
falsely record a placeholder as STA-done for `st_addr_ready` and `data_ready`. Also correct ADR
§20 M3's companion list, which fixed the **FREE** frontier's FENCE wedge and never re-touched
`retire_ready` — *type: text fix (3 sites) + one ADR companion-list line.*

---

### BLK-2 · a mid-allocation cancel strands `psLsElem − k` credits
**VALID** — V1 **B-2**, V2 **B-2**. Verified with explicit arithmetic.

Three live rules that jointly do not conserve:

| Rule | Text |
|---|---|
| ADR §20 **M6(a)** / `PSQ:122` | the release `nsLsElem − psLsElem` fires **once, at the call that begins the allocation** — *"no counter, no partial-release rule"* |
| ADR §20 **M6(d)** / `PSQ:132` | `write_addr` is per-cflow, so entries allocate across `psLsElem` **cycles** |
| ADR §15 **R1** / `PSQ:220` | cancel return is **binary**: pre-STA ⇒ full `nsLsElem`; STA'd ⇒ `+1` per allocated entry, *"and returns nothing extra"* |

```
reserve (dispatch)   : −nsLsElem
STA release (call 1)  : +(nsLsElem − psLsElem)
cancel return (§3.7)  : +k                (k = entries actually allocated)
──────────────────────────────────────────
net                   = k − psLsElem  < 0   for 1 ≤ k < psLsElem
```
cross-line scalar → **1 stranded**; maximal vector uop → **up to 15**. Pre-STA (`k=0`) and
aligned scalar (`psLsElem=1`) both conserve.

**Reachability is established, not assumed:** `PSQ:260`'s intra-pass order runs `redirect_clean`
at step **1** and `write_addr` at step **4**; the run is multi-cycle (`PSQ:132`, `StoreUnit:183`);
`StoreUnit:194` drops the tail calls on flush; and `PSQ:132`'s *"double-STA = protocol bug"*
makes the remainder unrecoverable. **A search for an indivisibility assumption across all 15
specs and the ADR returned zero hits.**

**Aggravating:** the spec's own test obligation is unsatisfiable as written — `PSQ:285` requires
*"the post-cancel `free_credits` equals pre-dispatch for a canceled uop of either kind"*, and a
partially-STA'd uop is STA'd under §3.7's own wording. `free_credits ≥ 0` cannot catch it either
(the counter is under-counted, never negative).

**Solution.** *Requires an ADR §20 M6 amendment, not a spec edit.* Latch `psLsElem` at the
allocation-beginning call (already known there, `PSQ:130`) and have §3.7's mutator 4 return `+1`
per freed entry **plus `psLsElem_latched − k`**; extend §15 R1's taxonomy with the
partial-allocation case. Homes: `PSQ §3.7`, §3.0's four-mutator sentence, `PSQ §2`'s
`sta_nsLsElem` row, and the ADR.

---

### BLK-3 · the `drain` frontier's `¬drained` escape cancels M1's hold
**VALID, and rated *blocker* rather than V2's "major"** — V2 **B-3**. The severity in the review
is understated: this is the M1 hole itself, re-opened.

- `PSQ:224` claims *"**All four** of the residency/check/address facts carry the `sta_done`
  conjunct of ADR §20 M1"*. Only **three** do: `:228` ✓, `:230` ✓, `:231` ✓ — **`:229` (`drain`) ✘**.
- `PSQ:52` defines the fact as *"drained (link list empty ∧ ORB-residency empty)"*. A **pre-STA**
  store has an empty link list and empty ORB ⇒ `drained = TRUE`.
- `PSQ:231`'s `visibility` holds at an entry where `(a ∨ b) ∧ ¬drained`. With `drained = TRUE`
  the escape fires and the entry **passes** — and the same bullet then asserts *"**A PRE-STA entry
  HOLDS this frontier, explicitly (ADR §20 M1)**"*. **The two sentences in one bullet cannot both
  hold.**
- The hoped-for defence is absent: `Parent:150` states `drain_frontier` in the same **state** form
  (*"oldest VSQ entry not fully drained (link list empty ∧ ORB-empty)"*), not event form. Only the
  `W20 uop_drained` *transport* is event-flavoured.
- The `drain` frontier is a live gate input — AMO-DRAIN / `C_ST`, `C_SMF`, `has_stores_to_wb`
  (`Parent:150`, `LoadUnit:89`).

**Corroborating signal that this is an oversight rather than a design choice:** the authors patched
exactly this vacuity class for placeholders — `PSQ:228` *"(a zero-cflow placeholder would otherwise
be vacuously passed)"* and `Parent:150` *"a zero-cflow placeholder would otherwise drain vacuously
(the same vacuity PAR-5 closed on `sq_empty`)"* — and the barrier flag covers **placeholders**,
never a pre-STA **store**.

**Solution.** *Architect.* Give `drained` the `sta_done` conjunct, **with a placeholder carve-out**
(a FENCE has no `sta_done` either, and without the carve-out the fix wedges `drain` at every FENCE
— the twin of BLK-1). Then correct `PSQ:224`'s "All four" to describe what the four facts actually
carry. Homes: `PSQ §1.2`'s fact row, §3.8 bullets `:229`/`:231`, `Parent §3.4`'s
`drain_frontier` / `visibility_frontier` rows.

---

### BLK-4 · `sta_done` has no clearer on the normal path
**VALID** — V1 **B-6**, V2 §6.1 (major), V3 **B-3** (partial), V5 **B-1** (partial).

Census of all **104** occurrences across the 5 files that carry the token (Block 50, PSQ 42,
parent 6, StoreUnit 5, LoadUnit 1; the other 10 files = 0):

- **SET** — one edge only: `PSQ:77` / `:130` / `:132` / `:249` / `:279`, all at `write_addr`.
- **CLEAR** — **one site only**: `PSQ:220`, the cancel/redirect path.
- **§3.5 (drain pop, where the entry is actually freed)** — clears *"the ctrl entry"* and frees
  the credit; **no `sta_done` token anywhere in the section.**
- **VSQ = 0 occurrences**; the parent's 3 are reads.

**The sibling asymmetry is the proof.** Both neighbouring per-uop records state a clear edge that
`sta_done` lacks:
- `PSQ:69` `nsLsElem_resv` — *"latches … at the admission edge; **it is cleared at the uop's
  free/dealloc**"* — and is **re-latched at admission**, so a recycled id refreshes at birth.
- `PSQ:75` `sta_nsLsElem` — *"written once per uop … **and cleared at the uop's free/dealloc**"*.
- `PSQ:77` `sta_done` — *"**SET** by this structure at the `write_addr` edge"* — **no clear clause
  of any kind.** `Block:45`'s *"and **clear until then**"* describes the initial state, not a
  FREE-edge clear.

**Consequence.** Store A occupies `vsq_id = k`, reaches STA, drains, frees; the ring recycles `k`
to store B. **B is born `sta_done[k] = 1` while pre-STA with zero cflows**, so `cflow-resident`
and `raw_check_complete` both read TRUE by empty-set vacuity — `visibility` and `retire_ready`
pass a pre-STA store, a younger load releases its RAW registration and completes, and B's late
`write_addr` finds nothing in flight to nuke. **That is the exact failure M1 was ruled to close,
on the second and every later occupant of every VSQ id** — `VSQSize = 128`, so it recurs every
128 stores.

**Solution.** *Architect decision (clear at the admission edge, symmetric with the
`nsLsElem_resv` latch, or at FREE/DEALLOC).* Then state it at Block `§0 sta_done` + `§2.6`,
`PSQ §2` and `§3.0`, and add a §7 obligation that drives **two successive occupant uops of one
VSQ id**.

---

### BLK-5 · the load-side squash is keyed two incompatible ways
**VALID** — V2 **C-4 / B-7**, labelled `S` (single-source, "verify before editing"). **Now
confirmed by independent verification.**

| Key | Sites |
|---|---|
| **`rob_idx`** (uop-granular) | `LRQ:43` payload `(tid, flushed_rob_idx_set)` · `LRQ:152` *"free entries whose `uop.rob_idx` is flushed"* · `RAR:71` *"`rob_idx` … **Squash key** … Under D-1=B every sibling … shares `rob_idx`"* · `RAW:46` · `LoadUnit:63` · MB · VectorLSQ · Q-5′ |
| **position / VSQ-id** | `VLQ:36` `cancel_after(tid, boundary_pos)` — *"position > boundary_pos"* · `VLQ:15/:62` *"`rob_idx` is **NOT** unique per uop"* |

**The parent itself is split**: `Parent:121` (order 1, position) vs `Parent:127` (order 5,
`robIdx`). **No reconciler text exists anywhere** — no expansion step, and LRQ/RAR contain **0**
occurrences of `uop_idx`.

**The set names the defect class on the store side and leaves the load side on `rob_idx`**:
`StoreUnit:194` — *"a `rob_idx`-only filter would **kill or spare the wrong sibling**"* — and
`StoreUnit:244`'s `test_redirect_key.py` drives a redirect that kills only the younger sibling
while the older sibling's pass survives; `TestbenchInjection:104` makes `(rob_idx, uop_idx)` a
legal boundary.

*Reachability caveat, recorded honestly:* no text states redirect boundaries are
instruction-granular, so nothing rebuts the reviewer; and R2 drain-then-trap means the *trap* case
has no live older-sibling LRQ entries to over-kill. The residual damage is the LoadUnit kill pass,
Q-5′ marks, MB slots and VectorLSQ records — all `rob_idx`-keyed.

**Solution.** *Architect.* Either re-key the load-side squash on `(rob_idx, uop_idx)` for parity
with the store side, or state that a redirect boundary is instruction-granular and make `VLQ`
agree. Homes: `LRQ §3.5`, `RAR §3.3`, `RAW §3.2`, `LoadUnit`'s kill filter, and `Parent §3.6`
orders 1/5 — **enumerate consumers before editing** (the set's own recorded failure mode).

---

### BLK-6 · `C_TM`'s wake predicate is unformable
**VALID** — V1 **B-3**; root cause V1 **B-4**. All four sub-claims confirmed.

1. `LRQ:132` keys `C_TM` on *"the DTLB response whose `tlb_hint` matches this entry's
   `tlb_hint_id`"* — and that wake column has **exactly one clause**, explicitly rejecting the
   epoch alternative (`LoadUnit:134` says the same).
2. `Block:277`'s frozen `translate_result = (tag, paddr, fault, l1_hit, l1_data, memory_type,
   epoch)` carries **no `tlb_hint`**.
3. `grep -c tlb_hint DTLBProbeCL_SubBlock_Spec.md` = **0**.
4. Extra corroboration the reviewer did not claim: the `miss` arm that *produces* `tlb_hint_id`
   (`LoadUnit:39/:100/:131`, *"the encoding is DTLBProbeCL's"*) has no producer either, and
   `tlb_hint` is absent from Block `:476`'s owed-DTLB-addendum list.

*Caveat:* `Parent:41` glosses the datum as *"`tlb_hint_id` **/ the outstanding request's tag**"*,
and `tag` exists — so the *match* is arguably formable. But that bridge never supplies the
miss-arm that latches the id, so the wake still cannot be armed.

**⇒ every TLB-missed load cflow blocks forever; `LRQSize` fills; the load path wedges.**

**Solution.** Blocked on **GRILL-6** (the E2 addendum). No in-set edit substitutes.

---

### BLK-7 · the stale re-arm never fires when `tlbi_inv` lands with no outstanding walk
**VALID** — V2 **B-6(ii)**, labelled `S`; now confirmed.

- `LRQ:158` — re-issues *"iff `state_tlb_walk_epoch[tid] ≠ stale_epoch`"*, the level *"bumped at
  each **walk-drain event** (no outstanding `translate_req` for `tid` unanswered)"*.
- The only clear of `stale` is *"(iii) … on the fresh translate result"* — which is **downstream**
  of the re-arm.
- So: `tlbi_inv` with no outstanding walk ⇒ no walk-drain event ⇒ level never moves ⇒ entries never
  re-arm ⇒ `stale` never clears ⇒ `has_stale` holds ⇒ **`tlbi_sync_comp` never asserts.**
- **The store side proves the mark is sufficient:** `Block:393/:547/:711` — *"on the mark alone
  (PSQ §3.9, where no epoch compare appears)"*; `grep -c stale_epoch PSQ` = **0**;
  `Parent:42` makes the level's **only** consumer the LRQ.

**Solution.** Re-arm the load side on the mark, for parity with the store side (the epoch level
then becomes a generation tag, not a trigger). Homes: `LRQ §3.6`, `LoadUnit §3.10`, `Parent` W16.

---

## 4. VALID — S1 / major text defects

### 4.1 §20 M5 — the store-side `is_frag1` line index
**VALID, and both lead reviews *undercounted*.** V1 **B-10**, V2 **O-3**, V3 **B-1**, V5 **B-2** —
four reviews.

All three named sites carry the pre-M5 form on the **re-issue** path: `PSQ:61` (§1.3), `PSQ:237`
(§3.9, citing **§15 R4** — the superseded authority), `Parent:79` (`W4a`).

**Three further sites no review caught** (found by verification):
- `PSQ:266` (§5) — *"every store drain request **and every store `translate_req`** presents
  `is_frag1 = 0`"* ← needs splitting, not blanket-keeping.
- `PSQ:283` (test) — *"every store request presents `is_frag1 = 0`"*.
- `PSQ:313` (§7 delta) — names `§3.9 + §1.3 (is_frag1 = 0)` as M5-carrying homes.

**A fourth `Homes:` failure:** M5 names **`Block §2.3`**, which has **0** `is_frag1` (same defect
class as BLK §6's three broken homes — see §5).

**And the gap none of them raised:** **PSQ §2 declares no line-index field.** The entry that
drives the re-issue has nowhere to hold the low/high bit, so correcting the three sentences alone
still leaves the re-issue unable to present `is_frag1 = 1`.

**On the dispute between reviews:** V1 says the drain-side claims are correct and the defect is
confined to `translate_req`; V3 calls `PSQ:29` (a **drain** row) a blocker. **V1 is right about
scope** — ADR §20 M5 itself says *"drain path unaffected"*, and `PSQ:29/:184` are drain-scoped,
with `dcache_store_pa_req` carrying its own `paddr`. But the spec never says *why* the drain is
safe while `StoreDCacheResp(idx, is_frag1, fault)` echoes the same two fields for both cflows of a
cross-line store — so V3's instinct points at a real, **unruled** question. → **GRILL-9.**

**Solution.** Add an M5 rider at `PSQ §1.3`, `PSQ:237`, `Parent:79`, `PSQ:266`, `PSQ:283`,
`PSQ:313`; add a **line-index field to PSQ §2**; correct M5's `Homes:` to drop `Block §2.3` and add
the three PSQ sites + `Parent W4a`.

### 4.2 §20 M6's struck premise still derives two widths and one *unsatisfiable test*
**VALID** — V1 **U2**, V2 **O-1/O-2**.

The struck sentence, verbatim, at `PSQ:134`:
> ~~The `slots` payload is bounded by `psLsElem ≤ MaxFlowNum`; **one `write_addr` call carries one
> uop's whole cflow set**.~~ **STRUCK (ADR §20 M6).**

- **`LQSupport:34/:117`** re-uses it to derive `alloc_width = MaxFlowNum`. Post-M6 every PSQ
  `do_allocate` has `count = 1`. **Consequence (ii): over-wide, safe** — never rejects a legal
  call; the *justification* is struck. LQSupport never cites §20 M6 (its `M6` hits are ADR §3's
  **age-matrix** M6 — an M-id collision worth noting).
- **`LQSupport:151` — consequence (i): WRONG, not over-wide.** The test asserts
  *"STA-time whole-uop multi-alloc up to `MaxFlowNum` in one `write_addr` call"* — a call form M6
  forbids. **It can never fire.**
- **`RAW:44/:83`** derive `P0Slots = MaxFlowNum + storeAddrPorts` from the same class of premise.
  Two precisions the review missed: (1) that premise was **never struck for
  `store_addr_writeback`** — only the `write_addr` sentence was, so this is an *unstruck* instance
  of the same class rather than a surviving strike; (2) the bound also fails to cover fire sites
  2/3, which `RAW:108` calls *"separate contributors on the same port, staged at P0"*. The number
  happens to be large enough; the derivation is wrong twice.

**Solution.** Restate `LQSupport §1.1/§3.5/§6` in per-cflow terms and **re-derive or withdraw
`:151`'s test**; re-derive `RAW:44/83` on a per-call census covering all three fire sites. Add
LQSupport and RAW to M6's `Homes:`.

### 4.3 `ls_insts_free` lives in exactly one place
**VALID** — V1 **B-5**, V2 **O-5**. `grep -c ls_insts_free` over all 15 = **1**
(`Block:64`; prose restated at `:238`). Meanwhile `VectorLSQ:100` and `Parent:113` state the
admission conjunction **without** it — and `Parent:113` is the worse of the two, writing it in
*closed* form (*"VLQ-free ∧ MergeBuffer-slot-free"*) where VectorLSQ uses open-ended *"includes"*.
Also missing: `Block:354`, `:523`, `VLQ:78`, `MergeBuffer:23/:36/:58`. Block is authoritative by
its own self-description (`:113` *"single source of every constant"*, `:660` *"the vocabulary
authority"*).

**Solution.** Propagate the term to every stated conjunction (enumerate them first), then rule the
`depth` — currently no value at either sizing tier and no §8 owner.

### 4.4 §20 M3 has no Block-side text, and `Block:716` says it does
**VALID** — V1 **B-8**. `uop_drained` = 0, `second trigger` = 0, `retire edge` = 0 in Block;
`M3` occurs exactly **once** (`:716`) and there is **no M3 row** in Block's §8 §20 table (M1, M4,
M5, ORBSize, M2, M6 all have rows). The three locations `:716` names hold M2/M6 content only, and
`Block:507`/`:625`/`:683` still state the **pre-ruling single trigger**. *Anchor drift:* `:535`
carries M1, not M3; `:539` is silent — so two of the three cited lines do not carry the quoted
content.

**Solution.** Add the Block-side M3 row and the two-trigger form to the §6 flows, or amend
`Block:716`. *A false self-attestation in the file that declares itself the vocabulary authority.*

### 4.5 The `Homes:` instrument — all three broken targets, plus a fourth
**VALID** — V1 §6.2, V2 §9.3, V4. `Homes:` clauses = **9, all inside §20** (`ADR:221–228`, `:250`).
All three cited failures confirmed, and verification found a **fourth**:

| Ruling | Named home | Problem |
|---|---|---|
| M6 | `Block §2.3` | that section is **Ports**; `write_addr` = **0** (Block's own §8 M6 row names five *other* locations) |
| M1 | `PSQ §3.1a` | **no such heading** — PSQ's STA section is `§3.1`; `§3.1a` is *StoreUnit's* heading. PSQ's own §8 row also names `§2`, which the ADR omits |
| ORBSize | **"ADR §2.3 (this section)"** | **the ADR has no §2.3** — it means "§20, this section" |
| **M5** | **`Block §2.3`** | **0** `is_frag1` — *not in either review's list* |

**The count in V1 is wrong.** V1 says *"92 normative bullets in §12–§20"*; measured: **77** top-level
(80 including 3 sub-bullets). V2's *"24 rulings in §20 alone"* is **right** (§20 = 24 bullets).

**The structural point stands and is the round's most valuable finding:** both gates §20 prescribes
validate the *specs*, never the *checklist* — so a ruling with no homes entry, or a homes entry
pointing at the wrong section, is invisible to both. Three reviews converge on the same unlisted
dependents (M1→VSQ/RAW; M5→PSQ+`W4a`; M6→LQSupport/RAW).

**Solution.** Correct all four `Homes:` clauses **in the same commit as the spec edits**; make
`Homes:` mandatory for **every** ruling (§12–§19 carry none); require a **row-level** check within
each named section (all three PARTIALs reached the section but not every row); and add a third
gate — an **unlisted-dependent search**: take each shape-changing ruling and grep the set for every
file that reads or emits its inputs, listed or not, with an explicit verdict per hit.

### 4.6 Cross-file seam / payload defects (all VALID)

| ID | Defect | Evidence |
|---|---|---|
| L6 | **`write_addr` loses `tid` at the caller** *and* disagrees on `slot` typing | `StoreUnit:67` `(vsq_id, nsLsElem, slot: [(…)])` — no `tid`, list · `Parent:58` `(tid, …, slot: [(…)])` — has `tid`, list · `PSQ:40` `(tid, …, slot: (…))` — callee-authoritative. The §20 `write_data` precedent **was** applied next door at `StoreUnit:72` |
| L5 | **`Parent:60` W6a claims a line PA at birth** | vs `LRQ:88` *"VA + bank_map only"* and `LRQ:100` *"line PA is written by `write_resolved_addr` at the s1 translate HIT"* |
| L4 | **`set_executed`'s `fault` leg has no producer** | `VSQ:40/:82` declare 3 args; `Parent:76` W19 and `StoreUnit:70` both fire 2. *Different* from the §20 `entries[i].fault` field ruling — this is a port arity. Plus `VSQ:309` drops `fault` from its own §1.1 restatement |
| L7 | **`vl`/`vstart` per-uop vs per-instruction** | `Block:325` *"decode pre-slices per uop"* + `TB:65` vs `VectorLSQ:70/:101` *"identical across siblings by construction … never per-uop values"*. Carried on `execute_vec_load` and consumed at `LoadUnit:59` — no text says which value the port carries |
| L9 | **`has_mask` ×3 / `has_exec_context` ×0 in Block** | `Block:56/:175/:388` live, none struck; `MergeBuffer:70/:189/:233` carry the §20 deletion; `Block:247` states the ruling |
| L10 | **`VecUopEntries` live at 4 sites** | `LoadUnit:107/:118`, `TB:18/:158` — **0 strike markers on each line**; `LoadUnit:257/:286` carry the corrected form |
| L12 | **LRQ `free_width = 4` vs `MaxFlowNum` freed in one pass** | `LQSupport:31/:34` (spelled with a space — **0** occurrences in Block, so no §2 home); `LRQ:186` frees in one intra-pass step with no width and no resume point. The *alloc* side **was** re-derived (`alloc_width = MaxFlowNum`) |
| L8 | **`uopNum_max` as a per-uop bound** | `Block:175/:176/:194/:195/:235` — the identical category error §20 used to delete `VecUopEntries` (`Block:726`). Severity split: `VStdEntries = uopNum_max` is the deleted identity restated; `MergeBufferSize ≥ …` is a floor, so §20's argument bites as *justification* not *equality* |
| L11 | **RAR query budget** *(PARTIAL)* | `RAR:108` one query/cycle vs `RAR:41` `reqs ≤ LoadPorts`; but `RAR:41` *"the query is evaluated regardless of allocation"* and `:48` *"one slot per request"* — the delivered text is **self-contradictory** rather than dropping. An implementer must choose, and honouring §3.4 starves slots 1–2 |
| C5 | **A stale/Nacked *and* ORB-resident cflow has no defined RAW fire site** | site 2 (`PSQ:212`) is ungated on translation validity; site 3's justification (`PSQ:241`) says *"already PSQ-resident, not ORB-routed"*, contradicted by `PSQ:202/:157` which explicitly admit stale/Nacked ORB entries. `eligible` (`PSQ:205`) is used **once** and never defined |

### 4.7 Register / citation / hygiene (all VALID)

| Claim | Verified |
|---|---|
| **12 mis-cites of `§15 R3`** (V2 GEN-1) | 14 occurrences, **2 correct** (`Block:212/:248` = DTLBPorts) → **12 wrong**: `Block:375`, `LoadUnit:38/76/99/101/117/254`, `LRQ:39/40/212/236`, `Parent:60`. 8 say *"§15 R3 AMENDMENT"* (right word, wrong section), 4 say bare `§15 R3`. Authority = `ADR:164`, physically under `### 14`. `Block:638` already carries the correct form ⇒ **the set contradicts itself** |
| **V5 B-4 — ADR `§17:195` never struck** | `ADR:227` (§20) declares the sentence *"is struck"*; `:195` still carries it **live with no strike marker** |
| **V5 B-3 — `StoreUnit:9`** | carries *"W4a again, §1.2"* against `§1.2`'s correct `W4b` |
| **V5 B-6 — three false attestations** | `Block:573`, `StoreUnit:241`, `MergeBuffer:217` claim `grep UnalignQueue` ≈ 0 while the same files carry **13**, **18** hits |
| **V2 §9.2 / V1 — three more** | `Parent:123` *"psLsElem in the VSQ = 0"* → **6**; `ADR:229` *"the 15 specs are clean (grep = 0)"* → **87** across 10 files (all tombstones); `StoreSetCL:126` count 3 → **6** |
| **V3 B-2 — `PSQ:86` self-contradicts in one cell** | *"independent of `PSQSize` … value ruled: `ORBSize = PSQSize/4`"* |
| **V4 F-2 / V2 PSQ-1 — `PSQ:343` `[g-2]`** | asserts *"`ORBSize ≥ MaxFlowNum` at every tier by construction"* — false at `MinimalLsqV2Config` (`4 < 16`) and struck by §20; `Block:237` carries the corrected split |
| **V5 B-5 — `VSQ:138`** | keeps the withdrawn *"128 vs 64 ⇒ 2× headroom"* derivation as live text, two pages before `:176/:319` withdraw it |
| **V3 M-4 — `VectorLSQ:164`** | *"at all **three** match sites"* against ADR §14 G-5's **two**-site ruling; `LoadUnit:204` is correct |
| **V3 M-2 — `StoreUnit:67`** | missing `tid` (see §4.6) |
| **V1/V4 — `Block:71` I8** | *"Pass = zero dangling test paths in either direction"* while **0** `pymtl3/o3-block-tests/LSQv2_*` dirs exist |

### 4.8 External obligations (V1 **B-7**/§5.1, V2 §4–§5, V4 **F-1**)

| Obligation | Verdict | Registered? |
|---|---|---|
| **DTLBProbeCL E2 addendum** | **VALID** — ADR assigns outward at `:104` (§10 C-10) and `:194` (§17 `g-P4`); the DTLB spec has 0 hits for every term and still says `DTLBPorts ≤ 5` + the pre-ADR-0022 tag; **0 addendum files exist anywhere** | **YES** — already in `status.md` (written by a concurrent session, uncommitted) |
| **§20 IQ-entry record split** | **VALID** — `IQ_Block_Spec.md` 0 `entry_id`/`mb_index`/`dest_vec_reg`; no LSQ→IQ edge; `Block:265` says outright the ids live on the scalar ports *"not on the vector ones"* | **YES** — same |
| **ReadOperand's vector operands** | **VALID, but "registered *nowhere*" is too strong** — 0 hits for the 8 vector operand tokens confirmed, and **11** LSQv2 sites (not 6) across 5 files say *"read by ReadOperand"*. But it **is** in `plans/2026-10-03-…refinement.md:275` (Gate-1 row `Q-5/E4a`, *"THE gather/scatter blocker"*), in `ADR:27/:107`, and as a `status.md` audit note | **PARTIAL** — no owner, no Open Issue naming ReadOperand, not in `CONTEXT.md` |
| **`create_vec_load` WriteBack sink** | **VALID** — `WriteBack_Block_Spec.md` 0 `create_vec_load`/`VLEN`/`dest_vec_reg`; only `lsq_execute_resp_result = RegDataWidth` | **NO — genuinely nowhere.** 2 `status.md` hits, both narrative; **0** Block §8 rows |
| Plan-set record layer | **4 of 5 valid** — authority order omits ADR 0043 entirely (`spec-set:31`, `grep 0043` = 0) ✓ · 0 markers on the statements ADR struck (the *"0 markers"* phrasing is as-worded false: one exists at `:50`, on a different statement) ✓ substance · `masked-off … occupy entries` contradicted by ADR `:33` ✓ · 2 of 3 Status lines inaccurate ✓ · `ADR:9` *"Queued next: Pass-1→4"* stale ✓ (five commits exist) | **NO** |

---

## 5. INVALID / refuted / reframed

| # | Claim | Verdict |
|---|---|---|
| 1 | **V1 B-9 — `DTLBPorts = 7` overcharges** (7 vs a legal 8) | **INVALID.** `Block:212`'s own note says the load side's contribution is `LoadPorts` — *"the scalar load instances, one of which also serves the vector cflow path"* — and a stale re-issue re-enters an instance at s0, so it is not an 8th requester. **V2 independently refuted the same sub-claim** and added that `VStoreAddrPorts` = 1/cycle covers a `MaxFlowNum`-cflow uop. Two reviews disagree; both the text and V2 side against V1 |
| 2 | **V2 B-4 sub-claim 4 — `ORBSize = 4 < MaxFlowNum = 16` ⇒ no PSQ residency** | **INVALID.** `Block:233`'s `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` gives **20 ≥ 16**, and the arithmetic bears it out: with the uop's own reservation still outstanding at its first `write_addr`, free slots ≥ 16 and PSQ free ≥ 12. Only the *already-struck* "ORB absorbs one uop" performance claim fails |
| 3 | **V3 `M-11` + V2 `RAW-1` — "it remains in `store_addr_writeback`, where the guard and age keys use it"** | **VALID — and my earlier verdict here was WRONG (corrected 2026-10-08).** The sentence **is live** at `RAW:120` (both reviews cited `:118` — line drift, not fabrication), and it is **false against `RAW:22`/`:110`**, which state *"the age operand is `vsq_id`, NOT `rob_idx`"*. I checked `:118`, found `nuke_out`, and concluded the claim was invalid — **the anchor was wrong, the claim was right.** I also endorsed V2's "fabricated quote" framing, which V2 §9.1 then used to argue *"convergence between reviewers is not evidence"* — that argument rests on an artifact of the same line drift. **Both reviews found one real defect; neither had the right line.** |
| 4 | **V3 B-1's drain half — `PSQ:29` is a blocker** | **REFUTED as stated.** ADR §20 M5 says *"drain path unaffected"* and `PSQ:29/:184` are drain-scoped with an explicit `paddr`. The real residue is the unruled question in §4.1 → **GRILL-9** |
| 5 | **V2's two store-cluster majors** — CBO `allValid` never drains; SEGMENT encoding | **Accepted as refuted by V2's own verifiers.** `SU:145` is the marker-write producer; and a cflow is bounded by one byte per bank = `VLENB` positions, which holds *including* SEGMENT (RVV has no sub-byte EEW) |
| 6 | V1 §5.1 *"three of four not registered as debt"* | **PARTIAL** — E1 and E3 are registered; **E4 (`create_vec_load`) is the one that is genuinely nowhere** |
| 7 | V1 *"92 bullets in §12–§20"* | **Wrong — 77** (80 with sub-bullets). V2's §20 = 24 is right |
| 8 | V5 *"9 residues"* in `27a31556db`'s title | **Unverifiable — mine.** The commit's own record enumerates 6. *Correct the title or enumerate the 9* |
| 9 | V2 B-4's deadlock conclusion | **PARTIAL** — the invariant sentence *is* falsified (evict-youngest + insert-newest ⇒ `min(ORB) < max(PSQ)` after one swap), `eligible` is undefined (1 hit, never defined), and the §3.0 starter exists but its **pointer is dangling** (`PSQ:21` cites §3.0; the sentence lives at `PSQ:21`/`ADR:138`). But the liveness chain rests on the *global* minimum, which promote-oldest/evict-youngest **does** preserve ⇒ **deadlock does not follow** |
| 10 | V1/V2 *"M1 never reached its consumers"* | **PARTIAL** — census exact (VSQ 0, RAW 0, LRQ 0), but `VSQ:123` and `RAW:65` **explicitly delegate** to the parent's published pointer, so neither states a rule that is wrong. Documentation defect, not a correctness hole — **except** that the pre-M1 rationale survives *at M1's own home* (`PSQ:231`) |

---

## 6. Already registered elsewhere

A concurrent session (`session: lsqv2-independent-review`, uncommitted in `status.md`) has already
written six Open Issues dated `2026-10-08`, covering: the **E2 addendum**, the **IQ split**, the
**`Homes:` instrument**, **`[ring-distance-sizing]` re-scope**, **Block I8**, and the **attestation
class**. Its header entry processes **V2** and says *"review only, no spec edits made"*.

**Not yet registered anywhere:** `create_vec_load`'s WriteBack sink · ReadOperand's missing owner ·
the plan-set record layer · `g-8`'s missing tombstone · **and all seven blockers in §3.**

---

## 7. The grill — ruled

Nine decisions were taken as **architect rulings, not text edits**; `G-10` (BLK-7) closed the first
grill, and three more surfaced **during delivery** — `G-11`/`G-11a` (how a returning `translate_result`
finds its cflow) and `G-12` (a zero-participation *store* uop has no rule at all). **All twenty-one are
recorded in ADR 0043 §20** as `G-1`…`G-21` (`G-7`/`G-8` share one bullet; `G-11a`/`G-15a`/`G-18a` amend
earlier ones), each with a **grep-able `Homes:` clause** — applying §4.5's fix to this round as it lands
(the ADR's `Homes:` count goes **9 → 100**, and `§12`–`§19` went from **0 of 53 bullets to 53**). Three
rulings — `G-11`, `G-10`, `G-12` — were **ruled and never applied** and were found only by adversarial
checking; a fourth (`G-19`) existed only as an unspecified edge. Two were **amended after the first pass**: `G-15a` narrowed `squashed` to one case once
evidence showed `WriteBack` already had the other carrier, and `G-18a` re-based the ring-distance assert
once it was clear the old form survived the ruling that rejected it.

| # | Decision | **Ruling** |
|---|---|---|
| **G-1** | **BLK-2** — conserve credits on a partial allocation | **Latch `psLsElem`** at the allocation-beginning call; mutator 4 returns `+1` per freed entry **plus `psLsElem_latched − k`**. §15 R1 gains a third branch. *Indivisibility explicitly not assumed.* |
| **G-2** | **BLK-3** — the `drain` frontier | **`drained` gains the `sta_done` conjunct, with a placeholder carve-out.** The carve-out is mandatory — without it this fix wedges `drain` at every FENCE and recreates BLK-1. |
| **G-3** | **BLK-4** — `sta_done`'s clear edge | **Clear at the admission edge**, symmetric with `nsLsElem_resv`. FREE/DEALLOC rejected: it depends on three paths, one of which never had the bit set. New §7 test drives **two successive occupants of one VSQ id**. |
| **G-4** | **BLK-5** — the load-side squash key | **Re-key on `(rob_idx, uop_idx)`** for parity with the store side. Consumers enumerated across seven files **including both parent orders (1 and 5)**. |
| **G-5** | **§4.8** — the IQ record split | **Declare the LSQ→IQ interface**: dispatch echo W1 writes the three fields into the IQ entry, and the **vector ports gain `iq_local_id`/`cluster_id`**. Re-homing inside the LSQ **rejected** — it resurrects the parameter `VecUopEntries` was deleted for. |
| **G-6** | **BLK-6** — the E2 addendum | **Author it, scope-locked** to the fields six specs consume (3-valued `cmd`, `memory_type`, `epoch`, `tlb_hint`, the ADR-0022 tag, `DTLBPorts = 7`, `g-P4`'s name). Wholesale rewrite out of scope. |
| **G-7/G-8** | **§4.8** — ReadOperand + `create_vec_load` | **Assign an owner and a blocking batch, then author in a dedicated pass before Batch-1.** Bare ADR debt lines with no owner **rejected** — that is the pattern every review just faulted. |
| **G-9** | **§4.1** — M5's scope | **Scope M5 to `translate_req`**; the drain needs no line index; **PSQ §2 gains the field**; M5's `Homes:` corrected. |
| **G-10** | **BLK-7** — the stale re-arm | **Re-arm on the mark**, matching the store side. `state_tlb_walk_epoch[tid]` is retained **only as a generation tag** carried on the re-issue — its G-7 carrier role — and the epoch compare leaves the wake condition entirely. |
| **G-11** (+**G-11a**) | attribution of a returning `translate_result` | **`tlb_hint` becomes a real field** on both `translate_req` and `translate_result`. Load: `:= lrq_idx` (stable — LRQ entries never move; no table). Store: a **store TLB transaction table**, `txn id → the entry's CURRENT PSQ/ORB location`, **updated on swap**, size **2^n** (`n` a parameter, typical 3 or 4), **full ⇒ schedule a retry**, and (G-16) **held until its response lands** — *not* freed on kill. **Both paths allocate at issue** (G-11a); the PA lives in the s1 latch and reaches the entry inside the `write_addr` payload. |
| **G-12** | zero-participation **store** uop | **Mirror §15 R2**: StoreUnit's coalesce stage fires `set_executed` with no cflows and no `write_addr`, and **that edge releases the full `nsLsElem` reservation**; the three frontiers read *"with store bytes"* as `psLsElem > 0`. |
| **G-13** | `vl`/`vstart` granularity | **instruction-level on both** the record and the execute port; the uop's slice comes from `uop_idx`. Obligation: **every** restatement of the participation formula gains `[uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`. The citation *"ADR §20: never a per-uop value"* **does not exist** and was deleted. |
| **G-14** | the LRQ `free` burst bound | `free_width` is a **drain rate over a pending-free mask**, not an accept cap (XS `FreeList`: frees land in `state_free_mask` at full width, drain at `free_width`/cycle). Carries `LRQSize % free_width = 0` as a new constraint on Block §2. |
| **G-15** (+**G-15a**) | who carries the write-skip | `create_vec_load.squashed` = *complete, but the value must not reach the RF* — **narrowed to the below-`vstart` case**: the redirect-squash case already has `WriteBack.isSquashed` (set by `ic_squash`), so covering both would give one condition two carriers. |
| **G-16** | identity vs kill | the store transaction slot and the load's `lrq_idx` are **held until their response lands** — never recycled on kill. Out-of-order was never the hazard; **reuse-after-kill** was, and `epoch` does not bump on reuse. |
| **G-17** | `ls_insts[]` depth | its own parameter, `LsInstEntries`, default **`ceil((VectorLsIqSize + NSQSize)/2)`** — which **creates `VectorLsIqSize`**, a constant the set did not have and which the LSQ must require of the IQ. |
| **G-18** (+**G-18a**) | the ring-distance bound | age key = **`(n+2)`-bit serial number**, compare by sign of subtraction (safe distance `2^(m−1)`), **plus the liveness gate**: a stale target *resolves* the dependency instead of being compared. Assert re-based **`< VSQSize/2` → `< VSQSize`** from the live window. |
| **G-19** | the transaction table's edge | the table **stays in the PSQ** (it already owns `orb[j]` and the swap) and StoreUnit reaches it by **a new PSQ callee on the `write_addr` pattern** — `G-11` had homed both ends and named no transport. |
| **G-20** | who stamps `epoch` | stamped on `translate_req` by the requester, **echoed unchanged** by the DTLB; the TB responder converted from *assign* to *echo*, with `stamp_epoch` kept as a per-request override. |
| **G-21** | may FREE lead RETIRE? | **No.** Drain is gated on `canWB` (its only setter is the retire walk), M3's placeholder is *coincident* with retire, a cancel advances neither pointer — so FREE follows RETIRE for every class, and `G-12`'s zero-participation store **retires vacuously** rather than becoming the withdrawn example's replacement. |

### G-9's clarification — *"can the line index share a field with `paddr`?"*

**No, on the translate path.** Three independent reasons, all from the current text:

1. **There is no `paddr` yet.** `PSQ §2` writes `vaddr`/`paddr` into the entry *from* `write_addr`
   — the PA is an **output** of the very exchange the line index has to survive. At request time
   the only fields are `(tag, vaddr, tid, cmd, force_virt)`.
2. **The tag has exactly one free bit**: `[is_sq:1][is_frag1:1][idx:N]` with `is_sq = 1` and
   `idx` the VSQ id shared by both cflows; `translate_result` echoes no `vaddr`.
3. **Both alternatives are already closed** — `idx` cannot become the PSQ entry id without
   breaking `g-PE`'s swap-invariance (*"a swap moves the slot but never the VSQ id"*), and a
   `vaddr` echo would change a frozen port.

**But the drain is genuinely different, and this is the reason §20's "drain path unaffected" was
never written down:** `dcache_store_pa_req` **carries `phys_addr`**, so each beat is
self-describing at issue; `dcache_store_resp` is declared **FIFO'd**; and PSQ §3.5's cross-line
case is *"two ordinary PSQ entries … no special case"*, each with its own `in_flight`. Arrival
order attributes the beats, so no bit is needed. **The fix must state this** — the FIFO claim
currently sits unused in the per-cycle-bound column of one row, which is exactly why V3 read the
drain as broken.

---

## 8. Remaining and next

**Nothing is left unrouted.** All seven blockers now have a ruling (`G-1`…`G-4`, `G-6`, `G-10`)
or a determinate text fix (BLK-1), and the four external obligations have owners (`G-5`,
`G-7/G-8`).

**Everything else in §4 is a text fix** and can be dispatched without a ruling — subject to the
set's own corrective discipline: **enumerate consumers before editing; verify from the consumer
side after.**

Order:

1. **BLK-1** — one qualifier at three sites, no ruling needed; unambiguous, and the first thing a
   real program hits.
2. **Apply G-1…G-4** — the four in-set blockers. G-2 and G-3 are the difference between M1 being
   closed and not, and **G-1 must land with §15 R1's third branch in the same commit**.
3. **Apply G-10 with G-6's addendum** — both are the TLBI/stale path; G-10 is in-set, G-6 is not.
4. **Batch the §4 text fixes by file**, each with an enumerated consumer list:
   M5's six sites + the PSQ §2 field · M6's LQSupport/RAW restatements · `ls_insts_free` · M3's
   Block row · the four broken `Homes:` clauses (**same commit as the edits they name**) · the
   twelve `§15 R3` re-cites · the seam payloads (L4–L7, L9, L10, L12) · the attestation class
   (delete, do not re-certify) · the authority layer (ADR `:195` strike, `ADR:9` status, plan-set
   markers).
5. **External authoring passes** (G-5, G-6, G-7/G-8) — each a separate batch; none substitutes
   for an in-set edit, and none can be deferred past Batch-1.
6. **Register** the seven blockers and the four unregistered external items in `status.md`.
7. **Fix the instrument** — §4.5's third gate — before any further round.

*Response + the twenty-one §20 rulings it produced (three amended) and the fix waves that applied them.*
