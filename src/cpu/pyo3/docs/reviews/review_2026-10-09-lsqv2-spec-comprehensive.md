# LSQv2 Spec Set — Comprehensive Review, 2026-10-09

**Reviewing.** The LSQv2 CL block-spec set: 15 `LSQv2_*` sub-block specs + `LSQv2_Block_Spec.md` in
`src/cpu/pyo3/docs/block_spec_cl/`, plus the amended v1 `DTLBProbeCL` and the three external
consumers (`IQ`, `ReadOperand`, `WriteBack`), against **ADR 0043** and the three LSQv2 plan-set docs.

**Corpus state.** Reviewed at tip `bf212dfa9d` (a docs-only advance from a parallel session). Last fix
pass: `1d3c55aaca`, which applied the 2026-10-08 five-review response and grilled G-1…G-22.

**Panels.** Six panels with disjoint scopes (ADR authority · parent tier · load side · store side ·
cross-file seams · plans/authority layer). All six reported or were covered directly: R1, R2, R3, R4,
R6 and R5b/R5c delivered; R5a died on a model error and its checks were done by the orchestrator
instead (noted where relevant).

**Method.** Every F1/F2 claim was re-verified against the corpus from the consumer side before being
accepted. Panel claims that did not survive verification are marked **REFUTED**; panel framing that
needed a correction is marked **CORRECTED**. Nothing here is taken on trust.

---

## 1. The headline

**The design changes in ADR 0043 and the plan set have been faithfully applied to the specs.** Panel R1
extracted all 402 `File §N` home tokens across the ADR, then checked each for (i) section existence
and (ii) presence of the ruling's actual mechanism at that section, over 18 files. **No §12–§19
mechanism is missing from the spec set.** The §12–§19 rulings — `R1–R4`, `R5/R6`, `G-1…G-13`,
`R1–R5`, the whole `[g-*]` grill, §18's three rulings and §19's two — are overwhelmingly applied at
their named homes, and the three §20 rulings a prior round found ruled-but-never-applied (`G-10`,
`G-11`, `G-12`) are now genuinely wired. Panel R6 independently confirmed the §7 v1→v2 delta-map
convention is sound across all 15 files, with no deleted v1 feature reappearing as live anywhere.

That is not the same as "the spec set is clean." **56 findings** are reported below: **7 F1** (defects
that block faithful implementation or are logical holes), **24 F2** (major consistency/clarity), and
**25 C1** (hygiene).

**The dominant shape is worth stating plainly**, because it changes what should be done about it.
These are not fresh architectural errors — no panel found a mechanism that should be designed
differently. They are a *systematic* failure mode: **a ruling lands at its named home, but a
consequence clause, a transport, or a scope condition is dropped.** The `Homes:` clause says
"applied"; the mechanism is half-wired. That is dangerous rather than merely untidy, because each one
surfaces only when an implementer tries to build it — which is why four of them were found only by
adversarial cross-file checking, and why the set's own verification gates did not catch any of them.

---

## 2. Why the "closed" verdicts were trusted, and why they should not have been

Two instrument findings frame everything else.

**2.1 — Only one of the three promised gates is mechanical.** ADR 0043's closing note rules that a
ruling is verified by "three mechanical gates": (i) a live-open-flag census, (ii) the W-row seam
matrix, and (iii) the unlisted-dependent search. Gate (iii) exists as a tool
(`tools/diag/homes_dependent_census.py`) and I ran it: it parses 45 §20 rulings, covers 19 spec
files, and reports `GATE 3 PASS / clean=45 with-unlisted=0`. Gates (i) and (ii) have **no tool** —
they were manual passes. That matters because gate (iii) validates the *checklist* while (i) and (ii)
validate the *specs*, and every F1/F2 seam defect in this review (the `line_idx` carrier, the RAW
`rob_idx`, the `free_store` trigger chain, the `execute_vec_store` payload, the PBMT transport) is a
W-row seam defect a working gate (ii) would have caught.

**2.2 — Gate (iii)'s scope is narrower than its PASS suggests.** Its parser matches only bullets
beginning `§20` (line 123 of the tool), so the 45 rulings it covers are all from §20. **Every
§12–§19 ruling has zero mechanical coverage.** The tool's own docstring records that an earlier
version "passed on a partial parse of 25 of 43 rulings." So the mechanical PASS says nothing about
whether §12–§19 rulings are applied at all — which is precisely the blind spot R1 filled by hand,
finding 14 checklist defects.

