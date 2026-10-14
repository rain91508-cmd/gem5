# U1 — Independent Review: LSQv2_Block_Spec.md (top-level block spec)

Reviewer: U1 (independent) · Date: 2026-10-15 · Baseline: commit 004886cdf8
Sources: ADR 0043 (read in full), plan-set Rev S3, LSQv2_Block_Spec.md (813 lines, read in full), _TEMPLATE_CL_Block_Spec.md, Grep sweeps over all 15 `LSQv2_*` specs. No reviews/ content, status.md, session_log.md, or WebSearch was consulted.

---

## Findings

### U1-1
- **Severity:** M
- **Category:** faithfulness (with a self-containment dimension)
- **Location:** LSQv2_Block_Spec.md:41 (§0 `uop_id` row) vs §3.6 (:402–:422); ADR §17 `g-V4`
- **Finding:** §0's `uop_id` row cites the store-delivery notification as living in §3.6: "the notification **`set_store_delivery_done(tid, uop_id)`** (§3.6), whose payload keeps this pair precisely because it names **one** sibling's free edge". §3.6's free-interface list (`forward_query`, violation push/check, dependents broadcast, queue-internal pointers/FreeList shapes, stage handshakes, merge-buffer record format, readiness vectors, plus `amo_old_value`, `vec_exec_context`, the publication table, the violation register, ORB, NSQ) **does not declare it**. Grep: 1 occurrence in the whole Block file (the §0 citation itself).
- **Expected:** ADR §17 `g-V4`: "the STA-ack/STD-trigger notification is a **Block §3.6 free-internal interface** `set_store_delivery_done(tid, uop_id)`." The ADR names Block §3.6 as a home; the interface is declared nowhere in the Block.
- **Fix direction:** Add the `set_store_delivery_done(tid, uop_id)` row to §3.6's free-interface list (store record free edge, StoreUnit §1.2 mechanism home), so the §0 cross-ref resolves.

### U1-2
- **Category header (for the summary):** consistency
- **Severity:** M
- **Category:** consistency
- **Location:** LSQv2_Block_Spec.md:288 (§3.1 `translate_result` row); ADR §20 G-29, G-11, G-41
- **Finding:** The census row's bound cell reads "one response per outstanding `translate_req`, **matched by tag**", and its Routing clause reads "the parent fans it out to LoadUnit / StoreUnit (their `translate_result` inputs, **matching their outstanding `translate_req` `tag`**)". This is the pre-G-29 matching semantics and it contradicts the same file's own rules: §2's `ReqTagW` row states (G-29) "the tag never needs to be unique per request" and the DTLB keys in-flight state by identity `(is_sq, tlb_hint)`; §7's G-29 obligation drives **two same-tag in-flight requests** (bank-conflict split pair / multi-cflow vector store) and asserts two independent responses distinguished by `{epoch, tlb_hint}`; G-41 records the identical `(idx, is_frag1)` collision on the D-Cache side.
- **Expected:** ADR §20 G-29: "the DTLB keys its in-flight state by **identity, not by routing**" — the tag "stays on the wire as routing only"; G-11 (i): "routing is not identification", the per-request match datum is `tlb_hint`.
- **Fix direction:** Reword the row's bound and routing clauses to "routed by class, matched per request by `tlb_hint` (G-11/G-29); the tag is routing only and may repeat across in-flight requests".

