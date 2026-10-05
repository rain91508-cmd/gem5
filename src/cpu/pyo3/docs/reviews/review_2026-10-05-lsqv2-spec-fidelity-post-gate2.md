# Review: LSQv2 spec set vs ADR 0043 (and the prior plans) — commits `edcbfe4d96` → `343ccf84b6`

**Date:** 2026-10-05
**Commits under review:**
- `edcbfe4d96` — "ADR 0043 gather/scatter architecture + Gate-2 cflow-era spec re-audit (all 15 specs)" (the Gate-2 translation)
- `343ccf84b6` — "Gate-2 review fixes + R5/R6 rulings — LSQv2 spec set closed" (the Gate-A/B/C fix pass + ADR §12 R1–R4 + §13 R5–R6)
- HEAD = `ad9903b463`. The 15 `LSQv2_*.md` specs are **byte-identical to `343ccf84b6`** (verified: no commit since touches `docs/block_spec_cl/LSQv2_*`), so this review audits that commit.

**Question asked:** did every design change in ADR 0043 and the related plans get faithfully translated into the specs — and is the resulting set consistent, clear, self-contained and logically coherent?

**Artifacts reviewed:** the 15 `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md` (~3 200 lines) · ADR 0043 (authority; §1–§13) + ADRs 0041/0042 · `docs/superpowers/o3_execute/CONTEXT.md` · plan-sets `2026-10-02-plan-set-lsq-v2.md`, `2026-10-02-plan-set-lsq-v2-spec-set.md`, `2026-10-03-plan-set-lsq-v2-refinement.md` · `docs/reviews/response_2026-10-03-lsq-v2-spec-set-reviews.md` (§8 rulings Q-1…Q-13) · the six Gate-2 audit tables + consolidated record · the two Gate-2 reviews + their response · the six Gate-A/B/C fixlogs + `fixlog_2026-10-05-R5R6.md` · `docs/status.md`.

**Method.** Ten independent, per-problem auditors over the live text (one each for: H1–H13 closure; M/L/C1 closure; the R1–R6 ruling layer; the Block spec; the store-side trio; the load-side trio; RAR/RAW/LQSupport; vector/MergeBuffer/StoreSet/TB; the parent + a whole-set cross-cutting pass; and the prior-plan ruling-survival matrix), each instructed to verify against the raw files and **never** to trust a fixlog or a Status line. The main agent then independently re-verified every headline finding by direct read/grep before admitting it here; findings that a single auditor raised and the main agent could not confirm are marked **[verify]**. A finding carried by ≥2 independent auditors is marked **[corroborated]**.

---

## 1. Verdict

**The translation is substantively faithful — the architecture is fully landed — but the set is still not implementation-ready, and the "spec set closed" claim in `343ccf84b6` overstates the result.**

Four independent dimensions:

| Dimension | Verdict |
|---|---|
| **Faithfully updated per ADR 0043?** | **YES — this is the review's strongest result.** All 13 ADR sections, all of Q1–Q40, R1–R6 and the liveness invariant have a concrete home; every superseded mechanism is struck with a note; no ADR-ruled mechanism was found missing or contradicted. |
| **Faithfully updated per the related plans?** | **YES.** Of 17 prior rulings (Q-1…Q-13, F-57/F-58/F-62, the seqnum ban) audited for survival: **11 live-and-applied, 6 superseded-by-ADR-0043-and-correctly-marked, 0 still-live-but-superseded, 0 never-applied**. The plan-set's own B-14/B-15/B-16 all landed. |
| **Consistent?** | **NO (recoverable).** ~10 cross-file contradictions on correctness-relevant mechanisms survive; most are of one shape — *the fix landed in the file the finding was reported against, but a stale sentence in the same file or its sibling was never swept*. |
| **Clear / self-contained / logically coherent?** | **MOSTLY.** Per-file prose is clear and the destruction of the old mechanism is unusually thorough. But several load-bearing symbols remain undefined (`allValid`), one key is defined two ways in the vocabulary-authority file (`uop_id`), and the whole-set "sweep clean" claims are demonstrably false in three named places. |

**Headline:** the Gate-A/B/C pass closed **10 of 13** Review-A HIGH findings outright, resolved the four mechanism questions (R1–R4) correctly, and landed R5/R6 cleanly — but it introduced or left **~8 HIGH-class defects**, of which **three block any implementer** and are exactly the class the two prior reviews kept finding.

**Go/No-Go: do not start implementation (Batch-1) on the set as it stands.** Nothing found is a live contradiction with an ADR 0043 ruling (§1–§13 hold), so the *architecture* is shippable; but a small, well-defined fix pass (§7) is needed before the specs are a usable implementer input.

