# A9b — CLARITY and READER-LEVEL LOGICAL COHERENCE (the 15 `LSQv2_*.md`)

**Scope reviewed.** Reader-position clarity only — *could an implementer build this from the text, and is the
resulting hardware well-defined in every case?* No ADR was consulted; every judgement is made from the text
alone. Out of scope by assignment: self-containment mechanics (A9a) and ADR-mechanism fidelity (the eight
mechanism agents). Line numbers are from the current files.

**Method.** Read §0, §1 and the longest §3 of **eight** files closely — `Block`, `PhysicalStoreQueue`,
`LSQParentCL`, `VirtualStoreQueue`, `StoreUnit`, `LoadUnit`, `VectorLSQ`, `MergeBuffer`, `LoadQueueRAW` (nine) —
plus the focused deep checks the brief named (PSQ §3 numbered behaviours; LoadUnit §4 timing rows; VectorLSQ
§2/§3 `flowNum` + record; MergeBuffer §3 completion arbiter; the five frontiers across files). Swept all 15 with
`grep -n` for the archaeology markers, for each frontier name, and for the known duplicate-terminology pairs
(`uops[]`/`ls_insts[]`, `has_mask`, `is_frag1`, `st_data_ready_vec`/`data_ready`, `LqIdxW`/`LQIdxW`,
three-way/four-way). Skimmed (say so plainly): `LoadQueueRAR`, `LoadQueueReplay`, `LoadQueueRAW` §4–§8,
`StoreSetCL`, `LQSupport`, `TestbenchInjection`, `VirtualLoadQueue` — read §0 + §1 + the longest §3 only,
`grep`-only below that.

---

## 1. Per-file table