### U1-3
- **Severity:** M
- **Category:** consistency (coherence dimension: the file's own test check would fail its ruled interfaces)
- **Location:** LSQv2_Block_Spec.md:68 (§0 I5) and :807 (§9 "Calls to peers … ≤ 1 call per interface per cycle (I5)"); ADR §20 M6, G-19, G-34
- **Finding:** I5 states "**one call per interface per cycle** — multi-entry payloads, never repeated calls. *Check:* per-port call counters in block tests", and §9 repeats "≤ 1 call per interface per cycle (I5)". Three ADR-ruled interfaces in this same file now legally make repeated calls per cycle with no stated carve-out: (i) `write_addr` is a **per-cflow** call, "≤ `storeAddrPorts + VStoreAddrPorts` calls/cycle" (M6, §0 `PSQCredits` row / §6.2 step 4); (ii) §3.1's `alloc_tlb_txn` row itself states the bound "≤ the store side's `translate_req` issues/cycle (≤ `DTLBPorts`/cycle)" (G-19); (iii) `fu_real_complete`'s kill compensation fires "at the IQ completion-port width per cycle; the remainder QUEUED" (G-34, §3.1 row). An implementation honoring I5's stated check would reject the ruled shapes; honoring the ruled shapes fails I5's check.
- **Expected:** ADR §20 M6: "`write_addr` is a **per-cflow** call … bound `≤ storeAddrPorts + VStoreAddrPorts` calls/cycle"; G-19 (the one new callee, multi-issue per cycle); G-34 (queued multi-fire rate). The ADR supersedes I5 for these edges; the Block never reconciles the invariant.
- **Fix direction:** Amend I5 (and §9's row) to the ruled form: "one call per interface per cycle **except the edges a §20 ruling bounds explicitly** (`write_addr`, `alloc_tlb_txn`, `fu_real_complete`), each carrying its own per-cycle bound".

### U1-4
- **Severity:** m
- **Category:** faithfulness
- **Location:** LSQv2_Block_Spec.md:308–:309 (§3.1 Status reads) and :408 (§3.6 publication table); ADR §20 ("the PSQ EXPORTS `stale_count[tid]`/`has_stale[tid]`") and §20 ("`mdp_wakeup`'s payload field is `vsq_ids`")
- **Finding:** Two §20 rulings cite Block §3 (respectively §3/§2) as a home, and the cited content is absent: (a) "Homes: **Block §3**, Parent §1/§3, LRQ §1/§4, LoadUnit §1, PSQ §1" for the PSQ's `stale_count`/`has_stale` export — §3.1's Status-reads row lists only `free_lq_entries`/`free_sq_entries`/`has_stores_to_wb`/`update_next_cycle` and §3.6's publication table lists neither; only §6.7's aggregation sentence exists. (b) "Homes: **Block §3/§2**, Parent §1/§2, LRQ §1/§3 …" for `mdp_wakeup`'s `vsq_ids` spelling — `vsq_ids` has **0 occurrences** in the Block (grep), and the Block, self-declared "the vocabulary authority for those edits" (:725), carries no row fixing the spelling for the set.
- **Expected:** ADR §20: "the PSQ declares the same pair (the marks already live on its PSQ/ORB entries, §3.9 — only the export was missing); the parent's W16 aggregation reads both"; "RULED: `vsq_ids` wins … StoreSetCL §1.2 is already correct and is now the **normative spelling**".
- **Fix direction:** Add `stale_count[tid]`/`has_stale[tid]` (PSQ export) to the §3.1 status row or §3.6 table, and a vocabulary note (in §2's width/broadcast rows or §3.6) pinning `mdp_wakeup`'s payload field as `vsq_ids`.

### U1-5
- **Severity:** m
- **Category:** faithfulness (register completeness — Block §8 vs its ADR-named homes)
- **Location:** LSQv2_Block_Spec.md:668–:798 (§8); ADR §11 TLBI bullet, §18, §19, §20 (several)
- **Finding:** §8's ADR-application register covers §12, §15, §16/§17, §13, §14 and part of §20, but omits rulings whose `Homes:` name Block §8/§3: (a) §11's TLBI bullet ("Homes: … **Block §8**") — no §8 row (the mechanism is §6.7's, but the register row is missing); (b) §18's three rulings (`g-9` has a §2.3 site but no §8 delta row; `accept_vec_uop` has the L10 site, no §8 row; `g-store-pc-carrier` is N/A but unregistered); (c) §19's `g-7`/`g-10` (sites at §3.1/§6.5, no §8 rows); (d) §20's "LRQ `scheduled` is set at GENERATION…" ("Homes: **Block §8**, Parent …") — no §8 row and the token `scheduled` has 0 Block occurrences; (e) §20 G-6's "Block §8 (the C-10 attribution gains the addendum's own citation)" — §8 carries no C-10 row; (f) §20 G-7/G-8's "Block §3.5(a) **and §8** (the producer-side citations)" — §8 has no row.
- **Expected:** The ADR's own closing note makes the per-ruling checklist binding: "a ruling is delivered as a **per-ruling checklist** — each ruling in this ADR names the files it must appear in."
- **Fix direction:** Add §8 register rows (or explicit "no Block-side site" census entries) for §11-TLBI, §18, §19, and the six §20 rulings listed above.

### U1-6
- **Severity:** m
- **Category:** duplication (home drift: content present, not at the ADR-cited home — §8's "Where this spec states it" pointers therefore mislead)
- **Location:** LSQv2_Block_Spec.md:300 (`dcache_store_pa_req`), :64/:557 (I1 / §6.4a step 1), :44/:400 (`dataValid` / §3.5(c)); ADR §13 liveness invariant, §20 NSQ HEAD PRIORITY, §20 write_data signature, §14 G-4/G-8
- **Finding:** (a) §13's ORB-no-drain liveness invariant homes "**Block §3.1**" — §3.1's `dcache_store_pa_req` row says nothing about PSQ-resident-only issue; the invariant lives at §0 I18 / §6.4a step 4 / §7. (b) §20 NSQ HEAD PRIORITY homes "**Block §3** (the admission conjunction)" — the conjunction lives at §0 I1 / §6.4a step 1; §3 carries none. (c) §20 "write_data's signature is PSQ §1.1's: `(tid, entry_id, byte_lanes, data)`" homes "Block §2/§3" — the signature is stated nowhere in the Block (only the loop at §3.5(c) and the `write_data` mention at §0 `dataValid`). (d) §14 G-4 homes "Block §2/**§3.1**" — no §3.1 census site for the RAR-lifetime statement (only §2.2's "RAR registration rides the LRQ entry"). (e) §14 G-8 homes "Block §0/§3.6/**§7**" — §7 has no G-8-specific obligation. (f) §20's `has_mask` ruling homes "Block §3/§2" — the deletion note is at §0's Merge-buffer slot row and the losing-slot re-arbitration rule is absent from the Block entirely (mechanism home MergeBuffer §1/§2).
- **Expected:** Each `Homes:` clause is the delivery contract the ADR's closing note enforces; a home that is wrong or silent defeats the checklist even when the content exists elsewhere.
- **Fix direction:** Either move one sentence of each ruling to the cited home or record the realized location in §8's row (the pattern §8 already uses for cross-ref-only items).

### U1-7
- **Severity:** m
- **Category:** consistency (clarity dimension)
- **Location:** LSQv2_Block_Spec.md:268 (§3 preamble) and :426 (§3.7) vs :17 (preamble); plan-set S3 header line 6
- **Finding:** The Block states the authority order three times with different strength: the preamble (:17) says "Where a bullet below conflicts with ADR 0043 … the ADR wins"; §3's preamble (:268) and §3.7 (:426) say "Authority: plan-set R9 > spec-set S3 > this block spec > sub-block specs; **ADR 0043 supersedes the plan-set's vector sections**" — omitting ADR 0043 from the ordered list itself, though the ADR also amends non-vector Block content (e.g. §12 R2 rewriting §2.6, §20 M1 rewriting §0).
- **Expected:** Plan-set S3 header: "Authority order: **ADR 0043 §1–§20 >** existing plan-set R9/R10 > spec-set S3/S4 > Block §2/§3/§5 > sub-block."
- **Fix direction:** State the ordered list once (§3.7) with ADR 0043 at the top and cross-ref it from §3's preamble.

### U1-8
- **Severity:** m
- **Category:** clarity (template conformance: change-history narrative inside normative cells)
- **Location:** LSQv2_Block_Spec.md:64 (§0 I1), :49–:50 (§0 frontiers / R1-amended rows), :773 (§8 G-3 row's "Amendment history of the §0 cell…"), :657 ("§2:134")
- **Finding:** Several load-bearing rule cells interleave the live rule with multi-generation amendment narrative ("was struck", "the former … is struck", "the pre-take form …", "Amendment history … recorded here so §0 stays a rule, M-18"), making the operative statement hard to extract exactly where the rule is densest (I1's admission conjunction; the five-frontier row). The template bans "change-history narrative" and sanctions only struck-marker supersession; §8's G-3 cell is pure history. Also one stale precision-cite: sweep (c) points at "§2:134" for the `IdxW(N)` formula, which now sits at :141.
- **Expected:** Template §3 ("concise — no … change-history narrative") and Appendix B.3 (supersession via strike markers, not prose history).
- **Fix direction:** Lead each cell with the operative rule; demote amendment genealogy to strike notes or §8 rows; refresh the :134 cite.

---

## COVERAGE TABLE — ADR 0043 rulings whose `Homes:` name LSQv2_Block_Spec.md

Statuses: VERIFIED = cited section located and quote-checked against the ADR text; DEFECT = see finding id; NOT-FOUND = cited home carries nothing; N/A-home = the ruling's Homes do not name this file (listed for completeness only where the task's enumeration includes it).

| ADR section | Ruling | Block homes per ADR | Status |
|---|---|---|---|
| §1–§10 (narrative) | cflow model, free-list PSQ/credits, ORB, NSQ, load-side redesign, entry/address rules, naming, commit R1–R3, StoreSet, aq/rl | (no `Homes:` clauses) | VERIFIED via §0/§2/§3.5/§6 restatements (I1/I15/§2.2/§3.5(a)/§6.2/§6.4/§6.4a/§6.5) |
| §11 | credit-metered sizing; parent publication; st_data_ready_vec retired; exec-context; create_vec_load | Block §2/§2.6/§3.6/§7 (implicit) | VERIFIED (§2.6, §3.6, §7) |
| §11 (TLBI bullet) | stale-on-entry + epoch | **Block §8** | DEFECT(U1-5d) — §6.7 carries the mechanism; §8 register row missing |
| §12 | R1 sq_snap pre-own-reserve | §0/§3.6/§6.3/§7 | VERIFIED (§0 `sq_snap`, §3.6 Q-5′, §6.3 proof, §7 R1 row) |
| §12 | R2 PSQ owns PSQCredits | §0/§2.2/§2.6 | VERIFIED |
| §12 | R3 LRQ alloc at generation | §2.3/§7 | VERIFIED (FlowIssueRate/LRQ-alloc_width at §2.3; §7 R3 row; plus §0 I12/§6.1) |
| §12 | R4 RETIRE vs FREE | §0/§2.6/§3.6/§7/§8 | VERIFIED (incl. §20 M3 two-trigger form at §6.2 step 6) |
| §13 | R5 visibility condition | §0/§3.6/§7/§8 | VERIFIED |
| §13 | R1 AMENDED (retire gate) | §0/§2.6/§3.1/§7 | VERIFIED (§3.1 retire-key note) |
| §13 | row-6b park REPLACED (G-6 nuke) | §0/§7 | VERIFIED |
| §13 | accepted ORB cost | Block §0 | VERIFIED (R1-amended row) |
| §13 | R6 SEGMENT ∧ nf=0 | **Block §8** | VERIFIED (§8's §13 table R6 row → §7 obligation) |
| §13 | liveness invariant (ORB-no-drain) | §0/§2.2/§2.6/**§3.1** | DEFECT(U1-6a) — §3.1 silent; content elsewhere |
| §14 | G-1 third RAW fire site | §0/§6.4a/§6.7/§2.6/§4/§7/§8 | VERIFIED (three fire sites at §6.4a step 2; M1 carve-out scoping applied) |
| §14 | G-2 cflow beat / VLEN width | §2.1/§2.3/§3.1/§3.4/§7/§8 | VERIFIED (§2.3 site marginal — see U1-6 pattern) |
| §14 | G-3 retire_ready + F1-A settled escape | §0/§2.6/§3.6/§7/§8 | VERIFIED |
| §14 | G-4 RAR lifetime | §2/**§3.1**/§8-adjacent | DEFECT(U1-6d) — §3.1 site absent; §2.2 row present |
| §14 | G-5 match-site-only I16 | §0 | VERIFIED (I16 two sites) |
| §14 | G-6 nuke = squash+refetch | §0/§7 | VERIFIED (§3.5(a) two replay kinds; §6.1/§6.4) |
| §14 | G-7 tlb_walk_done split | §2/§3.1/§3.6/§6.7/§7 | VERIFIED (as amended by §20 G-10/G-30) |
| §14 | G-8 promoted() → visibility | §0/§3.6/**§7** | DEFECT(U1-6e) — §0/§3.6 present; §7 obligation absent |
| §14 | G-9 ORB data-only credit | §0/§2.6/§7 | VERIFIED at §0/§2.6 (four-mutator exhaustiveness); §7 none (tolerated — cross-ref-only pattern) |
| §14 | G-10 cancel carrier | §2.6 | VERIFIED (superseded-by-R1 form + G-38 retarget carried) |
| §14 | G-11 load record free | §2.6/§4/§6.4a/§7/§8 | VERIFIED |
| §14 | G-12 marks on pending table | §3.1/§3.5/§3.6/§4/§7 | VERIFIED at §3.6/§6.4 (§3.1/§4/§7 marginal) |
| §14 | G-13 high-side Nack | §0/§8 | VERIFIED (superseded-by-R4 markers at §0/§3.4/§8) |
| §14 | F1-B once-per-(cflow,epoch) | (PSQ/RAW/StoreUnit homes) | VERIFIED at §6.4a step 2(iii)/§7 |
| §14 | R4 AMENDMENT (ring-distance) | §0/§2 | VERIFIED (I19 + §2 VSQSize tier note + §7 G-18) |
| §14 | R3 AMENDMENT (generation_alloc returns lrq_idx) | §3.5/§3.6 | VERIFIED (H10 note closed by g-L15) |
| §15 | R1 PSQ computes credit_return (+M2 key, +G-1 third branch) | §2.6 | VERIFIED (three-branch form at §2.6/§0) |
| §15 | R2 zero-participation load (+§20 G-12/G-21 store half) | §3.5/§7 | VERIFIED (§6.4 step 4, §7 R2 row, §8 rows) |
| §15 | R3 DTLBPorts=7 | §2.3/§2.6 | VERIFIED (census derivation matches) |
| §15 | R4 two cflows, UQ deleted | §0/§2/§2.6/§4/§6.2/§7/§8 | VERIFIED (incl. M5 line-index at §2.1/§6.2 step 2) |
| §15 | R5 G-11 scoped to VectorLSQ record | §2.2/§2.6/§4 | VERIFIED |
| §16 | g-P5 uop_drained W-row | **Block §8** | VERIFIED (§8 §16/17 census note + §6.2 step 6) |
| §16 | g-1/g-P6 pacing pair | §2.3/§7 | VERIFIED |
| §16 | g-15 map builder = StoreUnit STA | **Block §4** | VERIFIED (rows 12/13) |
| §16 | g-16 W4a entry-driven re-issue | **Block §0** | VERIFIED (ORB row) |
| §16 | g-L15 mb_index/lq_idx on port | §3.5/§3.6/§7 | VERIFIED |
| §16 | g-cc-split DTLBPorts holds | **Block §8** | VERIFIED (§8 census note) |
| §16 | g-V6 squashed carrier | §3.5/§7 | VERIFIED (as amended by G-15/G-15a/G-49) |
| §16 | g-L11 fifth frontier | §0/§2.6/§3.6/§7 | VERIFIED |
| §17 | sizing g-2/g-3/g-4/g-V3/S1a | §2/§2.1/§2.2/§2.4/§2.6/§3.5 | VERIFIED (all values present and arithmetically consistent: ORB 16/8, NSQ 16, LsInstEntries formula, MaxThreads=1, tier table) |
| §17 | g-22 StoreSet sizes | §2/§2.2/§7 | VERIFIED (1024/64/250000/8192 + provenance) |
| §17 | g-11/g-13/g-17/g-19b/g-L13 | §0/§2/§3.1/§3.6/§7 | VERIFIED (g-13 at §6.4a step 5/§8; g-L13 correctly absent) |
| §17 | g-V7…g-V10 | §3.5/§3.6/§7 | VERIFIED (vl_new §3.5(b); seqnum ban §7; G-43 §7) |
| §17 | g-V4 set_store_delivery_done | **§3.5/§3.6/§7** | DEFECT(U1-1) — §3.6 declaration missing; §0 cross-ref dangles |
| §17 | g-V5/g-P4/g-P9 | §3.5/§3.6/§7 | VERIFIED |
| §17 | singletons (g-P2/g-18/g-frag1/g-21/g-testplan/…) | §2/§2.1/§3.1/§3.5/§7 | VERIFIED (g-P2 at §6.2 step 2; g-frag1/M5 at §2.1; g-21 §7; g-testplan §4) |
| §17 | register integrity | **Block §7** | VERIFIED (sweep (f), tombstone purity) |
| §18 | g-9 slvpredctl.VEC_LFST_ENABLE | §2.2/§2.3/§7 | VERIFIED at §2.3 (§2.2/§7 sites absent — tolerated; see U1-5c for the §8 gap) |
| §18 | accept_vec_uop convention | **Block §2.3** | VERIFIED (L10 note) |
| §18 | g-store-pc-carrier | (no Block home) | N/A-home |
| §19 | g-7 bc_free_sq_entries formula | §3.1/§7 | VERIFIED at §3.1 (`min(VSQ-free, floor(free_credits/2))`); §7 correctly none (test moved to parent) |
| §19 | g-10 barrier_processed setter | §3.6/§6.5 | VERIFIED |
| §20 | M1 sta_done vacuity fix | §0/§2.6/§3.6/§6.2/§6.4a/§7/§8 | VERIFIED (§0 `sta_done` row + both fact rows + all five frontier folds) |
| §20 | M2 reserve_credits keyed by vsq_id | §2/§3/§8-adjacent | VERIFIED (§0/§2.6/§8) |
| §20 | M3 placeholder free trigger | §2/§3/§8-adjacent | VERIFIED (§6.2 step 6 two triggers; §6.4a step 5) |
| §20 | M4 shape on both execute ports | **§3.5(a)** | VERIFIED (8-field tuple on both rows) |
| §20 | M5 is_frag1 = line index | **§2.1** (§2.3 dropped as phantom by the ADR itself) | VERIFIED |
| §20 | M6 write_addr per-cflow | §0/§2.6/§6.2/§7/§8 | VERIFIED (but see U1-3's I5 tension) |
| §20 | W4a/W4b attribution | (no Block home) | N/A-home |
| §20 | ORBSize reconciliation | §2.2/§2.3/§2.4/§2.6/§8 | VERIFIED (SIZE vs RATIONALE stated; struck absorb-claim marked) |
| §20 | UnalignQueue tombstone (ADR-internal) | "spec set needs no edit" | VERIFIED (Block markers consistent) |
| §20 | case-collision ids | **Block §3** | PARTIAL — disambiguation carried at §7/§8 (G-13 vs g-13, G-10 vs g-10), not §3; tolerated (m, folded into U1-6 class) |
| §20 | vsq_ids spelling | **§3/§2** | DEFECT(U1-4b) — 0 occurrences |
| §20 | record split uops[]→ls_insts[] | §2/§4 | VERIFIED (§2.2/§2.4/§2.6/§4/§7/§8) |
| §20 | elem_to_cflow per-entry buffer | §2/§3 | VERIFIED (§3.5(c)/§6.4a step 3/§8) |
| §20 | xlate_epoch stored | (no Block home) | N/A-home |
| §20 | PSQ exports stale_count/has_stale | **§3** | DEFECT(U1-4a) |
| §20 | link list explicit (link_next/link_head) | §0 I20 + §3.5(c)/§3 | VERIFIED |
| §20 | entries[i].fault kept + producer | §2/§3 | VERIFIED loosely (I20 four-field row; consumer at §6.4a/§8 g-13) |
| §20 | mark_store_addr_ready shrinks to (vsq_id) | §3/§2 | VERIFIED (§6.2 step 2 + §3.1 port row) |
| §20 | NSQ HEAD PRIORITY | **§3** (admission conjunction) | DEFECT(U1-6b) — content at §0 I1/§6.4a, correct post-take (G-28) form; cited home silent |
| §20 | LRQ scheduled set-at-generation | **§8** | DEFECT(U1-5d) |
| §20 | has_mask single field / re-arbitration | §3/§2 | PARTIAL (U1-6f) — §0 deletion note present; re-arbitration absent |
| §20 | R4 ring-distance constructed | §7/§0-adjacent | VERIFIED (G-18 bullet) |
| §20 | nuke_out store_vsq_id | (no Block home) | N/A-home |
| §20 | write_data signature | **§2/§3** | DEFECT(U1-6c) |
| §20 | G-1 (§20) partial-alloc cancel | §2/§3/§8-adjacent | VERIFIED (third branch at §2.6) |
| §20 | G-2 (§20) drained carries sta_done | §0 (I18/frontiers row) | VERIFIED |
| §20 | G-3 (§20) sta_done clears at admission | §0/§2.6 | VERIFIED |
| §20 | G-5 (§20) LSQ→IQ interface | §3.5(a)/§1.2/§3 | VERIFIED at §3.5(a)/§3.1/§3.5(d) (ADR's "§1.2" is an ADR-internal phantom; W1 payload is §3.1) |
| §20 | G-6 (§20) E2 addendum scope-lock | §3.1/§3.3/**§8** | PARTIAL (U1-5e) — §3.1/§3.3 present; §8 C-10 citation absent |
| §20 | G-7/G-8 (§20) ReadOperand/WriteBack owners | §3.5(a) + §8 | PARTIAL (U1-5f) — §3.5 citations present; §8 row absent |
| §20 | G-9 (§20) M5 scoped to translate_req | (M5's corrected list; §2.1 note) | VERIFIED |
| §20 | G-10 (§20) re-arm on the mark | §6.7/§7 | VERIFIED |
| §20 | G-11 (§20) store TLB txn table | §7 (+§2 TLBTxnN/§3.1 census) | VERIFIED |
| §20 | G-12 (§20) zero-participation store | §0/§7/§6 | VERIFIED |
| §20 | G-13 (§20) vl/vstart instruction-level | all participation-formula sites | VERIFIED (three-term formula with uop_idx at §0/§3.5(b)/§6.4/§7/§8) |
| §20 | G-14 (§20) free_width drain rate | §2 + §7 | VERIFIED (row + `LRQSize % free_width == 0` + burst test) |
| §20 | G-15 (§20) create_vec_load.squashed | §3.5(b)/§7 | VERIFIED (G-15a split stated) |
| §20 | G-16 (§20) identity outlives kill | §7 | VERIFIED |
| §20 | G-17 (§20) LsInstEntries | §2/§2.6/§7 | VERIFIED (row + VectorLsIqSize row + gate + sweep) |
| §20 | G-18 (§20) VSQ age key n+2 | §0/§2/§7 | VERIFIED |
| §20 | G-19 (§20) alloc_tlb_txn callee | §3.1 census | VERIFIED |
| §20 | G-20 (§20) epoch on request | §3.1/§2 | VERIFIED (EpochW row) |
| §20 | G-21 (§20) FREE follows RETIRE | §6-adjacent/§7 | VERIFIED (§6.4a step 5) |
| §20 | G-22 (§20) credit release fan-out | §3.1 (conditional)/§7 | VERIFIED (§7 G-12/G-22 bullet; §3.1 conditional home correctly unused) |
| §20 | G-23 (§20) clear-at-admission doctrine | §0 | VERIFIED (I20) |
| §20 | G-24 (§20) asserts:/Gate 4 | §7 | VERIFIED |
| §20 | G-25 (§20) standing ORB exchange | §7/§0 | VERIFIED |
| §20 | G-26 (§20) drain cursor defers | §7 | VERIFIED |
| §20 | G-27 (§20) running avail + bundle bound | §2/§0/§7 | VERIFIED |
| §20 | G-28 (§20) head priority post-take | §0 | VERIFIED |
| §20 | G-29 (§20) DTLB identity keying | §2.1-adjacent/§7 | VERIFIED (but see U1-2: the translate_result row retains stale "matched by tag") |
| §20 | G-30 (§20) epoch advances at mark | §6.7/§7 | VERIFIED |
| §20 | G-31 (§20) Nacked slot fields; line_idx deleted | §3.1/§2.1/§7 | VERIFIED |
| §20 | G-32 (§20) fault clip at producer and retry | §7 | VERIFIED |
| §20 | G-33 (§20) LQIdW split | §2/§0/§7 | VERIFIED |
| §20 | G-34 (§20) kill_real_complete identity/rate | §3.1/§7 | VERIFIED |
| §20 | G-35 (§20) per-cflow partial writeback | §3.5(a) | VERIFIED |
| §20 | G-36 (§20) RAW CAM bypass | §7 | VERIFIED |
| §20 | G-37 (§20) RAR width separation | §7 | VERIFIED |
| §20 | G-38 (§20) squash boundary = ROB slot | §6.6/§3.1/§7 | VERIFIED |
| §20 | G-39 (§20) dispatch echo producer | §3.5(d)/§3.1/§3/§7 | VERIFIED |
| §20 | G-40 (§20) redirect source | §0/§3.1/§7 | VERIFIED |
| §20 | G-41 (§20) cflow_hint | §3.1/§7 | VERIFIED |
| §20 | G-42 (§20) mark-and-drain | §6.6/§7 | VERIFIED (full five-property restatement at §6.6) |
| §20 | G-43 (§20) value-equality test-layer | §7 | VERIFIED |
| §20 | G-44 (§20) NC head-hold | §0 I11/§5/§7 | VERIFIED (local-derivation form carried) |
| §20 | G-45 (§20) vector early per-uop | §3.1/§7 | VERIFIED |
| §20 | G-46 (§20) minimal ORB override | §2.2/§2.4/§2.6/§7 | VERIFIED (arithmetic 24 ≥ 22 consistent everywhere) |
| §20 | G-47 (§20) gate suite | §7 | VERIFIED |
| §20 | G-48 (§20) VLQ hold | §0 I19/§7 | VERIFIED |
| §20 | G-49 (§20) below-vstart unification | §0/§7 | VERIFIED |

**Superseded-model sweep (Grep, all 15 specs):** per-flow PSQ slots, marker bundle, born-`vec_inactive`, in-entry `paddr2`/`memory_type2`, LRQ==VLQ tie, `st_data_ready_vec`, whole-chunk splice, F-59…F-62 directions, seqnum-as-key, UnalignQueue/`xhold`/high-side re-inject, per-flow ranges/whole-range marking, `sc_released`/`non_spec_release`, `VecUopEntries`, `mark_store_addr_ready`'s `ssid`/`storeSetHit`, phantom `promoted(block_ref)`, `rar_reg`, `sq_idxs`, `uops[]` per-uop record, per-uop vl/vstart pre-slices, `free_width`-as-accept-cap, `is_frag1` store-side class discriminator, `line_idx`, within-bundle subtraction — **every occurrence is inside a strike note, tombstone, or explicit supersession marker; zero live normative uses found.** (Block §8's struck-row tables and §0's struck rows are the sanctioned record.)

---

## Totals

By severity: **B = 0 · M = 3 (U1-1, U1-2, U1-3) · m = 5 (U1-4…U1-8)**

By category: faithfulness 3 (U1-1, U1-4, U1-5) · consistency 3 (U1-2, U1-3, U1-7) · duplication 1 (U1-6) · clarity 1 (U1-8)

## Three most important findings

1. **U1-2** — §3.1's `translate_result` census row still says responses are "matched by tag", contradicting G-29/G-11's identity-keying ruling (tags are explicitly non-unique per request) and the file's own G-29 test obligation; an implementer keying response matching on the tag recreates the exact defect G-29 closed.
2. **U1-3** — I5 ("one call per interface per cycle, never repeated calls") and §9's identical row are unreconciled with three §20-ruled multi-call-per-cycle interfaces (`write_addr` per-cflow ≤ 3/cycle, `alloc_tlb_txn` ≤ DTLBPorts/cycle, `fu_real_complete` at port width); I5's own stated check fails the ruled shapes.
3. **U1-1** — `set_store_delivery_done(tid, uop_id)`, ruled by §17 `g-V4` as a Block §3.6 free-internal interface, is declared nowhere in §3.6 (the §0 `uop_id` row's citation dangles) — the store record's free edge has no declared callee in the set's entry-point interface section.