**2.3 — Gate (i)'s PASS is false.** `status.md:18` reports gate (i) as **"0 live open-markers"**, but
`DTLBProbeCL_SubBlock_Spec.md:229-231` carries a live open item ("Open — not decided by §20 G-6": the
`probe-skip decision` port and E3's `memory_type` on the VA-probe path). A false PASS on the gate
whose whole purpose is to stop exactly this is worse than the missing tool.

---

## 3. The seven F1 defects

Each is a mechanism that looks applied but is missing a half.

### F1-1 · The vector completion path delivers N early-completes for 1 compensation
**Where:** `LSQv2_LoadUnit_SubBlock_Spec.md:194`, `:160`, `:190`; `LSQv2_LoadQueueReplay_SubBlock_Spec.md:170`, `:13`, `:97`; `LSQv2_MergeBuffer_SubBlock_Spec.md:56`

On the vector path each cflow's s2 probe hit fires its own `fu_early_complete` and sets **that LRQ
entry's** `early_fired` bit — the write edge is `set_early_fired(tid, lrq_idxs ≤ LoadPorts)`, plural,
because a maximal multi-cflow uop sets several in one cycle. Q36's law is one compensating
`fu_real_complete` **per early, deduped by the LRQ entry**, at the cflow's final completion or kill,
and LRQ entries free per-cflow out of order. But LoadUnit §3.4 row 6 withholds `fu_real_complete`
from vector cflows and makes the MergeBuffer the "SOLE fire site of these three on the vector path" —
and the MB fires **once per uop**, at bitmap fill (Q40).

So an N-cflow vector uop whose cflows all probe-hit delivers **N earlys and 1 compensation**. N−1 IQ
entries are left with `early_fired ∧ ¬real_fired` and N−1 LRQ entries free with the debt still owed.
This is the H13 class ("IQ entry and scoreboard stayed pending forever") re-opened on the *completion*
path — the kill path was already fixed per-cflow, so the two paths key the same Q36 law at two
different granularities. `LoadUnit:160` states both halves in the same bullet, which is the
contradiction made visible.

**Fix:** pick one — (a) dedupe the vector early per uop; (b) have the MB's fire carry one compensation
per still-owed LRQ entry; or (c) declare `fu_early_complete` idempotent per IQ entry.

### F1-2 · The MergeBuffer's `g-V10` hard error fires on a legal NC/MMIO re-read
**Where:** `LSQv2_MergeBuffer_SubBlock_Spec.md:85`, `:223`, `:155`; consumers `LSQv2_LoadQueueReplay_SubBlock_Spec.md:21`, `LSQv2_LoadUnit_SubBlock_Spec.md:18`

The hard error rests on idempotence — a re-read of the same line returns the same bytes. But NC/MMIO
and device cflows are explicitly *in* the replay path, and their value is whatever the responder
returns, so a replayed NC cflow is a second read whose bytes may legitimately differ. The MergeBuffer
holds no `isCacheable`/`memory_type` discriminator to scope the raise. The gap is disclosed inline at
§3.1 #3 but **§8 asserts "No genuine open architect ruling remains in this file"** and its ten
tombstoned items do not include it. Either branch for an implementer is unsupported: raise on legal
code, or silently exempt all re-writes and destroy the invariant `g-V10` was ruled to make total.

### F1-3 · `line_idx`'s only stated writer is unformable — ADR §20 G-9's fix is half-applied
**Where:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:122` vs `:41`; `LSQv2_StoreUnit_SubBlock_Spec.md:68`, `:176`; `LSQv2_LSQParentCL_SubBlock_Spec.md:58`; test obligation at PSQ:312

ADR §20 M5/G-9 ruled "reuse the dead store-side `is_frag1` bit as the line index" to make a
cross-line scalar store's two translations distinguishable, and G-9 (iv) added the PSQ §2 `line_idx`
field. But PSQ §2 names exactly one writer for `line_idx` — the `write_addr` slot tuple — and that
tuple is authoritative set-wide (PSQ §1.1, adopted verbatim by StoreUnit §1.2 and the parent's W4) and
contains **no `is_frag1`/`line_idx` member**. Nor can the value be derived from `line_paddr`: a
Nacked/stale slot writes no address fields at all, and §3.9's re-issue is exactly the path that fires
from such a slot — so the re-issue's tag necessarily presents `is_frag1 = 0` for a high-line cflow and
`test_stale_nack.py`'s obligation cannot pass as wired.

Note that `alloc_tlb_txn(tid, vsq_id, is_frag1)` *does* carry the bit: the line index reaches the TLB
transaction slot's `tlb_hint` but never the PSQ entry's own field. The ruling is half-applied at its
named home because a consequence clause was dropped.

### F1-4 · The squash boundary's pair→key expansion has no producer, and is prohibited on the load side
**Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:81` (W21), `:119`, `:121`, `:122`, `:128`, `:135`; `LSQv2_Block_Spec.md:381`, `:389`; `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:21`, `:107`, `:58`

Six fan-out orders need a *resolved* key, not the pair: order 1 needs the boundary uop's VLQ
`alloc_pos`; orders 2, 3, 7b, 8, 8b need its **VSQ id**. The parent's preamble promises "that boundary
expanded once into the child's own key space" and never names the mechanism, producer, or state. It
holds no VLQ-position state and no store-side pair→id table (`state_pending_lq` is load-only), and
§1.2a's mesh — which the file itself calls "every cross-child read goes through the parent" — has **no
VSQ row at all**.

It is worse than an omission: **W21 explicitly prohibits the one load-side lookup that would do it** —
"no consumer performs a `(rob_idx, uop_idx)` lookup on the table" — and Block §3.5(a) twice says the
pending table is "the latch, **not a separate read surface**". Meanwhile the VSQ *does* export
`vsq_id_of(rob_idx, uop_idx)` and it is cited by **no** parent row. Each child names the parent, the
parent names nobody, and the two escape hatches are respectively prohibited by declaration and uncited.

An implementer must invent a resolver or add parent state the parent explicitly disclaims, and a wrong
guess mis-cancels — the defect class ADR §20 G-4 was ruled to close.

**The load-side instance, with a concrete consequence.** The VLQ's `boundary_pos` is the same defect
one order down: `alloc_pos` occurs in exactly three places in the 19-file corpus (two parent assertion
rows and the VLQ's own demand at `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:36`/`:107`/`:21`), and the
VLQ states plainly that it "resolves no pair itself". If nothing produces the position, the VLQ's
cancel-clear and enqueue-pointer rollback never happen, the parent's `LQ_R` exits on its own 3-cycle
count anyway, and every flushed load uop stays `allocated` — the VLQ fills and dispatch wedges
permanently at the first redirect that lands inside a load.
**Where:** `LSQv2_LQSupport_SubBlock_Spec.md:43`–`:45`, `:32`, `:153`; contradicted by `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:146` and `LSQv2_Block_Spec.md:64`

The invariant `credits == psq_free_list.free_entries + orb_free_list.free_entries` is asserted to hold
"after every event (admission reserve, STA release, entry alloc, drain free, cancel return)". At the
**admission reserve** — the first event listed — `reserve_credits(−nsLsElem)` decrements `free_credits`
while **no free-list slot moves** (PSQ entries are allocated at STA, one per cflow), so for the whole
dispatch→STA window the equality fails by the outstanding reservation. It fails a second time, in the
opposite direction, for ORB **data-only** entries, which take an ORB free-list slot with no credit
decrement — and the PSQ states exactly that ("`free_credits` therefore never conserves against ORB
*data-only* occupancy"). `free_entries` is also not a declared symbol in the file (§1.1 declares
`free_slot_cnt`/`valid_count`).

It is presented as the set's only machine-checkable credit/free-list relation and drives the TB's
`test_psq_orb_freelist.py`. **No correct implementation can pass it**, and the one leak direction it
exists to police is a different inequality it catches only when no reservation is outstanding. A
checkable invariant that is false on the happy path trains implementers to relax the assert.

### F1-5 · LQSupport's "ONE invariant" for credits vs the free lists is arithmetically false
**Where:** `LSQv2_LQSupport_SubBlock_Spec.md:43`–`:45`, `:32`, `:153`; contradicted by `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:146` and `LSQv2_Block_Spec.md:64`

The invariant `credits == psq_free_list.free_entries + orb_free_list.free_entries` is asserted to hold
"after every event (admission reserve, STA release, entry alloc, drain free, cancel return)". At the
**admission reserve** — the first event listed — `reserve_credits(−nsLsElem)` decrements `free_credits`
while **no free-list slot moves** (PSQ entries are allocated at STA, one per cflow), so for the whole
dispatch→STA window the equality fails by the outstanding reservation. It fails a second time, in the
opposite direction, for ORB **data-only** entries, which take an ORB free-list slot with no credit
decrement — and the PSQ states exactly that ("`free_credits` therefore never conserves against ORB
*data-only* occupancy"). `free_entries` is also not a declared symbol in the file (§1.1 declares
`free_slot_cnt`/`valid_count`).

It is presented as the set's only machine-checkable credit/free-list relation and drives the TB's
`test_psq_orb_freelist.py`. **No correct implementation can pass it**, and the one leak direction it
exists to police is a different inequality it catches only when no reservation is outstanding. A
checkable invariant that is false on the happy path trains implementers to relax the assert.

### F1-6 · The testbench's PBMT-override injector declares a value on a port with no such carrier
**Where:** `LSQv2_TestbenchInjection_Spec.md:53` vs `:124`; `LSQv2_Block_Spec.md:285`

Block §3.1's `translate_result` is exactly eight fields — `(tag, paddr, fault, l1_hit, l1_data,
memory_type, epoch, tlb_hint)` — with **no `pbmt`**, and the request carries none either. The TB's own
§4 #3 reproduces that eight-field list verbatim and has the responder compute
`memory_type = classify(paddr, pbmt)`. So §2's `pbmt_map` declares an injection surface whose data has
no transport: every Block §5.2 truth-table row needing `PBMT ≠ 0` ("PBMT ≠ 0 overrides PMA", the NC/IO
PBMT rows, "PBMT=NC over a device PMA region") is only constructible if the harness can deliver a
non-zero PBMT. The fallback — injecting `memory_type` directly — makes the harness supply the
classifier's *answer*, so the DUT's own precedence logic is never exercised and the test passes
vacuously; it also contradicts §4 #3's own rule that "the TB never re-implements classification".

### F1-7 · The latched `uopNum` formula drops Block §2.1's power-of-two requirement, breaking the LAST-uop test
**Where:** `LSQv2_VectorLSQ_SubBlock_Spec.md:70`, `:109`, `:115` vs `LSQv2_Block_Spec.md:157`

Block §2.1's row carries two qualifiers VectorLSQ §2 omits: the result is "**required to be a power of
two**", and the widening forms take `LMUL×2`. The latched `uopNum` is the block's only discriminator of
its central lifetime rule — "the instruction's LAST uop" is `uopIdx == uopNum − 1` — so if decode's
split count is the rounded or widening value, the LAST test names a `uopIdx` decode never emits: the
instruction record never frees and dispatch wedges, which is precisely the leak G-11 exists to
prevent. The claim that LAST is "declared, not undefined" rests on a latched value computed by a
formula that is not Block's.

---

## 4. The F2 findings, grouped by what kind of defect they are

### 4.1 W-row seam and payload defects (a producer and consumer disagree)
- **RAW's `store_addr_writeback` declares a `rob_idx` the PSQ-side fire sites cannot form** — RAW §1.1
  and the parent's W4b demand it verbatim, but RAW's own §3.4 removes it from `nuke_out` precisely
  because "a payload carrying them would be unformable at those sites"; `S.rob_idx` is read nowhere in
  RAW's P0–P3. Dead payload on a frozen interface.
- **`free_store`'s parent row is chained to trigger (a) only, re-opening a closed blocker.** ADR §20 M3
  gives the VSQ FREE/DEALLOC **two** triggers; StoreSetCL §3.4 #5 correctly fires on the event
  agnostic between them; but the parent's row 8b — the only surface reaching StoreSetCL — names only
  the W20 chain. A **zero-participation store** allocates no cflows, so no drain pop fires and no W20
  arrives: its `storeList` entry never leaves, the `vsq_id` recycles, and StoreSetCL §2 #2's uniqueness
  plus §3.3's `mark_store_addr_ready` CAM lookup re-break — the M11 defect ruled closed.
- **The parent's W2 omits `field_idx`/`chunk_idx` from `execute_vec_store`, and its own census test is
  blind to it.** Block §3.1 owns the census and states why the fields exist ("without them the
  Vector-STA cannot address a SEGMENT store's field group or an INDEXED-with-chunking store's chunk");
  StoreUnit §1.1 carries them; the parent's routing row does not. The parent's `test_wrow_census.py`
  enumerates the *short* payload, so the instrument written to catch payload drift passes it — and the
  TB stub is short by the same two fields, so every SEGMENT/INDEXED store vector test is
  unconstructable. Two of four addressing modes are uncomputable at the only stage that computes them.
- **`set_store_delivery_done`'s cited normative home does not declare it.** VectorLSQ names Block §3.6
  as its first home, but §3.6's free-interface enumeration lists `amo_old_value`, `vec_exec_context`,
  the publication table and the ORB/NSQ homes — not this interface; the only occurrence in the Block
  spec is `Block:41`'s definitional mention of `uop_id`. It is declared only at the parent's W19b, yet
  it is the sole carrier of `sta_acked`/`std_trigger_delivered` (which free `ls_insts[]`) and of the
  zero-participation store's vacuous completion.
- **LQSupport's false claim that the parent's W6a carries the struck `k ≤ LoadPorts` bound.** W6a
  carries the ruled `MaxFlowNum` form, and LQSupport:35 sends a future editor to read it as the
  superseded one. Block §7's R3 test obligation would pass a stream that a legal maximal-uop
  generation edge (k up to 16) fails.

### 4.2 Frontier, admission and sizing scope defects
- **`ls_insts_free` has no publication row and no mesh read surface, and its store-side scope is
  unruled.** The parent claims "the F-7 orphan inputs all have a publisher now" and publishes
  `mb_free_count` — the *other* term of the same load admission conjunction — with a named producer,
  but `ls_insts_free` is in neither the publication table nor the §1.2a mesh, so the third term of a
  conjunction the parent itself evaluates has no declared transport. Separately, ADR §20 G-17 rules the
  gate over a vector **instruction** and names three store-side homes that are empty of the term,
  while Block §0 I1 scopes it to a vector **load** uop. This is the still-live store half of what the
  last response registered as "`ls_insts_free` lives in exactly one place".
- **The parent's `st_addr_ready_frontier` consumer column re-routes `C_ST`/`C_SMF`/AMO-DRAIN.** Block
  assigns `C_MA`+`C_ST`'s residual half → `st_addr_ready`, `C_ST`/AMO-DRAIN → `drain`, `C_SMF` →
  `drain ∨ visibility`; the parent's row lists the three as `st_addr_ready` consumers with no
  qualifier, and its `drain_frontier` row lists the same three — naming both frontiers for one gate
  and disambiguating neither. The dropped qualifier is load-bearing: Block:80 states the split exists
  because a `C_SMF`/AMO-DRAIN reader routed through `st_addr_ready` clears up to 3 cycles (RAW P0–P3)
  early.
- **Block §0 I1's admission conjunction is not scoped to vector stores.** Read as the general rule the
  NSQ head-priority conjunct applies to scalar stores too, which the parent's scalar row contradicts
  and which breaks `bc_free_sq_entries`'s "`== 0 ⟺ rdy()` refuses one more scalar store" contract. The
  scoping is load-bearing and lives one tier away, in a PSQ parenthetical.
- **`MergeBufferSize ≥ uopNum_max` sizes a per-uop table with a per-instruction constant.** A slot is
  one per in-flight vector load uop across all instructions; `uopNum_max = 8` is per-instruction. §20
  struck exactly this pairing for `VecUopEntries`, and the MergeBuffer's own R5 bullet restates that
  strike — yet the floor survives here (and in ADR §11's "MB ≥ 8") with the same silent coincidence.
  It is a floor, so it cannot under-size the table (hence F2), but the derivation is invalid and the
  floor's real justification is nowhere stated.
- **The capacity/watermark knobs have no mechanism, timing or host.** `occupy_credits(k)`,
  `prefill_orb(m)` and `prefill_psq(n)` target state the file itself locates in other blocks
  (`free_credits` is the PSQ's own FF; the ORB resident set is PSQ-internal), and the file states only
  what they must not do. Three §6 test classes depend on them, so the harness half of the
  credit-shortfall conjunct and the conservation assertion's initial condition are undefined.

### 4.3 Unruled throughput and lifetime questions left unregistered
- **RAR's per-cycle query budget is self-declared a CONTRADICTION while §8 says "None".** The interface
  half (`reqs ≤ LoadPorts` = 3) admits three queries per cycle; the scan-cost half ("one full scan per
  cycle") admits one. RAW met the identical shape with a **ruled** mechanism (`nuke_pipe.p0[]` staging);
  RAR declares no equivalent. §3.4 explicitly forbids the reader from picking a side, yet §8 registers
  nothing, so the set's own live-debt instrument reports the file closed.
- **TestbenchInjection still asserts the pre-G-10 `level ≠ stale_epoch` re-arm rule.** ADR §20 G-10
  ruled the re-arm fires ON THE MARK and "the epoch compare is removed from the wake condition
  entirely"; the TB states the struck rule twice, and its carried-rulings header omits G-10. A harness
  file describing a DUT rule the real path cannot produce.
- **`alloc_store`'s optional `is_vector_uop?` has no carrier, and `xor_fold_hash` is unspecified.**

### 4.4 The ADR's own checklist and authority layer
- **The Status line's §20 inventory omits the entire 2026-10-08 grill batch.** It describes §20 as "the
  2026-10-07 six-review grill — eight rulings + two authority reconciliations" while §20 now holds 45
  bullets (M1–M6, 18 unnamed rulings, and `G-1`…`G-22`). A reader indexing the ADR from its header sees
  a 21-ruling record where 45 sit — and "the `[g-*]` grill, **all 36 open flags**" advertises an open
  queue §16–§18 closed, misrouting in both directions at once.
- **The `G-n` id space is double-booked and §20's own disambiguation ruling is stale.** ADR:232 declares
  "`G-n` = the §14 closure-review batch; `g-n` = the `[g-*]` grill" — and §20 then introduced a *third*
  family colliding with §14's on 13 ids (`G-3`, `G-9`, `G-13` and more are now each either of two
  different mechanisms). *Orchestrator spot-check: the spec layer is clean* — lowercase `g-10`/`g-13`
  and uppercase `G-13`/`G-10` (always marked SUPERSEDED) are used consistently — so this is an ADR-index
  defect, but one where a dropped `§20` qualifier picks a different mechanism.
- **§20 M1's and M3's `Homes:` clauses name homes the ruling never reached.** M1's five secondary homes
  show `sta_done` counts of 0/1/0/4-in-§2-3/5-in-§3.2-§8; M3's two-trigger rule landed at Block §6/§8,
  the parent's W20 and PSQ §3.5/§8 rather than the named Block §2/§3, Parent §1/§3, LRQ §0, RAW §7,
  StoreSetCL §1. This is the over-claimed-homes instrument failure — the same class that hid
  `G-10`/`G-11`/`G-12`.
- **Three §12 rulings name homes with no mechanism content or no such section.** §12 R2 names VLQ
  §1.1/§1.2 and StoreUnit §7, both with **zero** `free_credits` occurrences (orchestrator-verified);
  §12 R3 names Block §2.3, the *Ports* section, for a generation-allocation ruling; §14 G-3 names Block
  §2.6, where `retire_ready_frontier` occurs 0 times (Block uses the bare `retire_ready`).
- **§20's ORBSize ruling corrects a section the ADR does not have** ("§2.3"), on behalf of a sentence at
  ADR:31 that §20 itself already rewrote — while its own Homes clause notes there is no §2.3.
- **A derivation §20 explicitly WITHDRAWS survives live at ADR:130.** *CORRECTED from the panel's
  framing:* the spec side is already marked — `VSQ:141` carries "The former '128 vs 64 ⇒ 2× headroom'
  derivation is **WITHDRAWN** at §3.3b" — so only the ADR's own parenthetical needs striking.
- **The phantom `LRQ §3.10` citation survives at the ADR's own named home for the ruling that declared
  it phantom.** Block:586 (§7) still carries "Homes: LRQ §3.6/**§3.10**" while ADR §20 G-10 declares
  `LRQ §3.10` phantom and names Block §6.7/§7 as the home for the correction. The correction landed in
  the ADR's sentence but not in the file that sentence routes to.

### 4.5 The record layer (`status.md`, `CONTEXT.md`, the plan set)
- **`status.md`'s newest entry states the wrong §20 ruling count and id range** — "fourteen rulings,
  `G-1`…`G-14`" where the tree has 45 bullets and 21 `G-` rulings ending at `G-22`, hiding G-15…G-22
  from the board an implementer reads.
- **Gate (i)'s PASS is false** (see §2.3 above).
- **Plan-set Q7 is still OPEN with no owner, contradicted by the plan's own §0**, which already fixes the
  per-block path as the rule while §2 requires §6 to name test files under `pymtl3/o3-block-tests/LSQv2_*/`.
- **The census gate's register entries are mutually contradictory** — one says "RESOLVED — the
  instrument now exists and passes", the next two call the same gate untrustworthy and unhardened, and
  none records the measured run (45 rulings, `clean=45`, exit 0). The stale one is the entry introduced
  by the very commit that built the tool, never struck by the commit that hardened it.

---

## 5. The 25 C1 hygiene findings

All cheap to fix, all of a kind that misroutes a reader rather than breaking a mechanism. Grouped by
type, with every item named so none is lost:

**Phantom or drifted citations (4).** StoreUnit's `write_addr` row keeps the struck `Block §2.3` home;
the PSQ's own ADRs-carried header cites `§3.1a`, a section the file does not have (M1 ruled this exact
cite phantom for this file); ADR:129/130's line-anchored quotes are stale (`LRQ:94` is now the `rar_reg`
deletion tombstone, `VSQ:94` is now a §3.1 heading); parent W21's `Block:383` citation is anchor drift.

**`Homes:` clauses pointing at the wrong section (4).** G-14's and G-17's store-side entries point at
§7, the v1-Delta section, which carries none of the terms (`free_width`, `LsInstEntries`,
`ls_insts_free`); §14 G-3 names Block §2.6, where `retire_ready_frontier` occurs 0 times; §16 `g-L11`
names VSQ §0/§1.3, which declares itself a non-site; §14 G-1's premise "the PSQ has zero `rob_idx`
occurrences" is false — there are 3, all stating its absence.

**Naming seams (4).** The parent's W1 spells `alloc_store`'s key `sq_idx` against the callee's renamed
`vsq_id`; `uopIdx` on the dispatch port vs `uop_idx` on both execute ports, which meet inside one rule
(the LAST-uop free); `retire_ready_frontier` in four files against the bare `retire_ready` in the Block
that rules "one canonical symbol" at Block:624; `alloc_store`'s optional `is_vector_uop?` and
VectorLSQ's reservation-echo validation are each homed twice.

**Undeclared or ambiguous symbols (5).** `free_entries` in an invariant whose file declares
`free_slot_cnt`/`valid_count`; `XS`, never expanded anywhere in the corpus;
`prior_confirmed_this_cycle`; LQSupport's local constants against Block I2; `StoreSetEnable` with no
Block home.

**Stale authority statements (3).** An ADR-struck "masked-off flows occupy entries" still live and
unmarked at `spec-set:360`; `CONTEXT.md` calling `st_data_ready_vec` "a phantom — it exists in no spec"
when it occurs ~22 times across seven spec files; the record split's IQ-entry destination stated in
only 2 of the 7 load-side files.

**Small internal slips (4).** A duplicated `PAR-1` in the parent's §3.7 heading; the TB writing
`write_addr`'s slot as a list where §20 M6 ruled a tuple; `redirect(boundary, rob_idx, tid=0)` carrying
two boundary parameters with no stated relation; ADR:5 naming seven numbers while saying "six of them".

**One cross-boundary flag, honestly routed, whose target register is still stale (1).** StoreSetCL §8
correctly records that the `reviews/` consolidated gap register still lists `g-22`/`g-P7`/`g-P5`/
`g-dealloc-source`/`S1a` as open, while ADR:217 asserts "no §8 register presenting a ruled flag as
open." One of the two must be false, and the register pass was never run. Routed-but-unswept
cross-boundary flags are how the "§8 says OPEN while the body says RULED" class survives a wave.

---

## 6. What came back clean

This matters as much as the findings, because it tells the next round where not to look.

- **Fidelity to ADR 0043 and the plan set: confirmed.** No §12–§19 mechanism is missing; the §7
  delta-map convention is sound across all 15 files; no deleted v1 feature reappears as live text; the
  authority order is respected; the twelve `§15 R3` mis-cites are fixed; the external obligations
  (G-5/G-6/G-7/G-8) are authored.
- **Flag hygiene at the spec layer: genuinely clean.** Zero stale `STILL OPEN`/`TODO`/`FIXME`/`XXX`/
  `unresolved` markers across 17 files; no §8 register presents a ruled flag as open; the `UnalignQueue`
  false attestations are deleted; `Block:71` I8 correctly states its own unmet status.
- **Twenty `Homes:` references verified existing and mechanism-carrying**, including all of PSQ's §3.x
  homes, StoreUnit §3.1a, RAR §3.3, RAW §1.4 and the parent's whole §1.2/§3.2/§3.4/§3.6/§3.7 set.
- **Every Block §2 sizing identity recomputes at all four named tiers** (parity / scaled / VLEN=256 /
  VLEN=512), `ORBSize = PSQSize/4` holds with its liveness bound, and the four-mutator credit
  conservation closes arithmetically on every path traced — including the cancel third branch and the
  zero-participation release.
- **All four store-side frontiers are evaluable and agree with the parent's publication row by row**,
  with no vacuous-true universal over an empty set surviving anywhere (M1 applied at all five folds).
- **The load-side squash key is uniform** on `(rob_idx, uop_idx)` across LRQ/RAR/RAW/LoadUnit/
  MergeBuffer/VectorLSQ; the record split's three destinations are complete; the stale/TLBI path is
  complete; RAW's age operand is `vsq_id` everywhere with no `rob_idx`-keyed sibling.
- **The cflow delivery law (M6/M5/M3/G-9/G-2/G-3) is stated and non-contradictory at every named
  home**, the link list is threaded in arrival order, and the TLB transaction table and epoch rules
  are complete. `StoreSetCL`'s payload spelling, `storeList` keying and `mdp_wakeup` predicate all check
  out.

---

## 7. Recommended disposition

**Blocking, before any implementation round** (the seven F1s that make a mechanism unbuildable):
1. F1-1 (vector compensation) — pick one of the three fixes and state it; delete LoadUnit:160's
   contradictory half.
2. F1-4 (squash boundary, load and store halves) — one sentence naming the resolver, plus the VSQ mesh
   row. This one needs a *decision*, not an edit: either the parent latches a pair→key map at dispatch,
   or the orders cite `vsq_id_of` and a declared `state_pending_lq` scan. W21's prohibition must be
   re-scoped either way.
3. F1-3 (`line_idx`) and F1-6 (PBMT) — add the missing field to the payload, or mark the affected
   test obligations **not constructible** rather than constructible.
4. F1-5 (the credit invariant) and F1-7 (`uopNum`) — restate; neither is a design change.
5. F1-2 (MergeBuffer NC) — register the debt in §8 or add the discriminator.

**Then the record layer**, which is cheap and currently misroutes everyone: the ADR Status line and
§20 heading; the `G-n` standing rule; M1/M3/§12-R2/§12-R3's homes clauses; `status.md`'s ruling count,
gate-(i) claim and gate-register ambiguity; plan-set Q7.

**Then the W-row seam pass** as a batch, with the census test regenerated **from Block §3.1's port
rows** rather than from the parent's rows — that single change is what let the `execute_vec_store`
drift survive.

**One instrument fix worth prioritizing over any individual defect:** gates (i) and (ii) should become
tools like gate (iii). Five of this review's eight F1-hold-class defects and four of its F2s are seam
defects; the set has already paid for this class twice (the `G-10`/`G-11`/`G-12` ruled-but-never-applied
round, and this one). A W-row matrix that compares each parent row's payload against its callee's
declared signature would have caught them mechanically.
