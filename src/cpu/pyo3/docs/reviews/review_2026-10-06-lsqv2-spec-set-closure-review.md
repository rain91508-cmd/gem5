# Review: LSQv2 spec set closure — `edcbfe4d96` + `343ccf84b6` (2026-10-06)

**Scope.** The two commits that re-architected and then closed the 15-file LSQv2 spec set
(`src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md`):

- `edcbfe4d96` — ADR 0043 (cflow/gather-scatter architecture, Q1–Q40) + the Gate-2 re-audit of all 15 specs (220 audit rows).
- `343ccf84b6` — applied the two independent Gate-2 reviews (~44 findings; Review A H1–H13/M1–M22/L1–L10, Review B F1/C1/F3/S1/Q1), the architect rulings R1–R4 (ADR §12), and R5/R6 (ADR §13), claiming "all 15 LSQv2 specs are now consistent end-to-end".

`ad9903b463` (HEAD) touched only `status.md`; all spec files are identical to `343ccf84b6`. All
line numbers below are HEAD line numbers.

**Method.** Six parallel review panels, each grading its spec family at full depth against the
authorities, plus one cross-cutting faithfulness/record sweep: (1) Block + LSQParentCL;
(2) PSQ + VSQ + StoreUnit; (3) VLQ + LRQ + LoadUnit; (4) LQSupport + RAR + RAW + StoreSetCL;
(5) VectorLSQ + MergeBuffer + TestbenchInjection; (6) ADR-0043/plan-set mapping, superseded-term
grep sweep, name uniformity, g-list disposition, record integrity, dead links. The main agent
cross-checked the six reports at the family seams, deduplicated, and personally re-verified every
F1 and the highest-priority C1 against the text before accepting them.

**Authorities graded against.** ADR 0043
(`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`, §1–§13);
plan-set `2026-10-03-plan-set-lsq-v2-refinement.md` (§2–§4 items, as superseded by ADR 0043's
Consequences); the prior Gate-2 reviews and their adjudication/fix records
(`response_2026-10-05-gate2-cflow-spec-reviews.md`, `fixlog_2026-10-05-gateABC-*.md`,
`fixlog_2026-10-05-R5R6.md`); `CONTEXT.md` term records.

**Severity scale** (same as the prior reviews): **F1** = blocks implementation (missing mechanism,
correctness-path contradiction, protocol hole) · **C1** = consistency/self-containedness defect ·
**L1** = editorial.

---

## 1. Executive verdict

**The translation of ADR 0043 into the 15 specs is faithful, and every finding of the two Gate-2
reviews that `343ccf84b6` claims to fix is verifiably fixed at HEAD** — including all four §12
rulings (R1–R4), the §13 amendments (R5, R1-amended, R6, the ORB liveness invariant), zero live
uses of any of the 13 superseded terms, uniform shared naming, and zero dead links. The prior
reviews' headline defects (the AMO-DRAIN cycle, the visibility gate with no consumer, `atom_w`,
the `uop_id`/`sq_phys_idx` key spaces, the credit double-owner, the LRQ triple-birth, the MB beat
shape) are all closed in text.

**The set is not yet implementation-ready, however.** The closure pass itself introduced or left
behind **two new F1s — both on the newest, least-examined machinery (the R1-amended retire gate and
the RAR/LRQ interface)** — plus 22 C1s (five of them correctness-carrying) and ~15 L1s. The two F1s:

- **F1-1 — a store cflow whose translation Nacks or is TLBI-staled is never presented to RAW, so
  `raw-check-complete` is unsatisfiable for it: under the R1-amended retire gate the store can
  never retire (ROB-head deadlock on the ordinary TLB-miss path), and its real post-re-translation
  address never queries RAW, so an older registered load aliasing it is never nuked (missed
  violation → architectural corruption).** Found independently by the store and load-support panels.
- **F1-2 — the LRQ spec frees the RAR registration "with the entry" at load completion, while
  RAR's release law requires the registration to outlive completion whenever an older load is
  unfinished; and the registration is listed in the LRQ birth payload although it is only created
  at s2.** A missed `flushAfter` window plus an unimplementable birth edge.

Both F1s, all five correctness-carrying C1s, and the stale-record items have stated, text-level fix
directions; **no new architecture is needed.** Recommendation: **one focused docs pass (§8) plus an
architect nod on the ratification queue (§7) before Batch-1 implementation starts.** The Batch-1
Lane-A suites are affected: VLQ and LQSupport (post-fix) are clean, but F1-2 sits on RAR/LRQ and
F1-1 touches RAW's store side.

---

## 2. Faithfulness to ADR 0043 and the plan-set

### 2.1 ADR §1–§11 (architecture) — every mechanism has a spec home

