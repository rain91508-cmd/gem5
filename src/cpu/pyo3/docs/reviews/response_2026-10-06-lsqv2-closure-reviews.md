# Response: the five 2026-10-06 LSQv2 closure reviews

**Responds to** (all in `docs/reviews/`, all auditing `edcbfe4d96` + `343ccf84b6`):
`review_2026-10-06-lsqv2-spec-set-closure.md` (R1, 10 auditors, 229 raw findings) ·
`review_2026-10-06-lsqv2-spec-set-closure-review.md` (R2, 6 panels, 2 F1 + 22 C1 + 15 L1) ·
`review_2026-10-06-lsqv2-cflow-spec-adoption-and-coherence.md` (R3, 8 S1 + 22 S2 + 25 S3 + 13 S4) ·
`review_2026-10-06-lsqv2-spec-adr0043-fidelity-coherence.md` (R4, 2 H + 4 M + 3 L) ·
`review_2026-10-05-lsqv2-spec-fidelity-post-gate2.md` (R5, 11 H + 20 M + LOWs).

**Method (main agent):** every headline finding re-verified by direct grep/sed against the specs at HEAD. **8 of 8 spot-checked findings confirmed exactly**; no fabricated finding found in any of the five.

## 1. Verdict

**All five reviews are valid. They converge, and the convergence is itself the finding.** Four independent third-generation reviews, three different methods, and one commissioned separately upstream — all reach the same two conclusions:

1. **ADR 0043 fidelity: PASS.** Every ruling Q1–Q40 + R1–R6 + the liveness invariant has a concrete spec home; no ruled mechanism is missing, mis-homed, or contradicted. R5's own cross-review (R5 §8) confirms zero prior rulings are "still-live-but-superseded" and zero "never-applied".
2. **"Spec set closed" is FALSE — the set is not implementation-ready.** The failures are not wrong mechanisms but **seams**: (a) *unhoused data* (R1's term — a value a spec consumes that no port produces; R1 lists 12 instances), (b) *vacuous gates* (a frontier defined over a set a zero-cflow/pre-STA entry trivially satisfies), (c) *retired text surviving in the sibling file the fix wave did not visit*, and (d) *liveness asserted, not implied*.

**My own record was wrong, and I say so plainly:** `343ccf84b6`'s message and `status.md` claimed "all 15 specs consistent end-to-end" and "every superseded term now clears". That claim is **overstated** — confirmed independently by four reviews and by my own re-verification below. This is the *second* consecutive wave where a "sweep clean" certification was incomplete (the first was the Gate-2 consolidated record, whose CORRECTIONS section retracted the same class of claim). The lesson both waves teach: **the sweep was keyed on struck identifier *spellings*; the residues are superseded *semantics* under surviving names** (`st_addr_ready_frontier` used as the release key; "credit arithmetic lives in the parent"; "all older store addresses are ready"). A spelling grep cannot catch those.

## 2. Findings confirmed (verified against the raw text)

| # | Claim | Verified | Severity |
|---|---|---|---|
| A | **`RAW:21`** states the release test as `is_not_before(st_addr_ready_frontier, sq_snap)` — the key `RAW:19` (two lines above) declares "SUPERSEDES … replaced, not supplemented". Live intra-file contradiction; implementing §0's §10 bullet re-creates the missed-violation bug R5 closed. **[×4 reviews]** | **CONFIRMED** (`:19` visibility / `:21` addr-ready, verbatim) | **H** |
| B | **`PSQ:195`**'s `visibility` definition omits R5's *check-complete* conjunct ("never passes a VSQ entry that has any cflow outside the real PSQ"); 0 occurrences of check-complete on that line. Definition is vacuous for a not-yet-STA'd store — the exact case R5 names. | **CONFIRMED** (grep: 0 hits) | **H** |
| C | **`LQSupport:18`** still says the `PSQCredits` arithmetic "lives in the **parent**" — pre-R2 wording, 20 lines above the file's own corrected §1.1a. My Gate-A/B/C pass fixed §1.1a/§5/§7 but **missed §0 and the header (:7)**. | **CONFIRMED** (verbatim) | **H** |
| D | **`LoadUnit` has 0 occurrences of `uop_idx`** — `execute_vec_load`'s payload lacks the M18 per-uop selector that Block §3.5(a), parent W2, VectorLSQ, StoreUnit and the TB all carry. M18 landed on 4 of 5 files. | **CONFIRMED** (grep: 0) | **H** |
| E | **`uop_id` is defined two incompatible ways** inside Block §0, the file that self-declares "the ONE definition": `:41` says `uop_id := (entry_id, uop_idx)`; `:24/:34/:298` say `(rob_idx, uopIdx) = uop_id`. Different key spaces (instruction vs uop-slot). | **CONFIRMED** (all 4 sites verbatim) | **H** |
| F | **`allValid` is defined nowhere** in the 15 specs (grep: 0), yet is load-bearing in the PSQ drain gate (`:143/:155`) and named in VSQ/StoreUnit. | **CONFIRMED** (grep: 0) | **H** |
| G | **No `generation_alloc` row in the parent** — R3's birth edge exists in the LRQ spec but the W-table (the who-calls-whom authority) still routes only the s2/s3 `enqueue`. | **CONFIRMED** (grep: 0 in parent) | **H** |
| H | **`PSQ:193`'s `st_addr_ready` definition has no barrier clause** (grep: 0) — ADR §10 companion (2) rules the frontier holds at `barrier ∧ ¬processed`; VSQ §3.6 #2 states it and cites "PSQ §3.8", which does not carry it. Vacuous-pass: a load released past an unprocessed FENCE. | **CONFIRMED** (grep: 0) | **H** |
| I | **`MergeBuffer:79/:99` stale filter is bare `rob_idx`** — under D-1=B a freed slot can be re-allocated to a *sibling* uop with the same `rob_idx`, so the fault-discard late beat passes the filter into the new uop's bitmap ⇒ silent gather corruption. The unique key (`entry_id`) exists on the slot. | **CONFIRMED** (`:79`, `:99` verbatim) | **H** |
| J | **`SU:80` vs `SU:127`** — one says "fires the s1 form for every cflow that gets a real PSQ entry", the other "cannot tell the cases apart at s1". With no residency bit on `write_addr`'s return, the ORB-routed cflow's RAW fire — R5's foundation — has no producer. | **CONFIRMED** (both verbatim) | **H** |
| K | **`VectorLSQ:122/:205` stale flags** asserting Block §3.5(a) "does not yet show a `field_idx` line" and `chunk_idx` "appears in no live text" — **both false**: my Block fix landed `field_idx`/`chunk_idx` at `:279/:282`. | **CONFIRMED** (Block carries both; VLQ flags survive) | **M** |
| L | **CONTEXT.md carries the struck row-6b rule as normative** (1 hit) and still says a VLD-side NSQ is "anticipated symmetrically" (1 hit) — both contradict ADR §13. | **CONFIRMED** (grep: 1 + 1) | **M** |
| M | **`ADR 0043:3` Status line omits §13/R5–R6** and calls R1–R4 "the outstanding spec-edit work" although applied. The authority mis-describes itself. | **CONFIRMED** (read: status says "Gate-2 spec edits APPLIED" but the trailing clause still frames R1–R4 as outstanding) | **M** |
| N | **No `docs/block_testplan/LSQv2_*_Test_Plan.md`** — Block §7 requires them; 0 of 15 exist. | **CONFIRMED** (ls: not found) | **M** |
| O | **`SU:132` fault/NC store fires no RAW call** ("no RAW call", "PA is moot") ⇒ `raw-check-complete` unsatisfiable for it ⇒ amended R1's gate never opens ⇒ ROB-head stall, while PSQ §3.4 asserts an excepting store "retires and drains as a no-op pop". | **CONFIRMED** (both verbatim) | **H** |

**The reviews also correctly refute two things** (R1 §4, R5 §8, R3 §7): the parent's §3.4 visibility row *was* re-scoped and W12/§3.3 *do* carry all three conjuncts — my earlier fixes landed. And CRLF=0/CR=0, 0 dead links, and the 13-struck-term zero-live-use claim all hold.

## 3. Honest adjudication — where the reviews disagree with each other

The five reviews agree on substance. Two internal notes worth recording:
- **R1 and R5 both rate RAR/RAW as "not implementable"**; R2/R3/R4 rate them the same. Four-way independence, no dissent.
- **R5 §8 records one divergence resolved against itself**: it initially under-weighted **g-5**, then on reading R1's version promoted g-5 to a **blocking** item (the cflow beat is up to `VLENB` bank-scattered bytes vs the frozen 64-bit `StoreToDCacheReq.data`; no 5th port extension approved). I accept the promotion: g-5 is registered as an open gap, but a *blocking* gap cannot coexist with a "closed" claim.

## 4. What I got wrong, precisely

Three classes, all confirmed:
1. **The `LQSupport §0` R2 residue** (row C) — my R2 sweep was scoped to the sections the finding named, not the whole file. *Same shape as the Gate-2 miss.*
2. **The `uop_id` dual definition** (row E) — my own H4 and H5 fixes introduced **both** forms in one pass and left the choice as a fixlog flag nothing in the spec resolves.
3. **The `execute_vec_load` `uop_idx`** (row D) — M18 landed on 4 files, missed the 5th; my consolidated "M18 applied" is false for LoadUnit.

## 5. Proposed fixes — two buckets

### 5a. Text-level fixes (I can apply without a ruling; ~30 items)
The verified A–O above, minus the ones needing rulings, plus the reviews' editorial lists: `RAW:21` → visibility; `PSQ:195` → add the check-complete conjunct + drop the "near-equivalent" claim; `PSQ:193`/`Parent:134` → add the barrier clause; `LQSupport:7/:18/:32` → PSQ-owned + MaxFlowNum width; Block `:24/:34/:298/:310` → one `uop_id` definition; `allValid` row in PSQ §2; Parent W6 → `generation_alloc`; MergeBuffer stale filter → `entry_id`; VectorLSQ `:122/:205` stale flags struck; CONTEXT rows corrected; ADR/plan status lines; the duplicate sentence/bullet (`Block:124`, `VSQ:16/:18`); the local `IdxW` lines (6 files) + `LqIdxW`; `check_complete` spelling; `state_deq_ptr`→`state_dealloc_ptr`; `SU:69` ragged row; the 0-hit sweeps in Block §7 replaced.

### 5b. Rulings needed (mechanism; grill before the text lands)
These are the reviews' "needs-architect" lists, consolidated and deduplicated — **11 items**:

| # | Ruling | Reviews | My recommendation |
|---|---|---|---|
| **G-1** | **The `raw-check-complete` fire site for a Nacked/TLBI-staled/faulting store cflow** — no third fire exists; `raw-check-complete` is unsatisfiable on the ordinary TLB-miss path (retire deadlock) and on the fault path (row O). | R1 F1-1, R2 F1-1, R3 F-01-adjacent, R4 C6, R5 H9 | Add the **deferred fire** at PSQ §3.9's fresh epoch-stamped result, once per **(cflow, epoch)**, replacing the pre-TLBI slot; plus the `has_exception` carve-out ("check is vacuously complete"). Ratify as an ADR §14 delta. |
| **G-2** | **g-5 — the cflow beat payload vs the frozen 64-bit `StoreToDCacheReq.data`** — blocks the whole store drain path. | R1 §1.3, R2, R4 [g-5], R5 §8 | **ADR amendment:** approve the 5th frozen-port extension (beat = up to `VLENB` bank-scattered bytes + byte-key set), or re-rule the drain as `VLENB/8` sub-beats. Architect's call; without it, no cflow drain. |
| **G-3** | **The two retire-gate facts' carrier** (`cflow-resident`/`raw-check-complete` from PSQ → VSQ walk) — PSQ:52 names the parent table, VSQ:49–51 claim free-internal reads; the specs disagree who owns it. | R1 §2.1-J, R2 C1-5, R4 H5, R5 H5 | One ruling: publish both facts in the parent's table (PSQ produces, parent publishes, VSQ reads). Same seam as G-1. |
| **G-4** | **RAR registration lifetime** — LRQ frees `rar_reg` "with the entry" at completion, but RAR's release law (`deq_not_block`) requires it to outlive completion while any older load is unfinished ⇒ missed `flushAfter`. | R1 §2.1, R2 F1-2, R3 F-06, R5 (RAR/RAW) | RAR owns the lifetime (born at s2, freed by RAR's law); LRQ's `rar_reg` becomes a back-reference or is deleted; strike "dies with it" ×3. |
| **G-5** | **I16's site set** — ADR §4 lists 3 sites (incl. "RAW registration eligibility"); H12 adjudicated that ill-formed and RAW strikes it. 4:1 split set-wide. | R1 BLK-01-adj, R3 F-12 (Q-A), R5 C9 | Amend ADR §4 to match-site (P1) only; align Block/LoadUnit/Parent to P1-only. (The specs already implement the narrowed form.) |
| **G-6** | **The nuke-repair address source** — "replays from its LRQ entry's stored VA" contradicts the entry freeing at completion. | R3 F-18 (Q-B), R2 C1-6, R4 (via M-1) | Rule: squash + refetch as a **fresh dynamic instance** (fresh entry); stored-VA replay applies only to live-entry LRQ replays. Fix ADR §13 wording. |
| **G-7** | **`tlb_walk_done` carrier** — parent publishes a monotone epoch **level**; LRQ consumes a walk-id **set**; ADR/Block/CONTEXT say "pulse". | R3 F-23 (Q-D), R4 (LOW), R1 (M4-adj) | Rule: epoch **level** (+ per-entry `stale_epoch` latch); align LRQ §1.2/§3.2 to the level form. (Same as g-P4.) |
| **G-8** | **`promoted(block_ref)`'s publisher** — `C_SMF`'s second wake disjunct has no producer (PSQ forbids a promote port). | R3 F-24 (Q-E) | Reword to `is_not_before(visibility, block_ref)` (PSQ §3.6 already says promotion advances visibility). |
| **G-9** | **ORB data-only entry's credit** — §3.0 says "four mutators, no other site"; §3.2/§3.7 free "its credit" ⇒ conservation breaks by 1 per early-STD uop. | R3 F-14 (Q-G), R1 PSQ-05 | Rule: no new decrement (it draws from the uop's reserved `nsLsElem` pool); delete the two "and its credit" clauses. |
| **G-10** | **Cancel-path `nsLsElem` return carrier** — a squashed pre-STA uop's credit has no transport (PSQ has no entry to infer it). | R3 F-05 (Q-H), R2 C1-2, R1 PAR-3 | VSQ sums `entries[i].nsLsElem` and carries it on `redirect_clean`'s payload. |
| **G-11** | **Load uop-record free condition** — VectorLSQ's load record has no release ⇒ `VecUopEntries` leak ⇒ vector-load dispatch wedges. | R3 F-04 (Q-I), R1 §2.1, R2 (g-V1) | Rule: free at `execute_vec_load` accept (symmetric to the store's STA-ack ∧ STD-trigger). |
| **G-12** | **Vector uop ordering-mark carrier** — `VecLSQUop` carries neither `sq_snap` nor `aq_class`/`ss_dep`; LoadUnit §1.1 attributes them to it. | R3 F-19 (Q-C), R1 §2.1-E, R2 C1-4 | Rule: the parent dispatch snapshot / VSQ snapshot queue carries them (extend the Q-5′ pending table). |
| **G-13** | **Cross-line scalar high-side Nack / re-inject** — unspecified ⇒ xhold hang. | R3 F-08 (Q-J) | Allow a pipeline-half resend (parallel to B-7's entry-driven retry), since the high side has no entry. |

(R3's Q-F — the RAR class-pending polarity + state machine closure — folds into G-3/G-4's seam; R4's L-1/L-2 and R1's plan/gap-record items are text.)

## 6. Recommended sequence

1. **Grill G-1…G-13** (one at a time, as before) — these are the mechanism questions; ~6 are load/store-path blocking, and **G-2 (g-5) is the one that gates the whole store datapath**.
2. **One interlocking text pass** for §5a (~30 items across the 15 specs + CONTEXT + ADR/plan status).
3. **Record layer**: register the 12 new gap IDs (`g-5a`, `g-16`…`g-19b`, `g-V10`, `g-P4`, `g-R5-facts`, `g-dealloc-source`, `S1a`) in the consolidated list (true count **35 g-IDs**); fix the class tallies; downgrade the "closed" claim in `status.md` and the `343ccf84b6` message until 1–2 land.
4. **Re-review with the unit of analysis = the W-row** (R1 §7's recommendation). Two prose re-audits missed every "unhoused data" defect because the audit unit was the file; the defect lives in the seam between a producer and its consumer.
5. **Only then Batch-1.** Lane-A after this pass: LQSupport and VLQ clean; RAR/RAW unblock with G-1/G-4; the store lane with G-2.

## 7. What the reviews confirm is genuinely solid (so it is not lost)

ADR 0043 fidelity (all five, independently, clause-by-clause) · the 13 struck mechanisms with zero live residue · the empty-forward-window proof (real, three sites) · the R1-amended three-conjunct gate in five files · the 9-site reader-guard (identical list twice) · the beat byte-key set across three parties · CRLF=0 + 0 dead links · the honest `[g-*]` discipline (gaps flagged, not invented) · the ruling-survival matrix (11 live-and-applied / 6 superseded-and-marked / 0 still-live-but-superseded / 0 never-applied).

The architecture is sound and fully landed. What remains is **seam hygiene, one frozen-port ruling (g-5), and an honest record** — no review re-opens a settled mechanism.
