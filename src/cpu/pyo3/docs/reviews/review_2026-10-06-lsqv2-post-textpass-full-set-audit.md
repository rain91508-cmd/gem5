# Review: the LSQv2 spec set after the closure text pass — ADR 0043 fidelity + whole-set coherence

**Date** 2026-10-06 · **Generation** fourth (first to cover `f06637c911`) · **Baseline** HEAD `4236ad9921`
**Commits audited** `edcbfe4d96` → `343ccf84b6` → **`f06637c911`** (the G-1…G-13 rulings + the
five-wave closure text pass) — 15 specs, 3,568 lines.
**Method** 11 read-only auditor panels (store path · load path · RAW/RAR/StoreSet ·
VectorLSQ/MergeBuffer/LQSupport/Testbench · Block+Parent ×2 · plans/CONTEXT/supersession ×2 ·
cross-spec coherence matrix · self-containment & document mechanics · W-row/publication seam sweep).
The orchestrator then **re-read every finding published below as H, plus 27 claims in total, from
the raw files**; 8 panel claims were rejected or re-ranked on that basis (§8). Search ran on a
byte-exact snapshot because grep/Read fail silently over the UNC mount.
**Baseline note** `git diff f06637c911..HEAD -- src/cpu/pyo3/docs/{block_spec_cl,superpowers/o3_execute,superpowers/plans}`
→ **empty**: HEAD's spec set *is* `f06637c911`'s, so every line cite below is the post-closure state.

## Why this review is not a duplicate

The five reviews that preceded it — R1 `…-spec-set-closure`, R2 `…-spec-set-closure-review`,
R3 `…-cflow-spec-adoption-and-coherence`, R4 `…-spec-adr0043-fidelity-coherence`, R5
`review_2026-10-05-…-post-gate2` — all audited **`edcbfe4d96` + `343ccf84b6` only**, i.e. the state
*before* the rulings and the fix wave; `grep -l f06637c911 docs/reviews/*.md` → **no match**. This
document is the first audit of **what the response to those five reviews actually produced**, and it
is the first application of the method `response_2026-10-06…:87` §6.4 prescribed — "re-review with
the unit of analysis = the W-row", because "the defect lives in the seam between a producer and its
consumer". A parallel session's in-flight artifacts (`docs/reviews/lsqv2-final-2026-10-06/`) overlap this brief;
nothing there was edited or merged. **While this report was being written that session published its
own post-G-rulings review, `review_2026-10-06-lsqv2-post-G-rulings-final-review.md`** (six panels,
same seam-unit method). It is a genuinely independent second reading of the same object and reaches
the same Q1 conclusion — **mechanism-level ADR 0043 fidelity PASS, fix logs honest** — while stopping
at **two F1s**; this report's seam sweep and authority-layer audit classify a wider set as blocking,
because it treats *a consumed value with no producing row* as H regardless of whether the prose
around it is self-consistent. **Read the two together**: where they agree (fidelity PASS, the
"closed" claim overstated, the seam as the defect class) the finding is corroborated twice; where
they differ (severity calibration, and the eight findings here that depend on the producer/consumer
rows — PT-H4/H9/H10/H11/H12/H13/H14/H25) a third reader should check the cites, not assume either
tally. Neither report modifies the other.

---

## 1. Verdict

**Q1 — Have all design changes in ADR 0043 and the related plans been faithfully updated into the
spec? — The mechanism text, yes, near-completely. The authorities that govern it, no.**