The sweep mapped each ADR mechanism to its spec homes; verdicts: **FAITHFUL** for all of §1
(cflow/bank geometry, operand delivery, replay never re-reads operands), §2 (free-list PSQ,
nsLsElem/psLsElem, masked-off flows allocate nothing, B-5/B-9/B-10), §2a (drain order, K beats,
`storesInFlight` counts entries), §3 (VSQ-id age matrix, home = VSQ), §4 (uniform line+bitmap key,
youngest match — with one narrowing noted in §7 below), §5 (ORB full swap, reader-guard at all 9
sites, visibility pillar), §6 (vector-only NSQ), §6a (VLQ per-uop / LRQ per-cflow / per-uop MDP
gates / MergeBuffer shape / exec-context call), §7 (single address, scalar-only UnalignQueue,
vector unaligned raises — F-61/F-62 superseded), §7a (naming sweep landed), §8 (D-1=B, R1/R2/R3,
vstart three-case, STD routing, STD-before-STA), §9 (CSR-gated per-uop vector LFST, SSIT at
instruction PC), §10 (VSQ-only placeholders + five of six companions; AMO-DRAIN scope AMO+LR+SC;
the C-2/C-3/C-8/C-9/C-10 package; retention package G-5/G-6; VSQ-id frontiers), §11 (TLBI
stale-on-entry + epoch; class-pending violation register; addressed CBOs as real entries; scalar
in-line/cross-line misalignment; credit-edge admission; entry-driven Nack retry; `fu_early_complete`
dedup; credit-metered sizing; the parent publication table incl. `st_data_ready_vec` RETIRED;
exec-context call ratified; per-uop `create_vec_load`).

Two exceptions:

| ADR item | Verdict | Defect |
|---|---|---|
| **§10 companion (2)** — "the addr-ready frontier holds at `barrier ∧ ¬processed`" | **PARTIAL → C1-1 (correctness-carrying)** | VSQ §3.6 #2 states the hold, but both **normative definitions of the published frontier omit it**: `LSQParentCL:134` ("the oldest VSQ entry **(with store bytes)** not yet fully address-visible") and PSQ §3.8 use the same form — a barrier placeholder has no store bytes, so the published frontier that consumers actually read (C_MA, C_ST/AMO-DRAIN sites) passes an unprocessed barrier. Post-R5, the visibility frontier's barrier clause does not substitute (a barrier never fires a nuke). |
| **§12 R1 apply-site** — "Apply: Block §3.5(a)/§6.3" | **PARTIAL → L1-e** | The R1 substance (pre-own-reserve + the empty-window proof) is fully present at Block §0/§3.6/§6.3 (verified: Block:438–442), but **§3.5(a) contains no sq_snap/AMO content at all** — the dispatch-routing sections never state the SQ-half-first order the R1 proof depends on. The consolidated fixlog's "Block §3.5(a)" claim does not match the text. One sentence in §3.5(a) or Parent §3.1 closes it. |

The ADR's **Consequences** supersessions all verify in text: B-13 closes by construction; A-2
closes; F-61/F-62 superseded; Q-2(b) marker bundles and born-`vec_inactive` deleted; SG-5/SG-7/SG-8
closed; `st_data_ready_vec` retired at every former consumer; VLD-NSQ withdrawn with no residue;
`numLsElem` → nsLsElem/psLsElem sweep complete. The **Rejected alternatives** list matches what the
specs implement (e.g. PSQ-position frontiers replaced by VSQ-id pointers; IQ re-issue for Nacks
replaced by entry-driven retry).

### 2.2 §12 R1–R4 and §13 R5/R6 — correctly applied everywhere they land

- **R1 (sq_snap = pre-own-reserve):** VSQ §3.3a, Block §0/§3.6/§6.3, LoadUnit §3.9 (the *proof*
  with both preconditions), RAW §0/§1.1/§2, StoreUnit §3.3 — mutually consistent; M9's empty-window
  claim is now proven, not asserted.
- **R2 (PSQ owns `free_credits`):** single owner verified; parent FF deleted with a census assert
  (Parent:206); LQSupport §1.1a/§5/§7 re-worded — but see C1-19 (LQSupport §0 residue).
- **R3 (LRQ generation allocation):** `generation_alloc` with the `free_count ≥ k` atomic combined
  prealloc; the s3 hard-raise moved to generation. Note: the s3 `enqueue` edge is specified as the
  **fate edge** (complete→free / replay→reuse), a deliberate one-sentence widening of the ADR's
  literal "replay re-enqueue only" — recorded in the fixlog, **needs ratification** (§7).
- **R4 (retire vs free/dealloc):** three-pointer VSQ table; "clear `allocated` at retire" struck;
  Block §6.2/§8 aligned — but Block cites the dealloc pointer under the VLQ's name
  `state_deq_ptr` (C1-11).
- **R5 + R1-amended:** the visibility key is applied end-to-end (RAW §0/§1.1/§1.3/§3.1/§3.2/§4 ↔
  LRQ §3.2a/§1.2 ↔ LoadUnit struck row 6b ↔ Parent:136 ↔ PSQ §3.8), the row-6b park remains only
  for the D-Cache wait, and the three-conjunct retire gate (executed ∧ cflows PSQ-resident ∧ RAW
  check complete) is stated identically in VSQ §3.2, Parent W12/§3.3, Block §6.2/§6.4a, and
  StoreUnit ("one of three conjuncts"). The ORB-no-drain liveness invariant is carried in PSQ
  §0/§3.5/§3.6 and Block I18. **But the amended gate's producer side has the F1-1 hole and the
  phrasing defects C1-6/C1-9 below.**
