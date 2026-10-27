# LSQv2 spec set — consolidated review (panel of ten, 2026-10-07, at HEAD `eabc1d9e62`)

**Question asked:** has every design change ruled in ADR 0043 (and the binding plan-set sections)
been faithfully applied to the 15 `LSQv2_*` specs, and is the resulting set consistent, clear,
self-contained and logically coherent?

**Method.** Ten read-only reviewers (Block · PSQ · VSQ · StoreUnit+StoreSet · VLQ+LRQ · LoadUnit ·
RAW+RAR · Parent+LQSupport+TB · VectorLSQ+MergeBuffer · a whole-set cross-cut reviewer on W-rows,
retired terms, shared names, numbers and positive claims), each reading ADR 0043 §1–§19 in full plus
its family in full. A separate verification auditor re-checked the 13 headline claims against raw
text (`11_VERIFICATION.md`), and the main agent re-derived the 5 BLOCKER-class lines directly from
the working tree. Per-family reports: `01_block.md`, `02_psq.md`, `03_vsq.md`,
`04_storeunit_storeset.md`, `05_vlq_lrq.md`, `06_loadunit.md`, `07_raw_rar.md`,
`08_parent_support_tb.md`, `09_vector_mergebuffer.md`, `10_crosscut_wrows.md`.

> **⚠ Folder collision — read before citing IDs.** A **second, concurrent review panel** ran in this
> same directory using the brief's six-family scheme. Its outputs are
> `02_store.md`, `03_load.md`, `03a_loadunit.md`, `03b_vlq_lrq.md`, `04_vector.md`, `05a_parent_cl.md`,
> `06a_crosscut_deletion.md`, `06b_crosscut_citations.md`, `00_MAINAGENT_FINDINGS.md` (IDs `MA-n`,
> `STG-n`, `XC-n`, `PAR-nn`) and `00_CONSOLIDATED_REVIEW.md`. **Do not merge the two ID spaces** —
> `BLK-n` means different things in each panel, and the sibling panel's main agent already cross-read
> this panel's files (it adopts our `BLK-17`, `PST-7`). Every independent headline claim below that the
> sibling panel also reached is marked **[2-panel]** — that agreement is the strongest evidence in this
> report.

---

## 1. Verdict on the four questions

**FAITHFULNESS — mostly yes at the level of mechanism, no at the level of application.** Every
mechanism ADR 0043 rules has a real home in the right file: cflow formation and the bank geometry,
the free-list PSQ with STA-time allocation, the ORB swap and its visibility frontiers, the NSQ, the
VSQ-id age key and the R4 retire/free split, per-uop VLQ with the LRQ as the load's PSQ+ORB, the
vector drain-commit trio (R1/R2/R3), StoreSet/MDP under cflows, and the aq/rl placeholder model. The
ruled numeric set is present and correct at the located sites (banks = `VLENB`, `BankAddrW` =
`log2(64/VLENB)`, `DTLBPorts = 7` with seven named requesters, `PSQSize = 4·MaxFlowNum`,
`ORBSize = PSQSize/4`, `NSQSize = MaxFlowNum`, `VecUopEntries = uopNum_max = 8`,
`LFSTEntries = 2^SSIDW`, one beat per cflow). **What is not faithful is the newest layer**: eight
rulings from §14 G-2, §15 R4, §16 g-1/g-P6/g-L13/g-L15, §17, §18 g-9 and §19 g-7/g-10 landed in the
file's §8 closure register (and in the ADR) but **not in the normative section the ADR names as their
home**, so body and register disagree inside the same file. `ALL SECTIONS APPLIED / ZERO OPEN FLAGS`
is false in a countable way: **21 live open-presentations across 7 files** for flags that §16–§19
ruled.

