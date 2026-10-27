# V13 — concurrent-review reconciliation (Session A 3/51/90 vs Session B 18 blockers) — 2026-10-09

**Adjudicator scope:** reconcile two Phase-1 sessions on the *same* tree at HEAD `720fef444f`
(branch `pycpu`) by reading primary spec text. Session A =
`review_2026-10-09-lsqv2-adr0043-plans-fidelity-coherence.md` (10 panels; verdict **3 BLOCKER / 51 MAJOR / 90 MINOR**,
fidelity "YES at mechanism level — every §1–§20 ruling applied at its **primary homes**"; status.md 2026-10-09 entry
lines 15/1016/2653). Session B = this folder (18 A + 12 V; **18 confirmed blockers of 34**, consolidated in
`review_2026-10-09-lsqv2-spec-adr0043-comprehensive-review.md`). Review-only: no spec/ADR/CONTEXT/plan/code edited.
All line numbers re-verified by grep at HEAD; verbatim quotes ≤10 lines.

## Verdict (≤25-line answer)

- **A-B1 CONFIRMED blocker** (Session B under-rated as MAJOR). `kill_real_complete` has **0 consumers**
  (grep: 9× in LRQ, 1 LoadUnit *test* row `:257`, **0 in Parent / 0 in Block / 0 in IQ_Block_Spec**) and its
  payload `(tid, lrq_idxs ≤ LRQSize)` (`LRQ:71`) **cannot form** `fu_real_complete`'s `(cluster_id, iq_local_id)`
  (`Block:299`) — `grep cluster_id|iq_local_id` over LRQ = **0**, and Parent holds that pair only as the W1/W2
  *dispatch echo* **into** the IQ, never an `lrq_idx → (cluster_id,iq_local_id)` reverse map. No-pass kill
  (early_fired set on s2, entry later killed while `¬scheduled`) is reachable ⇒ "IQ entry and scoreboard stayed
  pending forever" (`LRQ:71`/`:154`). **A14 F-11 corroborated**: it lists `kill_real_complete` among ≥10 declared
  edges missing from the self-declared-EXHAUSTIVE 28-row census (`Parent:50`).
- **A-B2 CONFIRMED blocker** (Session B *missed* it — V9 downgraded a *different* claim). `LRQ:146` (§3.3) carries
  both **"The winner sets `scheduled`"** and **"the selection pass is not a writer (the former 'selection sets'
  writer is struck)"**. Its own reconciliation — "the entry was already `scheduled` (set at its birth) **unless** it
  is a re-selected entry whose last pass ended in a replay fate — and that fate already cleared it" — **fails on its
  own carve-out**: the replay fate **clears** `scheduled` (`LRQ:111` §3.1 kind-2) and re-issue **skips**
  `generation_alloc` (`LRQ:71`/§1.3), so nothing re-asserts the bit while the re-issued pass is in flight ⇒ the
  predicate `allocated ∧ ¬scheduled ∧ ¬blocking` re-selects it ⇒ two passes / double free / duplicate scatter.
  This **contradicts the file's own invariant** at `LRQ:86`/`:100` "`scheduled ⇔ a pass is in flight`". Not
  reconcilable by scope: pick "winner sets" (re-introduces the struck writer) or "not a writer" (opens the hazard) —
  two behaviours at one cycle. **V9 F-03** worked `LRQ:86/106/219` (the *birth-False* reading, A4 F-03) and never
  quoted `:146` — it **missed the §3.3 pair**; A-B2 did not mis-read it.
