# A8 — Plan-set fidelity (the 3 plan-sets) + ADR 0043 self-consistency

**Scope reviewed.**
*Part 1* — `docs/superpowers/plans/2026-10-02-plan-set-lsq-v2.md` (657 l),
`2026-10-02-plan-set-lsq-v2-spec-set.md` (455 l), `2026-10-03-plan-set-lsq-v2-refinement.md`
(374 l), against the 15 `docs/block_spec_cl/LSQv2_*.md` specs and `docs/status.md`.
*Part 2* — `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
(281 l) §1–§20 in full: supersession integrity, the Status line (l3/l7), the §20 closing
note's per-ruling-checklist ruling and its `Homes:` completeness, internal arithmetic and
`§`-cross-refs, a full spot-check of every `Homes:` citation, and the `ORBSize` /
UnalignQueue-tombstone items.

**Method.** Read all four documents end to end (ADR in two passes by `sed`/`Read` offsets);
`grep -n` token sweeps over the 15 specs for every ruling's key token; section extraction
(`awk '/^## N\./,/^## N+1\./'`) to test each *named* home rather than the file as a whole;
git archaeology on the Status lines only. No test/build/python run.

**Already verified elsewhere (cited, not re-derived):** the main agent's §2.5 (9 `Homes:`
clauses all in §20 vs 92 normative bullets in §12–§20; "55 flags"→54; exactly 3 `SUPERSEDED
by §15 R4` UnalignQueue markers at §7/§11/§14 G-13; the `G-n`/`g-n` standing rule; the Status
line's "~21 across 7 files" and "half-applied 1-credit" clauses now false while the flag-list
clause is true); §2.4 (its own 13-home sample: 10 APPLIED / 3 PARTIAL / 0 MISSING);
§2.6/§5.2 (the three plan-set Status lines; plan-set-1's 1 "0043" occurrence and 33 live
superseded statements with 0 markers; the §1.4 E1–E4-with-E5-only-in-preamble reading; the
stale `status.md` register entry). I state below only what I read myself.

---

## 0. LEAD FINDING — Part 2 item 3: `Homes:`-list completeness

### The measurement (given by the coordinator; confirmed independently)

The ADR carries **exactly 9 `Homes:` clauses — `0043-…​.md:221,222,223,224,225,226,227,228,250`
— all inside §20**. Against the **92 normative bullets of §12–§20**, that is:

| Section | Normative bullets | Carries a `Homes:` clause |
|---|---|---|
| §12 (R1–R4 + 3 amendments) | 7 | **0** |
| §13 (R5/R6 + liveness) | 5 | **0** |
| §14 (G-1…G-13 + G-3 amend + F1-B + R4 amend + R3 amend) | 16 | **0** |
| §15 (R1–R5) | 5 | **0** |
| §16 (8 bullets) | 8 | **0** |
| §17 (6 bullets) | 6 | **0** |
| §18 (3), §19 (2) | 5 | **0** |
| §20 | 24 | **9** (M1–M6, W4a/W4b, ORBSize, `nuke_out`) |
| **§12–§20 total** | **92** | **9** |

So **83 of 92 normative bullets (90 %) carry no homes-list at all**, and §12–§19 — which
contain every mechanism ruling that shaped the delivered set (G-1, G-2, G-3, G-10, R1–R5,
`g-P5`, `g-L15`, the sizing block…) — carry **zero**.

### Is the ruling coherent and actionable?

**Coherent: yes.** The §20 closing note (`0043:253`) says a ruling "is delivered as a
per-ruling checklist — each ruling in this ADR names the files it must appear in — and
verified by two mechanical gates … (i) a live-open-flag census keyed on *semantic status
under a surviving flag-id* … and (ii) the W-row seam matrix". Both gates are well-formed,
and both are the right shape: gate (i) is exactly the check that has failed in five prior
waves, and gate (ii) is the one that has caught every cross-file defect in this set.

**Actionable: only partially — and this is the review's central methodological finding.**

1. **The premise is false for 90 % of the record.** A checklist whose entries mostly do not
   exist cannot be executed. An implementer (or a gate) tasked with "walk each ruling's
   homes" has homes for 9 rulings and free-text for 83.
2. **Even the 9 that exist are not complete enough to serve as the checklist.** See below.
3. **The gates check the specs, not the ADR's own homes-lists**, so a missing home is
   invisible to both gates: a ruling can be absent from a file *and* absent from the list
   of files it must appear in, and both gates still report clean.

### The 9 `Homes:` lists — my independent spot-check (31 citations)

**Framing.** The main agent has already spot-checked 13 rulings' homes (10 APPLIED / 3
PARTIAL / 0 MISSING at a named home; its three PARTIALs were M1, M3, M6). The table below is
my **independent** pass and it is a **sample**: I checked **every home named in all nine
`Homes:` clauses** (31 citations — a *superset* of those 13, so it overlaps rather than
duplicates), but I did **not** check the free-text `file §x.y` citations inside the other
**83 homeless bullets**, nor any `PSQ:122`/`StoreUnit:292`-style line-number citation.

**What I skipped by name:** §12's four `Apply:`/`State in:` free-text lists (`0043:125-128`),
§14's G-1…G-13 inline `Apply:`/`Align`/`State in` lists (`0043:145-157`), §16–§17's per-bullet
`Fix …` site lists, §18–§19's five bullets, and §20's 15 non-`Homes:` bullets (`0043:229-251`).
Those are mechanism agents' territory. My three named-home MISSINGs (rows 21, 27, 28) are all
*within* the nine `Homes:` clauses, so they are not an artifact of the sample frame.

| # | Ruling | Named home | Verdict | Evidence |
|---|---|---|---|---|
| 1 | §20 M1 | Block §0 two fact rows | **APPLIED** | `LSQv2_Block_Spec.md:39` (`PSQCredits`), `:45` (`sta_done` row) |
| 2 | §20 M1 | PSQ §3.4 | **APPLIED** | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:163-167` |
| 3 | §20 M1 | PSQ §3.8 | **APPLIED** | `…PSQ…:228,230` (`st_addr_ready` / `retire_ready` both carry `sta_done`) |
| 4 | §20 M1 | **PSQ §3.1a** | **S3 — dangling section** | PSQ has **no `### 3.1a` heading** (`grep -c '^### 3.1a'` = 0); the content is in §3.1 (`…PSQ…:130,132`) |
| 5 | §20 M1 | parent §3.4 frontier rows | **APPLIED** | `LSQv2_LSQParentCL_SubBlock_Spec.md` `sta_done` ×3 |
| 6 | §20 M2 | PSQ §1.1 | **APPLIED** | `…PSQ…:39` — "`(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` … Keyed by `vsq_id` (ADR §20 M2)" |
| 7 | §20 M2 | VSQ §1.1 | **APPLIED** | `…VirtualStoreQueue…:36,97,274` — "`enq_alloc` — the returned id IS the credit key" |
| 8 | §20 M2 | parent W1 | **APPLIED** | `…LSQParentCL…:54` — "a PSQ `reserve_credits` call, keyed by `vsq_id` — payload `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`, ADR §20 M2" |
| 9 | §20 M3 | VSQ §3.2 #1a | **APPLIED** | `…VirtualStoreQueue…` §3.2 #1a — "TWO triggers, ADR §20 M3", trigger (b) = the RETIRE edge |
| 10 | §20 M3 | VSQ §3.6 #4 | **APPLIED** | same file, §3.2 #1a(b) explicitly names §3.6 #4 |
| 11 | §20 M3 | PSQ §3.5 | **APPLIED** | `…PSQ…` §3.5 carries 2 placeholder references |
| 12 | §20 M4 | Block §3.5(a) | **APPLIED** | Block §3.5 `vecMode` ×5 |
| 13 | §20 M4 | LoadUnit §1.1 | **APPLIED** | `…LoadUnit…:24` — port signature carries `vecMode, eew, nf, vl, vstart, nsLsElem` |
| 14 | §20 M4 | StoreUnit §1.1 | **APPLIED** | `…StoreUnit…:121` — "plus the uop SHAPE fields the same port carries … ADR §20 M4" |
| 15 | §20 M4 | VectorLSQ §1.1 | **APPLIED** | `…VectorLSQ…` §1.1 `vecMode` ×2 |
| 16 | §20 M5 | StoreUnit §3.1 #3 | **APPLIED** | `…StoreUnit…:116` |
| 17 | §20 M5 | StoreUnit §3.6 #2 | **APPLIED** | `…StoreUnit…:172` |
| 18 | §20 M5 | Block §2.1 `g-frag1` row / §2.3 | **APPLIED** | `…Block…:132,137,139` |
| 19 | §20 M6 | PSQ §1.1/§3.1/§3.2 | **APPLIED** | `…PSQ…:132,134,136,138` |
| 20 | §20 M6 | StoreUnit §3.1a/§3.2 | **APPLIED** | `…StoreUnit…:67,114,183` |
| 21 | §20 M6 | **Block §2.3** | **MISSING — wrong section named** | Block §2.3 is *Ports*; `awk '/^### 2.3/,/^### 2.4/' \| grep -c write_addr` = **0**. Real homes are Block §0/§2.6/§8 (`…Block…:725`) |
| 22 | §20 W4a/W4b | parent §1.2b rows | **APPLIED** | `…LSQParentCL…:79` (`W4a` DTLB only), `:80` (`W4b` both RAW fires) |
| 23 | §20 W4a/W4b | StoreUnit §1.2/§3.2 #1b | **APPLIED** | `…StoreUnit…:281,283` |
| 24 | §20 W4a/W4b | PSQ §1.3/§3.6/§3.9 | **APPLIED** | `…PSQ…:243,321,338,352` |
| 25 | §20 W4a/W4b | VSQ §8 | **APPLIED** | `…VirtualStoreQueue…:277,309` |
| 26 | §20 ORBSize | Block §2.2/§2.4/§2.6 | **APPLIED** | `…Block…:172,225,233,236,237` |
| 27 | §20 ORBSize | **Block §2.3** | **MISSING — wrong section named** | Block §2.3 is *Ports*; `grep -c ORBSize` in §2.3 = **0** |
| 28 | §20 ORBSize | **"ADR §2.3 (this section)"** | **MISSING — the section does not exist** | the ADR has `### 2.` and `### 2a.` and no `### 2.3` (`grep '^### '`, `0043:21-217`); and "(this section)" = §20, contradicting "ADR §2.3" |
| 29 | §20 `nuke_out` | RAW §1.1/§3.4/§6 | **APPLIED** | `…LoadQueueRAW…:56,118,156` |
| 30 | §20 `nuke_out` | StoreSetCL §3.2 #0 | **APPLIED** | `…StoreSetCL…:96` |
| 31 | §20 `nuke_out` | parent W7 | **APPLIED** | `…LSQParentCL…:62` |

