# LSQv2 Spec Set — Independent Consolidated Review

> **Date:** 2026-11-04 · **Baseline:** `4d5ae2dde2` · **Scope:** all 15 `src/cpu/pyo3/docs/block_spec_cl/LSQv2*.md`
> **Corpus:** 2,497,265 bytes / 5,010 lines / 15 files · `git status` on `block_spec_cl/` was clean at review time.
> **Verdict:** the specification is exceptionally detailed and internally reasoned, but **is not yet consistent, self-contained, demonstrably functionally correct, or RTL-ready**. Three blocker-class defects and eight major defects are documented below.

---

## 0. Independence and methodology

This review was produced **entirely in the main agent**, with **no sub-agent** and **no read of any other reviewer's report**. The `docs/reviews/` directory (222 entries) was enumerated by filename only; no existing review content was opened, quoted, or used as input. The only external documents consulted were primary sources: the LSQv2 spec set itself, the block-spec template, `ADR 0043`, the two on-disk `0044` ADR headers, the plan-set path, and `DTLBProbeCL_SubBlock_Spec.md`.

Method:

1. Full inventory of the 15 files (byte/line counts, heading maps, LF/CRLF/homoglyph scan).
2. Line-numbered wrapped copies generated for every file (original lines reach 9,896 characters; direct reading loses content).
3. Full main-agent reading of the normative sections of every file, with targeted deep reads of `Block §0/§2/§3.6/§7/§9`, `Parent §1.2a/§3.4/§3.6/§8`, `PSQ §2/§3.0/§3.1/§3.5/§3.6/§3.8/§6/§8`, `VSQ §0/§2/§8`, `TB §3`.
4. Mechanical censuses (markdown links, section references, `:NNN` line citations, obsolete-token residue, parameter conflicts, open-item flags, named-vs-on-disk test files), each manually triaged to remove false positives such as bitfield syntax (`has_exception:1`), bit slices (`paddr[27:4]`), and external source paths (`Parameters.scala:904`).
5. Cross-file propagation tracking for the two newest rulings (2026-11-01 ORB deletion; 2026-11-04 accept-release / sixth frontier).
6. Functional-correctness, hardware-friendliness, performance and hardware-cost assessment against the frozen parameters of `Block §2`.

All mechanical artifacts live in `.workbuddy/tmp/` and are reproducible from the scripts there (`lsqv2_scan.py`, `lsqv2_prep.py`, `lsqv2_crosscheck.py`, `lsqv2_residue.py`, `lsqv2_openitems.py`, `lsqv2_lineref_check.py`, `lsqv2_evidence.py`, `lsqv2_dump.py`, `lsqv2_resp.py`, `lsqv2_final.py`, `lsqv2_stats.py`).

**Authority chain as stated by the spec itself** (`LSQv2_Block_Spec.md:17`, `:310`, `:482`): `plan-set R9 > spec-set S3 > Block spec > sub-block specs`, with `ADR 0043` superseding the plan-set's vector sections and winning over any lower text it conflicts with.

---

## 1. Executive verdict

| Dimension | Verdict | Basis |
|---|---|---|
| **Consistent** | **NO** | Frontier count is simultaneously FIVE and SIX at 20+ sites, including inside single sections (`Parent §3.4`); sixth frontier consumed but not published; gate-2 sweeps contradicted by measurement; credit↔slot invariant broken by the newest ruling. |
| **Clear** | **PARTIAL** | Individual mechanisms are unusually well argued, but 2,339 supersession markers, 750 struck spans, 499 `owed/PENDING/UNMET` tokens, and lines up to 9,896 chars mix live normative text with amendment history. |
| **Self-contained** | **NO** | 513 citations to a nonexistent `ADR 0044` (183 in section/question form); 2 dead links; 233 `cited, not restated` / `spec home` delegations; 3 owed assumptions; unvalued `NSQSize`, `W`, `IORN/EORN`, `L1_HIT_LAT`, `ISS_LAT`. |
| **Logically coherent** | **NO** | The 2026-11-04 accept-release ruling changes drain from response-based to accept-based without reconciling the credit/slot conservation law; `resp_pending` is a single bit with multi-beat responses; the sixth frontier has no publisher. |
| **Functionally correct** | **NOT DEMONSTRATED** | The only prior liveness proof (ORB exchange) was deleted; its replacement is explicitly `owed and undischarged`. Two concrete ordering holes (B1, M4) plus one conservation hole (M3). 246 of 247 named tests absent; Gate 2 not green. |
| **Hardware implementation friendly** | **NO (CL-friendly, RTL-hostile)** | Single-cycle combinational victim search + six prefix folds over up to 512 VSQ entries; unvalued structural widths; full `Instruction` object references in NSQ; `VLENB`-wide beat plus per-byte bank map on every D-Cache request. |
| **Performance / cost** | **Improvable** | See §6: a shared 6-bit frontier-ready mask, a precomputed victim bitmap, a compact NSQ descriptor and a bounded multi-cflow STA call give the largest wins. |

**Overall:** the architecture's *mechanism core* is sound and remarkably complete in its vacuity-trap coverage (the `sta_done` M1 conjunct, BLK-1 placeholder exclusion, G-12 zero-participation carve-out, G-23 born-0 recycle, G-27 running `avail`, G-42 cancel-mark skip are all explicitly closed). The defects are concentrated in the **two newest rulings**, which were propagated to only a subset of the files that must carry them, and in the **authority record** that is supposed to justify them. This is a propagation/registration failure, not a design-concept failure.

---

## 2. Findings

Severity: **B** = blocker (correctness or authority hole), **M** = major (blocks implementation or gate), **m** = minor (clarity/hygiene).

### B1 — The sixth ordering frontier has consumers but no publisher

**Evidence.** The sixth frontier `resp_frontier` is declared and consumed, but the parent's publication table — its designated publication home — does not publish it.

