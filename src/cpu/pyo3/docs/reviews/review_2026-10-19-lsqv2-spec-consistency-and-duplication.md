# LSQv2 Spec Set — Consistency, Clarity, Self-Containedness and Duplication Review

**Date:** 2026-10-19
**Scope:** the 15-file LSQv2 specification set in `src/cpu/pyo3/docs/block_spec_cl/`
(`LSQv2_Block_Spec.md` + 14 sub-block specs; 4,631 lines, 2,174,620 bytes).
**Question asked:** is the spec set consistent, clear, self-contained and logically
coherent — and is there duplicated specification or redundant functionality that should
be merged?
**Review type:** independent spec-only review. No prior review report under
`docs/reviews/` was read, listed or grepped by this review or by its readers
(the independence rule was enforced as a hard instruction, see §2).
**Status of this document:** one consolidated report; it supersedes nothing and is
self-contained.

---

## 1. Verdict

**The set is not yet consistent, and it is not self-contained. It is clearer and more
complete than its size suggests, and its duplication is real but mostly *deliberate* —
the damage is concentrated in a small number of cross-spec seams, one stale
conventions table, one stale encoding ruling, one unfoldable authority rung, and a
revision ledger that has been left inside the normative text.**

| Dimension | Verdict | Basis |
|---|---|---|
| **Logical coherence** | **Fails at the seams, sound in the blocks** | **10 P0** and **35+ P1** distinct defects, nearly all of them *between* two files, or between a file and itself at an older site; the per-block mechanisms are otherwise complete and internally argued (§5) |
| **Consistency** | **Fails** | 5 same-set contradictions on normative paths (NC head-hold discriminator, `is_frag1` line index, squash granularity in §9, squash free key for the LRQ, admission conjunction's vector-only qualifier); each side cites the *same* ruling id |
| **Self-containedness** | **Partly fails** | behaviourally decodable without ADR 0043 (rules are folded at the site), but **not traceable** and **not decodable at ~12 anchors**; one authority rung (plan-set) and two labels (`ADR §302`, `H-3`/`STO-5`/`STO-8`) are unresolvable from the set; `SG-6` is empty |
| **Clarity** | **Fails on navigability** | 890 strike-through markers, 289 "superseded", 396 "CLOSED" and ~118 KB of §8 tombstones sit inside normative text; rationales, review history and counts are interleaved with requirements; no MUST/SHALL discipline |
| **Duplication** | **~30 % of the corpus is restatement** | 45 verbatim cross-file duplicate sentences; the cross-line-store ruling appears at ~20 sites in 8 files; the zero-participation-store ruling at ~13 sites; the squash contract at ~18; RAR↔RAW share ~40 % scaffolding |
| **Redundant functionality** | **Two genuine merge candidates, one non-candidate** | Merge: RAR+RAW scaffolding (into LQSupport), the five `VSQ-id prefix walk` statements (into Block §9). **Do not** merge RAR+RAW behaviour, VLQ/VSQ, PSQ/ORB — those duplications are load-bearing (§4.4) |

**Release recommendation: BLOCK** until §8's P0/P1 list is closed. The P0 items are
five text-level contradictions that make two implementers reading two different
approved specs build incompatible machines; none requires a new mechanism, and four
are one-line corrections. One (the `is_frag1` line index) needs an architect ruling,
because both sides carry a ruling id and the later one only *partially* strikes the
earlier.

The single most important structural finding is not any one contradiction: it is that
**the spec set has no working notion of "the text that is in force."** A reader cannot
tell, from a given paragraph, whether it is the rule, the rule it replaced, the reason
for the rule, or a record of the review that produced it. That is the root cause of
most of the individual defects below, and it is the one thing worth fixing structurally
(§7.1).

---

## 2. Method

### 2.1 What was read

* All 15 files were read **completely** by the review's readers, in ten independent
  clusters (one cluster per file, or per small family where the files are co-dependent:
  Block §0–§3, Block §4–§9, Parent+LQSupport, LoadUnit+LRQ, RAW+RAR+VLQ,
  PSQ, StoreUnit+StoreSetCL, VSQ, VectorLSQ+MergeBuffer, TestbenchInjection +
  set-wide census).
* Cross-file claims were verified against the file that the citing text names, plus
  the ADR-0043 ruling text where a ruling id was in dispute.
* Mechanical analyses were run over the whole corpus (label census, duplicate-sentence
  detection, §-reference resolution, link integrity, numeric-literal audit, skeleton
  comparison). Their numbers are reproduced in §6–§7 and are reproducible with the
  commands in §10.2.

### 2.2 Independence

Prior review reports exist under `docs/reviews/` (the folder this report is written
into). **None of them was opened, listed or grepped** by this review or by any of its
readers; the instruction was absolute in every reader's brief, and each reader's
coverage statement records that it held. Where a reader noticed a stray grep hit from
that tree, it recorded the hit as "skipped (independence)". The findings below are
therefore derived only from the 15 specs, ADR 0043's ruling text, `CONTEXT.md`, and the
template.

### 2.3 Severity scale used

| Level | Meaning |
|---|---|
| **P0 / Blocker** | Two competent implementers reading the set build incompatible machines, or an implementer cannot build the described behaviour at all. |
| **P1 / Major** | Implementable, but one of the two readings is wrong, or a mandated obligation is unconstructible/untestable as written. |
| **P2 / Minor** | Clarity, redundancy, traceability, maintenance hazard — no immediate behavioural ambiguity. |
| **P3 / Nit** | Wording, numbering, spelling. |

### 2.4 A note on what this review is not

This is a **text** review. It does not check the specs against the RTL/XiangShan
reference, against the CL implementation, or against the test suite's behaviour. It
also does not re-litigate design decisions: where a ruling is clear, this review only
asks whether the set states it **once, in one place, unambiguously**. Findings that
require a design choice are marked **[RULING NEEDED]** and are collected in §8.3.

---

## 3. What the set does well (kept, not to be "fixed")

Recorded first, because the remediation plan must not damage these:

1. **The single-source discipline for numbers actually holds.** Every capacity and
   width I could check (`VSQSize`, `VLQSize`, `PSQSize`, `ORBSize`, `NSQSize`,
   `MaxFlowNum`, `LRQSize`, `RARSize`, `RAWSize`, StoreSet sizes) is defined in Block
   §2/§2.4 and only *cited* elsewhere; **no sub-block re-defines a value**, and no two
   sites disagree on a number. (The only exceptions are illustrative parentheticals —
   §7.4 — not definitions.)
2. **The interface census is numerically coherent.** All ten block-boundary port groups
   checked (`translate_req`, `translate_result`, `dcache_load_pa_req`,
   `execute_vec_load/_store`, `write_addr`, `write_data`, `commit_*`,
   `nonSpecInstReady`, `tlbi_inv`, `violation_*`) have matching field order and widths
   at both ends, with one drift (E3 probe, §5.2) and one missing owner row (E1 fan-out,
   §5.2).
3. **Link hygiene is clean.** Every relative link in all 15 files resolves
   (0 broken of the full set), and every *qualified* cross-document section reference
   (`PSQ §3.8`, `LRQ §3.2a`, `LQSupport §3.6`, …) resolves to a heading that exists.
4. **The section skeleton is uniform.** All 14 sub-block specs carry §0–§8 with the
   same names and order (two §2 titles differ; TestbenchInjection uses a content-shaped
   §1–§5 — §7.3).
5. **Shared machinery is genuinely factored where it was factored.** `LQSupport` is
   real: RAR/RAW/LRQ/PSQ consume its FreeList/CAM/mask/squash-mark rules by citation
   rather than re-specifying them. The template for how the rest of the duplication
   should be removed already exists in this set.
6. **The load-side cause/fate table is total.** Every LRQ blocking cause has a
   LoadUnit s3 producer, every s3 fate maps to a cause, and the two id/carrier sets
   agree (`C_FF`, `C_TM`, `C_MA`, `C_ST`, `C_SMF`, `C_SO`, `C_RAR`, `C_RAW`) — a strong
   sign that the two most heavily amended files were nevertheless reconciled.
7. **Hazards are argued, not hidden.** The vacuity holes (`sta_done`, zero-cflow
   placeholders, empty-set universals), the double-in-flight hazard, the ring-distance
   inversion and the SQUASH-vs-free ordering all carry an explicit argument for why
   the mechanism is sound. The *reasoning* quality of this set is high; the problem is
   that the reasoning is stored in the same cells as the requirements.

---

## 4. Corpus audit (mechanical, reproducible)

These are whole-set measurements, independent of any reader's judgement.

### 4.1 Size and shape

| File | Bytes | Lines |
|---|---:|---:|
| LSQv2_Block_Spec.md | 405,200 | 849 |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | 241,939 | 408 |
| LSQv2_LSQParentCL_SubBlock_Spec.md | 197,428 | 323 |
| LSQv2_VirtualStoreQueue_SubBlock_Spec.md | 161,901 | 347 |
| LSQv2_LoadUnit_SubBlock_Spec.md | 148,635 | 319 |
| LSQv2_MergeBuffer_SubBlock_Spec.md | 146,766 | 251 |
| LSQv2_StoreUnit_SubBlock_Spec.md | 146,063 | 323 |
| LSQv2_LoadQueueReplay_SubBlock_Spec.md | 144,113 | 279 |
| LSQv2_VectorLSQ_SubBlock_Spec.md | 115,298 | 262 |
| LSQv2_StoreSetCL_SubBlock_Spec.md | 104,893 | 247 |
| LSQv2_TestbenchInjection_Spec.md | 103,131 | 189 |
| LSQv2_LoadQueueRAW_SubBlock_Spec.md | 89,300 | 234 |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | 71,293 | 215 |
| LSQv2_LoadQueueRAR_SubBlock_Spec.md | 59,948 | 201 |
| LSQv2_LQSupport_SubBlock_Spec.md | 38,712 | 184 |

For scale: the largest single line is 5,626 characters (a table row in the Block
spec), and the mean line is 470 bytes. The set is **dense**, not long — which matters,
because the usual remedy for "too much spec" (skim the prose) does not work here:
every paragraph carries a rule.

### 4.2 The revision ledger (%) — the dominant style defect

| Marker | Count |
|---|---:|
| strike-through spans (`~~…~~`) | **890** |
| occurrences of "superseded" | **289** |
| occurrences of "CLOSED" | **396** |
| §8 "Open Items" text | **~118 KB** (in 14 files; **0** genuine open items) |
| references to ADR 0043 by section/label | **~2,900** (`§20 G-N` 1,635; `§14 G-N` 583; `ADR 0043 §N` 436; `[g-*]` 278) |

Per file, the strike-through count runs from 4 (StoreSetCL) to 158 (ParentCL); §8 is
largest in VSQ (18,885 B), StoreSetCL (15,606), PSQ (13,522) and ParentCL (13,383).
The §8 sections are not open-item lists: they are **tombstone registers** — the old
text struck, the ruling id, the new rule restated, and often the argument for why the
old reading was wrong. They are historically valuable and *normatively inert*, but they
sit in the same numbered section family as the requirements, are cross-cited as if they
were requirements ("which the §8 row states"), and in at least three files they are
longer than the file's own §3.

### 4.3 Duplication, measured

Normalised sentence comparison across the 15 files (≥70 characters, whitespace- and
case-normalised, code fences removed) yields **45 sentences that appear verbatim in two
or more files**. The largest clusters:

| Duplicate sentence cluster | Files | Copies |
|---|---|---:|
| "per-cflow identity is the entry's `lq_idx`-keyed pass state, not a squash pair" | Parent, RAR, RAW, LRQ (+MB, VSQ variant) | 4 + 2 |
| `[ring-distance-non-alias]` / Lemma R / Lemma V paragraphs | Parent, LRQ, PSQ, VSQ | 4 |
| "`VLQSize = 120` ⇒ `2^(m−1) = 256 ≠ 240`" arithmetic | Block, VLQ, RAR | 3 |
| "the vector operand set this row delivers is owned by ReadOperand (`§20 g-7`)" | LoadUnit, StoreUnit, VectorLSQ | 3 |
| "no load-side NSQ and no load-side ORB" | Block, LRQ | 2 |
| "`psLsElem ≤ nsLsElem` … allocated from the free list at STA, one per cflow" | Block, VectorLSQ | 2 |

Sentence-level matching *understates* the duplication, because most restatement is
paraphrase. The full census — 22 clusters in the TestbenchInjection reader's pass, 21
in the Block-detail pass, 10 in the VSQ pass — is consolidated in §6.4, ranked by the
number of sites.

### 4.4 Duplication that is *load-bearing* (do NOT merge)

Stated explicitly, because "merge the duplicates" is the wrong instruction for half of
this set:

* **RAR vs RAW behaviour.** Same scaffolding, different laws: RAR releases on the E1
  snoop/eviction and *keeps the older load*; RAW registers on the `visibility` frontier
  and *nukes from the violating load*, with three fire sites and a P0–P3 pipeline. One
  mechanism with a mode flag would have to encode both a different release key and a
  different response (flush-after vs nuke), and the tests diverge. **Keep both; merge
  only the scaffolding** (§6.4, cluster 18).
* **VLQ vs VSQ.** Load ledger is completion-driven and in-order; store ledger is
  retire-walk-driven with a two-trigger free and a ring-distance invariant. Different
  owners, different invariants. Keep.
* **PSQ vs ORB.** Forwarding+drain vs parking, on one FreeList, with a documented
  bidirectional swap. The overlap is the FreeList primitive, already factored. Keep.
* **`create_vec_load` vs `set_store_delivery_done`.** Load completion vs store
  delivery — different directions. Keep.

The genuine merge candidates are named in §6.5.

---

## 5. Consistency defects (P0/P1) — cross-spec seams

Each finding below was verified against both texts by this review. Format:
**what the set says twice → which side to keep → evidence.**

### 5.1 [P0] NC head-hold discriminator — `¬isCacheable` vs PMA side-effect

* **Block §0 I11** (line 82): "an NC/MMIO LOAD holds until it is the ROB head … the
  mechanism is one control term — the `head-authorization` term the NC pass derives
  locally … gating only **`¬isCacheable`** passes (cacheable loads unaffected)".
  Repeated at Block §5.3 (521) and §7 (634).
* **LRQ §3.3** (line 153): "**NC-head hold (§20 G-44 CORRECTED 2026-10-17):** … **Scope
  is IO/device ONLY — plain NC does NOT wait:** the gate discriminator is
  **side-effect/device from PMA, NOT `¬isCacheable`**. … plain NC (`b001`) reads
  `side_effect = 0` and does not wait." Repeated at LRQ §0 (23) and Parent §5 (274).

Both cite **the same ruling id** (`§20 G-44`), and each side owns a test that the other
side's reading falsifies: Block §7 names `test_nc_head_only.py` ("an NC load does not
issue … while any older instruction is unretired"), LRQ §6 names
`test_io_dev_head_gate.py` ("a plain-NC cflow … must not wait"). For the legal encoding
`b001` (PBMT=NC, PMA=memory) the two specs mandate opposite behaviour, and no
implementation can pass both suites.

**Keep:** the LRQ/LoadUnit/Parent reading (the 2026-10-17 CORRECTED text is the later,
more specific statement, and three files agree with it). **Change:** Block §0 I11,
§5.3, §7 and §6.4 step 3 to the `side_effect` form, and re-scope Block §7's test name.

### 5.2 [P0] `is_frag1` on the store `translate_req` — line index vs struck

* **Block §2.1, ruling M5** (line 157): "**the store side USES the bit it kept:** on a
  store `translate_req` it is the **cross-line LINE INDEX** … `is_frag1 = 0` ⇒ low line,
  `is_frag1 = 1` ⇒ high line". Block §7 (668) and StoreUnit §1.2 (68) follow it.
* **PSQ §3.9** (line 277): "~~`is_frag1` here is the cross-line LINE INDEX (`0` low, `1`
  high), ADR §20 M5/G-9~~ **STRUCK (ADR §20 G-31): `line_idx` is DELETED … each cflow
  carries its own line-specific `vaddr`, which is what the DTLB actually translates,
  and `is_frag1`'s routing job was superseded by §20 G-11 … this [re-issue] presents it
  as 0**".