**SUPERSESSION — clean at mechanism level, dirty at the narration layer.** No retired mechanism
survives as live *normative* behaviour: `UnalignQueue`, `uq_pending`, `xhold`, `paddr2`,
`memory_type2`, `ByteMaskW`, `vec_inactive`, `st_data_ready_vec`, `reg_offset`, `flowNum`-as-runtime,
`numLsElem`-as-allocated, `set_can_wb_range`, `promoted(`, `rar_reg`, `sc_released`/`non_spec_release`,
`possible_load_violation`, `reqNum`, `lsqIdxStart/End`, the `LRQSize == VLQSize` tie, VLD-NSQ and the
born-`vec_inactive` convention are every hit a strike note, tombstone, or the frozen v1 port argument.
The residue is one level down and is the same defect repeated eleven times: **the §0/§1 role sentence,
the interface census row, or a cross-file attestation kept the struck term** — `rar_reg` still live at
`LRQ:9`/`LRQ:28` two lines above its own strike; the deleted `UnalignQueue` still doing the arguing at
`StoreUnit:218`; `CONTEXT.md:707–712/:797` describing the deleted queue and the 1-credit scalar store
as current; `Block:80` (I18) still naming the G-6-struck "RAW nuke + replay" repair; PSQ `:52`/`:203`
still saying "four" frontiers after g-L11 added the fifth.

**CONSISTENCY — not there yet.** Two definitions of the same predicate disagree (`Block:57`'s formula
vs its own gloss and ADR 0042's instantiation — BLOCKER, [2-panel]). One W-row pair disagrees about who
carries the PSQ's third RAW fire, and the disagreement **originates in the ADR itself** (§17 vs §14 R3;
`StoreUnit:82/134/269/299` + `PSQ:191/218/303/323` + `VSQ:40/258/272/283` all route site 3 to `W4a`
while `W4b:80` is that row and says it is distinct). One port is declared with two payloads
(`execute_vec_load`: 8 fields at `VectorLSQ:47`, 10 at `LoadUnit:59`/`Block:355` — g-L15 half-applied).
One scalar-store credit figure is 2 in §3.1 and 1 in §3.6 of the same file. Cflow formation ownership
is stated correctly in four files and wrongly in two (`parent:19`, `PSQ:249`).

**SELF-CONTAINMENT — the weakest axis.** Eleven ruled or load-bearing quantities have **no producer,
no carrier, or no consumer inside the set**: the pre-STA-squash `nsLsElem` return (no `vsq_id` on
`reserve_credits`, no record until `write_addr`) [2-panel]; `resolved_addr`'s write edge (`LRQ:86` says
generation, `:104` says s1, `:109` omits it) reported independently by two reviewers;
`set_barrier_processed(tid, vsq_id)` which the VSQ points at the parent for and the parent never names;
`set_store_delivery_done` cited as "the Block §3.6 interface" — 0 occurrences in Block;
`entries[i].fault` with no port and no delivery path; `nuke_out` with no `vsq_id` half a row after §18
required it; `vstart`/`vl`/`vl_eff` used with no carrier; the `entry_ctrl` LRQ poll whose consumer
`g-L11` deleted; `generation_alloc` declaring no return in the wiring authority that must route it;
no `data_ready` sampler in the testbench; and the `LMUL×(nf+1) ≤ 8` operand contract that is nowhere
stated normatively while `VecUopEntries = 8` is called "a true ceiling".

**COHERENCE / IMPLEMENTABILITY — three real liveness or correctness holes.** (i) the VSQ free step for
a zero-cflow entry: §3.2 #1a advances only on the `uop_drained` edge = "the last link-list pop", while
§3.6 #4 asserts a placeholder's free "completes in the same cycle the retire fires" — nothing fires the
edge for an entry with no pops, so `allocated` sticks and `vsq_free` never returns. (ii) the credit
economy: `free_credits` drifts down one reservation per pre-STA squash, and §6's "zero net drift"
assertion cannot hold. (iii) the load-side beat: `LoadToDCacheReq` gained the VLEN width but not the
per-byte bank-address key set, so a cflow whose bytes sit at unrelated line positions cannot be
requested — "one dcache beat per cflow" is unimplementable on reads while every `[g-5] CLOSED`
tombstone rests on the store half.

---

## 2. The five BLOCKERs (main-agent verified at `eabc1d9e62`)

