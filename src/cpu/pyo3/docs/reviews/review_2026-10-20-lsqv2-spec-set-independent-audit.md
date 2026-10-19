# LSQv2 Spec Set — Independent Consolidated Review (2026-10-20)

**Scope:** the 15 files `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md` (4,631 lines / 2.17 MB).
**Baseline:** git `ce6fd93f58`.
**Method:** independent — no prior reviewer report, no other audit output, and no sub-agent
finding was consulted. Every verdict below is derived from the spec text itself (plus
`_TEMPLATE_CL_Block_Spec.md` for structural compliance and ADR 0043 only to confirm that a
section number exists).

**Dimensions:** **C** consistency · **L** clarity · **S** self-containment ·
**G** logical coherence · **D** duplication / redundancy.
**Severity:** **S1** blocking · **S2** major · **S3** minor · **S4** nit.

---

## 1. Executive summary

The spec set is **unusually disciplined**. It is not a loose document collection: it has a
declared variant statement, a single numeric home, a single width home, a single predicate
home, an explicit clear-at-admission doctrine, and a machine-checkable gate set. Many of the
defect classes a reviewer expects to find are *already* closed and self-policed (see §5
"Cleared").

But the set has crossed from "thorough" into **self-defeating density**. Three concrete,
reproducible defects survive it, and all three are of the same shape: *a correcting clause was
appended to a row without re-reading the row.*

| # | Dim | Sev | One line |
|---|-----|-----|----------|
| F-1 | C+G | **S1** | `ORBSize` is stated as `PSQSize/4` and `PSQSize/2` for the **same** configuration, in two places; following §2.6 literally produces an illegal configuration. |
| F-2 | C+S | **S1** | 2,343 bare `ADR §N` citations vs 386 `ADR 0043 §N`; `ADR §15`/`§16`/`§19`/`§20` collide with the real, different ADR files 0015/0016/0019/0020. No disambiguation exists. |
| F-3 | S | **S2** | `ADR §302` (4 sites) resolves to nothing. |

And one structural finding that is the root cause of the rest:

| # | Dim | Sev | One line |
|---|-----|-----|----------|
| F-4 | D+L | **S2** | Amendment history is carried **inline, in the normative row**, and often repeated in 3–4 places. The superseded text now rivals the live text in volume, and the corrections are where the contradictions live. |

Net: **3 blocking/major correctness-of-document defects, 5 structural, 8 consistency, 4 clarity.**
No defect found invalidates the *mechanism* — the cflow/PSQ/ORB/NSQ/frontier design is coherent.
What is at risk is that an implementer (or a config-sweep assert) reads a stale clause.

---

## 2. Blocking and major findings

### F-1 — `ORBSize` is contradictory for the scaled / minimal configuration  ·  Dim C+G  ·  **S1**

Two statements, both normative, both about the same configuration, and they disagree.

**Site 1** — `LSQv2_Block_Spec.md:190` (§2.2 queue-capacity table, PSQ ORB row). The row's
"Scaled-down (§2.4)" cell reads:

```text
| PSQ ORB | `ORBSize` | **16** = `PSQSize/4` | **8** = `PSQSize/2`
  (**tier override, ADR §20 G-46** — minimal only; parity/scaled keep `PSQSize/4`) | ...
```

The cell's **value** is `8 = PSQSize/2`; the cell's **prose** says "minimal only; parity/scaled
keep `PSQSize/4`". The column it sits in is headed "Scaled-down (§2.4)", and §2.4 *is*
`MinimalLsqV2Config` — so the prose denies the value it annotates.

**Site 2** — `LSQv2_Block_Spec.md:259` (§2.6 validation constraints):

```text
- `ORBSize = PSQSize/4` **at the parity and scaled tiers** (`MinimalLsqV2Config` takes the
  ADR §20 G-46 override `ORBSize = PSQSize/2` = 8, so the bare `/4` equality is
  **self-false at the minimal tier** and may not be swept unqualified), ...
```