The two readings are not compatible: M5's *argument* is that `translate_result` carries
no vaddr echo and both cross-line requests share `idx`, so the tag pair is ambiguous
without the line bit; G-31's argument is that the vaddr-carrying request makes the bit
redundant. Both are in ADR 0043 §20, and G-31 is later but only strikes the *state
field* (`line_idx`), not M5's tag argument. **[RULING NEEDED]** — see §8.3. Until it is
ruled, the TestbenchInjection responder's `(idx, is_frag1)` keying obligation is
unimplementable, and Block §2.1 and PSQ §3.9 contradict each other on a path both call
normative.

### 5.3 [P0] Squash granularity — Block §9 still says uop-granular

* **Block §9, the CL-conventions table** (line 845): "Squash | walk-all within a
  structure; **squash is uop-granular** (per-uop marks — no ranges to split)".
* **Block §6.6** (line 587): "The boundary this port hands down is a ROB SLOT —
  **instruction-granular** (`§20 G-38`)", and the same section strikes the uop-granular
  text in place.

The conventions table is the sheet an implementer is told to follow, and two other
specs lean on it (§9 is cited as the modeling contract). Here the stale rule is not
struck, and the authority order ("this block spec > sub-block specs") makes it the
*winning* statement. **Fix:** replace §9's cell with the §6.6 form (mark-and-drain, one
parallel mark pass, instruction-granular, no uop ranges).