* The spec-side pass is real and honestly recorded. **All 13 §14 G-rulings have normative spec
  homes**; of the 23 rulings in §12–§14, **20 landed, 3 are pointer-PARTIAL**; the five prior-wave
  blockers (G-1's third RAW fire, G-2's beat width, G-3's retire-fact carrier, G-4's RAR lifetime,
  G-7's carrier split) are all present in the specs; **14 of 14 sampled fixlog claims were verified
  true against the cited lines — zero fabricated edits.**
* The twelve previously-unapplied §8 Gate-0 edits **all landed**, including Gap-1 (`predicated`
  vestigial, `Block_Spec.md:229`), which `reviews/closure/plans.md:145/:258` still record as
  unapplied — and those two tallies ("10 of 12", "11 of 12") contradict each other too.
* **Where fidelity breaks is the reverse direction:** the ADR, the glossary and the plan-sets were
  never updated to match the rulings they granted. `ADR §4:41` still rules the three-site intra-uop
  guard that **G-5** narrowed to two; `ADR §13:128` still says the nuked load "replays from its LRQ
  entry's stored **VA**", which **G-6** ordered reworded; `ADR §2:29`/`§11:108` still free the uop
  record at "loop-end ∧ all-STA-acked", which **G-11** + `Block:209` + `VLSQ:111` strike;
  `CONTEXT.md` carries six superseded rules as normative; and the plan-set that **owns the frozen
  port list** still caps the approved extensions at E1–E4 ("**Nothing else may move**") while the
  specs ship E5 — so a compliant reader is instructed to reject the port every cflow drain needs.
* **Three rulings crossed the file boundary only halfway**: G-5 (three specs still list the struck
  site), G-7(ii) (the store-side `stale_epoch` half is absent from PSQ/VSQ/SU), G-3 (LRQ's own §0
  still says three frontiers). That is the same class the last wave diagnosed, not yet extinguished.
* **Six authorized plan items remain unapplied** (Gate-4's I2 grep re-audit, the DTLBProbeCL
  E2+epoch+`atom_w` addendum, Q-7's response-bundle field lists, F-43/F-55, the test plans, the
  StoreSet size homes), and three **named deliverables do not exist**: `docs/block_testplan/`
  holds **0** `LSQv2_*` plans (required by `Block_Spec.md:371`), `pymtl3/o3-block-tests/` has **no**
  `LSQv2_*` directory (invariant I8 unmet for all 15 specs), and G-11's named
  `test_uop_record_free.py` is **absent** (`ADR:149`).

**Q2 — Is the spec set consistent? — NO.** **26 H-class findings and ~40 M-class**: (a) **cross-file disagreement on
one shared fact** (10: PT-H1/2/3/5/7/15/17/18/19/20), (b) **unhoused data** — a value consumed with
no producer, the class the last wave named and this wave did not clear (8: PT-H4/6/9/10/11/12/13/14),
(c) **gates that cannot be evaluated or never fire** (5: PT-H8/16/21/24/26), (d) **arithmetic that
does not add up** (3: PT-H22/23/25). The dominant cause is structural: **five G-rulings widened one
side of a seam and not the other** (G-3, G-4, G-7, G-10, G-12), and **three widened the specs but not
the authority** (G-5, G-6, G-11 — PT-R1/R2).

**Q3 — Clear, self-contained, logically coherent? — Clear at rule level; NOT self-contained;
coherent at architecture level, incoherent at the seams.** `Block_Spec.md:13` claims "**Self-contained**
… a reader needs no v1 spec and no XiangShan source", while the set carries **404** `ADR 0043 §`
citations, ~1,630 ruling-ID tokens, **765** review/adjudication-ID tokens, **191** `[g-*]` flag
instances across **42** distinct ids, **21 blocking** external-dependency sites (2 unflagged),
**15 broken-reference classes (~60 sites)**, and **11 contradictions inside a single file**. Its own
§7 sweeps (c)/(d)/(f) still self-report **FAIL** at HEAD, and two of the three measure a residue
that no longer exists.

**Bottom line: do not open Batch 1.** The architecture and its spec translation are sound; the set
is not implementation-ready; and — new in this generation — **ADR 0043 itself is now the least
consistent artifact in the set**, because it was the one file the text pass did not visit.

---

## 2. What the text pass got right (re-verified against the raw files)

| Prior finding (response §2) | State at HEAD | Evidence |
|---|---|---|
| row A — `RAW:21`/`:22` release keyed on the struck addr-ready frontier | **FIXED** | `RAW:19` states the visibility key and "**replaced, not supplemented**"; `:22` records the supersession; addr-ready survives in RAW only as a demoted diagnostic (`:57`) |
| row B — `PSQ:195` visibility without the check-complete conjunct | **FIXED** | `PSQ:200` clause (b) "whose **RAW check has not completed**" + the withdrawn near-equivalence claim |
| row H — `st_addr_ready` without the barrier clause | **FIXED in PSQ + Parent** | `PSQ:197`, `Parent:137` both "**Holds at a barrier VSQ entry until `barrier_processed`**" — but not in `Block §0` (PT-H20) |
| row C — `LQSupport:7/:18` "credit arithmetic lives in the parent" | **FIXED, whole file** | `:7` header, `:18`, `:132` all PSQ-owned; `MaxFlowNum` width consistent with `PSQ:246` |
| row D — LoadUnit had 0 `uop_idx` (M18 landed 4/5) | **FIXED** | `LoadUnit:16` "with the **M18 per-uop selector `uop_idx`**", `:59/:94/:106/:249` |
| row E — `uop_id` defined two incompatible ways | **FIXED at 5 of 6 sites** | `Block:24/34/309/321/582` now separate the two key spaces; `:41`'s **tail sentence** re-collapses them (§5, "Rulings that stopped at a file boundary") |
| row F — `allValid` defined nowhere | **FIXED** | `Block:42` "`allValid := addrValid ∧ dataValid`" (unique home) + `:43/:44` + `:584` tombstone; consumers `PSQ:145/157`, `SU:138/175`, `VSQ:116` |
| row G — no `generation_alloc` W-row | **FIXED** | `Parent:58` **W6a** (+`:59` W6b, `:213` `test_w6_generation_edge.py`); 7 child cites still name the retired plain `W6` (§5, "Stale cross-file claims") |
| row I — `MergeBuffer:79/:99` bare-`rob_idx` stale filter | **FIXED at both sites** | `MB:80` "**keyed on `entry_id` — NOT `rob_idx`**" with the sibling-ABA rationale; `:47/:48` carry the field; sender aligned at `LoadUnit:79/80` |
| row J — `SU:80` vs `SU:127` RAW-fire owner | **PARTIALLY FIXED** | `SU:81/128` now state the three-site split + `[g-19]`'s two readings; the operative sentence still consumes a residency bit no return carries (§5, "Rate, arity and cycle agreement") |
| row K — `VectorLSQ:122/:205` stale `field_idx`/`chunk_idx` flags | **FIXED** | `VLSQ:122` "[LANDED]" against `Block:290/293`; `:194` struck; `:208` CLOSED — but the same class recurs at `VLSQ:206` (§5, "Stale cross-file claims") |
| row O — fault/NC store fires no RAW call ⇒ head stall | **FIXED** | `PSQ:149` "a `has_exception`/NC store **has no address to check**, so its check is **trivially complete**"; `VSQ:110/115`, `SU:133` |
| row L — CONTEXT carried the struck row-6b park | **FIXED** (the VLD-NSQ half **not**) | `CONTEXT:768/769`; vs `:624` (PT-R6) |
| G-1…G-13 application | **APPLIED** | G-1 `PSQ:149/183/208` + `RAW:41` · G-2 `Block:146/250/276` + `PSQ:159/160` (one beat = one call) · G-3 `Parent:140` · G-4 `LRQ:28/87/103`, `RAR:19/96` ("dies with it" gone set-wide) · G-5 `Block:77`, `LoadUnit:26/203/280`, `Parent:55`, `RAW:17` · G-6 `Block:323`, `LoadUnit:158/171`, `LRQ:110/147` · G-7 `Parent:142/143`, `LRQ:54/89/125` · G-8 `LRQ:128/206`, `Block:597` (`promoted(` struck) · G-9 `PSQ:112/122/191` · G-10 `VSQ:38/47`, `Parent:113`, `PSQ:191` · G-11 `VLSQ:39/105` · G-12 `LoadUnit:58/138`, `VLSQ:47` · G-13 `SU:165-168` |
| `st_data_ready_vec` retired / `numLsElem` swept / struck mechanisms | **CLEAN in the specs** | 0 live readers; 0 live `numLsElem` uses in `specs/` (4 tombstones); `paddr2`/`memory_type2`/`vec_inactive`/`reg_offset`/`FlowIssueRate`-as-flow-pacer/`state_psq_credits` occur only in strike text |

**Credit where due:** the response doc's §5a list was executed in good faith, the `[g-*]` discipline
held (every gap is flagged rather than papered over, and the specs repeatedly say "flagged, not
invented"), CR=0 and 0 dead links still hold, and the 13 Rejected alternatives all stayed rejected.

---

## 3. H findings — cross-file disagreement on one shared fact

**PT-H1 — `visibility`'s subsumption test has two incompatible extensions.** `ADR:126`,
`Block:45/48/79/339/558` and `RAW:19` all justify keying RAW on `visibility` with the argument that
"an **addr-unknown store has no PSQ entry yet** (allocation is at STA), so it is *outside the PSQ*
exactly like an ORB-resident store". But `PSQ:116` allocates on the Nack path: "A **Nacked** slot
… **allocates the entry** but writes the `no_valid_translation` mark instead of the address
fields." `PSQ:200`'s operative clause (a) is therefore the correct one ("ORB-resident, **stale, or
Nacked** — addr-ready or not"), and `PSQ:197`'s addr-ready gloss ("all its cflows PSQ-resident or
drained") uses `PSQ:148`'s residency, which *excludes* stale/Nacked. **An implementer who builds the
frontier from entry-existence — the reading the §0 row invites — advances it past a Nacked head
store, the load releases its RAW registration, and the violation is missed**: precisely the failure
R5 exists to prevent. One substitution fixes it everywhere: "no PSQ entry **with a valid
translation** (ORB-resident, allocated-but-Nacked, or stale)".

**PT-H2 — the parent publishes `st_addr_ready_frontier` to consumers the ADR keys on `drain`.**
`Parent:137`'s consumer column reads "the per-uop MDP/ordering gate (`C_MA` …), **the
`C_ST`/`C_SMF`/AMO-DRAIN sites**, StoreSet's strict gate … and RAW §1.3 as a diagnostic read only".
`ADR:89` rules "the existing `C_ST` cause holds its PA read until **`drain_frontier`** ≥ `sq_snap`";
G-8 gives `C_SMF` `drain ∨ visibility` (`Block:597`); `LRQ:47/48` assign both to `drain`; and
`Parent:138`, the very next row, *also* lists "AMO-DRAIN (`C_ST` aq_class), C_SMF wake" as the
**drain** consumer. The file contradicts itself, and `Parent:215` turns the row into a test.
**Consequence:** wiring the aq/atomic gate to addr-ready releases the RMW's PA read while older
stores are still pre-drain — a silent RVWMO/AMO ordering break.

**PT-H3 — dispatch backpressure: the ADR's slogan and the ADR's conjunction are not equivalent, and
`Block:51` asserts they are.** `Block:51`: "Dispatch's vector-store backpressure is **exactly the
negation** of I1's admission conjunction … stall ⇔ `VSQ-full ∨ (credits < nsLsElem ∧ NSQ-full)` …
the two rules **can never disagree**". `Parent:102` states that conjunction and then, in the same
bullet, the bare ADR §6 slogan "**VSQ full OR NSQ full**", repeats it at `:164`, and asserts it as a
test at `:217`. The predicates differ in exactly the case `Block:51` names (NSQ full ∧ credits
sufficient): the slogan stalls, the conjunction admits. `Block:51` is not a reconciliation of
`ADR:49`, it is a replacement of it — and the §6 test currently asserts the replaced form.

**PT-H4 — the ORB reader guard is load-bearing and has no producer.** `ADR:45` rests *all*
correctness of the full bidirectional swap (including addr-ready eviction) on it. `PSQ:66` lists
`reader_guard` in the state tuple — its **only** occurrence in the entire set; `PSQ:185/187` give the
consumption rule and the nine-site list but **no setter, no clearer, no per-site set event**, and
five of the nine readers live in other structures with no notification port (`RAW` never mentions
the guard and exposes no busy output, `RAW:47-49`). Also `Block:50`'s "ORB entries never forward and
**never translate**" needs one reconciliation sentence with `PSQ:173`'s §3.9 ORB re-issue (which
`ADR:103` requires). **Verdict: the swap as ruled is unimplementable as specified.**

**PT-H5 — `retire_ready_frontier`'s definition contradicts its own advance rule.** `Parent:140`:
"the oldest VSQ entry **not yet (all cflows PSQ-resident ∧ RAW check complete)** … It is
`visibility_frontier` **minus the drain conjunct**"; `PSQ:199` repeats it. But `PSQ:148` defines
`cflow-resident` ⟺ "every cflow … holds a **real PSQ entry** (`allocated`, `ps_idx`-housed)", and
`PSQ:167` pops and frees entries as they drain. So a **drained** entry is `¬resident`, i.e. forever
"not yet ready": a combinationally re-derived pointer stalls at the first entry that begins
draining, and every younger entry then fails the walk's conjuncts ⇒ ROB-head stall. The advance rule
("`Advances on: the entry's last cflow becoming PSQ-resident`" + monotone) is the saving grace, but
the two are stated in different files and the definition itself lacks the `∨ drained` escape that
`visibility` has. One clause fixes it: scope the scan to **not-yet-retired** entries, or add
`∨ drained`. Same row: it claims to close "`g-R5-facts` **and `g-dealloc-source`**" while
`VSQ:235/236` keep the *drained-fact-for-FREE* half of `g-dealloc-source` open — one id, two
closure states.

**PT-H6 — the vector store's cflow compute has no input that can drive it.** `SU:120` must derive
the uop's active flows **per addressing mode** (UNIT_STRIDE/WHOLE/STRIDED/INDEXED/SEGMENT, "VectorLSQ
§3") and coalesce them; `SU:127` calls `write_addr` with `(vsq_id, **nsLsElem**, slots[…])`; `SU:114`
raises on "not naturally aligned to **its EEW**". The only inbound edge is `execute_vec_store(tid,
rob_idx, uop_idx, base_vaddr, stride, idx_operand, vma_mask)` (`SU:53`, identical at `Block:319`) —
**no `vecMode`, no EEW, no `nf`, no `nsLsElem`** — and `SU:85` closes every other door: combinational
reads = "the committed redirect register (kill filter); **nothing else**". `VLSQ:24` states the split
explicitly ("**This block computes no cflows** … it … states the addressing-mode formulas **those
pipelines consume**") and `VLSQ:204` confirms only the operand group crosses. Neither the credit
release, nor the flow enumeration, nor the alignment term is computable at the site that owns them.
This is the store-side twin of the last wave's "the vector shape inputs that make §3.1a's cflow
algorithm executable at all" — still unhoused.

**PT-H7 — `[g-20]`'s `credit_return` composition is not computable, and `VSQ` states it two ways.**
`VSQ:47` requires "the full `nsLsElem` for a not-yet-STA'd uop, one per allocated `psLsElem` entry
for a uop that already reached STA … a literal sum of `nsLsElem` over *all* canceled uops would
**over-return**". `VSQ:38`, nine rows earlier in the same table, states exactly that literal sum:
"the **sum of `entries[i].nsLsElem`** over the uops it cancels". And the amended composition needs
state the VSQ does not hold: `VSQ §2`'s entry table (`:75-81`: `allocated`, `rob_idx`, `uop_idx`,
`nsLsElem`, `barrier/barrier_processed`, `executed`, `fault`) has **no `psLsElem` and no
STA-status**, `executed` cannot proxy it (`SU:69` fires it at delivery/RMW/SC resolution, after STA),
and `PSQ:252` forbids the only structure that could infer it ("no PSQ-side recomputation from
freed-entry count"). `[g-20]` flags the *arithmetic*; nobody flagged the missing **state**. Note too
that `ADR:148` itself routes the STA'd half "via the normal per-entry free" — i.e. PSQ-side — so the
single-carrier form is also a drift from the ruling it implements.

**PT-H8 — `barrier_processed` has three simultaneous dispositions and gates the head.**
`VSQ:39`: "`set_barrier_processed` | parent (the placeholder's processed event — **setter TBD
[g-10]**)", `VSQ:150`/`:231` and `Block:478` keep the flag open ("ADR names the flag but not its
setter — the parent/VSQ **must own** the producer"), while `Parent:127` has **already wired one**
("`nonSpecInstReady(rob_idx)` … **it sets `barrier_processed`**") without a ruling — and that path
is the aq/SC anchor release, leaving a plain FENCE's release unstated. Meanwhile `VSQ:153` makes an
unprocessed placeholder **hold the retire walk** and `PSQ:197/200` hold both frontiers on it, so an
unfired flag parks the ROB head forever. Needs one ruling naming the producer, then four files
align.

**PT-H9 — the Q-5′ / G-12 dispatch-latched pending table is owned by the parent and declared by
nobody.** `ADR:150` rules it the carrier of the vector uop's ordering marks; `Block:337` assigns it
("latched by the parent's Q-5′-class pending table (keyed `lq_idx`) at `insert_load`/`insert_store`
and read combinationally by the vector execute edges"). The parent names it **once, as somebody
else's data** (`Parent:71`, W18's note). Its §2 state table (`:80-91`, read in full) has **no row** —
only Layer-1 `pending_*` intake buffers; W1 (`:52`) writes nothing into it; §1.2a's "every
cross-child read goes through the parent" mesh (`:33-44`) has no read row although `LoadUnit:61`
polls it combinationally; and the squash fan-out (`:109-122`) never clears it ⇒ unbounded growth
**and** stale `lq_idx → sq_phys_idx` aliasing across redirects, an I19 breach. G-12 widened a table
that was never housed. **Consequence:** every vector uop's `sq_snap`/`ss_dep`/`aq_class`/
`strictly_ordered`/`pc` — i.e. the whole per-uop MDP gate set of `ADR §6a` — has no carrier.

**PT-H10 — no producer resolves a vector load uop's `(rob_idx, uop_idx)` into `lq_idx`/`entry_id`.**
`Block:41` asserts the bridge is "`lq_idx` (**already in the `execute_load` payload**)" — that is the
**scalar** `execute_load` (`Block:237`); `Block:321` repeats it. The vector payload (`Block:318`,
read in full) is `(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand, vma_mask, old_vd)` — no
`lq_idx`, no `entry_id`. **No `lq_idx_of()` lookup exists anywhere in the set** (the only export is
`VSQ:58`'s `vsq_id_of`), and the VLQ cannot answer it: its entry fields are `allocated`, `rob_idx`
("shared by all uops of one vector instruction … NOT a unique uop key", `VLQ:62`), `isvec`,
`committed`, `debug_paddr` — **no `uop_idx`** (`:60-66`), and `§1.2` exports no id read. Yet
`LoadUnit:94/106` key `state_coalesce` on `(entry_id, uop_idx)` and `VLSQ:97` key the uop record the
same way; `LoadUnit:59` simply invents `mb_index`/`entry_id` on its own input row and flags only the
carrier (`[g-L15]`). **Consequence:** under D-1=B sibling vector uops collide in the coalesce stage,
the MB slot and the LRQ identity — exactly the hazard `MB:80` was rewritten to close.

**PT-H11 — `translate_result` is not an input anywhere, though four consumers key on it.** The
external-port census (`Block:233-257`, read in full) lists `translate_req` as an **out** row and
`dcache_load_resp`/`dcache_store_resp`/`dcache_va_probe_resp` as the D-Cache response **in** rows —
**there is no `translate_result` in-row**, no bound, and no routing edge. Yet it is the carrier of
four ruled mechanisms: the E2 `memory_type` classify (`Block:417`, `SU:126`), the epoch check that
makes a pre-invalidation result unconsumable (`ADR:103`, `PSQ:148`), G-1's deferred RAW fire
(`PSQ:208`), and **G-7(i)'s `C_TM` wake**, which `Parent:142` publishes as "the DTLB response itself
… routed by the parent's `translate_result` fan-out" while attributing the fan-out to W16, whose
payload (`:69`) carries only `tlbi_inv`/epoch/`tlbi_sync_comp`. And `Parent:25` binds the parent to
"the Block §3.1 table **verbatim**", so the whole response path is unrouted.

**PT-H12 — the LRQ's birth/fate payloads omit the fields the LRQ says it writes.** `LRQ:93`
(mutation discipline, read directly): "`uop`/`cause`/`block_ref`/`resolved_addr`/`mb_link` are
written at **`generation_alloc` (the birth edge)**". The actual payloads: `generation_alloc` =
`(tid, cflows: [(cflow, resolved_addr, rar_reg, mb_link?)] ≤ LoadPorts)` (`:38`) and `enqueue` =
`(tid, reqs: [(cflow, cause, block_ref, tlb_hint_id?)] ≤ LoadPorts)` (`:37`) — **`uop` appears in
neither**, and `block_ref`/`cause` only at s3. `LRQ:80` defines the missing `uop` as
`rob_idx, lq_idx, sq_snap, pc, size, tid, isvec` — **no `uop_idx`**, so the per-uop key that
`squash_cancel` (`:40`, "entries of every flushed **uop** die") and the wake arithmetic
(`:124/127/131`) depend on has no producer. Also `:99` concedes the line PA is an s1 product, so
writing `resolved_addr` "at birth" is itself the wrong edge.

**PT-H13 — `early_fired` has no write edge, and the compensation it dedupes has no path on kill.**
`LRQ:90` declares `entries[i].early_fired` set "s2 L1-probe hit (**via the LoadUnit's early site**);
final completion or kill clears"; `LoadUnit:192` "The LRQ entry's `early_fired` bit **is set with
it**". But no port carries it: `:37/:38`'s payloads lack it, W6a/W6b (`Parent:58/59`) lack it, and
LoadUnit §1.2 has no output row for it — Q36/`ADR:109`'s once-per-early dedupe has no carrier. The
same section's *kill* half is worse: `LRQ:68/145` route the compensating `fu_real_complete` through
"the LoadUnit's completion site", whose only kill entry is **row 1** (`LoadUnit:153`), a fate that
requires **a pass in the pipeline**. An `allocated ∧ ¬scheduled` cflow (held on `C_MA`/`C_ST`/
`C_SMF`, or parked) is killed by `squash_cancel` with no pass and no LRQ output ⇒ the owed
`fu_real_complete` never fires ⇒ the IQ entry and scoreboard stay pending forever. `ADR:109` rules
"fired at final completion **or kill**"; only the first exists.

**PT-H14 — TLBI has no LRQ write edge and the LRQ exports no stale status.** `LRQ:88/89/151` name
`tlbi_inv` as the **sole writer** of `stale` and of G-7(ii)'s `stale_epoch` latch, and `Parent:69`
(W16) routes it to LRQ/PSQ/ORB — but the LRQ's callee interface table (`:35-41`) lists five ports
(`enqueue`, `generation_alloc`, `generation_hold`, `squash_cancel`, `mdp_wakeup`) and **no
`tlbi_inv`/`mark_stale`**. Symmetrically §1.3's output census is `reissue_out` only and §1.4 "None",
yet `:151` says "`tlbi_sync_comp` counts this structure's stale entries toward the parent's zero-stale
aggregation" and `LoadUnit:84` ORs "the `tid`'s **LRQ entry marks**". No read row exists in
`Parent:33-44/135-146`, and `Block:486` only says "the parent aggregates". **`tlbi_sync_comp`
reaching zero — `ADR:103`'s stated exit condition — is unimplementable from the LRQ side.** Store-side
companion: `Parent:143` publishes `state_tlb_walk_epoch[tid]` for "**LRQ/PSQ/ORB** … re-arm" with an
entry-latched `stale_epoch`, but PSQ/VSQ/StoreUnit have **0** occurrences of `stale_epoch` or
`tlb_walk` (`PSQ:206` re-issues on the mark alone, so a full flush re-translates before the walk
drains).

**PT-H15 — the s1 merged call has two different slot bounds on its two outputs.** `PSQ:118`:
`write_addr`'s `slots` are bounded by "`psLsElem ≤ MaxFlowNum` … **not** by
`storeAddrPorts + VStoreAddrPorts`", "one call carries **one uop's whole cflow set**", and it
dismisses the mismatch as "**the RAW-side twin (`RAW:37`'s `store_addr_writeback` ≤
`storeAddrPorts`) is the RAW spec's bound to fix, not this file's**". But `RAW:41` has already been
fixed — its bound is now "`≤ MaxFlowNum + storeAddrPorts` slots per call … the merged worst case"
(C1-18) — so the PSQ cites a line that no longer says what it objects to, and the two sides of the
same effect set disagree: 16 vector cflows + 2 scalar STAs fit `RAW:41` but not `PSQ:118`.
**Consequence:** either slots are dropped (never get `addrValid` ⇒ `st_addr_ready` holds forever ⇒
the amended-R1 head stalls) or two calls per cycle ⇒ I5/I6 breach. The same family recurs at
`set_can_wb` (≤1/cycle, `PSQ:43`/`VSQ:46`, single-`vsq_id` payload) against a walk that fires it
"per retired entry" of an instruction of up to 8 uops (`VSQ:105/112`).

**PT-H16 — RAW's store-side arrival has no home for its worst case, and the spec forbids one.**
`RAW:41` admits up to `MaxFlowNum + storeAddrPorts` slots per call (= 18 at VLEN=128 parity);
`RAW:76` gives the pipeline **one** `nuke_pipe.p0` latch and `:78` declares "every entry field is
write-once … the pipeline registers are written only by the pipeline" — no input stage. `RAW:100`
nonetheless asserts "a same-cycle extra store beyond the latch width is **staged into the next P0
slot**, so the one-slot `nuke_pipe.p0` latch never drops a contributor", and `RAW:145` (§6) demands
that obligation be tested, while `RAW:106` presumes parallel contributors ("contributing producers'
P3 results merge") — the opposite reading, at a fixed N+3 latency (`:117`). **The file supports two
mutually exclusive implementations and satisfies neither.**

**PT-H17 — `revoke` consumes ids that no response produces.** `RAW:42`: `revoke` takes
`(tid, entry_ids ≤ LoadPorts)` from "LoadUnit s3 (W3 return path)", and `RAW:128` calls it
"Index-based `revoke` (response/registration-carried ids)". But RAW declares **no response interface**
for `register` (`:40` row, `:49` outputs, `:53-58` reads) — RAR solves precisely this at `RAR:45`
(`resp[slot] = (alloc_id …)`). Revoke is load-bearing: `RAW:73/87` rest the optimistic-`datavalid`
soundness argument on it.

**PT-H18 — RAR's violation age test keys on `rob_idx`, which sibling uops share.** `RAR:104`
(read directly): `match_mask[i] = allocated[i] ∧ exact_key_match(…) ∧ **is_after(entries[i].rob_idx,
Q.rob_idx)** ∧ released[i]`. Under D-1=B the whole instruction shares one `rob_idx`
(`Block:461` step 1, one VLQ/VSQ entry per uop), and the set states the consequence as law elsewhere
— `StoreSetCL:17` "A **per-uop** key is mandatory under D-1=B (all sibling uops share `rob_idx`)",
`Parent:55` likewise. RAR registers **per cflow** on a line key, so two uops of one vector load
routinely hash to the same key, `is_after` on equal `rob_idx` is **false**, and the
younger-released/older-rereads-newer case *inside one instruction* never fires ⇒ an undetected stale
read. The finer key is already stored (`RAR:69 entries[i].lq_idx`) and used only for release
(`:96`). `RAR:166` records "Open Items: **None**" and no §5 simplification or §6 test admits the cut.

**PT-H19 — the cross-line store's high line is RAW/RAR-invisible, and three files disagree about
whether that is open.** `ADR:106` rules "line-crossing = **one entry** + second PA in the
UnalignQueue" and `ADR:63` one address per entry. `RAW:132` asserts the opposite — "a cross-line
scalar store is now **two cflow slots**" — while `PSQ:288` and `StoreUnit:270` keep the real state
open as `[g-12]`: "one cflow ⇒ one RAW payload slot and one forwarding key, both ruling the entry's
**(low) line**; the ADR is silent on the high side's RAW/forwarding visibility", and
`StoreUnit:270` adds "this block's §3.6 #2 keys the RAW slot on the low line". `RAR:17/130` state
low-line-only as **settled law** ("its high side is a *completion splice*, not a registration") with
no gap recorded. **Net: a load on the high line is never nuke-covered**, and one file records the
hole, one mis-states it, one denies it.

**PT-H20 — `st_addr_ready`'s barrier clause is missing from the Block's canonical definition.**
`Block:48` defines it as "the oldest VSQ entry **(with store bytes)** not yet fully address-visible"
— the very parenthetical that lets a zero-store-byte FENCE placeholder pass vacuously — and attaches
"plus the barrier clause (I18)" only to `visibility`. `Block:79` (I18) does the same, `Block:478`
(§6.5 companions) states it, and `PSQ:197`/`Parent:137` carry it. Since `Block:552` declares §0 the
family's **vocabulary authority**, the row a sub-spec is told to adopt is the one row that lacks the
clause ADR §10 companion (2) rules.

**PT-H21 — the StoreSet `storeList` key set is unsatisfiable as written (self-acknowledged).**
`SS:73` #2 "at most one live entry per `vsq_id`" (normative) + `:84` unconditional insert on
`alloc_store` + `:105` CAM lookup by `vsq_id` + `:112` invalidation **only** on `squash`, against
`ADR:122` R4, which pins the VSQ-id's life to "enqueue to fully-drained" — i.e. **reuse is
guaranteed**. `SS:186` [M11] states the collision plainly ("a **VSQ-id reuse after a fully-drained
dealloc** inserts a second live entry with the same `vsq_id` and breaks §2 #2's uniqueness
invariant") and the file ships the contradictory set anyway: any implementation either trips the
assert or silently mis-keys `updateLFST`, and §3.5's LFST-liveness invariant (`:72`) inherits a
stale `valid` naming a reused id. This is a genuine ruling request: **which edge owns removal**.

---

## 4. H findings — arithmetic that does not add up

**PT-H22 — `DTLBPorts` is sized below its own stated demand.** `Block:179` sets `DTLBPorts = 5`
with the bound "upper bound `LoadPorts + storeAddrPorts`" (`:211` asserts `DTLBPorts ≤
LoadPorts+storeAddrPorts`), but the requesters per the same table are `LoadPorts` 3 (`:172`) +
`VLoadPorts` 1 (`:182`) + `storeAddrPorts` 2 (`:173`) + `VStoreAddrPorts` 1 (`:183`) = **7**, before
the **entry-driven re-translation** retries `ADR:108`/`PSQ:206` mandate (`Parent:76` even says
"child re-translation paths alias one DTLB port") and a TLBI flush that marks every entry at once.
Either the ceiling is wrong or a request silently stalls a pass.

**PT-H23 — the `SEGMENT` flow-count row and the `uopNum` clamp cannot both hold.** `VLSQ:81`
justifies `SEGMENT(nf) → VLEN/EEW` by "the instruction-level `(nf+1)` factor lives in decode's
`uopNum` (**Block §2.1 — `max(1, LMUL·EEW/SEW, LMUL) × (nf+1)`**), because decode splits the
segment's fields **across uops** (one field-group per uop)", and `Block:291` repeats "one field-group
per uop". But `Block:140` was amended to **`clamp(… × (nf+1), {1,2,4,8})`**, explicitly saying the
unbounded product "is **not** attainable". Where `(nf+1) ×` field-slices exceeds 8 — e.g.
`vlseg2e8.v` at LMUL=8 (16 slices), or any nf ∈ {2,4,5,6} — decode cannot give one field-group per
uop, a uop's flow count becomes `k·VLEN/EEW`, and `VLSQ:95`'s normative "**`nsLsElem ≤ MaxFlowNum`
… **HARD RAISE**" fires **on a legal instruction**: H1/B-2's overflow returns through the clamp.
The reconciling RVV legality constraint `LMUL × (nf+1) ≤ 8` appears **nowhere** in the set (R1
BLK-07 asked for it), and `VLSQ:163`'s `test_flow_count_table.py` sweep ("per mode
`nsLsElem ≤ MaxFlowNum` … the SEGMENT row included") is exactly the test that will fail. This also
undercuts `ADR:17`'s "adversarially verified across every legal RVV mode", which the plan §3.1a
table is cited to prove.

**PT-H24 — a load uop with an empty participation set can never complete.** `LoadUnit:114`,
`VLSQ:98`, `MB:74`: non-participating elements "**generate no cflow and no LRQ entry**" (so
`MB:81`'s arrival is impossible for them). But `MB:83` "Re-evaluate completion (§3.2 **after every
arrival**)" and `MB:87` "Completion condition (**re-evaluated per arrival**)" name arrival as the
only trigger, and `MB:107` concedes "a `fof` uop with **no participating element never reaches this
rule**". An all-masked uop, `vstart ≥ vl` or `vl = 0` (all legal: `VLSQ:95` asserts only
`vstart ≤ vl ≤ VLMAX`) therefore fires no per-uop mark, falls into the VLQ's own declared hold class
(`VLQ:86` "a vector uop whose **bitmap never fills**"), freezes `ld_wb_ptr`, and stalls RAR/LRQ
oldest-first selection while leaking the VLQ entry, the MB slot and the `VecUopEntries` record.
`ADR:27` assumes the reverse ("its MergeBuffer bytes are covered by the exec-context call **and the
completion rule**") — the rule exists, no spec gives it a fire site. Fix: re-evaluate completion on
`alloc_slot` and on `vec_exec_context` (already a precondition of every completion, `MB:94`), and
state the empty-participation completion explicitly.

**PT-H25 — LQSupport's credit/free-list invariant is false for the topology it serves.**
`LQSupport:40`: "The two never disagree on capacity (`credits ≤ free_list.size` by init …)" with
`credits = PSQSize + ORBSize` (`:18`); `:22/:32` instantiate **two separate** FreeLists (PSQ, ORB),
and §8's assert (`:144`) says "assert `credits ≤ free_entries` after every event" — read against
either instance it **fails at reset** (`PSQSize+ORBSize > PSQSize`). Needs `credits ≤ psq.size +
orb.size`.

**PT-H26 — `LoadUnit:106` applies G-11's free-at-accept to the structure that must survive the
hold.** The row for `state_coalesce[tid][uop_id]` says "the uop's **own record frees at that
accept** (G-11 — §3.1a #4) **or on squash/loop-end**", while the same row's role column says it
holds "the active uop's operand set + the coalesce cursor + the computed cflow set" and `:116` holds
cflow generation until a per-uop gate passes; `:117` correctly applies G-11 to the **VectorLSQ**
`uops[]` record. G-11 (`ADR:149`) rules that record, not the coalesce stage. **An implementer
honouring §2 drops the operand set and cursor at the accept edge and loses every uop whose
generation is held.** The cell also self-contradicts ("frees at that accept … or on squash/loop-end")
and revives the "loop-end" wording `Block:209` strikes.

---

## 5. M findings — 11 groups, ~40 items (rework, ambiguity, or loudly wrong asserts)

An L tier is folded into these groups rather than listed separately: frontier/symbol spelling drift against `Block:519`’s one-canonical-symbol rule; `Block:130`’s `bank_map` mandate vs 71 “bank map” uses in 11 files; the six-companion renumbering at `VSQ:148-155`; `SU:21/140` writing `drain_frontier ≥ sq_snap` where ADR 0042 needs `is_not_before`; `LRQ:24`’s three-frontier list; `Block:446` rendering R4’s “(= the current `state_deq_ptr`)” as a tautology; `is_fence_store` still on `insert_store` (`Block:236`) against `Block:263`; `LRQ`’s §3.1 → §3.2a → §3.2 heading order; `ADR:162`’s stale Gate-0 note; and `Block:371`’s test-plan requirement sitting in §4’s prose where no invariant enforces it.

**Rulings that stopped at a file boundary.** G-5's third site still live in `PSQ:18`, `SU:18`,
`VLSQ:144` ("at all three match sites") against `Block:77`'s corrected two-site form — and
`Block:594` admits the deferral ("ADR §4 … align in their own passes"). G-3: `LRQ:24` still lists
**three** VSQ-id frontiers, so the load side never sees the fourth pointer. G-7(ii): store-side
re-arm absent (PT-H14). G-11: `VLSQ:111/201` strike `ADR:29`'s live wording and cite "§12's ratified
form", which §12 does not contain.

**Rate, arity and cycle agreement.** `RAW:16`'s `whole_line` gloss **inverts** its own
support library: `LQSupport:98` matches iff line-equal **and** (`whole_line` **or** sub-line-equal),
i.e. `whole_line` *skips* the 2-bit sub-line compare, whereas `RAW:16` says the sub-line term is
"dropped … **unless** `whole_line` is set" — the opposite — while `RAW:149`'s own test row has it
right. `PSQ:28/39-41` "≤1 call per interface per cycle"
vs `SU:25` "… **per instance**" with `storeAddrPorts=2 + VStoreAddrPorts=1` completing the same
pass; `write_data`'s bound column hedged in-payload against itself (`PSQ:40`) because one call
carries one uop's cflow set (`PSQ:118`); `LoadUnit:28`'s per-instance scoping vs `Block:66`;
`forward_query`/`register`/`alloc_and_query` fed by 3 `LoadPorts` instances with no named merge
stage (W6a shows the pattern that W3 lacks); `accept_vec_uop` ≤ `VLoadPorts` = 1 vs ≤4
inserts/cycle in W1; StoreSet `check_inst`/`alloc_store` declared with **no** per-cycle bound
against 4+4 inserts (`SS:37/43-44`); W3 says the s2 queries are "combinational within the pass"
while all three callees register their responses at s3 (`PSQ:62`, `RAR:59`, `RAW:60`, `LoadUnit:15`),
and `RAR:59` ("a Nack must be known at s2") contradicts `RAR:45/116` (response readable N+1);
`LoadUnit:75`'s "enqueue exactly once per pass that **reaches s3**" hard assert is falsified by the
row-5 park (`:157/169`), which reaches s3 and re-runs s2 without enqueuing — and `LRQ:106` restates
that assert as normative; RAR's advertised "**2-cycle** detection" (`RAR:28/148`, `LoadUnit:15`,
`PSQ:51/139`) is a 1-cycle registered response per its own §4 table and `LQS:121`'s `num_w_delay=1`.

**Ownership and precedence.** `Block §3.7` declares Block > sub-block, yet `Block:228` delegates its
own §3.1 signature authority to `LoadUnit §1.1`/`StoreUnit §1.1` while `Parent:25` binds itself to
"the Block §3.1 table **verbatim**" — an inversion, and the reason `execute_vec_load` now exists in
**three** signatures (`Block:318` 8 fields, `LoadUnit:59` 10, `TB:59` 8), with `[g-L15]` declaring
only the carrier unruled. `Parent:19`'s V10 bullet ("the parent never sees flows **or cflows**;
cflow computation is VectorLSQ/STA-LDU territory") mis-homes the compute (`ADR:17` puts it in the
vector STA/LDU pipelines) and denies the cflow-granular payloads W3/W4/W6a/W10 carry. `PSQ:167` and
`VSQ:112` both claim to produce `stores_to_wb` into one parent aggregate. The **link head** is
claimed by `Block:40`/`PSQ:17/66` but has no field in `VSQ §2`, and `SU:159` offers it as a route to
the element→cflow map that `SU:85` forbids reading; `Block:209/327` give that map two possible homes
and `[g-15]` leaves its builder unruled. `Block:335` names `sq_empty`'s consumer as the **VLQ**;
`Parent:38/145` and `LRQ:55` name the **LRQ**.

**Undefined-then-used, live at HEAD.** `allValid` — defined at `Block:42`, cited by no consumer, and
its claim "`canWB` is never set for a uop whose cflows are not `allValid`" is not produced by the
three-conjunct gate (`Block:444`: executed ∧ resident ∧ check-complete — no `dataValid`) while
`PSQ:157` keeps `allValid ∨ has_exception ∨ sc_failed` live: one of the two is dead code. `uop`
(PT-H12) and `uop_idx` on the load side (PT-H10). `reader_guard` (PT-H4). `early_fired` (PT-H13).
`stale_epoch` on the store side (PT-H14). `flushed[i]` in `RAW:102`'s `need_check` — no such field in
§2, and `:123` applies `pending_squash_cancel` before step (2), so the term is vacuous or refers to
unstated state. `alloc_ret` (`RAR:63` state tuple, no field row, one occurrence in the file).
`RAR` receives `lrq_idx` (`:38`) and never stores it, though `LRQ:87`/`RAR:19` rely on "RAR's
`lrq_idx` associates" to justify deleting `rar_reg` (`[g-L13]` still open). `CAUSE_NONE` — `LRQ:23`
locks three-bit causes with no none-value while `:99` speaks of "a **cause-free** generation", so a
cause-free entry encodes `C_FF` whose wake (`:124`) then polls
`is_not_before(drain, block_ref)` on a field with no store identity. `chunk_idx` — "landed" per
`VLSQ:122/208`, used by no formula and emitted by no TB knob.

**Stale vocabulary and struck rulings under live names.** `SS:53/135` still say "the **PSQ
frontiers**", which `ADR:175` rejects outright; `SS:119` still debates the **retired**
`st_data_ready_vec` disjunct (`LRQ:25/126`, `Parent:146` retire it for both classes) and omits R1's
"pre-own-reserve" qualifier, so read literally an `aq` load waits on its own SQ half — reopening the
H2 drain cycle R1 exists to close; `RAR:17` retains a rationale §3.5 struck (M15) and `Block:204`
repeats it; `Block:204` also asserts "occupancy ≤ `LRQSize` **by construction**", which G-4 falsifies
(registrations now outlive the LRQ entry; only the FreeList/Nack path bounds them; `ADR:110` carries
the same stale parenthetical); `RAW:19` labels addr-ready "stricter-or-equal" where `PSQ:200`/`PSQ:254`
correctly call it the **weaker** hold (it releases earlier) — the wrong-direction label invites
keeping the superseded key; `LRQ:137`'s candidate formula omits the `stale` exclusion that `:151/153`
depend on, and invents a second selection class with no place in §3.3's priority or §1.3's rate.

**Parameters `Block §2` should own and does not** (its own "single source of every constant" claim):
no capacity row for the pre-computed **age matrix** (`VSQSize²`, capacity-bearing under I2's "no bare
numeric capacity"); **no depth parameter for the UnalignQueue** at all (`SU:101` declares `uq` state
with no size and no gap flag); `RarIdxW`/`RawIdxW` used by `RAR:32`/`RAW:34` with no §2 row while
`RAW:180`/`RAR:166` declare "Open Items: None"; `tlb_hint_id` with no width row; and
`Block:518`'s measurement still blames "six files" when only `VSQ:30`/`PSQ:33` restate a local form,
both prefixed "per Block §2". Meanwhile `StoreSetCL:24` carries bare `SSITEntries=1024` /
`LFSTEntries=64` / `StoreSetClearThreshold` / `strictResetPeriod` (self-flagled `[g-22]`, id
collided — see §5, "ID and register hygiene").

**Publication-table holes.** `Block:520`'s own sweep (e) requires every published row to name a
consumer *and* every consumer to resolve to a row; `mb_free_count` (`Parent:144`) and `rob_head`
(`Parent:141`) name consumers with **no inbound producing edge** (absent from the §1.2a mesh, from
W1–W19, and from §2's state table — `rob_head`'s "nonSpecInstReady analog — no new mechanism" names
no latch), and `VSQ-free` (`Parent:102`, tested at `:211`) likewise has no row while
`free_credits`/NSQ-slot/`mb_free_count` each do. `Parent:143` additionally **conflates two
aggregations**: it sources the walk-drain epoch from "the same aggregation that feeds
`tlbi_sync_comp`", but W16/`Block:486` define `tlbi_sync_comp` as *zero stale entries* — choosing
that source makes the epoch advance on TLBI-clear rather than walk-drain.

**Vacuous gates and never-fires, remaining.** `Block:446` renders R4's free condition without
`VSQ:103`'s guard that FREE can only follow RETIRE, so a **zero-cflow** entry (placeholder,
addressless op, `Block:441`) is vacuously free-eligible at dispatch and `state_dealloc_ptr` can pass
the retire pointer — voiding R4's anti-aliasing guarantee. `PSQ:122`'s "no third case" presumes every
STA'd uop allocates ≥1 cflow, leaving `psLsElem = 0` (fully masked store uop) unnamed against
`PSQ:16`. `Parent:140` asserts `visibility`/`retire_ready` "must not be deduplicated" while
distinguishing them only by the drain term PT-H5 shows is missing. `LRQ:88` marks stale on "already
carries a translation (its `resolved_addr` **VA** is valid)" — the VA *is* valid at birth, so it
marks never-translated entries, contradicting `:99`'s F-22 note and `ADR:103`.

**ID and register hygiene.** `[g-22]` is double-booked (RAW fire exactly-once `PSQ:294` vs StoreSet
sizes `SS:185`); `[g-21]` carries three meanings; `g-dealloc-source` is closed and open at once
(PT-H5); `[g-19c]`, `[g-19-carry]`, `[g-5-adjacent]` are cited by specs and appear in **no**
register; the register's `g-V11…V15` appear in **no** spec, so its "37 unique g-IDs / 40 open items"
headline is wrong in both directions (true count ≈ 42, and my own token sweep counts 57 raw forms);
`g-8` was promised by a `g-1…g-15` enumeration, never created, with no tombstone row; and `S1a` is
the mirror case — `Block:126`/`:521` say it is "**not yet** in the consolidated register" and score
sweep (f) FAIL, but the register lists it. `G-NN` (rulings) and `g-NN` (gaps) share one numeric
namespace, so case-insensitive tooling conflates them (`G-10` 22 hits vs `g-10` 5, unrelated
subjects).

**Stale cross-file claims — the wave's signature defect, still recurring.** `PSQ:296` and `VSQ:238`
both assert "the parent's publication table … still lists the **three** old frontiers and names no
`retire_ready` row, and its `st_addr_ready` row does not carry the barrier clause" — **both false at
HEAD** (`Parent:140`, `:137`); `VSQ:40/234` claim the parent's W-table has no `set_executed` row —
it is W19 (`Parent:72`); `Parent:143` keeps `[g-P4]` "carrier unruled" inside the row where **G-7
ruled it**; `Parent:72` flags a VSQ attribution that no longer exists; `Block:188` flags VectorLSQ
§8 #6 as "ruling pending" though `VLSQ:205` reads CLOSED; `VLSQ:206` flags `accept_vec_uop` as
existing "only in this file" though it is live at `Block:182/188` and `MB:35` (and a *third*
spelling of that edge, `insert_load`/`insert_store`, is unacknowledged); `VLQ:34/35/192` and
`LoadUnit:76` claim two cross-family edits are still pending when `MB:93` and `Block:437` carry
them; `TB:74/100/104` still present `[g-5]` as an open width question after `Block:146`/`Block:592`
closed it, and `Parent:76` advertises the same open flag in its own port list three rows from
`Parent:231`'s "[g-5 — **CLOSED**]".

**Testbench / test-plan / geometry obligations.** `MB:151` and `VLSQ:163` require VLEN-tier sweeps
while `Block:136/192` fix VLEN = 128 and defer the tiers (`[g-4]`) and the TB has no config injector;
at VLEN=512 `bankaddr = log2(64/64) = **0**` bits, so the per-byte key vanishes and max bank
multiplicity ≡ 1 — i.e. **bank-conflict splits become impossible** — a degenerate tier no file
addresses. `TB:63`'s negative-case list omits the two raises the specs newly require
(`SEGMENT ∧ nf = 0`; store-side `UNIT_STRIDE_WHOLE`). `TB:56` hands the stub an `entry_id` **inside**
the `VecLSQUop` payload although it is that call's **return** (`VLSQ:46`), and asserts a `seqnum`
carrier `MB:45` does not route (`[g-V8]`). `MB:47`/`VLSQ:32` point at `ElemDataW` as the widened
beat's home — `Block:146` says "**The cflow beat is NOT this width**". The element-distinguishing
**D-Cache response routing** is unflagged anywhere: responses match on `(idx, is_frag1)`
(`Block:245/249/250`, `PSQ:60/161`, `LoadUnit:71`) where `idx` is the **uop** id
(`ReqTagW`, `Block:125`), while G-2 makes the request/response one-per-**cflow** — so N cflows of
one uop are unattributable in flight, and no spec or `[g-*]` mentions it.

---

## 6. The record layer: the ADR, the glossary, the plans, the status board

**PT-R1 — `ADR 0043:3` mis-describes itself (and is the set's load-bearing claim).** It asserts
"**All spec edits APPLIED** (`edcbfe4d96` → `343ccf84b6` → the 2026-10-06 text pass); the LSQv2 spec
set is **consistent end-to-end** per the closure-review fix wave", while §14's own note (`:137`) says
"the 'spec set closed' claim is **DOWNGRADED**", `:148` registers `[g-20]` as "pending
ratification", `PSQ:183` declares `[g-22]` "no implementation may rely on either", `Block §7`
self-reports three FAIL sweeps, and this audit adds 26 H findings. The R1–R4-omission half of
prior row M **is** fixed (line 3 now enumerates §12/§13/§14); the "consistent end-to-end" half is
not.

**PT-R2 — three ADR-body amendments G-5/G-6/G-11 ordered, none made.** `§4:41` (three-site list),
`§13:128` ("stored VA" replay wording — `§14:144` explicitly says "Reword ADR §13 R5"), `§2:29` and
`§11:108` ("loop-end" free). In each case the specs implemented the *narrowed* form, so the specs
are right and the authority is wrong — the worst configuration for a rule-of-authority workflow:
`Block:594` explicitly defers to "ADR §4 … in their own passes", which never happened.

**PT-R3 — ADR 0043 §14 is not reflected in the ADRs it overrides.** The D-Cache data-width change
(`:140`) is absent from **ADR 0019**, which owns the load/store D-Cache ports, is cited by **zero**
specs, and still reads "`store_pa_req` … **one store in flight at a time** (TSO-serialized)" —
contradicted by §2a's K concurrent beats. **ADR 0022** (whose tag scheme §11/`Block:272` extend with
an epoch) has no `## Status:` heading, 0 epoch mentions, no forward pointer, and records no
`is_frag1` disposition. 0041/0042/0003 are clean (verified).

**PT-R4 — the plan that owns the frozen-port list still forbids the port the specs require.**
`plans/2026-10-02-plan-set-lsq-v2.md:50` "Approved extensions (each needs an ADR) … **E1–E4** …
**Nothing else may move**", with **zero** ADR-0043 markers across ~30 live per-flow / `reqNum` /
`LRQ==VLQ` statements in that file, and the refinement plan puts plan-set-1 **first** in the
authority order (`refinement:6`) — so a compliant reader must **reject E5**, the very extension
`Block:250` ships and every cflow drain needs. Same file, same class: `Block:13` and `Parent:25`
still census "E1–E4", E5 has no numbered §3.x home (it is a clause inside a table titled E3), and
the `LoadToDCacheReq` widening has no parent-side annotation at all.

**PT-R5 — `CONTEXT.md`, the term authority, carries six superseded rules as live text.** `:611-612`
"**Intra-uop match guard (uniform, three sites)** … RAW registration eligibility" (G-5 struck it;
`:789` records the strike eleven lines below); `:664` "matches the intra-uop guard's uop-granular
**registration eligibility**"; `:624` "A VLD-side NSQ is **anticipated symmetrically**" (withdrawn
at `:635`, `ADR:49`); `:628` "A cflow's RAW query fires at **PSQ promotion** … **not at STA
compute**" (contradicts §13 R5's two fire sites and G-1's third — implementing it re-opens the
ROB-head stall); `:600` ORB as "A **FIFO** staging buffer"; `:684/:728` "**the three** VSQ-id
frontiers" and `tlb_walk_done` as an "epoch/event **pulse**" (G-3 makes four, G-7 splits and makes it
a LEVEL); `:716` "freed **at loop end**"; `:592/596/597` **`numLsElem`** live against `:668`'s own
`_Avoid_`; `:763` "`FlowIssueRate` … **retired** with the flow loops" vs `Block §2.3:185` keeping it
as the cflow-generation pacer `[g-1]`; `:3` "Updated **2026-07-09**" above 2026-10-06 records.
Missing records for terms the specs make load-bearing: **`reader guard`** (grep `reader` = 0),
`visibility_frontier` as its own entry, `uop_id`/`uop_idx`, `field_idx`/`chunk_idx`, `bank_map`,
`MaxFlowNum` — so `ADR:6`'s "the 30+ term records" overstates the post-2026-10-04 vocabulary. No
`fixlog_2026-10-06-*` claims a CONTEXT edit at all (`textpass-P:43` explicitly puts "the ADR/CONTEXT
mentions" out of family), so `status.md:583`'s "CONTEXT rows corrected" is false.

**PT-R6 — the closure claim is still standing where it matters.** `response…:87` §6.3 ordered
"downgrade the 'closed' claim in `status.md` **and the `343ccf84b6` message`". `status.md:583/:589`
comply ("MY RECORD WAS OVERSTATED", "the 'closed' claim stays hedged") — but `status.md:598` still
prints, un-annotated: "**The LSQv2 spec set is now closed** … COMMITTED as `343ccf84b6` … **PUSHED**
to `origin/pycpu`", and `ADR:3` reinstates the conclusion in the present tense. The message is
pushed and has no in-record pointer.

**PT-R7 — plan-side items unapplied / mis-stated.** `refinement:3` "**Status: COMPLETE**" against
its own Gates 4/5/6 (the Gate-4 I2 grep re-audit fails at `StoreSetCL:24`; `Block` has 0 occurrences
of the four StoreSet names); PLN-06's **DTLBProbeCL E2+epoch+`atom_w` addendum** was never written
although `Block:538` says it was "kept + amended" and `Block:415` assigns it four obligations —
X-9's stated precondition is therefore unmet; Q-7's `Block §3` annex still lists
`create_load(…)` variants with **no field lists** (`Block:246`); `…-spec-set.md:8` says "PLANNED (S3)
— **no deferred items**" while its own `:13/:445` say "Authoring **not started** (Q9 = HOLD)" for 15
authored specs and `:443` keeps Q7 OPEN. And the §8 closure tallies (`reviews/closure/plans.md:145`
"10 of 12", `:258` "11 of 12") contradict each other and the facts (12/12 landed).

**PT-R8 — deliverables named by the specs and absent from the repo** (verified via WSL):
`docs/block_testplan/` = 4 files, **none** `LSQv2_*` (`Block:371` requires
`LSQv2_<Block>_Test_Plan.md` per block; the path and convention are right, so row N is still true and
its cite is stale — the requirement lives in §4's prose, not §7); `pymtl3/o3-block-tests/` has **no**
`LSQv2_*` directory (only v1 `LSQParent`, `LQCore`, `SQStore`), so I8 is unmet for all 15;
`test_uop_record_free.py` — **G-11's named deliverable** — does not exist, though `VLSQ §6` cites it
by name.

---

## 7. Consolidated still-open register (the next grill agenda)

| id / new | subject | where recorded | ruling exists? |
|---|---|---|---|
| `g-20` | `credit_return` conserving arithmetic — **unratified and uncomputable** (PT-H7) | `ADR:148`, `VSQ:47/78`, `PSQ:191` | amendment only, pending |
| `g-22`(A) | RAW fire exactly-once across STA→evict→re-promote | `PSQ:183/294` | **no** — two candidate rules, neither adopted |
| `g-22`(B) | StoreSet's four predictor sizes have no Block §2 home — **id collision** | `SS:24/175/185` | no |
| `g-dealloc-source` | drained fact has no parent W-row for the VSQ FREE step | `VSQ:235/236` vs `Parent:140/169` | **closed and open simultaneously** |
| `g-19`/`b`/`c` | residency notice at `write_addr`; mixed hit/Nack per-slot; faulting-NC disposition | `SU:81/120/134/275`, `PSQ:208` | `g-19c` **unregistered** |
| `g-21` | frontier monotonicity asserted, never proven (also double-booked — see §5) | `Parent:234`, `PSQ:296`, `VSQ:238` | no |
| `g-10` | `barrier_processed` producer — parent already wired it unruled (PT-H8) | `Block:478`, `VSQ:39/150/231`, `Parent:127/228` | no |
| `g-12` | cross-line high-side RAW/forward visibility (PT-H19) | `PSQ:288`, `SU:270` | no |
| `g-13` | R2/R3 trap-fire owner + `elem` producer | `Parent`, `VSQ:232` | no |
| `g-1` | `FlowIssueRate` fate — **ADR-silent but CONTEXT says retired** | `Block:185`, `VLSQ:22`, `CONTEXT:763` | no + contradiction |
| `g-2`/`g-3` | `ORBSize`/`NSQSize` have **no value**, yet I1's admission gate consumes `NSQ-slot-free` | `Block:155/157/62` | no |
| `g-4` | VLEN 256/512 tier numbers (incl. `bankaddr = 0` degeneracy) | `Block §2.4` | no |
| `g-9` | vector-LFST CSR name/address/default **and write-sampling edge** | `Block:186`, `SS:20/44/144` | existence only |
| `g-L11`…`g-L15` | `st_data_ready_vec` wake replacement; LRQ field set; `rar_reg` back-ref vs delete; `retranslate` transport; `mb_index`/`entry_id` carrier | `LRQ:229+`, `LoadUnit:59/293` | no |
| `g-V3`/`V4`/`V6`–`V10` | `VecUopEntries` value; promotion-time RAW port owner; whole-chunk×ff; frozen `seqnum` producer; wrong-value resume | `VLSQ`, `MB`, `PSQ`, `SU` | no (`g-V11…V15` are **phantom**) |
| `g-P1`/`P3`/`P4` | ORB linked-list primitive home; age-matrix state home; epoch-level carrier ratification | `LQS:40/§8`, `RAR`, `Parent:143/230` | P4 ruled but still flagged |
| `S1a` | `MaxThreads` ownership — Block says unregistered, register lists it | `Block:126/521` vs register | no |
| `[M11]` | StoreSet `storeList` vs VSQ-id reuse (PT-H21) | `SS:175/186` | no |
| new | **`reader_guard` producer + nine-site notification contract** (PT-H4) | nowhere | **no — unregistered** |
| new | **vector-uop shape carrier into STA/LDU** (PT-H6) | nowhere (`[g-V5]` is closed) | **no — unregistered** |
| new | **load-side `lq_idx_of` / `entry_id` producer** (PT-H10, PT-H12) | `[g-L15]` covers only the carrier | **no — under-scoped** |
| new | **pending table housing, writer, squash clear** (PT-H9) | nowhere | **no — unregistered** |
| new | **`translate_result` input row + bound + routing** (PT-H11) | nowhere | **no — unregistered** |
| new | **LRQ `tlbi_inv` input + stale export** (PT-H13/H14) | `[g-L12]` partially | **no — under-scoped** |
| new | **D-Cache response `idx` is uop-level, cflows are unattributable** | nowhere | **no — unregistered** |
| new | **`early_fired` write edge; kill-path `fu_real_complete`** (PT-H13) | nowhere | **no — unregistered** |
| new | **zero-participation load completion; `psLsElem = 0`; `CAUSE_NONE`** (PT-H24, §5) | nowhere | **no — unregistered** |
| new | **`LMUL × (nf+1) ≤ 8` legality constraint** (PT-H23) | nowhere | **no — unregistered** |
| process | "re-review with the unit = the W-row" | `response…:87` §6.4 | **this document** — first execution |

---

## 8. Claims I refuted or re-ranked (so the record stays honest)

1. **"`barrier_processed` has no producer"** (store panel, H) — **re-ranked**: `Parent:127` names one
   (`nonSpecInstReady → set_barrier_processed`), so this is a *four-file disagreement plus an
   unruled FENCE branch*, not a bare void. Still H-adjacent; kept as PT-H8 with the correct framing.
2. **"`uop_id` is defined two incompatible ways in Block §0"** (row E) — **fixed at HEAD**; only a
   tail sentence at `:41` re-imports the ambiguity. Demoted to §5.
3. **"`allValid` is defined nowhere"** (row F) — **fixed** at `Block:42`; what remains is the
   citation gap and the unproduced `canWB ⇒ allValid` claim. Demoted to §5.
4. **"`PSQ:195` visibility without the check conjunct" and "`PSQ:193` without the barrier clause"
   (rows B/H)** — both **fixed**; `Block §0` is the surviving site (PT-H20).
5. **"no `generation_alloc` W-row" (row G)** — **fixed** (W6a); the residue is stale child cites.
6. **"LoadUnit has 0 `uop_idx`" (row D)** — **fixed**; the surviving load-side gap is `entry_id` /
   `lq_idx`, a different field (PT-H10).
7. **"CONTEXT carries the struck row-6b rule" (row L)** — **fixed**; the VLD-NSQ half is **not**
   (PT-R5).
8. **"`retire_ready` deadlocks the ROB head"** (coherence panel, as stated) — **softened**: the
   pointer's declared monotonicity prevents a stall *if* it is latched; the defect is that the
   definition and the advance rule disagree across files. Kept as PT-H5 with that nuance.

## 9. Recommended sequence

1. **Amend the authority first, before another spec edit** (PT-R1…R7): `ADR:3` status line; `§4:41`,
   `§13:128`, `§2:29`/`§11:108`; a one-line E5 + VLEN-width delta recorded in **ADR 0019** and an
   epoch note in **ADR 0022**; `plans/2026-10-02-plan-set-lsq-v2.md` §1.4/§1.5 supersession markers
   (it is first in the authority order — leaving it unmarked makes E5 formally inadmissible);
   the eight `CONTEXT.md` rows + the missing term records; `status.md:598`.
2. **Grill the 9-item mechanism queue** (PT-H4, H5, H6, H7, H8, H9, H10/H12, H21, H23/H24 + the
   `[g-22]`(A) exactly-once question): each is a carrier/producer/ownership ruling, several are
   store-path blocking, and PT-H23/H24 are correctness-of-contract items the last four waves never
   registered.
3. **One interlocking text pass**, executed as **producer-and-consumer pairs** (the §7 sweep is the
   work list): every edit names *both* sides of the seam and every file that restates the fact —
   the wave's diagnosed failure mode was "scoped to the sections the finding named".
4. **Register repair**: single-numbering rule for `g-` vs `G-`; split `g-22`; re-open
   `g-dealloc-source`'s second subject; register the 9 new items; recompute the true count; strike
   the phantom `g-V11…V15`; add the `S1a`/`g-19c` rows; and re-verify the "closed"/"sweep clean"
   language everywhere it appears.
5. **Deliverables**: create the 15 `block_testplan/LSQv2_*_Test_Plan.md` and the
   `o3-block-tests/LSQv2_*` directories I8/`Block:371` already assume, and land
   `test_uop_record_free.py`'s load branch so G-11's obligation is testable.
6. **Re-review, then Batch 1.** Suggested implementation order given the open seams: **LQSupport**
   (one assert fix) → **VLQ** (needs the id bridge) → **RAR/RAW** (unblock with the
   exactly-once + revoke-id + per-uop-key rulings) → **store lane** (unblock with PT-H6/H4/H15).

---

## 10. Panel roster and coverage

| Panel | Files read in full | Verdict |
|---|---|---|
| Store path | PSQ 296L, VSQ 238L, StoreUnit 276L | 4 H · 10 M · 7 L |
| Load path | LRQ 232L, VLQ 192L, LoadUnit 293L | 6 H · 8 M · 6 L |
| RAW/RAR/StoreSet | RAW 180L, RAR 166L, StoreSetCL 186L | 5 H · 18 M · 7 L |
| Vector + support | VectorLSQ 208L, MergeBuffer 191L, LQSupport 153L, TB 106L | 2 H · 12 M · 5 L |
| Composition (Block + Parent) ×2 | Block 617L, LSQParentCL 234L, each read twice independently | 4 H · 15 M · 5 L / 1 H · 8 M · 5 L |
| Record layer ×2 | 3 plan-sets, CONTEXT 797L, ADRs 0003/0019/0022/0041/0042, fixlogs, status | 6 H · 13 M · 3 L / 4 H · 12 M |
| Cross-spec coherence matrix | 14 shared facts across all 15 files | 21 DISAGREE rows (5 H · 15 M · 1 L) |
| W-row / publication seam sweep | 21 W-rows + 5 unrowed edges + 10 publication rows + 13 G-verbs | 34 defective seams (12 H · 21 M · 5 L) |
| Self-containment & mechanics | all 15 specs + plans + CONTEXT + `docs/reviews/` | 21 blocking sites · 18 open-id problems · 15 broken-ref classes · 11 intra-file contradictions |
| **Orchestrator re-verification** | 27 headline claims re-read from raw files | 26 H published · 8 panel claims refuted/re-ranked · 15 prior-wave closures confirmed |