- **A-B3 CONVERGENCE confirmed** (Session B V9 F-02 = B13). `RAR:110` "recorded as a **CONTRADICTION**, not
  reconciled… a reader must not silently pick one side" + `RAR:194` "## 8. Open Items — **None.**" both verify at
  those exact lines. **Sharpening the fix:** Session A (status:2653) recommends "`≤ LoadPorts` responses/cycle;
  **LQSupport's read width allows it**" — **REFUTED** by the library itself: `LQSupport:138` "**No multi-port
  arbitration: one query of each kind per cycle suffices** for the CL consumers (I5)" and `LQSupport:59` "the CL
  model **scans the whole array per query** — the port numbers are recorded because the write-delay… **not because
  of arbitration**." The multi-port-scan side is **not** permitted; the grill choice is foreclosed to the
  RAW-style `P0Slots` **staging array** (`RAR:110` names it and says "no mechanism is added here").
- **A-5a — NOT mutually exclusive; merely unreconciled in strength** (Session B V8 prevails). `Block:49`/`PSQ:250`
  put "(with store bytes)" exclusion *and* a barrier hold on the **same** placeholder, but the barrier clause states
  its own rationale as the corrective — "**so a zero-store-byte placeholder would otherwise be vacuously passed**" —
  i.e. a default-plus-override, and `Block:406`/`PSQ:255` route the FENCE's retirement through the VSQ's
  `executed = barrier_processed` (setter = parent ROB-head walk, g-10), **not** the frontier ⇒ no wedge. What is
  real is V8's A7 F-05: the hold is **present** at `Parent:164` but **absent** from the `drain` definitions
  (`Block:49`, `PSQ:251`) while `Block:410` positively rules "one predicate on **two** frontiers" against the
  parent's three — an **under-hold / re-derivation (PT-H20-class)** item, MAJOR, needing a family rule. Not a
  contradiction; A-5a over-reads.