- **R6 (SEGMENT ∧ nf=0 hard-raise):** VectorLSQ §3.1 #1 + the nf = field-count−1 semantics; the
  B-2 SEGMENT fix (`nsLsElem = VLEN/EEW` per uop with `field_idx`) removes the H1 width overflow.

### 2.3 Surviving plan-set items — all carried or superseded-with-note, one unowned

A-2, A-4, A-6, A-17, A-20 (+SG-1/2/3), A-21/HD-1, Gap-2, SG-6, SG-9, B-14/B-15/B-16, B-9/B-10,
B-11 (superseded by the ADR §11 knob form — the two framings agree), D-6 (principle ruled, tier
values correctly flagged g-4), C-6/C-7, C-11/C-12, G-5/G-6/G-8, HD-3 (superseded by §11's CBO
classes), Q-5/E4a, F-7/C-5: all verified in text. **One unowned decision:**

> **Gap-1 (record `predicated` as vestigial in Block §3.1/§8) was never applied.** No "vestigial"
> note exists in any of the 15 specs; Block §3.1's frozen `execute_load` still lists `predicated`
> verbatim with no note, while LoadUnit §1.1 says v2 drops it. Folded into C1-7.

### 2.4 Term sweep, naming, links, CONTEXT

- **Superseded terms: zero live uses** for all 13 greped symbols (`state_psq_credits`,
  `ByteMaskW`, `sc_released`, `st_addr_ready_ptr/_vec`, `numLsElem`, `mark_range_committed`,
  `set_can_wb_range`, `paddr2`, `reg_offset`, `flow_map`, `vec_inactive`, `is_fence_store` —
  frozen-arg exception honored). Every hit is a strike, a FIX note, a census assert, or a
  definition-by-repurposing. The fixlog's claim verifies.