| File | Normative vs history separable? | Worst clarity problem (one line) | Depth |
|---|---|---|---|
| `LSQv2_Block_Spec.md` | **mixed** | `§0` line 56/175 and §3.6 line 388 still state `mask/has_mask` as the slot's shape, three lines away from `§0`/§7 statements that `has_mask` is DELETED | close |
| `LSQv2_LSQParentCL_SubBlock_Spec.md` | **mixed** | `:94` declares `state_free_sq[tid]` as a latched FF whose value §3.4/`:143` defines as a live combination of child counters; §8 `:281` buries 20 distinct rulings in one | close |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | **good→mixed** | the false rule and its retraction are separated correctly, but `:122` leaves "fault-resolved" as a bare adjective beside a completion payload that also carries the fault record | close |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | **good** | `mark_committed` arity is right here; cleanest file in the set | skim |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | **mixed** | `:161` **duplicates** `:164`'s `cflow-resident` definition with a conjunct that reads as a contradiction; `:172` self-labels `[g-R5-facts — CLOSED]` and then says "the parent W-row that carries the row is the parent spec's edit" — a live cross-file errand inside a closure note | close |
| `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | **mixed** | `:131`'s `C_FF` wake cell is a wall of struck/current pairs; four rows in §3.2 use "superseded"/"here" without a line the reader can act on | skim |
| `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | **good** | `:77` contradicts `:110` on where the age operand lives (see U-4) | close (§0–§4) |
| `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | **mixed** | §0 is a single 20-bullet "no re-litigation" wall in which 4 bullets are supersessions; `:17` is one 1210-char sentence | skim |
| `LSQv2_LoadUnit_SubBlock_Spec.md` | **mixed** | "alignment **three-way**" survives at `:298` next to the live **FOUR classes** at `:122`/`:126`/`:252` | close |
| `LSQv2_StoreUnit_SubBlock_Spec.md` | **mixed** | dead `credit_conservation_counter` cited as a TB obligation by PSQ §5 and not declared anywhere here or in the TB spec | close (§0–§3) |
| `LSQv2_MergeBuffer_SubBlock_Spec.md` | **good** | cleanest of the mechanism-dense files; only the `flow_fault` cross-family name (`:107`) and the conditional `entry_id`-filter soundness remain | close |
| `LSQv2_VectorLSQ_SubBlock_Spec.md` | **good** | `:144` re-admits the deleted `uops[]` per-uop key role in an explanation that reads as a live rule for the arm it does not cover | close |
| `LSQv2_StoreSetCL_SubBlock_Spec.md` | **mixed** | the `storeList` key has **two** contradictory declarations (`:15` sq_idx-space, `:30` vsq_id) in §0 alone | skim |
| `LSQv2_LQSupport_SubBlock_Spec.md` | **good** | `.md:91`/`:95`: "the five executable forms" then a fenced block with **four** items; `:78` `LqIdxW` vs Block's `LQIdxW` | skim |
| `LSQv2_TestbenchInjection_Spec.md` | **bad** | `:110`–`:113`: a stray `**` opens bold and the matching close is 4 lines later, so the five surfaces of the harness-completion pass sit inside an unterminated emphasis run — **all five are unreadable as normative text** | skim |

---

## 2. S1 findings (a reader would build the wrong thing / the text is not actionable)

### R-1 `flowNum(SEGMENT)` is stated twice, the two readings differ by a factor of `nf+1`, and the number the text tells you to raise on (`VLEN/EEW`) is the one that **overflows**
- **Where:** `LSQv2_VectorLSQ_SubBlock_Spec.md:81` (the `SEGMENT(nf)` row) vs `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:78`; the raise is `LSQv2_VectorLSQ_SubBlock_Spec.md:99`.
- **What the text says:** VectorLSQ's `SEGMENT(nf)` row gives `flowNum = VLEN/EEW` and states the pre-Gate-2 `(nf+1)·(VLEN/EEW)` is struck; VSQ's `entries[i].nsLsElem` row states "`flowNum(...)` for a vector store uop" — and the assertion at `:99` hard-raises when `nsLsElem ≠ flowNum`, i.e. when the field is **not** `VLEN/EEW`.
- **Consequence:** the number is invocable from a reader who never opens VectorLSQ's §2 — which is exactly the layer the "layered, one owner per rule" architecture claims to give — and the two layered readings differ by 1..8× on every `vlseg*.v`. VectorLSQ itself records that the larger value (`128`) "overflowed `NsLsElemW`/`ElemIdxW`" and "falsified Block §2.6's `PSQCredits ≥ MaxFlowNum`" — so `assert nsLsElem == flowNum(...)` is a rule whose left operand is bounded by 16 and whose right operand is 128 on a legal mode.
- **Fix:** restate `flowNum`'s vector formula at the point of use (VSQ §2's `nsLsElem` row, or the assertion itself) as `VLEN/EEW`, with `nf` explicitly excluded and a one-clause pointer to the "how `nf` is re-split across uops" mechanism home. Or drop the `== flowNum` equality and bound `nsLsElem ≤ MaxFlowNum` only.

### R-2 Four live sentences deny the store-side `is_frag1` LINE INDEX that M5 introduces — and the whole cross-line store's response demultiplexing rests on it
- **Where:** `LSQv2_Block_Spec.md:137` (live §2.1 note), `:695`, `:698` vs `LSQv2_Block_Spec.md:139`/`:653` and `LSQv2_StoreUnit_SubBlock_Spec.md:113`.
- **What the text says:** `:137` first sentence — "the LOAD side keeps its fragment-splice selector; the STORE side's bit is the cross-line LINE INDEX" — then, three sentences later, in the same live blockquote: "so there is no 'high side' pass to splice, and `StoreUnit §1.2`'s v1 `is_frag1` (the UnalignQueue high side) **has no producer and no consumer as a fragment discriminator**". `:695`/`:698` are live §8 rows (not struck) calling `is_frag1`'s store role "the `UnalignQueue`/high-side `is_frag1` model as live text" and "DELETED". `StoreUnit:113` is the operator.
- **Consequence:** an implementer reading `:137` first or `:695`/`:698` at all can wire the two cross-line `translate_req`s with `is_frag1 = 0` on both (as the **struck** v1 text literally said, which `StoreUnit:113` says was "self-contradictory") and lose the only discriminator between two responses that share one `idx`; `translate_result` carries no vaddr echo, so the two lines' PAs are then interchangeable.
- **Fix:** strike the "no producer and no consumer … as a fragment discriminator" clause from `:137` (it contradicts its own blockquote's first sentence), and correct `:695`/`:698` to "the UQ/high-side *mechanism* is deleted; the *bit* is kept and re-used as the line index (M5)".

### R-3 RAW's `sq_snap`/`rob_idx` mix-up is corrected in §2 and re-stated wrongly in §3.3
- **Where:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:77` vs `:110`.
- **What the text says:** `:77` — "`entries[i].lq_idx` / `sq_snap` / `lrq_idx` … VLQ position (debug) / **the release key AND the age operand**: **a VSQ id**". `:110` — "`need_check[i] = allocated[i] ∧ is_after(entries[i].sq_snap, S.vsq_id) ∧ …`". The two cannot both hold: a single field cannot be "the VLQ position (debug)" and "a VSQ id"; `:76` is explicit that `rob_idx` is "NOT the age operand".
- **Consequence:** an implementer who takes `:77`'s first reading stores the **VLQ position** in `sq_snap`, and then P0's age compare is between a VLQ id and a VSQ id — two counters that do not share a ring. Every "the store cflow is strictly older than the load's dispatch snapshot" decision is then arbitrary, i.e. missed and spurious violations both. This is also the only place where the §0 "the three ordering predicates are the set's ONLY definition" claim meets an id-space confusion.
- **Fix:** split `:77` into two rows/fields — `entries[i].sq_snap` = a VSQ id (release key + age operand); `entries[i].lq_idx` = the VLQ position (debug) — the way `:76` already splits `rob_idx`.