| # | Defect | Where | Why it blocks | Authority |
|---|---|---|---|---|
| **B1** | `is_before`/`is_not_before` formula has its operands swapped [2-panel] | `block_spec_cl/LSQv2_Block_Spec.md:57` (+ cited identically at `RAW:23`) | The row declares itself "the set's ONLY definition" (~71 uses set-wide). As printed, `is_before(a,b) ≡ 0 < ((a−b) mod 2·N) < N` means "`a` strictly **older**"; with monotone ids (larger = younger) that expression is true iff **b** is older. ADR 0042:82 instantiates the same shape as `0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize` for "the store is older" — the opposite operand order. Every `is_not_before(frontier, snap)` gate (`C_ST`/`C_SMF`/`C_RAW`/`C_MA`, the R1 retire gate, RAW's release key) clears one full window early if the RTL codes the formula. | ADR 0042 §"HW shape"; ADR 0043 §14 MC-11 |
| **B2** | A cflow **read** cannot be formed: the frozen read port never got the byte-key/bank-address half of the beat extension | `LSQv2_LoadUnit_SubBlock_Spec.md:72` vs `LSQv2_Block_Spec.md:279`/`:280` | Verified verbatim: the store request is `StoreToDCacheReq(phys_addr, size, data, bank_map, cbo_type, idx, is_frag1, memory_type)` with `data` = the `VLENB`-wide beat and `bank_map` the per-byte address (E5 / §14 G-2); the read request is `LoadToDCacheReq(phys_addr, size, data_out?, idx, is_frag1, memory_type)` — width fixed, **no bank map**. A cflow legitimately carries bytes at unrelated line positions (`MB:48`, `PSQ:166`), so no vector cflow read is expressible. | ADR §1 (one beat per cflow), §14 G-2 |
| **B3** | The cancel/credit return for a **not-yet-STA'd** store uop has no transport [2-panel: `STG-3`] | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:39`, `:68`, `:199` + `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:47` | Verified: `reserve_credits` is `(tid, counts: [nsLsElem] ≤ StoreInsertPorts)` — no `vsq_id` to key a return on; `sta_nsLsElem[vsq_id]` is "written by `write_addr`", so a squashed-before-STA uop has no record; §3.7's cancel walk is over **entries**, which such a uop has none of. The leak G-10 was created to close survives; `free_credits` drifts one reservation per pre-STA squash and §6:265's "zero net drift" cannot pass. | ADR §14 G-10 + its amendment, §15 R1 |
| **B4** | The VSQ FREE/DEALLOC step has no producer for a zero-cflow entry (FENCE / aq-anchor / barrier placeholder) | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:103`, `:48` vs `:171` | Verified: §3.2 #1a advances `state_dealloc_ptr` "past every entry whose `uop_drained(tid, vsq_id)` edge has fired (the PSQ's drain pop is the source)", §1.2 "fired once per VSQ entry, on the last link-list pop"; §3.6 #4 asserts a placeholder's free condition is vacuously satisfied "in the same cycle the retire fires". No event exists for an entry with no pops ⇒ `allocated` never clears ⇒ `vsq_free` never returns ⇒ dispatch wedges. | ADR §12 R4, §16 g-P5, §10 |
| **B5** | §18's `g-9` ruling is applied only to the §8 tombstone; the body still orders the reader to leave it unruled | `LSQv2_StoreSetCL_SubBlock_Spec.md:25`, `:149`, `:182`, `:184`, `:189` (tombstone at `:190`) | Verified: `:25` still reads "the fifth stayed open because … the grill did not rule it", and the same bullets keep "**Do not invent a name, address or default**", against §18's ruling (`slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0, not a new CSR) which `TestbenchInjection:24/:113` already carries as CLOSED. §18's second half — the combinational `VEC_LFST_ENABLE` **interface row** — has no home in §1.1/§1.2, and `:59` ("`check_inst` is the only combinational surface") contradicts it. | ADR §18 g-9 |

B2 and B5 are the two the ADR's own record does not admit; B1/B3/B4 were known-open in the record
layer but had not been fixed.

---

## 3. Systemic patterns (what a fix pass must be built around, not a list of 154 rows)