- **Shared-name uniformity holds**: `uop_id := (entry_id, uop_idx)` in all 8 keying files;
  `sq_phys_idx` ≡ VSQ id (PSQ/StoreUnit/Block agree); `sq_snap` = pre-own-reserve VSQ id
  (LoadUnit/LRQ/RAW/VSQ agree); `st_addr_ready_frontier` with no `_ptr`/`_vec`. Two cosmetic
  drifts: `st_addr_ready` vs `st_addr_ready_frontier` spelling (L1), and Block's own `(rob_idx,
  uopIdx)` glosses of `uop_id` (C1-8).
- **Dead links: 0** (L2's 10 + the 11th all fixed; scripted check over all markdown targets in the
  15 specs). L1's dangling §6a refs gone; `uopNum`/`vl_eff`/`sc_rec` all defined.
- **CONTEXT.md**: nsLsElem/psLsElem/cflow/ORB/VSQ id/visibility frontier/sq_snap/bankaddr present;
  R5/R6 records present. **Missing as exact coined symbols: `uop_id` and `elem_to_cflow`** (concepts
  exist only as prose) — the promised Gate-C coined-terms pass was not completed for these two (L1).

---

## 3. Fix verification of the Gate-A/B/C wave (~44 findings)

Every finding the response doc adjudicated as fixed was re-verified at HEAD by the panels. All
verify, including the four cross-family leftovers (keep-window → `redirect_clean`;
`field_idx`/`chunk_idx` in Block §3.5(a); the §3.1 frozen-vs-extended note; RAW's
`store_addr_writeback ≤ MaxFlowNum`). Representative evidence: H1/B-2 (Block:296 strike +
`NsLsElemW` correct), H2/M9 (Block:438–442 proof), H3 (VSQ:101 strike), H4/H5 (`uop_id` canonical),
H6 (PSQ:33 "`sq_phys_idx` is NOT an entry id"), H7 (PSQ:110 single-owner; parent FF deleted), H9
(LRQ:36–38/:97), H10 (PSQ:40 + RAW:40), H11 (LQSupport:56 `BytePresentW`), H12 (RAW:84 the clause
STRUCK with the plain statement), H13 (byte-key sets on PSQ:158 / MB:46 / LoadUnit:79), F1-2
(LoadUnit:69 `atom_w`), M3 (LRQ:80 VA in `resolved_addr`), M4 (parent:209 epoch LEVEL), M5
(LRQ:54 + parent:140), M6 (VSQ owns; LQSupport:110 corrected), M7 (both halves), M8 ([g-16]
declared), M10 (Block:220 + StoreUnit:52), M11 (parent:124 struck), M12 (StoreSet:119), M13
(Block:468), M14 ([g-17] stated), M16 (MB:55 `(tid, [(lq_idx, rob_idx)])`), M17 (parent W2a sole
producer), M18 (Block/StoreUnit/TB/VectorLSQ — LoadUnit missing, C1-4), C1-2 (C1-2 free form),
C1-5 (one-registration law, both sides), C1-7 (PSQ:127 CBO Blockers), C1-10a/b (declared).

**The pattern in what remains:** the fix waves edited the deep, normative sites but left **§0-level
summary bullets and cross-file flags stale in four files** (LQSupport §0:18, RAW §0:21,
Parent:134's consumer column, VectorLSQ:122/:205, VLQ:34/:35/:191, LoadUnit:76) and did not
re-declare Block §3.1's scalar execute rows. Those residues are C1-7/C1-9/C1-17/C1-19/C1-23 below.

---

## 4. New findings — F1 (blocks implementation)

### F1-1 — No RAW fire site exists for a post-Nack/TLBI store cflow: `raw-check-complete` is unsatisfiable, deadlocking the amended retire gate and dropping the violation check on the re-translation path

**Found independently by the store panel (PSQ/StoreUnit side) and the load-support panel (RAW
side); evidence re-verified by the main agent.**

The R1-amended retire gate requires `raw-check-complete` (PSQ:143 conjunct iii). Its operational
definition (PSQ:147):

> "`raw-check-complete`: true ⟺ … every one of its cflow slots has been presented to RAW (§3.6's
> fire: the STA-s1 fire for straight-to-PSQ cflows, fired by the StoreUnit; the **promotion-time**
> fire for ORB-routed cflows…) … A Nacked/stale cflow's check cannot complete until its fresh
> translation lands"

But there is **no third fire site** for the fresh-translation event:

- A Nacked cflow gets **no STA-s1 fire** — StoreUnit:131: "Miss (translate Nack): … **no RAW call**,
  no LFST (the TLB-missing cflow's address is untrustworthy)".
- Being PSQ-resident (not ORB-routed), it gets **no promotion fire** either.
- PSQ §3.9's fresh-result handler only "clears the mark and writes the address fields" — no fire.

**Consequences.** (a) *Retire deadlock:* for a store with any Nacked/TLBI-staled cflow,
`raw-check-complete` can never become true, so under the three-conjunct gate the store never
retires and holds the ROB head forever — on the **ordinary TLB-miss path**, not a corner case.
(b) *Missed violation → corruption:* the store's real post-re-translation address is never
presented to RAW (`store_addr_writeback`), so an older registered load whose line aliases the real
PA is never nuked; the store then retires, drains, and overwrites memory behind the load's retired
back. (c) A third unsatisfiable class in the same definition: PSQ:143 sets the mark "regardless of
`has_exception`", but a faulting store fires no RAW call either (StoreUnit:132 "the PA is moot") —
read literally, every faulting store with an older in-flight load also hangs the head. (d)
Corroborating residue: RAW:40's `tlb_miss=True` payload field and RAW §3.3 #4's
"`nuke_out.valid = detected ∧ ¬S.tlb_miss`" suppression anticipate untrustworthy-address store
payloads that **no spec any longer produces** — producer-less dead logic as wired.

**Fix direction (text-level, but touches a discipline — see §7 item 4):** declare a **third
deferred fire** — the PSQ's fresh epoch-stamped-result handler (§3.9) fires the deferred slot in
the C1-10a promotion-fire form, tagged with the new epoch and **replacing** (not duplicating) the
pre-TLBI registration; carve the once-per-cflow rule (StoreUnit §3.5 #3) as "once per
**(cflow, epoch)**"; add the one-sentence `has_exception` carve-out ("a `has_exception` cflow's
check is trivially complete — no query fires"); and either strike RAW's `tlb_miss` field or keep it
only for the in-flight-pass case with the same post-result fire rule.

### F1-2 — The LRQ frees the RAR registration at entry completion, contradicting RAR's release law; and the registration sits in a birth payload where it cannot exist

**Evidence.** LRQ:101: "**Complete** …: **free** `sched_index` (and with it `rar_reg` — the RAR
registration dies with the entry)"; LRQ:86: "the registration is born with the entry, moves with it
through replays, and **dies with it**". But RAR's release law (RAR §3.3 #1, verified at RAR:95) is
`deq_not_block` = `¬is_before(ld_wb_ptr, entries[i].lq_idx)` — the registration must outlive the
load's own completion while **any older load is unfinished** (an older querier must still match the
registered entry; `ld_wb_ptr` cannot pass the registrant until every older load has completed and
dequeued). Revoking at LRQ free closes exactly the window RAR exists for → **missed `flushAfter`**
(the only protection against older-load-reads-new-data). Second half: LRQ:37's birth payload
carries `rar_reg` and LRQ:91 writes it at `generation_alloc`, but the registration is created at
the cflow's **s2** (`alloc_and_query`) — no value exists at birth; the birth edge is unimplementable
as written.

**Fix direction:** RAR owns the lifetime (born at s2, freed by `deq_not_block`/squash/revoke); the
LRQ entry's `rar_reg` field becomes a back-reference or is deleted (RAR's `lrq_idx` already carries
the association); strike "dies with the entry" at all four LRQ sites; pin the birth payload to
VA + VA-derivable bank map + the `uop` record, with the PA half's first write stated on the
replay-kind payload (see C1-15).

---

## 5. New findings — C1 (consistency / self-containedness)

★ = correctness-carrying: gate implementation start on this path until fixed.

| # | Where | Defect (evidence) | Fix direction |
|---|---|---|---|
| **C1-1 ★** | `LSQParentCL:134`, PSQ §3.8 | The barrier hold (`barrier ∧ ¬processed`, ADR §10 companion 2, VSQ §3.6 #2) is missing from both normative `st_addr_ready_frontier` definitions — a placeholder has no store bytes, so the published frontier passes an unprocessed barrier (Parent:136's *visibility* row **does** carry the clause; only st_addr_ready's two definitions lack it) | Add the hold clause to both definitions |
| **C1-2 ★** | PSQ:187 ↔ VSQ:128 ↔ parent:110 | The never-STA'd uop's `nsLsElem` credit return has **no transport**: PSQ says "via the VSQ's cancel arithmetic", VSQ says "the credit increment is the PSQ's own", the parent says `redirect_clean` returns it — but `redirect_clean`'s payload is `(tid, boundary_vsq_id)`, `reserve_credits` carries no VSQ ids, and the PSQ holds no reservation record for an entry-less uop. Credits leak on every dispatch→squash-before-STA path | Extend `redirect_clean`'s payload with per-uop returns computed by the VSQ (which holds `entries[i].nsLsElem`), or have `reserve_credits` record per-VSQ-id reservations |
| **C1-4 ★** | LoadUnit §1.1:59, :106 | `execute_vec_load` omits `uop_idx` (Block:307 has it; LoadUnit has zero occurrences) and `state_coalesce[tid]` is one record per tid with no stated serialization between D-1=B sibling accepts; no vector payload carries `lq_idx`, and the only recoverable join (`mb_index` → MB `entry_id`) is stated nowhere | Add `uop_idx` to LoadUnit's row; key the coalesce state per uop or state the one-active-uop hold; state the `lq_idx` transport |
| **C1-5 ★** | VSQ §1.1:41 ↔ StoreUnit:69 ↔ VectorLSQ | `set_executed` for a vector store uop has three contradictory producer attributions: VSQ names "StoreUnit … **and VectorLSQ**", StoreUnit:69 says "VectorLSQ is the other" — yet VectorLSQ declares **no such output** (zero occurrences; "VectorLSQ does not complete uops") while StoreUnit §3.5:159 fires it itself. R1's retire-gate conjunct (i) is left with a hang-if-followed path and a double-fire path | One ruling: either VectorLSQ declares `set_executed(tid, uop_id)` at its `sta_acked ∧ std_trigger_delivered` edge, or VSQ re-attributes vector stores to StoreUnit alone and StoreUnit:69 is corrected |
| **C1-6 ★** | LRQ:108/:48, LoadUnit:158, Block §6.1, ADR §13 | The R5 nuke-repair phrasing "replayed from its LRQ entry's stored resolved address/VA" contradicts LRQ:112 ("frees normally at the s3 `enqueue` complete kind") and RAW §3.3's nuke = squash + **refetch** (a fresh dynamic instance with a new entry) — the stored VA no longer exists; an implementer "fixing" it by retaining the entry would re-create the struck row-6b park | Reword to "squash + refetch; re-executes as a fresh dynamic instance (fresh generation-time LRQ entry); stored-VA replay applies only to live-entry LRQ replays"; flag the ADR §13 phrasing (§7) |
| C1-7 | Block §3.1:220/:226 vs LoadUnit:58, StoreUnit:52 | Block §3.1 is the declared sole interface authority, yet its two scalar execute rows still show the frozen v1 signatures while the consuming specs declare reshaped v2 payloads (drop `squashed`/`predicated`; add 10 fields); LoadUnit:58's "its Block §3.1 execute row must be re-declared in the same batch" was never done. Also Gap-1's `predicated`-vestigial note is unowned (§2.3) | Re-declare the v2 scalar `execute_load`/`execute_store_addr` rows (or re-scope the frozen-vs-extended note to say which side adapts); add the vestigial note |
| C1-8 | Block:24/:34/:298 vs Block:41 | `uop_id` has two member-compositions in the file that claims "the ONE definition": `(rob_idx, uopIdx)` glosses vs §0's `(entry_id, uop_idx)`; MB:95 sorts on `(rob_idx, uop_idx)` while citing it as "the `uop_id` pair". Both pairs are uop-unique, so nothing mis-wires, but the vocabulary authority equating two pairs invites mismatched record keys | Re-gloss the three sites to the §0 definition (keep `(rob_idx, uopIdx)` as the architectural identity with a stated mapping to `entry_id`) |
| C1-9 | Parent:134 | `st_addr_ready_frontier`'s consumer column still lists "RAW §3.1/§3.2 (registration/release)" — stale after R5 (RAW keys on visibility; `st_addr_ready` is "diagnostic/status read only", RAW:56) and contradicts Parent's own :136 row | Re-scope the consumer column (C_MA per-uop gate, C_ST/C_SMF/AMO-DRAIN sites, RAW diagnostic) |
| C1-10 | Block:324, LRQ:53 | Block §3.6's publication bullet still says `tlb_walk_done` is "an epoch/event **pulse**" (the parent's M4 fix ruled a **LEVEL** with `state_tlb_walk_epoch`, Parent:138/:86; LRQ §1.2:53 has the same residue) — and the bullet's member list **omits `sq_empty`** (published at Parent:140, consumed by three LRQ causes) | Re-word to the level+epoch form; add `sq_empty` |
| C1-11 | Block:432/:551 | The VSQ dealloc pointer is cited as `state_deq_ptr` — that name exists only in the **VLQ**; VSQ implements R4 with `state_dealloc_ptr` (VSQ:71/:84/:103). Block copied ADR §12 R4's pre-rename parenthetical | `state_dealloc_ptr` at both sites |
| C1-12 | Parent W6:57 vs LRQ §0/:37 | W6 names only the s2/s3 `enqueue` edge; LRQ §0 states "the parent's W6 row … **must add the generation edge in its own pass**" — never landed. The W-table is the who-calls-whom authority and is incomplete for R3 | Split W6 into the `generation_alloc` edge (coalesce/s0, gated `free_count ≥ k`) and the s3 fate edge |
| C1-13 | PSQ:43, VSQ:41/:47, PSQ:40 | Single-call/≤1-per-cycle callee bounds contradict multi-fire rules: `set_can_wb` "≤1/cycle" vs VSQ §3.2 #1b's per-retired-entry walk (an 8-uop head instruction retires 8 in one pass); `set_executed` "≤1/cycle" vs `DTLBPorts = 5` same-cycle s1 completions; `write_addr` "1 call" vs `storeAddrPorts=2 + VStoreAddrPorts=1` (3 s1 completions/cycle; `write_data` solved this with a list payload); `set_barrier_processed` same shape | Batch payloads (lists) or state the serialization explicitly |
| C1-14 | StoreUnit:139/:147/:98/:99/:66 | The AMO RMW write and the SC resolution write are issued as "PSQ `write_data(entry_id, …)" but the `sc_rec`/`amo_rec` records carry **no entry link**, StoreUnit:66 says it does not key them, and for an STD-before-STA AMO the entry id does not exist at record-write time | Capture the s1-returned link at STA (second firer fills it), or declare a `vsq_id`-addressed `write_data` form resolved via the PSQ's link lists |
| C1-15 | LRQ:37/:97 | The R3 birth edge names fields that cannot exist at birth: `resolved_addr`'s line PA (s1 product), `rar_reg` (s2 product, F1-2); the `uop` record is not in the payload tuple; the replay-kind payload never states it carries the resolved-address identity LRQ:91 rewrites | Pin birth content (VA + VA-derivable bank map + `uop` record); state the PA half's first write on the replay-kind payload row |
| C1-16 | LRQ:37/:97/:155, LoadUnit:116 | `k ≤ LoadPorts` is asserted, never derived: the vector coalesce source can emit a whole uop's cflow set (≤ `MaxFlowNum` = 16 > `LoadPorts` = 2) in one cycle and nothing paces it (g-1 `FlowIssueRate` explicitly open); "the whole set or nothing" reads as atomic whole-uop generation | State the coalesce stage's per-cycle emission cap (≤ `LoadPorts`) in LoadUnit §3.1a, or re-derive `k ≤ MaxFlowNum` (safe: `LRQSize ≥ MaxFlowNum`) |
| C1-17 | RAW:21 | RAW §0 still live-states the addr-ready release test ("the release test is `is_not_before(st_addr_ready_frontier, sq_snap)`") — contradicting the file's own R5 re-key (:19 "replaced, not supplemented", :56, :93). A reader following §0 re-implements exactly the defect R5 closed | Re-word :21 to the visibility frontier |
| C1-18 | RAW:40/:75/:99/:102 | The `store_addr_writeback ≤ MaxFlowNum` per-call bound is below the legal merged worst case: one cycle can deliver 2 scalar cflows + one vector uop's ≤16 cflows = 18 slots in the one merged call ("per STA port; `storeAddrPorts` ports merge"), plus a co-occurring promotion-time fire; §3.3 latches **one** store into a single-register `nuke_pipe.p0` with no stated staging rule; §3.3 #5's "both STA ports' P3 results merge" is stale for the one-merged-call form | State the bound as `MaxFlowNum + storeAddrPorts` (+ promotion contributor) or per-producer calls with arbitration; declare the input staging and re-check the matched-delay argument |
| C1-19 | LQSupport §0:18 vs §1.1a:38 | Pre-R2 residue: §0 says the `PSQCredits` arithmetic "lives in the **parent**" (citing the now-deleted FF row) while §1.1a correctly says "the PSQ's counter … read by the parent" | Re-word §0:18 (the fixlog's R2 sweep listed only §1.1a/§5/§7) |
| C1-20 | LQSupport:28/:32 vs PSQ §1.1/:114 | LQSupport derives the PSQ FreeList alloc width from `storeAddrPorts` (2–3), but PSQ allocates one entry per cflow slot, `psLsElem` total, `slots ≤ MaxFlowNum` (=16) in **one** call — `do_allocate(count ≤ alloc_width)` cannot allocate 16 | PSQ alloc width = `MaxFlowNum`-derived |
| C1-21 | StoreSetCL:24/:65 | `storeList` is sized on `SQSize`, defined nowhere in the v2 set (Block defines `VSQSize`) — violates the no-undefined-symbol rule; the table is not sizeable | `VSQSize` |
| C1-22 | TB:74 vs LoadUnit §1.2:79 / MB §1.1:46 / MB §3.1 #1:79 | The TB declares a return beat `(mb_index, uop_id, byte-key set, data)` and asserts "`uop_id` (not bare `rob_idx`) is the per-uop key in every beat" — but the sender and the consumer both declare `(mb_index, rob_idx, …)` and MB's filter compares `rob_idx`. A responder built to TB:74 asserts a payload the DUT never sends | Align TB:74 to `(mb_index, rob_idx, …)` (or take a set-wide ruling that beats carry `uop_id` and edit all three) |
| C1-23 | VectorLSQ:122/:205, VLQ:34/:35/:191, LoadUnit:76 | Stale fix-wave flags asserting defects that are fixed: VectorLSQ claims Block §3.5(a) "does not yet show a `field_idx` line" and `chunk_idx` "appears in **no** live text anywhere" — Block:281–283 carries both; VLQ/LoadUnit still say MB's W5 tuple "(tid, rob_idx) must gain the `lq_idx`" — MB:55 has carried `(tid, [(lq_idx, rob_idx)])` since `343ccf84b6` | Strike/update the six stale notes (the V-family files themselves are clean) |

(Folded into F1-1 rather than numbered separately: the `has_exception` carve-out — PSQ:143 vs
StoreUnit:132 — same fix paragraph.)

---

## 6. New findings — L1 (editorial / polish)

1. Block:124 — a sentence duplicated verbatim ("Every sub-block spec that previously opened with a
   local `XIdxW…` … only the *home* moved." ×2).
2. Block:188 — malformed code span (stray backtick) in the scaled-config list.
3. Parent:33 — "Rows W1–W18 **above**" but the W-table is below (insertion artifact).
4. L1-e (R1 apply-site): ADR §12 R1's "Apply: Block §3.5(a)" home has no content there; substance
   lives at §3.6/§6.3; the consolidated fixlog's site list mismatches (§2.2 table). One sentence in
   §3.5(a)/Parent §3.1 also closes the SQ-half-first order gap.
5. VSQ:16 vs :18 — the R1-AMENDED bullet is duplicated; delete :18.
6. `allValid` is used normatively (PSQ:143/:155/:235, StoreUnit:171) but defined nowhere in the set
   (Review B Q1 carry-over). One line in PSQ §2.
7. RAW:39 — the `register` payload field `is_cbo_line?` is defined nowhere and consumed nowhere.
8. `st_addr_ready` vs `st_addr_ready_frontier` spelling drift (LRQ/Block-I17 vs RAW/parent/StoreSet).
9. CONTEXT.md lacks the exact coined symbols `uop_id` and `elem_to_cflow` (§2.4).
10. L4/L7 canonical width names not aligned sub-block-side: VLQ:27's local `LqIdxW = ceil(log2(VLQSize))`
    violates Block:216's "no local `...IdxW` line" rule; LoadUnit's prose "bank map" vs canonical
    `bank_map`; LRQ:37's odd `cf_low` payload name.
11. LRQ:37 — `generation_alloc`'s arbitration for the single atomic call is unnamed (two concurrent
    generators; any deterministic order is safe — state it for det=1).
12. LoadUnit:80 vs MB §1.1:47 — the fault-channel tuples differ in field order/content.
13. LoadUnit:59 — "the `vec_exec_context(…)` call **rides** it" is the last non-explicit producer
    voice; every other file names the parent's W2a.
14. Sizing observation: "RAR/RAW occupancy ≤ `LRQSize` by construction" (RAR:19/:109, RAW:23/:54,
    Block §2.6/I15) is asserted, never proven — registrations demonstrably outlive their cflow's
    LRQ entry (release keys are `ld_wb_ptr`/visibility, not completion). Harmless (Nack replay is
    the stated liveness backstop), but do not rely on the clause for sizing.

---

## 7. Needs-architect queue (ratifications + rulings)

Text-level, no re-grill of settled design; items 1–4 should be ratified in one pass.

1. **Ratify R3's documented widening** — the s3 `enqueue` edge is the *fate* edge (complete→free /
   replay→reuse), not literally "the replay re-enqueue only" (ADR §12 R3 vs LRQ §1.1; first-pass
   completion otherwise has no free edge; recorded in the L-family fixlog flag #3). Sound; the ADR
   sentence should be amended.
2. **Re-word ADR §13 R5's "replays from its LRQ entry's stored VA"** — inconsistent with the
   entry's free-at-completion; the correct form is squash + refetch as a fresh dynamic instance
   (C1-6).
3. **Amend ADR §4's intra-uop-guard site list** — "… RAW registration eligibility" was narrowed by
   adjudication to match-site-only (registration eligibility has no store candidate to compare
   against; the frontier test alone). The specs implement the narrowed form correctly; the ADR
   sentence still lists the inoperable site.
4. **F1-1's third RAW fire site** — technically a mechanism addition (deferred fire at the fresh
   epoch-stamped result, once per (cflow, epoch)), though it completes R5's stated intent ("the
   store's RAW check fires when the store enters the PSQ"). Ratify the fire site + the epoch-scoped
   once-per-cflow discipline.
