# LSQv2 Spec Set — Independent Comprehensive Review (2026-11-01)

**Scope reviewed (primary sources only):** `docs/block_spec_cl/LSQv2_Block_Spec.md` (901 ln / 427 KB),
the 13 `LSQv2_*_SubBlock_Spec.md` files, `LSQv2_TestbenchInjection_Spec.md`,
`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` (408 ln, incl. its
2026-11-01 amendment notes), `adr/0044-adopt-lsqv2-31-dcache-request-census.md`, the `adr/` directory
listing, and the on-disk test/implementation trees.

**Independence statement.** This review was written without reading any other reviewer's report on
LSQv2. No file under `docs/reviews/` was opened as a source. Every finding below is derived from the
spec text, the ADR text, or the filesystem. Where a finding is a *question* rather than a proven
defect, it is labelled as such.

---

## 1. Executive summary

**Verdict: the mechanism design is sound and unusually well-reasoned in its core; the spec *set* is
not internally consistent, and it is not self-contained by its own definition.** Three things drive
that conclusion.

1. **The governing authority for the largest change in the set does not exist.** "ADR 0044" is cited
   **511 times** across all 15 files — including ~90 citations into specific sections of it
   (`ADR 0044 §3.4`, `§4.4`, `Decisions 1–2`, `Q1`–`Q19`) — as the ruling that deletes the ORB,
   rewrites the NSQ as all-store, adds the replay search, adds two credit mutators, and introduces the
   reservation/commit pointers. **There is no such ADR on disk.** The real `0044-*.md` is
   *"Adopt the LSQv2 §3.1 D-Cache Request Census"*, an unrelated subject grilled on 2026-10-31. The
   rulings themselves were folded into **ADR 0043** (commit `87201413e8`, titled "land ADR 0044",
   modifies `0043-*.md` only). So "ADR 0044" is simultaneously (a) a dead link, (b) an id that
   resolves to a different document, and (c) a set of rulings that live unnumbered inside ADR 0043.

2. **The ADR 0044 landing was not propagated upward, and the places it wasn't propagated to are
   correctness-load-bearing.** The most serious instance: `sta_done`'s **replay-free clear** is
   specified in PSQ §4/§3.9 and is the *entire* basis on which a replay-limbo store holds the
   `visibility` frontier, but it is **absent from the `sta_done` field row in PSQ §2**, whose writer
   enumeration (`drain pop, M3's placeholder retire-edge, or cancel`) predates the replay path. An
   implementer coding §2's row gets exactly ADR §20 M1's failure mode for replayed stores. Six further
   Block-level statements still assert the pre-ADR-0044 design (§4, H2, H4, H5, H6 below).

3. **The deletion of the ORB removed the set's only published deadlock-freedom proof for the store
   drain, and the replacement proof is explicitly owed and unwritten.** PSQ §3.6 states this in terms:
   *"**The liveness obligation is NOT discharged** … the replacement proof — with victim order,
   eligibility, and a monotone measure — is owed and undischarged."* The Block spec repeats the
   admission (§0 ORB row: *"out of scope here; no replacement proof is asserted in this file"*). So the
   answer to "is the architecture sound?" is: **the mechanism is plausible, but its liveness is
   currently an assertion, not a result** — and the one document that would have carried the proof is
   the missing ADR.

Against that, the set is genuinely strong where it is not mid-migration. The RAW release-vs-detection
race is closed with a committed-frontier read discipline and named as "the correctness keystone"; the
`sq_snap` pre-own-reserve rule *proves* the AMO forward window empty rather than asserting it; the
P0 same-pass CAM bypass closes a real silent-corruption window; the three ordering predicates are
defined once, in sign-of-subtraction form, with a wrong alternative explicitly struck; `§8` open-item
registers are almost entirely closed with named resolvers. These are not accidents — they are the
product of the review process the set has been through, and they should be preserved in any rewrite.

---

## 2. Quantitative profile

Measured over the 15 `LSQv2*` files.

| Measure | Value | Comment |
|---|---|---|
| Lines of spec | 6,607 (LSQv2 subset: 4,969) | Block spec alone is 901 ln / 427 KB — ~475 B/ln, many lines >4 KB |
| Struck spans (`~~`) | **749** | ~15% of the set's prose is superseded-in-place text |
| `ADR 0044` citations | **511** | into a document that does not exist |
| `ADR §20` citations | ~1,300 | ADR 0043 §20 alone carries 82 bullets |
| Distinct `test_*.py` named | **241** | **1 exists on disk** (`test_w0_frozen_ports.py`) |
| `pymtl3/o3/lsq_v2/` | **empty (0 files)** | no implementation yet |
| Block §7's own census | claims 272 rows (222 + 50) | re-measure: **292** (242 sub-block §6 rows + 50 Block bullets) — the attestation is stale |
| Dead markdown links | 2 | both `…/adr/0044-lsqv2-orb-elimination-by-nsq-replay.md`, in Block §9-line-9 and Parent |
| §8 open-item bullets | 108, of which 104 closed/tombstoned | strong: the flag register is honestly maintained |