**P1 — Body-vs-register divergence (the dominant failure mode).** The application pass wrote the
ruling into the file's §8/flag register and left the normative section that the ADR names as its home
stating the pre-ruling text. Confirmed at ≥21 sites in 7 files: g-7 (`PSQ:175/:317`,
`parent:94`, `VSQ:279`), g-10 (`parent:139`, `VSQ:269`), g-11/g-P4 (`parent:156`), g-9
(`StoreSetCL:25`, `TI:7/:107/:115`), g-1/g-P6 (`VectorLSQ:22` "pending a ruling", `StoreUnit:288` "no
text site"), g-L13 (`LRQ:9/:28`), `StoreUnit:218` (UQ). *Any fix pass that edits only the register
makes this worse.* Rule for the pass: **edit the normative section first, then reconcile §8.**

**P2 — Supersession residue one level down.** The strike reaches the behaviour section, not the
one-sentence role statement, the interface census row, or the §0 frozen-decisions list: `rar_reg`
(`LRQ:9/:28` vs `:29/:92`), `RA §0:16`'s inverted `whole_line` match rule, `RAR §0:19` naming
`rob_idx` as "RAR's only age key" against §3.4:110, `Block:80`'s "RAW nuke + replay",
`CONTEXT.md:707–712/:797`, `PSQ:52/:203` "four frontiers". **HIGH-carrying** wherever the stale
sentence is the only thing an implementer reads before reaching the corrected section.

**P3 — Unhoused carriers.** Eleven identifiers/quantities used with no declared producer, consumer or
port (§1 Self-containment). This class is the reason "the mechanism is described" ≠ "the block is
buildable": each row is a place where the RTL implementer must invent an interface.

**P4 — Falsified self-attestations.** The set certifies its own cleanliness with greps that do not
reproduce: `parent:274` (claims `rar_reg` = 1, actual 2 lines / 4 hits, and quotes a payload string
that occurs **0** times), `Block:678` (`lq_idx_of` claimed 0, actual 8), `Block:215`, `VSQ:260/:261`,
`PSQ:310`, `RAW:217`, `LRQ:244`, `VLQ:196` (mis-scoped). Two of these are unachievable by construction
— the only occurrence of the token is inside the sentence asserting it is absent. **Every "grep = 0 /
no live uses / verified" line in this set is a claim, and 4 of 7 checked are false.** Recommend the fix
pass delete the numeric attestations rather than re-run them.

**P5 — Route/label divergence.** `W4a` vs `W4b` for the PSQ's site-3 deferred RAW fire, propagated into
13 citing sites across StoreUnit/PSQ/VSQ. The conflation **originates in ADR §17** ("the PSQ's two
RAW-fire port owners are g-16's") and is repeated by the parent's `W4:58` against its own `W4a:79` and
`W4b:80` — this needs an ADR reconciliation, not only a spec sweep. Also: six dangling "parent §1.2"
cites (the table is §1.2b); `W21` has zero child citations.

**P6 — The record layer still overstates.** ADR 0043's Status line is *partly* true and *partly*
demonstrably false. **True:** `CRLF = 0` in all 15; §-structure unchanged; no live bare-`W6` citation;
`rar_reg` gone from the parent's `W6a` payload row; all ADR-fixed numbers located. **False:**
"ALL SECTIONS APPLIED … ZERO OPEN FLAGS" (P1, 21 sites); "10 fixlogs" (11 exist); the four
"unflagged errors fixed" is itself half-fixed — §19 corrected `nsLsElem` at `parent:109` while
`parent:175` still prices a scalar store at 1 credit, and `CONTEXT.md:624/:712` agree with the stale
figure [2-panel: `MA-13`]. **Also:** `plan-set` §1/§5/§6 are still honoured, §3 is historical as
recorded.

**P7 — Two claims rest on an invalid inference.** The MergeBuffer stale-arrival filter is certified by
`entry_id` being "unique per uop by construction … never aliases" (`MB:67/:82`) — the exact inference
ADR §14's R4 **amendment** ruled invalid (an entry can free and be re-allocated while an older holder
persists), and no `lq_idx` ring-distance bound appears anywhere. `VecUopEntries = 8` is called "a true
ceiling" on a decoder clamp while the `LMUL×(nf+1) ≤ 8` contract is stated normatively nowhere
(`g-V3`/`g-V4`). Both are "asserted, not proven" in the newest text.

---

## 4. Deduplication map (same seam, multiple reports)

| Seam | Reported as | Files touched |
|---|---|---|
| `is_before` operand order | `BLK-01` (BLOCKER), `RA-5` (HIGH), sibling `MA-11` [2-panel] | Block §0, RAW §0 |
| pre-STA `nsLsElem` return | `PSQ-1` (BLOCKER), `VSQ-2`, `SU-3` (source of `write_addr`'s `nsLsElem`), sibling `STG-3` | PSQ, VSQ, StoreUnit, parent W1 |
| zero-cflow free producer | `VSQ-1` (BLOCKER) | VSQ, parent, PSQ (`uop_drained` g-P5) |
| read-port bank-address half | `LDU-1` (BLOCKER), `SU-5`-adjacent | LoadUnit, Block §3.1 |
| `g-9` body-vs-tombstone | `SET-1` (HIGH), `CC-1` (BLOCKER), `PST-4` | StoreSetCL, TestbenchInjection |
| ruled-but-presented-open flags | `CC-6`, `PSQ-2`, `VSQ-3`, `PST-2`, `PST-3`, `VM-3`, `SU-4`, `SET-1` | Block, PSQ, VSQ, parent, VectorLSQ, StoreUnit, StoreSetCL, TI |
| `W4a`/`W4b` site-3 attribution | `SU-5`, `CC-2`, `PSQ-5` | parent, StoreUnit, PSQ, VSQ, RAW |
| `vsq_id` re-key residue moved to payload | `RA-3`, `PSQ-5`, `RA-4` (`nuke_out` has no `vsq_id`) | RAW §0/§1, PSQ, parent W4b |
| scalar `nsLsElem = 2` vs "1-credit" | `PST-1`, `CC-4`, `CC-5` (CONTEXT), sibling `MA-13` [2-panel] | parent §3.6, CONTEXT |
| `rar_reg` deletion incomplete | `VLQLRQ-1`, `CC-3`, `PST` census row | LRQ §0/§1/§6, parent §8:274 |
| cflow-formation ownership | `VM-1` (HIGH) | parent:19, PSQ:249 |
| frontier count "four" vs five | `PSQ-6`, `BLK-17`, sibling `MA-12` — **wording-level, not mechanism** (each cell cross-refs the fifth sibling) | PSQ, Block §0 |
| `resolved_addr` write edge | `LDU-4`, `VLQLRQ-3` [2 independent] | LoadUnit, LRQ |
| `execute_vec_load` payload arity (g-L15) | `LDU-2`, `VM-2` | VectorLSQ, LoadUnit, Block, parent W2 |
| generation pacing / `alloc_width` (g-1, g-P6) | `VLQLRQ-4`, `SU-4`, `VM-3`, `LQSupport:33` vs `LoadUnit:11` vs `Block:206` | LRQ, LQSupport, LoadUnit, Block, StoreUnit, VectorLSQ |

**Volume.** 154 finding rows (BLOCKER 5 · HIGH 45 · MEDIUM 65 · LOW 33 · EDITORIAL 6) across ten
reports; after collapsing the seams above, ≈120 unique defects, of which **5 BLOCKER, ~30 HIGH**.
Prior-panel findings re-verified: **most are genuinely fixed** — the panel re-ruled BLK-01…07,
STO-1…13, LOD-1…16, VEC-1…14, PAR-1…19 and the MC rows, and still-live items are named per report
(notably `LOD-15`, `LOD-13`, `LOD-9`, `F-22`, `PAR-16`, `PAR-17`, `STO-12/13`, `VEC-11/14`).

---

## 5. What the panel verified as GOOD

To stop the next pass re-doing this: the W-row census is **structurally complete** — all 28 parent rows
have a producer and a far-side consumer, the five §16/§17 seam rows (`g-P5` `uop_drained`, `W4a`,
`W4b`, the generation rows) landed with consumers, and no cited `W6`/`W19a`/`W22` is missing. The
ORB residency seam (`write_addr` returning per-slot `ps_idx`/`orb_idx`) **is closed on both sides**.
`sq_phys_idx`/`sq_snap`/`ps_idx`/`orb_idx` stay in one key space everywhere except the `rob_idx`
residue in `RAW:44`; `uop_id` has exactly one composition set-wide; `state_psq_credits`, `ByteMaskW`,
`credit_return`, `st_addr_ready_ptr`, `sc_released`, `xhold`, `paddr2`, `memory_type2`, `reg_offset`,
`reqNum`, `updateLFST`, `SsIdxW` are strike-note-only. `LFSTEntries == 2^SSIDW`, the §16 `g-22`
StoreSet sizing rows, `free_store`/W20, `DTLBPorts = 7` with seven named requesters, the `is_frag1` /
R4 vector-raises cut, `g-L1`/`g-L2`/`g-L12`/`g-frag1` load-side items, and §18's `accept_vec_uop`
naming convention are all correctly applied.

---

## 6. Items that need an architect ruling, not a text fix

1. **`W4`/`W4a`/`W4b` attribution** — reconcile ADR §17's own sentence before sweeping 13 citing sites
   (P5). Decide whether one row carries both PSQ RAW fires or `W4b` owns site 3 alone.
2. **The read-direction beat (B2)** — does the frozen `LoadToDCacheReq` take a sixth-port extension
   (`bank_map`/byte-key set) mirroring E5, or does a vector cflow read become multi-beat (breaking
   ADR §1's one-beat rule)? Either is ruleable; the current text is neither.
3. **Pre-STA credit return (B3)** — key `reserve_credits` by `vsq_id` and latch the reservation at the
   admission edge, or have the parent's W1 echo own the return. This decides who owns the credit ledger.
4. **Zero-cflow free (B4)** — either the PSQ/parent fires `uop_drained` for a placeholder (specify the
   producer and the cycle), or §3.2 #1a gets a second, retire-side trigger.
5. **`is_before` (B1)** — the prose, ADR 0042 and every consumer agree; the formula is the outlier. Ratify
   `is_before(a,b) ≡ 0 < ((b − a) mod 2·N) < N` and re-check the "`is_not_before(a,a)` is true" sentence.
6. **`g-V3`'s ceiling** — where does the `LMUL×(nf+1) ≤ 8` contract live normatively?
7. **RAR/RAW §0 keys** — ratify that `lq_idx` (not `rob_idx`) is RAR's age key and that `whole_line`
   widens rather than narrows the CBO match, then let §0 follow.

---

## 7. Recommended next pass (ordered)

**Pass-1 (correctness, ~6 edits):** B1 predicate + its one duplicate; B2 read-port ruling; B3 credit
transport; B4 free producer. These four are the only items that make the set unbuildable rather than
merely inconsistent.

**Pass-2 (application completeness, ~30 edits, mechanical once Pass-1 is decided):** the P1 body-vs-§8
sweep — for each of the 21 sites, move the ruling into the normative section, then reduce §8 to a
pointer. Then P2's §0/census residues (`rar_reg`, `Block:80`, `CONTEXT.md`'s UnalignQueue and 1-credit
rows, `PSQ:52/:203` "four"). Then `SET-1`/`g-9`'s missing `VEC_LFST_ENABLE` interface row.

**Pass-3 (self-containment):** the eleven P3 carriers, each needing one row in the declaring interface
table, not a paragraph.

**Pass-4 (record layer):** correct ADR 0043's Status line to the honest state (sections applied except
the eight named; N open presentations; the four admitted errors — one of them still half-fixed),
update `CONTEXT.md:624/:707–712/:797`, and **delete the numeric grep attestations** (P4) rather than
re-certify them.

**Suggested unit of work:** the cross-file seam, not the file. Every defect class in §3 was created or
survived a per-file pass; the only pass that has ever found them is the one that read two files against
each other. Reconcile with the sibling panel (`00_CONSOLIDATED_REVIEW.md`, `MA-*`/`STG-*`/`XC-*`)
before starting — its `MA-11`/`STG-3` agree with our B1/B3, and its `MA-14` adds an ADR-internal
supersession residue (ADR §13 R5 still carries the wording §14 G-6 struck).
