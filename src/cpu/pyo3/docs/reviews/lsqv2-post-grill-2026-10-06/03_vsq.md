# VSQ family review — LSQv2 spec set (2026-10-06, post-grill)

**Files reviewed:** `block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (283 lines, read in full).
Cross-read read-only for citation/claim checking: `LSQv2_Block_Spec.md` (720), `LSQv2_LSQParentCL_SubBlock_Spec.md` (275),
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (328), `LSQv2_StoreUnit_SubBlock_Spec.md` (301),
`LSQv2_VectorLSQ_SubBlock_Spec.md` (235), `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (217).

**Authority read:** `superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` **§1–§19 in full**
(incl. §12 R1–R4, §13 R5/R6 + the liveness invariant, §14 G-1…G-13 **and the G-1/G-3/G-10/G-12 amendments + the R4/R3
amendments**, §15 R1–R5, §16, §17, §18, §19) · `superpowers/o3_execute/CONTEXT.md` (sq_snap / retire_ready /
uop_drained / barrier_processed / placeholder records) · `adr/0041` (Status + the §10 partial-supersession note) ·
`adr/0042` (half-range rule, `:82/:107`) · `.qoder/skills/pyo3-debug/IMPORTANT.md` · claims read as claims:
`reviews/fixlog_2026-10-06-grill-S-vsq.md`, `fixlog_2026-10-06-grill-final-two.md`,
`fixlog_2026-10-06-fixpass-S-store.md`, `fixlog_2026-10-06-textpass-S-store.md`,
`reviews/lsqv2-comprehensive-review-2026-10-06/02_store.md` · `plans/2026-10-03-plan-set-lsq-v2-refinement.md` §1/§5/§6.

## Verdict