Declarations of six:
- `LSQv2_Block_Spec.md:58` — "The **six** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier` — ... published by the parent (§3.6) (2026-11-04 accept-release ruling)."
- `LSQv2_Block_Spec.md:463` — parent status publication table lists "the **six VSQ-id frontiers** ... and `resp_frontier`".
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:281` — "The **six** ordering frontiers ... **published by the parent**"; `:296` — "`resp_frontier` = the oldest VSQ id ... with `resp_pending` set ... **all six published by the parent**".
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:25` — I17 "**SIX** pointers"; `:301` — "six pointers"; `:99` — `entries[i].resp_pending` state bit.
- `LSQv2_LSQParentCL_SubBlock_Spec.md:44` — §1.2a read mesh lists "the **six** VSQ-id frontiers".

Consumers:
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:253` — "a clean/flush/inval CBO beat does **not** issue until the `resp_frontier` has advanced past every older VSQ entry of the same thread, so the CBO acts on the array copy current at PL2 after every older accepted beat's response has been consumed".
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:290` — a FENCE-kind entry is not drained until `barrier_processed` **AND** `resp_frontier` has advanced past it.
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:292` — `visibility`'s FENCE barrier clause waits on `resp_frontier`.
- `LSQv2_Block_Spec.md:61`, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:26` — barrier clause restatements.
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:368` — new required test `test_resp_frontier_gates.py`.

Missing publication:
- `LSQv2_LSQParentCL_SubBlock_Spec.md:202` — "**The frontier count is FIVE** ... a reader who finds 'four' anywhere in the set has a stale copy".
- `LSQv2_LSQParentCL_SubBlock_Spec.md:208–222` — the publication table has exactly five frontier rows (`st_addr_ready_frontier`, `drain_frontier`, `visibility_frontier`, `retire_ready_frontier`, `data_ready_frontier`) plus `psq_cmt_ptr`, `psq_resv_ptr`, `rob_head`, carriers, `mb_free_count`, `sq_empty`, a retired row. **No `resp_frontier` row.** The set of frontier tokens in that table is exactly the five.
- A set-wide census finds `resp_frontier` in `Parent` at **one** line only (`:44`, §1.2a read mesh); it appears nowhere in `Parent §1.3 CallerIfcCL Outputs`, `§3.4` publication table, or `§6` test rows.

**Why it is a correctness hole, not a documentation nit.** The 2026-11-04 accept-release ruling moves `drain`, `visibility` and `retire_ready` forward at **beat acceptance** rather than response arrival (`PSQ:258`, `:290`; `Block:593`). `resp_frontier` is the *only* mechanism that re-imposes response ordering for CBO/barrier operations. If it has no published producer or port, a `cbo.clean/flush/inval` can issue before older accepted writes have been consumed at PL2, and a FENCE can be declared drained before older beat responses arrive — a memory-ordering violation. `test_resp_frontier_gates.py` cannot be written against an unpublished value.

**Fix.** Add a `resp_frontier` row to `Parent §3.4` (producer = PSQ/VSQ fold over `resp_pending`, per-tid, monotone, cancel-mark skip term, consumer list), add it to `§1.3` outputs and `§6` test rows, and update every "five" site (see M1).

---

### B2 — The authority record for the largest architectural rewrite does not exist

**Evidence.**
- `LSQv2_Block_Spec.md:9` and `LSQv2_LSQParentCL_SubBlock_Spec.md:7` both link `[0044](../superpowers/o3_execute/adr/0044-lsqv2-orb-elimination-by-nsq-replay.md)` and label it "**PROPOSED** — ORB elimination by NSQ replay; overturns ADR §20 G-25, deletes the ORB array ... landed 2026-11-01". **That file does not exist.** The markdown-link census is `ok=95, dead=2`, and both dead links are this path.
- On disk there are exactly two `0044` ADRs, both **Accepted** and both on unrelated subjects:
  - `src/cpu/pyo3/docs/superpowers/o3_execute/adr/0044-adopt-lsqv2-31-dcache-request-census.md` (D-Cache request census, grilled 2026-10-31).
  - `src/cpu/pyo3/docs/superpowers/o3_core/adr/0044-atomic-pool-gate-and-raw-sm-edges.md` (atomic pre-commit pool gate, 2026-09-15).
  `git log --all --name-only` for `**/0044*` returns only these two paths — the ORB-elimination ADR never existed in history.
- The ORB-elimination rulings actually live as **2026-11-01 amendments embedded in ADR 0043** (`0043-...md:29, 33, 41, 55, 61, 63, 68, 85, 89, 99, 115`; ADR 0043 mentions "ADR 0044" 46 times and "2026-11-01" 45 times; `:5` declares `Status: Accepted`, `:53` is `### 5. SUPERSEDED — ORB ...`). ADR 0043's status header (`:9`) is still a **2026-10-18 snapshot** with "There are open items", and ADR 0043 contains **zero** occurrences of `resp_frontier` and **zero** of `2026-11-04`.
- The whole spec set cites "ADR 0044" **513 times** (PSQ 103, Block 90, Parent 74, StoreUnit 71, VSQ 60, ...), **183 of them in section/question form** citing sections of a document that does not exist: `PSQ:270` "ADR 0044 §3.4"; `PSQ:272` "ADR 0044 §4.4" and "ADR 0044 Decisions 1–2"; `PSQ:121` "ADR 0044 Q5/Q6/Q19"; `PSQ:243` "ADR 0044 §3.4"; `PSQ:189` "ADR 0044 Q10/Q3"; `Block:249` "ADR 0044 Q18".

**Why it is a blocker.** (a) An ADR-number collision with two accepted ADRs. (b) A document labelled **PROPOSED** is treated as the authority for a rewrite the spec says already **landed**. (c) The authority order (`Block:17/:310/:482`) ranks ADR 0043 above every spec, so spec-level "2026-11-04 accept-release rulings" with no ADR record have no standing. (d) Any reader or implementer resolving `ADR 0044 §3.4` — the exact section cited for the undischarged liveness proof (B3) — hits a dead end. The single largest architectural change (delete the ORB array; replace with NSQ replay + PSQ-full victim search) is therefore **unruled and unresolvable from the primary sources**.