5. **Open g-items now sitting on critical paths** (all known-carried; consolidated for planning):
   **g-5** (beat payload vs the frozen 64-bit data port — the store drain path's E3 is
   unimplementable until ruled), **g-1** (FlowIssueRate — C1-16's `k` bound depends on it), **g-10**
   (`barrier_processed` setter form), **g-16** (the PSQ/ORB re-translate W-row), **g-R5-facts** (the
   routing surface for the two retire-gate facts), **g-6** (UQ high-side memoryType), **g-V6** (Q40
   re-write-vs-skip), **g-11**, **g-L11/L12**, plus the naming pins (`accept_vec_uop` vs W1's
   `enq_alloc`; L10's `VLoadPorts+1`). The remaining g-list is answered-by-text or correctly
   labeled-open in place (disposition verified by the sweep).

---

## 8. Record integrity (the docs *about* the spec set)

The spec text is honest; the top-level records lag the work they describe:

- **REC-1 — ADR 0043 Status line (adr:3) is stale**: "the R1–R4 rulings and the Gate-A/B/C review
  fixes are the **outstanding** spec-edit work" — `343ccf84b6` applied them — and the Status line
  nowhere mentions §13/R5–R6. The response doc's Gate-C explicitly promised "ADR 0043 Status line →
  Q1–Q40 + applied"; not done.
- **REC-2 — plan-set Status line (plan:3)**: "Gate-A/B/C review fixes **in progress**". Same
  staleness.
- **REC-3 — consolidated fixlog verdict**: "two ruling items remain before it is fully closed" —
  both were ruled same-day (R5/R6) and applied (`fixlog_2026-10-05-R5R6.md`); neither the heading
  nor the verdict was annotated. Also its R1 row says "Block §3.5(a)/§6.3" where the Block fixlog's
  own (correct) list is §0/§3.6/§6.3 (see L1-4).
- **REC-4 — Gate-2 consolidated record (audit_2026-10-04-gate2-consolidated.md)**: the CORRECTIONS
  section (retracted claims, "g-8 never existed", Lane-A correction) really was applied, but the
  top table's class-tally cells (lines 9–13) still carry the wrong tallies, deferred by the note's
  own "Correct in a later pass" — that pass has not happened.
- `status.md`'s newest entry ("The LSQv2 spec set is now closed … COMMITTED as `343ccf84b6` …
  PUSHED") is accurate for the spec text as of this review's scope; the older "TWO ITEMS STILL NEED
  A RULING" entry below it is a superseded historical session entry (acceptable in a newest-first
  log).

---

## 9. Recommendation

1. **One focused docs pass** (no new mechanisms beyond F1-1's ratified fire site), in this order:
   1. F1-1 (third fire site + `has_exception` carve-out + `tlb_miss` disposition) and F1-2 (RAR
      owns the registration lifetime; LRQ birth payload) — store/RAW and LRQ/RAR files.
   2. The five ★ C1s: C1-1 (barrier clause into both frontier definitions), C1-2 (credit-return
      transport), C1-4 (LoadUnit `uop_idx` + coalesce keying), C1-5 (`set_executed` producer
      ruling), C1-6 (nuke-repair phrasing).
   3. The remaining C1s (C1-7…C1-23) — mostly one-liners; batch by file.
   4. The L1 list + REC-1…REC-4 record hygiene in the same pass.
2. **Architect ratifications** (§7 items 1–4) recorded as an ADR 0043 delta note (§14) or inline
   amendments.
3. **Then start Batch-1.** Lane-A status after that pass: LQSupport and VLQ clean; RAR/LRQ unblock
   with F1-2; the store lane's RAW interaction unblocks with F1-1. The prior response's Lane-A gate
   (H11 + H12) is satisfied.
4. Re-run this review's §2 term/link sweep mechanically after the pass (the sweep scripts from the
   faithfulness panel are re-runnable: superseded-term grep + markdown link extraction).

---

## Appendix — per-panel verdicts

| Panel | Files | F1 | C1 | L1 | Verdict |
|---|---|---|---|---|---|
| Block + Parent | Block, LSQParentCL | 0 | 6 (→ C1-8/9/10/11/12 + folded) | 4 | Substantively impl-ready; stale seams from the R5 wave |
| Store | PSQ, VSQ, StoreUnit | 1 (F1-1) | 4 (→ C1-2/13/14 + F1-1 class (c)) | 2 | Not impl-ready until F1-1 is stated |
| Load core | VLQ, LRQ, LoadUnit | 1 (F1-2) | 6 (→ C1-4/6/15/16 + C1-7/C1-9 shares) | 3 | One more docs pass before Batch-1 load lane |
| Load support | LQSupport, RAR, RAW, StoreSetCL | 1 (F1-1, RAW side) | 5 (→ C1-17/18/19/20/21) | 1 | Close; the Nack-fire hole is the blocker |
| Vector path | VectorLSQ, MergeBuffer, TestbenchInjection | 0 | 3 in-file (→ C1-5/22/23) + 2 cross | 2 | Substantially impl-ready; two seams touch wires these files declare |
| Faithfulness sweep | all 15 + ADR/plan/records | 0 | C1-1 + record set | 3 | Set is faithful; records lag |

Cross-validation notes: F1-1 was found independently by two panels from opposite ends (the retire
gate's producer side and the RAW presentation side) — high confidence. C1-7, C1-8, C1-9, C1-19,
C1-23 were each found by two or three panels independently. No panel reported a finding that
another panel's evidence contradicted; the one severity disagreement (whether the faulting-store
case is F1 or C1) is resolved by folding it into F1-1's fix paragraph.