**FAITHFULNESS — good but with two ruled-but-unsatisfied mechanisms and two ruled items that the file still calls open.**
Every §12/§13/§14/§15/§16/§17 ruling that touches this family has a named home here and is stated with the ruled content
(R4's retire/free split, the G-3 carrier + its settled escape, the R4 AMENDMENT's ring bound, G-1's vacuous disjunct,
§15 R1's credit move, g-P5's edge, g-13, g-11, g-L11's count). Two rulings are **not** satisfied by the text that cites
them: ADR §19 `g-10` and ADR §19 `g-7` are applied at §1.1/§3.6 but the file's §8 open-item list (and its §0 census)
still declares both **STILL OPEN**. The g-P5 FREE source is faithful for entries that have cflows and **unimplementable
for the ones that do not** (§3.6 #4 says the pop does not exist).

**SUPERSESSION — the retired terms are genuinely gone from this file; the near-miss residue is wording, not state.**
`UnalignQueue`/`uq_pending`/`xhold`/`paddr2`/`memory_type2`/`st_data_ready_vec`/`set_can_wb_range`/`reg_offset`/
`numLsElem`/`is_fence_store`/`rar_reg` as a member/`sc_released`/`non_spec_release` as a field/`req_num`/
`entry_end_sq_idx`/`phys_enq_ptr`/`state_deq_ptr` — zero live uses (all hits are strike/tombstone notes). Two
mechanical-edit residues are live: §4.1 2a + §4.2 still schedule the FREE step on "the PSQ **drained fact** … is set"
after §1.2/§3.2 superseded that combinational read with the `uop_drained` **edge**; and §7's coverage row still says
"§1.3 (frontier-facts row: **four** pointers)" after the five-frontier correction. The `[g-11]`/`g-L13` census claims
("`grep … here = 0`", "appears only in this note") are falsified by the file's own text.

**CONSISTENCY — three real divergences.** (i) §1.2 says the pointer form "forecloses a direct PSQ→VSQ free-internal
interface (not adopted)" and the next two rows instruct exactly that direct read, which §6 then asserts does not happen.
(ii) `allValid` is used as a per-store-uop property while Block §0 defines it as the PSQ **cflow** flag
`addrValid ∧ dataValid`. (iii) `[g-14]` is declared STILL OPEN here and CLOSED in the PSQ for the same ruling.

**SELF-CONTAINMENT — the family's weakest question.** `entries[i].fault` has no inbound port and no defined content, so
the ruled g-13 trap computation (`elem`, hence `vstart`) has no input path; `vsq_free = VSQSize − valid_entries` names a
quantity that is not in §2 and whose two candidate derivations disagree after a cancel; `set_can_wb`'s `≤ 1/cycle` bound
has no matching statement of the walk's per-cycle retire width against an 8-uop ROB entry; and the not-yet-STA'd uop's
`nsLsElem` — the one term the cancel must return — is sourced from an event that by definition has not happened.

**COHERENCE / IMPLEMENTABILITY — two liveness holes.** A pure placeholder (and a cancel-then-survive zero-cflow entry)
has **no** free producer: §3.2 #1a fires only on `uop_drained`, §1.2 fires it "on the last link-list pop", and §3.6 #4
says "no PSQ pop exists" — the entry keeps `allocated` forever and `vsq_free` never returns it. And the credit-return
arithmetic under-returns on every cancel that contains a never-STA'd store, so `free_credits` monotonically leaks toward
the dispatch wedge G-10 was ruled to close. The R4 no-alias half is **not** hand-waved: §3.3b states the counterexample,
the ring-distance bound and the hard assert.

## Ruling → spec coverage table

| Authority ruling | Home in spec (file:line) | Applied as ruled? | Note |
|---|---|---|---|
| §2 per-uop VSQ entry + worst-case `nsLsElem` credit at the admission edge | `…VSQ…:18, 78, 95, 96` | Yes | credit decrement named as the PSQ's (`:96`) |
| §2a "a VSQ entry retires/frees only when its whole cflow link list is drained AND freed (and ORB residency empty)" | `:48, 103` | **Condition yes, producer no** | no producer exists for the zero-cflow class — VSQ-1 |
| §3 age matrix over VSQ ids, home = VSQ (M6) | `:59, 158, 221` | Yes | PSQ `:70/:135/:210/:242` agree it reads, does not own |
| §8 D-1=B + R1 per-uop rob-keyed head walk | `:15, 37, 111–120` | Yes | |
| §8 R2 drain-then-trap + R3 post-vstart cancel | `:125, 126, 162, 218` | Partial | owner correct (g-13); the fault **input** has no port/field — VSQ-5 |
| §10 VSQ-only barrier placeholders (six companions) | `:24, 166–175` | Partial | companions 1–6 all present; #4's free rule is the VSQ-1 hole |
| §10 + §14 G-3 + §16 g-L11 → I17 **five** VSQ-id frontiers | `:19, 60, 230, 262, 277` | Yes there; **missed at `:237`** | VSQ-8 |
| §11 store admission = VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free) | `:18, 95` | Yes | matches ADR §11's A-6 ruling |
| §12 **R1** `sq_snap` = pre-own-reserve VSQ allocation frontier | `:15, 96, 152–154, 215` | Yes | proof correctly left to Block §0/§6.3; `:15` mis-points the producer to §3.2 #1a |
| §12 **R2** PSQ owns `free_credits`; parent reads it; no parent FF | `:95, 208` | Yes | |
| §12 **R4** RETIRE ≠ FREE: two events, two pointers, entry stays `allocated` | `:17, 71, 75, 83, 84, 101–120, 183, 207, 217, 229` | Yes | never conflated anywhere in the file |
| §13 **R5 / R1 AMENDED** three conjuncts, one pointer read; ORB holds head; no separate load gate | `:16, 46, 80, 111–123, 196, 216` | Yes | |
| §13 liveness invariant (ORB cannot drain; promote-oldest ⇒ monotone) | `:16(d), 122, 246` | Yes (cross-ref) | |
| §14 **G-1** `raw_check_complete` = outcome **or vacuous**, three fire sites | `:51, 116, 123, 238` | Yes | fault/NC carve-out asserted in §6 `:216` |
| §14 **G-3** carrier = parent's `retire_ready` pointer | `:16, 46, 49, 60, 111–114, 196, 239` | Yes | contradicted by `:50/:51` + `:216` — VSQ-10 |
| §14 **G-3 AMENDMENT** settled escape (drained/freed/retired leaves the set) | `:103, 118, 243` | Yes | names §3.2 #1a as the settling event — which VSQ-1 leaves un-fired for placeholders |
| §14 **G-10** (VSQ computes `credit_return`) — SUPERSEDED by §15 R1 | `:38, 47, 78, 137, 240, 275` | Yes | old carrier fully gone; `[g-20]` tombstoned |
| §14 **R4 AMENDMENT** no-aliasing = ring-distance bound, free rule necessary-not-sufficient | `:17, 120, 142–150, 217, 229, 244` | **Yes — not hand-waved** | counterexample + hard assert + generation-tag alternative as architect choice |
| §14 **F1-B** fire once per (cflow, epoch) | `:51, 116, 245` | Yes (cross-ref; home PSQ) | |
| §14 **G-13** / §15 **R4** UnalignQueue DELETED, cross-line = two cflows, `nsLsElem = 2` | `:18, 78, 95, 219, 242` | Yes | `xhold`/`uq_pending`/`UnalignQueue` = 0 live hits here |
| §15 **R1** the PSQ computes the whole cancel return | `:38, 47, 78, 137, 219, 241, 275` | Text yes; **source impossible** | VSQ-2 |
| §16 **g-P5** `uop_drained(tid, vsq_id)` event edge (parent W20) | `:9, 48, 84, 103, 198, 255` | Yes | `:183`/`:198` keep the superseded combinational wording — VSQ-12 |
| §16 **g-L11** fifth frontier `data_ready`, VSQ neither produces nor consumes | `:19, 60, 262, 277` | Yes | |
| §16 **g-1/g-P6** `FlowIssueRate = 1`, nothing here paces | `:9, 259` | Yes (correctly no site) | Block `:212` confirms |
| §17 **g-13** head walk owns the trap and computes `elem` | `:9, 125, 162, 218, 256, 270` | Yes for ownership | Block `:524` carries the matching half |
| §17 **g-V4 / g-V4-adjacent split** (`set_store_delivery_done`, W19/W19b/W4a) | `:40, 257, 258, 272, 283` | Named as ruled; **ruled home lacks the interface** | VSQ-4; W19/W19b/W4a do exist (parent `:76/:77/:79`) |
| §17 **g-11** `sc_released`/`non_spec_release` FULLY RETIRED (home = this file) | `:9, 168, 261, 276` | Yes | census "grep = 0" false — VSQ-13 |
| §17 **g-L13 / g-21 / g-P7 / g-2 / g-3 / g-15 / g-16 / g-17 / g-18 / g-19b / g-V6** — cross-ref only | `:259–265` | Yes | three of those rows mis-cite the sibling home — VSQ-16 |
| §18 (the three architect rulings) | `—` | n/a | no VSQ site; correctly absent |
| §19 **g-7** `bc_free_sq_entries = min(VSQ-free, floor(free_credits/2))` | `:57, 264, 279` declare it **OPEN** | **NO** | VSQ-6 |
| §19 **g-10** the setter rides the parent's rob-keyed ROB-head walk | `:39, 168` yes; `:9, 269, 276` declare it **OPEN** | **PARTIAL / self-contradictory** | VSQ-3 |
| ADR 0041 PSQ-slot placeholder shape (partially superseded by §10) | `:9, 24, 164, 227` | Yes | |
| ADR 0042 cyclic half-range / extended counters | `:30, 142–150, 226` | Yes | ADR 0042 `:82/:107` is the rule |
| ADR 0024 D1 combinational index return | `:36, 193` | Yes | |
| I4 / I15 / I18 / I19 / V13-I2 | `:15, 109, 135, 222` / `:21` / `:20, 170` / `:22, 137, 146` / `:23` | Yes | `VSQSize` 128 parity / 32 scaled matches Block §2.2/§2.4 |

## Findings

| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| `VSQ-1` | **BLOCKER** | `block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md:171` (with `:103`, `:48`, `:106`, `:217`) | The FREE/DEALLOC step has **no producer for a zero-cflow entry**. §3.2 #1a fires only on the `uop_drained` edge (`:103`), §1.2 says it is "Fired once per VSQ entry, on the last link-list pop" (`:48`), yet §3.6 #4 states of a placeholder: `no PSQ pop exists` and at the same time `the free step (§3.2 #1a) completes in the same cycle the retire fires` (`:171`). | ADR §16 g-P5; §12 R4; §14 G-3 AMENDMENT; ADR §10 | Pick one and state it: either the PSQ fires `uop_drained` for a VSQ entry with no cflows at the moment its retire fires (and delete "no PSQ pop exists"), or the VSQ frees zero-cflow entries on its own condition (and delete "not a combinational read"). As written every FENCE/aq-anchor leaks one `allocated` entry permanently → `vsq_free` never returns → dispatch wedge. Same root for §3.2 #1a's "cancel-then-survive … frees immediately" (`:106`). |
| `VSQ-2` | **HIGH** | `:47` (with `:38`, `:137`, `:219`) | The never-STA'd uop's `nsLsElem` has **no source**, so §15 R1's credit return under-returns. The row asserts both halves at once: the PSQ "holds both terms (`nsLsElem` from `write_addr`, retained per `vsq_id`)" and "a not-yet-STA'd uop returns its whole `nsLsElem`". | ADR §15 R1; §14 G-10 + its `[g-20]` amendment | Name the dispatch-edge source: PSQ `sta_nsLsElem[vsq_id]` is written **only** by `write_addr` (PSQ `:68`, `:120`) and `reserve_credits` carries `counts: [nsLsElem]` **with no `vsq_id`** (PSQ `:39`), while §3.7's walk is over *entries* (PSQ `:199`) — so a uop that never reached STA is invisible to the structure that is now said to return its credit. Either key the W1 reserve by `vsq_id` and retain it, or route the never-STA'd class back through the fan-out. This is the old F1 circle relocated, not broken. |
| `VSQ-3` | **HIGH** | `:269` (with `:9`, `:276`) | `[g-10]` is still declared open and §8's description of §1.1 is false: `**[g-10 — STILL OPEN; the parent's]** … §1.1 carries a `set_barrier_processed` callee with the producer marked TBD — **Not ruled by ADR §16/§17**`. §1.1 actually reads "parent — the rob-keyed ROB-head walk (**RULED, ADR §19 `g-10`**)" (`:39`) and §3.6 #1 the same (`:168`); `:276` again calls it "the separate open `[g-10]`". | ADR §19 `g-10`; ADR Status ("ZERO OPEN FLAGS") | Convert `:269` to a CLOSED tombstone stating the ruled producer, delete `:9`'s "g-7/g-10 … OPEN … not ruled by §16/§17" (they are ruled by §19) and `:276`'s "separate open". The pass that applied §19 edited §1.1/§3.6 and left §8 and the §0 census on the pre-§19 text. |
| `VSQ-4` | **HIGH** | `:40` (with `:257`, `:272`, `:283`) | The `set_executed` row names its surface as "the Block §3.6 free-internal interface `set_store_delivery_done(tid, uop_id)`" — that interface is **absent from Block §3.6** (0 occurrences of the name in `LSQv2_Block_Spec.md`; §3.6 declares only `amo_old_value`, `vec_exec_context`, the publication table, the violation register, ORB, NSQ). | ADR §17 `g-V4` | The ruled home must carry the row (Block §3.6) — six specs cite it there (this file, PSQ `:306`, StoreUnit `:278`, VectorLSQ `:64/:229`, parent `:77/:271`). Until it does, this file's §1.1 cites a nonexistent declaration; either add the Block row or re-home the interface and update the citation. |
| `VSQ-5` | **HIGH** | `:81` | The fault that drives R2/R3 has **no interface and no defined content**: §2's only fault state row is `entries[i].fault` … written by `the fault delivery path` — there is no such callee in §1.1 (the five ports are `enq_alloc`/`retire_walk`/`cancel_after`/`set_barrier_processed`/`set_executed`), and the row defines no payload. | ADR §8 R2/R3; §17 `g-13` | §3.2 #3 (`:125`) rules that the head walk "derives `elem` **from the faulting cflow's identity**" and forms `vstart`, and §6 (`:218`) tests it — but nothing in this file carries a fault, a faulting cflow id or an element index into the structure, and §3.2 #4's R3 cancel names no producer either. Declare the fault-delivery callee (payload at minimum `(tid, uop_id, faulting-cflow/elem id)`) or state that the walk reads the faulting element from the parent's fan-out. Without it the ruled g-13 mechanism cannot be built. |
| `VSQ-6` | **MEDIUM** | `:279` (with `:264`, `:57`, `:9`) | `[g-7]` is still declared open and its content still called unchosen: "**[g-7 — STILL OPEN; the parent's]** … the *published quantity* is the parent's to choose … **Not ruled by ADR §16/§17**". ADR §19 rules it `min(VSQ-free, floor(free_credits / 2))`, and the parent already states it verbatim (`LSQv2_LSQParentCL_SubBlock_Spec.md:143`). | ADR §19 `g-7` | Restate `:57`/`:264`/`:279`/`:9` as the applied ruling: this file supplies the `VSQ-free` operand (`vsq_free`), the ÷2 is §15 R4's scalar cost. Also drop the sentence "nothing in this file depends on which quantity the parent picks" — §1.3's `vsq_free` is now an operand of the ruled expression. |
| `VSQ-7` | **MEDIUM** | `:57` (with `:279`) | `vsq_free` is defined as `VSQSize − valid_entries` and `valid_entries` is **not defined anywhere in the set** (only hits are `:57`/`:279`; §2's field table has no such counter). The two possible derivations disagree: the count of `allocated` bits versus `state_enq_ptr − state_dealloc_ptr`, and §3.3 step 1 clears `allocated` **without** advancing `state_dealloc_ptr` (`:135`, `:136`), so the pointer form over-counts after every cancel. | ADR §12 R4 (free-list/credits); Block §2.6 | Define `valid_entries` as one of the two and say which; `:95`'s admission test and `:1.3`'s `rdy()` input, and ADR §19's `min(VSQ-free, …)`, all read it. |
| `VSQ-8` | **MEDIUM** | `:237` | The §7 coverage table still cites the pre-g-L11 count: "§1.3 (frontier-facts row: **four pointers**)" while §1.3 itself reads "The parent derives the **FIVE** prefix pointers" (`:60`) and `:277` requires "I17's frontier list is **five**, not four (§0/§1.3/§7)". | ADR §16 `g-L11` | One-word fix. This is the fourth occurrence the grill pass's "count correction" missed — and `fixlog_2026-10-06-grill-S-vsq.md` §B claims §7 as one of the three corrected sites. |
| `VSQ-9` | **MEDIUM** | `:46` (with `:111`, `:120`, `:25`) | The retire walk's per-cycle width is undecided and collides with I5/I6. `set_can_wb` is bounded `≤ 1/cycle` and "Fired per retired uop", while §3.2 #1b walks "VSQ entries from `state_retire_ptr` **while the entry's `rob_idx` is covered by the head instruction's retire**" and fires per entry. Under D-1=B one ROB entry carries up to `uopNum_max = 8` uops. | ADR §12 R4; §8 D-1=B; Block I5/I6 | State either "the walk retires at most 1 uop/cycle" (then §3.2 #1b's while-loop and `:120`'s "its cflows drain immediately in uop order" need the rate, and a vector store's drain takes 8 cycles) or widen the port. No spec in the set bounds it (Block `:291` only says "uops retire in order at the head"). |
| `VSQ-10` | **MEDIUM** | `:49` (with `:50`, `:51`, `:216`) | The file forecloses and then adopts the same interface. `:49` gives as the reason for the pointer form that "it forecloses a direct PSQ→VSQ free-internal interface (**not adopted**)", and the next two rows are direct per-entry reads of the PSQ's `cflow-resident` / `raw_check_complete` facts (`:50`, `:51`) feeding §3.4's two hold counters — which §6 then forbids: "assert it does not read the PSQ directly" (`:216`). | ADR §14 G-3 | Either route the two diagnostics through the parent's publication table (the counters then have a declared source) or scope `:49`'s sentence to "the walk's gate inputs" and re-word `:216`. As written the §6 test and §1.2 contradict. |
| `VSQ-11` | **MEDIUM** | `:124` (with `:216`) | `allValid` is used at the wrong granularity and uncited: "R1 never retires an un-`allValid` store (C-4 closed by construction)". Block §0 defines `allValid := addrValid ∧ dataValid` as the **PSQ cflow entry's** drain-eligibility flag (`LSQv2_Block_Spec.md:42`); a VSQ entry has neither, and for a pure placeholder the term is undefined (zero cflows). | ADR §10 C-4; Block §0 `allValid` row | Cite Block §0 and state the uop-level lifting ("all its cflows are `allValid`"), or replace the phrase with this file's own gate vocabulary (`executed`). The brief's open-item ("does `allValid` have a home?") is answered — the home exists, but this use does not match it. |
| `VSQ-12` | **LOW** | `:183` (with `:198`) | The superseded combinational wording survived the g-P5 edit: §4.1 step 2a advances the dealloc pointer "past the entries whose **PSQ drained fact is set**", and §4.2's row is labelled "PSQ's drained fact → FREE/DEALLOC". §1.2 and §3.2 #1a state twice that the read surface is **superseded** by the edge and that it is "an event edge, not a combinational read" (`:48`, `:103`). | ADR §16 `g-P5` | Re-key both to `the uop_drained(tid, vsq_id) edge having fired`. Near-miss spellings are exactly what the brief's §3.4 asks a mechanical rename to be checked for. |
| `VSQ-13` | **LOW** | `:261` (with `:260`) | Two positive verification claims are falsified by the file that makes them: the g-11 row asserts "`grep sc_released`/`non_spec_release` here = **0**" (actual: **4** and **4** — `:9`, `:168`, `:261`, `:276`), and the g-L13 row asserts of `rar_reg` that "the name appears **only in this note**" (actual: **2** sites — `:9` and `:260`). | ADR §17 `g-11`/`g-L13`; brief §3.7 | Re-word to the truth the substance already supports: "no port, state field or functionality carries it; the only occurrences are the retirement notes (2 in §0/§8)". `fixlog_2026-10-06-grill-S-vsq.md` §A identified exactly this defect in the pre-existing edit and pointed at its "§C.2/§C.3" for the repair — the log has **no** section C, and both cells are unchanged at HEAD. |
| `VSQ-14` | **LOW** | `:137` (with `:275`) | The argument that the VSQ cannot compute the credit return is false as stated: "`executed` cannot proxy STA status, since StoreUnit fires it at delivery/RMW/SC resolution, *after* STA". This file's own §1.1/§2 say a **scalar** store fires `set_executed` "at its `write_addr` effect edge" (`:40`, `:80`), i.e. **at** STA — StoreUnit `:136` agrees. | ADR §15 R1 | Keep the conclusion (the PSQ computes it) and fix the reason: the VSQ holds no `psLsElem` and no per-slot allocation view; do not claim `executed` is always later than STA, because for the scalar class it is the same edge — and that is precisely the class §15 R4 gave `nsLsElem = 2`. |
| `VSQ-15` | **LOW** | `:30` | "Widths: `VsIdxW = ceil(log2(VSQSize))`" is a local width definition, which Block forbids: "**no `LSQv2_*` spec may carry a local `...IdxW = ceil(log2(...))` definition** (§7 sweep (c) is the acceptance assertion)" (`LSQv2_Block_Spec.md:251`; the home row is Block `:122`). | Block §2 one-width-home rule; §7 sweep (c) | Cite Block §2's row instead, as RAR `:35`, RAW `:37` and VLQ `:27` do. `fixlog_2026-10-06-textpass-S-store.md` records this as **V**erified-zero for the three store files; it is live here. |
| `VSQ-16` | **EDITORIAL** | `:261` (with `:255`, `:109`, `:120`, `:15`) | Four citation pointers resolve elsewhere. (i) "the PSQ §7/§8 **and StoreUnit §3.4** cite this statement" — StoreUnit's g-11 statement is at §7 (`StoreUnit:248`) / §8 (`:281`); its §3.4 carries neither name. (ii) "`**§16** also names its three consumers`" — §16 g-P5 does not; the three consumers are the parent's W20 row (`Parent:78`) and §17 g-P7's row 8b. (iii) `:109`/`:120` point the ring-distance bound at "§3.3"; its home is §3.3b (`:142`, as `:229` correctly says). (iv) `:15` credits §3.2 #1a with producing "the frontier the sample reads"; `sq_snap` reads `state_enq_ptr`, produced at §3.1 #2/§3.3a. | ADR §16/§17; Block §0 I19 | Correct the four pointers. §1.2's title "Outputs to PSQ" also now holds one INPUT row (`:48`) and two `(read)` rows — a convention break the grill fixlog itself flagged and left; if the family standardises §1.2, `uop_drained` belongs in §1.1. |

## Supersession grep audit

Counts are whole-word hits in `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`; "family" = this file (1 spec), the last column
is the classification for every hit found.

| Retired term | Hits in family | Classification | File:line |
|---|---|---|---|
| `set_can_wb_range` | 0 | Clean (the only set-wide hit is the PSQ's supersession note, `PSQ:43`) | — |
| `st_data_ready_vec` | 0 | Clean; 7 other specs carry retirement notes only | — |
| `st_addr_ready_ptr` | 0 | Clean (`st_addr_ready` frontier is the live name) | — |
| `memory_type2` / `paddr2` | 0 | Clean; hits in Block/PSQ/SU are all F-62/Q15 strike notes | — |
| `xhold` | 0 | Clean (fixpass grep said 0 here; re-verified) | — |
| `uq_pending` / bare `uq` | 0 | Clean | — |
| `UnalignQueue` / `unalign_queue` / `unalign` | 1 (`UnalignQueue`) | **Supersession note** — "the UnalignQueue is deleted" | `:242` |
| `reg_offset` | 0 | Clean (Block `:32` carries the retirement note) | — |
| `flowNum` (as a runtime count) | 2 (`:21`, `:78`) | **Different, still-valid referent** — I15's static function `nsLsElem = flowNum(vecMode, VLEN, EEW, nf)` (`:21`) and `:78`'s `flowNum(...)` for a vector store uop; never a runtime count | `:21`, `:78` |
| `numLsElem` (as an allocated/reserved count) | 0 | Clean | — |
| `is_fence_store` (dual-class) | 0 | Clean; Block `:265` keeps it only as the v1-frozen `insert_store` argument (different referent); ADR §11 dissolves the dual class | — |
| `rar_reg` (as a member) | 2 | **Retirement notes only**, but the note's "only in this note" claim is false — VSQ-13 | `:9`, `:260` |
| `sc_released` / `non_spec_release` (as fields) | 4 / 4 | **Retirement notes only**; the "= 0 grep" claim is false — VSQ-13 | `:9`, `:168`, `:261`, `:276` |
| `possible_load_violation` / `tlb_miss` / `reqNum` (runtime) / `lsqIdxStart`/`lsqIdxEnd` / `ByteMaskW` / `vec_inactive` / `promoted(` | 0 (except `reqNum` 1) | `:226`'s single `reqNum` hit is the **v1-delta note** "VSQ ids have no `reqNum` skew" — supersession note, not a live count | `:226` |
| `LRQSize == VLQSize` tie | 0 | Clean (I12 supersession lives in Block/VLQ/LRQ) | — |
| `[g-20]` / `credit_return` | 6 / 9 | All deletion or tombstone text — re-verified against the fixlog's own counts (`[g-20]`: `:9, 47, 78, 137, 240, 275`; `credit_return`: `:9, 38, 47, 78, 137, 219, 230, 240, 275`) | as listed |
| `psLsElem` | 6 lines (`:18, :38, :47, :137, :240, :275`) | All inside corrective sentences ("this structure … holds no `psLsElem`") — **no live normative use**; matches the fixlog's count of 6 | `:18, :38, :47, :137, :240, :275` |
| `state_deq_ptr` / single `deq_ptr` | 0 live | Both remaining `deq_ptr` occurrences are inside strikethrough/supersession sentences (`:87`, `:207`) | — |
| `retired` (the former export field) | 0 live | Deleted at `:60` with the reason recorded | — |
| "(read) drained fact" (superseded combinational surface) | 4 notes **+ 2 live near-misses** | Notes at `:9`, `:48`, `:103`, `:255`, `:273`; **live stale wording at `:183` and `:198`** — VSQ-12 | `:183`, `:198` |
| "four pointers" (pre-g-L11 count) | 1 | **LIVE** — VSQ-8 | `:237` |

## Prior-review findings: fixed or not

| Prior finding ID | Claimed fixed by | Still live at HEAD? | Evidence |
|---|---|---|---|
| STO-2 (HIGH, VSQ `credit_return` not computable) | ADR §15 R1 + `fixlog_2026-10-06-fixpass-S-store.md` R1-6 | **Fixed as to the carrier; the computability defect survives in a new form** | `redirect_clean` is `(tid, boundary_vsq_id)` with no `credit_return` (`:47`); but the never-STA'd term now has no source — VSQ-2 |
| STO-4 (HIGH, VSQ:238 `[g-21]` stale parent claims) | grill pass (`0443565e1c`) | **Fixed** | `:281–283` strike the three claims and mark them FALSE; all three parent facts verified true at HEAD (`Parent:149` barrier clause, `:152` `retire_ready_frontier`, `:194` `[g-R5-facts] CLOSED`, `:76/:77` W19/W19b) |
| STO-5 (MEDIUM, "FREE can only follow RETIRE") | fixpass §5 (VSQ:103 row) | **Fixed** | `:105–109` replace the blanket claim, name the two free-without-retire classes and scope the assert to drainable entries (`:127`, `:217`) — but one of the two classes is itself un-producible, VSQ-1 |
| STO-8 (MEDIUM, undefined `retired` export field) | fixpass §5 (VSQ:60 row) | **Fixed** | `:60` "three fields, not four (the former `retired` member is **deleted**)"; §6 `:221` asserts exactly `{executed, barrier, barrier_processed}` |
| STO-10 (LOW, `[g-V4-adjacent]` "no `set_executed` W-row") | grill pass | **Fixed** | `:272` CLOSED tombstone; parent W19 exists (`Parent:76`) |
| STO-11 (LOW, `[g-dealloc-source]` shown as open) | grill pass on `g-P5` | **Fixed** | `:273` CLOSED tombstone naming W20 |
| textpass-S §"Block §7 sweep statuses" — "`grep IdxW *= *ceil` in the three files = 0 (**V**)" | `fixlog_2026-10-06-textpass-S-store.md` §4 | **STILL LIVE** | `:30` carries the local definition — VSQ-15 |
| grill-S-vsq §B `g-L11` "count now consistent at §0/§1.3/§7" | `fixlog_2026-10-06-grill-S-vsq.md` §B | **PARTIAL** | `:19`/`:60`/`:230`/`:277` say five; `:237` still says four — VSQ-8 |
| grill-S-vsq §A's "§C.2/§C.3" tombstone defect (census claims asserting a grep-0 their own text falsifies) | self-flagged in §A, "corrected" via §C.2/C.3 | **STILL LIVE** | The log has **no** section C (§A's pointer dangles) and both cells are unchanged at HEAD: `:261` "`grep sc_released`/`non_spec_release` here = 0", `:260` "the name appears only in this note" — VSQ-13 |
| grill-S-vsq §"Not applied" — "`g-10` … Still OPEN at HEAD and still open after this pass, correctly" | `fixlog_2026-10-06-grill-S-vsq.md` | **SUPERSEDED by ADR §19 and not re-applied in §8** | `:269`/`:9`/`:276` — VSQ-3 |
| STO-1 (BLOCKER, PSQ's deferred-fire payload) | ADR §14 G-1 AMENDMENT form (b) | **n/a to this file** | Form (b) re-keys RAW on `vsq_id`, so the VSQ needs no reverse `rob_idx_of` export; `:272` states exactly that — consistent |

## Cross-family claims this family makes about another family's spec

| Claim (file:line) | About | True at HEAD? | Evidence |
|---|---|---|---|
| "`set_executed`'s … SURFACE is … the **Block §3.6** free-internal interface `set_store_delivery_done(tid, uop_id)`" (`VSQ:40`, repeated `:257`, `:272`, `:283`) | `LSQv2_Block_Spec.md` §3.6 | **NO** | `grep set_store_delivery_done` in `LSQv2_Block_Spec.md` = **0**; §3.6 (`Block:372–393`) declares `amo_old_value`, `vec_exec_context`, the publication table, the violation register, ORB, NSQ only. ADR §17 g-V4 names §3.6 as its home → VSQ-4 |
| "the PSQ … holds both terms (`nsLsElem` from `write_addr`, retained per `vsq_id` … a not-yet-STA'd uop returns its whole `nsLsElem`" (`VSQ:47`, `:137`, `:219`) | PSQ §2/§3.7/§1.1 | **NO** | `PSQ:68` `sta_nsLsElem[vsq_id]` is "written by `write_addr`"; `PSQ:39` `reserve_credits` carries `counts: [nsLsElem]` **without a `vsq_id`**; `PSQ:199`'s cancel walk iterates PSQ **entries**, which a never-STA'd uop does not have → VSQ-2 |
| "`uop_drained` … the parent's NEW W-row **W20**, fired by the PSQ's drain pop" (`VSQ:48`, `:255`) | parent §1.2b, PSQ §3.5 | **YES** | `Parent:78` (W20 row), `PSQ:175` (the pop fires exactly one edge per VSQ entry, on the last link-list pop) |
| "the parent's publication table … carries the `retire_ready_frontier` row … its `st_addr_ready_frontier` row carries the barrier clause … §3.6 `[g-R5-facts]` reads CLOSED" (`VSQ:281`) | parent §3.4/§3.6 | **YES** | `Parent:152`, `:149`, `:194` |
| "the row exists — **W19** `StoreUnit / VectorLSQ → VSQ`, `set_executed(tid, uop_id)`, with the VectorLSQ half explicitly disclaimed; its surface sibling **W19b**" (`VSQ:283`, `:40`) | parent §1.2b | **YES** | `Parent:76` (and it does disclaim the VectorLSQ half: "VectorLSQ declares no such output"), `Parent:77` |
| "that spec declares no such port and explicitly disclaims completion (**VectorLSQ §3.6**: 'VectorLSQ does **not** complete uops')" (`VSQ:272`) | VectorLSQ §3.6 | **YES** | `VectorLSQ:138`, inside `### 3.6 Per-uop completion (observational only here)` |
| "**this structure** is the g-11 home … **the PSQ §7/§8 and StoreUnit §3.4** cite this statement" (`VSQ:261`, `:276`) | PSQ §7/§8; StoreUnit §3.4 | **Partly NO** | PSQ `:106` (§2)/`:272` (§7)/§8 — true. StoreUnit: the g-11 statement is at **§7** (`StoreUnit:248`) and §8 (`:281`); §3.4 contains neither field name → VSQ-16(i) |
| "`age_matrix` … **This structure is its HOME (M6)** … not owned by the PSQ, which reads it (PSQ §2/§3.3)" (`VSQ:59`) | PSQ §2/§3.3 | **YES** | `PSQ:70`, `:135`, `:210`, `:242` — all say the VSQ owns it and this structure reads it |
| "the FIFTH VSQ-id prefix frontier `data_ready` — the parent's fold of the PSQ's per-entry `dataValid` fact, Block §0/§3.6" (`VSQ:19`, `:60`, `:262`) | Block §0/§3.6 | **YES** | `Block:38` (five frontiers), `Block:380` (data_ready's publication home), `Block:556` |
| "Block §0 I19 carries the same statement and the `test_frontier_rebase_min.py` obligation" (`VSQ:146`) | Block §0 I19 / §7 | **YES** | `Block:81`, `:556`, `:626` (the R4-AMENDMENT row cites VSQ §3.3b) |
| "§3.2 #1a … the same condition the PSQ's 'VSQ free condition' names, and the same one **Block §6.2 step 6** / PSQ §3.8 state" (`VSQ:103`) | Block §6.2, PSQ §3.8 | **YES** | `Block:496` (step 6 Free/dealloc R4), `PSQ:205–206` |
| "the head walk OWNS it … `elem` … per its line/flow identity, **StoreUnit §3.2/§3.6's fault disposition**"; "**Block §6.4a step 5** carries the same ruling's Block-side half" (`VSQ:125`, `:270`) | StoreUnit §3.2/§3.6, Block §6.4a | **YES** (citation-wise) | `Block:524` states the same ownership and formula; StoreUnit §3.2/§3.6 exist — but the **value** still has no transport into the VSQ → VSQ-5 |
| "the LRQ FreeList `alloc_width = MaxFlowNum` — the L family's"; "the store-side generation pacer is `FlowIssueRate = 1`, Block §2.3; nothing HERE paces generation" (`VSQ:9`, `:259`) | Block §2.3, L family | **YES** | `Block:212` (FlowIssueRate = 1, g-1/g-P6 ratified), `Block:569` |
| "`g-17` is PSQ §3.2"; "`g-19b` is StoreUnit's per-slot reading"; "`g-2`/`g-3` are Block §2.2 sizes" (`VSQ:265`) | PSQ §3.2, StoreUnit, Block §2.2 | **YES** | `PSQ:126` (+`:9`, `:261`, `:305`); StoreUnit `:9` carries g-19b; `Block` §2.2 gives `ORBSize = PSQSize/4` = 16 parity / 4 scaled and `NSQSize = MaxFlowNum` = 16 |
| "`[g-14 — STILL OPEN; …]` **Not ruled by ADR §16/§17**" (`VSQ:271`) vs PSQ's "`[g-14] — CLOSED (all three files agree…)`" (`PSQ:318`) and the register's "Closed by §15" (`audit_2026-10-04-gate2-consolidated.md:89`) | sibling specs + gap register | **Divergent** | ADR 0043 contains **no** `g-14` entry (grep = 0), yet one child says OPEN, the other CLOSED, and the register says closed-by-§15. The mechanism itself is agreed (key = VSQ id) → recorded as a status divergence, not a defect of this file alone |
| "this structure's contribution is settled … the *published quantity* is the parent's to choose" (`VSQ:279`) | parent §3.4 | **NO** | `Parent:143` publishes `min(VSQ-free, floor(free_credits / 2))` marked "RULED, ADR §19 `g-7`" → VSQ-6 |

## Items checked and found clean

- **R4's retire-vs-free split is never conflated in this file.** Three pointers with distinct writers (`:71`, `:82–84`),
  `RETIRE does NOT clear allocated` at every site (`:46`, `:75`, `:120`, `:136`, `:229`), two separately-counted events
  (`:158`, `:217`), and the single-`deq_ptr` draft explicitly superseded (`:87`, `:207`).
- **§14 G-3's AMENDMENT (settled escape)** is stated in the ruled form at `:118` — the re-admission failure and the
  wedge are spelled out, and `:103`/`:243` name the FREE step as the settling event.
- **§14 R4's AMENDMENT (ring-distance bound)** is applied properly, not hand-waved: `§3.3b` (`:142–150`) gives the
  legal counterexample verbatim, states the bound as the sufficient condition, carries the hard assert
  (`< VSQSize/2`) and records the generation-tag alternative as an undecided architect choice; `:17`/`:120`/`:217`/`:229`
  echo it. No other spec restates the home.
- **Age-key discipline.** `sq_phys_idx` = the VSQ id (`:249`, `:271`); `sq_snap` is a VSQ id taken before the
  instruction's own reserves (`:15`, `:96`, `:152–154`) and the consumer-side proof is correctly **not** re-derived here;
  `grep ps_idx|orb_idx` = **0**, so no PSQ/ORB slot is ever used as an age in this file; `uop_id := (vsq_id, uop_idx)`
  everywhere (`:40`, `:77`, `:162`) matches Block §0 `:41`.
- **§15 R1's carrier deletion** is complete and consistent across §0/§1.1/§1.2/§2/§3.3/§6/§7/§8 — 9 `credit_return`
  and 6 `psLsElem` hits, all inside deletion sentences (re-counted; matches the fixlog's counts).
- **§15 R4 / §19 g-7 numbers.** `nsLsElem = 2` for every scalar store at every site that uses it (`:18`, `:78`, `:95`,
  `:219`, `:242`); the ÷2 is the same quantity; `VSQSize` 128 parity / 32 scaled matches Block §2.2/§2.4, and the
  `VSQSize == PSQSize × StoreQueueMultiple` tie is struck (`:23`).
- **Placeholder shape (ADR §10 / ADR 0041 partial supersession)** — six companions all enumerated (`:166–175`),
  scalar-only, rl-store/aq-AMO real-cflow exception stated, and the PSQ correctly carries no barrier fields.
- **§19 g-10's payload** `(tid, vsq_id)` is consistent with a rob-keyed walk (the entry's carried `rob_idx` is the match
  key, `:39`/`:168`), no CAM and no new parent state is claimed, and the file does **not** claim to compute the setter —
  it assigns the producer to the parent, as ruled. Only §8's stale status remains (VSQ-3).
- **I4 (squash ∩ canWB = ∅)** is carried at `:15`, `:109`, `:135`, `:127`, `:222`, and the §3.3 recovery is ≤ 4 cycles
  with `retire_ptr`/`dealloc_ptr` explicitly non-rolling (`:136`).
- **Table hygiene**: a cell-count scan of every table in the file reports **0 ragged rows** (the 5-cell `uop_drained` row
  the grill fixlog flagged is fixed); the only local width definition is `:30` (VSQ-15); the numbers the file restates
  (`VSQSize = 128` / `PSQSize = 64` at `:23`, `:129`, `:150`) match Block §2.2/§2.4 and ADR §12 R4 verbatim, so they are
  citations of Block's single-source constants, not competing definitions.
- **Not hand-waved**: the `retire_ready` "why a pointer, not two facts" rationale (`:49`) and the "monotone, no deadlock"
  argument are both tied to their authority (G-3, §13's liveness invariant) rather than asserted bare.