### R-4 "the five frontiers" vs the PSQ's definitional four, in the PSQ's own file
- **Where:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:52` (§1.2's export row), `:224`, `:231`.
- **What the text says:** `:52` lists "the **FIVE** VSQ-id prefix pointers (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, and the fifth `data_ready`; §3.8)" — but §3.8's own opening (`:224`) says "The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready` … (**A fifth sibling … is … enumerated with its producer/consumer at §1.2**)".
- **Consequence:** the reader is asked to build five pointers at one site and four at another with no statement of which structure folds `data_ready` (the parent does, per the parent's table). Instruments that count "the PSQ's frontier outputs" against §3.8's four will miss `data_ready`'s `dataValid` producer duty; instruments that count five against §1.2 will expect a fifth output the PSQ's §3.8 never describes as its own.
- **Fix:** make §3.8's list say five and give `data_ready` the same one-line producer statement the other four get, or make §1.2 say four-plus-a-parent-owned-sibling consistently with §3.8. One phrasing, both sites.

### R-5 `mark_committed` has three named arities in five files; no single reading satisfies all of them
- **Where:** `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:34` (callee: `(tid, marks: [(lq_idx, rob_idx)] ≤ LoadPorts + VLoadPorts)`), `LSQv2_LoadUnit_SubBlock_Spec.md:77` (producer: `(tid, lq_idx, rob_idx)`), `LSQv2_MergeBuffer_SubBlock_Spec.md:57` (producer: `(tid, [(lq_idx, rob_idx)])`), `LSQv2_LSQParentCL_SubBlock_Spec.md:59` (row: "VLQ `mark_committed(lq_idx)` scalar").
- **Consequence:** the call's **port count** is ambiguous (one call per completing uop vs. one call per cycle batching several uops), and LoadUnit's flat 3-tuple cannot be batched into VLQ's list-of-pairs without a payload shape it does not declare. LoadUnit's own bound (1 call/instance, plus the vector instances) versus VLQ's `≤ LoadPorts + VLoadPorts` cannot be reconciled from either text.
- **Fix:** adopt the VLQ-callee form set-wide and fix the two callers and the parent's W5 row to it (LoadUnit's scalar case is a one-element list).

### R-6 Six distinct rulings are carried by the same `[g-21]` id, and one of the six is a tombstone that explicitly releases an obligation
- **Where:** `LSQv2_Block_Spec.md:567` (frontier monotonicity, five frontiers), `LSQv2_LSQParentCL_SubBlock_Spec.md:281` (a single sentence covering `g-21` among 20 ids with **no file**), `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:357` ("`[g-21]` — STRUCK … the id is double-booked"), `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:300` **and** `:315` (one says "double-booked", one says "CLOSED … cross-ref only" — two dispositions in one file).
- **What the text says:** the only thing the set tells a reader about which file carries the obligation is the PSQ's "this file uses none of it" and the VSQ's "cross-ref only".
- **Consequence:** `test_frontier_monotone.py` — an obligation the Block spec calls load-bearing (it is the only proof obligation for the frontier advance/min-rule liveness argument) — has **no owner file**. An implementer who satisfies the PSQ and VSQ statements has satisfied a note about an id.
- **Fix:** one home sentence in Block §7 naming the test file's owner, and delete the id from the three cross-ref lists.

---

## 3. S2 findings