**Fix (choose one).** (i) Create a real ADR with a fresh number (e.g. 0045), status Accepted, containing the 2026-11-01 and 2026-11-04 rulings and the Q1–Q20 decisions, then re-point all 513 citations and fix both dead links; or (ii) ratify them inside ADR 0043 as a new §21, bump the status header from the 2026-10-18 snapshot, rename every "ADR 0044" label to "ADR 0043 §21", and resolve the number collision by renaming or retiring the two existing 0044 labels. Either way, delete the word "PROPOSED".

---

### B3 — Liveness / progress of the replay-search mechanism is explicitly undischarged

**Evidence.** The 2026-11-01 rewrite deleted the ORB array and with it the only existing progress proof:
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:270` — "**The liveness obligation is NOT discharged:** the former §20 G-25 head-advance proof ('each exchange advances the drain head by ≥1') does not transfer to the replay/search machinery, and the replacement proof — with victim order, eligibility, and a monotone measure — is **owed and undischarged** (ADR 0044 §3.4). No claim in this file asserts that the replay/search machinery preserves the drain frontier's advance."
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:189` — "**No deadlock scenario is adopted; the progress argument is owed** (it rides the liveness proof) and **no progress proof is written here**." Same paragraph: "Selection is a **single-cycle combinational selection** ... no arbiter and no busy flag, and no multi-cycle walker state exists."
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:243` — "**Monotone; no deadlock is claimed here beyond the Q15 waiting composition** — the former §20 G-25 head-advance proof does not transfer, and its replacement is undischarged."
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:179` — "**Definitions (proof owed — no proof is claimed here)** ... **The proof of these readings is owed** (it rides the conservation/liveness proof)."
- `LSQv2_Block_Spec.md:104` — "The circular-escape proof is PSQ §3.6's — cited, not re-derived here"; `:667` — "the replay/search liveness proof (PSQ §3.6 home — owed, not asserted here)".
- `LSQv2_Block_Spec.md:703`, `:797` — `g-21` / `test_frontier_monotone.py` "**STATUS: UNMET — the test file does not exist on disk and the six-frontier proof is owed, not discharged**".
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:350`, `:365` — `g-21` "**STATUS: PENDING** ... the file does not exist on disk and the obligation is unmet".

**Why it is a blocker.** The replacement loop is: PSQ-full at STA (`PSQ:189`) → youngest-first victim search → replay-free as mutator 5 (`PSQ:175`) → `psq_resv_ptr` retreat to pre-victim or pre-W, floored at `psq_cmt_ptr` (`PSQ:181`) → self-replay on an empty search → wait arm whose wake is the re-promotion gate → fresh reservation at re-promotion (`Parent §3.6` rules 2/4/6). No monotone measure is defined for this loop; nothing in the text excludes a schedule in which the same waiting store repeatedly self-replays, retreats and re-promotes without any drain pop, permanently holding the ROB head via the amended R1 gate (`Block:65`). Since the spec itself declines to assert progress, **functional correctness (no wedged store) is unestablished** for the core mechanism that replaced the ORB.

**Fix.** Define a monotone measure (e.g. lexicographic `(psq_cmt_ptr, cumulative drained cflows, NSQ head age)`), prove each of the five wait-arm steps either advances it or is bounded by the drain rate, state the victim eligibility order and the empty-search convergence bound, and land both `test_frontier_monotone.py` and a replay-convergence test. Do not close `g-21` until the six-frontier proof exists.

---

### M1 — Frontier count FIVE vs SIX contradicts across 20+ sites, including within single sections

| Site | Says | Site | Says |
|---|---|---|---|
| `Block:58` | six | `Block:103` (I17) | five (enumerates five) |
| `Block:463` | six | `Block:703` | six |
| `Block:730` (§7(d)) | **five**, "canonical symbol set is the **five** names" | `Block:797` | **six** frontiers' proof |
| `Parent:44` (§1.2a) | six, "the table has **six** frontiers" | `Parent:202` (§3.4) | "**The frontier count is FIVE**" |
| `Parent:206` (§3.4) | "**The six frontiers'** prefix walks" | `Parent:208–222` (§3.4 table) | 5 frontier rows |
| `Parent:319` (§6) | five | `Parent:331`, `:352` | five |
| `Parent:360` (§8) | "this file now publishes **five** frontiers, so the obligation's scope is **five**" | `Block:797` | obligation is **six** |
| `PSQ:281` | six | `PSQ:283` | "the three homes carry the same **five** definitions" |
| `PSQ:287`, `:291`, `:302`, `:379` | five | `PSQ:296` | "**a sixth** ... all six published" |
| `TB:155` | "The parent publishes **five** frontiers" | `VSQ:13`, `:25`, `:301` | six |

This is a textbook partial propagation of the 2026-11-04 ruling: ~8 of ~20 required sites were updated. Two consequences are functional, not cosmetic: (i) `Block:730`'s sweep "Pass = 2 spellings per frontier, both listed here" cannot be evaluated for a frontier it does not list; (ii) `Parent:360` narrows `g-21`'s proof scope to five while `Block:797` widens it to six, so the proof obligation's own scope is undetermined. `Parent:202` and `Parent:206` contradict each other four lines apart.

**Fix.** Per-ruling checklist: enumerate every file/section that states a frontier count, a canonical symbol set, a publication row, a test-row enumeration, or the `g-21` scope, and land all of them in one change. Add a CI assertion that the frontier-count token set is globally uniform.

---

### M2 — Gate-2 self-assertions in `Block §7` are contradicted by measurement

- `Block:733` — "(g) dead links: every relative `*.md` link in this file resolves ... **Pass = zero dead links**". Measured: **2 dead links**, at `Block:9` and `Parent:7`. §7 claims "each carries its measured status", but no measured status is attached to (g).
- `Block:726` — "**Citation form (U-T08):** normative text cites by section/symbol, **never by file line number** — line numbers drift with every landing (the `§2:134, Block:709, Block:235, RAW:37/RAR:35, Block:519 and LRQ:679` cites are all repaired or already gone for that reason)." The sentence that declares the rule contains **six** line-number citations, one of which (`LRQ:679`) is out of range, and `:519` is a blank line. This is self-refuting.
- `Block:730` — "(d) frontier spelling: each of the **five** frontiers ... Pass = 2 spellings per frontier". Six is the live count.
- `Block:732` — "(f) gap register ... **no id in this file is open** ... the pass condition is met", against `Block:34` "I8 PENDING; **Gate 2 not green**", `Block:703` "`g-21` STATUS: UNMET", `VSQ:350/:365` "STATUS: PENDING". A reader cannot tell from §7 whether the gate is green.
- `Block:510` — "**0 of the 15** [test-plan files] exist ... This is now a settled deferral, not an open question". Measured: `docs/block_testplan/` holds 4 files, 0 LSQv2-named — the count is accurate, but a "settled deferral" for 15 required test plans is a verification gap, not a pass.
- `Block:646` — of 272 attested test rows, **23 have neither a cite nor an in-file mechanism home**; `Block:905` — "Assumptions register (owed derivations — list only): Three honestly-declared open assumptions, each owed a derivation".

**Fix.** Attach the actual measured value and a PASS/FAIL verdict to each sweep; repair (g) and (d); delete the line-number citations from the sentence that forbids them; split "registered" from "discharged" in (f).

---

### M3 — The credit↔slot conservation law is broken by the accept-release ruling and not reconciled

- `PSQ:171` — "**ADR §20 G-42: credits move with slots — a credit exists iff a slot is free**, so admission never sees returned credits against still-occupied slots"; `PSQ:175` — mutator 3 "+1 per accept-popped entry", mutator 4's increment "FIRES at the marked entry's asynchronous physical free, never at the mark".
- `PSQ:258` (2026-11-04) — "On accept-completion ... **free its credit** ... the slot's `idx` stays reserved until its beat's response drops the outstanding-beat record, so **the slot returns to `psq_free_list` at resp, not at this pop**"; `PSQ:123` — the `outstanding_beats` table holds `PSQSize` records, one per `idx`, "a record stays occupied from its beat's accept until its response drops it ... the slot's `idx` is reusable only after the response".
- Therefore, for the entire accept→response window, a credit exists while its slot is still physically occupied — the stated "iff" is false. `PSQ:189` acknowledges the consequence ("a `write_addr` call can arrive with no free PSQ slot") and routes it into the replay search, but no text re-derives the `PSQCredits = PSQSize + ORBSize` bound for this new regime, limits how many credits can be outstanding beyond physical slots, or reconciles the EORN admission threshold (`PSQ:179`) with it. Worst-case over-admission is now bounded by `outstanding_beats` (`PSQSize` records), not by `ORBSize`.

**Fix.** Restate the invariant as "a credit exists iff a slot is free **or** its beat is accepted but un-responded", explicitly bound the accepted-un-responded population, re-derive the admission/EORN thresholds from that bound, and add a dual-book conservation assertion.

---

### M4 — `resp_pending` is a single bit, but a VSQ entry can have K outstanding beats; no per-entry count exists

- `VSQ:99` — "`entries[i].resp_pending` ... set by the PSQ at first-beat accept; **cleared at last resp** ... cleared when **the last of them** has arrived".
- `Block:593` — "within one VSQ entry up to **K = `DcacheWritePorts`** beats may be in flight simultaneously".
- `PSQ:258` — "each response is looked up by its `idx`, **clears `resp_pending` for the recorded entry**, and drops its table record"; `PSQ:262` — "at resp it looks the `idx` up, **clears `resp_pending` for that entry**, and drops the record"; `PSQ:123` — the table is `idx -> (tid, vsq_id)`, one record per `idx`.
- A set-wide search for `last resp | last of them | resp count | cleared when the last` finds **no per-(tid,vsq_id) outstanding-response counter or "no remaining record for this vsq_id" predicate anywhere**. With K>1, the **first** response clears the bit while siblings remain outstanding, so `resp_frontier` (`PSQ:296`) advances early and the CBO/barrier gates (`PSQ:253`, `:290`, `:292`) fire before all older beat responses have been consumed — a second, independent ordering hole alongside B1.

**Fix.** Add `resp_outstanding_cnt[(tid, vsq_id)]`, or a "no remaining record for this `vsq_id`" query over `outstanding_beats`; clear `resp_pending` only at zero; add a K-beat response test.

---

### M5 — Core structural parameters are unvalued, so the design cannot be sized

| Parameter | Site | State |
|---|---|---|
| `NSQSize` | `Block:212`, `:238`, `:273`, `:290`, `:714`; `Parent:131`, `:249` | "parameter (re-derived)"; "**no number is stated here and none is invented**"; re-derivation owed; `Block:714` config-sweep asserts an equality with no value. |
| `W` (`fu_real_complete vec[W]`) | `Block:349` | "**W is the iq_completion_port_width parameter, value TBD**". |
| `IORN` / `eorn` | `PSQ:121`, `:179` | "The allowance is a parameter ... **no number is stated here**"; "**Definitions (proof owed — no proof is claimed here)**". |
| `L1_HIT_LAT`, `ISS_LAT`, six frontier samplers | `Block:905`; `MergeBuffer:264`; `LoadUnit:217` | "owed derivations — list only"; "stay **annotated as assumed until derived**"; `early + ISS_LAT + 1`. |
| `EpochW` | `Block:164` | "config (`n`); the numeric is fixed by the configuration". |
| `outstanding_beats` bound | `PSQ:123` | `PSQSize` records, but no worst-case in-flight bound stated. |

For a CL model, unbounded `int` is legal. For the hardware-friendliness question this review must answer, these are hard blockers: the NSQ array, completion port, outstanding-beat table, frontier samplers and latency pipeline cannot be sized, and no config-sweep test can be made executable.

**Fix.** Freeze all of the above in `Block §2` (single constant home), state the derivation for `NSQSize` against the commit-pointer release edge, and add a "hardware mapping" appendix with bit widths for every structure.

---

### M6 — Replay victim search and six frontier folds are specified as single-cycle combinational work over up to 512 entries

- `PSQ:189` — "The search **follows as the immediately following step in the same pass** (§4, step 5) and **returns in the same pass** ... the PSQ walks its own chain and retire-mark state in **reverse traversal (youngest-first)** ... **Selection is a single-cycle combinational selection** ... no arbiter and no busy flag, and no multi-cycle walker state exists."
- `PSQ:287` — the frontier-fact walk "examines at most the entries in `[current pointer, first non-advancing entry)` (**≤ `VSQSize`**)", "the walk **terminates in the same pass it starts**".
- `Block:235` — `VSQSize` = 128 / 256 / **512** at VLEN = 128 / 256 / 512.
- `Parent:202` — the frontier folds are "owner-filtered reads of the one shared PSQ — only entries whose owner field equals the frontier's tid contribute".
- `PSQ:281` — six such frontiers.

So one cycle can require up to **6 × 512 owner-filtered prefix evaluations** plus a youngest-first chain walk with a ring-interval mask, `retire mark clear` and `link head non-null` predicates — all combinational. In RTL this is a 512-entry priority encoder chain feeding a wide CAM, with no pipeline register and no stated worst-case latency. This is the single largest hardware-cost/timing problem in the set.

**Fix.** (i) Compute one shared 6-bit "frontier-ready" mask per VSQ entry in a single pass and derive the six pointers with six priority encoders over that same mask; (ii) maintain a precomputed victim-candidate bitmask updated on retire-mark changes so the search becomes one priority encode; (iii) pipeline the search over 2–4 cycles with a bounded FSM, stating worst-case latency, port count and backpressure.

---

### M7 — Line-number citations are stale and violate the set's own U-T08 rule

Mechanical census: **179 `:NNN` tokens**, 39 landing on blank lines, 23 out of range (with false positives from `has_exception:1`, `paddr[27:4]`, `Parameters.scala:904` and `Block §3.1:295`-style section:line forms). Verified genuine stale citations:

- `LRQ:679` at `Block:30` and `Block:726` — `LoadQueueReplay` has **301 lines** (out of range).
- `Block:519` at `Block:726`, `:730`, `:807` — **blank line at HEAD** (the spec itself admits this at `:730`).
- `Block:134`, `Block:62`, `VirtualLoadQueue:188`, `StoreSetCL:66`, `LQSupport:47`/`:51` — blank lines.
- `Parent:25` cited at `Block:334` as binding the parent to a table row; it actually lands on an ADR 0043 bullet.
- `Block:30` explicitly leaves an unresolved citation in place: "`LRQ §3.10` struck (phantom ...) `LRQ :679` not locatable in current text — **no action**."
- `Block:726` declares the rule and breaks it in the same sentence (see M2).

**Fix.** Replace all `:NNN` with section/symbol anchors; add a CI check rejecting `:NNN` in normative text; resolve `Block:30`'s "no action" note.

---

### M8 — "No open items" claims conflict with live PENDING/UNMET flags

- `RAW:237` — "**No open item** — the single entry below is CLOSED"; `VLQ:223` — "No open item remains in this file"; `MergeBuffer:264` — "no open item remains either — **except** the assumed `≤ LoadPorts` return bounds".
- Against `Block:34` — "**I8 PENDING** ... **Gate 2 not green**"; `Block:703`, `:797` — `g-21` **UNMET**; `VSQ:350`, `:365` — `g-21` **PENDING**, "the file does not exist on disk and the obligation is unmet".
- `Parent:339` — "`[g-3]` `NSQSize` numeric value — **RULED by ADR §17** ... **CLOSED**. **SUPERSEDED** as the all-store depth" — while `Parent:249` says "**no number is stated here and none is invented**". A CLOSED tombstone sits over a still-unvalued parameter.
- `Block:732` — "no id in this file is open" vs the same file's `g-21` UNMET.

**Fix.** One consolidated live-status register with a single owner and a single state per id (`OPEN / UNMET / DEFERRED / CLOSED`), referenced (not restated) by every file; purge CLOSED tombstones whose subject is still open.

---

### Minor findings

| ID | Finding | Evidence |
|---|---|---|
| m1 | Live normative text and amendment history are intermixed; 750 struck spans and 2,339 `SUPERSEDED/STRUCK/DELETED/TOMBSTONED/RETIRED/RULED` markers set-wide (`Block`: 145 struck / 388 history markers; `PSQ`: 100 / 251; `VSQ`: 89 / 214). Longest line 9,896 chars (`Parent`), 8,481 (`TB`), 8,161 (`LRQ`); mean ~498 chars/line. Mechanical greps are unreliable and implementer reading load is extreme. | `.workbuddy/tmp/stats.txt` |
| m2 | `Block:212` — "Parameter name coined at Gate 2 — **ADR 0043 names no symbol**": a spec invents an authority-level symbol while the authority order ranks ADR 0043 above it. | `Block:212` |
| m3 | Intra-file contradiction 158 lines apart: `Parent:44` "the table has **six** frontiers" vs `Parent:202` "**The frontier count is FIVE**". | `Parent:44`, `:202` |
| m4 | `TB:155` — "The parent publishes **five** frontiers": the consumer-side injection spec is on the stale count, so its responder/sampler obligations omit the sixth. | `TB:155` |
| m5 | `PSQ:283` — "the three homes carry the same **five** definitions" while `PSQ:296` defines a sixth in the same section. | `PSQ:283`, `:296` |
| m6 | `VSQ:352` still carries "`NSQSize = MaxFlowNum` — 16 parity" inside a "no site here / CLOSED" census row, against `Parent:249`'s STRUCK value. | `VSQ:352`, `Parent:249` |
| m7 | `OrbIdxW` is correctly struck at `Block:154`, but `orb_idx` and ORB residency history remain in live-adjacent text at `StoreUnit:91`, `:157`, `PSQ:270`, `Block:66`; history/normative separation is incomplete. | `Block:154`, `StoreUnit:91` |
| m8 | `Parent:197` publishes `bc_free_sq_entries = min(VSQ_free[tid], free_credits_global)` as "the largest count of further **scalar** stores admissible", but a scalar store reserves `nsLsElem = 2` (`Block:82`) — a 2× over-publish. Declared "early-indication gate only", so minor, but the wording is wrong. | `Parent:197`, `Block:82` |
| m9 | `§7` gates that claim "each carries its measured status" have no measured status attached to (d), (f) or (g). | `Block:726–733` |

---

## 3. Functional correctness assessment

**What is strong.** The mechanism core is unusually well elaborated and most of the classic vacuity traps are explicitly closed:

- `sta_done` M1 conjunct prevents a pre-STA store from vacuously passing `st_addr_ready`/`visibility`/`retire_ready` (`PSQ:289`, `:292`, `:291`).
- BLK-1 placeholder carve-out prevents the ROB head wedging at the first FENCE (`PSQ:291`); G-2 zero-cflow carve-out prevents `drain` wedging (`PSQ:290`); G-12 settled-empty carve-out covers zero-participation uops (`PSQ:298`).
- G-23 birth-0 recycle prevents a recycled VSQ id inheriting `sta_done` (`PSQ:171`).
- G-27 running `avail` + G-28 post-take head priority close dispatch-bundle overdraft and NSQ head starvation (`Block:284`, `Parent §3.6` rule 0).
- G-42 cancel-mark skip prevents frontiers resting on logically dead entries (`PSQ:287`, `Parent §3.4` rows).
- RAW/RAR violation → nuke, StoreSet training, TLBI stale/epoch re-translation, first-fault/`vstart` resume, AMO/SC, CBO-as-store and bank-conflict split are all homed with named invariants and named tests.
- Single-owner credit FF (`PSQ:175`, `Block:728`), explicit port bounds, and "≤1 call per interface per cycle" (`Block §9`) give a clean CL implementation contract.

**What is not established.** All three serious gaps come from the two newest rulings:

1. **B1** — the response-ordering frontier is consumed by CBO/barrier gates but not published; the accept-release ruling depends on it for correctness.
2. **M4** — a single `resp_pending` bit cannot represent K outstanding beats, so even a published `resp_frontier` would advance early.
3. **B3** — deleting the ORB removed the only liveness proof; the replay/search loop (search → self-replay → replay-free → pointer retreat → re-promotion → fresh reservation) has no monotone measure and the spec explicitly declines to assert progress.
4. **M3** — the credit↔slot "iff" invariant is now false and admission is intentionally over-committing physical slots without a re-derived bound.

**Verification is absent.** `src/cpu/pyo3/pymtl3/o3/lsq_v2/` does not exist; `o3-block-tests/LSQv2/` contains exactly one real test (`test_w0_frozen_ports.py`); the spec names **247** distinct `test_*.py` files and **246 do not exist** on disk; `test_frontier_monotone.py` is absent; `docs/block_testplan/` has 4 files and **0** LSQv2-named plans. `Block:34` correctly says "Gate 2 not green".

**Verdict: not functionally correct as specified** — more precisely, *unproven in exactly the three places that matter most, with two concrete ordering holes and one conservation hole*. This is not a claim that the architecture is wrong; it is a claim that its correctness argument currently has a hole where the ORB proof used to be.

---

## 4. Hardware implementation friendliness

**Favourable aspects.** Explicit port ceilings (`write_addr ≤ storeAddrPorts + VStoreAddrPorts` at `PSQ:187`; `DcacheWritePorts`; `LoadPorts = 3`; `StoreInsertPorts = 4`); producer-dedicated STA lanes with no arbitration (`PSQ:187`); aggregated one-per-cycle FreeList confirm (`PSQ:193`); a single global credit FF with no parent copy (`PSQ:175`); monotone prefix walks whose resume state is the pointer itself, so no entry is re-scanned (`PSQ:287`); the per-cflow STA serialization cost is explicitly accepted and quantified ("a store uop occupies its STA pipeline for `psLsElem` cycles," `PSQ:187`).

**Unfavourable aspects.**

| Concern | Magnitude | Site |
|---|---|---|
| Six independent owner-filtered prefix folds | up to 6 × `VSQSize` = **3,072** entry evaluations/cycle at VLEN=512 | `PSQ:281`, `:287`; `Block:235` |
| Replay victim search | youngest-first reverse chain walk + ring-interval mask, **single-cycle combinational, same pass**, no FSM/arbiter | `PSQ:189` |
| `state_nsq` | holds a **full `Instruction` object reference** per entry, no hardware descriptor, unbounded `NSQSize` | `Parent:131`, `:250`; `Block:67` |
| D-Cache beat payload | `data[VLENB]` (16/32/64 B) plus a per-byte `{present, bankaddr}` key set (<= 64 present bits + <= 32 bankaddr bits); the D-Cache read/write data width aligns to `VLEN` (up to 512 bits at VLEN=512) | `PSQ:249`, `:250`; `Block:41` |
| `outstanding_beats` | `PSQSize` records (up to 256), idx-keyed response lookup, associative "last resp" query needed | `PSQ:123`, `:262` |
| Unvalued widths | `NSQSize`, `W`, `IORN/EORN`, `EpochW`, `L1_HIT_LAT`, `ISS_LAT`, six frontier samplers | M5 |
| Completion port | `fu_real_complete vec[W]` with `W` TBD; one call/cycle carrying an unpacked vector | `Block:349` |

**Verdict: CL-model friendly, RTL-hostile in its current form.** The CL conventions (`@update_ff`, `@update_once`, `≤1 call/interface/cycle`, `det=1`, unbounded `int` for `epoch`) are legitimate modelling choices, but no RTL mapping, width freeze, pipeline depth, or CAM/port budget is provided. The two "same-pass / single-cycle combinational" requirements are the critical-path blockers.

---

## 5. Performance and hardware-cost improvement recommendations

Ordered by expected benefit/cost ratio. Numbers use the frozen `Block §2` tier table (VLEN=128/256/512 ⇒ `MaxFlowNum` 16/32/64, `PSQSize` 64/128/256, `VSQSize` 128/256/512, `VLENB` 16/32/64).

1. **One shared frontier-ready mask instead of six folds.** Compute a single 6-bit ready mask per VSQ entry in one owner-filtered pass; derive the six pointers with six priority encoders over the same mask. Cuts CAM/entry reads by ~6×, replaces six wide comparator trees with one 512×6 bitmask plus six encoders, makes `resp_frontier` a derived view (fixing B1 economically), and makes the `g-21` monotonicity proof a property of one mask. Highest benefit, lowest risk.

2. **Precomputed victim-candidate bitmask.** Maintain a bitmask of "retire mark clear ∧ non-null link head ∧ in ring window", updated incrementally as marks change; the PSQ-full search becomes one priority encode rather than a youngest-first reverse chain walk. Removes the single-cycle combinational critical path (`PSQ:189`), supplies the victim order B3's liveness proof needs, and can be optionally pipelined in 2 stages with a stated latency.

3. **Bound `NSQSize` and replace the full `Instruction` reference with a compact replay descriptor.** A fixed-width descriptor `{tid, vsq_id, uop_idx, rob_idx, nsLsElem_precoded, uop_shape, 3×src_reg_id}` is roughly 100 bits; at `NSQSize = 32` that is ~400 B of SRAM, versus an unboundable object-pointer array. `Parent:250` already states register *ids* (not values) are held and values are re-read at replay — so the descriptor is a faithful hardware realization, not a semantic change. Derive `NSQSize` from `PSQSize + ORBSize` and the commit-pointer release edge as `Parent:249` requires.

4. **Compact the D-Cache beat's byte-key set and bound the interface width.** `Block:41` fixes the bank interleave (`line offset = n + VLENB·bankaddr[n]`), so the per-byte `bankaddr` field is derivable from a `VLENB`-bit present mask plus a fixed interleave function rather than carried on every beat. Removing it saves up to 32 bits/beat and the associated wiring (a modest gain). The dominant cost is the `VLEN`-wide data path — up to 512 bits plus a 64-bit present mask at VLEN=512 — which `PSQ:250` explicitly widens from the frozen scalar 64-bit field. Consider a banked half-width or two-cycle beat at VLEN=512 to halve the interface at a bounded throughput cost, and state the resulting `DcacheWritePorts` bandwidth explicitly.

5. **Relax `FlowIssueRate = 1` with a bounded multi-cflow `write_addr` bundle.** Today a maximal vector store occupies the STA pipeline for `psLsElem` cycles — **16 / 32 / 64** at the three VLEN tiers (`PSQ:187`), stalling every younger store. A bounded 4-cflow bundle reduces this to 4 / 8 / 16 cycles. `PSQ:187`'s free-list machinery already supports "one pop per call, ≤ `storeAddrPorts + VStoreAddrPorts` pops/cycle", so the incremental cost is ~4× STA write ports and a wider `do_allocate(count)` — not a new mechanism. This re-litigates §20 M6 (which explicitly chose one slot per call) but the performance win is the largest available in the datapath.

6. **Multi-grant NSQ promotion.** `Parent:247` / W2-T33(a) rule "**one grant per cycle, one VSQ entry per promotion**". When many 2-credit scalar stores park, this serializes promotion regardless of how many credits a drain burst frees. Allowing up to `min(freed_credits/2, N)` grants per cycle with a credit-budget arbiter removes the bottleneck; the skip-empty round-robin already generalizes to it.

7. **Decouple credit return from response.** Either (i) return the credit at **response** (restoring M3's slot↔credit "iff" invariant and eliminating over-admission, at one cycle of credit latency), or (ii) keep accept-return but explicitly bound the accepted-un-responded population and fold it into the EORN threshold. Option (i) is cheaper in proof obligations and removes an entire class of PSQ-full replay traffic — likely a net performance win despite the extra cycle.

8. **Freeze all widths/latencies and add a hardware-mapping appendix.** Prerequisite for any area/timing estimate: `NSQSize`, `W`, `IORN/EORN`, `EpochW`, `L1_HIT_LAT`, `ISS_LAT`, six frontier sampler shapes, `outstanding_beats` bound, `fu_real_complete` port width, `resp_outstanding_cnt` width (M4).

9. **Process fix: per-ruling checklists.** The 2026-11-04 `resp_frontier` ruling landed in ~8 of ~20 required sites (M1/B1); the 2026-11-01 ORB deletion left 513 citations to a nonexistent ADR (B2). Every future ruling should carry an explicit "must appear in files/sections [..]" list, and the landing CI should assert that list. This is the single change that prevents recurrence of the entire blocker class.

10. **Land the four missing executable checks before Gate 2:** `test_frontier_monotone.py` (six-frontier advance/min-rule), `test_resp_frontier_gates.py` (K-beat response ordering), a replay-convergence/liveness test (B3), and a dual-book credit conservation test (M3).

---

## 6. Verification / gate state (measured)

| Check | Result |
|---|---|
| Spec files / bytes / lines | 15 / 2,497,265 / 5,010 |
| Heading structure | Block `§0–§9`; all 14 sub-blocks `§0–§8` (Template Variant B) — **PASS** |
| CRLF / CR / homoglyphs | 15/15 clean — **PASS** |
| Markdown links | `ok=95`, **`dead=2`** — **FAIL** (`Block:9`, `Parent:7`) |
| `§N` section references | 15,111 (heuristic; not individually resolved) |
| `:NNN` line citations | 179 raw; 39 blank-target; 23 out-of-range (incl. false positives) — **FAIL** |
| Frontier count uniformity | FIVE vs SIX at 20+ sites — **FAIL** |
| `resp_frontier` publication | absent from `Parent §3.4` / `§1.3` / `§6` — **FAIL** |
| Named `test_*.py` | 247 distinct; **246 absent on disk**; `test_frontier_monotone.py` absent — **FAIL** |
| CL model | `src/cpu/pyo3/pymtl3/o3/lsq_v2/` — **MISSING** |
| Block tests | `o3-block-tests/LSQv2/`: 1 real test (`test_w0_frozen_ports.py`) |
| Test plans | `docs/block_testplan/`: 4 files, **0** LSQv2-named |
| Open flags | `I8 PENDING`, `Gate 2 not green`, `g-21 UNMET/PENDING`, `NSQSize` re-derivation owed, 3 owed assumptions — **as declared by `Block:34/:703/:905`** |
| Liveness proof | explicitly `owed and undischarged` (`PSQ:270`) — **FAIL** |
| Authority resolution | `ADR 0044` targets nonexistent file; 183 section-form cites unresolvable — **FAIL** |

---

## 7. Recommended remediation order

1. **B2** — restore the authority record (new ADR or ADR 0043 §21), fix the two dead links, resolve the number collision, re-point 513 citations.
2. **B1 + M1** — add the `resp_frontier` publication row/port/test, then land a single per-ruling checklist update that makes the frontier count uniform at all 20+ sites.
3. **B3** — write the monotone-measure liveness proof for the replay/search loop; land `test_frontier_monotone.py` and a replay-convergence test.
4. **M3 + M4** — reconcile credit↔slot conservation with accept-release; add `resp_outstanding_cnt` and K-beat tests.
5. **M2, M5, M7, M8** — re-state §7 sweeps with measured PASS/FAIL, freeze all widths, purge line-number citations, unify the open-item register.
6. **Minor findings** — split history into an appendix, correct the residual counts/wordings, add the U-T08 CI check.
7. **§6 recommendations 1–4** — apply the low-risk hardware-cost wins while the spec is being repaired.
8. **Gate 2** — only after the four executable checks in §5 item 10 exist and pass.

---

## Appendix A — Per-file density / hygiene census

| File | bytes | lines | max line | struck spans | history markers | delegations | owed/PENDING | TBD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `LSQv2_Block_Spec.md` | 448,407 | 909 | 6,378 | 145 | 388 | 76 | 95 | 4 |
| `LSQv2_LQSupport_SubBlock_Spec.md` | 45,386 | 192 | 2,766 | 16 | 43 | 5 | 13 | 0 |
| `LSQv2_LSQParentCL_SubBlock_Spec.md` | 241,269 | 363 | 9,896 | 125 | 255 | 25 | 86 | 4 |
| `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | 70,376 | 214 | 4,451 | 8 | 52 | 9 | 14 | 0 |
| `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | 99,527 | 241 | 3,888 | 13 | 74 | 14 | 29 | 0 |
| `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | 164,876 | 300 | 8,161 | 25 | 169 | 12 | 21 | 0 |
| `LSQv2_LoadUnit_SubBlock_Spec.md` | 177,668 | 339 | 7,491 | 36 | 150 | 10 | 45 | 0 |
| `LSQv2_MergeBuffer_SubBlock_Spec.md` | 168,583 | 281 | 5,371 | 54 | 187 | 11 | 39 | 1 |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | 287,104 | 463 | 7,991 | 100 | 251 | 8 | 45 | 1 |
| `LSQv2_StoreSetCL_SubBlock_Spec.md` | 122,016 | 263 | 3,758 | 11 | 111 | 4 | 16 | 1 |
| `LSQv2_StoreUnit_SubBlock_Spec.md` | 183,897 | 362 | 5,109 | 64 | 205 | 4 | 21 | 0 |
| `LSQv2_TestbenchInjection_Spec.md` | 111,060 | 214 | 8,481 | 21 | 73 | 2 | 8 | 0 |
| `LSQv2_VectorLSQ_SubBlock_Spec.md` | 118,667 | 271 | 3,695 | 14 | 100 | 16 | 23 | 0 |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | 74,896 | 223 | 2,556 | 29 | 67 | 7 | 14 | 0 |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | 183,533 | 375 | 6,120 | 89 | 214 | 30 | 30 | 0 |
| **TOTAL** | **2,497,265** | **5,010** | — | **750** | **2,339** | **233** | **499** | **11** |