The `272` vs `292` gap matters beyond tidiness: the set's acceptance gates (`Gate 1`–`Gate 4`) are
*counts* reported in prose, and at least two of the counts no longer reproduce. The spec itself
anticipates this failure mode (§20 G-24: *"the acceptance is the absence of failures, never a literal
count — that number was stale the moment the next ruling landed"*), and then violates it in §7.

---

## 3. High-severity findings

### H1 — "ADR 0044" is a phantom authority, and the id collides with a real, unrelated ADR

**Evidence.**
- `LSQv2_Block_Spec.md:9` links `../superpowers/o3_execute/adr/0044-lsqv2-orb-elimination-by-nsq-replay.md`
  and labels it *"PROPOSED — ORB elimination by NSQ replay; overturns ADR §20 G-25, deletes the ORB
  array … landed 2026-11-01"*. Same link in `LSQv2_LSQParentCL_SubBlock_Spec.md`. Neither resolves.
- `ls docs/superpowers/o3_execute/adr/` has `0044-adopt-lsqv2-31-dcache-request-census.md` —
  *"Status: Accepted (grilled 2026-10-31)"*, subject: the D-Cache port census in `lsq_dcache_ifc.py`.
- `grep -rl "orb-elimination" docs/superpowers/` → nothing.
- `git show --stat 87201413e8` ("LSQv2: land ADR 0044 ORB elimination by NSQ replay + STD park
  rulings") touches **`0043-*.md`** only.
- Citations *into* the missing document: `ADR 0044 §3.4` ×5, `ADR 0044 §4.4` ×2,
  `ADR 0044 Decisions 1–2` ×1, `ADR 0044 §8` ×1, and `ADR 0044 Q1`–`Q19` ×79.

**Why it is severe.**
(a) **Self-containment is broken at the top of the authority chain.** The Block spec claims
*"Self-contained: every rule needed to implement this block is stated here or in one of the 14
sub-block / injection specs it maps"* (`:13`) and simultaneously makes ADR 0044 normative for ~50
mechanism edits.
(b) **The set's own acceptance gate is failed and reported as passed.** Block §7 sweep **(g)**:
*"every relative `*.md` link in this file resolves to an existing file… Pass = zero dead links."*
(c) **"PROPOSED" + "landed" is a status contradiction** under the project's own rule (`IMPORTANT.md`:
*"Deferred — not yet applied, do NOT assume it's in the code"*). The spec treats it as binding.
(d) **ADR 0043 is now internally stale.** Its `## Status:` line still reads *"the LSQv2 ruling record,
**9 sections**: §1–§11 … (§20)"* and *"§1–§20 are applied; all four gates PASS"*, and still titles §5
"**ORB**: smart PSQ extension, full bidirectional swap, visibility frontier" and §6 "**NSQ**:
vector-only non-scheduling queue". §5's body is correctly marked superseded, §6's is partially
rewritten — but a reader who checks the ADR's *inventory* to decide what is live will be wrong.
ADR 0043 is declared *"the authority for every vector/cflow mechanism in this spec"*.

**Recommend.** Write the ADR as a real numbered document (0045 if 0044 must stay taken), or renumber
the D-Cache census ADR; then repoint all 511 citations and re-run sweep (g). Until then, freeze the
ADR 0044 mechanisms rather than landing more of them.

---

### H2 — Store-path liveness: the proof was deleted, the replacement is unwritten, and there is a concrete case with no advance driver

The pre-ADR-0044 argument was explicit and closed: the ORB had no D-Cache interface;
promote-oldest/evict-youngest kept the per-owner oldest in-flight cflow PSQ-resident; therefore the
drain frontier was monotone. It is now struck at every site. What replaced it is:
(a) the PSQ-full search (PSQ §3.1), (b) self-replay with whole-run fit (PSQ §3.1, last paragraph),
(c) `psq_resv_ptr` gating IQ scheduling, (d) `psq_cmt_ptr` gating ROB commit, and (e) *"the head case
dissolves by waiting"*.

Three of these interact badly with one unstated premise — **the only advance driver for
`psq_resv_ptr` is a drain pop**:

> PSQ §3.0: *"**Advance** is drain-pop / credit-driven: the reservation pointer advances exactly when
> drain pops free credits"* … Parent §3.6 rule 2: *"the reservation pointer `psq_resv_ptr` advances
> exactly when drain pops free credits"* … PSQ §3.0 (over-reserve counter): *"**Recovery is drain-pop
> only** … replay-free and cancel-free do **not** credit the counter"*.

> Parent §3.1 #2: *"Any VSQ entry younger than the reservation pointer `psq_resv_ptr` **may not
> schedule in the IQ**"*.

A drain pop requires `canWB`, and `canWB`'s only setter is the ROB-head retire walk. So consider:

**Scenario (question, not proven bug — the set offers no proof either way).** The PSQ fills entirely
with entries belonging to **un-retired** store uops (speculative STA ahead of a stalled head, e.g. a
long-latency load or an unprocessed barrier at the ROB head). A new store W arrives at STA, finds the
free list empty, and triggers the search. The window is `(W, psq_resv_ptr]`; victim eligibility
requires *"the retire mark must be clear"*, so un-retired occupants are in principle victims. Now take
the arm where the search is **empty** — W sits at or beyond `psq_resv_ptr`, so the window is empty.
Per PSQ §3.1, W self-replays: its partial run is replay-freed, `psq_resv_ptr` **retreats to pre-W**,
and `eorn` is debited. W may now schedule only when the pointer re-advances, which requires a drain
pop, which requires a `canWB` entry with resident cflows to pop. If none exists — every PSQ entry was
just made non-resident by replay-frees, and nothing older has retired — **there is no drain pop, the
pointer does not advance, W does not re-issue, no entry becomes resident, `psq_cmt_ptr` does not
advance, commit is gated, and nothing retires.**

This is not a re-derivation of the old circular escape (that escape was about *promotion* at zero
credits and was broken by `evict-youngest` never taking the head; that argument is gone). The new
cycle has no analogous "each step advances the measure by ≥ 1" argument anywhere in the set. Note also
that `eorn`'s recovery being drain-pop-only means the *admission threshold* also cannot relax.

**The set admits this.** PSQ §3.6: *"the liveness obligation transfers undischarged per ADR 0044 §3.4"*
(citing the missing document). Block §0 ORB row: *"The liveness obligation the exchange carried
transfers to the replay/search machinery undischarged … no replacement proof is asserted in this
file."* Block I18: *"The replacement liveness proof is owed in the PSQ spec and is not asserted here."*
Block §6.4a step 4: *"ADR 0044: … The commit gate … and the waiting dissolution (Q15) keep the
amended retire gate satisfiable while replay is in flight"* — an assertion of satisfaction with no
argument.

**Recommend.** Make the liveness proof a named, blocking gate for the ADR 0044 landing, on the pattern
of `test_frontier_monotone.py` (g-21): state a measure (suggested: `resident_count + pops_since_wait`),
state the victim order and its eligibility invariant, and show the self-replay arm cannot be
repeatedly chosen without a pop. Also settle the `psq_resv_ptr` advance rule, which is currently
written two ways — *"drain-pop / credit-driven"* (PSQ §3.0, Parent §3.6 rule 2) versus *"drain-pop
only"* (`eorn`) — because if credit release (STA release / replay-free) also advances the pointer, the
scenario above may already be closed and the spec simply does not say so.

---

### H3 — `sta_done`'s replay-free clear is missing from its declared writer row (the M1 hole reopens for replayed stores)

`sta_done` is the single bit that makes a zero-cflow store **hold** rather than pass `visibility` /
`retire_ready` (ADR §20 M1). Its declared transitions are given in PSQ §2 (`:95`):

> *"**SET by this structure at the `write_addr` edge** … **CLEARED at the ADMISSION edge** … so a
> recycled VSQ id is born `sta_done = 0` regardless of which free path its previous occupant took
> (**drain pop, M3's placeholder retire-edge, or cancel**)"* — plus the §3.7 cancel clear.

Three free paths are enumerated. ADR 0044 added a **fourth**: replay-free. The clear on that path *is*
specified — but only in PSQ §4's timing table (`:301`): *"replay-free resets the allocation facts:
`sta_done`, the link head, the arrival count, the latched run count, and the check-complete state are
cleared"*, and again in §3.9's delete-record prose.

The consequence of coding only §2's row is precisely the failure M1 exists to prevent, in the replay
case. After a replay-free with a *naive* §2 implementation, the entry has `sta_done = 1` (set at its
first `write_addr`, never cleared), `psLsElem_latched = 0` (cleared read-then-cleared by mutator 5),
and — depending on whether `addr_arrived_cnt` is cleared — either `addr_arrived_cnt == psLsElem_latched`
fails and saves it, or both read 0 and
`cflow-resident = sta_done ∧ (arrived == latched) ∧ (every cflow resident)` evaluates over an **empty
link list**, i.e. **TRUE**, so `visibility` **passes** a store that is in replay limbo, the younger
load's RAW registration releases, and the store's re-STA re-fire has nothing left to nuke. Block §0 I18
and PSQ §3.8 both lean on the opposite outcome: *"the replay-limbo store (replay-freed, awaiting
re-STA — held by the **cleared `sta_done` bit** plus the M1 conjuncts)"*.

**Note the aggravating factor:** `addr_arrived_cnt` is *also* cleared at replay (§4's list), and §2's
`addr_arrived_cnt` row (`:91`) likewise enumerates only the admission-edge clear. So the load-bearing
replay reset is documented in the timing table and nowhere in the state-declaration section — the one
section the clear-at-admission doctrine (I20) designates as the canonical place a field's setters and
clerics are named, and whose check is *"no per-occupancy field has a setter with no admission-edge
clear"*. I20's check would pass while the field is under-declared.

**Recommend.** Move the replay-free clear into PSQ §2's rows for `sta_done`, `addr_arrived_cnt`,
`psLsElem_latched`, `link_head`, and the check-complete state; extend the §2 free-path enumeration to
four paths; and extend I20's check from "has an admission-edge clear" to "has a clear for every
transition into re-allocatable state".

---

### H4 — The NSQ is simultaneously "vector-only" and "all-store" in the same spec set

ADR 0044 converted the NSQ. The parent is conformed; the Block spec is not.

| Site | Text | Consistent with |
|---|---|---|
| Parent §2 `state_nsq` | *"ALL-STORE — scalar stores enter with vector stores (ADR 0044 strikes the vector-only rule; the scalar-IQ stall it replaced is dead)"* | ADR 0044 |
| Parent §3.1 #1 | *"a `free_credits` reading below `nsLsElem` parks the store in the NSQ (ADR 0044 — scalar stores enter the all-store FIFO; the former scalar-IQ stall is struck)"* | ADR 0044 |
| Parent §3.6 rule 1 | *"**All-store.** ~~Vector-only~~ STRUCK (ADR 0044)"* | ADR 0044 |
| **Block §0 I1** | *"**this conjunction is the VECTOR-STORE admission** (**the NSQ is vector-only**; scalar-store admission is Parent §3.1 #2's scalar item — a scalar store takes `nsLsElem = 2` at the admission edge and a `free_credits` reading below `nsLsElem` **stalls the scalar IQ path**)"* | **pre-ADR-0044** |
| **Block §6.4a step 1** | *"on credit shortfall the uop's STA/STD halves park in the NSQ **(vector-only)**"* | **pre-ADR-0044** |
| **Block §7, ADR-0043 mechanism census** | *"NSQ park/promotion (VSQ order, **vector-only**)"* | **pre-ADR-0044** |
| **Block §0 NSQ row** | *"**Dispatch's vector-store backpressure is exactly the negation of I1's admission conjunction** … so **the two rules can never disagree**"* | asserts agreement between a vector-only rule and an all-store rule |

The last row is the one that will hurt: it explicitly claims the two forms are equivalent ("can never
disagree"), which is the sentence that suppresses the contradiction. Block I1's scalar clause ("stalls
the scalar IQ path") is a *different mechanism* from the parent's ("parks in the NSQ") — different
structure, different occupancy, different backpressure — and Block declares it as an invariant check
(*"TB asserts per-uop entry counts and credit conservation after every dispatch/STA/redirect"*).

**Recommend.** Conform Block §0 I1, §0 NSQ row, §6.4a step 1 and §7. Keep the C-E05 "vector-store
admission" qualifier only if scalar admission genuinely differs; on the parent's text it does not —
scalar stores take `nsLsElem = 2` through the same conjunction.

---

### H5 — Deferred IQ insertion silently invalidates the dispatch-echo contract that the set reports as closed

Block §3.5(d) closes ADR §20 G-5/G-39 with a completion claim:

> *"**Dispatch** computes `(cluster_id, iq_local_id)` after IQ allocation returns the local index
> (ADR 0033's returning `iq_dispatch` … integrated by §20 G-39) and puts the pair on the
> `insert_load`/`insert_store` ports, so this echo writes to an address the same dispatch edge
> received … **ADR §20 G-5 (i) and (ii) are both wired**; the former 'declared here and wired nowhere'
> status is retired."*

Parent §3.6 then states the opposite, in one sentence, in a paragraph labelled PARKED:

> *"**Dispatch atomicity (PARKED neighbor consequence — ADR 0044).** **Deferred IQ insertion means the
> `(cluster_id, iq_local_id)` pair does not exist at dispatch**, so the NSQ holds the dispatch request
> and performs `iq_dispatch` later. … the Dispatch-side statement (deferred insertion against the
> dispatch-atomicity rule) is a PARKED neighbor item for the Dispatch spec and is not edited here."*

`grep -rn "deferred insertion|Deferred IQ|iq_dispatch later" docs/` returns **exactly one hit** — that
paragraph. So: for every store that parks (which under ADR 0044 includes scalar stores, and includes
every self-replaying store), the pair that W1g `iq_dispatch_echo` writes into, and that §3.5(a)/§3.1's
`W1e`/`W2`/`W6a` all read, **does not exist at the time the rest of the set says it is created.** The
Block's §7 test obligation for §20 G-39 — *"end-to-end test: dispatch → insert → echo → IQ entry
addressable … Negative: an insert payload without the pair … fails"* — is now a test that a legal park
defeats.

This is a real design decision, not a wording problem: the NSQ holding the request and inserting later
is the natural way to park an instruction. But it reverses the ADR-0033-returning-`iq_dispatch`
integration, and that reversal is not stated in the Dispatch, IQ or Block contracts, only hinted at in
one parked sentence in the file that owns the NSQ.

**Recommend.** Rule the choice explicitly. Either (a) dispatch inserts the IQ entry as §20 G-39 says
and the NSQ holds only the uop, or (b) insertion is deferred and then W1g must be re-typed to carry a
*placeholder* id, §3.5(a) must state how a parked uop's `cluster_id`/`iq_local_id` are resolved at
re-issue, and Block's "both wired" claim must be qualified.

---

### H6 — Block §6.4's completion-arbitration rule is the one MergeBuffer explicitly superseded

Block §6.4 step 4, normative and unstruck:

> *"**Losing-slot re-arbitration (F4-11(f)):** a MergeBuffer completion-arbitration loser retains
> `complete_pending`, **its `elem_valid` bitmap and its gathered bytes**, and re-arbitrates next cycle
> … **the slot IS the holding state; no pending-fire queue is introduced**."*

MergeBuffer §3.2 #3, the mechanism home:

> *"a completion record … is enqueued into the **pending-completion queue** (§2's
> `state_completion_q` row) in the same pass … **the slot FREES that same cycle** … **Superseded form
> (ADR §20, struck for clean completions by SQ-Q24): the slot itself was the loser's carrier — no
> pending-fire queue** … **the slot is no longer the clean path's holding state**."*

Block mentions `completion_q` / a pending queue **zero** times. The same Block sentence also references
*"its gathered bytes"*, which ADR §20 G-35 deleted from the MergeBuffer two rulings earlier
(*"§20 G-35 struck `data_bytes` and no reference copy exists"*). So the Block flow text is stale by
**two** supersessions, and it is the text a reader of §6 (the end-to-end flows section) is most likely
to take as normative — the MergeBuffer is only reachable from it by the parenthetical
*"(MergeBuffer carries the rule)"*.

**Recommend.** Rewrite Block §6.4 step 4 to the queue form, drop "gathered bytes", and add this class
to the sweep set: Block §6 flows re-checked against each sub-block's §3 for the *most recent* ruling,
not the founding one.

---

### H7 — The `uopNum` formula is not bounded by the decoder contract that is used to declare the table sizes "exact"

Block §2.1 gives

- formula: `uopNum = max(1, LMUL×EEW/SEW, LMUL) × (nf+1)`, widening forms `LMUL×2`
- contract: *"`LMUL × (nf+1) ≤ 8` (widening forms: `LMUL × 2 × (nf+1) ≤ 8`) is **a contract on the
  decoder**, stating what a legal decode may emit"*
- claim: *"`VStdEntries`/`MergeBufferSize` (§2.2/§2.6) are sized off `uopNum_max = 8` as the largest
  legal decode output; because the contract is a *precondition on the producer* … **`VStdEntries = 8`
  covers every instruction decode can legally emit — it is exact for those tables**."*

The contract's left side omits the formula's `EEW/SEW` factor for the **non-widening** case. A segment
load with `SEW=8`, `EEW=16`, `nf=1` (2 fields), `LMUL=4` satisfies `LMUL × (nf+1) = 8 ≤ 8`, and the
formula then gives `max(1, 4·2, 4) × 2 = 16` uops — twice the ceiling the sizing rests on, and beyond
the 3-bit field the same row uses to justify the ceiling. The row's own reject-not-clamp rule then makes
this an **illegal instruction**, which contradicts the contract that just declared it legal.

This is provable from the text alone, independent of RVV subtleties: either the contract needs the
`EEW/SEW` factor, or the formula must not carry it outside widening forms. As written, one of the two
is wrong, and the "exact" claim for `VStdEntries` and the `MergeBufferSize ≥ 8` floor rests on the
sufficient one being true.

**Recommend.** Restate the contract to close over the formula's own factor
(`max(1, LMUL×EEW/SEW, LMUL) × (nf+1) ≤ 8`), or scope the formula's `EEW/SEW` term to widening modes and
say so. Then re-derive the `uopNum_max` row and re-check §7's H1/B-2 config-sweep assert, which asserts
"every instruction decode accepts has `uopNum ≤ 8`" — the same claim in test form.

---

### H8 — Block §0's liveness-gate enumeration includes a consequence that both implementing specs deleted

Block §0's `is_before`/`is_not_before`/`is_after` row (declared *"this row is the set's ONLY
definition"*, ~71 uses set-wide) states the gate as:

> *"a reference is never compared unless its target is live: read the target's `allocated`/valid bit
> FIRST, and a stale target RESOLVES the dependency instead of being compared — a `block_ref`
> prediction **fails**, an `ss_dep.sq_idx` wait **releases**, **a registration releases**."*

The third member is the RAW registration-release arm, and RAW **deleted** it:

> RAW §3.2 arm **#4**: *"~~Stale target (ADR §20 G-18 (2)): `entries[i].sq_snap`'s target VSQ entry is
> no longer `allocated` — the registration releases instead of being compared~~ **STRUCK
> (2026-10-26 consolidation: `sq_snap` exempt from the liveness gate)** … `sq_snap` is a frontier bound
> … it has no target entry whose `allocated` bit could be read … **this arm's release is deleted, and
> the registration releases only on arms #1–#3**."*

LRQ §3.2 agrees: *"the gate's home … governs the `C_FF`, `C_MA` and `C_SMF` rows' `block_ref` operands,
but NOT `C_ST`'s `block_ref` where it carries `uop.sq_snap` … and NOT `C_RAW`'s `uop.sq_snap` operand."*

So Block §0 lists as normative behaviour a rule that no live site implements, in the section the set
calls its vocabulary authority. I13/I19's checks propagate the wrong thing: I19's *"a reader of this
enum that stops at the four store-side forms does not enumerate what the authority enumerates"* makes
the enumeration itself load-bearing.

**Recommend.** Strike "a registration releases" from the §0 enumeration (or replace it with the
surviving forms), and add the exemption list (`sq_snap` = frontier bound ⇒ never gated) to §0, since
that is the reason the arm died and §0 is where the predicate law is homed.

---

### H9 — The mandatory minimal configuration is not instantiable, and two structural capacities are unstated

Block §2.4 is declared *"**Minimal parity configuration (mandatory, risk 1b)**"* and *"The parity suite
(§7) runs under **BOTH** configs"*. Its `NSQSize` entry is:

> *"`NSQSize` = **parameter, re-derived (ADR 0044 — the ~~16~~ figure sized the vector-only park)**"*

Block §2.2 likewise lists NSQSize as *"parameter (re-derived)"* in **all three** VLEN tiers and says
*"no number is stated here; **the re-derivation is owed**"*. Parent §3.6 rule 4 says *"**Block §2.2 is
the single source of the value** … **Re-derivation owed at Block §2.2**; until it lands, no depth number
in this file may be cited as the all-store depth"*, and Parent §8 lists it as *"**OPEN as a sizing
derivation**"*.

So the value is owed at Block §2.2, Block §2.2 says it is owed, and the file that must consume it
points back. Three consequences:

1. `MinimalLsqV2Config` is incomplete, so §7's parity suite and every §6 test that says "both configs"
   is unexecutable as written.
2. The **over-reserve depth has no physical correlate any more.** `PSQCredits = PSQSize + ORBSize`
   still stands (Block §0, §2.2, §2.6), but the array that made over-reservation physically meaningful
   is deleted. Admission can therefore pass against credits with **no slot behind them** — which is now
   the *normal* case rather than the ORB's case. The `eorn` cap is what re-closes that gap, and it is
   not in §2 (M1 below).
3. **Self-replay occupancy is unbounded.** ADR 0044 turned the NSQ from a dispatch-shortfall park into
   the destination of STA-time failures (`PSQ §3.1`: *"an empty result replays the parking uop into the
   NSQ"*; *"Issued passes run or die by the squash kill paths"* is not the replay case). With
   `storeAddrPorts = 2` + `VStoreAddrPorts = 1` and `eorn` retreating on every empty search, several
   stores can self-replay in one pass. Nothing derives a depth for that.

**Recommend.** Either derive `NSQSize` now (the release edge is `psq_cmt_ptr`, and the held population
is bounded by the dispatch-to-commit window, so a formula exists), or state an explicit interim value
and mark it a capacity assumption with a safety margin. Do not leave the mandatory config with a hole.

---

## 4. Medium-severity findings

### M1 — `EORN` / `IORN`: three names, one quantity, no §2 row, and a self-contradiction in one bullet

Block §2 declares *"**No `LSQv2_*` spec may define a local capacity/width constant; all reference this
section**"* and *"§2.2 the capacities"*. Neither `EORN` nor `IORN` has a §2 row. `IORN` appears
**exactly once in the entire `docs/` tree** — Parent §3.1 #2 — where it is glossed as *"the initial
over-reserve allowance"*, and PSQ §3.0 glosses the allowance as *"a parameter whose value equals the
over-reserve depth parameter's value"*, i.e. **`IORN = ORBSize`**, never stated as such.

The same Parent bullet that introduces it asserts the opposite kind of thing exists:

> *"**that is the reservation — no second credit-like quantity is introduced**"* … five sentences later:
> *"Admission additionally reads in threshold form: outstanding reservations must stay below
> `PSQSize + EORN` … where **EORN is a separate counter** initialised to IORN."*

The two statements are reconcilable (`eorn` is a cap, not a pool), but the prose denies it rather than
explaining it, and `eorn` is a real FF in PSQ §2's bundle with debit, retreat, saturation and recovery
rules.

**Two further issues.** (a) **The equivalence is asserted, not derived, and the Block's init form makes
it vacuous at reset.** With `free_credits` init = `PSQSize + ORBSize`, "outstanding < PSQSize + eorn"
rewrites to "`free_credits > ORBSize − eorn`", which at reset (`eorn = IORN = ORBSize`) is
`free_credits > 0` — strictly **weaker** than the credit conjunction `avail ≥ nsLsElem` it is stated
beside. It only bites after a retreat. The spec never says this, so a reader cannot tell whether the
threshold is a real gate or a no-op. (b) **§2.6's dispatch-bundle bound is not re-derived against the
cap.** `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` (parity 80 ≥ 22) guarantees a legal bundle is
admissible **on the credit counter**; after a retreat `eorn < IORN`, so the effective cap can be below
the bundle's sum while the credit test passes, and admission stalls for reasons §2.6 does not cover.
The invariant that Block I1 calls a guard ("the bundle-sum admissibility guarded by §2.6") is therefore
not sufficient.

**Recommend.** Add `OverReserveAllowance` (one name) + `eorn` (one FF) rows to §2.2/§2.3, delete `IORN`,
state the reset-vacuity explicitly, and extend §2.6 with a cap-form bound.

### M2 — `free_credits` mutators: Block says four, PSQ says five, and Block cites PSQ as its authority

- PSQ §3.0: *"**The five mutators** are all PSQ-side and all touch this same field … (5) **replay-free**
  `+=` the whole latched run"*; *"**The list is exhaustive at five**"*; *"the list stays exhaustive at
  five (mutator 5 is replay-free, below)"*; PSQ §3.2: *"§3.0's five mutators"*.
- Block §2.6: *"the **four-mutator** invariant above is restored"*; Block §8 §15 R1 row: *"the PSQ's
  **four-mutator** invariant is restored"*.
- Block §7 (`§20 G-12/G-22` test obligation): *"and **the mutator count stays at four, not five
  (PSQ §3.0)**"* — the parenthetical attributes the four to the file that says five.

Mutator 5 is an ADR 0044 addition, and it is not a rename: replay-free pays **immediately at the free**,
explicitly unlike the cancel return's asynchronous payment, so the conservation timing differs per
mutator. That is exactly the distinction §7's test asserts ("assert … that a cancel landing after that
edge returns 0"), and the count the Block carries contradicts the arithmetic its own §7 obligation
tests.

### M3 — `visibility` and `retire_ready` are provably one value; the set keeps two and forbids merging them

Parent §3.4's `retire_ready_frontier` row contains the ruling:

> *"**Coincidence stated honestly (F1, RULED 2026-10-27 — keep distinct):** the two folds **coincide
> extensionally** — a drained entry passes both … and every live entry reduces both to the same
> condition, so **no entry's pass/hold verdict differs**; the distinction is consumer identity and
> formula presentation, **not pointer value**."*

Block §0 (`:65`, `:58`) and §3.4 nevertheless forbid the merge — Block §3.4: *"It is deliberately NOT
deduplicated with `visibility` even though the two aggregate near-identical predicates"* — and the
anti-merge rationale it gives is the **wrong pair**: *"a PSQ-resident store whose RAW check is still in
flight satisfies `st_addr_ready` but NOT `visibility`"* (I17's "3 cycles early" argument). That is the
`st_addr_ready`/`visibility` distinction, which is real and value-bearing. For `visibility` vs
`retire_ready` the set has ruled the values equal and kept two names, two §0 rows, two Parent rows, two
PSQ §3.8 bullets, two consumer edges, two settled-escape restatements, and a monotonicity obligation
(`g-21`) that must prove the same fold twice.

**This is the clearest merge candidate in the set.** Options: (a) one pointer, two aliases with one
definition site; (b) find a real divergence — the `¬drained` conjunct vs the settled-candidate
exclusion *could* differ for an entry that is drained but not yet freed if a third structure reads
mid-window, and F1's "no verdict differs" claim deserves that stress test; (c) keep both and delete
F1's coincidence sentence, which currently makes the no-merge instruction read as documentation hygiene
rather than a correctness requirement.

### M4 — `DTLBPorts = 7`'s load-side term contradicts the load-side generation bound

Block §2.3's census: *"the declared requesters in a legal cycle are `LoadPorts` (3) + `storeAddrPorts`
(2) + `VStoreAddrPorts` (1) = 6 … **plus** the entry-driven re-translation (1)"* = 7, defended by
**U-PF09**: *"load-side `translate_req`/cycle ≤ `LoadPorts` … a vector **load** uop's translation is
issued by the Vector-LDU cflow former, so its requests are *not* a separate requester class here —
the load side's contribution is `LoadPorts` (the scalar load instances, **one of which also serves the
vector cflow path**)"*.

But the load-side *generation* bound is stated one higher, in two places:
- Block §1.2b **W6a**: *"the union is ≤ **`LoadPorts` + 1** = 4 cflows (**3 scalar accepts + 1 coalesce
  emit**)"*; identically LRQ §1.1.
- LoadUnit §1.0's stage contract does **not** fold the vector path into a scalar instance: s0 is
  *"scalar + re-issue"* and **s0b** is *"vector only … `translate_req` issue"*, with the arbitration
  table splitting sources between them (*"the vector source (row 3) arbitrates into **s0b**, the scalar
  and re-issue sources into **s0**"*).

So one instance can present an s0 translate **and** an s0b translate in the same cycle, giving a load
side of up to 4 requesters — which matches `LoadPorts + 1` and **exceeds the census's load term by 1**,
making `DTLBPorts` 7 short one (8 by the same arithmetic). The two bounds cannot both be right: either
s0/s0b are mutually exclusive per instance (then the generation union is ≤ 3, not 4) or they are not
(then DTLBPorts must be 8). The `g-cc-split` row in §8 even flags `DTLBPorts = 7` as "HOLDS" on the
strength of a related analysis, so the number has been re-examined and the tension survived.

### M5 — The W-row census reports three different totals and omits a row it calls exhaustive

Parent §1.2b: *"the table holds **46** rows, and **every one of them is named here** (… plus **W26–W33**
… plus the six suffixed rows)"*. Block §7's Gate-2 description: *"For each of Parent §1.2b's W-rows
(**W1a–W1g, W2–W32** — the **45-row** census)"*. The table itself contains **47** rows: W1a–W1g,
W2, W2a, W3, W4, W4a, W4b, W5, W6a, W6b, W7–W25, W26–W33, **W34**, W18a, W18b, W19b.

**W34** (`replay_free(tid, vsq_id)`, PSQ → StoreSet, an ADR 0044 addition) is in the table but not in
the enumeration that asserts exhaustiveness. Both new ADR 0044 rows (W33 `replay_notify`, W34) are
outside Gate 2's tool scope as Block §7 describes it, so the payload-equality gate that catches seam
drift will not look at them — and W33 is itself flagged `[non-port]` with *"the IQ-side row that mirrors
this tuple is **owed at the IQ landing**"*. Block §7 also already concedes Gate 2 is not green and that
the only Block-named row it checks is *"UNRESOLVED both before and after this pass"*.

### M6 — The zero-participation carve-out is stated in a form the state does not support

Block §0 (`drained` row, I17, I18), Parent §3.4's *"(with store bytes) = the SETTLED cflow count"*
paragraph, and PSQ §3.8 all give the carve-out as *"read '(with store bytes)' as the **settled**
`psLsElem > 0`; `psLsElem = 0` carves out"*, and defend it with *"a **pre-STA** entry whose STA is still
in flight **has no settled count** and is HELD by `sta_done`"*.

Physically there is no "no settled count" state. `psLsElem_latched` is **cleared at the admission edge**
(PSQ §2, ADR §20 G-23) — so a pre-STA entry reads `psLsElem_latched = 0`, and a settled
zero-participation entry is *also* `psLsElem_latched = 0` (set explicitly at the coalesce edge). The two
are identical on that field. PSQ §3.8 knows this and gives the implementable test:

> *"evaluated as **`executed ∧ ¬sta_done ∧ link list empty`**, all three already published"*.

So the Block-level formulation names a distinction the state does not carry, and only the sub-block's
three-term form works — while Block §0 is the declared vocabulary authority and the sub-blocks are told
to adopt Block's spellings. An implementer reading "settled `psLsElem = 0`" alone can pass a pre-STA
store at `retire_ready` — precisely ADR §20 M1's hole.

Related: the carve-out's *class* enumeration is inconsistent. Block §0/§3.6 name the excluded entries as
"a FENCE / aq-load anchor"; VSQ §3.2 #1a names them by the correct general predicate (*"an entry with **NO
cflow link list**"*); and Block §1 mentions a third class — *"addressless ops stay VSQ-only"* — which
appears in no carve-out list.

### M7 — `VLoadPorts` is one parameter carrying four unrelated resources, and Block §2.3 declares only one of them homed

Block §2.3 declares `VLoadPorts` *"**the shared vector-dispatch budget** — vector load *and* store uops
accepted/cycle"*, warns *"a 'vector **load** uops/cycle' reading is wrong"*, renames proposal
**withdrawn**, and declares *"**This row is the single home of the `accept_vec_uop` accept bound**"*.
Across the set it is also used as: (1) the `execute_vec_load` issue bound (Block §3.5(a)); (2) the
`create_vec_load` **fire** bound (MergeBuffer §3.2 #6, §4); (3) an implicit completion-parallelism
constant in MergeBuffer's starvation argument (*"at `VLoadPorts = 1` with up to 8 sibling uops
completing in one cycle"*). No arbitration between accept / issue / fire is stated anywhere, so a cycle
with one accept and one fire either exceeds the parameter or must stall — and 33 use-sites across six
files do not distinguish which meaning is meant. The MergeBuffer §3.2 #6 use is the least defensible: a
writeback-side completion rate has no reason to equal a dispatch accept rate.

### M8 — Three structural restatements of the same rules make the "single home" doctrine self-violating

The set's own device for controlling duplication is the "definition home / surface home / cite-first"
split. It is applied consistently and it does not work, because the same rule is written out in full at
every surface:

| Rule | Sites where the substance is (re)stated |
|---|---|
| ADR §20 M1 / `sta_done` / pre-STA hold / vacuity | Block §0 rows ×6 (`cflow-resident`, `sta_done`, frontiers, `st_addr_ready`, `drained`, `visibility`, `retire_ready`, `data_ready`), I4, I17, I18, §2.6, §3.4 ×2, §6.1 step 5, §6.2 step 4, §6.4a step 5, §7 ×3 bullets, §8 ×4 table rows — **~25 statements of one argument** |
| The five VSQ-id frontiers | Block §0 (5 rows + 1 family row + I17 + I18), Block §3.4 (table + 6 bullets), PSQ §3.8 (4 bullets + 2 paragraphs), Parent §3.4 (5 rows + 3 paragraphs) — **four full descriptions** |
| Zero-participation store | StoreUnit §3.1a, PSQ §3.0, PSQ §3.8, VSQ §3.2 #1a, VSQ §3.2 #1b, Parent §3.4, Block §0 ×2, Block §2.6, Block §7 ×2, Block §8 §12 R2 row — **11 sites, 3 of which claim to be the single/declared home** |
| The three/four/… RAW fire sites | Block §0 I18, §4 row 7, §6.4a step 2, §7 ×2, §8 ×3 rows, Parent W4 + W4b, StoreUnit §3.1a + §3.2, PSQ §3.6 delete-record + §3.9, RAW §3.3 |

Parent §3.4 explicitly declares itself *"the declared single home of the zero-participation-store rule
(CG-7 cite-first)"* while PSQ §3.8 declares *"definition home: PSQ §3.8"* and Block §0 declares *"Block
surface home: §0 I18"*. Three "single homes" for one rule is not a hierarchy, it is a duplication
mechanism with a label.

**Recommend (structural).** Adopt an explicit two-tier form the set already half-uses: a **rule table**
(one row = one invariant, one normative sentence, one owner) plus **flows that cite row ids**. The
§8 "as applied by this spec" tables are the right idea applied to the wrong content — they map
*rulings → text sites* (archaeology) rather than *rules → meaning* (specification).

### M9 — Block §8's five ruling-mapping tables are themselves a duplication channel

Block §8 contains five separate tables ("ADR 0043 §12 as applied", "§15 as applied", "§16/§17 as
applied", "§13 as applied", "§14 as applied", "§20 as applied"), each with a "Where this spec states it"
column. The same landing is therefore listed 3–5 times, each time with a restatement of the rationale.
Example: the `sq_snap` pre-own-reserve rule appears at §0 `sq_snap` row, §6.3 (the proof), §3.4 (pair
transport), §7's R1 obligation, §8 §12 R1 row, §8 §13 R1-AMENDED row. That is why H4/H6/H8 could happen:
a landing updates one row of one table and the prose sites are not in the same table.

### M10 — ADR 0043 §6's heading and body still normatively mandate what the specs now forbid

ADR 0043 is the declared authority. §6's heading is still **"NSQ: vector-only non-scheduling queue"**.
Its body was rewritten in place to say all-store, but it retains the pre-0044 **closure statement**:
*"Dispatch's vector-store backpressure = VSQ full OR NSQ full"* — which Parent §3.6 rule 3 explicitly
**striks** (*"The sentence '**VSQ full OR NSQ full**' (the ADR §6 shorthand) is **STRUCK**: it
contradicts this file's own §3.1 #2 and Block §0's NSQ row"*). So the authority contains a slogan the
subordinate spec declares a contradiction, and the ADR's own §6a heading change shows the conformance
pass reached headings elsewhere. §5's heading likewise still reads "ORB: smart PSQ extension, full
bidirectional swap, visibility frontier".

### M11 — Two of the set's quantitative attestations do not reproduce

(a) §7's census: claimed 272 test rows, measured 292.
(b) I8's status claim: *"**No `pymtl3/o3-block-tests/LSQv2_*` directory exists yet**, so the pass
condition cannot be satisfied today"* — but `pymtl3/o3-block-tests/LSQv2/` **does exist**, holding
`conftest.py`, `pytest.ini` and `test_w0_frozen_ports.py`. The glob `LSQv2_*` is why the sentence is
technically about the per-block form, but the substantive claim ("nothing exists") is false, and the
one existing directory does **not** follow the `LSQv2_<Block>/` convention that §0 I8, §4 and §9
prescribe — so I8's bidirectional check (*"every file in `o3-block-tests/LSQv2_<Block>/` is named by an
obligation row"*) has no defined domain yet.
(c) I8's own scale: **241** distinct test files are named across the set; **1** exists. I8 is labelled
PENDING, which is honest — but §7 also states *"no row is downgraded to draft"*, and 240 of 241 named
obligations are currently unverifiable by construction.

### M12 — The store's cross-line translate pair is described as both same-pass and cross-cycle

StoreUnit §3.1 #2b: *"The pass issues **its own `translate_req` per line** … **two ordinary ADR-0022
tags from the one pass**"*. Three sentences later, #3's timing note: *"the pass issues **both requests
and collects both results ACROSS CYCLES** — not 'both at s1'"*. The ruling (cross-cycle, `FlowIssueRate`
= 1/cycle) is clear; the phrase "from the one pass" reads as same-cycle and is what Block §2.3's census
then has to defend. The census is the load-bearing text here — *"one translate per pass = one per line"*
— and it is the sentence that has two readings.

### M13 — Whole-uop cflow coalescing is required to complete in one combinational cycle

StoreUnit §3.1a (staging fork D2, option (b)): *"**the uop's full cflow set is computed here, in the
STA s0 cycle, for every mode** (deterministic, strided, segment, indexed alike)"*. For `INDEXED` this is
up to `MaxFlowNum` = 16 independent address computations from a vector register slice, followed by
line-membership grouping and per-line bank-multiplicity computation, feeding `psLsElem` per-entry element
sets. The spec hedges correctly (*"Revisit only on an implementability finding for indexed/segment
whole-set compute at s0 — then prefer a separate coalesce stage feeding STA instances"*), so this is not
an error — but note the asymmetry the fork creates: the **load** side got a dedicated two-cycle coalesce
stage (s0a/s0b, C-A14) for exactly this reason, and the store side is asserted single-cycle with no
equivalent analysis. If the load side needed s0a, the store side's indexed/segment case plausibly does
too.

---

## 5. Low-severity findings and residue

**L1 — Prose style is the set's dominant clarity risk.** 749 struck spans; §0 rows averaging >2 KB each
(the `visibility` and `replay-limbo` rationale rows exceed 4 KB); sentences carrying four bracketed
ruling cites; the pattern *"X is struck — Y is the live home — the former Z was mis-scoped"* appearing
mid-rule. The set's own §0 template banner concedes the format is a declared deviation. This is not
cosmetic: H4, H6, H8 and M2 are all cases where a struck-in-place note and a live normative claim sit in
the *same sentence*, and the live half is the stale one.

**L2 — Superseded-but-kept artefacts with no functional role.**
- `is_frag1`'s store-side tag bit: **no producer, no consumer** after C-C23/§20 G-31, retained *"for
  ENCODING STABILITY"* with `ReqTagW` paying for it and a *"do not 'tidy' the bit away"* warning.
  Reasonable, but it is a dead field in a frozen signature, and it now needs the 4-step history
  (R4 → M5 → G-31 → C-C23) to state.
- `ElemIdxW` (§2.1): *"**Reserved**: no LSQv2 normative consumer"*. Declared, unused, kept "for the
  decode-side split". §2.1 also notes `(Declared-but-unconsumed; L7.)`.
- `RollbackGroupSize = 8` (§2): *"v2 carries no such constant … The literal 8 is recorded here so the
  XS value is not re-derived."* A non-constant in the constants section.
- `VLoadPorts` name: *"**VEC-2: the name is historical**"*; rename proposed, withdrawn, symbol stays.
- `NsLsElemW`, `BytePresentW`, `free_width` — all live; noted only to contrast.

**L3 — Naming aliases the set keeps by ruling.** `vsq_id`/`sq_idx`/`sq_phys_idx`; `sq_snap`/`vsq_snap`;
`ldWbPtr`/`ld_wb_ptr`; `raw-check-complete`/`raw_check_complete`/`check_complete`;
`cflow_hint`≡`tlb_hint`; `VsIdxW` (deprecated alias of `SQIdxW`); `uopIdx`/`uop_idx`/`uop_id`. Each is
individually justified with a "one key space" statement, and each still multiplies the surface a sweep
must check — §7's sweeps (c)/(d) exist largely to police this. The `data_ready` / `dataValid` /
retired-`st_data_ready_vec` triple is the case where aliasing became a genuine hazard: §7 sweep (d) had
to add an explicit *"two near-miss spellings are therefore explicitly excluded"* clause.

**L4 — §9's scope statement references a deprecated block.** *"the LSQ makes CallerIfcCL calls only to
the peers named in §3 (… **IEW Control violation** …)"* — while §5's header line marks
`IEWControl_Block_Spec.md` *"deprecated per ADR 0032"*. Cosmetic, but §9 is the convention-authority
section.

**L5 — `free_width` divisibility is asserted for one of four FreeList consumers.** §2.6 gives
`LRQSize % free_width == 0` as a config-sweep assert; LQSupport §1.1 declares the FreeList primitive
*"instantiated by RAR [non-prealloc], RAW [prealloc], LRQ [non-prealloc], PSQ [STA-time per-cflow
allocation]"* and §3.5's pending-free drain is the shared `free_width` mechanism. The parity/minimal
values happen to satisfy it for all four (96, 56, 64, 24, 12, 16 all ≡ 0 mod 4), but the constraint is
only enforced for one, so a future retune can break RAR/RAW/PSQ silently.

**L6 — Citation hygiene is otherwise good.** A set-wide scan for `X §N.M` references against the target
files' actual heading sets found only **two** cross-file dangles, and both are *tombstones describing a
cite that was already fixed* (StoreUnit's *"the former 'PSQ §3.1a' cite dangled"*, VectorLSQ's *"the
earlier citation read 'Block §1.2's `VLoadPorts` row' — Block §1 has no subsections"*). The two known
phantoms (`RAR §110`, `LRQ §3.10`) survive only inside strike notes, as C-I06 intends. This is a real
achievement given 511 + ~1,300 ruling citations, and it materially raises confidence in the rest of the
cross-reference graph.

---

## 6. Duplication and redundancy inventory (what should merge)

Ordered by how much inconsistency risk each duplication currently carries.

1. **`visibility` / `retire_ready`** — ruled value-identical (F1) but kept as two frontiers with
   separate definitions, consumers, escapes, and a double monotonicity obligation. **Merge to one
   pointer + one alias** (or find the divergence; see M3).
2. **`ORBSize` / `IORN` / `eorn` / "over-reserve depth parameter" / "allowance"** — four names for
   `{physical PSQ slots} + {one cap}` after the array died. Collapse to one §2.2 constant plus one FF.
3. **`sta_nsLsElem[(tid,vsq_id)]` vs `nsLsElem_resv[(tid,vsq_id)]`** — the same integer `nsLsElem`
   stored at two edges, and §3.7 branches on *which one is written* to select the cancel arm. One field
   with an `sta_landed` bit expresses the same thing and removes the "record A/B written?" dispatch that
   §3.7's arithmetic and Block §2.6's M2 discussion both depend on.
4. **`addr_arrived_cnt` vs `psLsElem_latched` vs `link_head` chain length** — three encodings of
   "how many of this uop's cflows exist". §1.2 explicitly says the third must not be derived by walking
   the chain, and C-E37 added the first because the second alone leaked a partial run. A single
   `{expected, arrived}` pair, both admission-cleared, is the minimal state.
5. **`sq_snap` / `vsq_snap`** — one value, two spellings kept by ruling, with §0's row as the "single
   home of the equivalence". Nothing consumes the distinction.
6. **The five `§X as applied` tables in Block §8** — collapse into one rulings→sites index, generated
   rather than hand-maintained (the `applied_form_census.py` tooling already exists for a subset).
7. **The four full descriptions of the five frontiers** (Block §0, Block §3.4, PSQ §3.8, Parent §3.4) —
   keep PSQ §3.8 as the definition and Block §0 as the vocabulary, and reduce §3.4/§3.6 to tables of
   `{frontier → consumer}` edges only. BLK-01/I17's split is the genuinely new information there; the
   predicate restatements are not.
8. **`VLoadPorts` as accept / issue / fire bound** — not a duplicate but a **collision**: split into
   `VecAcceptPorts`, `VecLoadIssuePorts`, `VecWritebackPorts` or state their equality.
9. **Dead-but-retained:** store-side `is_frag1` bit, `ElemIdxW`, `RollbackGroupSize` record,
   `st_data_ready_vec` (retired name still needing an anti-confusion clause), `VLoadPorts` name.

---

## 7. Is the architecture sound?

**The layering is sound.** VLQ/VSQ (per-uop virtual order, program-order id space) over LRQ/PSQ
(per-cflow physical bodies) with a free-list PSQ + credit metering, VSQ-id prefix frontiers as the only
ordering currency, the parent as sole port owner and sole publisher, and squash as mark-and-drain, is a
coherent and hardware-legible decomposition. Three specific choices are better than the XiangShan
baseline they replace and should be defended: (i) **per-uop entries + `nsLsElem` credit reservation**
instead of per-flow ranges — it dissolves the range-split squash problem (B-13 "closes by
construction"); (ii) **free-list allocation + an explicit age matrix over VSQ ids** instead of position
as age; (iii) **`cflow` coalescing by line membership with per-byte bank mapping**, which makes a
cross-line store two ordinary entries rather than a special queue (the UnalignQueue deletion and the
closure of [g-6]/[g-12]/F-62 "by construction" is the strongest single argument in the set).

**The correctness mechanism for store→load ordering is sound and well-argued.** Replacing the load-side
visibility park with (a) R1-amended's store-retire gate producing the hold by program order and (b) the
RAW nuke (squash + refetch, fresh dynamic instance) as the repair is coherent, and the set is careful
about the two replay kinds that the old design conflated. The `sq_snap` pre-own-reserve rule is a
genuine result — it proves the AMO forwarding window empty rather than asserting it, and it removes the
self-skip field.

**Four things make me withhold "sound" as a verdict today.**

1. **Liveness is asserted, not proven** (H2). This is the only structural property the set does not
   establish, and it is the one the ORB deletion removed.
2. **Two credit-capacity invariants are stated against state that no longer matches them** (M1's cap
   vs §2.6's bundle bound; M2's four-vs-five mutators).
3. **The all-store NSQ's occupancy has no bound** (H9), while ADR 0044 made it the destination of both
   dispatch shortfall *and* STA-time replay, and the parent holds *"no number … none is invented"*.
4. **The reservation/commit pointer pair is a new three-pointer ordering device (`state_dealloc_ptr ≤
   state_retire_ptr`, `psq_resv_ptr`, `psq_cmt_ptr`) whose interaction rules are spread over PSQ §3.0,
   Parent §3.1/§3.4/§3.6 and VSQ §3.2, with one advance rule written two ways** (drain-pop-only vs
   "drain-pop / credit-driven", M/H2). A `test_frontier_monotone.py` obligation exists for the five
   *published* frontiers; nothing equivalent is owed for the two unpublished PSQ-bundle pointers that
   now gate scheduling and commit.

**Functional correctness of the pieces I could check end-to-end** (RAW/RAR detection and repair, credit
conservation, replay-limbo holds, zero-participation and placeholder retirement, frontiers' vacuity,
the squash key): the *intended* behaviour is correct in every case I could trace, and the reasoning is
explicit about the traps — the empty-universal vacuity (M1), the settled-escape wedge (F1-A), the
placeholder-pins-FENCE wedge (BLK-1), the partial-run leak (§20 G-1), the pre-STA key that survived its
own fix (§20 M2), the release-vs-detection keystone (RAW §3.2 #1's committed-frontier read), the
same-pass CAM bypass (§20 G-36). The defects I found are overwhelmingly **propagation** failures —
Block or §2 lagging a sub-block ruling (H3, H4, H6, H8, M2, M6) — not design failures.

---

## 8. Recommended order of work

1. **Write the missing ADR** (H1). Nothing else is stable until the 511 citations resolve to a document,
   and ADR 0043's Status/heading inventory needs the matching correction (M10).
2. **Produce the store-path liveness argument or halt the replay design** (H2). This is the item I would
   not proceed to implementation without. Include the `psq_resv_ptr` advance rule (one form), the
   self-replay occupancy bound (H9), and a monotonicity obligation for the two PSQ-bundle pointers.
3. **Conform Block to the ADR 0044 landings it still contradicts**: I1 + §0 NSQ row + §6.4a step 1 +
   §7 (H4); §6.4 step 4 (H6); §0's liveness-gate enumeration (H8); §2.6/§7/§8 mutator count (M2);
   Parent §3.1 #2's "no second credit-like quantity" (M1).
4. **Fix the two state-declaration gaps that are correctness-load-bearing**: PSQ §2's writer rows for
   `sta_done` et al. (H3); the Block-level carve-out formulation `psLsElem = 0` → `executed ∧ ¬sta_done ∧
   link list empty` (M6), including the missing "addressless op" class.
5. **Rule the arithmetic items**: `uopNum` contract vs formula (H7); `DTLBPorts` 7 vs 8 (M4);
   `NSQSize` derivation (H9); W-row census (M5).
6. **Reduce duplication** per §6 items 1–5 and 7–8, and convert Block §8's mapping tables into a
   generated index. The propagation defects in this report are all instances of one structural cause;
   until that is fixed, every future landing will re-open two or three of them.
7. **Re-measure the set's own attestations** (M11): §7's 272/292, I8's "no directory exists", and Gate
   2's row scope. Where a count cannot be maintained, delete it — §20 G-24 already ruled that
   principle for Gate 4 and applied it to only one gate.

---

## 9. What is right, and worth protecting in any rewrite

- **The ordering law.** One predicate, defined once in sign-of-subtraction form over an explicit
  modulo-`2^m` key, with the operand-order rationale ("the thing an implementer gets backwards"), the
  safe distance, the liveness gate, and an **explicitly struck non-equivalent alternative** (the mod-4
  quadrant form, *"it inverts 50.4% of reachable pairs"*). This is the best-written normative content in
  the set.
- **Honest gap labels.** `I8 … STATUS: PENDING — this invariant is a REQUIREMENT, not a met gate`;
  `PSQ §3.6 "The liveness obligation is NOT discharged"`; `§7 "this row states the acceptance line, not
  a claim that today's run passes"`; `§2.2 "the re-derivation is owed"`; `Parent §3.6 rule 4 "no number
  is stated here and none is invented"`. Specs that say where they are unproven are worth more than
  specs that read complete.
- **Rulings that were reversed by finding, and recorded as reversed with the counterexample** — §20 M1
  (M1 fixing the ADR's own prior ruling), §20 G-18 (generation tag *"considered and REJECTED"*),
  §20 G-27 (the bundle that drove `free_credits` to −2 and tripped the spec's own assert), §20 G-36
  (*"RAW §3.3's 'no behavioural gap' claim is retracted"*), §19's *"EMPTY flag list … claim was false in
  the spec text"*.
- **The keystone disciplines**: clear-at-admission (I20, with the reasoned rejection of
  FREE/DEALLOC-clear), `canWB`'s single setter, `PSQCredits`' single storage site, one-call-per-interface
  with no carve-out, the `uop_id` vs `(rob_idx, uopIdx)` identity split with a single lookup, and the
  retire-vs-free separation.
- **§8's open-item registers** — 104 of 108 bullets closed with a named resolver, including the
  `[g-8]` CLOSED-VOID tombstone for a reserved id that *"names no mechanism"* and the explicit
  *"the id must not be silently re-used"*.