### R-7 PSQ `:161` duplicates `:164`'s definition of `cflow-resident` with an extra conjunct, and the two read as contradictory
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:161` — "`cflow-resident`: true ⟺ **`sta_done[vsq_id]`** ∧ every cflow linked to the VSQ entry holds a **real PSQ entry** (`allocated`, `ps_idx`-housed)"; `:164` — "… ∧ none stale/Nacked (§3.9 — a store cflow with no valid translation is not address-visible)". The `:164` conjunct is then restated at `:228` as "the fix for this row's former self-contradiction", i.e. the set already knows a residency-only reading is a bug — yet `:161`'s definition, which is the one a reader takes as the fact's definition, is residency-only. An implementer who keys `retire_ready` on `:161` lets a stale/Nacked cflow count as resident ⇒ an ORB-free hold is lost and the settle fires on a store with no valid translation. **Fix:** state the `¬stale ∧ ¬Nacked` conjunct in `:161`'s definition, and make `:228` cite it rather than announce it as a fix.

### R-8 `LOAD-ONLY` and `LINE INDEX` are both alive for `is_frag1` in Block and StoreUnit, and `StoreUnit:113`'s exploit doubles as the struck v1 rule
`LSQv2_Block_Spec.md:132` (widths table, live): "`is_frag1` is **LOAD-ONLY** as a *fragment-splice* selector (ADR §15 R4)". `StoreUnit:19` (live §0): "… `is_frag1` is load-only …" followed by "the store side's bit is the cross-line LINE INDEX". `StoreUnit:113` says the two requests share `idx` "and distinguished by the `is_frag1` LINE INDEX"; the *struck* v1 sentence Block:137 reports was "distinct `idx`" — i.e. the pre-fix text. This is R-2's sibling at finer grain: the reader cannot tell whether the store emits `is_frag1 ∈ {0,1}` or `is_frag1 = 0` on both. **Fix:** delete the bare "load-only" clause everywhere the LINE INDEX is live.

### R-9 Block's live text still gives the MergeBuffer slot `mask/has_mask`, and `:56`/`:388` name a §3.6 mechanism that does not exist
`LSQv2_Block_Spec.md:56` and `:175` state the slot as "per-element byte bitmap; `mask/has_mask` via `vec_exec_context`, §3.6"; `:388` — "the MergeBuffer slot gains mask/has_mask". MergeBuffer §2 (`:69`/`:70`) and its §7 strike table say `has_mask` is DELETED and replaced by a single `has_exec_context`. The MergeBuffer is the *authority* per its own §7, so the reader who follows Block's shape statement introduces a bit that MergeBuffer's tests throw on (`test_unmasked_uop.py` asserts "no field, no payload member, no writer"). `:56`'s citation "§3.6" for the mask is also wrong — Block §3.6 is the status-publication/internal-interface section, not the exec-context mechanism. **Fix:** three one-word deletions plus a correct §-citation.

### R-10 `storesInFlight` counts allocated cflow entries, but `free_credits` already returned both the reserve and the per-entry credit
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:178` — "`storesInFlight` counts **allocated cflow entries** outstanding — never reserved credits"; `:55` — "`stores_to_wb` (retired-not-drained), `storesInFlight` (**counts allocated cflow entries** …)". `:194` states the drain pop returns **one credit per entry** *and* that the pop fires the drained fact. So after STA's `nsLsElem − psLsElem` release, the entry contributes 1 outstanding cflow **and** still holds 1 owed credit — the two counters are proportional but not equal, and no text says what `storesInFlight` is *for* (its consumer is "status aggregation"). A reader cannot tell whether it is a diagnostic or an admission input. **Fix:** one clause naming the consumer and whether it is load-bearing for any gate.

### R-11 MergeBuffer's stale-arrival filter is sound only under a bound the file itself says is unproven and unlisted
`LSQv2_MergeBuffer_SubBlock_Spec.md:83` — the `entry_id` filter's sufficient condition is `max over live references of (allocation frontier − reference id) < VLQSize/2`, and the same paragraph says Block I19's enumeration "**does not list** `lq_idx`" and the span inequality "**has no construction guarantee stated anywhere**". The only other mitigation offered is "the Vector-LDU kill discipline already prevents post-squash arrivals". A late beat from a freed-then-reallocated **sibling** slot is reported as the exact corruption the filter exists to prevent, so an implementer must either add the generation bit (the alternative the file calls "preferred not to take") or accept a latent silent-corruption path. **Fix:** either add `lq_idx` to Block I19 and one sentence of the span argument, or adopt the generation bit here and strike the conditional.

### R-12 LSQParentCL §2 declares `state_free_sq[tid]` as a latched FF whose value the same file says is computed combinationally
`LSQv2_LSQParentCL_SubBlock_Spec.md:94` — "`state_free_lq[tid]` / `state_free_sq[tid]` | **FF int** | latched per-cycle snapshots of child free counts (read in `@update_once` for the backward bus — last cycle's committed values)"; the same row's own ruling then says "the backward bus publishes **`min(VSQ-free, floor(free_credits / 2))`** (§3.4)", and `:143` — "`bc_free_sq_entries[tid] = min(VSQ-free, floor(free_credits / 2))`". The §2 row declares the `state_free_sq` FF but the **value it is supposed to latch is defined as a combination of live child counters**; §3.4 quotes the formula on the *output* row, not the *state* row. A reader cannot tell whether `state_free_sq` is a stale snapshot (a cycle behind) or a rename of the combinational expression — and the "last cycle's committed values, correct for a backward bus" rationale is about the LQ half, which `:143` genuinely latches from `state_free_lq[tid]`, while the SQ half is not latched at all. **Fix:** state in §2 whether `state_free_sq` latches `min(VSQ-free, floor(free_credits/2))` or is dead, and make `:143` read whichever it is.