---

## 2. Faithfulness to ADR 0043 — what landed, and what did not

### 2.1 Verified faithful (independently, clause by clause)

- **§1 split hierarchy + bank geometry** — instruction → uops → static flows → runtime cflows; `VLENB` banks, VLEN-sized buffer, byte *n* ↔ bank *n*, `bankaddr = log2(64/VLENB)`, one beat per cflow, bank-conflict split, worst-case cflows/uop = flow count, load-side symmetry, the 4 K-page clause. Matches ADR §1 word for word. The earlier misattribution (Block §4 crediting cflow formation to VectorLSQ) is **fixed** (`Block:352` now says "**NOT** the cflow computation … StoreUnit §3.1a / LoadUnit §3.1a"; VectorLSQ `:24` disclaims; the two owners implement it).
- **§2 free-list PSQ + credits + STA release; masked-off flows allocate nothing; born-`vec_inactive` deleted** — landed; the naming sweep (`numLsElem` → `nsLsElem`/`psLsElem`) is complete with zero live uses of the old name.
- **§2a drain order** — VSQ program order, K = `DcacheWritePorts` beats in flight, `storesInFlight` counts entries.
- **§3 VSQ-id age keys + age matrix** — no PSQ-position age survives anywhere; `sq_snap` re-keyed to a VSQ id.
- **§4 forwarding** — uniform `{line PA, 64-bit byte-present bitmap}` key, ⊆-coverage single-entry youngest match, no merge, two cflows of one uop ⇒ `C_SMF`; RAW at line granularity, one payload slot per cflow (F-59/F-60 collapsed).
- **§5 ORB** — smart PSQ extension, full bidirectional swap incl. addr-ready evictions, the 9-site reader-guard (identical list in `Block:75` and `PSQ:183`), the visibility frontier, ORB entries never forward/translate, free counter init = PSQ + ORB.
- **§6 NSQ** (vector-only, VSQ-order promotion, STA+STD together, VLD-NSQ withdrawn) and **§6a load-side redesign** (VLQ per-uop ledger; LRQ per-cflow, scalar-uniform, generation-side backpressure; no load-side NSQ/ORB; I12's LRQ==VLQ tie superseded).
- **§7 / §7a** single address + scalar-only UnalignQueue; vector unaligned raises (F-61/F-62 superseded); `nsLsElem`/`psLsElem` naming.
- **§8 D-1=B + R1/R2/R3** — one ROB entry per instruction, `vstart = uop_idx·(VLEN/EEW) + elem`, the three-case vstart semantics, uop-granular squash, STD routing with the per-cflow element→cflow map and the ORB data-only temp-store.
- **§9 vector LFST** (CSR-gated, per-uop), **§10 aq/rl/FENCE** (VSQ-only barrier placeholders + six companions, VSQ-id frontiers, AMO-DRAIN over AMO+LR+SC, C-2/C-3/C-4/C-6/C-7/C-8/C-9/C-10), **§11 carry-overs** (TLBI stale-on-entry + epoch, class-pending bits, addressed CBOs as real PSQ entries, credit-metered sizing, entry-driven Nack retry, `fu_early_complete` dedupe, the exec-context call, per-uop `create_vec_load`).
- **§12 R1–R4** — see §2.2.
- **§13 R5/R6 + the ORB-no-drain liveness invariant** — see §2.2.

### 2.2 The ruling layer (ADR §12 R1–R4, §13 R5–R6) — per-ruling verdict

| Ruling | Verdict |
|---|---|
| **R1** `sq_snap` = pre-own-reserve VSQ frontier | **CONSISTENT, and the empty forward window is genuinely PROVEN** — both preconditions stated at three sites (`LoadUnit:201–202`, `Block:439–440`, `PSQ:129`); the AMO-DRAIN cycle (H2) is closed with no new term. One defect: the I16 site list (§4-H2 below). |
| **R1-AMENDED** (retire = executed ∧ PSQ-resident ∧ RAW-check-complete) | **LANDED at every mandated site.** No live text states the old one-conjunct gate. The two facts are named and the missing carrier is flagged honestly — but see §4-H5. |
| **R2** PSQ owns `PSQCredits`; parent reads it; no parent FF | **CONSISTENT** — `state_psq_credits` has **zero live uses**; all four mutators are PSQ-side on one field. One contradiction survives in `LQSupport:18` (§4-H6). |
| **R3** LRQ allocates at GENERATION; s3 = replay re-enqueue; `free_count ≥ k` atomic prealloc | **CLOSED** — one statement, both generators named, hard raise moved to generation, the scalar source gated, the multi-generator race closed. But the parent's wiring row was not fixed (§4-H3). |
| **R4** VSQ RETIRE vs FREE/DEALLOC, three pointers, no age-key aliasing | **CONSISTENT** — no live text clears `allocated` at retire; PSQ agrees verbatim. Residual: a dangling `state_deq_ptr` name in `Block:432`. |
| **R5** visibility key; check fires at PSQ entry; row-6b park struck; nuke repairs | **Gate struck in all owning specs; two stale spots survive in files the R5 pass did not own** (§4-H1, §4-M3). |
| **R6** `SEGMENT ∧ nf = 0` hard-raise | **CLOSED** — Spike rationale, contract assert, test, closure note; zero neutrality text. |
| **Liveness invariant** (ORB has no D-Cache interface; promote-only; promote-oldest/evict-youngest) | **CLOSED** — stated where it binds (`PSQ:21/153/173–176`, `Block:75/459`, `VSQ:16(d)`); the "PSQ fills before ORB overflows" starter is stated at the mechanism home. |

### 2.3 Faithfulness to the *related plans* (the axis the request named)

**Ruling-survival matrix** (response `2026-10-03` §8.1–§8.4 + F-57/F-58/F-62 + the seqnum ban):

| Class | Count | Items |
|---|---|---|
| LIVE-AND-APPLIED | 11 | Q-1, Q-4, Q-5′(amended), Q-6, Q-8 (Block half), Q-9, Q-10, Q-12, Q-13, F-58, seqnum ban |
| SUPERSEDED-BY-ADR-0043-AND-CORRECTLY-MARKED | 6 | Q-2, Q-3, Q-5(original), Q-11, F-57, F-62 |
| SUPERSEDED-BUT-TEXT-STILL-LIVE | **0** | — |
| NEVER-APPLIED | **0** | — |
| APPLIED-INCONSISTENTLY | 1 | Q-7 (the Block §3 frozen-surface annex is a stub, not the field lists the ruling required) |

- **Plan-set §3.1a defects B-14 / B-15 / B-16: all three LANDED**, each marked with its B-id at the edit site.
- **Gate 0 (the unapplied-ruling sweep): substantively met** — the twelve §8.1/§8.2/§8.4 edits and Q-6's re-wording are all present. But the record is **not reconstructible**: no spec carries a §8-edit provenance marker, and the consolidated record's own CORRECTIONS section retracts four claims, so a future reader cannot tell a §8 ruling from a cflow-era replacement.
- **Q-8's ±10% window** landed in Block §7 but **not** in `StoreSetCL:126` (which still says "cycles strictly down" with no window/re-baseline).
- **Plan-set §7's named test obligations**: 14 of 15 A/B file names have no home — legitimate re-homing onto new cflow-era names, but the obligation list is now untraceable. **`docs/block_testplan/LSQv2_*_Test_Plan.md` files do not exist** though `Block:357` requires them.

---

## 3. Consistency — cross-file contradictions found

Ordered most→least severe. Every one was verified by the main agent against live text.

| # | Sites | The two sides |
|---|---|---|
| C1 | `RAW:21` vs `RAW:19/:83/:93` | §0's ADR-§10 bullet states the release test as `is_not_before(st_addr_ready_frontier, sq_snap)` — the **key R5 replaced** ("replaced, not supplemented") — while the bullet 2 lines above and the normative §3.2 rule use `visibility_frontier`. **[corroborated ×4]** |
| C2 | `PSQ:195` vs `Block:44`, `RAW:93`, ADR §13 R5 | PSQ §3.8 defines `visibility` as "no cflow outside the real PSQ" and calls it "**near-equivalent to `st_addr_ready`**" — **omitting the check-complete conjunct**. R5's condition is *neither (PSQ-resident ∧ check complete) nor drained*. An implementation of this sentence releases a registration inside the P0–P3 window ⇒ **missed violation**. The same file's `:52`/`:147` do carry the conjunct, so the file contradicts itself. |
| C3 | `SU:80` vs `SU:127` (+ `PSQ:40/116`, `Parent:55`) | `SU:80` states normatively "this block fires the s1 form for **every cflow that gets a real PSQ entry**"; `SU:127` states "this block **cannot tell the cases apart at s1**". The `write_addr` return carries no residency bit, so one of the two is unimplementable — and the ORB-routed cflow's RAW registration (the foundation of R5's visibility hold) therefore has no producer. **[corroborated ×2]** |
| C4 | `LRQ:48` (+`:113`) vs `LRQ:129` | §1.2 says "**No LRQ entry is held on it and no re-issue rides it**" of the `visibility` frontier; §3.2's `C_RAW` wake is *exactly* `is_not_before(visibility, uop.sq_snap)` — an entry held and re-issued on that frontier. **[corroborated ×2]** |
| C5 | `Block:41` vs `Block:24/34/298/310` | **`uop_id` is defined two incompatible ways inside the vocabulary authority**: §0's self-declared "ONE definition" row says `uop_id := (entry_id, uop_idx)` (matching VSQ/StoreUnit/VectorLSQ/MB), while the Uop row and §3.5(a) #3 say the per-uop identity is `(rob_idx, uopIdx) = uop_id`. **[corroborated ×3]** |
| C6 | `PSQ:143`/`:147` vs `SU:132`, the C-8 clause | `raw-check-complete` requires "every cflow slot presented to RAW"; a faulting store / NC-atomic takes `write_addr(has_exception=True)` with **no RAW call** ⇒ the fact can never become true ⇒ the amended R1 gate never opens ⇒ the ROB head stalls — while `PSQ:143` asserts "an excepting store still retires and drains as a no-op pop". |
| C7 | `LQSupport:18` vs `LQSupport:38`/`:130`, ADR §12 R2 | §0 says "the `PSQCredits` counter arithmetic … **lives in the parent**" — the pre-R2 wording — 20 lines above §1.1a's corrected "the PSQ's counter, read by the parent". **[corroborated ×2]** |
| C8 | `VectorLSQ:122`/`:205` vs `Block:279`/`:282` | Two flags assert Block §3.5(a) "does not show a `field_idx` line" and that "`chunk_idx` appears in no live text anywhere in the 15 specs" — both **false at HEAD**. The fix landed in Block; the sibling flag was never struck. `§3.4:122`'s flag even declares the segment formula's own input unsourced. **[corroborated ×2]** |
| C9 | `Block:73`, `LoadUnit:26`, `Parent:54` vs `RAW:17`/`:84` | I16 is still declared a **three-site** guard including "**RAW registration eligibility**" — the clause H12 adjudicated ill-formed and RAW explicitly STRIKES. Block §7's test obligation asks for a test of a site that cannot exist. |
| C10 | `Parent:134` vs `RAW:56/83/93`, `LRQ:46/52` | The publication table's `st_addr_ready_frontier` row still lists its consumers as "RAW §3.1/§3.2 (registration/release), LRQ `C_RAW` wake" — all re-keyed to `visibility_frontier` by R5. The row directly below it was correctly re-scoped; this one was not. |
| C11 | `MergeBuffer:79`/`:99` vs `Block:41`, D-1=B | The beat **stale filter is bare `rob_idx`** ("the `rob_idx` filter for late arrivals is unchanged"), and MB's free makes the slot available next cycle — under D-1=B the next `alloc_slot` can be a **sibling uop with the same `rob_idx`**, so a late beat of a fault-discarded uop passes the filter into the new uop's bitmap. |
| C12 | `CONTEXT:628` (+`:619`) vs ADR §13 R5 | CONTEXT still states the struck row-6b rule normatively ("a younger load **may not complete** until every older VSQ entry is PSQ-visible or drained"). `CONTEXT:624` also still says a VLD-side NSQ is "anticipated symmetrically", contradicting `:635`'s withdrawal. |

