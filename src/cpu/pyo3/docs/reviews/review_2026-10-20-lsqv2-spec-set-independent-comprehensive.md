# LSQv2 Spec-Set Independent Comprehensive Review — consistency · clarity · self-containment · coherence · duplication

**Date:** 2026-10-20 (session opened 2026-10-19 21:59)
**Baseline:** HEAD `ce6fd93f58` (git-verified; `git status` clean at review start)
**Scope:** the 15 `LSQv2_*` specs in `src/cpu/pyo3/docs/block_spec_cl/` + `_TEMPLATE_CL_Block_Spec.md` + ADR 0043 (authority)
**Reviewer:** main agent, directly — **no sub-agent analysis is incorporated** (six parallel units were dispatched at session start under the same independence rule; their reports had not returned when this review was completed directly, per the user's instruction, and nothing from them is used here)

## 0. Independence statement

This review is **independent of all prior reviews**. No file under `src/cpu/pyo3/docs/reviews/` or `docs/reviews/`, no `response_*` / `analysis_*` / `fixlog_*` / `audit_*` / `consolidation_*` / `verification_*` / `lsqv2-*` document, and no `status.md` / `session_log.md` / `CONTEXT.md` was opened. Only filenames were listed where directory contents were needed. The judgment base is: the 15 specs, the template, and ADR 0043 as the ruling authority (with its SUPERSEDED/STRUCK markers respected — only live rulings count).

## 1. Executive summary — answers to the five questions

| Question | Verdict | Basis |
|---|---|---|
| **Consistent?** | **Yes, with 2 major propagation defects** | 4 mechanical gates PASS (below); 2 places where one file lags a later ruling (F1, F2) |
| **Clear?** | **Yes, with 4 minor defects** | No ambiguous normative statement found that changes behavior; F3/F4/F5/F7 are editorial |
| **Self-contained?** | **Yes, with 1 minor defect** | 0/97 dead links; every cross-ref checked resolves; 1 dangling internal reference (F6) |
| **Logically coherent?** | **Yes** | No FSM hole, timing contradiction, or arithmetic error found in any definition home; F1 is an incomplete rule *summary*, not a set-level contradiction |
| **Duplicated / redundant?** | **Restatement is template-mandated, paraphrased, and in agreement** | 0 verbatim table cells across ≥3 files; 6 duplicated sentences (all deliberate); load-bearing copies verified to agree; **1 disagreement (F3)**; 3 reduce-candidates (§4) |

**Verdict:** the set is mechanically consistent and implementation-ready. The residual defects are the class the four gates structurally cannot see — *ruling-propagation and register hygiene*. 8 findings: **2 M, 6 m**. None blocks implementation; F1 is the only one with a correctness-adjacent consequence (an implementer who trusts the Block spec's summary would build a wedge the VSQ spec already describes and avoids).

## 2. Findings

Severity: **B** = blocks correct implementation · **M** = real misimplementation/decay risk · **m** = clarity/hygiene.

| ID | Dim | Sev | Location | Defect | Evidence (abridged; full text at the cited lines) | Fix direction |
|---|---|---|---|---|---|---|
| **F1** | consistency (propagation) | **M** | `LSQv2_Block_Spec.md:550` (§6.2 step 6) + `:812` (§8 M3 row) | The Block's normative statement of the VSQ FREE/DEALLOC advance inputs was never updated with ADR §20 G-42's **third landing** | Block:550 "The advance takes **TWO TRIGGERS** (ADR §20 M3): (a) `uop_drained` … (b) the RETIRE edge …"; VSQ:108 "TWO triggers, ADR §20 M3, **plus §20 G-42's THIRD LANDING the same advance consumes: the cancel-MARKED entry's ASYNCHRONOUS physical free** — without it `state_dealloc_ptr` wedges behind a marked hole"; also VSQ:89 (`state_dealloc_ptr` row) and PSQ §3.7 (async free arm). Block §7's `test_mark_drain.py` row asserts the *behavior* but the *rule* in §6.2/§8 stays at two triggers | Add landing (c) to Block §6.2 step 6 and the §8 M3 row, citing VSQ §3.2 #1a as the mechanism home. *Mitigant already present:* Block:550 names "Mechanism home: VSQ §3.2 #1a" — which is correct — so this is a stale summary in the authority, not a missing rule in the set |
| **F2** | consistency (ADR register) | **M** | ADR 0043 `:3` (Application state) | The open-items list and the landed-list of the **same paragraph** contradict each other on `per-entry retired-state` | ADR:3 "The open items are … **and per-entry retired-state**" vs the same paragraph "Follow-up (2026-10-18): the nine items … are now landed — … **(3) VLQ retired record-only** …". Git: `git log -S 'entries[i].retired'` → the field landed in **`7801354189`**, the same commit that added this paragraph; VSQ §2/§3.2 #1b and VLQ §2 (`entries[i].retired`, record-only) confirm it is landed at HEAD | Strike "per-entry retired-state" from the open list (or mark it landed item (3)). The paragraph self-labels as "a dated snapshot, not a live claim" — a dated snapshot still must not contradict itself internally |
| **F3** | consistency / clarity (register) | m | `LSQv2_MergeBuffer_SubBlock_Spec.md:249` (§8 item 10) | The tombstone quotes post-§20 G-35-struck state as live | MB:249 "(ii) a loser retains `complete_pending`, its `elem_valid` bitmap **and its gathered bytes**" — but MB:96 (§3.2 #3, the live rule) states "**no gathered-data copy exists** — §20 G-35, §2's struck `data_bytes`". The same item also quotes §3.4 #7's "a parked/**failing** uop holds its VLQ entry open" — the "failing" half was narrowed to park-only at MB:212 (§7 Gate-2 table) | Re-word item 10 to "its `elem_valid` bitmap and its fault record (no gathered-data copy exists — §20 G-35)" and quote §3.4 #7's narrowed form |
| **F4** | clarity (token collision) | m | `LSQv2_Block_Spec.md:305` vs `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:39` | `boundary_pos` names two different things | Block:305 — the frozen `ic_squash` port keeps a vestigial third argument `boundary_pos=None` ("the port is UNCHANGED"); VLQ:39 — the callee `cancel_after(tid, boundary_rob_idx, boundary_pos, include_inst)` uses `boundary_pos` as the **live range bound carrying the boundary slot's emitted `lq_snap` frontier**. One token, two quantities, no collision note anywhere | Rename the VLQ callee's parameter to `lq_snap` (or add a one-line collision note at VLQ §1.1); the frozen port's argument stays as-is |
| **F5** | clarity (token dual-role) | m | PSQ `:289` vs StoreUnit `:141` vs Block `:146` | `xlate_epoch` carries two distinct roles and the Block never disambiguates | PSQ:289 — the entry's **stored** `xlate_epoch` is the epoch term of the once-per-`(cflow, epoch)` RAW-fire dedup ("the `xlate_epoch` rewrite above is what makes the rule evaluable from the entry's own state"); StoreUnit:141 — the *consumption-gate* use of the entry's stored `xlate_epoch` is explicitly **struck** ("~~the `xlate_epoch` compare is against the entry's stored `xlate_epoch` (PSQ §2)~~ … a response issued in era N and returning after the mark moved the level to N+1 mismatches and is rejected"); Block:146 (`EpochW` row) and §3.6 name neither the per-entry field nor its role | One sentence in Block §2.1 (or §3.6): the entry-stored `xlate_epoch` is the F1-B re-fire dedup key, never the consumption-gate operand (which is the published level) |
| **F6** | self-containment | m | `LSQv2_TestbenchInjection_Spec.md:186` | Dangling internal reference | "*(The addendum itself is a separately-flagged, not-yet-authored artifact — **see the new inconsistencies below**; …)*" — grep shows the single occurrence of "inconsistenc" in the whole file is this sentence; **no such section exists** | Delete the clause or point it at the actual artifact (the DTLBProbeCL E2 addendum) |
| **F7** | hygiene (homoglyph) | m | `LSQv2_TestbenchInjection_Spec.md:133` | Non-breaking hyphen inside a ruling id | `G<U+2011>L11` uses **U+2011** (NON-BREAKING HYPHEN) where the other 52 occurrences set-wide spell `g-L11` with ASCII `-`; a grep for `g-L11` misses this one | Replace U+2011 with ASCII `-` (and re-run the project's non-ASCII scan) |
| **F8** | consistency (citation drift) | m | `LSQv2_LSQParentCL_SubBlock_Spec.md:291` (§6 `test_wrow_census.py` row) | Stale line-number anchors inside the row that asserts the census/table agreement | The row cites "`W4:58` vs `W4a:79`/`W4b:80`"; the actual lines are **65 / 86 / 87** (uniform +7 drift). The *claim* the row makes is otherwise **verified TRUE**: the table holds exactly 38 unique W-rows (W1a–W1g, W2–W25 incl. W6a/W6b, plus W2a/W18a/W18b/W19b/W4a/W4b), matching the census | Update the three line numbers (or drop them — line anchors into the same file decay by construction) |

**No B findings.** Nothing found contradicts an invariant, a live ADR ruling, or a sibling spec's normative statement at the level that would block a correct implementation.

## 3. Mechanical verification (all reproducible)

Run from `src/cpu/pyo3` unless noted. Python 3.13.12 (managed).

| Check | Result |
|---|---|
| **Gate 1** `tools/diag/open_flag_census.py` | **PASS** — live=0, registered=0, unregistered=0, closed=346, struck=56 |
| **Gate 2** `tools/diag/wrow_census.py` | **PASS** — rows=38, ok=38, mismatch=0, unresolved=0, comparisons=70 (every W-row payload's live backticked identifier set equals its callee port row's) |
| **Gate 3** `tools/diag/homes_dependent_census.py` | **PASS** — clean=139, with-unlisted=0 |
| **Gate 4** `tools/diag/applied_form_census.py` | **PASS** — clean=41, failures=0, unparseable=0 |
| `tools/diag/id_collision_census.py` | **PASS** — ambiguous=0, dangling=0, unprefixed-advisory=1, adr-advisory=19 |
| `tools/diag/transport_census.py` | **UNAVAILABLE** — "cannot import the PyMTL3 model tree (No module named 'pymtl3')"; environment limitation, not a spec defect |
| CRLF hygiene (byte count, 15 files) | **15/15 CRLF=0, lone-CR=0** — Block §7's Hygiene claim holds |
| Dead relative links (97 `](*.md)` targets) | **0 dead** — Block §7 sweep (g) holds |
| Charset scan (non-ASCII beyond typographic/math set) | §, arrows, ∅, ⊆, ∀, Σ, ±, ⊕ only — **plus 1 defect: U+2011 (F7)** |
| Frontier spelling census | `st_addr_ready`: 98 bare + 20 `_frontier` + 6 `_ptr` + 5 `_vec`; the `_ptr`/`_vec`/`st_data_ready_ptr`/`st_data_ready_vec` occurrences are **all confined to strike/register rows** (verified line-by-line) — sweep (d) holds |
| Struck-token census | `has_mask` ×17 (MergeBuffer 15 + Block 2), `rar_reg` ×38, `sq_idxs` ×4 — **all in strike/history/register rows, zero normative uses** — the deletion rulings are cleanly applied |
| W-row census arithmetic | 38 unique rows in the table = the census's claim (32 numbered + 6 suffixed); no bare `W1`/`W6` — verified |

### 3.1 Cross-file seam spot-checks (my own, on top of Gate 2)

| Seam | Producer | Consumer | Result |
|---|---|---|---|
| `write_addr` payload (incl. the `nack:1` third outcome arm, §20 G-31) | StoreUnit §1.2/§3.2 #1a | PSQ §1.1 | **Agree verbatim** — `(tid, vsq_id, nsLsElem, slot: (vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, nack, cbo_class, is_sc))`, one slot per call |
| `store_addr_writeback` | StoreUnit §1.2 / PSQ §3.6/§3.9 | RAW §1.1 | **Agree** — `(tid, stores: [(rob_idx, vsq_id, paddr(line), byte_present, whole_line)] ≤ MaxFlowNum + storeAddrPorts)`, caller defers to the callee's authority |
| `execute_vec_load` (21 fields) | Block §3.5(a) | LoadUnit §1.1 | **Byte-identical** tuple incl. the M4 shape group + g-L15 echoes + `cluster_id`/`iq_local_id` |
| `generation_alloc` | Parent W6a | LRQ §1.1 | **Agree** — per-cflow tuples with the §20 G-34 identity pair; `rar_reg` absent per g-L13 |
| `C_FF` wake formula (g-L11) | Parent §3.4 publication | LRQ §3.2 / Block §0 I17 / §3.6 | **Agree** — `is_not_before(data_ready_frontier, block_ref) ∨ sq_empty`, drain disjunct dropped, fifth-frontier count stated as five in all copies |
| Participation formula (§20 G-13/G-60) | LoadUnit §3.1a #1 (home) | MB §2/§3.2, StoreUnit §3.1a, VectorLSQ §2 | **Agree** — `[vstart, min(vl, vl_eff)) ∩ mask ∩ [uop_idx·(VLEN/SEW), (uop_idx+1)·(VLEN/SEW))`, SEW-unit, instruction-level `vl`/`vstart` |
| Credit four-mutator conservation (§20 M2/G-1) | Block §2.6/§7 | PSQ §3.0/§3.7, Parent §3.2 order 3, StoreUnit §3.2 #1a, TB §4 #4 | **Agree** — three-branch cancel return incl. `psLsElem_latched − k` residual |

## 4. Duplication & redundancy analysis

Framework per the template's own doctrine: a spec must be self-contained and **restate** cross-cutting rulings rather than link them — so duplication is not a defect per se. Classes: **(a)** harmful (copies disagree / no sync note), **(b)** required restatement (flag only on disagreement), **(c)** merge candidate (name the single home).

### 4.1 Verbatim duplication — minimal and intentional

- **0** table cells (80–500 chars) appear verbatim in ≥3 files; **6** long sentences appear in ≥3 files — all deliberate: the §20 G-38 strike phrase ("per-cflow identity is the entry's lq_idx-keyed pass state, not a squash pair") and the **Lemma R/V ring-distance assert** restated in Parent §3.4 / LRQ / PSQ §3.8 with the ADR-mandated "adapted from VSQ §8 `[ring-distance-sizing]`" attribution.
- The set's restatements are **paraphrased with §-citations**, not copy-pasted. That is the healthier profile (copy-paste is the divergence risk), at the cost that each restatement must be individually verified for agreement — done below for every load-bearing one.

### 4.2 Class (b) — required restatements, verified in agreement

Participation formula (§3.1) · the five frontiers' definitions with `sta_done` conjuncts, settled escapes and barrier clauses (Block §3.6 ↔ Parent §3.4 ↔ PSQ §3.8 ↔ consumer rows in LRQ/RAW/StoreSet/LoadUnit) · credit four-mutator conservation · mark-and-drain squash semantics (all 10 children's squash sections) · the nine reader-guard sites (Parent §1.2a ↔ PSQ §3.6 ↔ RAW §0/§6 ↔ RAR §0 negative) · the gate→frontier consumer map (Block §0 I17 ↔ LRQ §3.2 ↔ Parent §3.4) · `(with store bytes) = settled psLsElem > 0` (Block §3.6 ↔ PSQ §3.8 ↔ Parent §3.4) · zero-participation vacuous completion (§15 R2 + §20 G-12: MB §3.2 #1, VLQ §3.2 #2, StoreUnit §3.1a, VSQ §3.2 #1b). **All copies agree** on substance, units, and boundary treatment.

### 4.3 Class (a) — harmful duplication

- **F3** (MergeBuffer §8 item 10) — the only disagreement found: the register quotes struck §20 G-35 state ("gathered bytes") as live, contradicting the file's own §3.2 #3.

### 4.4 Class (c) — merge / reduce candidates

1. **The monotone-prefix-walk discipline is specified three times** — PSQ §3.8's frontier-fact walk, VSQ §3.2 #1a/#1b's retire/dealloc walks, VLQ §3.3's dequeue scan — each with its own per-cycle bound, stop condition and resume state, in each file's own words (the "F-17" bound pattern). They agree, but three hand-written copies of one discipline is future divergence surface. **Proposed home:** one walk-discipline paragraph in Block §3.6 (or §4 Timing), cited by the three.
2. **The P0 staging pattern is implemented twice** — RAW §2's `nuke_pipe.p0[]` (`P0Slots = MaxFlowNum + storeAddrPorts`) and RAR §2's `rar_p0[]` (`RarP0Slots ≥ LoadPorts`), the ADR explicitly calling RAR the "mirror". The semantics differ (capacity, producer), so merging **now** is not recommended; recorded so that a third consumer factors it into LQSupport rather than forking a third copy.
3. **The gate→frontier consumer map appears in LRQ §3.2 (home), Block §0 I17 and Parent §3.4** — three copies of one mapping. Reducible in principle, but each serves a different reader (cause table / invariant set / publication table) and the template mandates self-containment; keep, and rely on the existing sync notes ("cited, not restated here").

### 4.5 Token collisions (one name, two things)

| Token | Meaning 1 | Meaning 2 | Status |
|---|---|---|---|
| `boundary_pos` | frozen `ic_squash` vestigial 3rd arg (`None`) — Block:305 | VLQ `cancel_after`'s live range bound (`lq_snap`) — VLQ:39 | **F4 — unflagged collision** |
| `xlate_epoch` | PSQ entry's F1-B re-fire dedup key — PSQ:289 | struck consumption-gate operand — StoreUnit:141 | **F5 — dual role, Block silent** |
| `data_ready` vs `st_data_ready_vec` | live 5th frontier (VSQ-id prefix pointer, `C_FF` only) | retired per-entry vector | **Well disambiguated** (Block §3.6, Parent §3.4 carry explicit "do not confuse" notes) — positive |
| `scheduled` | LRQ entry bit (set at generation, cleared at s3 fate) | WriteBack's no-pending-WritebackEvent sense | Flagged in ADR §20's NOT-a-dependent notes; no live collision found in the 15 files |
| `g-L11` / `G<U+2011>L11` | ruling id | homoglyph variant (U+2011) | **F7** |

### 4.6 Similar-but-parallel mechanisms — verified legitimately asymmetric (not merge candidates)

Store-side **NSQ park** vs load-side **LRQ-full generation backpressure** (ADR §6a withdrew the VLD-NSQ by ruling); **ORB** (store over-reserve buffer) vs **LRQ** (the load's per-cflow physical structure) — the analogy is stated and the asymmetry is deliberate; **RAW/RAR class-pending** bits (one register, two classes, breaker exempt per §20 G-63 — stated identically in Block §3.6 and Parent §3.5).

## 5. What is solid (do not re-flag)

- **§0 concept/invariant discipline**: every named term has a definition home (Block §0), inherited by explicit inclusion; invariants carry observable checks.
- **Single-source-of-constants doctrine holds**: Block §2 is the one width/capacity home; sub-block specs cite rows (`RarIdxW`, `RawIdxW`, `SSIDW`, `TlbHintW`, `EpochW`, `free_width`, StoreSet's four sizes) rather than redefining; the two "not-LSQv2-owned" declarations (`ROBIdxW`, `SSID`) are explicit and paired.
- **Frontier five-set consistency**: the count "five" and each frontier's exact condition (incl. `sta_done`, settled escape, placeholder carve-outs) agree across Block/Parent/PSQ/LRQ/RAW — the historically most defect-prone area is currently clean.
- **Seam payload agreement**: Gate 2 (70 comparisons) + my 7 spot-checks, zero mismatches.
- **Supersession hygiene**: struck mechanisms (`UnalignQueue`/`xhold`/`paddr2`/`rar_reg`/`has_mask`/`st_data_ready_vec`/`VecUopEntries`/`uops[]`/`line_idx`) survive only as attributed strike notes; the ADR's four ID families (`§10 G-n` / `§14 G-n` / `§20 G-n` / `g-n`) are used unambiguously (id census PASS).
- **Test-obligation depth**: every §6 carries file-level red tests with named negative controls; the two architect-owed items once carried by TB §8 are ruled and tombstoned.

## 6. Limitations

1. `transport_census.py` could not run (no `pymtl3` module in this environment) — the one mechanical gate not independently re-verified here.
2. The v1 `DTLBProbeCL_SubBlock_Spec.md` (the E2 addendum the set depends on) is outside the 15-file scope; TB §8 carries it as a not-yet-authored documentation debt — a set-level dependency worth tracking, not a defect in these 15 files.
3. The review is one reader's full pass over ~5,000 lines of unusually dense prose plus the 0.3 MB ADR; the gates verify structure, not prose quality, so editorial defects of the F3–F8 class may remain beyond those found.
4. Six parallel sub-agent review units were dispatched at session start (same independence rule) but had not returned; nothing from them is incorporated. If they return, their findings should be merged against this report's IDs before any fix wave.

## 7. Recommended fix order

1. **F1** — Block §6.2 step 6 + §8 M3 row: add §20 G-42's third landing (the only finding with a correctness-adjacent consequence).
2. **F2** — ADR Application state: strike/mark `per-entry retired-state` (open-list accuracy is load-bearing for this project's gate discipline).
3. **F3, F8** — register/citation staleness (MergeBuffer §8 #10; Parent §6 line anchors).
4. **F4, F5, F6, F7** — clarity/hygiene (token collisions, dangling ref, homoglyph).

Suggested delivery: one per-ruling checklist pass (each fix names every file it touches), then re-run Gates 1–4 + the CRLF/charset/dead-link scans before any "closed" claim — the same discipline the ADR's closing note rules.

---

*Method note: every finding above cites `file:line` from a direct read of the current tree; the git claim in F2 is reproducible with `git log -S 'entries[i].retired' -- <VSQ/VLQ paths>`; the gate results are reproducible with the five `tools/diag/` scripts named in §3.*