### R-13 PSQ's `reader_guard` — no per-reader clear, no reader identity, and one of its nine sites is not a read
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:88` — "set **by the PSQ** when a swap targets an entry with a **mid-flight reader** (the nine sites of §3.6) and **cleared by the PSQ** when that reader's cycle completes", declared a single bit (`state_psq[tid].reader_guard`). `:216` lists the nine sites: "(1) forward query, (2–5) RAW P0/P1/P2/P3, (6) `C_SMF` block_ref, (7) frontier advance, (8) drain comparator, (9) LFST walk". With one bit and no site id, a swap that stalls for a site-1 reader is indistinguishable from a site-3 stall, and nothing bounds how many sites can be mid-flight at once (RAW's P0–P3 pipeline means up to four of the same entry's readers can be in the pipe together). Site (7), "frontier advance", is not a read of the entry at all but the walk's *write* of the fact — so "reader" is doing double duty. **Fix:** make the guard a per-site (or per-site-class) bit with a stated clear edge per site; rename site (7) or move it out of the "reader" set.

### R-14 StoreSetCL's `storeList` key has two contradictory statements in §0
`LSQv2_StoreSetCL_SubBlock_Spec.md:15` — "v1's seqnum-keyed tables are re-keyed to **`sq_idx`/`rob_idx`**"; `:30` — "`storeList` = **`VSQSize`**-sized … **`vsq_id` = `sq_idx`; the field is vsq_id**". §3.2 #4 inserts `storeList` with `vsq_id` and §3.2 #0 resolves by `vsq_id`, so the body agrees with `:30`; `:15`'s "`sq_idx`/`rob_idx`" reading would key a table of one-row-per-in-flight-store-uop on the instruction's `rob_idx` — the exact D-1=B collision the rest of the set's §0 warns about. **Fix:** strike the `rob_idx` half of `:15`.

### R-15 `free_store(tid, vsq_id)` — the second removal edge for `storeList` — has no port row and no producer row
`LSQv2_StoreSetCL_SubBlock_Spec.md:132` #5 makes `storeList`'s removal a **two-edged** rule and says the transport is "SETTLED (ADR §16/§17)"; §1's interface tables do not carry `free_store`, and the sweep of the parent's W-table and the VSQ's §1.2 shows no `free_store` row (the VSQ's §1.2 carries `uop_drained` to *its own* step 1a). An implementer builds the drain-edge removal against an unnamed wire. **Fix:** either declare the port in §1.2 with its caller row, or state that it is an internal consequence of `uop_drained` routed to StoreSetCL and add the parent row.

### R-16 Block's `ls_insts[]` dispatch gate is stated in §2.6 only, while the file that holds the record gives no admission term
`LSQv2_Block_Spec.md:238` — "**`ls_insts[]`'s bound is GATED at dispatch …** a vector load uop's admission requires `remaining = depth − popcount(valid) ≥ 1` for its instruction"; `LSQv2_VectorLSQ_SubBlock_Spec.md:100` #2 states the load admission conjunction as "`mb_free_count` … a load uop reserves its VLQ entry AND its MB slot at dispatch" — with no record-slot term, and VectorLSQ §2 (`:70`) says the record's depth is open with no equality. **Fix:** add the `ls_insts[]`-free term to VectorLSQ §3.1 #2 (and the parent's admission conjunction), or state at Block that the gate is evaluated by dispatch from the `popcount` the record exports.

### R-17 PSQ §5 cites `credit_conservation_counter` as the TB's proof of the credit invariant; no file declares it
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:272` — "asserted by the TB's `credit_conservation_counter`"; a set-wide grep finds the token **only** in PSQ §5 and in `TestbenchInjection:110`–`:113`, where the harness-completion note says only "the after-the-fact `credit_conservation_counter` sampler existed" — i.e. it is named as a thing that *did* exist, not declared as an obligation, and it is inside the unterminated-bold region (U-5). `TestbenchInjection` §6's test table does not name it. **Fix:** declare the sampler in TestbenchInjection §4/§6 with a test row, or strike the reference from PSQ §5.

