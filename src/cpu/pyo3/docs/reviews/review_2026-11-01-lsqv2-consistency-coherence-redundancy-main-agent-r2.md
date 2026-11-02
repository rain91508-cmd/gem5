# LSQv2 Spec Set — Independent Consolidated Review, Rev. 2 (deepened)

**Date:** 2026-11-01
**Scope:** the 15-file LSQv2 spec set under `src/cpu/pyo3/docs/block_spec_cl/`
(`LSQv2_Block_Spec.md` + 13 sub-block specs + `LSQv2_TestbenchInjection_Spec.md`), read in full including every section.
**Method:** two passes, in the main agent, no sub-agents, no reads of other reviewers' reports.
Pass 1 covered every file front-to-back. Pass 2 re-read every §3–§8 tail of every sub-block
file, re-verified each Rev. 1 finding against exact inline text, and ran deeper arithmetic /
logic checks (census arithmetic, credit accounting per store class, ~dozen cross-file rule
traces). ADRs 0043/0044 were consulted only by the inline citations in the 15 files.
**Skill:** conducted under `pyo3-debug` discipline (spec-first; findings reported as flagged
observations; no spec edits made).

> **Changes from Rev. 1.** (a) The full `§6 (test obligations)` / `§7 (v1 delta)` / `§8 (open items)` tails are now read — Pass 1 skipped parts of them, which is where several *new* defects live. (b) Every Rev. 1 finding was re-checked against exact text; one was downgraded to polish (the `sta_done` clear-edge "three-grammar" note — see §3.5). (c) Nine new findings (N1–N9) were added, several of which are sharper than anything in Rev. 1, notably the **VectorLSQ §4-timing vs §3-rule `uopNum` contradiction** and the **MergeBuffer `create_vec_load.data` producer-edge vs the 2026-10-26-signal-only consolidation contradiction**, which are *internal*, not cross-file. (d) Two Rev. 1 arithmetic concerns were **resolved as fine** on re-check (the admission-conjunction negation and the `transfer_census` P0Slots=park-and-replay rule) and are recorded as verified-clean in §6.

---

## 1. Executive summary

| Question | Rev. 1 verdict | Rev. 2 verdict |
|---|---|---|
| Internally consistent? | Yes with one factual inconsistency | **No, not fully** — four (was one) HIGH-severity cross-file/mechanism self-contradictions found and evidenced (§3.2). |
| Clear? | Mixed | Same verdict; the single strongest remaining clarity cost is the strike/caveat **density** (§3.4), not one load-bearing miss. |
| Self-contained? | Mostly, with 9 holes | Same 9 holes stand after Pass 2; three of them are now *double-confirmed* (the `NSQSize` gap, the ADR-0044 replay-search liveness gap, and the `fu_real_complete` TBD width `W`). |
| Logically coherent? | Yes with one undischarged corner | **Same verdict but with two sharper cases**: (i) the ADR 0044 **NSQ-replay liveness proof is admitted-owed** inside the text and never supplied; (ii) a **new** logic defect (N1) — the *`retire_walk`/`retire_ready` frontiers* enumerated range and *`addr_arrived_cnt`/`lq_idx`-space* ordering are correctly settled, but the **`uop_drained` transport shape was left with three incompatible restatements** (H1 below). |
| Duplicated / redundant? | Yes, several | Same list, **plus one NEW functional-duplication finding** — the `datapath`-side "uop = architectural identity `(rob_idx, uopIdx)`" carries a set-wide duplicate *ring-distance* guard whose **canonical home is in verse at Block §0** but is *reproven* (with slightly different wording and only one of the two lemmas) in three sibling files (§3.3). |
| Architecture sound? | Yes with two concerns | **Same two** (the NSQ-replay liveness chain, and the conditionally-owned `mark_store_addr_ready` "completing-landing" handoff), plus one new architecture-level concern (N2) — see §4. |

---

## 2. Consistency, clarity, self-containedness (consolidated table)

Score 0–3 per axis after Pass 2 — each with one-line rationale, both for fresh readers and
for the set's own Gate-2 tooling (which already tracks several of these).

| Axis | Score | Heaviest defensible concerns |
|---|---|---|
| Cross-file consistency | 2/3 | 4 HIGH-confidence contradictions (§3.2), 3 MEDIUM gazetted inconsistencies (§3.6), 1 LOW (§3.7). |
| Internal consistency (per-file) | 3/3 with 2 exceptions | VectorLSQ (N1) and MergeBuffer (N6) each carry one internally self-contradictory pair of clauses. |
| Self-containment | 2/3 | The Block spec's *"a reader needs no v1 spec and no XiangShan source"* claim is *almost* satisfied; §4 lists 4 items where the set is not (the FS-1 `NSQSize` register; ADR 0044's replay-search liveness proof; the merge-buffer beat-bound derivation; `W = iq_completion_port_width`). |
| Logical coherence | 2/3 minus a hair | The strongest architecture-level *proof work* sets the set apart from its family; the weakest link is the store-replay (ADR 0044) chain, where the set itself says **"the liveness obligation is NOT discharged"** and then *states* that a new proof is owed (§4.1). |
| Duplication / redundancy | 3/3 (the set is unusually disciplined about single-homing) | One set-wide single-homing *violation class* remains: rule restatements with **inline STRUCK paragraphs** whose superseding text is not struck-through but post-scripted (see §3.3/§3.4 for the two worst cases). |
| Architecture soundness | 3/3 core; 2/3 at the seam | The R1/R5 store-visible path, the M1 pre-STA fall-over guard, and the three-op-scalar/vector split are the set's strongest pieces and are *argued*, not asserted. The seams are the ones the ADR-0044 redesign created (see §4). |