---

## 4. Findings by severity

### HIGH — correctness-relevant or a stated fix that did not land

**H1 · `RAW:21`** — the superseded addr-ready **release** key is live, un-struck, in the "no re-litigation" section (C1). *Fix:* one sentence — replace with the `visibility_frontier` form, or strike. (Also affects `RAW:153`'s summary.)

**H2 · `PSQ:195`** — the `visibility` frontier definition omits R5's check-complete conjunct and claims near-equivalence with `st_addr_ready` (C2). *Fix:* reword to R5's condition verbatim; drop the equivalence claim.

**H3 · `Parent:57` (W6)** — the LRQ's `generation_alloc` birth edge has **no parent W-row**; W6 still routes only the s2/s3 `enqueue`, which `LRQ:27` and `LoadUnit:75` both state never allocates (C3-adjacent, §2.2-R3). *Fix:* add/extend the W6 row. **[corroborated ×3]**

**H4 · `SU:80` vs `SU:127`** — the ORB-routed cflow's RAW fire has two contradictory normative owners, and `write_addr`'s return carries no residency discriminator (C3). The deferred registration is **unimplementable**, and R5's visibility hold rests on it. Needs an architect ruling (a residency/kind bit vs moving the fire wholly PSQ-side). **[corroborated ×2]**

**H5 · the R1-amendment's two facts have no carrier** — `[g-R5-facts]` is flagged in four places (good), but `PSQ:52` names the parent publication table as the route while `VSQ:49–51` declares free-internal reads *from* the PSQ: the two specs disagree about who owns the interface. The whole R1 gate crosses a parent boundary un-carried. *Fix:* one ruling. **[corroborated ×4]**

**H6 · `LQSupport:18`** — pre-R2 wording ("lives in the parent") contradicts R2 and the file's own §1.1a (C7). **[corroborated ×2]**

**H7 · `Block:73` / `LoadUnit:26` / `Parent:54`** — I16's struck "RAW registration eligibility" site is propagated as the family's normative vocabulary (C9). **[corroborated ×2]**

**H8 · `allValid` is undefined set-wide** — it is load-bearing in the drain gate (`PSQ:155`) and named in the R1 discussion (`VSQ:115`, `StoreUnit:137/170/220`) but has **no definition row** in any of the 15 files (the only definition lives in the superseded v1 XS spec). A reader cannot implement the drain gate. **[corroborated ×4]**

**H9 · `PSQ:143`/`:147` vs `SU:132`** — the excepting/NC-atomic store deadlock (C6): `raw-check-complete` is unsatisfiable for a store that gets no RAW fire, while the text asserts it retires. *Fix:* define the fact as "the check reached its outcome **or is vacuous**", or rule the carve-out. **[corroborated ×2 — flagged [verify] on the ADR-silence reading]**

**H10 · `MergeBuffer:79`/`:99`** — the `rob_idx`-only stale filter is unsafe under D-1=B (C11).

**H11 · ADR 0043's Status line** (`adr/0043:3`) — omits **§13 R5/R6 and the liveness invariant entirely**, and calls the R1–R4/Gate-A/B/C edits "the outstanding spec-edit work" although they landed in `343ccf84b6`, HEAD's parent. The authority document mis-describes the state it governs. **[corroborated ×3]**

### MEDIUM — blocks or misleads an implementer

- **M1** `Block:136` — the new `uopNum` formula `max(1,LMUL×EEW/SEW,LMUL)×(nf+1)` is **unbounded** (up to 512) against `uopNum_max = 8`, which sizes `MergeBufferSize`/`VStdEntries`/`VecUopEntries`. XS's own `UopNumModule` clamps to {1,2,4,8}. Introduced by the H1/B-2 fix, which now leans on it.
- **M2** `VectorLSQ:122`/`:205` — stale flags contradicting Block at HEAD (C8).
- **M3** `Parent:134` — the stale `st_addr_ready_frontier` consumer row (C10).
- **M4** `LRQ:48`/`:113` vs `:129`/`:113` — the visibility-hold self-contradiction (C4).
- **M5** `LQSupport:32` — the FreeList alloc-width row still says PSQ = `storeAddrPorts`-derived (defeating H10/C1-9's one-call whole-cflow-set allocation) and that LRQ allocates "at load **s2/s3**" (defeating R3). Two mechanism fixes missed this file. **[corroborated ×2]**
- **M6** `RAW:99`/`:131` — narrative still describes the `storeAddrPorts`-width payload after the port row was re-bounded to `≤ MaxFlowNum` (H10's defect relocated from the row to the prose).
- **M7** `Parent:164` — the R1-amended facts have no publication-table row (the table declares itself complete).
- **M8** `Parent:44`/`:158` — an NSQ-parked uop has **no VSQ entry**, yet promotion is "in VSQ order" and all PSQ state keys on `vsq_id`; the data-only ORB entry's credit-free inside the allocating `write_addr` call is unstated. `[g-17]` records only a leak-check obligation.
- **M9** `Block:178` — still **asserts** "the `accept_vec_uop` bound **is** `VLoadPorts+1`" while `VectorLSQ:46` states `VLoadPorts` (the `+1` removal flagged at `VectorLSQ §8 #6`). A contradiction in the vocabulary-authority file. **[corroborated ×2]**
- **M10 · `TestbenchInjection:74`** — asserts `uop_id` "is the per-uop key in every beat/return record", while the sender (`LoadUnit:79`) and receiver (`MB:46`) carry `rob_idx` + `mb_index`. **[corroborated ×2]**
- **M11 · `StoreSetCL:84`/`:112`** — `storeList` entries are invalidated **only** by squash; nothing removes one on retire/drain/VSQ dealloc, so VSQ-id reuse after a fully-drained dealloc inserts a **second live entry** with the same `vsq_id`, breaking §2 #2's uniqueness invariant.
- **M12 · the UnalignQueue has no capacity anywhere** — Block §0 names it, StoreUnit §2 declares the record, PSQ carries `uq_pending`, but §2.2's capacity table has no UQ row and no `UQSize` symbol exists. The one ADR mechanism with no sized home.
- **M13 · `StoreUnit:57` vs `:98`** — `sc_eval(tid, rob_idx)` cannot index `sc_rec[vsq_id]`, and no `rob_idx → vsq_id` lookup is declared.
- **M14 · RAW match-granularity** `RAW:25`/`:73` vs `LQSupport:90/96` — the CAM key is a 24-bit `paddr[27:4]` word key; the line compare is the kind-1 `[23:2]` sub-term. `RAW:73` calls the key "line-granular" outright. Either the CAM or the prose should move. **[verify — the two readings may reconcile via the `whole_line` flag]**
- **M15 · `RAR:109`** — the `rar_full = free_count < 2 × LoadPorts` margin is justified by "two cflows of one uop in one pass's window", but the port is per-cflow/per-call and each cflow is its own s2 pass — the atomicity the margin protects no longer exists (residue is XS's deleted unaligned pair).
- **M16 · the R5 fixlog's own un-edited referents** — `MB:111` / `VLQ:119` ("a parked/failing uop holds its VLQ entry open"): now ambiguous between the struck visibility park and the still-valid D-Cache park.
- **M17 · plan-set Status** — omits R5/R6 and says the Gate-A/B/C fixes are "in progress" though they landed.
- **M18 · Q-7's Block §3 annex is a stub** — the `LSQExecuteRespBundle` variant field lists (`create_load`/store/AMO/SC) the ruling required are absent, so a v1 caller cannot be ported from the annex alone.
- **M19** — `docs/block_testplan/LSQv2_<Block>_Test_Plan.md` files are required by `Block:357` and **do not exist** (0 of 15).
- **M20 · Q-5′'s pending table has no schema** — the ruling requires `{pc, sq_snap, ss_dep{valid, sq_phys_idx, strict}}`; the only declared surface is `amo_pending (lq_idx → sq_phys_idx)`.

### LOW — editorial / self-containment

- `Block:124` — a whole sentence is duplicated verbatim; `VSQ §0` carries the R1-AMENDED bullet **three** times.
- Local `...IdxW = ceil(log2(...))` lines survive in `VLQ:27`, `RAR:31`, `RAW:33`, `PSQ:33`, `VSQ:31`, `VectorLSQ:32` (plus `LqIdxW` at `VLQ:16`), against the "one width home / no local constant" rule the Block preamble and §7 sweep (c) claim. The sweep's "zero hits" claim is false on both this and the `bank map`/`bank_map` split (37 live occurrences across 9 files). **[corroborated ×3]**
- The retire-gate fact is spelled three ways: `check_complete` / `check-complete` / `raw-check-complete`. **[corroborated ×2]**
- `Block:432`/`:551` name the deleted `state_deq_ptr` for the dealloc frontier (live name `state_dealloc_ptr`). **[corroborated ×2]**
- `Block:468` cites "VSQ §4" for recovery (§4 is *Timing*; recovery is §3.3); `Parent:109` repeats it and keeps "cancel **by position**". **[corroborated ×2]**
- `LRQ:53`/`:201` call `tlb_walk_done` a "pulse"; the parent rules a **level**.
- `LQSupport:143`'s test requires "no `ByteMaskW` occurrence survives anywhere" — unsatisfiable, since four prose occurrences remain.
- `[GAP S1a]` (`Block:122`) is the only gap id not registered in the consolidated list.
- `StoreUnit:69` is a ragged 5-cell row in a 4-column table (the only one in the set).
- Two stray Chinese source-quotes remain (`LoadUnit:181`, `VLQ:81`).
- `Parent:9` says "eleven v2 sub-blocks"; Block §4 lists thirteen rows and the parent instantiates twelve.
- Encoding hygiene is otherwise **clean**: CRLF = 0 and lone-CR = 0 on all 15 files; all 38 markdown links and all 16 header ADR slugs resolve (the "10 dead ADR links" claim is fixed); "Block §6a" appears 0 times as a cross-ref; one dangling section ref remains (`PSQ:74` cites "LQSupport §1.1a", which *is* the section title at `LQSupport:38` but not a numbered heading — an anchor artifact).

---

## 5. Record integrity & bookkeeping

- **The consolidated gap list is now honest** — 28 IDs with the explicit g-8 tombstone ("g-8 never existed"), superseding Review A's finding. Good.
- **New gap ids added by the fix pass are unflagged in the consolidated list**: `g-16`, `g-17`, `g-18`, `g-19`, `g-19b`, `g-P4`, `g-R5-facts`, `g-dealloc-source`, `g-V4-adjacent`, `g-V10`, `S1a`, `g-5a` appear in specs but the consolidated registry was not extended.
- **The consolidated record's class-tally columns are still wrong** (Review A §5.4), and its §5 row-location errata were not applied.
- **`StoreSetCL:17` vs `:181`** — `g-P2` carries two subjects (the key-space gloss and the F-32 rename).
- **The fixlogs' "sweep clean" claims do not hold** in three named places: the width/spelling sweep (above), "all 8 dangling refs fixed" (`Block:468`), and the R2 text sweep (`LQSupport:18`).

---

## 6. What is genuinely good

This should not be lost in the findings list:

- **The destruction of the old mechanism is exemplary.** Every retired term was verified to have **zero live normative uses**: `numLsElem`, `reqNum`/`StoreQueueMultiple`, per-flow ranges/`lsqIdxStart/End`, `ByteMaskW`, `reg_offset`, `vec_inactive`/marker bundles, `paddr2`/`memory_type2`/`cross`, `st_data_ready_vec`, `set_can_wb_range`, `mark_range_committed`, `state_psq_credits`, `sc_released`, `st_addr_ready_ptr`/`_vec`, positional frontiers, PSQ-slot barrier placeholders, `LRQSize == VLQSize`, `flow_map`, `keep-window` — every survivor is a strike-through, a definition-by-repurposing, or a frozen v1 signature arg.
- **The shared-name discipline largely holds**: `sq_phys_idx` ≡ VSQ id, `sq_snap` = VSQ id, `free_credits`, `psLsElem`/`nsLsElem`, `byte_present`/`BytePresentW`, `set_can_wb`, the three-pointer retire/free/dealloc model.
- **The empty-forward-window proof is real**, not restated (three sites, both preconditions).
- **The honest-gap discipline holds**: ADR-silent points are flagged `[g-NN]` with "flagged, not invented" rather than silently resolved.
- **The seam-level agreements that matter are exact**: the admission conjunction, the load-completion counting, the 9-site reader-guard (identical list), the R1-amended three-conjunct gate across five files, the beat byte-key set across all three parties.
- **The ruling-survival result is the strongest evidence of fidelity**: zero prior rulings still-live-but-superseded, zero never-applied.

---

## 7. Recommended fix pass (small, bounded)

**Gate H — before any implementation (the four that block):**
1. **`uop_id`** — pick one tuple in `Block` and align `:24/:34/:298/:310` to §0's `(entry_id, uop_idx)` (C5). *One file, five lines.*
2. **`allValid`** — define it in `PSQ §2` (or write the drain gate as `addrValid ∧ dataValid`) and align `VSQ:115`, `StoreUnit:137/170/220`. *Three files.*
3. **The RAW-registration producer for ORB-routed cflows** (`SU:80` vs `SU:127`, the missing residency discriminator) — an **architect ruling**, since it decides whether the store's RAW check is a PSQ output or a StoreUnit obligation, and R5's visibility hold depends on it (H4). Resolve together with the two-fact carrier (H5) — they are the same seam.

4. **g-5 — the cflow beat payload width** (promoted on cross-review; see §8) — an **ADR amendment**: approve the fifth frozen-port extension for `StoreToDCacheReq` (up to `VLENB` bank-scattered bytes + a byte-key set). *Architect ruling; without it every cflow drain is unimplementable as frozen.*

**Gate M — one interlocking docs pass:**
5. `RAW:21` strike/reword (H1) — one sentence.
6. `PSQ:195` reword to R5's condition (H2).
7. `Parent:57` W6 gains the generation edge (H3); `LQSupport:18` R2 wording (H6); `LQSupport:32` alloc-width + LRQ birth point (M5).
8. I16's third conjunct dropped from `Block:73`, `LoadUnit:26`, `Parent:54` (H7).
9. `VectorLSQ:122`/`:205` stale flags struck (M2); `Block:178` `+1` corrected (M9); `Parent:134` consumer row (M3); `LRQ:48`/`:113` reworded (M4).
10. `Block:136` `uopNum` formula normalised to the `{1,2,4,8}` clamp (M1).
11. `PSQ:143`/`:147` excepting/NC-atomic carve-out for `raw-check-complete` (H9).
12. `MergeBuffer:79`/`:99` stale filter re-keyed (H10).
13. Record correction: ADR 0043 Status (H11), plan-set Status (M17), the two stale CONTEXT records (C12), the new gap ids registered, the class tallies fixed.

**Gate L — the editorial sweep** (the LOW list) — bundle into the same pass; in particular the local `...IdxW` lines and the `check_complete` spelling, since both are claimed-clean.

**Then re-run one independent whole-set cross-consistency check** — because the pattern this review found is not missing analysis: it is *fixes that landed in one file and left the narrating sentence in another*, which only a whole-set pass catches.

---

## 8. Cross-review reconciliation (added after the `origin/pycpu` merge)

The merge of `origin/pycpu` (`21400df8b4`) brought in a **second, independent third-generation review of the same two commits** — `review_2026-10-06-lsqv2-spec-set-closure.md` (+ its ten panel reports under `lsqv2-closure-2026-10-06/`), commissioned separately. Its brief and method were materially the same as this review's (ten auditors, ADR-first, fixlogs untrusted), and **the two agree on the verdict**: translation substantially faithful (~90 % / "faithful but not implementation-ready"), the set **not** closed, and the same dominant defect shape — *retired text surviving in the file the fix wave did not visit*. Its named instances (R2 in `LQSupport §0`; R3 in the parent's W6 and `LQSupport`; R5 in `RAW §0`) are **the same defects this review reports as H1/H3/H6**; its "identity vocabulary" blocker (BLK-01) is this review's C5/H-1 (`uop_id`); its 114-row claim matrix (78 APPLIED / 9 PARTIAL / 5 NOT APPLIED) is consistent with this review's ~42-of-52 closure scorecard.

**One substantive divergence, resolved in favour of the cross-review.** Upstream rates **g-5** (the cflow beat's payload width vs the frozen 64-bit `StoreToDCacheReq.data`) as a **blocking** design hole, not a parked parameter: at parity a beat must carry up to `VLENB` = 16 B (8× the frozen field at VLEN=512), ADR §1 rules "**one** dcache beat per cflow", no fifth frozen-port extension has been approved (plan-set 1 §1.4: "Nothing else may move"), so **every** cflow drain — PSQ drain engine, vector store path, testbench responder — is unimplementable as frozen. This review verified the arithmetic (`Block:142` `ElemDataW = 64`; `Block:134` `VLENB = VLEN/8`; `Block:33` one cflow = one line) and **accepts the stronger reading**: the specs handle g-5 correctly as an ADR-silent point ("state what must be carried, invent nothing"), but a *blocking* hole cannot coexist with the commit's "spec set closed" claim, and §4-H11's finding about the record layer covers the same failure. **g-5 is therefore promoted to this review's blocker list** — it joins the three Gate-H items in §7 and, unlike them, requires an **ADR amendment** (approve the fifth frozen-port extension), not a text fix.

**No other material disagreement.** Upstream's §4 explicitly refutes two reviewer claims (the parent's §3.4 visibility row and the placeholder exception in the R1-amended gate) and finds both *applied* — this review agrees, reporting them as landed (§2.2).

---



## 9. Appendix — closure scorecard for the two Gate-2 reviews

| Set | Closed | Partial | Not closed | New defects |
|---|---|---|---|---|
| Review A H1–H13 (+ F1-1/F1-2/C1-1) | 10 | 3 (H5, H9, H10) | 0 | 2 intra-file (`uop_id` dual def; VectorLSQ stale flags) |
| Review A M1–M22 | 20 | 3 (M18, M20, M5) | 0 | — |
| Review A L1–L10 | 6 | 2 (L5, L10) | 2 (L4, L7 — the width/spelling sweep) | — |
| Review B C1-2…C1-12 | 11 | 1 (C1-6 wording) | 0 | — |
| F3-1/F3-2/F3-3 | 3 | 0 | 0 | — |
| S1 | 1 | 1 (the "all 8 refs fixed" claim) | 0 | — |
| Q1/N2 nits | 7 | 1 | 3 (`allValid`, `sc_eval` key, the "SC/fence placeholders" phrase) | — |
| **Total (~52 items)** | **~42** | **~8** | **~3** | **8 HIGH-class** |

The residual pattern, stated plainly: **the fix lands in the file the finding was reported against, but the stale sentence in the *narrating* file — often the same file, a few lines away — survives.** Three of the eight HIGH findings in §4 are of exactly this shape (`RAW:21`, `LQSupport:18`, `VectorLSQ:122`), and they are the ones that cost an implementer an afternoon because the correct rule is stated a paragraph earlier.

---

*Docs-only review; no file under `src/cpu/pyo3/` was modified. Ten independent auditor reports are retained at `/tmp/lsqv2-review/` (`gateAH.md`, `gateBC.md`, `rulings.md`, `block.md`, `store.md`, `load.md`, `rawrar.md`, `vec.md`, `parent-cross.md`, `plans.md`); this document synthesises and independently verifies them.*