### R-18 StoreUnit's own §3.1 uses "three-way" for the classification LoadUnit's F-63 fix made four-way, and one class has no input
`LSQv2_StoreUnit_SubBlock_Spec.md:112` — "**Alignment three-way (scalar + vector, ADR 0043 §7 + ADR §15 R4)**" with sub-items a/b/c; `:111` — "…the alignment three-way…"; `:19` — "…the s0 alignment three-way **+ the vector term**"; `:35` — "alignment three-way **+ the vector term** (§3.1 #1b)". LoadUnit:122 explicitly rules the old three-way wrong ("the former 'three-way' wrongly folded a class into `aligned`, and §3.1 #6 exists to give it independent semantics") and uses FOUR classes; LoadUnit:298 lists the four-way as a fixed defect. **Consequence:** a reader implementing StoreUnit cannot tell whether the store path's "vector term" (c) is the vector-*unaligned* raise or the vector-*misaligned* raise, because the partition says (a) aligned, (b) line-crossing, (c) vector — with "in-line misaligned" folded into (a), the exact fold F-63 rules out. **Fix:** adopt LoadUnit's (a)–(d) names in StoreUnit §3.1/§0/§1.0, and say explicitly whether the store's in-line-misaligned class shares (b)'s bank-map path or (a)'s.

### R-19 The PSQ's drained fact goes to the VSQ's FREE step but is *read* one row earlier by the VSQ's `sq_free` conjunction
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:57` — "**The drained fact feeds the VSQ FREE, not the VSQ retire** (§3.5's … condition is the VSQ entry's **free/dealloc** event)"; `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:104` — "For this class the fired condition IS the free condition" (trigger (a) is the `uop_drained` **edge**, so no read is needed). But `LSQv2_Dispatch…`-side admission is stated as `VSQ-free ∧ …` and VSQ §3.1's admission NACKs on `free_count_reg` — a *count*, whose producer is `vsq_free`. So the count is fed by the edge while the row above it is declared read by the driver. The two are compatible only if `vsq_free` is a count driven by the edge, which no sentence says. **Fix:** one sentence: "`vsq_free` is the count incremented by the FREE/DEALLOC step's edge; the driver reads the count, never the per-entry condition."

---

## 4. The ranked implementer's-cost list (≤12)

1. `LSQv2_VectorLSQ_SubBlock_Spec.md:81` + `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:78` — `flowNum(SEGMENT)` has two readings differing by `(nf+1)`, and the layered (VSQ) reading makes `assert nsLsElem == flowNum(...)` fire on every legal segment. **Fix:** restate the formula at VSQ's use site and add `nf`'s exclusion clause. *(S1)*
2. `LSQv2_Block_Spec.md:137`/`:695`/`:698` vs `:139`/`:653`, `LSQv2_StoreUnit_SubBlock_Spec.md:113` — four live sentences still say the store's `is_frag1` has no producer/consumer; the cross-line store's response demux depends on it. **Fix:** strike the "no producer and no consumer" clause and correct the two §8 rows. *(S1)*
3. `LSQv2_LoadQueueRAW_SubBlock_Spec.md:77` vs `:110` — `sq_snap` is declared "the VLQ position (debug)" and "a VSQ id" in the same cell; P0's age compare is a mixed-ring compare if the first reading is taken. **Fix:** split into two fields. *(S1)*
4. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:161` vs `:164`/`:228` — `cflow-resident` is defined twice, once without the `¬stale ∧ ¬Nacked` conjunct the file itself calls the fix for "this row's former self-contradiction". **Fix:** one definition. *(S2)*
5. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:52` vs `:224` — five frontiers vs four in one file. **Fix:** one count, one producer statement per pointer. *(S1)*
6. `LSQv2_LoadUnit_SubBlock_Spec.md:298` vs `:122`/`:126`/`:252`, `LSQv2_StoreUnit_SubBlock_Spec.md:112` — "alignment three-way" is live in two files while the four-class fix is live in one; the store's in-line-misaligned input is unstated. **Fix:** adopt (a)–(d) set-wide. *(S2)*
7. `LSQv2_Block_Spec.md:56`/`:175`/`:388` — live text still gives the MB slot `mask/has_mask` and cites a §3.6 that does not hold it. **Fix:** three deletions + a correct citation. *(S2)*
8. `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:34` / `LSQv2_LoadUnit_SubBlock_Spec.md:77` / `LSQv2_LSQParentCL_SubBlock_Spec.md:59` — three `mark_committed` arities. **Fix:** adopt the callee's list form. *(S1)*
9. `LSQv2_MergeBuffer_SubBlock_Spec.md:83` — the `entry_id` filter is conditionally sound under an unstated, unlisted ring-distance bound. **Fix:** adopt the generation bit or land the bound. *(S2)*
10. `LSQv2_LSQParentCL_SubBlock_Spec.md:94` vs `:143` — `state_free_sq[tid]` is declared a latched FF but its value is defined as a live combination of child counters. **Fix:** say which it is. *(S2)*
11. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:172` / `:88` — a closure note that hands back a cross-file errand, and a `reader_guard` bit with no per-reader identity or clear edge. **Fix:** close the errand; make the guard per-site. *(S2)*
12. `LSQv2_StoreSetCL_SubBlock_Spec.md:15` vs `:30`; `:132` #5 — `storeList`'s key stated twice incompatibly, and its second removal edge has no port. **Fix:** strike the `rob_idx` half of `:15`; declare `free_store`. *(S2)*