`history markers` = occurrences of `SUPERSED|STRUCK|DELETED|TOMBSTONED|RETIRED|RULED`; `delegations` = `cited, not restated|spec home|owner file|cross-ref|home:`; `owed/PENDING` = `owed|undischarged|UNMET|PENDING|re-derived`.

## Appendix B — Primary sources consulted

- All 15 `src/cpu/pyo3/docs/block_spec_cl/LSQv2*.md` (full normative read).
- `src/cpu/pyo3/docs/block_spec_cl/_TEMPLATE_CL_Block_Spec.md` (Variant B: `§6 Test Obligations` / `§8 Open Items`).
- `src/cpu/pyo3/docs/block_spec_cl/DTLBProbeCL_SubBlock_Spec.md` (`translate_result` / `tlb_hint` / `epoch` field order).
- `src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` (status header, 2026-11-01 amendments, §5 SUPERSEDED).
- `src/cpu/pyo3/docs/superpowers/o3_execute/adr/0044-adopt-lsqv2-31-dcache-request-census.md` (header only).
- `src/cpu/pyo3/docs/superpowers/o3_core/adr/0044-atomic-pool-gate-and-raw-sm-edges.md` (header only).
- `src/cpu/pyo3/docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md` (path/authority confirmation only).
- `src/cpu/pyo3/docs/block_testplan/`, `src/cpu/pyo3/pymtl3/o3-block-tests/`, `src/cpu/pyo3/pymtl3/o3/lsq_v2/` (existence/inventory only).
- `src/cpu/pyo3/docs/reviews/` — **filenames enumerated only; no report content read.**

---

*End of report. All findings are traceable to `file:line` evidence at baseline `4d5ae2dde2`.*