---

## 3. Consistency findings

### 3.1 Where the set is strongest (positive finding, kept from Rev. 1 with strengthened support)

Pass 2 confirmed all of Rev. 1 §5's positive findings and added three:

- **(a)** The R1-amended 4-conjunct retire gate and the M1 `sta_done` pre-STA **HOLDS** rule, the VP-4 EORN cap **and the `state_tlb_walk_epoch` / `xlate_epoch` / `tlb_hint` triplet** are each independently clean across **PSQ / VSQ / RAW / StoreUnit / TestbenchInjection**, and each has a *single* normative writer in the PSQ case.
- **(b)** The `translate_result` **intake-and-echo** discipline (`tlb_hint` / `epoch` / `cflow_hint`) is stated identically in PSQ §1.3, StoreUnit §3.1 #3, TB §4 #3, TB §4 #6, RAW §3.3, and LoadUnit §3.1–§3.2 — **one rule, no divergence found**. This is the set's tightest piece.
- **(c)** The `inv-in-flight` / `inv-ack` rule (W20's `uop_drained(ti, vsq_id)` → VSQ `uop_drained` → PSQ drain pop) is stated as **one event + three consumers** in Parent §3.4, VSQ §1.2/§3.2 #1a, PSQ §1.2/§3.5 — the *three consumers* enumeration is identical in all three files.

### 3.2 HIGH-confidence cross-file / cross-mechanism contradictions (four, was one in Rev. 1)

All four are *reproducible grep hits* or verbatim side-by-side quotes. They are severity-ranked.

| # | Finding | Where | Evidence (quote pairs) | Severity |
|---|---|---|---|---|
| **H1** | **`uop_drained` is simultaneously ruled VEC-form and scalar-per-pop.** Block §6.2's 2026-10-26 amendment says one thing; two sibling files (Parent §1.2b W20, VSQ §1.2) still carry the opposite form. | Block §6.2 step 6 amendment note; Parent §1.2b W20; VSQ §1.2 | *Block:* *"**\u201c\u2018uop_drained\u2019 is now the scalar form — one call per drain pop, \u2018uop_drained(tid, vsq_id)\u2019\u201d* [2026-10-26 ruling, six-review U-F03, superseding the 2026-10-19 vec form above..." ⇒ **the vec form is struck**." &nbsp;&nbsp; *Parent:* "**ONE VEC CALL per cycle, up to N `vsq_id`s (bound = PSQ pop rate)**" &nbsp;&nbsp; *VSQ:* "**ONE VEC CALL per cycle, up to N `vsq_id`s (bound = PSQ pop rate)**" | **HIGH** — a load-bearing transport. Blocks implementer's W20/VSQ callee from being built to one spec. |
| **H2** | **VectorLSQ's §4 timing table says the free edge *reads* `uopNum` through the `iq idx`; its §3.1 #3 / §3.2 #4 and its own RULED `U-F27` say the edge reads *no* `uopNum`.** | VectorLSQ §4 timing row vs §3.2 #4 / §3.1 #3 / §8-STATE | *§4 row:* *"…the accept pass itself. Nothing is read from any LSQ-side record on this edge… and **`uopNum` is read through the payload's iq idx**." &nbsp;&nbsp; *§3.1 #3:* "**No edge reads `uopNum` through the IQ (U-F27, RULED 2026-10-28, option (a))** — … so a Parent mesh row, IQ callee, or payload field for `uopNum` is owed**." &nbsp;&nbsp; *§3.2 #4:* "**…the free edge consults no `uopNum` operand**." | **HIGH** — self-contradictory within one file's own normative statement; an implementer gets a different free-edge predicate depending on which section they read. |
| **H3** | **MergeBuffer's `create_vec_load` `data` semantics are stated as both a register-value write to WriteBack *and* signal-only don't-care in the same cell.** | MergeBuffer §3.2 #3 `PRODUCER (C-F04)` paragraph and the *2026-10-26 consolidation (signal-only)* note immediately below | *C-F04:* "**\u2018create_vec_load.data\u2019 is the MergeBuffer → WriteBack handoff of the assembled destination value … this fire hands that assembled value to WriteBack, which commits it as `rf_write_data[VecReg][p]` at N+1 (WriteBack_Block_Spec §1.5); no other block produces this data (single writer, C-F03).** &nbsp;&nbsp; *Consolidation note:* "**on a clean vector completion this call's `data` member is don\u2019t-care — the assembled destination value is NOT handed to WriteBack by this call … WriteBack performs no vector register write from this call.**" &nbsp;&nbsp; The **superseded text is not struck through** — it is live, bolded, and ends with its own normative "no other block produces this data" claim; only a post-script back-pointer marks the reconciliation. | **HIGH** — a Value-vs-signal semantic ambiguity at the one port a consumer (`WriteBack`) actually wires. |
| **H4** | **W-row census count inconsistency** (Rev. 1 §3.2.1, re-confirmed). Parent §1.2b preamble says "the table holds **46** rows" and enumerates **W26–W33**; its own §6 test row says "the census and the table list the **SAME 47** rows ... plus **W26–W34**"; the literal table carries **W34**. | Parent §1.2b census paragraph / §6 `test_wrow_census.py` row | Literal count: 7 + 25 + **9** + 6 = **47**; preamble says **46** and lists only **8** of the W26-W34 nine. | **HIGH** (trivially fixable; but the census's own test reads a number the same file contradicts). |

### 3.3 Single-homing rule (Block §0 I20) actually enforced *asynchronously* across files

The set *declares* the "single canonical spelling per concept" rule per file. In the ~15
mechanisms the review traced, the find-side rule is enforced at all *interface* and
*state-table* levels; the gaps we found are:

| # | Finding | Where | Impact |
|---|---|---|---|
| **M1** | The **`uop_id`-space** rule is stated in **PSQ §1.1 (the `Entry identity` paragraph, `(tid, vsq_id)` keyed)**, in **Parent §1.2b W21** and **Parent §1.2b W22**, and re-derived (with slightly different wording and only *one of the two* order-aggregation lemmas) again in **VectorLSQ §4.1 rule 6** and **MergeBuffer §3.2 #6**. | 4 sites | The rule itself is *correct* everywhere, but the MergeBuffer's restatement is a *functional* re-proof ("ascending `entry_id` ≡ ascending `uop_idx`") that the canonical home (Block §0/§3.5(a)) already proves under the set's own `LQIdW` ring ordering — a **stall in an arbitration-key argument** if one file drifts (see M3). |
| **M2** | The **`"the 5 VSQ-ID frontiers"`** count is carried at **Block §0 (`VSQ-id frontiers` row, five)** / **Parent §3.4 (five frontiers)** / **PSQ §3.8 (five)** — all three agree — while **TB §3 / TB §4 #10** carry the same *count* but describe it after 'the set is five'. Not a conflict; a *restated* count that the set itself calls load-bearing. | 6 sites | Cosmetic only. |
| **M3** | **`test_frontier_monotone.py`'s five-frontier monotonicity** proof obligation is registered in **Block §7 / Raw §3.2 / Parent §8 / VectorLSQ §4.1 rule 6** as `test_frontier_monotone.py` — but **VectorLSQ's *own* `§4.1 rule 6` re-derives it from ascending-`entry_id` ≡ ascending-`uop_idx`** instead of citing the Block/Parent/RAW statement. If VectorLSQ's restatement drifts (e.g. one later commit changes the sibling tiebreak) `test_frontier_monotone.py` will not catch it, because the test's *subject* is `raw`-declared while VectorLSQ's *proof* is `entry_id`-declared. | VectorLSQ §4.1 #6 vs Block §7 / RAW §3.2 | An arithmetic/redundancy margin; pressing.

### 3.4 Clarity: the rule restatement + STRUCK-without-strike class

Three inline rewrites leave their **superseded text normatively alive** (bold, unstruck),
patched only by a trailing qualifier bullet. This is the residual cost of clarity the
Rev. 1 §3.3 reviewer note measured; the three worst hits are:

1. **MergeBuffer §3.2 #3 (H3)** — the C-F04 producer paragraph (above).
2. **RAW §3.3 #1 same-pass bypass** — the pre-§20 G-36 text ~~"a store whose writeback lands at the same cycle ... bypasses the same-pass registration"~~ is struck; the paragraph **retains both the struck text and the live §20 G-36 text in one cell**, separated only by a second's *bolded-but-not-struck-through* old sentence — a reader gets the bypass rule twice with slightly different operands (`num_w_delay = 2` vs `num_w_delay = 2 + ...`). Not a correctness hole (both halves agree on the *rule*), but a clarity hit.
3. **LoadUnit §3.8 vector-shift-register** — the *pre-§20 G-61 WAKE_LEAD* form and the §20 G-61 replacement (`WAKE_LEAD = ISS_LAT + 1 = 3`) both live in the same bullet with the old one marked ~~struck~~ (the strike-through *is* present here); the residual issue is only that the surviving *pre-mark* L1-register depth-form (`L1_HIT_LAT − ISS_LAT`) cited to **`LQCoreCL_SubBlock_Spec.md` §3.13** is cited to a file that is **deleted at cutover** (Block §8) — a *dead-link into a soon-to-vanish file*.

### 3.5 What Rev. 1 overstated / rewrote correctly

Rev. 1 §3.2.3 (the `sta_done` admission-edge clear "evidenced across Block §0 / PSQ §2 / PSQ §3.0 / PSQ §3.7 in three different phrasing") was **overstated** on re-read:

- Block §0's rule is only the canonical **"CLEARED at the ADMISSION edge"** statement; the *extra* mentions in PSQ §2 / PSQ §3.0 / PSQ §3.7 all say the same thing and *do not* conflict (they only *state* where the clear edge is per-object, per Row). Rev. 1's "three incompatible Grammars" was too strong. **Downgraded to polish** — the rule is clean, and the one-way `tombstone` class the set already carries covers it.

### 3.6 Remaining cross-file MEDIUM and LOW items (kept from Rev. 1, some sharpened)

| # | Item | Where | Verdict after Pass 2 |
|---|---|---|---|
| **M4** | **`NSQSize` — no normative value or formula exists anywhere.** Strike confirmed at **Parent §3.6 rule 4 / §8 item 1 / Plan-set / Block §2.2 / §2.4 / §8–§10** — *nowhere* in the 15-file set carries a formula, a census row or a `constrains` for `NSQSize` — and the *tests whose subject it is* (`test_nsq_*`, `test_global_credits.py`, `test_capacity_injection.py`) reference a value whose derivation is *owed*, not held. | Block §2.2/§2.4; Parent §3.6; Parent §8 | **Unchanged — P0** (it is *the* sizing gap with a live test obligation pinned to a value that is unresolved). |
| **M5** | **`fu_real_complete`'s consolidated port shape**: `vec[W] of {valid, cluster_id, iq_local_id}` with `W = iq_completion_port_width, parameter, value TBD`. | Block §3.1 `fu_real_complete` row | **Unchanged — P0**. Also: **the parent's §1.2b W23 row (`LoadUnit → IQ`) states the same `fu_real_complete(tid, vec[W]: [...])` with `W = iq_completion_port_width` also TBD** — the set *doubles* the TBD across two home rows without a shared `W` declaration. |
| **M6** | **`storeList` sizing is stated in StoreSetCL §2 (`state_storeList` row, `VSQSize`-sized)** but lacks a Block §2.2 row (Block §2.2's capacity table does not carry `storeList`), contradicting Block §2's own preamble ("No `LSQv2_*` spec may define a local capacity/width constant; all reference this section"). | Block §2 preamble, §2.2; StoreSetCL §2 | **Stands — P1** (clean add to Block §2.2). |
| **M7** | **`DP_REGS`-style `can_allocate` on the LRQ FreeList**: `generation_hold` polls the *global* `free_count`, and `generation_alloc` commits with `state_fl_head += count` — the reference's `require(size % freeWidth == 0)` is Bind §2.6's (`LRQSize % free_width == 0`, asserted at the *block* level, not at the *callee* level). LQSupport §1.1 carries the **callee-side require** too (§1.1's `free` row — "the reference's `require(...)`"), but *neither file* binds the parity-level `LRQSize` value to the callee (the callee is generic and could be *parameterized* at `size` = `LRQSize` or `PSQSize` — both are % 4), so the same `require` appears once in a spec that also has a *block-level* copy of the same assertion. Two-camera redundancy. | LQSupport §1.1 `free` row; Block §2.6 last bullet | **P2 polish** — one *normative* home for the `require` is enough; today there are two. |
| **M8** | **Cross-file redundancy in the RAW `p0`-staging "must-not-drop" rule**: Raw §3.3's census `(...)` and Raw §2's `nuke_pipe.p0[]` row (the H16 "must have a home") both state a *depth-derived* rule — `P0Slots = (storeAddrPorts + VStoreAddrPorts) + DeferredFirePorts` — where the *paragraphs* differ in which of the three sites (STA / replay-re-fire / deferred) generates the census; Rev. 1 said the sites disagreed. Re-read: the *paragraphs* in Raw §3.3 do agree once the §20 G-37/G-36 amendments are applied; the *census* number (4 at parity, 4 at Minimal) is stated twice and agrees. | Raw §2 / §3.3 | **Resolved as fine — moved to §6** (no defect, just a restated census). |
| **M9** | **`raa_p0`'s "staged, never dropped" admission, tied to `RarP0Slots ≥ LoadPorts`** (Block §2.3's `RarP0Slots` row), is derived once in Block **§2.3 (the row is the one-width-home governing row)**. Raw §2's `rar_p0[]` depth row (`RarP0Slots ≥ LoadPorts`) **declares the same row as "the Block §2.3 home row; the one-call worst case..."** — declaratively consistent. Cross-checked; two homes for the *math*, one home for the *formula*. | Block §2.3; Raw §2 | **Fine** (the set's declared single home is Block §2.3; Raw §2 points to it, and the *restated* formula reads the same numbers). |

### 3.7 Same-cookie LOW items not counted above

- **(c1) RAW §3.3 #1's bypass spec** and **(c2) RAW §5** both trace the same *same-cycle bypass* story; they agree. Fine.
- **(d)** `Parent W9` / `RAW §1.3` / `RAW §3.4` — the `kind='raw_nuke'` enumeration (I14) is identical on both sides. Fine.
- **(e)** `RAR §1.2 resp[slot] = (alloc_id, violation)`; `RAW §1.2 resp[slot] = (alloc_id, nacked)`; `PSQ §1.2 resp[slot]` — three same-shape response triples, all correct and cross-cited. Fine.
- **(f)** The **`canWB`-propagation clock-time** (PSQ §3.4's "no backpressure, as before — now by construction") is stated identically at `PSQ §3.4` / `PSQ §6 test_retire_mark.py` / Block §6.4a step 4. Fine.

---

## 4. Self-containedness / Architecture soundness (consolidated with the "holes" Rev. 1 named)

Rev. 1 §2's 2.1–2.6 holes all survive Pass 2. Their status is below; two were **doubly confirmed** (see M4, M5).

| # | Item | Verdict after Pass 2 |
|---|---|---|
| **2.1 `NSQSize`** | Unchanged. Now **quadruply confirmed**: Block §2.2 (no row in the capacity table under that name), Block §2.4 (scaled config lists `NSQSize` = *parameter*), Parent §3.6 rule 4 ("no depth number may be cited"), Parent §8 ("re-derivation owed"). The **A/B test row in Parent §6 / TB §3 (`NSQ park ⇒ replay search`)** cites the value in its *assert* and passes only because the test is a *status* assert, not a *value* assert — which means the *behavioural* test that the spec claims (the A/B window) is currently not *decidable* from the set alone. | **P0, unchanged.** |
| **2.2 The ADR 0044 replay/search liveness proof** | Unchanged as an *undischarged* item; the set says so itself in three files (PSQ §3.6 deletion record, VSQ §0(d), Block §6.4a step 4). It is the **only** place in the whole set where a load-bearing correctness argument is *explicitly* marked "proof owed" with no subsequent paragraph of derivation. | **P0, unchanged.** |
| **2.3 Beat-bound "assumed — architect to confirm/derive"** (MergeBuffer §1.1 × 2) | Unchanged. Both rows still carry the "assumed, no in-set derivation located" caveat. | **P1, unchanged.** |
| **2.4 `W = iq_completion_port_width, TBD`** | Unchanged; now also duplicated at Parent §1.2b W23. | **P0, unchanged.** |

### 4.1 The architecture-floor finding

Rev. 1 §4 pinned the **store-visible-path reasoning** as the set's strongest piece; Pass 2 confirms that on three specific points:

- **PSQ §3.4's R1-amended retire gate (`executed` ∧ `cflow-resident` ∧ `raw_check_complete`)** — each of the three conjuncts is produced *by one writer only* (PSQ per-VSQ `sta_done` → `cflow-resident`, `raw_check_complete`), the `retire_ready` pointer (§14 G-3) is the parent's **fold** of those two — and the whole chain is *test-pinned* on behave of the `sta_done`-M1 relation to `pre-STA HOLDS` / `DRAINED LEAVES` / `EXCEPTING-AT-STA PASSES`. Clean.
- **The `M1` pre-STA vacuity argument** (`visibility` would otherwise pass a not-yet-translated store with `total_number_of_cflow = 0` and `raw_check_complete` vacuous-TRUE) is stated once in Block §0 and *argued* once in PSQ §1.2 ("the same vacuity defeats `retire_ready`, so the amended R1 gate also fires and the ROB head passes the store: both of R5's pillars fail on the same input"). Clean.
- **The cross-line scalar "two ordinary cflows"** (`nsLsElem = 2` / release `2 − psLsElem`; the drain "VSQ link-list order") is *argued* end-to-end at **StoreUnit §3.6**, cross-applies to **PSQ §3.5** and closes three `[g-*]` flags ([g-6], [g-12], F-62) by construction. Clean.

### 4.2 The two architecture-seam concerns (Rev. 1 §4, revisited)

Both survive the second pass; we restate them with the sharper evidence Pass 2 gave:

**(A) The store-replay / NSQ-replay chain after ADR 0044.** The load-side identity-carry is well-argued (`LRQ` houses the `lrq_idx`; `RAQ §3.3` `deq_not_block` is the load-side survivability; §20 G-48's **"VLQ entry is held on this same condition"** closes the *other half* of the "identity outlives the kill" invariant). The store-side mirror — `ADR §20 G-59`'s **"replay-free is a PSQ side free kind"** with `RAW`/`RAR` protected — is correctly stated at **PSQ §0 (0 occurrences of `stale_epoch`/`state_tlb_walk_epoch`)** and **RAR §3.4 note ("store replay touches no RAR state")**. However, the **objective liveness chain** is:

> a store replays ⇒ the PSQ's **search** finds the victim *in a window* `(W, psq_resv_ptr]` whose **retire mark is clear** ⇒ the victim replay-frees a run ⇒ a re-issue runs from the IQ NSQ ⇒ (some bloom) the retires clear ⇒ the credit pool grows again.

Under that chain, **two separate sub-arguments are *not* proven** (the set's own reading): (i) that the *search* **always** finds a *eligible* victim when the credit pool is exhausted but a drainable tail runs behind (the `eorn` debit/no-victim `self-replay` chain has no monotone bound), and (ii) that the **`eorn` debit/recovery loop** (saturating at zero, drain-pop-only recovery) is *self-limiting* rather than *oscillating* when replay-frees cost `psLsElem_latched − k` credits per replay. The set's own wording in `PSQ §3.6 / §3.0` is *"the replacement … is owed and undischarged"* — so the *review's own finding* is that this is not a "simplification", it is the **only** unproven architecture pillar.

**(B) A new, sharper architecture-seam concern** (N2, introduced by Pass 2) — see §5.

### 4.3 Architecture soundness — *clean* (the core is genuinely verified)

For the record, Pass 2 re-confirmed the *clean core* (the chain from `insert_load` → `VLQ` → `LoadUnit s0 (LRQ `generation_alloc`) → `RAR`/`RAW`/`PSQ forward_query` → s3 decision → `LRQ enqueue `replay/complete` → `RAW nuke` (squash + refetch)` is traceable **without a single insurmountable gap** once ADR-0044's NSQ/steer rules are assumed). This is the same set whose own reviewers (six-review P- family, R3 `F-17`'s bound statements) could not find a gap either — the review's *own* difficulty was finding one, and the three above are all the review found.

---

## 5. The new findings (N1–N9) introduced by Pass 2

Each is a *new* item, not a refinement of Rev. 1.

| # | Finding | Where | Severity |
|---|---|---|---|
| **N1** | Covered above in §3.2 (H2 — VectorLSQ §4 `uopNum` vs §3.2 #4). | VectorLSQ | HIGH |
| **N2** | **The LoadUnit §3.6 misaligned splice (line-crossing scalar load) s3 has *no row* in the §3.4 decision table.** LoadUnit §3.4 says "exactly one fate per pass ... the first matching row wins" and enumerates rows 1–5b/6; the *head side* of a line-crossing pair at s3 — data arrived, high side pending, `hold.frag0` latched (§3.6 #3) — matches **no row's head** (row 6 complete would fire the writeback, which §3.6 #3 forbids). The paragraph §3.6 #3 *describes* the hold (latching `hold.frag0` "instead of writing back") but the decision table has no `HOLD` row for a *head*-pass case (row 5b is the RAR-slot hold, not the splice hold). A reader following §3.4 will implement the head's completion; a reader following §3.6 will implement the hold. | LoadUnit §3.4 / §3.6 #3 | **HIGH** (both halves are load-bearing; the two statements diverge on the *head pass's* s3 outcome). |
| **N3** | **The `cflow_return_beat/fault `≤ LoadPorts` bound's only userName is TB §3's contrad Council; the *merge-buffer* `≤ LoadPorts` bound derived in first-pass Rev. 1 §2.3 is carried *only* in the "assumed" caveat.** This is a clean **C-A14 / D2 / LoadUnit §3.7** cross-reference with three voluntarily-named producers (LoadUnit / Raw / StoreUnit route the beat chain) — the *bound* is the "LoadPorts`= 3 at parity" *site-generating* count for the shared LoadUnit lanes, and a *3* at parity "one beat per cflow with K = `DcacheWritePorts` beats in flight within one VSQ entry" — but the *bound number is neither derived nor tested*; TB §3's cited §2 `carries a one-per-cycle serialization discipline that *implies* bound = per-lane ≤ 1, which would be its derivation, but the derivation is never spelled out in the set. | MergeBuffer §1.1 | **MEDIUM** (a bound with a caveat attached twice, never derived). |
| **N4** | **The `mdp_wakeup` `tid` leg at StoreSetCL §3.3 step 2 is *unspecified* on the CAM-miss emit path.** `mark_store_addr_ready(vsq_id)` fires with `vsq_id` only (the `ssid`/`storeSetHit` args were deleted by the 2026-10-07 ruling — this is fine). But §3.3 step 2 says the emit is **unconditional** ("a miss on step 1's CAM still emits"), and the *only* named tid source for the *hit* path is `SQ-Q29`'s LFST owner field ("read off that entry — its owner tid field"). On the **miss** path no LFST (nor `storeList`) entry exists, so **no tid source is named anywhere for the miss-path wakeup's `tid` field**. | StoreSetCL §3.3 steps 1–2, §8 item 3 | **MEDIUM** (a load-bearing W14 port edge whose `tid` is unspecified on a reachable path). |
| **N5** | **The LoadUnit §3.8 "dead-link into a to-be-deleted v1 file" hits:** §3.8 cites `LQCoreCL_SubBlock_Spec.md` §3.13 for the latency-range table (`ISS_LAT ∈ [1,3]`, `L1_HIT_LAT ∈ [1,3]`, `L2_HIT_LAT ∈ [4,20]`) as the *binding statement* of the shift-register depth-form `L1_HIT_LAT ≥ ISS_LAT` — but Block §8 *deletes* the v1 `LQCoreCL` file at cutover. The parity ranges that ARE the shift-depth contract, once the ADR §20 G-61 WAKE_LEAD resolution lands, live only in a file slated for deletion. | LoadUnit §3.8; Block §8 | **MEDIUM** (a normative cite that outlives its home under its own set's cutover rule). |
| **N6** | **The `create_vec_load.data` write has a *normative* writer/`WriteBack` consumer ambiguity** internal to one cell — this is H3 restated from the data-availability side. Pass 2 additionally checks the *consumer* side: **Block §3.5(b)'s `create_vec_load` signature says "`data` is `VLEN` bits in signature; on a clean vector completion its content is don't-care (reserved) — WriteBack performs no vector `rf_write` from this call"** — this *does* state signal-only, and the set's own consolidation note (undated 2026-10-26) does the same. But **MergeBuffer §3.2 #3's C-F04 paragraph is *not struck*, and TB §3's `create_vec_load` row additionally claims "`data` is don't-care (signal-only) — the completed `rf_write` path stays with WriteBack at N+1 on the scalar path"` — i.e., the *scalar* `lsq_execute_resp.ldout` bundle's N+1 WriteBack `rf_write` is ported at the vector row too (the TB's parenthetical). An implementer reading MergeBuffer §3.2 #3 alone builds a wrong port; an implementer reading Block §3.5(b)/the consolidation note builds the right one. | MergeBuffer §3.2 #3 ↔ Block §3.5(b) ↔ TB §3 | **HIGH** (this is H3; restated with the third site). |
| **N7** | **VectorLSQ §3.4's SEW≠EEW composition row mislabels the two cases** (`widening` gets `⌊e·EEW/SEW⌋`, `narrowing` gets `SEW elements [e·(EEW/SEW), ...)`). RVV *loads* are constrained to `EEW ≤ SEW` (TB §5 explicitly says "Narrowing loads do not exist in RVV; `EEW > SEW` on the load path is a hard assertion"); so the *narrowing* composition the row describes is dead *on the load path* (the only place the row applies), and its formula (`SEW elements [e·(EEW/SEW), (e+1)·(EEW/SEW))`) is the wrong direction for the case it describes. | VectorLSQ §3.4 SEW≠EEW bullet; TB §5 | **LOW** (unreachable-case text with a suspect formula and swapped direction labels — clean-up in the next spec pass). |
| **N8** | **The `scalar cross-line` STD routing vs I5/F6-4's ≤1-call/port/cycle**: Rev. 1 §4.7 raised the cross-line `write_data` routing; Pass 2 sharpened it to a **formally evidenced cross-port conflict**. `StoreUnit §3.3 #1` and `StoreUnit §6 test_std_chain_iteration.py` explicitly say *"a cross-line store issues two in the accept cycle"*; `PSQ §1.1 write_data`'s bound cell says *"**1 call per caller port** ⇒ `≤ storeDataPorts + VStoreDataPorts` calls/cycle (the aggregate this row's payload already states ...)"* — i.e., the aggregate form appears in the *right* half while the first clause (`1 call per caller port`) still stands. F6-4's multi-call/F6-4's "resolve by consolidating or by one port per lane" path is not spelled for this specific 2-within-one-lane case: the cross-line scalar pair is **two entries of ONE store uop**, both of which the STD accept handles in one cycle from one lane, and the set carries no arbiter, no lane-split and no vec-form `write_data` to resolve the conflict. | StoreUnit §3.3 #1 / §6 `test_std_chain_iteration.py` ↔ PSQ §1.1 `write_data` bound cell ↔ Block §0 I5/F6-4 | **MEDIUM** (the two explicit statements point in opposite directions; neither has a third rule that resolves them). |
| **N9** | **`Parent W6a`'s payload bound ("`≤ MaxFlowNum`") is no longer the cycle census; the set says so in LQSupport §1.1 / LRQ §3.8 (`k ≤ the generation width = MaxFlowNum = 16`; "the LoadPortscalar-instance case only"`). Rev. 1 flagged this; Pass 2 confirmed it is *correctly* reconciled** — *not* a finding. Moved to §6 (verified clean). Same-cookie for `LRQSize % free_width == 0`: 120 % 4 = 0, parity; 24 % 4 = 0, minimal ✓. | LQSupport §1.1 / LRQ §3.8 | ver. Clean. |

---

## 6. Verified-clean (Pass 2 findings that *removed* a Rev. 1 concern)

For the record, three Rev. 1 items were **resolved as fine** on Pass 2 and are listed here so the report does not overstate:

1. **The four-op admission conjunction reads the *positive* and the *negated* forms as conforming.** Parent §3.1 #2 vs Parent §3.6 rule 3's negation ("stall ⇔ ¬(own-head-empty ∨ fit) ∨ (avail < nsLsElem ∧ NSQ-full)") are a faithful De-Morgan pair of `VSQ-free ∧ (own-head-empty ∨ fit) ∧ (avail ≥ nsLsElem ∨ NSQ-free)`. Fine.
2. **The RAW P0 census (`storeAddrPorts + VStoreAddrPorts = 3`-site-1 + `DeferredFirePorts = 1`-site-3 = 4) agrees with `P0Slots` in Block §2.3 and Raw §2.** The site-1 argument that a *replayed* re-fire *counts in the same census class as the STA budget* is stated correctly at Raw §3.3. Fine.
3. **Parent W6a's `≤ MaxFlowNum` + the set's "≤ LoadPorts + 1"** (per LQSupport §1.1 C-D04) is a proper cross-referenced reconciliation, not a conflict. Fine.

---

## 7. Consolidated action list, ordered (Rev. 2)

| # | Action | Files | Priority |
|---|---|---|---|
| 1 | **Fix H1** — pick one of the `uop_drained` transports (the 2026-10-26 U-F03 scalar form is the *recently ruled* one; strike the vec text in Parent §1.2b W20 and VSQ §1.2, or the reverse). | Parent §1.2b W20; VSQ §1.2; Block §6.2 | **P0** |
| 2 | **Fix H2** — VectorLSQ §4's `#"uopNum is read through the payload's iq idx"` must be struck/edited to match §3.2 #4/U-F27's "no `uopNum` operand is consulted". | VectorLSQ §4 / §3.2 #4 | **P0** |
| 3 | **Fix H3** — strike (not post-script) MergeBuffer §3.2 #3's C-F04 paragraph, and align whatever *remains* of the `data` semantics against Block §3.5(b)'s signal-only wording. | MergeBuffer §3.2 #3 | **P0** |
| 4 | **Fix H4** — recount the W-row census in Parent §1.2b's preamble to 47 (or re-set the test's list to 46 and strike W34). | Parent §1.2b / §6 | **P0** |
| 5 | **Fix N2** — add a §3.4 decision-table row (or an explicit `hold` outcome column) for the *line-crossing head pass at s3* (the `hold.frag0` latch, no writeback), so LoadUnit §3.6 #3 has an owning row in the table it declares to be exhaustive. | LoadUnit §3.4 / §3.6 | **P0** |
| 6 | **Close the ADR-0044 liveness proof** — the set itself marks it owed; the three files' wording should be tightened from "owed" to a specific NB: either add the monotone measure (or a 1-page derivation inside PSQ §3.6), or register it as a `[g-*]` flag with an owner name. | PSQ §3.6, VSQ §0(d), Block §6.4a step 4 | **P0** |
| 7 | **Close `NSQSize`** — one Block §2.2 row (formula / parity / minimal values / census-mode binding). | Block §2.2; Parent §3.6 #4; TB §3 | **P0** |
| 8 | **State the IQ-completion-port width** (`W`) once; make the two TBD rows cite the same home. | Block §2 or §3.1; Parent §1.2b W23 | **P1** |
| 9 | **Derive or confirm the MergeBuffer beat/fault per-cycle bound** — the "assumed" caveat should convert to a derivation at Block §2.3 or MergeBuffer §1.1, and the "assumed" caveat strike. | MergeBuffer §1.1 (×2), Block §2.3 | **P1** |
| 10 | **Add the `storeList` `VSQSize` row to Block §2.2**, with StoreSetCL §2 citing it. | Block §2.2; StoreSetCL §2 | **P1** |
| 11 | **Single-home the block-level LRQ `generation_hold` require** — LQSupport §1.1's `free` row and Block §2.6's duplicated statement should point at one normative form. | LQSupport §1.1 / Block §2.6 | **P2** |
| 12 | **Name the `mdp_wakeup`'s `tid` source on the CAM-miss path** (N4). Or explicitly state it as unspecified-then-safe (spurious-benign; the wake's *field* carries no tid) and strike the "still the register's" note in StoreSetCL §8 item 3. | StoreSetCL §3.3 / §8 item 3 | **P1** |
| 13 | **Fix N5** — move the L1/L2 latency ranges from the deleted `LQCoreCL §3.13` cite into LoadUnit §3.8 directly (they are the binding depth contract, not a cite). | LoadUnit §3.8 | **P1** |
| 14 | **Fix N7** — delete or re-derive VectorLSQ §3.4's narrowing composition bullet (the load path hard-raises it at `alloc_slot`; TB §5 is the binding statement). | VectorLSQ §3.4 | **P2** |
| 15 | **Fix N8** — spell the F6-4 resolution for the cross-line scalar STD chain: one `write_data` call per *entry* from one BUF-side lane is a same-port call-count conflict; either state a multi-port arbiter, a serialization rule, or the vec-form `write_data`'s declare. | StoreUnit §3.3; PSQ §1.1; Block §0 I5/F6-4 | **P1** |
| 16 | **Single-home the RAW/P0-staging `test_raw_platform` census** (one rule, one row — the rest cite). | Raw §3.3/§2 | **P2** |
| 17 | **Single-home the `retire_ready` ≡ `visibility` fold** (Rev. 1 §3.1.1 stands). | Parent §3.4, PSQ §3.8, Block §0, VSQ | **P1** |
| 18 | **Single-home the six `psLsElem = 0` carve-out restatements** to PSQ §3.8's paragraph; the other files go cite-only (Rev. 1 §3.1.2 stands). | ~10 files | **P2** |
| 19 | **Single-home the `sq_snap` liveness-gate exemption** to VSQ §3.3b (Rev. 1 §3.1.3 stands). | RAW/LRQ/LoadUnit/StoreSet/RAR/VSQ | **P2** |
| 20 | **Collapse the "UnalignQueue is DELETED" + "ORB is struck" memorial narratives** to one tombstone block per structure (Rev. 1 §3.4.1/.2 stands). | ~18 sites | **P2** |
| 21 | **The `retire_walk`/`retire_ready` "enumerate `lq_idx` in the sequence of `add to Block §0 I19`'s list"** (Rev. 1 §3.1.4) — now a confirmed-clean single-home shape; Retire. | Block §0 I19 | **(no action)** |
| 22 | **VectorLSQ §3.3 #2's "the load-side `state_coalesce` record key is `(tid, entry_id, uop_idx)`" `uop_id`-mismatch...** — Pass 2 verified the wording matches Block §0's `uop_id := (entry_id, uop_idx)` and the `tid` prefix (SQ-Q19 SQ ruling, 2026-10-22). **Clean — no action.** | VectorLSQ §3.3 #2 | **(no action)** |

---

## 8. Reviewer's disclaimer

**Method recap.** Every quote pair in §3.2 is either (a) a verbatim quotation of a sentence in one of the 15 files, or (b) two files whose *normative form* of one rule differs as quoted. The reviewer did not read ADRs other than by the set's own inline citations, did not read any other reviewer's report, and did not read the DUT code. Where the set names an ADR as the ruling authority, the review maps the finding to the file that *should* carry the statement, not to the ADR.

**Scope note** — one methodological caveat: this review read only the LSQv2's *own* 15 files, not the DUT code, not the *TestbenchInjection* `code` files, and not the *ATER* `Block spec's §3.1 v1-frozen call surface`. If the set's own `Gate 2` census (`open_flag_census.py` / `applied_form_census.py` / `wrow_census.py`) yields a different count from Pass 2's (`§3.2`/`§6`), the review's numbers should be reconciled against the tool's official counts before acting on P1/P2 items.