---

## 5. Unparseable / referent-less sentences (one line each)

- **U-1** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:167` — "**It is the `nsLs…`**" — the sentence stops mid-token; no continuation anywhere in the file.
- **U-2** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:180` — "this is what makes `retire_ready`, so the amended R1 gate also fires and the ROB head passes the store" — "makes `retire_ready`" has no verb phrase; the intended "makes `retire_ready` [vacuously true]" is only recoverable from the next clause.
- **U-3** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:122` — "**`executed`** — the entry's own bit (fault-resolved — R1's executed-gate …)" — the appositive attaches `fault-resolved` to a **bit**, while VSQ §1.1's `set_executed` payload separately carries `fault: none | (faulting-cflow id, elem, FaultInfo)`; a reader cannot tell whether "executed" means "completed" or "completed-without-a-fault". The same adjective recurs at Block:67 and VSQ:15.
- **U-4** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:77` — the cell's slash-list binds "VLQ position (debug)" and "a VSQ id" to the same three field names; no antecedent tells the reader which name gets which.
- **U-5** `LSQv2_TestbenchInjection_Spec.md:110`–`:113` — a `**` opened in "Harness-completion pass (the five missing injection surfaces …)" is never closed, so the next four lines (including two whole obligation sentences) render inside an open emphasis run; the five "surfaces below are OBLIGATIONS OF THIS FILE" are unusable as text.
- **U-6** `LSQv2_MergeBuffer_SubBlock_Spec.md:69` — "**The consequence the flag's absence had hidden:** before this ruling the `vm = 1` cell was open …" — "the flag's absence" has no referent in the paragraph; from the file alone the reader must reconstruct that it means `has_mask`'s deletion.
- **U-7** `LSQv2_Block_Spec.md:19`/`:21` vs `:153`/`:154` — `numLsElem` (superseded register-allocation vocabulary) and `numLsElem` (the §2.1 per-uop flow count) are both live, unmarked as distinct namespaces; `LSQv2_Block_Spec.md:82` uses `LqIdxW` where §2's width table declares `LQIdxW`.
- **U-8** `LSQv2_LSQParentCL_SubBlock_Spec.md:281` — "[g-4 / g-V3 / g-22 / S1a / g-frag1 / g-testplan / g-P9 / g-18 / g-17 / g-19b / g-V6…g-V10 / g-L12 / g-L14 / g-cc-split / g-21] — RULED in ADR §16/§17 (**CLOSED**), each with **no …**" — 20 ids, one disposition, and (per R-6) at least one of them is not closed by that ruling.
- **U-9** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:196` vs `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:132` — PSQ says a placeholder's free condition is "vacuously satisfied" and is the VSQ's own edge; VSQ says the same free "COINCIDES with the retire" — "vacuous" and "coincides" are different claims about whether a condition was evaluated.
- **U-10** `LSQv2_VectorLSQ_SubBlock_Spec.md:144` — "…(the per-uop state that needs it is the IQ's)" — a trailing possessive whose antecedent is three clauses back; the sentence's subject ("the record state commits at `@update_ff`") is not the thing that owns the `entry_id`.

---

## 6. Tally and coverage

**Findings:** S1 **6** (R-1…R-6), S2 **13** (R-7…R-19), S3/unparseable **10** (U-1…U-10) plus the marker-hygiene items below.

**One self-correction.** An earlier draft of R-12 asserted that LSQParentCL `:117` declared `state_free_lq`/`state_free_sq` "derived (no FF — deleted)". `:117` is the §3.2 heading; no such sentence exists in the file (`grep 'no FF'` = 0). The finding has been re-derived from the text that does exist (`:94` vs `:143`) and the claim withdrawn.

**Marker hygiene (S3, list):** `LSQv2_Block_Spec.md:592`, `:593`, `:595` have unbalanced `**`/`` ` `` counts in 2.8–3.1 KB lines; `PhysicalStoreQueue:9`, `:138`, `:172`, `:185`, `:212`, `StoreUnit:53`, `:66`, `:70`, `:92`, `:135`, `LSQParentCL:50`, `:258`, `VectorLSQ:70` likewise. `TestbenchInjection:110`–`:113` is the only one with a *semantic* consequence (U-5). The `[g-*]` id namespace is double-booked at least twice (`g-21` in six places incl. two dispositions inside VSQ alone; `g-22` claimed by both StoreSetCL and PSQ §3.6's `[PSQ-17 / [g-22]]` renumber note).

**Deep-check verdicts as asked:**
- **PSQ §3's numbered behaviours** (`:120`–`:243`): coherent and orderable as a procedure — §3.0 credit accounting, §3.1 STA, §3.2 STD, §3.3 forwarding, §3.4 the retire mark, §3.5 drain, §3.6 ORB, §3.7 redirect, §3.8 frontiers, §3.9 TLBI/Nack; every state §3.5 touches is declared in §2; the unhandled corners are R-7 (the double `cflow-resident` definition) and R-13 (the guard), not an ordering gap. The §3.4 three-case paragraph (PRE-STA / DRAINED / EXCEPTING-AT-STA) is genuinely well-ordered and worth preserving as the set's model of how to separate a rule from its history.
- **LoadUnit §4 (Timing)**: it is a **latency table, not the row-numbered state machine the brief expected** — the row-numbered machine is §3.4's decision table (`:152`–`:160`), and the brief's "§4 rows" resolves to that. Rows 1–6 are reachable (row 5's park via §3.5, row 6's completion via §3.3 row 2's `hit`), the struck 6b is correctly struck and retained as history, and every row's state is in §2 — with one caveat: row 3's `block_ref` is typed "(a VSQ id)" at §3.4 but RAW §3.2's `block_ref` row (`LSQv2_LoadQueueRAW…:83`) allows "the load's own `sq_snap`" for `C_ST`, which is the same type, and RLQ §3.2's `C_MA` row allows `mdp_wakeup-hit` — so `block_ref`'s domain is not stated once, it is stated three ways across the three consumer tables.
- **VectorLSQ §2/§3 (`flowNum` + record)**: the record's every field has a stated writer and reader (§2's `ls_insts[]` row lists the free condition; §3.1–§3.6 name the readers), and the `uops[]`→`ls_insts[]` split is the most carefully-separated normative/history boundary in the set. The flow count is **not** computable from this file alone (R-1).
- **MergeBuffer §3 (completion arbiter)**: implementable and terminating — the candidate set is `complete_pending` slots, the key `(rob_idx, entry_id)` is a total order over them, squash and fire both remove candidates, and §3.2 #6 states the progress argument (the oldest candidate is selected in ≤ its rank cycles, no starvation by younger completions). The one gap: a `complete_pending` slot counts as occupied for `mb_free_count` (`:96`), so a stalled arbiter back-pressures dispatch — accepted and recorded as a cost, correctly. No unhandled corner found beyond R-11's conditional filter soundness.
- **The five frontiers across files**: the **monotonicity law is derivable and consistent** at reader level — `st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready` are all "the oldest VSQ entry not yet X", all VSQ-id prefix pointers, all re-based by the I19 min-rule on squash, and the settled-escape (`live ∧ ¬settled` for `retire_ready`/`data_ready`, `¬drained` for `visibility`) is stated in each file that defines one. The one derivation a reader would get **wrong** from the file they happen to open is `data_ready`: opening the PSQ (R-4) yields four frontiers and no definition of the fifth.

**Files read closely (9):** Block, LSQParentCL, VirtualStoreQueue, PhysicalStoreQueue, LoadUnit, StoreUnit, MergeBuffer, VectorLSQ, LoadQueueRAW (§0–§4).
**Files skimmed (6):** VirtualLoadQueue, LoadQueueReplay, LoadQueueRAR, StoreSetCL, LQSupport, TestbenchInjection (§0 + §1 + longest §3 + `grep`).

**Flags for the architect (spec gaps, not clarity):**
1. `ls_insts[]`'s depth is an open parameterization item (Block:177/`:195`/`:238`) with a gate term but no value — and the gate term is stated only in Block (R-16).
2. The `lq_idx` ring-distance bound needed by MergeBuffer's stale-arrival filter is explicitly not in Block I19 and not constructed anywhere (R-11).
3. `[g-21]` (the frontier-monotonicity proof obligation) has no owner file across five files that mention it (R-6).