- **A-5b — the Nack claim CONFIRMED independently** (Session B missed it). `write_addr`'s slot tuple, verbatim at
  both ends (`SU:68` ≡ authoritative `PSQ:41`), is `(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch,
  has_exception, cbo_class, is_sc)` — **no Nack/valid bit**. Yet `PSQ:41` "**A Nacked slot writes the entry's Nack
  mark instead of the address (§3.9)**" and `PSQ:123` `addrValid` "…`write_addr` sets (**a Nacked slot does NOT** …)"
  and `SU:142` (§3.2 #3) "the Nacked cflow **still performs the entry allocation at s1**… the entry holds the
  addr-ready frontier." The callee branches on a signal the payload cannot carry. A3 marked `write_addr` payload
  "consistent at both ends" (A3:245) — the very consistency that hid the gap. H2-3 confirmed (A3 F-04, MAJOR);
  H2-4 only partly (A3 F-16, MINOR).
- **Method (≤3 sentences):** Session A scoped its fidelity lens (A2–A7) to "each ruling applied at its **primary
  homes**", so it is structurally blind to the class that dominates Session B's count — the ruled text sits at the
  home while a contradicting sentence survives at the **consumer** (B1/B2/B5) or a declared field has **no clearer
  anywhere** (B4/B8) — neither of which a homes-check reaches; Session B's A14 72-row consumer census + 12
  adversarial verifiers target exactly those and surfaced 6 new blockers. The 3-vs-18 gap is therefore both a
  **scope** effect (homes vs dependents/lifecycle) and a **severity-bar** effect (A downgraded StoreUnit carriers /
  field_idx / G-1 two-branch to MAJOR; B promoted them to BLOCKER under the brief §5 wedge/lost-credit test). But
  neither dominates: A caught 2 blockers B missed/downgraded (A-B1, A-B2) — **both partly right**.
- **Merged, deduplicated confirmed-blocker census = 20** (Session B's 18 + A-only 2; RAR:110 = B13 is the single
  overlap; if B's §2 table is read strictly as 16 rows, merged = 18).

## Task 1 — Session A's three blockers (adjudicated on primary text)

### A-B1 — `kill_real_complete` unreachable + unformable → CONFIRMED (BLOCKER)
- Grep `kill_real_complete` at HEAD: `LSQv2_LoadQueueReplay_SubBlock_Spec.md` ×9, `LSQv2_LoadUnit_SubBlock_Spec.md` ×1
  (test row `:257`). **0** in `LSQv2_LSQParentCL_SubBlock_Spec.md`, `LSQv2_Block_Spec.md`, `IQ_Block_Spec.md`.
- `LRQ:71` (verbatim): "`kill_real_complete` | `(tid, lrq_idxs ≤ LRQSize)` — the **no-pass kill compensation** … the
  owed compensating `fu_real_complete` is fired **here** rather than through the LoadUnit."
- `LRQ:71`/§1.3 declare `kill_real_complete` a **CallerIfcCL output** (`§1.4`), but `fu_real_complete` is a
  **parent-level external port**: `Block:299` "`fu_real_complete` … out | CallerIfcCL | `(cluster_id,
  iq_local_id[, seqnum])`"; `Parent:85` reserves it to the parent. `grep cluster_id|iq_local_id LRQ` = **0** → the
  LRQ stores no IQ identity; the emitted `(tid, lrq_idxs)` cannot be turned into `(cluster_id, iq_local_id)`, and no
  consumer row exists to do the lookup. **Reachability:** `early_fired` is set at s2 (`set_early_fired`, `LRQ:97`);
  the pass returns on a **replay** fate which clears `scheduled` (`LRQ:111`); if then killed while held on
  `C_MA/C_ST/C_SMF` it is `early_fired ∧ ¬real_fired ∧ ¬scheduled` — precisely the (b) path of `LRQ:154`, whose
  consequence is quoted verbatim "the IQ entry and scoreboard stay pending forever." Session B's A14 kept it at
  **MAJOR** (census gap) and never re-derived the payload-unformability consequence → **Session A correct, B
  under-scoped.** (A14 F-21 `:267` separately notes the width mismatch: 120 ids against a `≤ 1/cycle` port.)

### A-B2 — LRQ §3.3 dual `scheduled` writer rules → CONFIRMED (BLOCKER); V9 missed the §3.3 pair
- Deciding quotes, same line `LRQ:146`: **"The winner sets `scheduled` and appears on `reissue_out` this cycle"**
  vs **"the selection pass is not a writer (the former 'selection sets' writer is **struck**)"**, bridged by the
  self-defeating carve-out **"the entry was already `scheduled` (set at its birth) *unless* it is a re-selected
  entry whose last pass ended in a replay fate — and that fate already cleared it (§3.1 kind 2)"**.
- Premise→inference→contradiction: `generation_alloc` is the **only** setter (`LRQ:86`/`:100`/`:106`) and it is
  **skipped on re-issue** (`LRQ:71` "the re-issue path skips `generation_alloc` entirely"); the replay fate is the
  **only** clearer and fires at s3 (`LRQ:111` "clear `scheduled` … the entry becomes selectable again only through
  §3.3's predicate"). Therefore a replay-reissued cflow has **a pass in flight while reading `¬scheduled`**, the
  predicate (`allocated ∧ ¬scheduled ∧ ¬blocking`, `LRQ:146`) re-selects it next cycle, and `:86`/`:100`'s claimed
  invariant "`scheduled ⇔ a pass is in flight`" is false on the operative reading — the *exact* two-pass hazard
  §20 adopted the rule to remove. `test_no_double_inflight` (`LRQ:219`) covers birth→first-fate only, per A-B2.
- Session B: the consolidated §11 refutes "**A4 F-03's `scheduled=False` reading**" and V9 F-03 quotes
  `LRQ:106`/`:86`/`:219` to show birth sets `scheduled=True`. That refutes the **birth**-False claim (A4 F-03), a
  *different* defect from the **replay**-window contradiction at `:146`. V9 never read `:146`; A-B2 did not
  mis-read it. **Session A correct; Session B missed this blocker.**

### A-B3 — RAR §3.4 query-bound contradiction → CONVERGENCE confirmed; fix side foreclosed
- `RAR:110`: "**Per-cycle bound — the two halves of this claim are recorded as a CONTRADICTION, not reconciled** …
  (a) `reqs ≤ LoadPorts` … (b) **one query per cycle, irreducibly** … **a reader must not silently pick one side**."
  `RAR:194`: "**## 8. Open Items — None.**" Session B V9 F-02 [BLOCKER][D/E] cites the same two lines and the same
  verbatim sentences → **confirmed convergence** (both blocker-grade; A-B3 = B13).
- **Beyond convergence (fix permissibility):** the two candidate remedies are (i) a `P0Slots`-analogue **staging
  array** (RAR's sibling RAW's `nuke_pipe.p0[]`, `RAR:110` names it) or (ii) an honest **`≤ LoadPorts` multi-port
  scan**. Session A's status:2653 asserts option (ii) is "allowed by LQSupport's read width" — **false**:
  `LQSupport:138` "**No multi-port arbitration: one query of each kind per cycle suffices** for the CL consumers
  (I5)"; `LQSupport:59` "the CL model **scans the whole array per query** — the port numbers are recorded … **not
  because of arbitration**"; `LQSupport:135` "**No banked write ports:** the CL CAM is a list scan." So the CAM
  library the RAR sits on admits **one** scan/cycle; half (a) (`LoadPorts` registrations together) already
  over-commits the interface, and option (ii) has no hardware reading to fall back on. **The grill decision is not
  a free choice — it is foreclosed to the staging array.** Session A's stated fix premise is thus wrong on the
  axis the task asked me to check.

## Task 2 — Session A §5 items on which Session B differs

### A-5a — st_addr_ready "(with store bytes)" vs barrier hold → **unreconciled in strength, not exclusive**
- `Block:49`: "`st_addr_ready` = the oldest VSQ entry **(with store bytes)** not yet fully address-visible … **and
  it holds at a barrier VSQ entry until `barrier_processed`** … **a zero-store-byte placeholder would otherwise be
  vacuously passed**." `PSQ §3.8:250` restates both. The barrier clause is explicitly the anti-vacuous-pass
  override of the exclusion (a default + named exception), not an equal-and-opposite rule.
- `Block:406` (retire_ready): "**The candidate set is LIVE ENTRIES WITH STORE BYTES — a zero-cflow placeholder is
  outside it (BLK-1)** … its retire gate is the VSQ's own `executed = barrier_processed`"; `PSQ:255`: "**THE
  PLACEHOLDER CARVE-OUT** … a placeholder is excluded from this frontier's candidate set entirely … its retirement
  is gated on the VSQ's own `executed = barrier_processed`." So the placeholder's ordering lives at the **VSQ**,
  not the frontier → the FENCE retires via the parent's ROB-head `barrier_processed` setter (g-10), which does not
  read `drain` → **no wedge**.
- `Parent:164` `drain_frontier` carries "**holds at a barrier VSQ entry until `barrier_processed`** (§10 companion
  (4), PAR-12/BLK-06)" — while `Block:49`'s `drain` clause and `PSQ:251`'s `drain` row carry only the *carve-out*
  (which **passes** the placeholder), and `Block:410` rules "**one predicate on two frontiers**." **Ruling: merely
  unreconciled in strength** (under-hold on `drain` + a "two-vs-three frontiers" family inconsistency), exactly V8's
  A7 F-05 "MAJOR, axis A/B … consumers read the parent-published pointer, so … nothing wedges; the residual is a
  re-derivation-by-Block/PSQ **under-hold** risk." Session A's "mutually exclusive" over-reads; **Session B (V8) is
  right.** A family rule (add the drain hold to `Block:49`/`PSQ:251`, or strike it from `Parent:164`) closes it.

### A-5b — StoreUnit carrier set → Nack **CONFIRMED**; middle confirmed by B; third partial
- **Nack (H2-2), independently verified:** the `write_addr` slot tuple is byte-identical at `SU:68` and the
  authoritative callee `PSQ:41` — `(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception,
  cbo_class, is_sc)` — with **no Nack/valid/translated bit**. But `PSQ:41` "A Nacked slot writes the entry's Nack
  mark instead of the address (§3.9)" and `PSQ:123` `addrValid` "…`write_addr` sets (**a Nacked slot does NOT**)"
  require the callee to *recognise* a Nacked slot from the payload, and `SU:142` (§3.2 #3) confirms the Nacked
  cflow **does** allocate via this port ("still performs the entry allocation at s1 … the entry holds the addr-ready
  frontier"). With only `has_exception` present, a Nacked (non-fault) slot is indistinguishable from a clean hit ⇒
  addrValid set on an untrustworthy `line_paddr`, or conflated with a fault. **A3:245 graded `write_addr`
  "consistent at both ends"** — the shared omission, not a match, is the defect ⇒ Session B **missed** it. (H2-3
  second-translate stage: A3 F-04 [MAJOR][D] quotes `SU:182` "no second pass, **no holding state**" against the
  one-cycle s0 issue + `:187` "occupies its STA pipeline for `psLsElem` cycles" → **confirmed by B**. H2-4 s1
  `xlate_epoch` input: `SU:134` compares against "the entry's stored `xlate_epoch`" (`PSQ:41` "`write_addr` is its
  only producer") which does not exist until the alloc the compare gates → A3 F-16 [MINOR][C], **partly**
  confirmed.)

## Task 3 — method comparison + merged blocker census

**Reads (measured).** Session A read the 15 LSQv2 specs (its A10 slice names all 15) but drove fidelity via
**ADR-section slices A2–A7** whose unit of check was "ruling present at its `Homes:` **primary home**" (status:15
/`:1016`, report §1). Session B read the same 15 + drove axis-A through A7/A8/A9/A10/A11 **and** built a
**consumer/dependent-site** instrument (A14 72-row seam matrix, §4) plus **12 adversarial verifiers**, which found
6 blockers no Phase-1 reviewer saw (report §11: "6 of the confirmed set were new — found only by V5/V6/V7").

**Is A's fidelity method capable of B1–B8-class defects? No.** Those defects are not *absent at the home* — the
home carries the ruling — they are (a) the contradicting sentence surviving at the **consumer** (B1 M4 `field_idx`
on 0/7 load decls; B2 G-1 two-branch live at 6 consumer sites; B5 G-18 wrong operand at 5 consumer sites) or (b) a
declared field with **no setter/clearer anywhere** (B4 VSQ-recycle `executed/barrier_processed/fault/link_head`;
B8 MergeBuffer `elem_valid/mask/old_vd/…`). A homes-anchored slice verifies the home and passes on both; only the
consumer census + field-level grep reaches them. Session A's own §1 confirms the blind spot ("fidelity debt is
citations, registrations, prose, and test rows" / "no design change was found silently lost at mechanism level" —
true at homes, false at dependents). Note Session A's seam lens A9 *did* partially check consumers (found 3
MISSING-ROW edges) and its coherence lens A10 found the 3 blockers — but its **fidelity verdict** and its
**severity bar** (StoreUnit carriers / field_idx / G-1 → MAJOR) are what produced the 3-vs-18 gap.

**Merged, deduplicated confirmed-blocker census = 20** (★ = this verifier re-confirmed at HEAD; ✓ = Session B V-pass
confirmed; A/B = which session found it; "overlapped" = both):

| # | Blocker | Found by | B-verifier | Note |
|---|---|---|---|---|
| 1 | `kill_real_complete` no consumer + payload unformable (H13 wedge) | **A** only | ✗ (A14 = MAJOR) | ★ CONFIRMED (Task 1 A-B1) |
| 2 | LRQ §3.3 dual `scheduled` writer → replay two-pass/double-free | **A** only | ✗ (V9 = MINOR, wrong line) | ★ CONFIRMED (Task 1 A-B2) |
| 3 | RAR `:110` query-bound contradiction + §8 "None." | **A + B** | ✓ V9 (B13) | overlapped; fix foreclosed to staging array |
| 4 | M4 `(field_idx,chunk_idx)` on 0/7 load decls → SEGMENT load unbuildable | B | ✓ V1 | A listed as MAJOR (A9-12) |
| 5 | G-1 two-branch cancel return live at 6 sites → stranded credit | B | ✓ V2 | A listed as MAJOR (C-1/C-3) |
| 6 | G-1 latch has no lifecycle (`psLsElem_latched` no clear) | B | ✓ V2 | A missed |
| 7 | VSQ-id recycle: no clearers for 4 fields → B retires un-processed | B | ✓ V4 | A missed |
| 8 | G-18 liveness gate = wrong operand (`allocated` bit) at 5 sites | B | ✓ V4 | A missed (verified home only) |
| 9 | ORB straddling-head absorbing deadlock | B | ✓ V5 (new) | A missed |
| 10 | NSQ head-priority not a priority (same-read reservation) | B | ✓ V5 (new) | A had home-gap MAJOR |
| 11 | MergeBuffer slot: no per-occupancy clear → vacuous completion | B | ✓ V5 | A missed blocker |
| 12 | load-side TLBI discriminator vacuous (`E vs E`) | B | ✓ V6 (new) | A missed |
| 13 | DTLB request-tag collision (3rd cross-line line) | B | ✓ V6 | A missed |
| 14 | D-Cache beat attribution (two same-line cflows both (5,0)) | B | ✓ V6 | A partial (A10-H1) |
| 15 | RAW permanent missed-violation window (closer struck) | B | ✓ V9 | A missed |
| 16 | `boundary_pos` has no producer | B | ✓ V9 | A missed |
| 17 | load age-key width unsound at every config (3 moduli) | B | ✓ V9+V10 | A **verified clean** (A9 §6) → false-negative |
| 18 | vector trap writes memory past `vstart` | B | ✓ V7 (new) | A missed |
| 19 | G-13's `Block:577` sibling test unsatisfiable (application) | B | ✓ V | counted in B's "18" |
| 20 | NSQ head-priority term missing at its own home `VectorLSQ:16/100` | B | ✓ | counted in B's "18" |

(B's §2 table enumerates B1–B16; its verdict text counts 18 by adding #19/#20. Items #4/#5 also appear in Session A
as MAJOR — the sessions agree they are defects, disagree on blocker-vs-major. Read strictly against B's table the
merged set is **18**; against B's stated 18 it is **20**.)

## Greps run (per brief §4.3)
`grep -rn kill_real_complete *.md` (→ LRQ×9, LoadUnit×1 only); `grep cluster_id|iq_local_id LRQ` (→ 0);
`grep cluster_id|iq_local_id Parent/Block` (→ W1/W2 dispatch echo only); slot-tuple read at `SU:68` ≡ `PSQ:41`;
`grep 'A Nacked slot|addrValid' PSQ` (→ `:41`/`:123`); `LQSupport` read-width (`:59`/`:135`/`:138`);
`LRQ:111/106/86/100/146` scheduled writers; `Block:49/406/410`, `Parent:164`, `PSQ:250/255` barrier/carve-out;
`RAR:110/194`; `status.md:15/1016/2650/2653` (Session A + Session B entries).

## Not covered / boundary
This V13 adjudicates only the 5 named conflicts + the method claim; it does **not** re-audit Session B's other 16
blockers line-by-line (taken as verifier-confirmed per its report), nor Session A's 51 MAJORs/90 MINORs, nor the
ADR/plan record layer. No CL model or test was run; all verdicts rest on spec text per the pymtl3 CL discipline.
No file other than this report was written or edited.