### 5.4 [P1] The LRQ's squash free key — `lq_snap` vs `rob_idx`

* **Block §6.6** (588): "RAR/RAW/**LRQ** free the matching entries by
  **boundary-instruction range membership on `rob_idx`**".
* **LRQ §1.1** (45): `squash_cancel` payload `(tid, lq_snap, include_inst)`; **Parent
  §3.2 order 5** (157) explicitly strikes "free the entries at or after the boundary
  instruction's `rob_idx`".

RAR/RAW genuinely do key on `rob_idx`; the LRQ does not. Block's three-way grouping is
right for two of the three. **Fix:** split the sentence — RAR/RAW = instruction-range
membership; VLQ/LRQ = `lq_snap` range.

### 5.5 [P1] Admission conjunction loses its vector-only qualifier

* **Block §0 I1 check** (72): "admission is `VSQ-free ∧ (NSQ-empty ∨ avail − its_takes ≥
  head.nsLsElem) ∧ (avail ≥ nsLsElem ∨ NSQ-slot-free)`" — unqualified, and the preceding
  sentence explicitly covers scalar stores (`nsLsElem = 2`).
* **Parent §3.1 #2** (125) states the conjunction only under "**Vector variant (E4a)**",
  and its scalar line (122) says a scalar credit shortfall "stalls the scalar IQ path
  (**the NSQ is vector-only**)"; **VSQ §3.1 #1** (100) adds "**the qualifier is the
  point**".

Under the stated authority order the unqualified Block form wins, and it lets a scalar
store take the `NSQ-slot-free` escape into a vector-only structure — overdrawing
`free_credits`. This is exactly the class of error the credit rules exist to prevent.
**Fix:** add "for a **vector** store uop" to the two NSQ disjuncts; state the scalar
form as `avail ≥ 2`.

### 5.6 [P1] Admission during the recovery window — NACK vs "no gate"

* **Block §6.6** (588): "**There is no done-gate and no dispatch admission gate** …
  there is no insert-`rdy()` stall gate during the window".
* **VSQ §3.3 step 1** (151): "**No dispatch may be in flight while it runs:** recovery
  NACKs admission (§3.1 #1) for its duration", and Parent §4.2 plus its
  `test_recovery_stall` side with VSQ.

The distinction that reconciles them (NACK *the one mark cycle*; no gate spanning the
physical-free window) is stated in neither. **Fix:** state it once in §6.6.

### 5.7 [P1] `vstart` denominator — `VLEN/EEW` vs `VLEN/SEW`

* **VSQ §3.2 #3** (and §6, §7, §8): "`vstart = uop_idx·(VLEN/EEW) + elem`" — and VSQ
  claims sole ownership: "no other structure computes `vstart`".
* **Block §6.4a step 5**, **Block §8**, **LoadUnit §3.8/§1.3**, **MergeBuffer §2**:
  "`vstart = uop_idx·(VLEN/SEW) + elem`" (and the uop element range
  `[uop_idx·(VLEN/SEW), (uop_idx+1)·(VLEN/SEW))`).

Two normative denominators for one architectural value; they differ whenever EEW ≠ SEW
(the widening/narrowing cases this set supports). **Not a ruling: a correction.**
`§20 G-60` rules that `vl` and `vstart` are **SEW-unit** quantities, and the
`[uop_idx·(VLEN/SEW), …)` uop-range term used by LoadUnit/MergeBuffer's participation
test is the uop's own element range in the same unit. The wrong side is therefore the
`VLEN/EEW` group — **VSQ §3.2 #3, §7, VectorLSQ §3.5 #3** — plus, outside this set,
`ReadOperand_Block_Spec.md:108`. G-60's own "homes" list omits all four sites, which is
how the drift survived. **Fix:** change the three in-set sites to `VLEN/SEW` and add
them to G-60's homes list.

### 5.8 [P1] Barrier clause on `drain` — PSQ says drained, Parent says held

* **PSQ §3.8** (264): "`drained` = `sta_done ∧ (link list empty ∧ ORB-empty)`, carved
  out for a zero-cflow placeholder" — no barrier term.
* **Parent §3.4 `drain_frontier` row** (181): "the row **also holds at a barrier VSQ
  entry until `barrier_processed`**", and the same disagreement exists for
  `retire_ready` (parent adds a clause it calls "subsumed, not contradicted").

An unprocessed FENCE therefore reads *drained* in the PSQ and *held* at the parent, and
the consumers (`C_ST` AMO-DRAIN, `C_SMF`, `has_stores_to_wb`) sit on both sides.
**Fix:** one home per frontier clause; add `∧ barrier_processed` to PSQ §3.8's `drained`
or delete the parent's clause.

### 5.9 [P1] The E3 probe pair — `memory_type` present at one end only

* **Block §3.1** (314): `VAProbeReq(tag, vaddr, memory_type)` / `VAProbePA(tag, paddr,
  memory_type)` — E3.
* **DTLBProbeCL §1.4/§1.5** (75–76): `dcache_va_probe_req(tag, vaddr)` /
  `dcache_va_probe_pa(tag, paddr)` — no `memory_type`; while DTLBProbeCL (239) says
  "E3's `memory_type` on `VAProbeReq`/`VAProbePA` … is unaffected by the strike", i.e.
  the omission is drift, not a decision.

The block that *owns* the probe channel has a two-field port; the block that *censors*
it has a three-field port. **Fix:** append `memory_type` at DTLBProbeCL (or strike the
probe half of E3 at Block) — do not leave both.

### 5.10 [P1] Squash fan-out inputs have no port row

* **Block §6.6** (587–588) requires `boundary_rob_idx`, `vsq_snap`, `lq_snap` and
  `ic_include_squash_inst` (`≥` vs `>` arm).
* **Block §3.1** (305) declares only `ic_squash(squashed_num, tid=0, boundary_pos=None)`
  and says the port "gains NO source field"; §7's W0 criterion forbids adding fields to
  the frozen port; and the TestbenchInjection spec is told to drive `include_inst`
  through that same port.

So the fan-out's four inputs exist nowhere in the interface contract, while §6.6 argues
about how one field "could not carry both" a count and a boundary. `boundary_pos`'s
meaning is explicitly withdrawn and never replaced. **Fix:** name the carriers of the
boundary slot and the `include` bit (whether on `ic_squash`, as Commit-sourced fields,
or as TB-driven registers) and reconcile with the W0 criterion.

### 5.11 [P1] `data_ready`'s definition is circular

* **Block §0** (56): "**Definition: PSQ §3.8 (cited, not restated here).**"
* **PSQ §3.8** (260): "`data_ready` … the same pattern over this structure's per-entry
  `dataValid` fact, **enumerated with its producer/consumer at §1.2**"; PSQ §1.2 points
  back to §3.8.
* **Block §3.6** (426): "**stated in full here because this is its publication home**".

The fifth frontier's only full definition is in Block §3.6, contrary to both files'
claims. **Fix:** point Block §0 at §3.6 and PSQ §1.2 at the per-entry fact.

### 5.12 [P1] Two files claim to be the canonical home of the frontier definitions

Block §3.6 says it is "the publication home … stated in full here"; PSQ §3.8 says it is
"the home", and LRQ/Parent cite PSQ. Meanwhile Block §0's rows for `st_addr_ready`,
`drained`, `visibility`, `retire_ready` restate the rules in full under a
"cited, not restated here" label. **Fix:** PSQ §3.8 owns the per-entry fold; Block §3.6
owns the publication table; Block §0 keeps only the vocabulary row and the pointer.

### 5.13 [P1] Zero-participation store — nine separate derivations

The rule "`vl = 0` / `vstart ≥ vl` ⇒ no cflow, no `write_addr`, `sta_done` never sets,
frontier must not pin, vacuous retire" is stated in StoreUnit §3.1a/§3.5/§6, PSQ
§3.0/§3.8, VSQ §2/§8, Block §0/§6.2, Parent §3.4, StoreSetCL §3.4, RAW §8 and
TestbenchInjection §0/§6 — the only *definition* of the `psLsElem > 0` reading is in
Parent §3.4, not at the frontier's home. This is the set's most-repeated ruling and its
most likely site of future drift (§6.4 cluster 2).

---

### 5.14 [P0] The PSQ reserve payload caps admission at 2 of the 4 legal store uops

* **PSQ §1.1** (the authoritative port, 41): payload `(tid, [(vsq_id, nsLsElem)] ≤ 2)`,
  "**ONE VEC CALL per cycle, up to 2 pairs**".
* **PSQ §3.0** (145): payload `≤ StoreInsertPorts`; **Block §2.3** sets `StoreInsertPorts =
  4`, and **Parent §3.1 #2** / Block §7's `G-27` test admit the legal bundle `{16, 2, 2,
  2}` — **four store uops in one cycle**.

Two of the four scalars can never be reserved, so admission and credit accounting cannot
close, and the PSQ states the bound twice with different values. **Fix:** §1.1 →
`≤ StoreInsertPorts`.

### 5.15 [P0] The PSQ cancel mark clears the only record of "marked but not yet freed"

* **PSQ §3.7** (256): the mark applies "field-clears (clear `allocated/addrValid/
  dataValid/…`)" and "**the PHYSICAL free is ASYNCHRONOUS** … on this structure's own
  schedule"; §3.5/§3.8 add "a cancel-**MARKED** entry is never selected for drain".
* **PSQ §2** (123) declares `allocated` as the occupancy bit, and **no `marked`/`dead`
  field exists in §2's tables at all**.

If the mark clears `allocated`, the asynchronous free arm has no work-set from which to
return the slot or the credit: the slot is on neither free list and matches no occupancy
test. Either `PSQCredits` leaks on every squashed store, or the slot leaks. **Fix:** add
a per-slot `marked` bit (set at the mark, cleared at the async free) and clear
`allocated` only at the free.

### 5.16 [P1] The store-side line index now has three positions, one of them inside the PSQ

§5.2 identified Block §2.1 (M5: line index) vs PSQ §3.9 (G-31: STRUCK, presents 0).
**PSQ §5** (311) holds a third position — "the **initial cross-line pair's two requests
still carry M5's LINE INDEX** on the tag" — while **PSQ §0** (9) says "the re-issue
presents 0 too — **the M5/§20 G-9 line-index use is superseded**". This is load-bearing
in a way the pure tag debate is not: PSQ §1.1/§2 latch `(vsq_id, is_frag1)` as the
`tlb_txn` slot's `location`, so under the §0 reading the two cflows of a cross-line store
get indistinguishable locations. **[RULING NEEDED]**, see §8.3.

### 5.17 [P1] PSQ `translate_result` handling is gated on `idx`, which does not identify a request

PSQ §3.7 (256): "their responses are **discarded by `idx`**"; PSQ §1.3 (67): the
response "is matched by [`tlb_hint`], **never by `tag`**" (`idx` is the VSQ id — shared by
both cflows of a store, and by every cflow of a vector uop). A response discarded rather
than matched-and-dropped leaves its `tlb_txn` slot never freed — the exact slot leak that
`§20 G-16` exists to prevent.

### 5.18 [P1] PSQ capacity: unmetered ORB occupancy and an unbounded swap rate

* An **ORB data-only entry** takes a slot and moves **0 credit** (by design, `§20 G-9`),
  so credits do not meter ORB occupancy: 16 pre-STA vector stores reserving
  `nsLsElem = 2` fill all 16 ORB slots while `free_credits` still reads 48. No
  `orb_free_list`-full rule exists (contrast the `tlb_txn` table's explicit
  full ⇒ RETRY, §2 (95)).
* **PSQ §3.6** (245) derives the site-2 RAW-fire bound from "a **swap taken for a new
  issue**, ≤ `storeAddrPorts + VStoreAddrPorts`/cycle", but §3.6 (238) states the
exchange is "STANDING, **not something a new issue has to trigger**". The bound that
  RAW §2's `P0Slots` is checked against therefore rests on struck text, and no per-cycle
  exchange count is stated anywhere.

### 5.19 [P1] `visibility` and `retire_ready` are the same predicate — the five-frontier set is not minimal

PSQ §3.8 (268) `retire_ready` = "oldest VSQ entry that carries store bytes … not yet
(`sta_done` ∧ all cflows **PSQ-resident** ∧ its **RAW check complete**)"; PSQ §3.8 (269)
`visibility` = "never passes a VSQ entry that (a) has any cflow outside the real PSQ …
**or (b) whose RAW check has not completed** … and is not drained". Same predicate, same
key space, **two published pointers**; the only difference is the candidate filter,
which `st_addr_ready`/`data_ready` already apply object-level. A **third name** exists:
"the ORB's visibility frontier" (§0's liveness bullet, §3.6). Result: five published
pointers ≈ **three distinct predicates** + one drain gate (`canWB`) + one cursor + one
cache. This directly contradicts Block §0's insistence that the count is five.
**Merge:** keep `visibility` (it already carries the barrier clause and the settled
escape), fold `retire_ready` into it, delete the ORB-local name.

### 5.20 [P1] StoreUnit: four normative gaps in one block

1. **Undeclared cross-child read.** §3.2 #1 compares the response's stamp against the
   **current published `state_tlb_walk_epoch[tid]`**, while §1.3's read list is
   exhaustive and ends "**nothing else**" (LoadUnit §1.3 *does* declare it). A reader
   implementing §1.3 literally omits the stale-result reject.
2. **The STD path has no source for `entry_id`.** `write_data(tid, entry_id, …)` needs the
   ids `write_addr` returns; §2 keeps none, §3.5 #2 explicitly forecloses the VSQ
   `link_head`→`link_next` route, and no `vsq_id → entry_id` resolver exists on either
   side — so the STD path's addressing is not closed by the spec.
3. **`set_can_wb` is misattributed.** §3.7 calls it "this block's only influence on
   drainability"; it is absent from §1.2's outputs and fires from the parent → VSQ §3.2
   #1b. Double ownership on the retire path.
4. **The TLB-table-full RETRY arm has no state.** §3.1 #3 promises "back-pressure at
   issue, never a dropped or orphaned translate"; §2 declares no retry/hold field,
   nothing bounds the hold, and the STA pipeline queues the scalar source behind a
   vector pass while it waits.

### 5.21 [P1] StoreSetCL: the ON/OFF acceptance gate cannot be executed as written

* §5/§3.6 require "prediction **ON** must beat **OFF** in byte-exact det=1 A/B", but the
  only knob that can produce OFF (`StoreSetEnable`) **has no home**: Block §2.3 carries
  no such row — no kind (config param vs CSR bit), no default, no statement of what OFF
  suppresses. The file's own local-constant rule is ": Block §2 is the single source".
* `squash(squashed_sq_idx, tid)` has **no `include` argument**, while Parent §3.2 row 8
  requires the `≥` arm ("the invalidation covers the VSQ ids at or after it"); `is_after`
  implements only `>`. A boundary-instruction store's `storeList`/LFST therefore survive
  the squash they are part of.
* §3.3 asserts "`addr_ready` has **no reader anywhere in the set**" while §2's invariant
  #1(b) reads exactly that bit.

### 5.22 [P1] Block §7's StoreSet acceptance term contradicts the file that retracted it

Block §7 (600) still requires "violations 1007/963 → near 0, **cycles strictly down**";
StoreSetCL §3.6/§7 record that this phrasing "contradicted that window" and was replaced
by a report-only ±10 % window — which Block §7 itself carries at (673). Two incompatible
acceptance texts for the same three `lrsc` benchmarks, and "near 0" is not a threshold.

### 5.23 [P1] Load side: five undefined carriers on normative predicates

`flushed[i]` (RAW §3.3 #1's candidate gate — no §2 row, no writer), `same-cycle-cancel`
(RAR §3.1 #1 and RAW §3.1 #1's `need_enqueue` — defined nowhere; the VLQ's use is a
different mechanism), the **producer of `data_valid`** (RAR §1.1's born-released fold
rests on it; neither RAR nor LoadUnit states how s2 computes it), **two Nack owners for
RAR admission** (LoadUnit's `rar_full = free_count < 2·LoadPorts` vs RAR's own
`can_allocate(offset)`, with §3.5's whole-or-nothing rule implying a third predicate — at
`free_count = 2·LoadPorts − 1` the gate Nacks while RAR would succeed), and
**`lq_free_edge`** — the condition gating *every* VLQ free, which appears in no port
table and no parent mesh row, unlike the parallel cross-structure read `reader_guard`,
which does have one.

### 5.24 [P0] The shared FreeList cannot be confirmed at the rate its PSQ consumer declares

* **LQSupport §1.1** (32): `do_allocate` — "1/cycle, `count ≤ alloc_width`"; §3.5 (123):
  "the **PSQ** allocates **one cflow per `write_addr` call** (`count = 1` …)".
* **Parent §1.2b W4**: `write_addr` is bound at "**≤ `storeAddrPorts +
  VStoreAddrPorts` calls/cycle**" (=3).

The PSQ instance must therefore confirm up to **three** allocations per cycle, one per
`write_addr` call, but the shared primitive's confirm port is declared at **one** call
per cycle — and the only escape (`count ≤ alloc_width`, one call) is explicitly
forbidden for the PSQ ("`psLsElem` is the *number of calls*"). This is the same class of
defect as §5.14 (a per-cycle bound that cannot carry the declared traffic), and it is
located in the **factored library**, so it silently affects every instantiator that
follows the PSQ pattern. **Fix:** declare the confirm port per-instance at the
consumer's rate (PSQ: ≤ 3 calls/cycle, `count = 1`).

### 5.25 [P1] The parent's combinational-read mesh is not the enumerated path it claims

Parent §1.2a is titled "Combinational-read mesh (F-12's fix; **every cross-child read
goes through the parent**)" and §3.7 #3 calls it "the one cross-child read path". The
table is incomplete for at least five read classes verified in the children: VSQ →
PSQ/RAW `age_matrix` (PSQ §3.3 reads it combinationally), RAR/RAW → LoadUnit+LRQ
`rar_full`/`raw_full`, LRQ+PSQ → parent `stale_count`/`has_stale`, VSQ's
`vsq_free`/`empty`/`recovering`, and the `lq_free_edge` condition (§5.23). Either the
mesh is the contract (and must be exhaustive) or it is a summary (and §3.7's "one path"
claim is false).

### 5.26 [P1] Seven child callee edges have no parent wire row

A grep of the parent for `revoke`, `alloc_tlb_txn`, `set_reservation`, `lrq_reissue`
returns **no matches**, yet the child port tables claim a parent route for each:
RAR/RAW `revoke` ("LoadUnit s3, W3 return path"), PSQ `alloc_tlb_txn` ("PSQ, W4"),
StoreUnit `set_reservation` ("LoadUnit s3"), LoadUnit `lrq_reissue` ("LRQ `reissue_out`",
adding "**NOT on parent W2**"), StoreUnit `sc_eval` ("parent §3.3"), MergeBuffer
`alloc_slot` (← VectorLSQ §1.2), and LoadUnit → MB beat / `flow_fault`. Since the parent
is the *sole* wiring owner (and its table claims to be exhaustive at 38 rows), each of
these edges is unreachable through the contract. This is the single largest wiring
defect in the set after §5.10.

### 5.27 [P1] The recovery window disagrees with itself in three places

Parent §4.2: "`state_recovery[tid]` clears **the cycle the marks are written** … during
that (single) recovering window: inserts NACK (`rdy()` false)"; Parent §4.4: "`recovering`
clears **the next cycle** and dispatch resumes"; Parent §6: `test_recovery_stall.py`
asserts "inserts NACK while `recovering`" — unsatisfiable if the flag clears in its own
cycle; Block §6.6 says there is no stall gate at all (§5.6). Four statements, one window.

### 5.28 [P1] Parent status signals: one name for two facts, one fact with no state

* **`tlb_walk_done`** denotes the epoch-carrying **level** in §1.2a/W16 and the
  *outstanding-set-empty* aggregation in §2 and Block §6.7 — two signals, one name.
* The **per-tid outstanding-translate counter** that the walk-drain aggregation is
  "computed from" has **no §2 state row, no increment/decrement rule and no §3.4
  publication row**, while the aggregation feeds `tlbi_sync_comp` on the normative path.
* **W4 and W4b** fire the *same* 1-call/cycle RAW port from two different parent rows
  with no named same-cycle arbiter, so a site-1 (STA) and site-2 (promotion) collision is
  undefined and the loser silently drops a violation check.

### 5.29 [P1] Parent W3's timing cell contradicts all three callees

W3 (64) says "combinational within the pass"; RAR §1.2 ("valid the cycle after that
request's query is scanned"), RAW §1.2 ("valid the cycle after the call (s2 → s3)") and
PSQ §1.1 ("response registered, read at the load's s3") all describe **registered**
responses consumed at s3. The *calls* are same-cycle; the *responses* are not. An
implementer following W3 builds a combinational forwarding/RAR/RAW response.

### 5.30 [P1] LRQ §1.1 vs Parent W6a vs LoadUnit §1.2 on whether `write_resolved_addr` has a wire row

LRQ: "the **parent's W-table carries no W# for it**, and LoadUnit §1.2's row claims
none"; Parent W6a: "**`write_resolved_addr(tid, resolved_addr_writes: …)`** — the s1
address-write edge"; LoadUnit §1.2: "… `write_resolved_addr` … LRQ (**parent W6a**)".
Two of the three name W6a; the third says it does not exist.

### 5.31 [P0] `uopNum` is defined twice, and one definition contains a clamp the other rejects

* **VectorLSQ §2** (79): "it is Block §2.1's `uopNum` = `min(max(1, LMUL×EEW/SEW, LMUL)
  × (nf+1), 8)` … (both qualifiers quoted from Block §2.1, not re-derived)".
* **Block §2.1** (171): "`max(1, LMUL×EEW/SEW, LMUL) × (nf+1)` … a **reject, not a
  clamp**".

`uopNum` is the **last-uop discriminator** (`uop_idx == uopNum − 1`) that frees the
per-instruction record (VectorLSQ §2/§3.2 #4/§3.3 #3). A clamped `uopNum` makes the last
uop unreachable for the configurations Block rejects, so the record never frees and the
`ls_insts[]` table wedges; and VectorLSQ attributes the clamped form to Block, which
disowns it. **Fix:** delete the `min(…, 8)` and the attribution.

### 5.32 [P0] Store instructions take `ls_insts[]` records but have no admission term

Block §2.2/§2.6 and I1 state the record table's gate as "**`ls_insts[]`-free** on the
**load** side" ("the table can never over-subscribe"), yet VectorLSQ §3.3 #3 frees the
record for a **store** instruction on `sta_acked ∧ std_trigger_delivered`, and §3.1 #2's
admission conjunction gains `ls_insts_free` **for loads only**. A store burst therefore
allocates records with no gate — the precise over-subscription the invariant claims is
impossible. **Fix:** make `ls_insts_free` a term of both conjunctions (or state why
stores cannot over-subscribe), and correct I1/§2.6's "load side" scoping.

### 5.33 [P1] The post-G-35 vector-load write path has no declared writer, and two blocks claim it

* **LoadUnit §3.1a #4** declares the "return-beat scatter into the MergeBuffer slot"
  **SUPERSEDED** by "a completing cflow's beat writes its own elements **partially into
  the renamed destination** via the reverse bank map / `mb_link`".
* **MergeBuffer §3.1 #2** says the beat writes "into the renamed destination register
  (`dest_vec_reg`) … a direct partial write", while §5 says "**PhysRegFile write
  mechanics stay with WriteBack**". MergeBuffer declares **no VRF-write output port**
  in §1.2.

So the load-side data path after G-35 has no port, no writer, and two claimants (plus the
six residual "scatter into the MergeBuffer slot" restatements of §5.2's companion defect).
**Fix:** name the port and the single writer (or revert to a stated MB-mediated write).

### 5.34 [P1] The load first-fault trap's `vstart` has no owner

MergeBuffer §3.4 #7 defers: "the trap-time `vstart` computation is the parent/commit
rules' (Block §6.4a step 5 shape), **not this block's**"; Block §6.4a step 5 and VSQ §3.2
#3 assign the computation exclusively to the **store** VSQ head walk, under an absolute
prohibition ("no other structure computes `vstart`"). A load `fof`/element-0 fault
reaches a trap whose `vstart` no structure is permitted to compute. **Fix:** assign the
load-side computation explicitly (MB slot or parent), and narrow the store-side monopoly.

### 5.35 [P1] The cflow count has a circular canonical home and no single definition

Block §3.5(a) #1 says "`nsLsElem == flowNum(uop)` per the **VectorLSQ spec §2** formula";
VectorLSQ §2 says the formula is "the **§3.5(a) #1** formula". The per-mode values are
restated in at least four files (Block §3.5(a)/§2.1/§2.6, VectorLSQ §2, VSQ §0 I15,
TestbenchInjection §3). This is the one place in the set where the "single source"
discipline fails outright — every other constant does have a home. **Fix:** declare
VectorLSQ §2 the count's normative home (it already declares itself the mode table's
home) and reduce Block to a citation.

### 5.36 [P2] Vector-cluster residue (six items)

`VLQ`'s `dst_initialised` is **set-only** across §1.1/§2, Parent W22 and MergeBuffer §1.2
— no rule reads it (a field, a port and a wire row carrying an unused datum); VectorLSQ
§2/§3.3 claim G-42's mark-and-drain but `ls_insts[]` declares **no `marked` bit and no
async-free path** (VSQ does); `VLoadPorts` is glossed as "the shared vector-dispatch
budget" while it bounds three ports with three distinct events (accept, issue,
`alloc_slot`); MergeBuffer's cflow-arrival bound is `LoadPorts` (the **scalar** port count)
with no derivation; `O-6` is cited 4× as the last-uop discriminator's basis and defined
nowhere; VectorLSQ §5 and MergeBuffer §0 cite "MergeBuffer §4" for V16's contract when
§4 is the timing table (`§0`/`§3.4` is meant).

## 6. Duplication and redundancy (the merge chapter)

### 6.1 The duplication figure

Removing §8 tombstones (118 KB) and the struck text (890 spans), the set still contains
**≥ 300 KB of restatement** — roughly 15 % of the corpus at paragraph granularity, and
about 30 % if counted in "rule instances" rather than bytes (a one-sentence rule is
often restated in 5–20 places). Four rulings account for a third of it:

| Ruling | Sites | Files |
|---|---:|---:|
| cross-line scalar store = TWO ordinary cflows, UQ deleted | ~20 | 8 |
| squash boundary = ROB slot / mark-and-drain / no uop pair | ~18 | 14 |
| zero-participation store (no cflow, vacuous retire) | ~13 | 10 |
| scalar `nsLsElem = 2` and the `2 − psLsElem` release | ~13 | 9 |

### 6.2 Duplication that is *necessary* — and should be converted to citation

Not all restatement is a defect: a spec set must be readable per file. The defect is
that the set does not distinguish **the home** from **a normative restatement**. It
already has the right idiom ("cited, not restated here", used correctly ~40 times); the
fix is to apply it everywhere, and to give every shared rule exactly one named home.

### 6.3 The named homes that do not exist

Several sections are *described* as "the home" by other files but do not contain the
rule, or are claimed by two files at once:

| Rule | Claimed home(s) | Reality |
|---|---|---|
| five VSQ-id frontier definitions | PSQ §3.8 **and** Block §3.6 | Block §3.6 restates in full; PSQ §3.8 defines four and points `data_ready` back at §1.2 (§5.11–§5.12) |
| barrier `drain` clause | PSQ §3.8 **and** Parent §3.4 | contradictory, not duplicated (§5.8) |
| `ring-distance` non-alias assert + lemmas | VSQ §3.3b/§8 **and** PSQ §3.8, Parent §3.4, LRQ §2 | four copies; the assert is only evaluable for one of the five carrier classes (§6.6) |
| `NSQ`/admission conjunction | Parent §3.6 (Block §4 row 3) **and** Parent §3.1 #2/PSQ §0 | split home, plus Block I1's unqualified form (§5.5) |
| "the mode's normative home" for flow count | VectorLSQ §2 (self-declared) **and** Block §3.5(a) #1 | identical copies; the `EEW = 64` domain already had to be hand-applied in both |

### 6.4 The 22 duplication clusters, ranked

(Ranked by site count; "canonical" = the site the rest should cite. Full per-cluster
locations are in the readers' artefacts; the top clusters follow.)

1. **Cross-line scalar store / two cflows / UQ deleted** — ~20 sites in Block §0/§1/
   §2.1/§6.2/§7, StoreUnit §0/§3.1/§3.6/§5/§7/§8, PSQ §0/§2/§5/§7/§8, VectorLSQ §0,
   RAR §0/§7, StoreSetCL §5, Parent §5, TestbenchInjection §0/§3/§4/§8. **Canonical:
   Block §0's cross-line row.** Delete the restatements in TB/VectorLSQ/StoreSetCL/RAR.
2. **Zero-participation store** — ~13 sites (§5.13). **Canonical:** PSQ §3.8 (frontier
   carve-out) + StoreUnit §3.1a (the coalesce edge); move Parent §3.4's `psLsElem > 0`
   definition to PSQ §3.8.
3. **Squash contract** — ~18 sites in 14 files. **Canonical:** Block §6.6 (contract) +
   Parent §3.2 (fan-out).
4. **Scalar `nsLsElem = 2` / credit release arithmetic** — ~13 sites. **Canonical:**
   Block §0 I1 + PSQ §3.0.
5. **The five frontiers** — Block §0 (5 rows), Block §3.6, PSQ §1.3/§3.8, LRQ §0/§3.2,
   Parent §4, TB §4/§6. **Canonical:** PSQ §3.8 (definitions) + Block §3.6
   (publication).
6. **`retire_ready` definition + settled escape + placeholder exclusion** — 4
   near-verbatim paragraphs. **Canonical:** PSQ §3.8.
7. **Ring-distance Lemma R/V** — 4 copies (VSQ §3.3b/§8, PSQ §3.8, Parent §3.4, LRQ
   §2). **Canonical:** VSQ §3.3b + §8.
8. **Epoch discipline (`intake-and-echo` + `advance-at-mark` + `re-arm-on-mark`)** — 5+
   restatements plus TB's two. **Canonical:** Block §6.7 + §3.6.
9. **§14 G-1 deferred RAW fire (once per `(cflow, epoch)`)** — 6 sites. **Canonical:**
   PSQ §3.9.
10. **`write_addr` per-cflow slot discipline** — 7 sites. **Canonical:** PSQ §1.1
    (signature) + Block §2.6 (bound).
11. **`uop_id` key** — Block §0 + StoreUnit, VSQ, VectorLSQ, MB, TB — **cite only.**
12. **`sq_snap` pre-own-reserve sampling** — 5 sites. **Canonical:** Block §0 `sq_snap`
    row.
13. **Barrier/fence six companions** — Block §6.5 and VSQ §3.6, near-verbatim.
    **Canonical:** VSQ §3.6.
14. **The `bc_free_sq_entries` formula** — Block §3.1, VSQ §1.3/§8, TB §4/§6.
    **Canonical:** Block §3.1.
15. **Flow-count mode table** — Block §3.5(a) #1 vs VectorLSQ §2, identical including
    the `EEW = 64` domain. **Canonical:** VectorLSQ §2.
16. **`memory_type` encoding** — Block §5.1 declares itself "the single authority … none
    restates the encoding" while LRQ §2 restates all five codes verbatim. **Delete the
    LRQ copy.**
17. **Bounded single-pass prefix walk (bound / stop / resume)** — PSQ §3.8/§5, VSQ
    §3.2/§4, StoreSetCL §3.4, RAR §3.2. **Canonical: a Block §9 convention row.**
18. **RAR↔RAW record scaffolding** — `allocated`, `lq_idx`, `lrq_idx`, CAM key+mask,
    `free_list`, `resp[slot].alloc_id`, `revoke`, squash-mark, per-cycle CAM pass: ~40 %
    of both files' §2/§3. **Canonical:** an LQSupport §2 record template + §3.7 mark;
    each file keeps only its registration law and fire sites.
19. **`is_before`/`is_not_before` age law** — defined once (Block §0) and correctly
    cited (positive), but the width/space arithmetic is restated in VSQ, VLQ, RAR,
    Parent with numerals (§7.4).
20. **Test obligations** — the squash family appears in 10 files with 10 different file
    names for one contract; the frontier family in 6. **Canonical:** one consolidated
    test plan with stable ids (§7.5).
21. **Block §7 restates TB §6's assertions verbatim** (e.g. `test_nc_head_only.py`'s
    three arms). **Canonical:** Block §7 names the test; TB §6 states the assertion.
22. **Per-file §0 "Inherited Frozen Decisions"** — ~90 % identical across the load
    family and across the store family. Acceptable as a reading aid, but it is the
    reason the same ruling is re-argued in each file's §3.

### 6.5 Merge candidates (concrete)

| # | Keep | Fold in | Because |
|---|---|---|---|
| M-1 | `LQSupport` §2 record template + §3.7 squash mark | the shared RAR/RAW record scaffolding and `revoke`/`resp` shape | ~40 % of two 60–90 KB files is the same text; the *laws* stay distinct (load-bearing, §4.4) |
| M-2 | one Block §9 "prefix-walk" convention row | the bound/stop/resume prose in PSQ §3.8/§5, VSQ §3.2/§4, StoreSetCL §3.4 | five copies of one mechanism shape; the only per-site difference is the predicate |
| M-3 | VectorLSQ §2 | Block §3.5(a) #1's per-mode values | self-declared home; the `EEW = 64` domain already drifted once |
| M-4 | PSQ §3.8 | Block §3.6's duplicate frontier definitions | two competing "home" claims (§5.12) |
| M-5 | VSQ §3.6 | Block §6.5's near-verbatim six companions | one home for the barrier flag |
| M-6 | Block §0 cross-line row | ~19 restatements | largest single ruling in the set |
| M-7 | PSQ §3.8 + StoreUnit §3.1a | the other 11 zero-participation derivations | §5.13 |
| M-8 | one consolidated squash/frontier test plan | 10 per-file squash test rows, 6 frontier rows | no test-id scheme exists set-wide (§7.5) |
M-9 | a `LQSupport` **staged-array primitive** (depth, admission width, never-drop) | `rar_p0[]` (RAR §2) and `nuke_pipe.p0[]` (RAW §2) | one mechanism, two parameterisations (`RarP0Slots ≥ LoadPorts` vs `P0Slots = MaxFlowNum + storeAddrPorts`), two near-duplicate test obligations; RAR §2 already calls itself "the RAW mirror" |
M-10 | PSQ §3.8 `visibility` | `retire_ready` and "the ORB's visibility frontier" | same predicate published three times (§5.19) |
M-11 | LQSupport §3.1/§3.2/§3.3 (hash, key, three match kinds) | RAW §0/§3.3's bit-slice restatement and RAR's local `key_match`/`exact_key_match`/`mask_overlap` names | the support library already owns them; local aliases invite the wrong match kind |

**Not merge candidates** (explicitly): RAR+RAW behaviour, VLQ+VSQ, PSQ+ORB,
load-vs-store completion surfaces (§4.4).

---

## 7. Clarity, self-containedness and structure

### 7.1 The root cause: no "text in force" discipline

Three mechanisms fight inside one document family:

1. **Strike-through used as the edit history** (890 spans). Some struck text is
   *corrected* (the replacement follows in the same cell); some is *deleted* with no
   replacement (fine, if it stays struck); some is *still the rule* elsewhere in the
   set (the drift cases in §5); and some is struck *inside a ruling quote*, so the
   reader cannot tell whether the ADR's words or the spec's are in force.
2. **Tombstone sections (§8)** that restate normative rules in the past tense
   ("RULED … TOMBSTONED") and are then cited as if they were normative.
3. **Review-process commentary inside normative cells**: "the defect six reviews
   found", "the four-review response ordered this sentence DELETED", "review R2's
   `BLK-09`, which the restructure transferred rather than closed", "a future reader
   must not add a settled entry back", "no reviewer should read it as a satisfied one
   or as an unmet one".

**Recommendation (structural, highest value):** adopt a three-part file discipline and
apply it mechanically — (a) **normative sections contain only rules**, with the reason
in one sentence; (b) **all ruling provenance moves to a single appendix per file**
(`§9 Ruling register`: label, ruling, date, what it replaced), replacing both the
inline struck text and the §8 tombstones; (c) **strike-through is removed from
normative text entirely** — a superseded rule is either deleted or rewritten, never
kept in place. This alone removes ~200 KB and eliminates the class of defect in §5.3,
§5.4, §6.3 and much of §7.4.

### 7.2 Normative force is under-signalled

The set labels sections "(normative)" and then writes requirements in declarative prose
(0–4 `MUST`/`SHALL` per file; **zero** in PSQ, VSQ, StoreUnit, StoreSetCL, Parent,
VLQ, RAR, LQSupport, RAW). Statements that are requirements, statements that are
rationale, and statements that are arguments-by-history are typographically identical.
Combined with §7.1 this is why a competent reader can implement a stale rule in good
faith.

**Recommendation:** one keyword per force level (`MUST` for a requirement, `SHOULD` for
a liveness/perf expectation, plain prose for rationale), and a rule that a rationale
sentence never contains a `MUST`.

### 7.3 Structural deviations (all minor, all checkable)

* `LSQv2_TestbenchInjection_Spec.md` — the only file not named `_SubBlock_Spec.md`, and
  the only one whose §1–§5 are content-shaped rather than interface/state/functional/
  timing/simplifications. Its §6 test-dir suffix is absent.
* `LSQv2_LSQParentCL` §6 names `LSQv2_LSQParent/` while the file is `...ParentCL` — the
  only block whose test dir drops the `CL`.
* MergeBuffer §2 is "Slot State"; VectorLSQ §2 is "Internal State and the Flow Count".
* The Block spec's §4 sub-block map is numbered 3,4,…,15,**2** with **no row 1** —
  while other sections cite map rows by number.
* Block §9's own rules are violated by the files it governs (§7.4).
* All 15 files deviate from `_TEMPLATE_CL_Block_Spec.md` (the template's §1/§2/§5/§6/§7
  have no counterpart); the family uses its own de-facto skeleton and says so in
  Block §0 ("Variant B"). The template is stale with respect to this family — either
  update it or record the family as Variant B in the template.
* 13 of 15 files carry the `Variant: LSQv2 variant declared at Block §0` pointer that
  Block §0 promises; **missing** in `LSQv2_LSQParentCL_SubBlock_Spec.md` and
  `LSQv2_TestbenchInjection_Spec.md`.

### 7.4 The set violates two of its own conventions

* **"Widths: symbolic, never inline numerals" (Block §9) and I2 "no spec or code
  contains a bare numeric capacity"** — falsified by the sub-block specs' worked
  examples: `VSQSize = 128` (PSQ ×5, VSQ ×9), `PSQSize = 64` (VSQ ×4, PSQ), `VLQSize =
  120` (VLQ ×4, RAR ×2), `ORBSize = 8` (PSQ), and the `2^(m−1) = 256 ≠ 240` arithmetic
  repeated verbatim in Block, VLQ and RAR. I2's own *Check* then exempts the §2 tables,
  so the invariant's body and its check state different rules — "pass" is undefined.
  **Fix:** keep the exemplar arithmetic in Block §2 only and cite it.
* **"each sub-block §0 carries a one-line pointer"** — 2 of 15 do not (§7.3).

### 7.5 Traceability of obligations

* **No test-id scheme exists set-wide** (0 matches for a `LSQv2-<block>-NN` pattern),
  while §6 tables and Block §7 name ~34 individual test files. Several obligations are
  named in two homes with different names (Block §7 `test_nc_head_only.py` ↔ TB §6
  `test_io_dev_head_gate.py`; 10 different file names for the one squash contract).
* 0 of the 15 `docs/block_testplan/LSQv2_*_Test_Plan.md` files exist (declared a
  settled deferral in Block §4), 0 of the ~34 named test files exist, and
  `pymtl3/o3/lsq_v2/` does not exist. The specs are forward-looking, which is
  legitimate — but the deferral is stated for *test plans only*, not for the code/test
  path template that §4 and §9 assert as the layout.
* §7's gate criteria reuse `R1`/`R2`/`R4` as *names* for different rulings in the same
  section, so a gate report cannot cite a criterion unambiguously; two §7 "Homes" lines
  point at sections that do not exist (`RAR §110`, `LRQ §3.10`).

### 7.6 Self-containedness: what is decodable and what is not

**Verdict: behaviourally decodable without ADR 0043; not auditable without it; and not
decodable at ~12 anchors.**

* ~2,900 ADR label references (`§20 G-N` 1,635; `§14 G-N` 583; `ADR 0043 §N` 436;
  `[g-*]` 278). I verified that **all** cited `G`-numbers exist in ADR 0043 §20/§14 and
  that no citation points at the wrong ruling section. In the overwhelming majority of
  sites the rule is restated next to the label — the set's "`<G-N> — RULED: <the rule>`"
  house style works. The cost is ~2,900 forward references and a corpus that cannot be
  diffed without opening a 295 KB ADR (66 % of the spec set's own size).
* **Unresolvable from the set (and, for some, from the ADR too):**
  | Label | Where | Status |
  |---|---|---|
  | `ADR §302` | Block §0 I1, §2.6; Parent §3.1/§4 | ADR 0043 has no §302; the label is misspelled *inside the ADR too* — it is the authority cited for a normative admission rule |
  | `H-3` | VSQ §3.3b heading | no content anywhere |
  | `STO-5`, `STO-8` | VSQ §2/§3.2 | references to withdrawn prior text; unverifiable |
  | `SG-6` | LRQ §3.7 heading | 1 occurrence set-wide, no content, no reader action |
  | `plan-set R9`, `spec-set S3`, `plan-set §5` | Block §3 preamble/§3.7/§6.5 | **the top of the set's own authority order** (Block §3.7), with no folded statement of what they rule |
  | `L8`, `CG-9 Option A`, `C-11`, `C-12`, `Q-8`, `Q-21`, `Q-27` | Block §3.1, PSQ §3.8, Parent §2, VSQ §1.3/§8 | content lives only in review documents outside the spec set |
* **Declared holes:** Block §0 states that assumed decisions "are recorded in ADR 0043
  and CONTEXT.md, not in per-file §9.2 sections" — i.e. the set knowingly outsources a
  class of decisions. That is a legitimate choice only if the ADR is versioned with the
  specs (it is not: the ADR is a 402-line ruling record with 63+ numbered rulings and
  its own strikethroughs).
* **External interface dependency the set cannot satisfy:** the squash payload requires
  Commit-side fields (`ic_squash_rob_idx`, `ic_include_squash_inst`) that no LSQv2 port
  row declares (§5.10).

### 7.7 A wording hazard that will bite

The token "**scaled**" names two different configurations one character apart: the
tier table's VLEN-scaled columns (`x=2/x=4`, `LRQSize` 256/512) and the
"scaled-down (§2.4)" `MinimalLsqV2Config` (`LRQSize` 24). A §2.6 machine-checkable
constraint ("`ORBSize = PSQSize/4` at the parity and scaled tiers") therefore reads as
`16/4 = 4 ≠ 8` in the column-head sense. Same class: "**the VSQ id**" names a 7-bit slot
index at Block §2.1 line 157 and a 9-bit age key at §2.1 line 133; "`ldWbPtr`" vs
"`ld_web_ptr`/`ld_wb_ptr`"; `sq_snap` vs `vsq_snap`; `has_mask` → `has_exec_context`;
`cflow-resident` / `raw-check-complete` / `raw_check_complete` / `check_complete` (four
spellings of two facts, with the set itself declaring "canonical spelling (set-wide)");
`uop_id` vs `(rob_idx, uopIdx)` vs the three legacy spellings `uopIdx`/`uop_idx`/`uop_id`;
`entry_id` vs `lq_idx`.

---

## 8. Remediation plan

### 8.1 P0 — contradictions that change the machine (do first; 10 items)

| # | Item | Files | Effort |
|---|---|---|---|
| 1 | NC head-hold discriminator (§5.1) | Block §0/§5.3/§6.4/§7 (adopt `side_effect`) | 4 one-line edits + 1 test rename |
| 2 | Squash granularity in §9 (§5.3) | Block §9 | 1 cell |
| 3 | `is_frag1` line index (§5.2) **[RULING NEEDED]** | Block §2.1/§7, PSQ §3.9, StoreUnit §1.2, TB §4 | 1 ruling, then 4 edits |
| 4 | Squash fan-out input carriers (§5.10) | Block §3.1/§6.6/§7 | 1 interface decision, 3 edits |
| 5 | LRQ squash free key (§5.4) | Block §6.6 | 1 sentence split |
| 6 | PSQ reserve payload caps admission at 2 of 4 (§5.14) | PSQ §1.1 | 1 bound |
| 7 | PSQ cancel mark clears the only "marked" record (§5.15) | PSQ §2/§3.7 | 1 field + 2 rules |
| 8 | FreeList confirm rate vs PSQ's 3 calls/cycle (§5.24) | LQSupport §1.1/§3.5 | 1 bound |
| 9 | `uopNum` clamp vs reject (§5.31) | VectorLSQ §2 | delete a clamp + an attribution |
| 10 | Store `ls_insts[]` records have no admission term (§5.32) | Block §2.2/§2.6/I1, VectorLSQ §3.1 | 1 term + 2 scopings |

### 8.2 P1 — one reading is wrong or unconstructible (do in the same pass; 22 items)

*Admission / credit / capacity:* vector-only qualifier (§5.5); unmetered ORB occupancy and
the unbounded exchange rate (§5.18).
*Recovery / squash:* NACK vs no-gate (§5.6); the three-way recovery window (§5.27);
the PSQ `idx`-gated translate response (§5.17).
*Frontiers:* barrier clause on `drain`/`retire_ready` (§5.8); the `visibility` ≡
`retire_ready` duplicate (§5.19).
*Interfaces:* E3 probe width (§5.9); seven child edges with no wire row (§5.26); the
mesh that is not exhaustive (§5.25); W3's timing cell (§5.29);
`write_resolved_addr`'s contested W-row (§5.30); `tlb_walk_done`'s double meaning and
the stateless outstanding-translate counter (§5.28); `alloc_tlb_txn`'s second
StoreUnit→PSQ edge.
*Blocks:* `vstart` denominator (§5.7); the four StoreUnit gaps (§5.20); the StoreSetCL
ON/OFF gate, `include`-less squash and dead-`addr_ready` claim (§5.21); Block §7's
retracted cycle term (§5.22).
*Definitions:* `data_ready`'s circular home (§5.11–§5.12); zero-participation's nine
homes (§5.13); the five undefined load-side carriers (§5.23); `memory_type`'s
restatement (§6.4 #16).

### 8.3 Rulings required (cannot be fixed by editing)

1. **`is_frag1` on store `translate_req`** — is the tag pair disambiguated by the line
   bit (M5) or by the per-cflow `vaddr` (G-31)? (§5.2)
2. **`vstart` denominator** — `VLQ/EEW` chunks vs SEW-unit element indices (§5.7).
3. **NC head-hold scope** — plain-NC included or device/IO only (§5.1); three files
   already assume the latter.
4. **Plan-set / spec-set authority rung** — either fold `R9`/`S3`/`plan-set §5` into the
   spec set, or remove them from the authority order in Block §3.7.

### 8.4 Structural (schedule separately, highest long-term value)

1. **Ruling register** per file + removal of all strike-through from normative text
   (§7.1). Target: −200 KB, and the elimination of the §5.3/§5.4/§6.3 defect class.
2. **One home per shared rule**, applied via the M-1…M-8 merges (§6.5).
3. **Normative-force keywords** (§7.2).
4. **Stable obligation ids** + one consolidated test plan for the squash and frontier
   families (§7.5).
5. **Convention compliance sweep**: inline numerals (§7.4), the Variant pointer
   (§7.3), the template reconciliation (§7.3).

### 8.5 Suggested order of work

1. P0 items 1–2, 4–5 (pure text, no design risk) → re-run the `wrow_census` /
   `applied_form_census` tools.
2. The three rulings (§8.3) → then P0 item 3 and P1 items.
3. The M-1/M-2 merges (largest duplication wins).
4. The ruling-register restructure (largest clarity win; do it once, after the content
   is settled).

---

## 9. Coverage and limitations

* **Full-file coverage:** all 15 files read end-to-end by at least one reader; the Block
  spec was read by two readers with disjoint ranges (§0–§3, §4–§9), and the files most
  often cited by others (PSQ, Parent, VSQ, LRQ, RAW) were additionally read
  cross-section by the readers of their neighbours.
* **Coverage of the findings above, per cluster:** all ten clusters are represented —
  Block §0–§3, Block §4–§9, Parent + LQSupport, LoadUnit + LRQ, RAW + RAR + VLQ, PSQ,
  StoreUnit + StoreSetCL, VSQ, TestbenchInjection + set-wide census, and
  VectorLSQ + MergeBuffer (§5.31–§5.36). The VectorLSQ/MergeBuffer cluster's
  cflow-definition matrix found **one canonical home for the cflow definition (Block §0,
  with ADR §1 as authority; ≥4 restatements), an operational home for the coalescing
  kernel (StoreUnit §3.1a, correctly cited by LoadUnit), a consistent return-side
  definition (MergeBuffer), and no home at all for the count formula (§5.35)** — no
  contradictory cflow *definition* exists, which is why §6.4's cflow row is a redundancy
  finding rather than a P0.
* **Not covered:** the RTL/XiangShan reference, the CL implementation, test behaviour,
  and the contents of ADR 0043 beyond the ruling text needed to adjudicate a conflict.
  `docs/reviews/` was deliberately not read (independence); therefore this report makes
  no claim about whether a finding is new.
* **Known limitation:** ten readers means ten slightly different reading depths; a
  finding's absence from this report is weak evidence of absence. The mechanical
  measurements in §4 and §7 are exhaustive over the corpus and do not have this
  limitation.
* **Reproduction:** the corpus measurements are reproducible with standard tools over
  `src/cpu/pyo3/docs/block_spec_cl/LSQv2*.md`:
  strike-throughs `grep -o '~~' | wc -l`; label census
  `grep -oE '§[0-9]+ ?[Gg]-[0-9]+'`; duplicate sentences by normalising
  `re.split(r'(?<=[.;!?])\s+|\n')` at ≥70 chars and intersecting per-file sets; link
  integrity by resolving every `](...)` target relative to the file; §-reference
  integrity by matching every `<Doc> §N(.M)` against that document's heading set
  (result: 0 unresolved).

---

## 10. One-paragraph summary

The LSQv2 set is an unusually careful body of specification — its mechanisms are
argued, its constants are genuinely single-sourced, its interfaces mostly match
byte-for-byte at both ends, and its hazards are named and closed. It is nevertheless
**not releasable as a specification**: five normative contradictions survive in which
both sides cite the same ruling (NC head-hold, `is_frag1` at three positions, §9's squash
granularity, the LRQ free key, the admission qualifier), three per-cycle bounds cannot
carry the traffic the set declares (PSQ reserve pairs, the FreeList confirm rate, the
unbounded ORB exchange), one cancel rule destroys the only record the asynchronous free
needs, one conventions table states a retired rule that the authority order makes
binding, one interface extension exists at only one end, seven child edges have no parent
wire row, the squash fan-out's own inputs have no port row, and the fifth frontier is
defined circularly — while `visibility` and `retire_ready` turn out to be one predicate
published twice. Around those seams sits a revision ledger — 890 strike-throughs, 289
"superseded", ~118 KB of tombstones, ~2,900 ADR label references — that has been left
inside the normative text, so a careful implementer cannot reliably tell the rule from
its history. Fix the ten seams first (six are one-line edits), take the three rulings,
then invest once in a "text in force" restructure: normative sections with rules only, a
ruling register per file, and one named home for every shared rule.