**Tally: 27 APPLIED, 3 named-home-MISSING (all mis-citations, all S3), 1 dangling-section (S3).**

### The unlisted dependents — the part that matters

These are files the ruling *changes* and that the ruling's `Homes:` (or, for the 83
homeless bullets, the ruling's free text) does **not** name. Each is a place where the
delivered text and the ruling disagree.

**U1 — §20 M5 → the PSQ and the parent's `W4a` (sibling's M5→PSQ confirmed, plus one more).**
M5's Homes = StoreUnit §3.1 #3/§3.6 #2 + Block §2.1/§2.3. The store-side `translate_req`
tag is also declared in two other places, and both still assert the *pre-M5* rule:

- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:237` — "(tag = ADR 0022 `is_sq=1`/**`is_frag1=0`
  — the store side never sets `is_frag1`, ADR §15 R4**; vaddr, tid, cmd ∈ {st, atom_w})"
- `LSQv2_LSQParentCL_SubBlock_Spec.md:79` (`W4a`) — "Payload: the PSQ §1.3 re-issue output —
  `(tag = ADR 0022 \`is_sq=1\` + \`is_frag1=0\`, vaddr, tid, …)`"

M5 says the opposite as a general property of the store side: "**the store side USES the
bit it kept: on a store `translate_req` it is the cross-line LINE INDEX**"
(`…Block…:139`); `…StoreUnit…:66` gives the same. Neither PSQ site carries an M5 rider.
**Consequence:** an implementer taking PSQ §1.3's tag declaration as the normative
`ReqTagW` form for store requests wires `is_frag1 = 0` on a cross-line pair; the two
responses then share `idx` = the one VSQ id and `translate_result` carries no `vaddr` echo,
so the high-line PA cannot be attributed — the very defect M5 exists to close.
**Verdict: CONTRADICTED (narrow scope), S2** — S1 if PSQ §1.3 is read as the tag's home.

**U2 — §20 M6 → `LQSupport` and `RAW` (sibling's M6→LQSupport/RAW confirmed independently).**
M6's Homes = PSQ §1.1/§3.1/§3.2, StoreUnit §3.1a/§3.2, Block §2.3. The struck premise —
M6 says the PSQ "read a flag-closure as a mechanism ruling … that inference is **struck**"
(`0043:226`) — is still live and still **derives two hardware widths**:

- `LSQv2_LQSupport_SubBlock_Spec.md:34` — "PSQ = **`MaxFlowNum`-derived** (STA-time cflow
  allocation: **one `write_addr` call carries one uop's whole cflow set**, `psLsElem ≤
  MaxFlowNum` … **not** `storeAddrPorts`-derived…)"
- `…LQSupport…:151` — "`test_psq_orb_freelist.py` … STA-time **whole-uop multi-alloc up to
  `MaxFlowNum`** in one `write_addr` call … **not** `storeAddrPorts`"
- `…LoadQueueRAW…:44` — payload bound "`≤ MaxFlowNum + storeAddrPorts` slots per call, one
  slot per cflow — the merged worst case: a maximal vector store uop's whole [set]"
- `…LoadQueueRAW…:83` — "`p0Slots = MaxFlowNum + storeAddrPorts`" derived from the same

**Consequence:** the FreeList's PSQ `alloc_width` and RAW's `p0[]` depth are justified by a
premise §20 M6 struck; under M6 (+ §16 `g-1`'s 1 cflow/cycle/pipeline) no single call
carries a uop's whole set, so the widths are over-provisioned and the *stated reason* is
false — a later "optimisation" of either width against the stated reason breaks the
contract. **Verdict: OVERCLAIM (width derived from a struck premise), S2.**

**U3 — §20 M1 → VSQ / RAW / LRQ.** M1's Homes = Block §0 + PSQ §3.1a/§3.4/§3.8 + parent
§3.4. `grep -c sta_done` over the three *consumer* files:

```
LSQv2_VirtualStoreQueue_SubBlock_Spec.md: 0
LSQv2_LoadQueueRAW_SubBlock_Spec.md:      0
LSQv2_LoadQueueReplay_SubBlock_Spec.md:   0
```

The VSQ's §3.2 #1b walk and RAW's registration/release read the *published* frontiers, which
the parent/PSQ already conjoin `sta_done` into, so this is probably sound — **but the ADR
names neither file, so neither gate checks the seam, and no homes-list lets a reviewer
decide.** **Verdict: PARTIAL / unverifiable from the checklist alone, S3.**

**U4 — M6 and ORBSize each name `Block §2.3`, which is *Ports* and carries neither ruling.**
An implementer following the checklist lands on a section that does not contain the rule
(see rows 21, 27). **S3**, but it is precisely the failure mode the ruling claims to
prevent.

**U5 — the 83 homeless bullets.** Two illustrations of what the absence costs, beyond U1/U2:

- §17's sizing bullet (`0043:190`) states `VecUopEntries = uopNum_max (8 …)` as a live
  value; §20 (`0043:234`) says it is "a **category error** and is **SUPERSEDED** … is
  DELETED". **No `Homes:`, and §17 carries no forward marker** (see R-7 below).
- §14 G-3 (`0043:147`) states `retire_ready` as "the oldest VSQ entry not yet
  all-PSQ-resident ∧ check-complete"; §14's own G-3 AMENDMENT (`0043:159`) says "**That is
  wrong and wedges the walk.**" **No `Homes:`, and G-3's bullet carries no forward marker**
  (R-1 below).

### What the ruling should say to be actionable

Every bullet in §12–§20 needs either (a) a `Homes:` clause naming **producer and consumer**
sites — the brief's known failure mode is the referencing site, usually the producer — or
(b) an explicit "ADR-internal; no spec consequence" tag, so the gate can skip it
deliberately rather than silently. Today neither exists for 83 of 92.

---

## 0b. Part 2 (a) — supersession-integrity audit

Question: does every `SUPERSEDED by` / `AMENDED by` / `[CORRECTED at §20 …]` / `~~struck~~`
marker leave the reader landing on the **right** rule — and is any rule amended twice
incompatibly?

I enumerated all markers first: **3 × `SUPERSEDED by §15 R4`** (`0043:69,112,157`), **1 ×
`SUPERSEDED` on `VecUopEntries`** (`0043:234`, a §20-internal forward claim), **6 × `AMENDED`**
(`0043:79,133,145,154,156,168`), **3 × `CORRECTED`** (`0043:176,209,215`), **2 × `~~struck~~`**
(the two UnalignQueue sentences), **3 × `(Supersedes …)`** (`0043:93,112,168,226`).

**Markers that land the reader on the right rule (11):**

| Marker at | Points to | Lands correctly? |
|---|---|---|
| `0043:69` §7 | §15 R4 | ✓ — tombstone present, replacement text (`two ordinary cflows`) is in §15 R4 |
| `0043:112` §11 | §15 R4 | ✓ |
| `0043:157` §14 G-13 | §15 R4 | ✓ — and the ADR self-audits this at `0043:229`, correctly |
| `0043:79` §8 R1 | §13 R5 (`[AMENDED by §13 R5 …]`) | ✓ |
| `0043:134` §13 row-6b | §14 G-6 (`[Reworded by §14 G-6 …]`) | ✓ |
| `0043:145` §14 G-1 | inline `[AMENDED … MC-13]` | ✓ — the amendment carries both the diagnosis and the recommended resolution |
| `0043:156` §14 G-12 | inline `[AMENDED … MC-12]` | ✓ |
| `0043:168` §15 R1 | backward `(Supersedes G-10's …)` **+** forward `[AMENDED by §20 M2]` | ✓ — the only bidirectionally-marked chain in the ADR |
| `0043:209` §19 heading | `[CORRECTED at §20 …]` | ✓ |
| `0043:215` §19 closing | `[CORRECTED at §20 …]` | ✓ |
| `0043:176` §16 count | `[CORRECTED … 36+15+3 = 54]` | ✓ |

**Markers that do NOT (5) — the reader following them in order lands on the wrong rule:**

1. **`0043:147` §14 G-3 — no forward marker.** The bullet states `retire_ready` as "the
   oldest VSQ entry not yet all-PSQ-resident ∧ check-complete". The G-3 AMENDMENT at
   `0043:159` says "**That is wrong and wedges the walk**" and adds the settled escape.
   → **R-1, S2.** The correct rule exists; the marker to it does not.
2. **`0043:154` §14 G-10 — no forward marker.** States "the **VSQ computes** … `credit_return`
   … payload extends to `(tid, boundary_vsq_id, credit_return)`". §15 R1 (`0043:168`)
   supersedes it *and deletes that payload field*; §20 M2 (`0043:222`) supersedes R1 again.
   → **R-2, S2.** Reverse pointer exists, forward does not — a forward-reading order breaks.
3. **`0043:128` §12 R4 — no forward marker.** Asserts "⇒ **no aliasing**"; the R4 AMENDMENT
   (`0043:162`) says "**That inference is invalid on its stated**" and that the bound is an
   ASSERT with a residual, not a theorem. → **R-3, S2.**
4. **`0043:190` §17 sizing — no forward marker.** States `VecUopEntries = uopNum_max (8 …)`
   as a live value; §20 (`0043:234`) calls it "a **category error** … **SUPERSEDED** … DELETED".
   → **R-6, S2.**
5. **`0043:127` §12 R3 — no forward marker** to the R3 AMENDMENT (`0043:164`) that supplies
   the missing `generation_alloc` return handle. Lesser consequence than 1–4 → **S3.**

**Amended twice, incompatibly?** **No.** The only three-stage chain is G-10 → §15 R1 → §20 M2,
and the two later stages are mutually consistent (M2 adds a key, R1 sets the owner; §15 R1's
own text even carries M2's rider forward). §14 G-1's inline amendment and §16 F1-B's
`once per (cflow, epoch)` are likewise consistent (`0043:145,160`). **The defect class is
*missing backward/forward markers*, not contradictory amendments.**

**Net: 11 of 16 marked chains are complete; 5 are not, and all 5 are S2/S3 — no S1, and no
incompatible double amendment.**

---

## 1. Verdict tally

| Verdict | Count |
|---|---|
| **APPLIED** | 79 |
| **PARTIAL** | 9 |
| **MISSING** | 7 |
| **CONTRADICTED** | 2 |
| **OVERCLAIM** | 9 |
| **N/A** (pure ADR-internal history / ruled deferral / self-declared "no action") | 8 |
| **Total requirement lines checked** | **114** |

Breakdown: Part 1 (plan-sets) = 59 lines (§0b's 16 supersession chains are counted inside
Part 2); Part 2 (ADR self-consistency) = 55 lines.
Severity split: **S1 = 0**, **S2 = 8**, **S3 = 14**.

Of the 7 MISSING: **3 are named-home mis-citations inside the nine `Homes:` clauses**
(rows 21, 27, 28 of §0), **2 are plan-set §4 validation obligations the delivered design
contradicts**, **1 is §1.4's E5 row**, **1 is refinement SG-9**.

---

## 2. S1 findings

**None.** Every defect found is either a citation/authority defect (S3) or a cross-file
disagreement whose two sides can be reconciled by reading both (S2). The nearest candidate
is R-4 (U1) — `PSQ:237` vs `Block:139` on `is_frag1` — rated **S2** because StoreUnit
§1.2/§3.1 state M5 unambiguously at the STA site; it becomes S1 only if PSQ §1.3's tag
parenthetical is taken as the normative store-side `ReqTagW` form.

---

## 3. S2 findings

### R-1 §14 G-3 carries no forward marker to its own retraction — OVERCLAIM, S2
- **Requirement (ADR §14 G-3 AMENDMENT, `0043:159`):** `retire_ready` must be "the oldest
  VSQ entry that is **live (not yet retired/deallocated)** and not yet (all cflows
  PSQ-resident ∧ check-complete)"; the amendment says the earlier form "**is wrong and
  wedges the walk**".
- **Home checked:** `0043:147` (§14 G-3's own bullet).
- **What the text says:** "**RULED:** … a **fourth VSQ-id prefix pointer
  `retire_ready_frontier`** … (the oldest VSQ entry not yet all-PSQ-resident ∧ check-complete)"
  — no `AMENDED`, no `SUPERSEDED`, no `§20`/`§14 amend` token (`grep -o` returns empty).
- **Consequence:** a reader who walks §14 and stops at G-3 installs the settled-escape-free
  rule the ADR itself says wedges the ROB-head walk after the first drain.
- **Suggested fix:** append "**[AMENDED by the G-3 AMENDMENT below / F1-A: add the settled
  escape]**" to `0043:147`.

### R-2 §14 G-10 carries no forward marker to §15 R1 (which supersedes it) — OVERCLAIM, S2
- **Requirement (ADR §15 R1, `0043:168`):** "**(Supersedes G-10's "the VSQ sums … and
  carries `credit_return`")**" — the PSQ computes the return; `redirect_clean`'s payload
  "stays `(tid, boundary_vsq_id)` (no `credit_return` field)"; further **AMENDED by §20 M2**.
- **Home checked:** `0043:154` (§14 G-10's own bullet).
- **What the text says:** "**RULED:** the **VSQ computes** the credit return … `redirect_clean`'s payload extends to `(tid, boundary_vsq_id, credit_return)`; the PSQ does `free_credits += credit_return`."
  The only rider is the arithmetic `AMENDED (2026-10-06 …)`; **no pointer to §15 R1 or §20 M2**.
- **Consequence:** the reverse pointer exists (`0043:168` names G-10 three times) but the
  forward one does not; a reader following markers *in order* lands on the owner rule that
  §15 explicitly overrides, and on a `credit_return` payload field §15 explicitly deletes.
- **Suggested fix:** add "**[SUPERSEDED by §15 R1 → §20 M2]**" to `0043:154`.

### R-3 §12 R4 still asserts the no-aliasing inference its own amendment invalidates — OVERCLAIM, S2
- **Requirement (ADR §14 "R4 AMENDMENT", `0043:162`):** "The specs derive no-aliasing from
  the free rule … **That inference is invalid on its stated**"; the no-alias property rests
  on the **ring-distance bound**, and the `< VSQSize/2` assertion "remains an ASSERT with a
  named residual, not a theorem".
- **Home checked:** `0043:128` (§12 R4's own bullet).
- **What the text says:** "An entry holds its **slot and its VSQ-id age key** from enqueue
  to fully-drained ⇒ no reuse while any in-flight load's `sq_snap` could reference it ⇒ **no aliasing**."
  — no `AMENDED` marker.
- **Consequence:** following the markers in order lands on a derivation the ADR later calls
  invalid; the correction lives 34 lines later in a differently-titled bullet.
- **Suggested fix:** mark `0043:128` "**[AMENDED by the R4 AMENDMENT (§14) — the free rule
  is necessary, not sufficient]**".

### R-4 §20 M5 is contradicted at the PSQ's own `translate_req` declaration and at `W4a` — CONTRADICTED, S2
(Full detail at **U1** above.)
- **Homes checked:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:237`;
  `LSQv2_LSQParentCL_SubBlock_Spec.md:79`.
- **What the text says:** "`is_sq=1`/`is_frag1=0` — **the store side never sets `is_frag1`**, ADR §15 R4".
- **Consequence:** two cross-line store translates become indistinguishable if that
  parenthetical is taken as the tag rule.
- **Suggested fix:** add an M5 rider at both sites — "`is_frag1` = the cflow's line index
  when this entry is the high side of a cross-line pair (ADR §20 M5)".

### R-5 §20 M6's struck single-call premise still derives two hardware widths — OVERCLAIM, S2
(Full detail at **U2** above.)
- **Homes checked:** `LSQv2_LQSupport_SubBlock_Spec.md:34,151`;
  `LSQv2_LoadQueueRAW_SubBlock_Spec.md:44,83`.
- **What the text says:** "one `write_addr` call carries **one uop's whole cflow set** …
  **not** `storeAddrPorts`-derived" — the exact inference §20 M6 struck.
- **Consequence:** the PSQ FreeList `alloc_width` and RAW's `p0[]` depth rest on a premise
  the ADR says was wrongly inferred; a later width change "to match the stated reason"
  breaks M6.
- **Suggested fix:** add M6 to LQSupport §1.1/§6 and RAW §1.1/§3.3, and re-derive or
  re-justify both widths.

### R-6 §17's `VecUopEntries = uopNum_max` has no forward marker to §20's deletion — OVERCLAIM, S2
- **Requirement (ADR §20, `0043:234`):** "The §17 sizing `VecUopEntries = uopNum_max` is a
  **category error** and is **SUPERSEDED** … `VecUopEntries` is DELETED."
- **Home checked:** `0043:190` (§17's sizing bullet).
- **What the text says:** "`VecUopEntries = uopNum_max` (8 — one record per in-flight
  vector uop)" — stated as a live value, no marker.
- **Consequence:** §17 is the sizing authority a config reader goes to; it hands them a
  parameter Block §2.4 says does not exist (`…Block…:225` — "`VecUopEntries` is DELETED").
- **Suggested fix:** strike the term at `0043:190` with "**[SUPERSEDED by §20]**".
- *(The delivered specs are correct: `…Block…:225` carries the deletion. This is an
  ADR-internal marker defect only.)*

### R-7 plan-set-1 §5 still lists the *superseded* vector-allocation decision as an ADR to be written — OVERCLAIM, S2
- **Requirement (ADR §2/§6a, `0043:33,61-62`):** one VSQ/VLQ entry **per uop** + `nsLsElem`
  credit reservation; PSQ entries from a free list at STA; squash is uop-granular — **no ranges**.
- **Home checked:** `plans/2026-10-02-plan-set-lsq-v2.md:583-585` (§5 "New ADRs required").
- **What the text says:** "**Vector LSQ allocation: one LSQ entry per flow** (`numLsElem =
  flowNum`) … and **range-cancel semantics on redirect**" — listed as an ADR *to write*, with
  no supersession marker anywhere in the file (§5 has 0 occurrences of "0043").
- **Consequence:** someone drafting that ADR, or auditing §5 for coverage, writes/ratifies the
  exact decision ADR 0043 reversed — and the plan-set sits **first** in the declared authority
  order (`…spec-set.md:31`).
- **Suggested fix:** add "**[SUPERSEDED by ADR 0043 §2/§6a]**" to `:583` (the pattern already
  exists at `:50`).

### R-8 plan-set-1 §3 Batch-1 step (d) `LRQ == VLQ` is superseded by a *non-vector* ruling the declared scope does not cover — OVERCLAIM, S2
- **Requirement (ADR §6a, `0043:62`):** "**LRQSize is an independent Block §2 throughput
  parameter (I12's LRQ==VLQ tie superseded).**"
- **Home checked:** `plans/2026-10-02-plan-set-lsq-v2.md:501` ("(d) LRQ == VLQ capacity
  invariant (LRQ = 120, follows from V13)") and `:311` (the §0.7 capacity table row).
- **What the text says:** stated flat as a RESOLVED invariant, 0 markers — and the only
  cross-document qualifier that would catch it says "**ADR 0043 supersedes the plan-set's
  *vector sections***" (`LSQv2_Block_Spec.md:257` and `§3.7:405`), which does **not** describe
  a load-side sizing tie.
- **Consequence:** the delivered spec is right (`…Block…:249` — "~~`LRQSize == VLQSize`
  (I12)~~ — **SUPERSEDED** (ADR 0043 §6a)"), but a reader following the authority order and
  the "vector sections" scope keeps the tie.
- **Suggested fix:** mark `:311`/`:501`, and widen Block `§3.7`'s qualifier.

### R-9 plan-set-1 §4's validation plan contains two obligations the delivered design contradicts — CONTRADICTED / MISSING, S2
- **Requirement (ADR §2, `0043:33`):** "**Masked-off/skipped flows allocate nothing** … a
  masked-off flow takes **no PSQ entry**"; ADR §6a: VLQ is per-uop, **no ranges**.
- **Home checked:** `plans/2026-10-02-plan-set-lsq-v2.md:550-553` (§4 vector tests).
- **What the text says:** "**mask tests** (masked-off flows **occupy entries** but issue no
  access)" and "**range-allocation tests** (a uop reserving `numLsElem` entries; redirect
  cancelling the whole range)".
- **Consequence:** both tests are undeclarable and would fail — no spec §6 lists them
  (`…Block…:556` gives the replacements: "per-uop allocation + credit reservation, uop-granular
  cancel"), and the contradicting live text is at `…MergeBuffer…:198`, `…PSQ…:190`,
  `…LoadQueueRAR…:152`. **Batch-1 cannot execute §4 as written.**
- **Suggested fix:** re-cut §4's two bullets against ADR §2/§6a, or mark them struck.

### R-10 §1.4's own precondition — "Approved extensions (**each needs an ADR**)" — unmet for E1/E2/E3, and E5 not tabulated — MISSING, S2
- **Requirement (plan-set-1 §1.4, `:394`):** "**Approved extensions (each needs an ADR)**"
  above the E1–E4 table.
- **Home checked:** `docs/superpowers/o3_execute/adr/` — 0001–0043 with **no** ADR for the
  snoop/release protocol (E1), the `DTLBToLSQResp` memoryType field (E2), or memoryType on the
  probe/PA access (E3). E4 is covered by ADR 0043 §1/§6a/§8; E5 by §14 G-2.
- **What the text says:** each of the four tabulated rows asserts an ADR requirement; **three
  have none**, and the fifth extension (E5, `0043:146`) exists only in the preamble rider at
  `:50`, not in the table at `:396-401`.
- **Consequence:** an implementer building against §1.4's table under-builds the interface
  (no E5 `VLENB` beat + bank map) and cannot verify three of four tabulated extensions against
  any ruling record.
- **Suggested fix:** add an E5 row; annotate E1–E3 with the record that actually carries them
  (or restate "each needs an ADR" as a historical plan-time note).

---

## 4. S3 findings (one line each)

1. **`0043:228` — `§20` cites "ADR §2.3" for the ORB sentence, but the ADR has no §2.3**
   (its subsections are `### 2.` and `### 2a.`, `0043:29,37`), and quotes a sentence
   ("for the dispatch→STA window only (constant, independent of `PSQSize`)") that now exists
   **nowhere** — ADR §2's own sentence at `0043:31` is already the reconciled form.
2. **"ADR §2.3" propagated into 5 spec citations** — `LSQv2_Block_Spec.md:172,233,237,645,723`
   all say "ADR §2.3's …"; a reader lands on Block §2.3 (*Ports*, `:201`) or on nothing.
3. **`0043:228`'s own Homes line is self-contradictory** — "Homes: **ADR §2.3 (this section)**"
   while the bullet lives in §20.
4. **`0043:228`'s Homes names `Block §2.3` for `ORBSize`** — Block §2.3 is *Ports*; the
   `ORBSize` rows are §2.2/§2.6 (`…Block…:172,233,236`).
5. **`0043:226`'s Homes names `Block §2.3` for M6** — Block §2.3 has 0 `write_addr` hits;
   the real homes are Block §0/§2.6/§8 (`…Block…:725`).
6. **`0043:221`'s Homes names `PSQ §3.1a`** — PSQ has no `### 3.1a` heading.
7. **`0043:217`'s heading says §20 is "eight rulings + two authority reconciliations", but
   §20 carries 24 normative bullets** (`grep -c '^- \*\*§20'` = 24, of which 6 are M-labelled)
   — the count cannot be reconciled with the body.
8. **`0043:230` attributes the "55 flags (36/15/3)" phrase to "the Status line"; it was at
   §16** — the Status line (`0043:3`) says "all 36 open flags", and the corrected "54 …
   [the sentence said "55"]" is at `0043:176`.
9. **`docs/status.md:78` is stale**: it records "the plan-set Status line says COMPLETE but
   omits §15–§20"; the only plan-set whose Status line says COMPLETE is
   **`docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md:3`**, and that line
   **now enumerates "ADR 0043 §15–§20"** — the omission was repaired at `2e499f92a4`,
   *after* `0bd8fafca9` wrote `status.md:78`. The claim was true when written, is false at HEAD.
10. **`docs/superpowers/plans/2026-10-02-plan-set-lsq-v2-spec-set.md:8-14` Status is stale
    the other way** — "**PLANNED (S3)** … **Authoring not started (Q9 = HOLD)**" while all
    15 specs are authored (`…2026-10-02-plan-set-lsq-v2.md:657`, R10: "All 15 LSQv2 specs
    authored").
11. **`0043:9` says "Queued next: Pass-1 → Pass-2 → Pass-3 → Pass-4"** while
    `docs/status.md:39-40` and the refinement plan-set both record all five passes committed
    (`fc69d93e7c`, `4df5fa3018`, `f745c2b718`, `e8cf02c66b` — all verified to exist).
12. **plan-set-1 §5 promises three ADRs that were never written** — "Merge buffer" (`:586`),
    "memoryType … (E2/E3)" (`:587-588`), "RAR + snoop/release (E1)" (`:589-590`); all three
    have solid spec homes (MergeBuffer spec, Block §5, RAR spec + TB §1) but no ADR record,
    so §1.4's "each needs an ADR" and §5's "New ADRs required" are both unmet.
13. **plan-set-1 §5 flagged gap (v) — "XS's `maxFlowNum = 16` is hardcoded while
    `NumLsElem.width` is VLEN-derived — do not copy that inconsistency" — has no spec home**:
    `LSQv2_Block_Spec.md:152` states `MaxFlowNum = VLEN/8` "Never hardcoded" but never records
    the *rationale* (the XS inconsistency), which is what the gap asked to preserve.
14. **refinement Gate-3 `SG-9` ("probe-skip predicate vs XS `mmio`, test-visible")** — 0 hits
    in the ADR and 0 in all 15 specs; only partially reached by `…Block…:450` (`isMMIO =
    bit1`) and `…LoadUnit…:267` (`test_probe_skip.py` asserting `¬isCacheable`). No ADR
    supersession, no spec home. *(Its sibling `SG-10` is self-declared "no action" — N/A.)*

---

## 5. Full requirement checklist

### Part 1 — plan-set fidelity (42 lines)

| # | Requirement | Verdict | Evidence |
|---|---|---|---|
| P1.1 | Spec-set §1 master inventory: 15 declared paths exist with declared names | **APPLIED** | 15/15 files present; kinds = 1 Block + 1 Injection + 13 SubBlock, matching `…spec-set.md:39-53` |
| P1.2 | Declared *roles* match the delivered files | **APPLIED** | e.g. #4 LQSupport = FreeList+PAddr CAM+Mask CAM ↔ `LSQv2_LQSupport…:22,72,85` |
| P1.3 | No planned-but-not-delivered spec | **APPLIED** | none missing |
| P1.4 | No delivered-but-not-planned spec | **APPLIED** | none extra (`LoadQueueUncache` explicitly excluded, `…spec-set.md:55`) |
| P1.5 | §3 numbering: each of #1–#15 appears exactly once across W0–W4 | **APPLIED** | W0 {1,2} W1 {3,4} W2 {5,6,7,8,10,11} W3 {9,12,15} W4 {13,14} |
| P1.6 | §2 skeleton: every `_SubBlock`/`_Injection` has §0–§8 headings | **APPLIED** | all 14 non-Block files carry the 9 headings (form checked by another agent) |
| P1.7 | §2 "§6 must name concrete test files" | **APPLIED** | 7–24 `test_*.py` per file; Block uses §7 instead (its different mapping) — 7 files |
| P1.8 | **I1** (one entry/flow, atomic range, whole-range cancel) carried by every spec | **N/A — superseded** | I1 itself is superseded by ADR §2/§6a; specs correctly do *not* carry it (`…Block…:19` carries `[SUPERSEDED by ADR 0043 §2/§6a]`) |
| P1.9 | **I1 has no supersession marker in spec-set §5** | **MISSING**, S3 | `…spec-set.md:404` states I1 flat, with no ADR-0043 rider |
| P1.10 | I2 (constants → Block §2, never hardcode `maxFlowNum=16`) | **APPLIED** | `…Block…:152` "Never hardcoded"; `MaxFlowNum` in 13/15 files |
| P1.11 | I3 (memoryType in Block §5 + slices) | **APPLIED** | `…Block…:436` `## 5. memoryType`; slices in LoadUnit/StoreUnit/PSQ |
| P1.12 | I4 (`post-commit`, `squash ∩ canWB = ∅`) | **APPLIED** | `…Block…:743`; canWB in Block/Parent/PSQ/VSQ (the four owners) |
| P1.13 | I5 (≤1 call/interface/cycle) | **PARTIAL**, S3 | present in 14/15 — absent from `LSQv2_TestbenchInjection_Spec.md` |
| P1.14 | I6 (det=1, no `id()`) | **APPLIED** | 15/15 |
| P1.15 | I7 (every §7 names a v1 section) | **APPLIED** | 15/15 have §7 with v1-delta tables |
| P1.16 | I8 (every §6 names real test files) | **APPLIED** | 14/14 sub-block+injection; Block satisfies the intent at §7 |
| P1.17 | I9 (mask+tail+`vstart`+first-fault in) | **APPLIED** | `…Block…:72`; `vstart` in 9 files |
| P1.18 | I10 (no Sbuffer) | **APPLIED** | 5 files, incl. `…Block…:73` with an executable *Check* |
| P1.19 | **I11 verbatim line in every memory-touching spec's §5** | **MISSING**, S3 | the exact phrase "No Uncache buffer in v2" appears in **0** files; substantive I11 present in Block/LoadUnit/LRQ/Parent/TB (`…Block…:74`), **absent from PSQ §5, StoreUnit §5, RAR §5, RAW §5** |
| P1.20 | §1.4 lists the frozen-port list | **APPLIED** | `…2026-10-02-plan-set-lsq-v2.md:384-392` |
| P1.21 | **§1.4's approved-extension table records FIVE extensions (E5)** | **OVERCLAIM**, S2 | the table at `:396-401` still has only **E1–E4**; E5 exists **only** in the blockquote rider at `:50` ("…the freeze is lifted to E1–E5"), never in the table an implementer builds against |
| P1.22 | ADR §14 G-2's "5th frozen-port extension" label consistent with the plan-set | **PARTIAL**, S2 | ADR `:146` says "5th"; plan-set's *table* enumerates 4 — the count is only reconcilable by reading the rider, not the table |
| P1.23 | §1.4's `barrier` widening (ADR §17 `g-18`) recorded | **MISSING**, S3 | `g-18` appears nowhere in plan-set-1 (grep = 0); `execute_store_addr` is frozen at `:386` with no barrier extension row |
| P1.24 | §1.4's `is_frag1` bit retention (ADR §17 `g-frag1` / §20 M5) recorded | **MISSING**, S3 | grep = 0 in plan-set-1 |
| P1.25 | "Nothing else may move" (`:50`) vs later ADR approvals | **PARTIAL**, S2 | E5 is covered by the rider; `g-18`/`g-frag1`/M4's port widening are **not** — M4 widens `execute_vec_load`/`execute_store_addr` with 6 shape fields, an interface change the contract document does not list |
| P1.26 | §1.3 bring-up steps executable against delivered design | **PARTIAL**, S3 | step 5 "VSQ/PSQ multi-slot … vector multi-entry" rests on `reqNum`, struck at `…Block…:673` |
| P1.27 | §3 Batch 1 step (a) ("one LSQ entry per flow … reserves ranges atomically … cancels whole ranges") | **OVERCLAIM**, S2 | contradicts `…Block…:19`'s SUPERSEDED rider and `…Block…:673`; no marker in plan-set-1 |
| P1.28 | §3 Batch S ("multi-slot … vector `reqNum`") | **OVERCLAIM**, S2 | same — `reqNum` struck at `…Block…:673` |
| P1.29 | §3 Batch VEC ("range allocation → flow addressing → …") | **OVERCLAIM**, S2 | range allocation superseded by ADR §6a |
| P1.30 | §3 Batch VEC-D (decode/rename stub, coordinated) | **APPLIED** | `…TestbenchInjection…:65` emits the split; explicitly external |
| P1.31 | §3 Batch MEM (memoryType) | **APPLIED** | Block §5 + LoadUnit/StoreUnit/PSQ slices |
| P1.32 | §4 "range-allocation tests (a uop reserving `numLsElem` entries; redirect cancelling the whole range)" | **MISSING / impossible**, S2 | no spec declares such a test; the delivered obligation is "per-uop allocation + credit reservation, uop-granular cancel" (`…Block…:556`) |
| P1.33 | §4 "mask tests (**masked-off flows occupy entries** but issue no access)" | **CONTRADICTED**, S2 | ADR §2 (`0043:33`): "a masked-off flow **takes no PSQ entry**"; `…MergeBuffer…:198`, `…PSQ…:190`, `…LoadQueueRAR…:152` all state "allocate nothing" — the validation plan asserts the superseded design and its test would fail |
| P1.34 | §4 parity / vector-per-mode / memoryType / RAR-injector obligations | **APPLIED** | mirrored at `…Block…:556`, `…LoadQueueRAR…:146-157` |
| P1.35 | §4 cutover gate (no v1 fallback) | **APPLIED** | `…Block…` §7/§8 |
| P1.36 | Refinement §5 Gate-1 rows | **APPLIED** | D-1=`D-1=B` (`…Block…:268`), G-1…G-6 → ADR §10, HD-1…HD-4 → §11, Q-5/E4a → §1 + Block §3.5(a), B-4 → §11 |
| P1.37 | Refinement §5 Gate-2 rows | **APPLIED** | D-6 tiered table (`…Block…:190-197`), B-11 floors (`…Block…:234,241`) |
| P1.38 | Refinement §5 Gate-3 rows C-6…C-12 | **APPLIED** | ADR §10 (`0043:96,103-105`) |
| P1.39 | Gate-3 **B-14** (strike "capped by `vl`-derived participation") | **APPLIED** | `…VectorLSQ…:99`, `…Block…:353` |
| P1.40 | Gate-3 **B-15** (drop `vl` from the TB stub formula) | **APPLIED** | `…TestbenchInjection…:66` = `(VLEN, EEW, vecMode, nf)` |
| P1.41 | Gate-3 **B-16** (`vecMode` fixed at decode) | **APPLIED** | `…VectorLSQ…:19`, `…Block…:335` |
| P1.42 | Refinement §5 Gate-5/6 completeness items with **no ADR supersession and no spec home** | **PARTIAL**, S3 | **SG-9** (probe-skip predicate vs XS `mmio`, test-visible): 0 hits in ADR and specs — substance only partially reached via `…Block…:450` `isMMIO = bit1` + `…LoadUnit…:267` `test_probe_skip.py`. **SG-10** is explicitly "no action" (N/A). **B-12**, **Gap-2**, **A-SG-8**, **SG-7** all have homes (`…Block…:233` per-uop bound; `…Block…:265,274` `squashed` dropped; ADR Consequences `0043:257` SG-7/SG-8) |

### Part 1 — remaining tasks

| # | Requirement | Verdict | Evidence |
|---|---|---|---|
| P1.43 | **Plan-set Status lines accurate *now*** | see below (3 lines) | — |
| P1.44 | plan-set-1 §6 risks all closed or owned | **PARTIAL**, S3 | 1b→`…Block…:223` §2.4 ✓; 2→TB §1 ✓; 3→Block §2.5 ✓; 6→Block §3.7(i) ✓; 7/9/10→Block §7/§8 ✓; 1/1c/4/5/8 still live but owned (1,1c = external Batch VEC-D + MergeBuffer; 5 = I15 `…Block…:78`); **risk 4 ("per-flow allocation … atomic range reservation, range-cancel") is superseded by ADR §2/§6a with no marker in plan-set-1** |
| P1.45 | plan-set-1 per-flow / `reqNum` / `LRQ==VLQ` statements carry ADR-0043 supersession markers | **OVERCLAIM (0 of 29), S2** | plan-set-1 contains **exactly one** ADR-0043 mention in the whole file (`:50`, the E5 rider) and **29 lines** of live per-flow / whole-range / `reqNum` / `LRQ == VLQ` statements (`:21,24,77,188,192,195,210,211,216,218,258,296,311,312,322,436,468,494,495,496,501,512,518,583,585,626,627,652,653`) with **zero** markers. Confirms the prior review's finding of "zero ADR-0043 supersession markers on ~30 live per-flow statements". |
| P1.46 | Is that set misleading to a reader who opens it first? | **OVERCLAIM, S2 — yes** | the declared authority order puts it **first** and **omits the ADR entirely**: `…spec-set.md:31` "Authority order: **plan-set R9** > this spec-set > `LSQv2_Block_Spec.md §2/§3/§5` > individual sub-block spec"; `…refinement.md:6` same. Only `…Block…:257`/`§3.7` adds the ADR, and even there with the under-scoped qualifier "**ADR 0043 supersedes the plan-set's *vector sections***" — which does not cover the **non-vector** statements it also superseded (`LRQSize == VLQSize`, `0043:62`; `nsLsElem = 2` for *scalar* stores, `0043:171`). |
| P1.47 | Plan-set-1 §3/§4 still a coherent decomposition | **PARTIAL**, S3 | batches L/S/R/M/VEC/MEM/V all map to delivered specs; the residue is the superseded `reqNum`/range content of Batches S + VEC + §1.3 step 5 (P1.26–P1.29) |

**Status lines, verbatim:**

| File:line | Current text | Accurate now? |
|---|---|---|
| `plans/2026-10-02-plan-set-lsq-v2.md:4` | "Status: GRILL RESOLVED rounds 1–5 (2026-10-02) …" | **No** — the file's §7 history ends at R10 (2026-10-03) and the whole document predates ADR 0043; it still presents superseded decisions as RESOLVED (P1.45). No ADR-0043 revision row exists. |
| `plans/2026-10-02-plan-set-lsq-v2-spec-set.md:8` | "Status: **PLANNED (S3)** — 15 specs … **Authoring not started (Q9 = HOLD)**" | **No** — all 15 are authored (`2026-10-02-plan-set-lsq-v2.md:657`, R10). |
| `plans/2026-10-03-plan-set-lsq-v2-refinement.md:3` | "Status: **COMPLETE** … **Work since:** ADR 0043 **§15–§20** … delivered … `fc69d93e7c`→`e8cf02c66b`" | **Yes** — all four commit ids exist; this is the line `status.md:78` complained about, and it has since been fixed. |

### Part 2 — ADR self-consistency (49 lines)

| # | Requirement | Verdict | Evidence |
|---|---|---|---|
| A.1 | §7 UnalignQueue tombstone marker present | **APPLIED** | `0043:69` `[SUPERSEDED by §15 R4: the UnalignQueue is DELETED …]` |
| A.2 | §11 UnalignQueue tombstone marker present | **APPLIED** | `0043:112` `[SUPERSEDED by §15 R4 …]` |
| A.3 | §14 G-13 UnalignQueue tombstone marker present | **APPLIED** | `0043:157` `[SUPERSEDED by §15 R4 …]` |
| A.4 | §20's claim "all three gain the §15 R4 supersession marker" | **APPLIED** | all three verified above — the §20 self-audit (`0043:229`) is **true** |
| A.5 | §8's R1 carries an AMENDED pointer to §13 R5 | **APPLIED** | `0043:79` `[AMENDED by §13 R5 (2026-10-05) …]` |
| A.6 | §13's row-6b carries a pointer to §14 G-6 | **APPLIED** | `0043:134` `[Reworded by §14 G-6 …]` |
| A.7 | §15 R1 carries a reverse pointer to G-10 **and** a forward pointer to §20 M2 | **APPLIED** | `0043:168` "(Supersedes G-10's …)" + "**AMENDED by §20 M2**" |
| A.8 | §14 G-1 carries its own amendment inline | **APPLIED** | `0043:145` `[AMENDED 2026-10-06 … MC-13]` |
| A.9 | §14 G-12 carries its own amendment inline | **APPLIED** | `0043:156` `[AMENDED 2026-10-06 … MC-12]` |
| A.10 | §19's heading carries its §20 correction | **APPLIED** | `0043:209` `[**CORRECTED at §20: … the "EMPTY" claim was false in the spec text …**]` |
| A.11 | §19's closing sentence carries its §20 correction | **APPLIED** | `0043:215` `[CORRECTED at §20 / the Status line …]` |
| A.12 | §16's flag count carries its correction | **APPLIED** | `0043:176` "The **54** … **[CORRECTED 2026-10-07: the sentence said "55"; 36+15+3 = 54]**" |
| A.13 | **§14 G-3 carries a forward pointer to its retraction** | **MISSING**, S2 | **R-1** |
| A.14 | **§14 G-10 carries a forward pointer to §15 R1** | **MISSING**, S2 | **R-2** |
| A.15 | **§12 R4 carries a forward pointer to the R4 AMENDMENT** | **MISSING**, S2 | **R-3** |
| A.16 | **§12 R3 carries a forward pointer to the R3 AMENDMENT** | **MISSING**, S3 | `0043:127` has no marker; `0043:164` supplies `generation_alloc`'s return handle |
| A.17 | **§17 `VecUopEntries` carries a SUPERSEDED marker** | **MISSING**, S2 | **R-6** |
| A.18 | No rule amended twice incompatibly | **APPLIED** | the three-stage G-10→R1→M2 chain is stated forward-complete at §15/§20; only the *backward* marker is missing (R-2) |
| A.19 | Status line l3: "**9 sections**" | **APPLIED** | §1–§11 · §12 · §13 · §14 · §15 · §16–§17 · §18 · §19 · §20 = 9 |
| A.20 | Status l7 c.1: "**§1–§13, §16–§20 are applied**" | **OVERCLAIM**, S2 | two §20 mechanisms are not: M5 contradicted at `…PSQ…:237`/`…LSQParentCL…:79` (R-4); M6's struck premise still derives widths at `…LQSupport…:34,151`, `…LoadQueueRAW…:44,83` (R-5) |
| A.21 | Status l7 c.2: "**§14 and §15 are applied in the normative bodies but NOT in the sibling files' §8 registers**, leaving **~21 live 'still open' presentations across 7 files**" | **OVERCLAIM (stale)** | independent census: **0** live still-open presentations. `awk '/^## 8\./,0' \| grep` for flag-ids not matching closed/struck/superseded/resolved returns nothing in 14/15 files; the one hit (`…StoreSetCL…` "Flagged to the coordinator/register pass") lists 5 items all marked RESOLVED/CLOSED. Gate 1 in `status.md` is likewise recorded EMPTY. |
| A.22 | Status l7 c.3: "one complete and one **half-applied** (… its §3.6 still says **'1-credit'**)" | **UNDERCLAIM (stale)** | **fixed**: `…LSQParentCL…:109` (§3.1 #1) "2 PSQCredits … `nsLsElem = 2`"; `…LSQParentCL…:178` (§3.6 #1) "the **2-credit** reservation (`nsLsElem = 2`)". `grep '1-credit'` across the 15 = **0**. |
| A.23 | `0043:9` "Queued next: Pass-1 → Pass-4" | **OVERCLAIM (stale)** | all five passes committed; `status.md:39-40` |
| A.24 | §20 closing note's two gates are well-formed | **APPLIED** (N/A to specs) | `0043:253` — census keyed on semantic status; W-row seam matrix |
| A.25 | **§20's `Homes:` lists complete enough to serve as the checklist** | **PARTIAL** | **§0 above**: 9/92 bullets have homes; 3 of the 9 name a home that does not carry the ruling (rows 21, 27, 28); 4 unlisted dependents U1–U4 |
| A.26 | "55 flags (36+15+3)" correction landed | **APPLIED** | `0043:176` — "54 … 36+15+3 = 54" ✓ |
| A.27 | Status line l3 no longer says "55 flags" | **APPLIED** | l3 says "all 36 open flags" |
| A.28 | §20's attribution of the "55 flags" quote to "the Status line" | **OVERCLAIM**, S3 | it was §16's sentence (S3 #8) |
| A.29 | `G-n`/`g-n` disambiguation **stated** | **APPLIED** | `0043:230` "Standing rule: `G-n` = the §14 closure-review batch; `g-n` = the `[g-*]` grill" |
| A.30 | `G-n`/`g-n` disambiguation **applied consistently** | **APPLIED** | all `G-1`/`G-10`/`G-13` occurrences are §14's (`0043:3,95,141,145,154,157,168,240`); all `g-1`/`g-10`/`g-13` are the grill's (`0043:179,192,213`) — no crossover |
| A.31 | §15 R3 arithmetic `3+2+1+1 = 7` | **APPLIED** | `0043:170` |
| A.32 | §20 ORBSize tier arithmetic `80 ≥ 16`, `20 ≥ 16` | **APPLIED** | `0043:228`; `…Block…:172` gives 16/4 = `PSQSize/4` at PSQSize 64/16 ✓ |
| A.33 | §20 `elem_to_cflow` buffer arithmetic (16 idx × 4 b = 8 B of 16 B; 64 idx × 6 b = 48 B of 64 B) | **APPLIED** | `0043:238` |
| A.34 | §14 `ORBSize = PSQSize/4` vs §2's sentence | **APPLIED** | reconciled in-line: `0043:31` already reads "that window, **not the resulting size**, is what does not scale … the size itself is `ORBSize = PSQSize/4` (§17, reconciled at §20)" |
| A.35 | §20's `ORBSize` **rationale-vs-size** reconciliation reflected in the specs | **APPLIED** | `…Block…:172,233,236,237,645,723` all carry it |
| A.36 | §20's `ORBSize` **tier claim** correction reflected | **APPLIED** | `…Block…:233` "the ONLY liveness constraint … `PSQCredits ≥ MaxFlowNum`"; the "absorb one uop's over-reservation" reading struck |
| A.37 | §20's `ORBSize` **cross-reference** resolvable | **MISSING**, S3 | "ADR §2.3" does not exist (S3 #1/#2) |
| A.38 | §17's sizing bullet not left stating a deleted parameter | **MISSING**, S2 | **R-6** |
| A.39 | `Homes:` spot-check (≥15) | **APPLIED** | **31/31 checked** in §0 — 27 APPLIED, 3 named-home MISSING, 1 dangling |
| A.40 | Rulings with a `Homes:` clause whose list I can show is **incomplete** | **PARTIAL** | M5 (U1: PSQ §1.3/§3.9, parent W4a), M6 (U2: LQSupport §1.1/§6, RAW §1.1/§3.3), M1 (U3: VSQ/RAW/LRQ) |
| A.41 | Rulings with **no** `Homes:` clause and a demonstrable dependent | **PARTIAL** | §17 `VecUopEntries` (R-6), §14 G-3 (R-1), §14 G-10 (R-2), §12 R4 (R-3) |
| A.42 | §20 heading count vs body | **OVERCLAIM**, S3 | "eight rulings + two authority reconciliations" vs 24 bullets |
| A.43 | UnalignQueue: "the 15 specs are clean (`grep = 0`)" | **APPLIED** | confirmed — no `UnalignQueue`/`uq_pending` live in any of the 15 |
| A.44 | Refinement Status: "ADR 0043 is the binding authority (§1–§20)" | **APPLIED** | `…refinement.md:3` |
| A.45 | Refinement Status: five-pass commit range `fc69d93e7c`→`e8cf02c66b` | **APPLIED** | all four ids resolve |
| A.46 | Refinement Status: the §15–§20 delivery claim | **APPLIED** | matches `status.md:39-40` |
| A.47 | `status.md:78`'s "plan-set … COMPLETE but omits §15–§20" | **N/A (stale claim)** | S3 #9 — remediated at `2e499f92a4`, later than the claim's own commit `0bd8fafca9` |
| A.48 | Spec-set §0 authority order still valid | **OVERCLAIM**, S2 | `…spec-set.md:31` omits ADR 0043 and ranks plan-set R9 first |
| A.49 | Block's "ADR 0043 supersedes the plan-set's *vector sections*" scoping | **OVERCLAIM**, S2 | under-scoped: `LRQSize == VLQSize` (`0043:62`) and scalar `nsLsElem = 2` (`0043:171`) are **non-vector** supersessions |

---

### Part 1 (c) — plan-set items with **no ADR supersession AND no spec home**

These are the only true gaps of that class I could establish. Everything else in §3/§4/§5
and in the refinement Gate lists either has an ADR ruling, or a spec home, or both.

#### (c-i) plan-set-1 §5 "Spec / ADR Impact" (`2026-10-02-plan-set-lsq-v2.md:574-599`)

| §5 item | ADR supersession? | Spec home? | Verdict |
|---|---|---|---|
| **"New ADRs required: LSQ v2 from-scratch TDD rebuild; hard cutover"** | none — no such ADR exists (the `adr/` dir has 0001–0043 with no gaps on this subject) | **yes** — `LSQv2_Block_Spec.md` §8 retirement + `…plan-set…:333-352` §1 | **PARTIAL**, S3 — the §5 precondition "New ADRs required" was never met, but the decision has a spec home |
| **"Vector LSQ allocation: one LSQ entry per flow … range-cancel semantics"** | **superseded** by ADR 0043 §2/§6a (`0043:33,61-62`) — **and §5 carries no marker** | **yes, but as the *superseded* form** — `…Block…:19` carries `[SUPERSEDED by ADR 0043 §2/§6a]`, `…Block…:673` strikes it | **OVERCLAIM**, S2 — §5 still lists it as a *required new ADR* for a decision the ADR later reversed; a reader drafting that ADR would write the wrong rule |
| **"Merge buffer — what it is, ownership, sizing"** | not superseded; **no standalone ADR written** | **yes** — `LSQv2_MergeBuffer_SubBlock_Spec.md` + `…Block…` §2 | **PARTIAL**, S3 — home present, promised ADR absent |
| **"memoryType: … (E2/E3)"** | not superseded; **no ADR written** | **yes** — `…Block…:436` §5 + LoadUnit/StoreUnit/PSQ slices | **PARTIAL**, S3 — §1.4 (`:394`) says "**each needs an ADR**"; E2/E3 have none |
| **"RAR + snoop/release interface alignment (E1)"** | not superseded; **no ADR written** (ADR 0016 is the thing it *replaces*, `…plan-set…:595`) | **yes** — `LSQv2_LoadQueueRAR…` §1/§3 + `…TestbenchInjection…` §1 | **PARTIAL**, S3 — same "each needs an ADR" precondition unmet for **E1** |
| **"ADR 0035 addendum — `clear_lfst` gating"** | **APPLIED** — `adr/0035-lfst-reverse-0024-d5.md` exists | **yes** — `…StoreSetCL…:10,22,114,117` | **APPLIED** |
| §5 "Superseded/retired: 2026-08-27 SC-never-forwards; ADR 0016 blanket violation" | **APPLIED** — ADR 0043 §2 (`0043:33`) + §6a | `…PSQ…` V2-F1 row; `…Block…` §3.2 | **APPLIED** |
| §5 flagged gaps (i)–(v) | (i) clear_lfst → ADR 0035 ✓; (ii) G9 O3↔PL2 → deferred ✓; (iii) PMA surface → Block §2.5 ✓; (iv) `has_stores_to_wb` → Block §3.7(ii) ✓; (v) `maxFlowNum` hardcoded → **not carried**: `…Block…:152` states `MaxFlowNum = VLEN/8` but never records "do not copy XS's inconsistency" as a rationale (the plan-set's own words) | (v) partial | **PARTIAL**, S3 |

**Net for §5:** the one **real** gap is the **superseded-and-unmarked** vector-allocation ADR
line (S2); the rest are "promised ADR never written but spec home exists" (S3).

**Corollary for §1.4:** the table's header reads "**Approved extensions (each needs an ADR)**"
(`:394`). **E1, E2, E3 have no ADR.** E4 is covered by ADR 0043 §1/§6a/§8; E5 by §14 G-2 —
but E5 is not in the table at all (P1.21). So **three of the four tabulated extensions fail
the contract's own stated precondition**, and the fifth fails to be listed.

#### (c-ii) plan-set-1 §3 batches (`:486-537`) — no home

| Batch | ADR supersession | Spec home | Verdict |
|---|---|---|---|
| 0 baseline/harness | — | `…TestbenchInjection…` | **APPLIED** |
| 1 spec batch, step (a) "one LSQ entry per flow … reserves ranges atomically … cancels whole ranges" | superseded by §2/§6a; **no marker in plan-set-1** | `…Block…:19,673` (marked) | **OVERCLAIM**, S2 (P1.27) |
| 1, step (d) "**LRQ == VLQ capacity invariant (LRQ = 120)**" | **superseded by ADR §6a** (`0043:62` — "I12's LRQ==VLQ tie superseded"); **no marker** | `…Block…:249` — "~~`LRQSize == VLQSize` (I12)~~ — **SUPERSEDED** (ADR 0043 §6a)" | **OVERCLAIM**, S2 — and this one is **not a vector statement**, so Block's "supersedes the plan-set's *vector sections*" qualifier does not cover it (A.49) |
| 2 Batch L, 4 Batch R, 5 Batch M, 7 Batch MEM | none needed | VLQ/LRQ/LoadUnit; RAW+RAR; StoreSetCL; Block §5 | **APPLIED** |
| 3 Batch S, "multi-slot … vector `reqNum`" | struck at `…Block…:673`; no marker | `…VirtualStoreQueue…` free-list form | **OVERCLAIM**, S2 (P1.28) |
| 6 Batch VEC, "**range allocation** → flow addressing → merge buffer" | superseded; no marker | `…Block…:556` states the replacement obligation | **OVERCLAIM**, S2 (P1.29) |
| 6 VEC-D (decode/rename stub) | — | `…TestbenchInjection…:65` | **APPLIED** |
| 8 Batch V (validation → cutover) | — | `…Block…` §7/§8 | **APPLIED** |

**The one batch with no spec home at all:** none — every batch maps to a delivered spec or
to the explicitly-external VEC-D. The defect is entirely *stale content inside* batches 1/3/6,
not a missing batch.

#### (c-iii) plan-set-1 §4 Validation Plan (`:540-571`) — no home / contradicted

| §4 obligation | ADR supersession | Spec home | Verdict |
|---|---|---|---|
| "**range-allocation tests** (a uop reserving `numLsElem` entries; redirect cancelling the whole range)" | superseded §6a | **none** — the delivered obligation is "per-uop allocation + credit reservation, uop-granular cancel" (`…Block…:556`) | **MISSING / impossible**, S2 (P1.32) — no spec declares such a test, and it would fail |
| "**mask tests** (**masked-off flows occupy entries** but issue no access)" | **contradicted** by `0043:33` ("a masked-off flow **takes no PSQ entry**") | **none** — `…MergeBuffer…:198`, `…PSQ…:190`, `…LoadQueueRAR…:152` all say "allocate nothing" | **CONTRADICTED**, S2 (P1.33) — Batch-1 cannot execute §4 as written |
| parity suite / per-addressing-mode vector tests / memoryType + probe-skip / RAR injector / scaled-down config / cutover gate / det=1+CRLF hygiene | — | `…Block…:556`, `…LoadQueueRAR…:146-157`, `…Block…:223`, `…LoadUnit…:267`, §7/§8 | **APPLIED** |
| metrics list (`:567-569`: `fwd_forwarded`, `set_dependent`, `clear_lfst` fire count, …) | — | `…StoreSetCL…` §6 | **APPLIED** |

**So §4 has exactly two items the delivered design makes impossible** (range-allocation
tests; masked-off-occupy-entries), and both are the same root cause: §4 was never re-cut
after ADR 0043 §2/§6a.

#### (c-iv) refinement plan-set Gate lists (`2026-10-03-…refinement.md:262-346`)

Full row-by-row: **Gate 1** D-1/G-1…G-6/HD-1…HD-4/Q-5-E4a/F-7-C-5/B-4 → **APPLIED** (ADR §10,
§11, §1, Block §3.5(a)); **Gate 2** D-6/D-2/D-3/D-4/D-5/B-2/B-11 → **APPLIED** (`…Block…:
190-197,234,241`, VectorLSQ §2); **Gate 3** C-6…C-12/A-2-A-4-A-17-A-20/G-5/G-6/G-8/B-14/
B-15/B-16 → **APPLIED** (ADR §10 `0043:96,103-105`; B-14 `…VectorLSQ…:99`/`…Block…:353`;
B-15 `…TestbenchInjection…:66`; B-16 `…VectorLSQ…:19`/`…Block…:335`); **Gate 4** A-6/A-12/
B-9/B-10/B-11/B-12/A-SG-8 → **APPLIED** (ADR §11 `0043:113,116`, §2 `0043:35`, Block §2.6
per-uop bounds); **Gate 5/6** F-55/F-56/F-43 + the unapplied-ruling sweep → **APPLIED**
(CRLF verified `0043:9`; `g-testplan`/Q7 **ruled DEFERRED** at `…Block…:432,654`, so the 0
`docs/block_testplan/LSQv2_*` files are a *stated deferral*, not a gap; Gate 0 sweep = `status.md`
Gate 1 EMPTY).

**Items with NO ADR supersession AND no spec home — the only two I can establish:**

| Item | Source | Status |
|---|---|---|
| **SG-9** — "probe-skip predicate vs XS `mmio` (test-visible)" | `…refinement.md:101` | **GAP**, S3 — 0 hits for `SG-9` in the ADR and in all 15 specs. Substance only *partially* reached: `…Block…:450` defines `isMMIO = bit1`, `…LoadUnit…:267` asserts `¬isCacheable ⇒ zero VAProbeReq`. Whether the XS `mmio` variant is the same predicate is nowhere stated. |
| **SG-10** — "load/store memoryType paths independent (no action)" | `…refinement.md:102` | **N/A** — the plan-set itself says "no action"; not a gap. |

Everything else in the Gate lists has an ADR ruling or a spec home or both. **Gate 5/6's
F-numbered editorial rows (F-12/F-17/F-18/F-20/F-22/F-23…F-56) are marked "already
adjudicated" by the refinement plan-set (`:320`) and were not re-audited here — unverified.**

---

## 6. Flags for the architect

1. **The §20 closing note's ruling is the right ruling with the wrong precondition.** It
   mandates a per-ruling checklist that does not exist for 83 of 92 normative bullets, and
   its two gates validate the *specs*, never the checklist — so a missing home is invisible
   to both. Recommend: retro-fit `Homes:` on §12–§19 (or an explicit `no spec consequence`
   tag), and add gate (iii): *every named home exists and carries the ruling* (this review's
   §0 table is 31 data points for that gate; 3 of the 9 existing lists already fail it).
2. **Four forward-supersession markers are missing** in the ADR (G-3, G-10, R4, R4/R3
   amendments, `VecUopEntries`) — cheap fixes, and each one currently sends a marker-following
   reader to a rule the ADR itself retracts.
3. **Two live contradictions between §20 and delivered text:** `is_frag1` (U1) and M6's
   struck premise in LQSupport/RAW (U2). Both need either a spec edit or an ADR `Homes:`
   amendment.
4. **Plan-set-1 is misleading under the declared authority order.** Either (a) add a single
   supersession banner at `2026-10-02-plan-set-lsq-v2.md:4` pointing at ADR 0043 §1–§20 (the
   E5 rider at `:50` shows the pattern), or (b) demote plan-set R9 in
   `2026-10-02-plan-set-lsq-v2-spec-set.md:31` and `2026-10-03-plan-set-lsq-v2-refinement.md:6`,
   and widen Block's "vector sections" qualifier at `LSQv2_Block_Spec.md:257`/`§3.7`.
5. **Three Status lines need refreshing** (plan-set-1 `:4`, spec-set `:8`, ADR `:9`), and
   `docs/status.md:78` should drop its now-false plan-set clause.
6. **Plan-set-1 §4 contains two test obligations that the delivered design contradicts**
   (range-allocation tests; "masked-off flows occupy entries") — Batch-1 cannot execute
   §4 as written.
7. **`E5` exists only in a blockquote, not in the §1.4 extension table**; `g-18`'s `barrier`
   widening and M4's 6-field port widening are approved extensions the contract document
   does not list at all. An implementer building against §1.4 alone under-builds the interface.
8. **Open, owner needed:** refinement **SG-9** (probe-skip predicate vs XS `mmio`) has no
   ADR supersession and no spec home.