`MinimalLsqV2Config` **is** the scaled tier (§2.4 is the section §2.2's third column cites, and
§2.4's first token is `MinimalLsqV2Config`). So this sentence asserts `/4` for scaled and, in
its own parenthesis, `/2` for scaled.

**Why this is S1, not S3 — the coherence consequence.** Build the scaled configuration from
§2.6's literal words: `PSQSize = 16` (§2.4) ⇒ `ORBSize = PSQSize/4 = 4` ⇒
`PSQCredits = 16 + 4 = 20`. But §2.6:255 declares the dispatch-bundle bound
`PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1) = 16 + 2·3 = 22` **mandatory and strictly
dominant**, and §2.6:255 explicitly says the whole point of the G-46 override is to lift the
minimal pool from 20 to 24 so that bound is met. A literal reading of §2.6 therefore yields a
configuration that §2.6 itself declares illegal. The two sentences are jointly unsatisfiable.

**Fix shape:** delete the words "and scaled" from §2.6:259 (leaving "`ORBSize = PSQSize/4` at
the parity tier"), and in §2.2:190 replace "parity/scaled keep `PSQSize/4`" with "the VLEN>128
tiers keep `PSQSize/4` (§2.2 tier table)".  Also add the `/2` form to §7's sizing-equality
sweep line (§7:663 already has it — confirm it is the swept form, not `/4`).

---

### F-2 — `ADR §N` is ambiguous with real ADR file numbers  ·  Dim C+S  ·  **S1**

The set cites ADR 0043's *internal section numbers* with a bare `ADR §N` form. Measured:

```text
bare "ADR §N"        :  ADR §20 =1442   §17 =228   §14 =227   §16 =190   §15 =185
                       §18 =49    §19 =28    §12 =15    §13 =7    §11 =5    §302 =4   ...  (2343 total)
explicit "ADR 0043 §N":  §11 =72  §12 =58  §13 =47  §6 =42  §10 =37  §1 =33 ...            (386 total)
```

So **86%** of ADR citations use the bare form. The danger is concrete: ADR **0014**, **0015**,
**0016**, **0017**, **0018**, **0019**, **0020** all exist as *separate ADR files on unrelated
topics* in the same directory:

```text
0014-completion-fifo-in-writeback.md        0017-direct-lsq-mdu-store-set-training.md
0015-vipt-speculative-l1-load.md            0018-cbo-as-store.md
0016-load-on-load-violation.md              0019-separate-load-store-dcache-ports.md
                                            0020-lsq-owns-re-execution.md
```

A reader resolving **`ADR §15 R4`** (a load-bearing ruling: scalar stores take `nsLsElem = 2`)
may open `0015-vipt-speculative-l1-load.md` and find no R4 at all. Same for `ADR §16 g-L11`
(the fifth frontier `data_ready`), `ADR §19 g-7` (`bc_free_sq_entries`), `ADR §14 G-3`
(`retire_ready`), and the 1,442 `ADR §20 …` citations.

There is **no disambiguation statement anywhere in the set** — I grepped for one
(`means|refers|0043|shorthand|notation` near `ADR §`) and found none. The convention is
inferable only from the fact that no `ADR 0043` section exceeds §20 while the bare citations go
up to §20 and no higher.

**Impact:** this is the single largest self-containment hazard in the set. Every one of the
~45 §7 test obligations is keyed to a bare `ADR §20 G-nn`.

**Fix shape:** add one notation line in Block §2 (next to the `IdxW(N) := ...` line at §2:149):
"*in this set, a bare `ADR §N` / `ADR §N G-x` / `ADR §N R-x` citation means section N of
ADR 0043; a different ADR document is always cited with its full four-digit number.*" Then
either mechanically expand the bare form or leave it with the notation line present. Do **not**
rely on the inference.

---

### F-3 — `ADR §302` does not resolve  ·  Dim S  ·  **S2**

Four occurrences, all on the same subject (the dispatch bundle / within-bundle subtraction):

```text
LSQv2_Block_Spec.md:72   "ADR §302's within-bundle-subtraction rejection is restated on this premise"
LSQv2_Block_Spec.md:255  "ADR §302's rejection of within-bundle subtraction ..."
LSQv2_LSQParentCL_SubBlock_Spec.md:125   "ADR §302's rejection presupposed this balance"
LSQv2_LSQParentCL_SubBlock_Spec.md:295   (v1 Delta, same subject)
```

There is no ADR 302, and ADR 0043's sections run §1–§20 (confirmed from its Status line:
"§1–§11 … §12 R1–R4 … §13 R5/R6 … §14 … §20 G-1…G-63"), so `§302` is not a 0043 section
either. The surrounding text is about credit accounting at the dispatch bundle; the closest
real candidates are ADR 0030 (FUPool fires eff_addr) or ADR 0033 §2 (IQ id / bundles) — but
neither contains a "within-bundle subtraction" ruling that I could confirm, so the reference is
**unresolvable as written**, not merely mistyped.

**Fix shape:** identify the intended ADR (or, if the rejection is original to the 2026-10-07
grill and lives only in ADR 0043 §20 G-27/G-28, say so) and restate it in full at
Block §2.6:255, which is where the premise is actually relied upon.

---

### F-4 — Amendment history is carried inline in normative rows, and repeated  ·  Dim D+L  ·  **S2**

Template B.3 permits struck supersession ("keep the old text struck by the marker"). The set
uses that permission far past its intent:

- Superseded passages are frequently **longer than the live rule they correct**
  (e.g. Block §0:65 — the struck "mod-4 quadrant" paragraph; Block §0:69–70; Block §0:19).
- The **same strike is repeated in 3–4 places within one file**. `LQSupport` carries the C20
  credit-conservation strike at §1.1a (lines 45–49), §6 (`test_psq_orb_freelist.py` row, 169),
  §7 (174), and §8 (184) — four copies of the same ~400-word supersession, each with its own
  cross-reference list of "sites carrying the strike".
- Block §0's `drained` row (line 53) stacks three separate ADR carve-outs (G-2, G-12, G-21)
  plus the BLK-1 placeholder carve-out in `retire_ready` (line 55) and the `sta_done` conjunct
  (M1) — six stacked qualifiers on one predicate.

**Impact.** This is the mechanism by which F-1 was created: a row was amended in place, the
amendment did not re-read the row's other clauses, and the contradiction is now invisible
because both the old and new text are present and both look authoritative. It also makes each
§0 row unreadable in isolation — a reader must reconstruct which half is live.

**Fix shape:** keep **one** strike per superseded ruling, at the ruling's home; everywhere else
replace the repeated strike with a one-line pointer (`[STRUCK — C20; see LQSupport §1.1a]`).
Move the amendment *rationale* out of the normative row into the §7/§8 register rows, which
already carry it (`§7:652`, `§7:657`, `§8:809` demonstrate the right shape).

---

### F-5 — The shared squash-mark rule is stated in three normative homes, one of which denies it  ·  Dim D+C  ·  **S2**

`LQSupport §3.6` declares itself the home:

```text
LSQv2_LQSupport_SubBlock_Spec.md:130
**Scope:** this rule is shared by RAR and RAW only. ... RAR §0/§1.1 and RAW §0/§1.1 cite this
section and state only their structure-specific pointers.
```

But the consumers do **not** only cite it — they restate the comparison verbatim:

```text
LSQv2_LoadQueueRAR_SubBlock_Spec.md:104   2. **Squash (the mark):** the entry's **`rob_idx`** is in the
  **marked** instruction range — **`entries[i].rob_idx ≥ boundary_rob_idx` when `include_inst`,
  strictly after when `¬include_inst`** (W13 order 4, §1.1; ADR §20 ...
LSQv2_LoadQueueRAW_SubBlock_Spec.md:105   (identical text)
```

and a **third** copy appears in each file's §6 test-obligation row (RAR:167, RAW:166). So the
normative comparison has three homes and the "home" explicitly misdescribes the arrangement.
(RAR:31/46 and RAW:33/48 *are* correct pointers — 2 of the 4 sites per file comply, 2 do not.)

**Fix shape:** reduce the consumer sites to the pointer form (`≥ boundary_rob_idx when
include_inst, else >` — LQSupport §3.6), and keep the full comparison only at LQSupport §3.6
plus one line in each §6 row asserting which arm is driven.

---

### F-6 — §1 does not end with a CallerIfcCL-outputs declaration in 5 of 14 sub-blocks  ·  Dim C  ·  **S2**

Template Variant B, Appendix A item 3: "*§1 must end with an explicit `CallerIfcCL Outputs`
subsection — for a purely reactive sub-block: 'has no CallerIfcCL outputs — it is purely
reactive'.*" Measured last `### 1.x` heading per file:

| File | last §1 subsection | compliant? |
|---|---|---|
| LQSupport | `1.4 CallerIfcCL Outputs` | ✅ (and carries the "purely reactive" text at :76) |
| LSQParentCL | `1.3 CallerIfcCL Outputs` | ✅ |
| LoadQueueRAR | `1.4 CallerIfcCL Outputs` | ✅ |
| LoadQueueReplay | `1.4 CallerIfcCL Outputs` | ✅ |
| MergeBuffer | `1.2 CallerIfcCL outputs` | ⚠️ correct position, lowercase `outputs` |
| PhysicalStoreQueue | `1.3 CallerIfcCL Outputs` | ✅ |
| VirtualLoadQueue | `1.3 CallerIfcCL Outputs` | ✅ |
| VirtualStoreQueue | `1.4 CallerIfcCL Outputs` | ✅ |
| **LoadQueueRAW** | `1.4 Combinational reads` | ❌ — `1.3 Outputs (registered; parent W7 consumes)` is non-terminal and unlabelled |
| **LoadUnit** | `1.3 Combinational reads` | ❌ |
| **StoreSetCL** | `1.3 Combinational reads` | ❌ |
| **StoreUnit** | `1.3 Combinational reads` | ❌ |
| **VectorLSQ** | `1.3 Record-adjacent inputs` | ❌ |

Only LQSupport carries the explicit *no outputs* statement. RAW / LoadUnit / StoreSetCL /
StoreUnit / VectorLSQ end §1 on a non-outputs subsection with no compensating declaration, so
the "no hidden caller/callee edge" property the template buys (its stated purpose: "*prevents
the classic integration bug of a hidden caller/callee edge*") is unasserted for 5 blocks.

**Fix shape:** append a one-line `### 1.x CallerIfcCL Outputs` to each of the five — either the
real output list or "None — purely reactive". Normalise `outputs` → `Outputs`.

---

### F-7 — `iq_completion_port_width` is used with `value TBD` and has no §2 home  ·  Dim S+L  ·  **S2**

`LSQv2_Block_Spec.md:315` (the frozen-port census):

```text
| `fu_real_complete` / ... | out | CallerIfcCL | `fu_real_complete`: **`vec[W]` of
  `{valid, cluster_id, iq_local_id}` — one call/cycle (F6-4 CONSOLIDATE;
  W = `iq_completion_port_width`, parameter, value TBD)**; ...
```

`iq_completion_port_width` does not appear in §2.3 (ports), §2.1 (geometry), or §2 (width
home). §2:126 declares "*index/tag widths are defined here too … no `LSQv2_*` spec may carry a
local definition*", and §2.4/§2.2/§2.6 never size it. So a frozen v1 port's *width* — the one
thing §3.1 exists to pin — is `TBD`, and the §7 acceptance sweep has nothing to assert.

**Fix shape:** add an `iq_completion_port_width` row to §2.3 with a parity default (and make
§7's W0 frozen-port test assert it).

---

## 3. Consistency findings (minor)

| # | Sev | Finding | Evidence |
|---|-----|---------|----------|
| C-8 | S3 | **One VSQ id, three names.** `vsq_id` (dominant), `sq_idx` (§2:132 `SQIdxW` row; `insert_store → sq_idx` §3.1:296; `ss_dep.sq_idx`), `sq_phys_idx` (§0:49 row; §3.1:327 seqnum-ban list). §0:49 says "`sq_phys_idx` … one key space only"; §2:132 calls `sq_idx` "the VSQ entry id". | Block:49, 132, 296, 327 |
| C-9 | S3 | **Two width rows, one width.** `SQIdxW = IdxW(VSQSize)` and `VsIdxW = IdxW(VSQSize)`; §2:133 admits "same width as `SQIdxW` (spelling unified)". | Block:132–133 |
| C-10 | S3 | **Three spellings of one retire-gate fact.** `raw-check-complete` (hyphen prose) / `raw_check_complete` (symbol) / `check_complete` (short). Acknowledged at §0:48, but all three occur in normative text. | Block:48 |
| C-11 | S3 | **`sq_snap` ≡ `vsq_snap`.** §0:50 declares both; §2/§6.3 use `sq_snap`, §3.6/§6.6 use `vsq_snap`. | Block:50, 305, 627 |
| C-12 | S3 | **`squashed_num` vs `squashed_sq_idx`** for one quantity (frozen `ic_squash` vs StoreSetCL `squash`). Seam note present, bridged at Parent §3.2 order 8. | Block:305 |
| C-13 | S3 | **"scaled" has two referents** — the VLEN>128 tier columns (§2.2:211 "the two scaled columns") *and* the §2.4 `MinimalLsqV2Config` (§2.2:190, §2.6:259). Same word, two configurations. This is the latent form of F-1. | Block:190, 211, 259 |
| C-14 | S3 | **Variant-declaration pointer missing in 2 files.** Block §0:30 requires "each sub-block §0 carries a one-line pointer to this statement"; 12 of 14 carry it, `LSQParentCL` and `TestbenchInjection` do not (both have §0 "Inherited Frozen Decisions" with no pointer line). | grep `Variant statement` |
| C-15 | S3 | **`TestbenchInjection` does not follow the Variant B §-shape.** Its §1–§4 are "RAR Release Injector / PMA Injection / Vector Uop Stub / Responder Obligations" — no §1 Interfaces, §2 Internal State, §3 Functionalities, §4 Timing. Block §0:30's declared deviation covers §0 shape but not this. | TB §§1–4 |
| C-16 | S4 | **§4 sub-block map numbering** runs 3,4,…,15 then `2` (TestbenchInjection) last. | Block:451–466 |
| C-17 | S4 | **§2.2/§2.6 `allValid`/`addrValid`/`dataValid`** are defined in Block §0:44–46 while §0:44 says "PSQ §2 owns the ctrl fields" — two homes, acknowledged. | Block:44–46 |

---

## 4. Clarity findings

| # | Sev | Finding | Evidence |
|---|-----|---------|----------|
| L-8 | S2 | **"subsumes" is undefined and apparently contradicted.** §0:54: "`visibility` **subsumes** `st_addr_ready` for its consumers — one condition covers …". But §0 I17 (line 88) routes `C_MA` to `st_addr_ready` and `C_SMF`/`C_RAW` to `visibility`, and states the *reason* they differ: "*A PSQ-resident store whose RAW check is still in flight satisfies `st_addr_ready` but NOT `visibility`*". Two readers can conclude opposite things about whether `st_addr_ready` is redundant. The word should be replaced by the actual relation (`visibility ⇒ st_addr_ready`, i.e. visibility is strictly stronger, so it is safe-but-pessimistic as a substitute — never a drop-in). | Block:54, 88 |
| L-9 | S3 | **Six stacked qualifiers on one predicate.** `drained` (§0:53) carries G-2 + G-12 + G-21 carve-outs; `retire_ready` (§0:55) carries BLK-1 + settled-escape + M1; `sta_done` (§0:47) carries G-3 + M1. The rows are individually correct but no single row is readable without the other three. | Block:47, 53, 55 |
| L-10 | S3 | **§7 is ~45 obligations keyed almost entirely to external `ADR §20 G-nn` ids.** The key rulings *are* restated where they matter (G-27 at §2.6:255, G-28 at §0:59, G-46 at §2.2:190), so this is not a hard gap — but §7 is not readable without ADR 0043 §20 open beside it, which sits awkwardly with the §0:13 claim "*Self-contained: every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs*". | Block:13, 596–682 |
| L-11 | S3 | **`fu_real_complete` compensation rate** is stated twice with different framings (§3.1:315 "one per killed LRQ entry, at the IQ completion-port width per cycle; the remainder is QUEUED, never dropped", vs §7:634 "`test_early_fired_write_edges.py` asserts … exactly the width per cycle"). Consistent, but the width is `TBD` (F-7) so the statement is unfalsifiable today. | Block:315, 634 |
| L-12 | S4 | **§3.1's "Frozen-vs-extended" preamble** (lines 286–291) says the scalar execute rows "are **not** themselves the v2 contract … this table's rows for `execute_load`/`execute_store_addr` are the **v1 frozen baseline**", while the same table also lists the v2 payload as its "Signature". The table is simultaneously "baseline" and "contract"; the disambiguation is prose-only. | Block:286–298 |

---

## 5. Duplication / redundancy

### Should merge (recommended)

| # | Sev | Pair | Judgement |
|---|-----|------|-----------|
| D-13 | S3 | `SQIdxW` + `VsIdxW` (§2:132–133) | **Merge into one row.** §2:133 already says they are the same width; keep one symbol and list the other as a deprecated alias. |
| D-14 | S3 | `LQIdxW`/`LQIdW` and `VsIdxW`/`VSQIdW` width rows (§2:130–134) | **Collapse to one generic row + a per-side table.** The four rows repeat "extended with `e = 2` extra high bits, incremented whenever the ring's allocation pointer wraps" and "safe distance 2^(m−1)" verbatim. |
| D-15 | S3 | The `sta_done` conjunct + settled-escape, restated per frontier row (§0:52, 53, 55, 56, and again in I17/I18 at 88–89) | **State once, reference.** §0:51 already tries ("Both frontiers' facts carry the explicit `sta_done` conjunct"); the four per-frontier rows then restate it. |

### Keep separate, but add a guard (verified — do **not** merge)

| # | Sev | Pair | Judgement |
|---|-----|------|-----------|
| D-16 | S3 | `st_addr_ready` vs `visibility` | **Keep both.** They are genuinely different predicates (I17's operand split: a PSQ-resident store with a RAW check in flight satisfies `st_addr_ready` but not `visibility`). But the "subsumes" wording invites a wrong merge — see L-8. Add: "*`visibility` is strictly stronger than `st_addr_ready`; substituting it for a `C_MA` wait is safe but pessimises by up to 3 cycles — never substitute `st_addr_ready` for `visibility`.*" |
| D-17 | S3 | `data_ready` (5th frontier) vs `retire_ready` | **Keep.** §0:56 correctly frames it as "a fifth instance of an existing pattern, not a new mechanism", and §7:652(d) already requires a test that can distinguish them. No redundancy. |
| D-18 | S4 | The 12-file verbatim `Variant: LSQv2 variant declared at Block §0 …` line | **Keep.** It is the deliberate mechanism by which §0:30's deviation is inherited. Flagged only because it is the *only* cross-file verbatim duplicate the automated sweep found — i.e. the set has no accidental copy-paste. |

### Structural duplication (root cause)

| # | Sev | Finding |
|---|-----|---------|
| D-19 | S2 | See **F-4** — the strike-repeat pattern (one supersession copied into 3–4 sites per file). This is the highest-volume duplication in the set and the one that generated F-1. |

---

## 6. Logical coherence

| # | Sev | Finding |
|---|-----|---------|
| G-5 | S1 | **§2.6's two ORB sentences are jointly unsatisfiable** — see F-1. Following §2.6 literally yields `PSQCredits = 20 < 22`, violating §2.6's own mandatory bundle bound. |
| G-6 | S3 | **Two acceptance gates are declared red while §0 reads as gated.** §0:79 (I8) is marked "*STATUS: PENDING F-56 … the pass condition cannot be satisfied today and must not be read as satisfied*"; §7:638 (Gate 2) states "*at this pass the tool is not yet green … the only Block-named row (`W19b`) is UNRESOLVED*". The text is honest, but §0 I6/I8 are listed as invariants with runtime checks, so "all gates pass" is not a property the set currently has. Recommend a one-line status banner in §0 listing which of I1–I20 / Gates 1–4 are met vs declared-pending. |
| G-7 | S3 | **`VirtualStoreQueue` §3.3 → §3.3b → §3.3a** — the `a` subsection appears *after* the `b` subsection (lines 149, 160, 190). Structural only, but it defeats "read §3.3a before §3.3b" ordering and makes §-numbered citations from other files ambiguous. |
| G-8 | S4 | **No block-level §6 Control FSM.** Declared as a deviation (§0:30(b)) and delegated (§4:449). Verified acceptable — the sub-blocks own their entry FSMs per template item 6, and PSQ §3.5 explicitly says "no FSMs". No finding; recorded so the absence is not re-reported. |

---

## 7. Verified clear — checked and found sound

These are the classes a reviewer expects to fail. They do not. Recording them so the next
review does not re-spend effort on them.

1. **Dangling markdown links: 0.** 97 relative links checked across all 15 files; every target
   resolves. ✔
2. **Seqnum ban holds.** 69 `seqnum` occurrences, all declared frozen-signature pass-through.
   MergeBuffer (the heaviest user, 30) has an explicit §2 row: "*The frozen-bundle pass-through
   … **Functionally inert***" plus `test_seqnum_passthrough.py` (MergeBuffer:70, :177). ✔
3. **Superseded-model residue: clean.** `gathered_bytes` = 0 occurrences; `ByteMaskW` survives
   only inside strike notes (and LQSupport §6:170 correctly reframes the test as "*no **live
   normative** use*" rather than the unsatisfiable "zero occurrences"); `reqNum` and `Range`
   struck at §0:69–70; `VecUopEntries` deleted with its sizing superseded as a category error
   (§2.2:195, §2.6:259); `LRQSize == VLQSize` struck (§2.6:272); `st_data_ready_vec` retired
   (§7:679). ✔
4. **Numeric sweep — no other disagreements.** `DTLBPorts = 3+2+1+1 = 7` consistent at §2.3:232
   and §2.6:271. `PSQCredits` parity `64+16 = 80 ≥ 22` ✔, scaled `16+8 = 24 ≥ 22` ✔.
   `PSQSize = 4·MaxFlowNum` at every VLEN tier ✔. `LRQSize % free_width == 0` at both tiers
   (120%4, 24%4) ✔. `LFSTEntries = 64 = 2^6` matches the declared `SSID` width ✔.
   `MaxFlowNum = VLEN/8` ✔. `NsLsElemW = ceil(log2(16)) + 1 = 5` ✔.
   `SSITEntries = 1024` agrees with both the XS and gem5 provenance cited (§2.2:198). ✔
5. **No live open flags.** Every `OPEN` / `FLAGGED` / `REPORTED` marker in every §8 is struck
   with its resolving ruling named (MergeBuffer's four, LRQ's `[g-headgate-carrier]`,
   LoadUnit's `[g-nack-gap]`, TestbenchInjection's `[LMUL]`). ✔
6. **The ordering-predicate algebra is self-consistent.** §0:65 is the single definition;
   `is_not_before(a,b) := ¬is_before(a,b)` and the stated equivalence
   `is_not_before(a,b) ⇔ is_before(b,a) ∨ a == b` checks out, as does
   `is_after(a,b) := is_before(b,a)`. The struck quadrant form is correctly struck
   ("*it inverts 50.4% of reachable pairs*"). ✔
7. **No accidental cross-file copy-paste.** A paragraph-normalised duplicate sweep over all 15
   files found exactly **2** cross-file duplicate blocks and **0** within-file duplicates — and
   both are intentional (the variant-declaration line, and a RAR/RAW ADR-citation line). ✔
8. **Single numeric home is real.** Every capacity/width constant resolves to a §2 row; the
   §7 sweep (c) (§7:678) states the property and enumerates the 14-row width table. ✔

---

## 8. Coverage and limitations (state honestly)

Read in full or near-full:
- `LSQv2_Block_Spec.md` §0, §1, §2 (incl. all six subsections), §3.1–§3.4, §4, §7, plus the
  §3.5(a)–§3.5(d) and §5–§6 headers.
- `LSQv2_LQSupport_SubBlock_Spec.md` — all 184 lines.

Covered structurally + by targeted sweeps (heading inventory, term census, numeric census,
reference validation, writer-table-head census, template-compliance census) for all 15 files:
- every file's §-numbering, §8 open-item status, last-§1-subsection, `Set / cleared by` head
  presence, and variant-pointer presence.

**Not** read line-by-line (sampled only): the §3 Functional bodies of the 13 sub-blocks other
than LQSupport, and Block §5 (memoryType), §6 (end-to-end flows), §8 (v1 delta) and §9.
A follow-up pass focused on those bodies would most likely surface further §3-level findings of
the same shape as F-5 (a rule with more than one home) — but would not change the S1/S2 set
above, all of which sit in §0/§2/§7.

---

## 9. Recommended fix order

1. **F-1** (one sentence in §2.6, one clause in §2.2) — cheapest, and it is a correctness bug
   in the document.
2. **F-2** (one notation line in §2) — removes the largest self-containment hazard for the
   price of one line; optionally followed by a mechanical expansion.
3. **F-3** (identify or restate `ADR §302`).
4. **F-7** (add `iq_completion_port_width` to §2.3).
5. **F-6** (five one-line `CallerIfcCL Outputs` subsections).
6. **F-5** (reduce RAR/RAW restatements to pointers).
7. **L-8** (replace "subsumes" with the actual strength relation).
8. **G-7** (reorder VSQ §3.3a before §3.3b).
9. **F-4 / D-19** — the strike-dedup pass. Largest effort, highest long-term payoff: it is the
   mechanism that produced F-1.
