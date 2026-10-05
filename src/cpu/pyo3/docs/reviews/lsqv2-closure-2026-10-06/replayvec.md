# Replay + VectorLSQ — LSQv2 review vs ADR 0043 (HEAD = 343ccf84b6+)

Reviewer: parallel spec reviewer #10 (assignment: the replay engine + the vector LSQ).
Mode: DOCS-ONLY. No repository file was modified; no test was run.
Authority read in full before any finding: `.qoder/skills/pyo3-debug/IMPORTANT.md` (spec-first iron rule,
ADR-supersession rules) and ADR 0043 §1–§13 (all 13 sections, incl. §12 R1–R4 and §13 R5/R6 + the R1
amendment + the ORB liveness invariant).

**Counts: 6 H · 14 M · 11 L = 31 findings.**

---

## 0. Coverage — files read with line counts; what I did NOT cover

### Assigned files (read in full, every line)

| File | Lines | Read |
|---|---|---|
| `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md` | 217 | full (§0–§8) |
| `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md` | 205 | full (§0–§8) |

### Authority / cross-reference files read (in full, or in the sections my two files cite)

| File | Extent read |
|---|---|
| `.../superpowers/o3_execute/adr/0043-...md` | **all 161 lines** (§1–§13, Consequences, Rejected alternatives) |
| `.qoder/skills/pyo3-debug/IMPORTANT.md` | all 161 lines |
| `LSQv2_Block_Spec.md` (573) | §0 (all concept rows + I1–I19), §1:103 (cause glossary), §2/§2.1–§2.6, §3.5(a)/(b)/(c), §3.6, §3.7, §4 rows 1–15, §6.3–§6.7 |
| `LSQv2_LoadUnit_SubBlock_Spec.md` (281) | header, §0, §1.0/§1.1/§1.2/§1.3, §2, §3.1a, §3.1–§3.10, §4 (lines 1–220) |
| `LSQv2_StoreUnit_SubBlock_Spec.md` (266) | §0, §1.1/§1.2, §2, §3.1a, §3.2, §3.3, §3.5, §3.6, §3.7, §7, §8 ([g-15]/[g-19b]) |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (277) | §0, §1.2, §3.3, §3.4, §3.5, §3.6, §3.8, §4, §5, §6, §8 |
| `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (170) | header, §0, §1.1/§1.2, §2, §3.1–§3.3, §4, §5, §6, §7 |
| `LSQv2_LoadQueueRAR_SubBlock_Spec.md` (164) | header, §0, §1.2, §2, §3.1–§3.5, §6, §7 |
| `LSQv2_MergeBuffer_SubBlock_Spec.md` (184) | header, §0, §1.1/§1.2, §2, §3.1–§3.5, §5, §6, §7, §8 |
| `LSQv2_LSQParentCL_SubBlock_Spec.md` (226) | §1.2 W1–W18 (all rows), the §1.2a mesh rows my files cite, §2 (`state_nsq`, `state_tlb_walk_epoch`, the deleted `state_psq_credits`), §3.1 #2, §3.4 publication table, §3.6 NSQ, §6, §7 |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (232) | §0 (R1-amended, R4, I18 barrier), §2, §3.2, §3.3, §3.6, §6, §7 |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (191) | §3.2/§3.3 (`ld_wb_ptr`, the per-uop mark) |
| `LSQv2_StoreSetCL_SubBlock_Spec.md` (181) | header, §0, §1.1 (`check_inst`/`alloc_store`/`updateLFST`/`mdp_wakeup`), §2, §3.1/§3.3, §5, §6 |
| `reviews/audit_2026-10-04-gate2-consolidated.md` | the g-5/g-6 and g-V1…g-V9 rows |
| `reviews/audit_2026-10-04-gate2-V-vector.md` (65) | all 20 V rows + all 9 gap rows |
| `reviews/fixlog_2026-10-05-gateABC-V-vector.md` (71) | full |
| `reviews/fixlog_2026-10-05-R5R6.md` (168) | full (esp. §5 = LRQ, §6 = VectorLSQ, "NEW inconsistencies") |
| `reviews/fixlog_2026-10-05-gateABC-block.md`, `...-consolidated.md` | the `field_idx`/`chunk_idx` and `SEGMENT` rows |
| `reviews/review_2026-10-05-lsq-v2-gate2-cflow-spec-fidelity.md` | the "GENUINELY SILENT" gap-verification line |

### What I did NOT cover

- The remaining LSQv2 specs beyond the sections my two files cite (LQSupport, TestbenchInjection) — read
  only where a cross-reference forced it (LQSupport §1.1 FreeList is cited by LRQ §0/§2; I verified the
  citation resolves, not the FreeList semantics).
- Code (`pymtl3/o3/lsq_v2/*.py`), test plans (`docs/block_testplan/`), the three plan-sets beyond the ADR's
  own citations of them, `CONTEXT.md` beyond confirming the ADR's term records exist.
- The scalar-only mechanisms my two files only cross-reference (UnalignQueue, AMO C-2/C-3/C-6…C-10,
  fence/aq-rl placeholders, `fence.i`, snapshot recovery) — verified as *cross-references that resolve*,
  not audited on their own terms.
- The other reviewers' assigned families. Cross-spec items are listed in §4 for routing, not reported as
  findings against their files.

**Tooling note (per the assignment's caveat).** UNC-path `grep`/`Read` did fail silently and with `EIO`
during this review (`Read` on `IMPORTANT.md` and on `LSQv2_VectorLSQ_SubBlock_Spec.md` returned `EIO`; a
`wsl.exe -- grep -n "one-hot|tlb_walk_done|…"` returned exit 1 / partial hits for strings I had already
seen). Every null result below was re-run against a known-present string, and all searches were ultimately
performed against a local NTFS copy of the tree so the `Grep` tool operated on real files. **No finding in
this report rests on a single UNC-path search.**

---

## 1. Fidelity matrix

Verdicts: **F** = Faithful · **P** = Partial · **M** = Missing · **C** = Contradicts · **n/a**.

### 1a. ADR 0043 §1–§11 rulings in scope

| Ruling | Spec locations (file:§:line) | Verdict | Note |
|---|---|---|---|
| §1 split hierarchy; cflow = line-membership coalescing; banks = VLENB; one beat/cflow; bank conflict splits; `cflow_count ≤ issued flows ≤ nsLsElem` | Vec §0:17, §2:83, §3.2 #2:103, §3.3 #2:110, §3.4:116–124; Block §0 Cflow row | **P** | Stated and correctly **delegated** to StoreUnit/LoadUnit §3.1a (M2 / Block §4 row 13). The bound is falsified by the `UNIT_STRIDE_WHOLE` 8-B slice model → **RVV-18** |
| §1 load side symmetric (one translation + one beat/cflow; a 64 B line never crosses a 4 K page; return beat scatters via the reverse bank map) | Vec §3.2 #2:103; LRQ §1.3:63, §3.4:139 | **F** | all three clauses present verbatim in Vec §3.2 #2 |
| §1 operand delivery (B-6): `base_vaddr`, `stride` (signed), `idx_operand[≤VLEN]`, `vma_mask[VLEN]` beside `old_vd`; ReadOperand Phase A; VectorLSQ never reads a register; dispatch carries only the reservation | Vec §0:23, §1.1:47–48, §3.4:120–121, §5:151 | **F** | all four fields on both ports; Q-2 asserts in §6 `test_mode_strided.py`/`test_mode_indexed.py` |
| §1 V8 — all four addressing modes normative | Vec §0:20, §3.4:116–122, §6:159–162 | **F** | unit-stride (per-element + whole-chunk), strided, indexed, segment each have a formula row + a test file |
| §1 replay re-translates/re-queries from the LRQ entry's **stored resolved address**; the operand group is never re-read | LRQ §0:28, §1.3:63, §2:80, §3.1 #2:102, §3.4:139, §3.6:147, §6:196; Vec §0:23, §3.2 #3:104 | **F** | `resolved_addr := VA + line PA + bank_map` reconciles ADR §1 ("line + bank map") with ADR §13 ("stored VA"); the M3 note is present and correct. **But** the nuke-repair instance is impossible → **RVV-01** |
| §2 PSQ free-list, dispatch reservation, STA-time release `free += nsLsElem − psLsElem` | Vec §0:16, §2:83, §3.1 #2:96, §3.3 #2:110 | **F** | release attributed to the PSQ's `free_credits` (R2) |
| §2 masked-off/skipped flows allocate **nothing**; Q-2(b) marker bundle retired; born-`vec_inactive` deleted | Vec §0:16, §2:83, §3.1 #4:98, §4 #1:138, §7:177 | **F** | both retired mechanisms named in the §7 strike list |
| §2 load-side symmetry (a masked-off flow generates no cflow and no LRQ entry; MB bytes via the exec-context call; completion = `[vstart, min(vl,vl_eff)) ∩ mask`) | Vec §2:83, §3.1 #4:98 | **F** | participation interval stated exactly; `vl_eff` timing nit → **RVV-29** |
| §2 B-5 `dest_vec_reg` rides `alloc_slot`; `reg_offset` retired by construction | Vec §1.2:55, §2:70, §7:177 | **P** | rule stated, but **no input to VectorLSQ carries `dest_vec_reg`** → **RVV-09** |
| §2 B-9 STD pacing `VStoreDataPorts` + Block §2 bound `VStdEntries` | Vec §0:22, §0:25; Block §2.2/§2.3 | **F** | both parameters exist in Block §2 |
| §2 B-10 uop table bounded by a Block §2 parameter; admission folded into the W1 echo; **frees at loop-end ∧ all-STA-acked** | Vec §0:28, §2:70, §3.1 #3:97, §3.3 #3:111, §7:189, §8 #2:198; Block §2.2 `VecUopEntries`, §2.6 | **P** | `VecUopEntries` exists; admission folded. The ADR's literal free condition is **struck and replaced** (C1-2, recorded, Block §2.6 agrees) — defensible, but the replacement is defective → **RVV-07**; the LOAD-side free is undefined → **RVV-17** |
| §2a drain in VSQ program order; K = `DcacheWritePorts` beats/VSQ entry | Vec §4 #6:143 | **F** | |
| §3/§4 VSQ-id age matrix; uniform line+bitmap key; intra-uop guard; `C_SMF` on uncovered, **wake on promote-or-drain** | Vec §4 #7:144; LRQ §3.2:126 | **C** | the promote half's producer `promoted(block_ref)` exists in **no** spec → **RVV-03** |
| §6 NSQ vector-only; park on credit shortfall; VSQ-order promotion; STA+STD promote together; **VLD-NSQ withdrawn**; dispatch backpressure = VSQ full ∨ NSQ full | Vec §0:16, §3.1 #2:96; LRQ §0:20, §5:179 | **P** | park + admission conjunction stated; owner unambiguous (parent; Block §2.2/§3.6/§4 row 3); VLD-NSQ withdrawn in both files and survives nowhere. The **promotion rule** and the **backpressure equation** are never stated in VectorLSQ (only cross-ref'd), and **StoreUnit has zero NSQ mentions** — the STA-half handshake has no StoreUnit end (route §4 #14) |
| §6a VLQ per-uop / LRQ per-cflow; **replay reuses the same entry with a cause code** | LRQ §0:13, §1.1:36, §2:77–91, §3.1:99–104, §6:192 | **F** | R3-exact: "never a second slot, never a first one"; `sched_index` reuse; `cause`/`block_ref` rewrite |
| §6a **LRQ-full stalls cflow generation at the source**; no load-side NSQ/ORB | LRQ intro:16, §0:20, §1.1:38, §3.8:155, §5:179; Vec §3.2 #2:103 | **F** | |
| §6a **no-cycle argument** (a stalled generator holds no LRQ entry and blocks no wake producer) | LRQ §0:20, §3.8:155, §6:202 | **F** | verbatim twice + a stress-test obligation |
| §6a the replay path cannot be blocked by LRQ-full (a replaying cflow already holds its entry) | LRQ §3.1 #2:102, §3.3:135 | **P** | true **by construction** (the candidate predicate has no `free_count` term; LoadUnit §1.0 row 2 outranks rows 3–4) but **never stated as a sentence** in either file. Recommend one line in §3.3/§3.8 (clarity only) |
| §6a MDP/ordering gates per-uop (`ss_dep`/`C_MA` with `block_ref` = the predicted VSQ entry, `C_SO`, `C_ST`) | Vec §3.2 #2:103; LRQ §0:25, §3.2:124–127 | **P** | rule stated on both sides; **the vector carrier of `ss_dep` does not exist** → **RVV-10** |
| §6a load commit mirrors R1–R3; MergeBuffer unchanged in shape | Vec §3.6:134, §4 #2:139 | **F** | |
| §7 vector unaligned **raises**; UnalignQueue scalar-only; F-61/F-62 superseded | Vec §0:19 (B-16), §3.4 (no merge/split path), §7:177 | **F** | no vector misalignment merge/split path survives in VectorLSQ; raise site = LoadUnit §3.1 #5 / StoreUnit §3.1 #2c. Whole-chunk alignment ambiguity → **RVV-18** |
| §7a `nsLsElem`/`psLsElem` naming | Vec §0:16–18, §2:73, §3.1, §3.3 #2 | **F** | no live `numLsElem` anywhere in VectorLSQ (grep-verified) |
| §8 D-1=B ⇒ per-uop key; vstart three-case; R3 post-vstart cancel | Vec §0:28, §2:70, §3.1 #3:97, §3.5 #1:128, §3.5 #3:130, §4 #3:140, §6:166/169 | **P** | keys on `uop_id`; three cases; R3 cross-ref'd. The `uop_id` **definition** differs from ADR §8's literal `(rob_idx, uopIdx)` and from Block §0's Uop row → **RVV-28** |
| §9 vector stores DO get LFST entries, **CSR-gated**, **per-uop**; vector-load SSIT at instruction PC | Vec §5:150; StoreSetCL §0:20, §1.1:44, §6:156 | **F** | per-uop, never per-cflow, with the SSIT-thrash rationale; performance-only + RAW backstop |
| §10 VSQ-id ordering frontiers; `is_not_before(frontier, sq_snap)`; three frontiers published by the parent | LRQ §0:24 (I17), §1.2:46–53, §3.2:122–129 | **F** | every wake uses `is_not_before` over VSQ ids; no PSQ position is used as an age |
| §10 AMO-DRAIN rides `C_ST`, held until `drain_frontier ≥ sq_snap` | LRQ §3.2:125, §6:194 | **F** | |
| §11 TLBI stale-on-entry + epoch; `tlb_walk_done` epoch pulse re-arms re-translation | LRQ §2:87, §3.6:147, §6:199 | **C** | mechanism right, **wake wrong-typed** (`tlb_hint_id ∈ tlb_walk_done` vs the parent's monotone epoch LEVEL) → **RVV-02**; `tlbi_inv` is not a declared port → **RVV-11** |
| §11 cflow translate **Nack = entry-driven retry** (closes B-7); the entry is the retry producer; IQ re-issue rejected | Vec §3.3 #4:112, §5:148, §7:177 | **F** (store side) | unambiguous: the PSQ/ORB entry is the producer, "A Nacked cflow never re-enters this block", IQ re-issue recorded as retired. VectorLSQ does **not** make the uop record the producer |
| §11 same, load side | LRQ §3.6 (TLBI shape only) | **M** (ADR-silent) | the load side has **no Nack cause and no Nack text**: LoadUnit §3.2's `translate_result` is a 3-way hit/fault/**miss**; ADR §11's Nack bullet names only PSQ/ORB → **RVV-31(b)** (gap, correctly *not* invented) |
| §11 `fu_early_complete` entry-deduped compensation (Q36/SG-6) | LRQ §2:88, §3.7:151, §6:200 | **P** | rule faithful (one per early, replays don't re-early, NC never probes) but the bit's **setter/clearer port does not exist** → **RVV-12** |
| §11 credit-metered sizing: `PSQCredits = PSQ+ORB ≥ MaxFlowNum`; `LRQ ≥ MaxFlowNum`; `MaxFlowNum = VLEN/8`; worst-case cflows/uop = the flow count | Vec §0:17, §2:73; LRQ §0:22, §3.8:155 | **F** | both files state the per-uop reading; Vec §0 states "worst-case cflows per uop = the flow count (the dispatch reservation stays a true upper bound)" |
| §11 parent publication table (`rob_head`, `tlb_walk_done`, `mb_free_count`; `st_data_ready_vec` RETIRED) | LRQ §1.2:49–54 | **F** | `rob_head` → `C_SO`; the retirement is struck-with-note and the orphaned `C_FF` key is flagged **[g-L11]** rather than invented; `sq_empty` correctly attributed to the **parent** (M5) — though absent from Block §3.6's own listing (route §4 #5) |
| §11 exec-context call ratified (B-4, `vec_exec_context(tid, mb_index, vma_mask, old_vd)`) | Vec §1.2:56, §3.2 #1:102, §5:151, §6:165, §7:187 | **F** | **one producer** = the parent's W2a row (verified: LSQParentCL §1.2 W2a:53 exists); VectorLSQ asserts it does not double-fire and pins that in `test_exec_context.py` |
| §11 Q40 per-uop `create_vec_load` (uop k's bitmap fills); per-uop-destination scoreboard ready-bit; vstart-resume uops below vstart re-issue with no-access semantics | Vec §0:25, §3.6:134, §4 #2:139, §3.5 #3:130 | **F** | producer correctly named as the MergeBuffer, not VectorLSQ. **[g-V6]** (re-write vs skip) remains **OPEN** — carried by MergeBuffer §3.5/§8 #1 only; VectorLSQ §8 does not list it → **RVV-30** |

### 1b. ADR 0043 §12 (R1–R4)

| Ruling | Spec locations | Verdict | Note |
|---|---|---|---|
| **R1** `sq_snap` = pre-own-reserve VSQ id; the AMO-DRAIN cycle broken with no new term | LRQ §3.2 `C_ST`:125, §6:194 | **F** | "sampled **pre-own-reserve**, ADR 0043 §12 R1 — so an AMO's own SQ half at `vsq_id ≥ sq_snap` never blocks its own load half" |
| **R2** the PSQ owns `PSQCredits`; the parent reads it | Vec §3.3 #2:110 | **F** | "**from the PSQ's `free_credits`** — the single counter, Block §2.2/ADR 0043 §12 R2" |
| **R3** LRQ entries allocate at GENERATION; the s3 `enqueue` is the replay re-enqueue ONLY (cause/`block_ref` rewrite, `sched_index` reuse, **never a second slot**); the "FreeList empty at s3 ⇒ hard raise" moves to generation; the multi-generator race closes with `free_count ≥ k` (k ≤ `LoadPorts`) + an atomic combined prealloc | LRQ §0:27, §1.1:36–38, §2:77/91, §3.1:97–104, §3.8:155, §4:163–165/173, §6:192–193, §7:208/211 | **P** | **every R3 element is present and correct**: birth at generation, s3 = fate edge only, `sched_index` reuse, cause/`block_ref` rewrite, "never a second slot, never a first one", the s3 hard raise explicitly struck and moved to generation, `free_count ≥ k` + "atomic and combined" + the C1-4 race rationale + a dedicated race test. **Two defects**: the birth payload requires s1/s2 products at an s0 edge (**RVV-05**), and the birth leaves the entry *selectable* during its own first pass (**RVV-06**). `k ≤ LoadPorts` also needs an unstated vector emission rate (**RVV-23**) |
| **R4** VSQ RETIRE vs FREE/DEALLOC | n/a for both files | **n/a** | Vec §4 #6 cross-refs VSQ-ordered drain correctly |

### 1c. ADR 0043 §13 (R5, the R1 amendment, the row-6b strike, R6, the liveness invariant)

| Ruling | Spec locations | Verdict | Note |
|---|---|---|---|
| **R5** the visibility condition is the RAW registration/release key and **subsumes addr-ready** | LRQ header:9, §1.2:46/48/52, §3.2 `C_RAW`:129, §3.2a:106–116, §3.3:135, §3.8:157, §4:169, §6:198, §7:211 | **P** | the re-scope is thorough and the soundness argument recorded. **But** §1.2's absolute disclaimer ("**No LRQ entry is held on it and no re-issue rides it**") collides with §3.2's `C_SMF` promote half, which is exactly an entry held on a promote event with a re-issue riding it → **RVV-03** |
| R5 — a separate addr-ready cause/wake where one condition suffices must be struck or reconciled | LRQ §1.2:46, §3.2:124 | **F** | reconciled explicitly: "**No longer a `C_RAW` key** (§13 R5: `C_RAW`'s second disjunct re-keyed to the `visibility` frontier)". `C_MA` legitimately keeps `st_addr_ready` because ADR §11/Q21 rules it — not a residual |
| R5 — **the row-6b visibility park is STRUCK**, replaced by RAW nuke + replay; the Replay spec is the stated destination of that repair path | LRQ §3.2a:106–116, §3.3:135, §4:169, §6:198, §7:211 | **C** | the strike is complete and LoadUnit §3.4 row 6b agrees — but the **replacement repair path is impossible**: §3.2a bullet 2 frees the entry at completion, §3.5 frees it again on the squash, and bullet 3 / §1.2 / §4 / §6 then replay "from its entry's stored `resolved_addr`" → **RVV-01** |
| R5 — VA (nuke-replay) vs resolved address (normal replay) consistency | LRQ §0:28, §2:80, §3.2a:108/113, §1.2:48 | **F** (caveat) | reconciled by defining `resolved_addr := VA + line PA + bank_map` with the M3 note, so "stored VA" ⊂ "stored resolved address". Not a finding. The caveat is RVV-01 (the object does not survive the squash) |
| **R1 amended** — a store retires only when PSQ-resident ∧ RAW-check-complete; an ORB-resident store holds the ROB head; **no separate load retire-gate** | LRQ §3.2a:108/110, §3.8:157, §4:169 | **F** | correctly attributed to VSQ §3.2 / PSQ §3.4 / Block I18 and described as "a producer outside the LRQ" |
| §13 ORB liveness invariant (no D-Cache interface; promote-oldest/evict-youngest; monotone, no deadlock) | LRQ §3.8:157 (by reference) | **F** | LRQ leans on it correctly ("driven by PSQ drain progress"); the invariant's home is PSQ §3.5/§3.6, which states it |
| **R6** `vecMode = SEGMENT ∧ nf = 0` is a **hard-raise** at VectorLSQ **§3.1 #1**; Spike evidence (`nf = v_nf()+1`); segment-ness derived from `nf ≠ 0`; the "nf=0 is the normal non-segment flag" clarification present | Vec §2:85–89, §3.1 #1:95, §6:171, §7:193, §8 #8:204 | **F** | **fully compliant.** The assert is in §3.1 #1's contract-assertion list, worded "**HARD RAISE**" (not a clamp, not a silent re-classification to `UNIT_STRIDE`); the Spike rationale (`vle32_v.h`, `VI_LD(0, (i*nf+fn), …)`, `nf = v_nf()+1`) is quoted; §2 **and** §8 #8 carry the clarification that `nf = 0` alone on a non-segment mode is the **normal** encoding and must be accepted (`test_nf_encoding.py` asserts the negative case too); §7 strikes the prior "neutral pending ruling" posture with its replacement |

### 1d. Replay cause set — every cause's wake producer, named in the spec that owns it

| Cause | LRQ §3.2 wake (line) | Producer + owning spec | Verdict |
|---|---|---|---|
| `C_FF` | `is_not_before(drain, block_ref) ∨ sq_empty` (122) | `drain` + `sq_empty` — parent §3.4 (both published). PSQ §1.2:53 **additionally** attributes an `entry_ctrl(entry_id)` "C_FF per-entry wake poll" to the LRQ, which LRQ §1.2 has no row for | **P** → RVV-15; the key itself is ADR-silent and correctly flagged **[g-L11]** (§8:215) |
| `C_TM` | `tlb_hint_id ∈ tlb_walk_done` (123) | parent W16:67 / §2:86 / §3.4:43 publishes `tlb_walk_done[tid]` as a **monotone epoch LEVEL** ("latch the epoch at mark time and re-arm on `≠`") — **no id set exists** | **C** → **RVV-02 (H)** |
| `C_MA` | `is_not_before(st_addr_ready, block_ref) ∨ mdp_wakeup-hit ∨ sq_empty` (124) | `st_addr_ready` parent §3.4; `mdp_wakeup(tid, sq_idxs ≤ DependentBroadcastWidth)` StoreSetCL §1.1:53/§3.3:106, parent W14:65 — payload matches LRQ §1.1:40 exactly | **F** |
| `C_ST` | `is_not_before(drain, uop.sq_snap) ∨ sq_empty` (125) | parent §3.4; `block_ref` reconciled to `uop.sq_snap` (the Q1 note) | **F** |
| `C_SMF` | `is_not_before(drain, block_ref) ∨ promoted(block_ref)` (126) | `drain` OK. **`promoted()` exists in no spec** — not in LRQ §1.2, not in Block §3.6, not in parent §3.4. PSQ §3.3:136 and §5:224 rule "**there is no separate promote port** … both release events surface through the `visibility`/`drain` frontier facts" | **C** → **RVV-03 (H)** |
| `C_SO` | `uop.rob_idx == rob_head` (127) | `rob_head` published — Block §3.6, parent §3.4 | **F** |
| `C_RAR` | `¬rar_full ∨ ¬is_after(uop.lq_idx, ld_wb_ptr)` (128) | RAR §3.5 exports both inputs verbatim ("The wake evaluation is LRQ-side (LRQ §3); RAR exports the two inputs"); `ld_wb_ptr` from VLQ | **F** |
| `C_RAW` | `¬raw_full ∨ is_not_before(visibility, uop.sq_snap)` (129) | RAW §3.1 #4 + parent §3.4 `visibility_frontier` | **F** |
| D-Cache Nack/miss | **no cause by design** (LRQ §0:23, §5:184) | LoadUnit §3.4 row 5 **park** (§3.5) | **F**-by-ruling, but the park is an unbounded non-cause wait that LRQ §3.8/§5's "no `specialMode`" claim does not cover → **RVV-20** |
| fault / vleff | no cause (LoadUnit §3.4 row 2 completes-with-exception; vector → `flow_fault` to the MB) | MergeBuffer §3.4 (V16) | **F** |

### 1e. Open gaps — resolved / contradicted / left open by my two files

| Gap | Status in my two files |
|---|---|
| **g-5** cflow beat payload vs the frozen 64-bit data port | **OPEN — untouched.** Flagged at Block §2.1's `ElemDataW` row. Neither file resolves or contradicts it: LRQ's `reissue_out` (§1.3:63) carries no data, and Vec §3.4:124 only says the **MergeBuffer** beat carries a byte-key set (an internal MB interface, not the frozen D-Cache port). **Additional observation:** g-5's Block text names only the *store* request; the **load** twin is flagged nowhere — LoadUnit §1.2's `dcache_load_pa_req` says "one beat per cflow" and W11's `LoadDCacheResp` is the same frozen 64-bit surface, so a `VLENB`-byte return beat is equally unwireable. Routing item §4 #13. Not a finding against my files (both are silent, and silence is the flagged state) |
| **g-6** UnalignQueue high-side `memoryType` | **n/a / OPEN elsewhere.** Scalar-only (ADR §7); neither file mentions the UnalignQueue. Owned by StoreUnit §3.6 #2 |
| **g-V1** load-record free condition | **OPEN, correctly flagged** — Vec §3.2 #4:105 + §8 #1:197 ("flagged, not invented"). Elevated to M because `VecUopEntries = 8` makes it liveness-blocking → **RVV-17** |
| **g-V2** uop-record free-condition wording | **CLOSED by the spec** (Vec §3.3 #3, §8 #2:198) — but the closed form is defective → **RVV-07** |
| **g-V3** `VecUopEntries` sizing | **OPEN, correctly flagged** — Vec §8 #3:199 |
| **g-V4** STA-ack / STD-trigger notification surface | **OPEN, correctly flagged** — Vec §1.3:64, §3.3 #3:111, §8 #4:200 |
| **g-V5** W2 → STA/LDU operand transport | **OPEN (residual), correctly re-scoped** — Vec §8 #5:201 records the M18 correction and states the residual is cross-family |
| **g-V6** Q40 re-write-vs-skip | **OPEN — and invisible from my files.** Carried only by MergeBuffer §3.5:116 / §8 #1:179. Vec §3.6:134 states the Q40 fire and §3.5 #3:130 the no-access re-issue, but **Vec §8 does not list g-V6**. Neither resolved nor contradicted → **RVV-30** |
| **g-V7** whole-chunk × first-fault | **OPEN — and invisible from my files.** Carried only by MergeBuffer §5:133 / §8 #2:180, yet the whole-chunk **flow model** it depends on is Vec §2:78 / §3.4:119. Vec §8 does not list it → **RVV-18 / RVV-30** |
| **g-V8** `seqnum` producer on `create_vec_load` | **OPEN — and the presumed carrier lacks the field.** MergeBuffer §8 #3:181 presumes "the dispatch pass-through on `alloc_slot`"; Vec §1.2:55's `alloc_slot` payload (mirrored verbatim by MB §1.1:44) has **no `seqnum` field**. Vec §8 does not list it → **RVV-30** |
| **g-V9** multi-uop `vl_new` carrier | **OPEN, MergeBuffer's** — neither file touches `vl_new`. Vec §2's record has no `vl_eff`/`vl_new` field, consistent with the gap being open |
| **g-L11** `C_FF` wake key after `st_data_ready_vec`'s retirement | **OPEN, correctly flagged** — LRQ §3.2:122 + §8:215, with the g-11/g-L11 ID-collision note. Conservative drain-keyed reading; explicitly "do not tune without a ruling" |
| **g-L12** LRQ entry field set beyond the ruled minimum | **CLOSED by the spec** — LRQ §2:81 states the stored-minimum form (`mb_index` + `bank_map`) and §8:216 records that this resolves the former §2-vs-§8 self-contradiction; the residual (a stored element-key set) stays flagged |
| **g-1** `FlowIssueRate` | **OPEN, correctly flagged** — Vec §0:22, LRQ §8:217 (with the cross-ref note); Block §2.3 retains the knob with the gap note |

---

## 2. Findings

### H — correctness / coherence defects

---

#### RVV-01 (H) — The R5 nuke-repair path replays from an LRQ entry that the same section has already freed twice
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.2a:112–113 (also §1.2:48, §4:169, §6:198) vs §3.5:143
ADR ref: §13 R5 ("the load replays from its LRQ entry's stored VA"); §6a; Block I14/I18

> §3.2a:112 — "a pass that would formerly have been gate-blocked now **completes** … and its entry **frees normally** at the s3 `enqueue` complete kind (§3.1). The RAW registration … lives in the RAW structure, **not on this entry** — the LRQ entry is freed at completion like any other."
> §3.2a:113 — "**Its repair is the nuke** (a redirect → §3.5's squash → the cflow re-issues from its entry's stored `resolved_addr`)."
> §3.5:143 — "W13 order 5: free entries whose `uop.rob_idx` is flushed — uop-granular (all cflows of a flushed uop die; cause=killed)."

**What is wrong.** The R5 replacement for the struck row-6b park is stated five times (§1.2:48, §3.2a:108 and :113, §4:169, §6:198) as "nuke → replay **from the LRQ entry's stored `resolved_addr`**". That object cannot exist at that moment, for two independent reasons stated in this same file: (a) §3.2a bullet 2 rules that the completed-ahead load's entry **freed normally at completion**, before any violation can land; (b) the nuke is an *inclusive* squash of the load's own `rob_idx` (Block I14; RAW §0:11; RAW §1.2:48 "squash from the load **inclusive**"), and §3.5 frees every entry whose `rob_idx` is flushed. The chain "redirect → §3.5's squash → re-issue from the entry's `resolved_addr`" is therefore a use-after-free: §3.5 has just destroyed the object the re-issue departs from. This is not a wording slip — §3.2a bullets 2 and 3 are one paragraph apart and assert mutually exclusive fates for the same entry, and §6's `test_visibility_gate.py` obligation ("the load replays from its entry's `resolved_addr`") is unwritable. The sibling spec states the correct mechanism: RAW §0:11 — "the repair is the *nuke*: squash from the violating load itself (inclusive) … **refetching the load so it re-reads after the store**" — i.e. the load is refetched and re-executes, generating *new* cflows with *new* LRQ entries and (for a vector uop) a fresh operand read. That is also the only reading consistent with §2:77 ("**Only `generation_alloc` ever sets** `allocated`").

**Suggested fix.** Re-word all five sites to: "the repair is the RAW nuke — an inclusive squash; the load is **refetched and re-executed**, so its cflows are **re-generated** (§3.1's birth edge) with fresh LRQ entries and a fresh operand read. The stored `resolved_addr` serves only a *replay* (§3.1 kind 2), never a nuke." Strike "the load replays from its entry's `resolved_addr`" from §1.2:48, §3.2a:108/:113, §4:169 and §6:198, and add to §3.2a the explicit note that a nuke is *not* a replay (it is the one path on which the operand group **is** re-read) so §0:28's "never re-read on replay" is not read as covering it. Route the matching wording at LoadUnit §3.4 row 6 ("followed by a replay from the LRQ entry's stored VA") and RAW §7:166.

---

#### RVV-02 (H) — `C_TM`'s wake is a hint-id set-membership test against what the parent publishes as a monotone epoch LEVEL
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.2:123, §2:85, §1.2:53
ADR ref: §11 (TLBI epoch), §11/Q30 (`tlb_walk_done` joins the publication table); Block §3.6

> §3.2:123 — "| `C_TM` | the DTLB walk | `True` unless `tlb_walk_done` already covers the id | **`tlb_hint_id ∈ tlb_walk_done`** |"
> §2:85 — "| `entries[i].tlb_hint_id` | — | `generation_alloc` and the s3 `enqueue`'s replay kind (C_TM only) | **The walk id to poll.** |"

**What is wrong.** The producer exists but the consumer's type is wrong, so the ADR-mandated `C_TM` wake cannot be evaluated. LSQParentCL §2:86 defines `state_tlb_walk_epoch[tid]` as an "**FF int (monotone)** … Published as the **level** `tlb_walk_done[tid]`; stale entries **latch the epoch at mark time and re-arm on `≠`**. Monotone (never wraps)"; §3.4:43 names the consumers as "LRQ `C_TM` wake, LRQ/PSQ/ORB stale re-arm"; W16:67 repeats the latch-and-compare protocol. There is no set of completed walk ids anywhere in the publication table, so `tlb_hint_id ∈ tlb_walk_done` has no operand. Symmetrically the LRQ's §2 field list has **no latched-epoch field**, so it cannot implement the publisher's protocol either. Built as written, `C_TM` entries never unblock and a TLB-missing load hangs — the one cause whose producer is the DTLB walk, i.e. the common case. The file is also internally inconsistent about the type: §1.2:53 calls it an "epoch/event pulse", §3.6:147 uses the epoch reading ("when `tlb_walk_done` re-arms re-translation"), and only §3.2:123 uses set membership. §6's `test_cause_wake_matrix.py`:194 ("**hint pulse**") and `test_spurious_wake.py`:201 ("a stale `tlb_walk_done` **pulse**") inherit the ambiguity. LoadUnit §3.2 #4 ("latch `C_TM` + `tlb_hint_id` (**LRQ polls the walk id** — LRQ §3.2)") is the twin defect.

**Suggested fix.** Replace §3.2's `C_TM` wake with `entry.walk_epoch ≠ tlb_walk_done[tid]` (the parent's re-arm rule); replace §2's `entries[i].tlb_hint_id` row with `entries[i].walk_epoch` ("the epoch latched at `C_TM`-set / at `stale`-mark time; re-arm on `≠`"); make §1.2:53 read "epoch-carrying LEVEL (parent §2 `state_tlb_walk_epoch`, M4)" and delete "event pulse"; re-word §6's two obligations to "epoch advance". Route the LoadUnit §3.2 #4 twin, and a DTLBProbeCL check on whether a per-walk `tlb_hint_id` is still meaningful at all.

---

#### RVV-03 (H) — `C_SMF`'s ADR-mandated "promote" wake half names a producer that exists in no spec, and §1.2 forbids the only candidate
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.2:126 vs §1.2:48
ADR ref: §4 ("uncovered → `C_SMF`, **wake on promote-or-drain**"); §5 (visibility frontier); §13 R5

> §3.2:126 — "**`is_not_before(drain, block_ref) ∨ promoted(block_ref)`** — ADR 0043 §4 rules the wake as **promote-or-drain** (M7) … **Both producers are the parent-published frontier/promotion events (Block §3.6)**; the promote half was previously unhomed."
> §1.2:48 — "**No LRQ entry is held on it and no re-issue rides it** — a completed-ahead load is repaired by the RAW nuke."

**What is wrong.** §3.2's own justification is false at HEAD. `promoted(` occurs **exactly once in the whole 15-spec set** (LRQ:126 — grep-verified). It is not a row of LRQ §1.2's status-read table (that table lists `drain` for `C_SMF`, and lists `visibility` as consumed *only* by the RAW key), not a member of Block §3.6's publication table (three frontiers, `rob_head`, `tlb_walk_done`, `mb_free_count`), and not a row of parent §3.4. The owning spec rules the opposite: PSQ §3.3:136 — "there is **no separate promote-port** (the ORB is internal to this structure — the wake is carried by the frontier facts the parent publishes)"; PSQ §5:224 — "**No separate promote port** (M7) … both release events surface through the **`visibility`/`drain`** frontier facts". So the promote half's only available wire is the `visibility` frontier — which LRQ §1.2:48 states in absolute terms carries **no LRQ hold and no re-issue**. Two rows of one file are mutually exclusive, and as written `C_SMF` has one wireable disjunct (`drain`) instead of the two the ADR rules. Mitigation, for accuracy: this is not a hang — the `drain` disjunct is live (an older blocking store always reaches the ROB head before the younger load), so the effect is an over-conservative wake (the load waits for the store to reach *memory* rather than merely to promote) plus an unimplementable term.

**Suggested fix.** Re-key the promote half to the published frontier: `C_SMF` wake = `is_not_before(drain, block_ref) ∨ is_not_before(visibility, block_ref) ∨ sq_empty`, and add a `visibility` entry to §1.2's "Consumed by cause" column for `C_SMF`. Then narrow §1.2:48's disclaimer to "**No LRQ entry is held on it as a *completion gate* and no re-issue rides a *visibility stall*** (the struck row-6b case); `C_SMF`'s promote half reads it as a wake only." If the architect instead wants a true promote event, it must be added to Block §3.6 / parent §3.4 first — record that as a routing item, not as `promoted()`.

---

#### RVV-04 (H) — "`rar_reg` dies with [the LRQ entry]" closes the RAR detection window at load completion, contradicting RAR §3.3
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.1:101, §2:86, §1.1:36, §6:192
ADR ref: §6a ("RAR registration **rides** the entry"); Block I14; RAR §3.3

> §3.1:101 — "**Complete** … **free** `sched_index` (**and with it `rar_reg` — the RAR registration dies with the entry**)."
> §2:86 — "the registration is born with the entry, moves with it through replays, and **dies with it**."

**What is wrong.** RAR §3.3 enumerates the free conditions exhaustively — "(1) `deq_not_block`: `¬is_before(ld_wb_ptr, entries[i].lq_idx)` … (2) Squash … (3) Revoke" — and **LRQ-entry free at completion is none of them**. LoadUnit §3.4 row 4 confirms it from the producer side: "the RAR entry is **NOT** revoked (frees by `deq_not_block`, RAR §3.3)", and row 6 (complete) revokes nothing. The semantics require the registration to outlive completion: RAR §3.4's query is issued by an **older** load Q at its s2 and matches entries **younger** than Q (`is_after(entries[i].rob_idx, Q.rob_idx) ∧ released[i]`), so a completed-but-not-yet-dequeued load R must stay registered until `ld_wb_ptr` passes it — precisely `deq_not_block`'s "every older load has completed and dequeued; no future query can name this entry". Freeing R's registration at R's completion means an older load Q still in flight (replaying on `C_TM`, or parked on the D-Cache wait) will later query, find no entry for R, and **miss the I14 RAR violation** — a silent memory-ordering escape, and exactly the case RAR §3.1 #1's registration condition exists to cover. ADR §6a says only that the registration "**rides** the entry" (born with it, moves through replays); it does not rule that it dies at completion, so this is spec-introduced, not an ADR translation.

**Suggested fix.** In §3.1:101 and §2:86 replace "dies with it" with "**the LRQ stops owning the handle** — the registration's free is RAR's (RAR §3.3: `deq_not_block` / squash / revoke), so it **outlives** this entry's completion free; only a squash (§3.5 — W13 order 5 vs RAR's order 4) or an s3 revoke (LoadUnit §3.4 row 3) ends it early." Correct §6:192's `test_enqueue_kinds.py` obligation ("success-return frees (`rar_reg` dies with it)") to assert the opposite, and add a cross-assert that a completed load's RAR entry survives until `ld_wb_ptr` passes it.

---

#### RVV-05 (H) — `generation_alloc`'s birth payload requires an s1 product and an s2 product at the s0 birth edge
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.1:37, §3.1:97, §2:80/86, §4:163–164
ADR ref: §12 R3; LoadUnit §1.0 rows 3–4, §3.1a #3, §3.3 #2

> §1.1:37 — "allocate ONE FreeList slot per cflow in the payload and **write all generation-time fields (`resolved_addr`, `rar_reg`, `mb_link`, `uop`, per-cause initial `blocking`) in one atomic step**."
> §3.1:97 — "The entry's birth writes `uop`, `resolved_addr` (**from the s1 translation** — VA + line PA + bank_map, §2), **`rar_reg`**, `mb_link` (vector) …"

**What is wrong.** R3 puts the birth at the **source**, and both ends agree the source is at or before s0: §1.1's caller column names "LoadUnit/Vector-LDU coalesce stage (LoadUnit §3.1a #3)"; §4:164 says "scalar **s0 accept** / vector coalesce cflow → entry live | **same edge as the generation**"; §1.4:69 says "`generation_alloc` allocates at the **source** (the cflow is housed **the cycle it is generated**)"; LoadUnit §1.0's s0 arbitration rows 3–4 say "the LRQ entry is allocated at generation on BOTH rows" / "its LRQ entry is allocated at **this s0 accept**". Two of the five mandated birth fields do not exist at that edge:

- `resolved_addr` is produced by the **s1** `translate_result` (LoadUnit §1.0 s1 row; §3.1 says so itself). Worse, it may **never** exist: on an s1 `miss` the pass latches `C_TM` + `tlb_hint_id` and skips s2 (LoadUnit §3.2 #4), and on an s1 `fault` there is no PA at all — yet §3.6:147 marks stale only entries "that already carry a translation (`resolved_addr` valid)", i.e. the file elsewhere assumes `resolved_addr` can be invalid after birth.
- `rar_reg` is the handle of RAR `alloc_and_query`, an **s2** call (LoadUnit §3.3 #2) — and a gate-hit uop "issues **no** PA read and **skips the query bundle entirely** — **no registrations**", so for a `C_SO`/`C_ST`/`C_MA`-gated pass there is no `rar_reg` at any point of the first pass.

So §1.1's "write **all** … in **one atomic step**" is unsatisfiable as written, and §2's "Written by: `generation_alloc` (first translation)" for `resolved_addr` and "`generation_alloc` (RAR registration rides the entry **from birth**)" for `rar_reg` are both false. R3 is silent on fill timing, so this is an incomplete translation of R3 that the two owning files contradict between themselves.

**Suggested fix.** Split the birth from the fill and say so once, normatively, in §1.1 + §2 + §3.1: `generation_alloc` writes **only** the slot, `uop`, `mb_link` (vector) and `blocking := False`; `resolved_addr` is filled by the s1 `translate_result` (and refreshed on every re-translation, §3.6 — already the §2 wording); `rar_reg` is filled by the s2 RAR `alloc_and_query` return (and is **absent** for a gated or Nack'd pass — which is why RAR §3.1 #4's `C_RAR` path exists). Add a §4 timing row for each fill edge, and re-word §1.4's "the cflow is housed the cycle it is generated" to "the cflow is **slot-resident** the cycle it is generated; its translation and registration land at s1/s2 on the same entry."

---

#### RVV-06 (H) — A first-pass cflow's LRQ entry is *selectable* while its own pass is still in the LoadUnit pipeline (R3's birth move without an in-flight exclusion)
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.3:135, §2:78, §3.1:97, §4:163
ADR ref: §12 R3; §6a; LoadUnit §3.4 row 3 ("**Exactly one enqueue per replaying pass is a hard assert**")

> §3.3:135 — "Candidates = **`allocated ∧ ¬scheduled ∧ ¬blocking`**"
> §2:78 — "| `entries[i].scheduled` | `False` | **selection sets; replay-return clears** | Selected and in flight — excluded from selection until it returns."
> §4:163 — "| `generation_alloc` → **entry live/selectable** | next cycle (edge commit …) |"

**What is wrong.** Under R3 the entry is born at generation with `blocking := False` — §3.1:97 states this explicitly: "`False` for a **cause-free generation that proceeds straight to the query/data path** — the entry exists regardless". And `scheduled` is set **only by LRQ selection** (§2:78), never by generation. Therefore a cflow generated at s0 in cycle N satisfies `allocated ∧ ¬scheduled ∧ ¬blocking` from cycle N+1 onward — while its own first pass is at s1/s2/s3 — and §4:163 confirms it in words ("entry live/**selectable** … next cycle"). §3.3's selection will therefore pick it, set `scheduled`, and drive it out on `reissue_out` into LoadUnit s0 (row 2) as a **second concurrent pass of the same cflow**. Every consequence is a state ruled out elsewhere: a duplicate RAR registration (RAR §3.1 #1 is one entry per cflow), a duplicate RAW payload slot (RAW §3.1: "ONE req per cflow"), a duplicate MergeBuffer scatter, and **two s3 `enqueue` returns for one entry** — breaking §3.1:104's "Every pass terminates here exactly once" and LoadUnit §3.4's "Exactly one enqueue per replaying pass is a hard assert (a double-enqueue is a protocol bug)". The second return would also hit an entry whose `cause`/`blocking` the first return already rewrote. The hole is a direct artefact of R3: under the pre-R3 "born at s3" reading an entry existed only after a pass had reported a fate, so a first pass was never selectable. The Gate-2 fixes closed the *allocation* race (C1-4) but not the *selectability* race.

**Suggested fix.** Set `scheduled` (or add an `in_flight` bit) **at `generation_alloc`** and clear it at the s3 `enqueue` of either kind, so a first-pass cflow is excluded from selection exactly like a re-issued one; equivalently make §3.3's predicate `allocated ∧ ¬scheduled ∧ ¬blocking ∧ ¬first_pass_outstanding`. Re-word §4:163 to "`generation_alloc` → entry live (**not selectable until its first pass reports at s3**)", and add to §6 (a new `test_no_duplicate_pass.py`, or `test_enqueue_kinds.py`) the obligation: "a generated cflow whose first pass has not returned is **never** offered on `reissue_out`; exactly one `enqueue` per generation-to-fate interval." Route the LoadUnit §1.0 row-2 half (a re-issue arriving for a cflow already in the pipe must be rejected) as the belt.

---

### M — incomplete translation / stale-normative text / ambiguous fire condition / missing interface / ADR-silent blocker

---

#### RVV-07 (M) — The store record's free condition fires *before* the per-cflow `write_data` loop finishes consuming `elem_to_cflow`
`LSQv2_VectorLSQ_SubBlock_Spec.md` §3.3 #3:111, §2:70, §1.3:64, §6:167; Block §2.6
ADR ref: §2 (B-10 "frees at loop-end ∧ all-STA-acked"), §8 (STD routing), §11 (entry-driven retry)

> §3.3 #3:111 — "the record frees when **STA completion … ∧ STD trigger delivered (`std_trigger_delivered` = the VStd latch's `vstd[uop]` accept)** … an STA-done/STD-pending free would **drop that map**."

**What is wrong.** The chosen conjunct does not do the job the section gives it. `std_trigger_delivered` is defined as the **`vstd[uop]` latch accept**, and StoreUnit §3.5 orders the events: "#1 **Trigger:** a vector `execute_store_data` call … **latches** `vstd[u]`" → "#2 **Per-cflow routing loop:** paced by `VStoreDataPorts`, route each element byte … via the **STA-computed element→cflow map** (on the uop record / reachable via the VSQ link head)" → "#3 … a vector store uop's VSQ `executed` fires **when its delivery completes** (all its cflows' `write_data` have been issued …)". The routing loop therefore runs for up to `psLsElem` cycles **after** the trigger accept, and Vec §2:70 lists `elem_to_cflow? (store — STA-computed)` as a field **of the record**. Freeing at the trigger accept drops the map mid-loop — the exact failure §3.3 #3 says it prevents. The escape hatch the text offers ("**or** the VSQ link head reachable from it") is not ruled: StoreUnit §3.1a's **[g-15]** says "the **element→cflow map builder's** formal owner (this block vs VectorLSQ) is still not separately ruled — flagged, not invented". Hence M rather than H: under the VSQ-link-head reading (the VSQ entry lives until *fully-drained*, R4 — strictly after delivery) the free is safe and only the stated *rationale* is wrong; under §2's record-resident reading the free is a use-after-free that mis-routes store bytes.

**Suggested fix.** Either (a) move the free to delivery completion — `sta_acked ∧ vstd_delivery_complete`, taking the signal from StoreUnit §3.5 #3's `set_executed` edge (already per-uop, already exists) — and say so in §3.3 #3, Block §2.6 and §6's `test_uop_record_free.py`; or (b) rule the map's home as the **VSQ link head** (delete `elem_to_cflow?` from §2's record field list, closing [g-15] that way) and re-word §3.3 #3's rationale to "the STD conjunct keeps the record alive until the VStd loop has *started*, which is when the link head becomes reachable". Do not leave both readings live.

---

#### RVV-08 (M) — §8 #9 and §3.4's inline FLAG assert a cross-family gap that is already closed at HEAD
`LSQv2_VectorLSQ_SubBlock_Spec.md` §8 #9:205, §3.4:122
ADR ref: n/a (hygiene / stale-normative); Block §3.5(a)

> §8 #9:205 — "**Block §3.5(a)'s `VecLSQUop` listing as edited in Wave 1 does not show a `field_idx` line** — and `chunk_idx` (Q-4's other ruled field) appears in **no** live text anywhere in the 15 specs. … **if the fields are absent there, the segment formula has no source.**"

**What is wrong.** Both claims are false at HEAD. Block §3.5(a)'s `VecLSQUop` listing **does** carry both fields, with full comments: `field_idx: int  # SEGMENT: this uop's field group within the element (decode splits the segment's (nf+1) fields across uops, one field-group per uop — Q-4; the per-uop nsLsElem stays VLEN/EEW). 0 for non-SEGMENT modes.` and `chunk_idx: int  # INDEXED-with-chunking / decode-supplied chunk ordinal where applicable (Q-4's second ruled field; 0 when the mode does not chunk).` They were added by the same closure commit — `fixlog_2026-10-05-gateABC-consolidated.md`:30 records "**`field_idx`/`chunk_idx` absent from Block §3.5(a)'s `VecLSQUop`** (V + L flagged; Q-4 ruled them) | **Added both fields to the payload listing**" — and the V-family fixlog's flag #4 / "New inconsistencies" bullet ("**`field_idx` has no home** … The segment path is therefore not implementable until Block §3.5(a) carries the field") was never withdrawn from VectorLSQ. §3.4:122's inline `**[FLAG: …]**` repeats it in normative-adjacent text. An implementer reading §3.4 would believe the SEGMENT address formula has no operand source and stop, or invent a field. This is the "stale-but-normative-looking text" class, and it survived a commit declaring the set "consistent end-to-end".

**Suggested fix.** Delete §8 #9 and replace it with a closure note ("**CLOSED** — Block §3.5(a) now carries `field_idx` and `chunk_idx`; the segment formula's source exists"), and delete §3.4:122's `**[FLAG: …]**` sentence, keeping only "`field_idx` is an explicit payload field (Q-4's ruling — no `mod` arithmetic in the LSQ); it is carried on the `VecLSQUop` at decode (Block §3.5(a))." Also record that `chunk_idx` is carried but has **no consumer** in any LSQv2 spec (INDEXED-with-chunking is not a mode in the §3.4 table) — either name its consumer or mark it declared-but-unconsumed like Block §2.1's `ElemIdxW`.

---

#### RVV-09 (M) — `dest_vec_reg` is required on VectorLSQ's `alloc_slot` output but no input to VectorLSQ carries it
`LSQv2_VectorLSQ_SubBlock_Spec.md` §1.2:55, §2:70, §6:164; MergeBuffer §1.1:44 / §2:63
ADR ref: §2 (B-5 "`dest_vec_reg` rides the MergeBuffer `alloc_slot` payload")

> §1.2:55 — "| MergeBuffer `alloc_slot` | … | `(tid, rob_idx, **dest_vec_reg**, nsLsElem, sew, eew, vma, vta, vl, vstart, vecMode, fof, sext, entry_id)` | … `dest_vec_reg` rides the slot (B-5 …)"

**What is wrong.** B-5 is faithfully translated on the output side (MergeBuffer §1.1/§2/§3.2 #3 consume it identically, so both ends agree). But the datum has **no producer path into this block**: Block §3.5(a)'s `VecLSQUop` listing is `isvec, nsLsElem, vl, vstart, sew, lmul, eew, nf, uopIdx, field_idx, chunk_idx, vecMode, vma, vta, fof, sext, entry_id` — no `dest_vec_reg`; and §1.1:46's `accept_vec_uop` extra fields are "`(tid, rob_idx, uopIdx, pc, is_load)` — **no address operands**". §2:70's record lists `dest_vec_reg? (load)` with no writer other than the `accept_vec_uop` latch. `dest_vec_reg` is rename's output (the physical destination of `vd + field_idx` / `vd + uop_idx`); §5:151's "No register reads here" forbids deriving it locally, and Q-2 forbids a dispatch-time register *value* (not a register *index*, so Q-2 is not the obstacle). Result: the MergeBuffer can never fire `create_vec_load(…, dest_vec_reg, …)` (Block §3.5(b)) because the slot never latched one. Implementation-blocking, and not flagged in §8.

**Suggested fix.** Add `dest_vec_reg` to Block §3.5(a)'s `VecLSQUop` (the natural home — a decode/rename product like `field_idx`), state it in §1.1:46's payload and in §2:70's writer column, and extend §6's `test_alloc_contract.py` obligation to the *input* side (it currently only asserts the field appears on `alloc_slot`). Route the Block §3.5(a) edit; if the architect prefers a rename→LSQ side-band, it must be named in parent W1.

---

#### RVV-10 (M) — The per-uop MDP/ordering gate for a **vector** load uop has no carrier for `ss_dep`
`LSQv2_VectorLSQ_SubBlock_Spec.md` §3.2 #2:103, §2:70, §1.1:47; Block §3.5(a)/§6.4 step 3; LoadUnit §3.3 #1
ADR ref: §6a ("**MDP/ordering gates are per-uop** (`ss_dep`/`C_MA` with `block_ref` = the predicted VSQ entry, `C_SO`, `C_ST`)"), §9

> §3.2 #2:103 — "**MDP/ordering gates are per-uop** (`ss_dep`/C_MA with `block_ref` = the predicted VSQ entry, C_SO, C_ST): the uop's **whole cflow generation is held** until the gate passes (Block §6.4 step 3)."

**What is wrong.** The rule is stated on both sides (and at LoadUnit §3.1a #3(ii)/§3.3 #1), but for a **vector** uop the operand does not exist on any interface. `ss_dep` rides only the **scalar** `execute_load` payload (LoadUnit §1.1: `ss_dep{valid, sq_idx (a VSQ id), strict}`); Block §3.5(a)'s `VecLSQUop` has no `ss_dep`/`strictly_ordered`/`aq_class` field, and Block §3.5(a)'s `execute_vec_load` signature is `(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand, vma_mask, old_vd)` — no marks. Vec §2's record has no such field either. LoadUnit §3.3 #1 asserts they "reach this pass on the `execute_load` / **`VecLSQUop`** payload … latched in the dispatch-latched pending table keyed by the uop's entry id (§1.1)", but §1.1's pending-table row (`amo_pending`) declares payload `(lq_idx → sq_phys_idx)` only. StoreSetCL §1.1:43 does produce the prediction for a vector load ("a **vector load** uop queries at the **instruction PC** … the per-uop gate is LoadUnit's MDP/ordering gate"), so the datum exists at dispatch and is simply never transported. Severity M not H: ADR §9 rules the LFST/MDP path **performance-only** for vectors, "backstopped by the per-cflow RAW query", so the consequence is that `C_MA` never fires for a vector load uop (lost prediction, extra RAW nukes) rather than a data hazard. `strictly_ordered`/`aq_class` are legitimately absent — ADR §10 rules "placeholders are **scalar-only** (RVV vector memory carries no aq/rl)" — and the spec should say so rather than list `C_SO`/`C_ST` in §3.2 #2 as if they were vector-reachable.

**Suggested fix.** In §3.2 #2 state the carrier or the exemption: "`ss_dep` reaches the Vector-LDU gate on **[named surface]**; `C_SO`/`C_ST` are **scalar-only** for vector uops (ADR 0043 §10 — RVV vector memory carries no aq/rl and no strictly-ordered vector class)." Add `ss_dep{valid, sq_idx, strict}` to Block §3.5(a)'s `VecLSQUop` (or to the Q-5′ dispatch-latched pending table's declared payload, keyed by `entry_id`) and mirror it in §2's record field list; add a §8 open item if the carrier is not ruled. Route to Block + LoadUnit + StoreSetCL.

---

#### RVV-11 (M) — `tlbi_inv` is not a declared LRQ port, and §1.4 "None" leaves `tlbi_sync_comp`'s LRQ stale count with no surface
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.1:34–40, §1.4:67, §2:87, §3.6:147
ADR ref: §11 (stale-on-entry; `tlbi_sync_comp` = zero stale across the three structures); Block §6.7; parent W16

> §3.6:147 — "`tlbi_inv(tid)` marks **stale** every LRQ entry of `tid` that already carries a translation … `tlbi_sync_comp` **counts this structure's stale entries** toward the parent's zero-stale aggregation (Block §6.7)."

**What is wrong.** §1.1's CalleeIfcCL table lists exactly five ports (`enqueue`, `generation_alloc`, `generation_hold`, `squash_cancel`, `mdp_wakeup`) — **`tlbi_inv` is absent**, although §2:87 names it as the writer of `entries[i].stale` ("`tlbi_inv` sets (entry already translated)"), §3.6 uses it as the marking call, and parent W16:67 routes it here ("mark stale the matching in-flight translated entries **ON their housing structures (LRQ load cflows** / PSQ+ORB store cflows)"). Under I5 and the §1 skeleton an undeclared callee port cannot be wired or call-counted. Symmetrically §1.4:67 declares "**None**" outputs, so the stale *count* §3.6 promises the parent has no declared surface: LoadUnit §1.2's `has_stale` row claims to report "the OR … AND the `tid`'s **LRQ entry marks**", i.e. the LoadUnit reads LRQ entry state on the parent's behalf — a read the LRQ never declares, and a duplication of the aggregation Block §6.7 assigns to the parent.

**Suggested fix.** Add a §1.1 row: `tlbi_inv | TLBI router (parent W16) | (tid) | 1 call | mark stale every entry of tid with resolved_addr valid (§3.6)`. Replace §1.4's "None" with the two outputs the file already promises elsewhere: `has_stale[tid]` (combinational OR of `entries[*].stale`, feeding the parent's `tlbi_sync_comp` aggregation, Block §6.7) and the `free_count` read that §1.1's `generation_hold` row already calls "not a call". Then reconcile with LoadUnit §1.2's `has_stale` scope so exactly one block reports the LRQ term (route).

---

#### RVV-12 (M) — `entries[i].early_fired`'s setter and clearer have no interface
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §2:88, §3.7:151, §1.1:34–40; LoadUnit §2/§3.8
ADR ref: §11 (`fu_early_complete`: entry-deduped compensation, Q36/SG-6)

> §2:88 — "| `entries[i].early_fired` | `False` | **s2 L1-probe hit sets (via the LoadUnit's early site)**; final completion or kill clears | … **the LRQ entry's `early_fired` bit is the dedupe point**"

**What is wrong.** The dedupe rule itself is a faithful translation of §11/Q36 (one compensating `fu_real_complete` per early; replays don't re-early; NC never probes; fired at final completion **or** kill). But the bit lives on the LRQ entry and is written at the LoadUnit's **s2** — an edge that is neither `generation_alloc` (s0) nor `enqueue` (s3), the only two ports by which the LoadUnit touches an LRQ entry. §1.1 declares no `set_early_fired`/`clear_early_fired` port, and LoadUnit §1.2's output table declares no such call. LoadUnit §2 compounds it by keeping its **own** `early_fired` field ("mirrored on the LRQ entry; the LRQ entry's dedupe bit is **authoritative**") — two structures, one authoritative, no connecting wire. As written an implementer must either put the dedupe bit in the LoadUnit (contradicting §3.7's "deduped by the LRQ entry" and losing it across a replay that changes pipeline instance) or invent a port.

**Suggested fix.** Declare the port in §1.1 (`set_early_fired(tid, sched_idx)` from the LoadUnit's s2 early site; the clear rides the existing s3 `enqueue` complete kind and §3.5's `squash_cancel` kill path — say so explicitly in both rows), or move the bit to the LoadUnit and re-word §2/§3.7. Add the port to LoadUnit §1.2 and to §6's `test_early_complete_dedupe.py` obligation ("the set arrives on the declared port; the bit survives a replay that re-enters a different pipeline instance").

---

#### RVV-13 (M) — `reissue_out`'s route is stated two incompatible ways and has no parent wiring row
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.3:63, §7:210; LoadUnit §1.1 `lrq_reissue`, §1.0 row 2; parent §1.2 W1–W18
ADR ref: ADR 0020 (LSQ-owns-re-execution) via the LRQ header/§0

> §1.3:63 — "The selected candidate goes back to **the issue router's load entry (W2 path)** at LoadUnit s0."

**What is wrong.** LoadUnit declares a **direct** callee port for the same edge: §1.1 `lrq_reissue` | caller "**LRQ `reissue_out` (LRQ §1)**" | "Re-executing cflow into s0 (**row 2**)", and §1.0's s0 arbitration row 2 names "LRQ `reissue_out`" as the source — not the issue router. The parent's W-table has **no LRQ→LoadUnit row at all** (W6 is LoadUnit→LRQ only), so neither spelling is wired. Worse, §1.3's "issue router (W2 path)" contradicts this file's own §7:210 ("**Retires v1's `reschedule_to_iq` remnants and IQ-coupled retry**") and ADR 0020's premise — which the LRQ header carries as the reason `C_SO` exists here: routing the re-issue through the issue router would require the IQ still to hold the load, exactly the mechanism §7 says is retired.

**Suggested fix.** Re-word §1.3:63 to "The selected candidate is presented on `reissue_out` and accepted by **LoadUnit s0 directly** (LoadUnit §1.1 `lrq_reissue`, §1.0 arbitration row 2) — **not** through the issue router (ADR 0020; §7)". Add a parent W-row (e.g. W6a: "LRQ `reissue_out` → LoadUnit s0 row 2") so the edge is wired and call-countable under I5, with the 1/cycle bound stated there.

---

#### RVV-14 (M) — The s3 `enqueue` payload carries no entry selector, though both of its kinds act on `sched_index`
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.1:36, §3.1:99–104, §2:91, §3.4:139; LoadUnit §1.2 `LRQ enqueue`
ADR ref: §12 R3 (the s3 edge is the replay re-enqueue only)

> §1.1:36 — "| `enqueue` | LoadUnit s3 (W6) | `(tid, reqs: [(cflow, cause, block_ref, tlb_hint_id?)] ≤ LoadPorts)` | 1 call | … **replay → reuse** the same entry (**`sched_index`**, rewriting `cause`/`block_ref` …)"

**What is wrong.** §3.1's two kinds both operate on a *named* entry ("**free** `sched_index`", "**reuse** `sched_index`") and §2:91's mutation discipline requires the s3 edge to rewrite a specific entry, but the declared payload has no `sched_index`/`lrq_idx` member — only an unexpanded "`cflow`". The file's own sibling rows show the missing convention: §1.3:63's `reissue_out` payload says "incl. the entry's resolved-address identity, **`sched_index`**", and RAW §1.1's `register` payload carries "**`lrq_idx`** names the housing LRQ entry". LoadUnit §1.2's mirror row (`(cflow, cause, block_ref, tlb_hint_id)`) has the same omission, so neither end names the key. Since R3 makes this edge "never an allocation", the entry id is the *only* thing that makes it well-defined — without it "the existing entry" is unidentifiable and the no-double-enqueue assert (§2:91, §6:192) has no subject.

**Suggested fix.** Change §1.1's payload to `(tid, reqs: [(sched_index, cflow, cause, block_ref, tlb_hint_id?)] ≤ LoadPorts)`; add "the pass carries its `sched_index` from generation (§3.1) and returns it unchanged" to §3.1's lead-in and to §3.4:139 ("The cflow's identity … travels out on `reissue_out` and back on the next enqueue unchanged" — name `sched_index` there too). Route the LoadUnit §1.2 twin.

---

#### RVV-15 (M) — PSQ §1.2 attributes a `C_FF` per-entry poll (`entry_ctrl`) to the LRQ; LRQ §1.2's read table has no such row
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.2:44–55, §3.2:122, §8:215; PSQ §1.2:53
ADR ref: §11/Q38 (`st_data_ready_vec` retired); [g-L11]

> PSQ §1.2:53 — "| `entry_ctrl(entry_id)` | **LRQ (`C_FF` per-entry wake polls)**, status | Read of `(addrValid, dataValid, canWB, sc_state, drained)`. |"

**What is wrong.** The two ends of this interface row disagree. LRQ §1.2's status-read table has **no PSQ per-entry read** — its rows are the three parent-published frontiers, `rob_head`, `rar_full`/`ld_wb_ptr`, `raw_full`/`visibility`, `tlb_walk_done`, `sq_empty` and the internal `free_count`; and its `C_FF` wake (§3.2:122) is purely frontier-keyed (`is_not_before(drain, block_ref) ∨ sq_empty`) under the [g-L11] conservative reading, which needs no per-entry poll. Either PSQ §1.2:53's caller attribution is a leftover from the pre-Q38 `st_data_ready_ptr`-keyed `C_FF` wake (in which case the row should be re-attributed or deleted), or the LRQ is missing a read its sibling declares on its behalf. Unreconciled at HEAD, in a commit declaring the set consistent end-to-end; and it matters because [g-L11] is an open ruling — if the architect rules a per-entry `C_FF` key, the LRQ needs the row and the parent needs the routing.

**Suggested fix.** Add to LRQ §1.2 either the row ("`entry_ctrl(entry_id)` | PSQ §1.2 | `C_FF` — **[g-L11]** alternative key, not the normative form") or an explicit denial ("**no PSQ per-entry read**: `C_FF` is frontier-keyed under [g-L11]'s conservative reading; PSQ §1.2's `entry_ctrl` caller attribution to this block is stale"). Cross-note in §8:215 so the [g-L11] ruling carries its interface consequence. Route the PSQ §1.2 half.

---

#### RVV-16 (M) — Parent W6 has no generation edge; LRQ §0 carries a live "must add … in its own pass" TODO at HEAD
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §0:27, §1.1:37–38; parent §1.2 W6:57
ADR ref: §12 R3; §6a (I12 generation-side backpressure)

> §0:27 — "**Parent W6:** LoadUnit **s3 → LRQ `enqueue`** … and the **coalesce stage / scalar s0 → LRQ `generation_alloc`** (the birth edge — ADR 0043 §12 R3; **the parent's W6 row names the s2/s3 edge and must add the generation edge in its own pass**)."

**What is wrong.** The promised parent edit never landed. Parent W6:57 still reads "| W6 | **LoadUnit s2/s3** → LRQ | LRQ `enqueue(cflow, cause, …)` — ONE LRQ entry per load cflow **at generation** (scalar-uniform, I12) …" — the caller column is the pre-R3 s2/s3 edge while the semantics column asserts generation-time allocation, and neither `generation_alloc` nor the `generation_hold` combinational read appears in any W-row. So R3's birth edge and I12's hold read — the two mechanisms the whole load-side liveness argument rests on — are unwired in the parent, and LRQ §0 preserves an unresolved forward-looking TODO inside a normative "Inherited Frozen Decisions" section. This is the same class of defect the R5R6 fixlog recorded for the parent's `visibility_frontier` row (which *was* subsequently fixed); this one was not.

**Suggested fix.** Route to the parent family: split W6 into W6 (`generation_alloc` + the `generation_hold` read; caller "LoadUnit coalesce stage / scalar s0 accept — LoadUnit §3.1a #3") and W6b (`enqueue`; caller "LoadUnit s3"), and align the caller column with R3. In LRQ §0:27 delete "and must add the generation edge in its own pass" once the parent row exists; until then mark it "**[OPEN — parent edit pending]**" so it is not read as done.

---

#### RVV-17 (M) — [g-V1] the LOAD uop record's free condition is undefined, and with `VecUopEntries = 8` that is a dispatch hang
`LSQv2_VectorLSQ_SubBlock_Spec.md` §3.2 #4:105, §8 #1:197, §2:70, §3.6:134, §3.1 #3:97; Block §2.2
ADR ref: §2/§11 rule only the store-side free — **ADR-silent** on loads

> §3.2 #4:105 — "**Load-record lifetime:** … **ADR 0043 is silent on the load-record free condition — flagged (§8 #1), not invented.**"

**What is wrong.** Correctly flagged rather than invented (the right discipline), so this is a *gap*, not a contradiction — but the flag understates its severity. §3.1 #3:97 makes a `VecUopEntries` slot "part of the same all-or-nothing W1 admission (B-10)", Block §2.2 sets `VecUopEntries = 8` at parity **and in the scaled-down config**, and §2:70 lists the record's writers as "`accept_vec_uop` latch; …; `squash`/**free-condition** frees". With no load-side free condition the only release is a squash, so the 9th in-flight vector load uop NACKs dispatch permanently — and because §3.1 #2 makes the reservation all-or-nothing, that NACK back-pressures **all** dispatch, not just vector loads. A hang, not a performance loss. §3.6:134 already identifies the natural condition ("completion tracking lives on the VLQ entry (uop-granular) and the MergeBuffer slot"), and the MergeBuffer fires its per-uop completion edge (§3.2 #3) plus the VLQ mark (W5) — so "free at the uop's per-uop completion mark (or at `flow_fault` delivery, V16)" is available without inventing a mechanism; it needs a ruling only because the ADR is silent.

**Suggested fix.** Escalate [g-V1] in §8 #1 from an editorial flag to a **blocking** one (state the `VecUopEntries`-exhaustion consequence), and either (a) obtain the ruling, or (b) record the candidate in §3.2 #4 as "proposed, not normative: free at the uop's per-uop completion edge (MergeBuffer §3.2 #3 / W5) or at `flow_fault` delivery, whichever lands; squash frees unconditionally". Add a §6 obligation (`test_load_record_free.py`) so the hang is caught by a red test.

---

#### RVV-18 (M) — `UNIT_STRIDE_WHOLE`'s EEW-independent 8-B slice flows can straddle a 64-B line, falsifying `cflow_count ≤ issued flows ≤ nsLsElem`
`LSQv2_VectorLSQ_SubBlock_Spec.md` §2:78, §3.4:119, §4 #5:142, §0:17; Block §0 Cflow row, §2.6; LoadUnit §3.1a #2, §3.1 #5
ADR ref: §1 ("worst case = the flow count"; "one dcache beat per cflow"), §7 (vector unaligned raises), §11 (credit-metered sizing)

> §2:78 — "| `UNIT_STRIDE_WHOLE` | `VLENB / 8` | the whole-chunk uop — **`VLENB/8` flows of 8 B each at `base + 8·slice`** (Q-10 unified ≤64-bit-flow rule …; **load-only**, §4 #5)"

**What is wrong.** The row hard-wires the flow to **8 bytes** regardless of the payload `eew`. ADR §7's raise is keyed to the *element's* EEW ("a vector element/flow whose address is not naturally aligned to **its EEW** raises"), and LoadUnit §3.1 #5 repeats that. For an EEW=8 whole-register load (`vl1re8.v`-class — legal RVV, and Block §3.5(a)'s `vecMode` enum does not restrict `UNIT_STRIDE_WHOLE` to EEW=64) every byte address is naturally aligned, so **no raise fires**, yet the modelled flow is 8 B wide at `base + 8·slice` and can straddle a 64-B boundary (e.g. `base = 0x103C` ⇒ slice 0 covers `0x103C…0x1043`). LoadUnit §3.1a #2 coalesces by **line membership**, so that one flow yields bytes in **two** lines ⇒ **two cflows from one flow**. That breaks ADR §1's `cflow_count ≤ issued flows ≤ nsLsElem`, which Vec §0:17 restates as "the dispatch reservation stays a **true upper bound**" and on which Block §2.6's `PSQCredits ≥ MaxFlowNum` / `LRQSize ≥ MaxFlowNum` per-uop sizing depends — so the reservation can under-count and the PSQ free list can go negative (Block §2.6: "`psLsElem ≤ nsLsElem` by construction (the free list can never go negative)"). The asymmetry is what makes it reachable only here: for the three element modes a flow is `EEW/8 ≤ 8` B and naturally aligned to `EEW`, so it never straddles a line and the bound holds — the whole-chunk row is the one place where the modelled flow width is decoupled from the alignment-check width. Related: **[g-V7]** (whole-chunk × first-fault) is carried only by MergeBuffer §8 #2, although the whole-chunk *flow model* it depends on is owned here; Vec §8 does not list it.

**Suggested fix.** Pick one and state it: (a) restrict `UNIT_STRIDE_WHOLE` to EEW=64 whole-register forms and require decode to emit `UNIT_STRIDE` with `eew = 8` for `vl*re8.v` (add the restriction to §2:78, §3.4:119, §4 #5:142, the §3.1 #1 assertion list and Block §3.5(a)'s `vecMode` comment); or (b) define the whole-chunk flow count as `VLENB / (eew/8)` with flow width `eew/8` (a flow then always naturally aligned, never straddling), keeping `VLENB/8` as the EEW=64 special case. Either way add the invariant "every modelled flow is naturally aligned to its own byte extent, so no flow straddles a 64-B line — this is what makes `cflow_count ≤ issued flows`" to §2's preamble, and carry [g-V7] in §8.

---

#### RVV-19 (M) — `accept_vec_uop`'s per-cycle bound is `VLoadPorts` on a port that admits vector **stores** too; Block §2.3's twin row is stale
`LSQv2_VectorLSQ_SubBlock_Spec.md` §1.1:46, §1.0:38, §8 #6:202, §7:191; Block §2.3 `VLoadPorts` row + the L10 note
ADR ref: §2 (dispatch reservation), §6 (dispatch's vector-store backpressure)

> §1.1:46 — "| `accept_vec_uop` | Dispatch router (W1) | the full `VecLSQUop` … + `(tid, rob_idx, uopIdx, pc, **is_load**)` … | **≤ `VLoadPorts` / cycle** |"

**What is wrong.** The port is the single W1 vector dispatch edge for **both** kinds (its payload carries `is_load`, and §3.1 #2 handles loads and stores in one step), but its bound is named only as `VLoadPorts`, which Block §2.3 defines as "vector **load** uops accepted/cycle (uop-granular, not flows)". No store-side dispatch bound is named: `VStoreAddrPorts` is the **issue** (STA) rate and `StoreInsertPorts` is the **scalar** dispatch-insert rate. So a vector store uop's admission rate has no parameter, and `≤ VLoadPorts` is either wrong for stores or an unstated combined budget. Compounding it, Block §2.3's `VLoadPorts` row is **stale at HEAD**: it still asserts "**The `accept_vec_uop` bound is `VLoadPorts+1` in VectorLSQ §1.1** — see the L10 note below", and the L10 note still says "Until ruled, treat VectorLSQ's `+1` as implementation-local slack" — although this file struck the `+1` (§7:191, §8 #6:202) and now states `≤ VLoadPorts`. A reader of Block §2.3 is told the opposite of what VectorLSQ says.

**Suggested fix.** In §1.1:46 state the combined budget explicitly and name its source: "≤ `VLoadPorts + VStoreAddrPorts`/cycle for the shared vector dispatch edge **[or a new Block §2.3 row — flagged, not invented]**; the [g-L10] `+1` question is subsumed by it." Escalate §8 #6 to say the *store* half of the bound is unnamed (not merely that the `+1` is unruled). Route: Block §2.3's `VLoadPorts` row and the L10 note must be corrected to `≤ VLoadPorts` (or to whatever is ruled) — they currently contradict this file.

---

#### RVV-20 (M) — §5's "no `specialMode`" claim rests on a liveness argument that does not cover the one unbounded non-cause wait (the D-Cache park)
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` §5:181, §3.8:157; LoadUnit §3.4 row 5 / §3.5
ADR ref: §6a (no-cycle), plan §0.2.3; I10/I11

> §5:181 — "**No `specialMode`** (XS 2048-cycle ROB-head anti-livelock): **replaced by the §3.8 liveness argument**."

**What is wrong.** §3.8's argument is explicitly scoped to the eight causes ("every **cause's** wake is produced by an event **outside** the LRQ … so every **blocked cflow** eventually re-issues"), and it dismisses `specialMode` as covering "hardware port-starvation paths … that the CL model does not have". But the CL model *does* have exactly such a path, and it is not a cause: LoadUnit §3.4 row 5 **parks** a pass at s3 while it waits for a D-Cache response ("**Park** (§3.5): hold at s3 … **Not an LRQ cause**"), re-executing s2 every cycle until a tag-matched `LoadDCacheResp` arrives. A parked pass holds its LRQ entry (LoadUnit §3.5: "The cflow's **LRQ entry** persists through the park") but is not blocked in any LRQ-visible way, so §3.3's selection cannot help it and §3.8's per-cause argument does not reach it; its only stated bound is LoadUnit §3.5 rationale (iii) "TB D-Cache latency is **short and bounded**" — with no named parameter, no timeout and no `ResponseBufferDepth` backpressure rule. Since the park also "blocks its s2→s3 handoff, so its s0/s1 stall behind it", three simultaneous parks stall all `LoadPorts` instances, which stalls `reissue_out` acceptance and therefore every LRQ-scheduled wake — the one configuration in which §3.8's induction ("older instructions complete by induction") has no base case. This is the shape XS's `specialMode` exists for.

**Suggested fix.** In §5:181 narrow the claim: "No `specialMode`: the **eight causes** are covered by §3.8. The one unbounded non-cause wait is LoadUnit §3.5's D-Cache park, whose bound is the TB's response latency — **[flagged: no parameter, no timeout; if parity work shows parks dominating, take LoadUnit §3.5's recorded `C_DM` fallback]**." Add one sentence to §3.8 stating why three simultaneous parks cannot deadlock (the TB responder is unconditional and `ResponseBufferDepth ≥ 1`, Block §2.6) or record that it is an assumption. Route the parameter/timeout question to LoadUnit + Block §2.3.

---

### L — clarity / self-containment / hygiene

---

#### RVV-21 (L) — "Asserted **one-hot** at free" contradicts the 3-bit encoded cause set in the same file
LRQ §2:82 vs §0:23 and §6:192. §0:23 rules "`C_FF=0, C_TM=1, C_MA=2, C_ST=3, C_SMF=4, C_SO=5, C_RAR=6, C_RAW=7` (**3 bits**, one cause per entry)"; §2:82 says "One of the 8 causes (§0 — the set is UNCHANGED). **Asserted one-hot at free** (XS parity)" and §6's `test_enqueue_kinds.py` pins "one-hot cause at free". An 8-value 3-bit encoding cannot be one-hot (one-hot over 8 needs 8 bits; one-hot in 3 bits admits only 3 values), so the assertion is unsatisfiable as literally written and the implementer must guess the field width. **Fix:** "asserted **a legal single encoding** (`cause ∈ {0..7}`, exactly one cause per entry) at free" — and if XS's multi-hot `blockCause` bitmask is what "XS parity" means, say so and widen the field to 8 bits in §2.

#### RVV-22 (L) — The eight cause abbreviations are never expanded in this file
LRQ §0:23 lists the codes and §3.2 gives each a "Waits for" gloss, but the expansions live only in Block §1:103 (`C_FF` = need **f**orwarded data **f**rom the youngest covering store; `C_SMF` = **s**tore **m**ulti-**f**ragment / incomplete forward coverage; …). The header (line 3) cites Block §2/§3/§3.6 but **not §1**, so a reader of this spec alone cannot distinguish `C_FF` (data not final) from `C_SMF` (coverage incomplete) — two adjacent §3.2 rows with different wakes and, after [g-L11], different keys. **Fix:** add the one-line expansions to §0's cause-set bullet, or add "§1 (cause glossary)" to the header's parent-spec citation.

#### RVV-23 (L) — §3.1's "the **whole set**" vs §1.1's "`≤ LoadPorts`": the vector emission rate that makes `k ≤ LoadPorts` true is never stated
LRQ §3.1:97 says the generator "allocates the **whole set** atomically in one combined step", while §1.1:37–38 bounds the payload at `≤ LoadPorts` (=3, Block §2.3) and defines `k` as "the payload's cflow count **this cycle**". Read as "the uop's whole cflow set", §3.1 would allow `k = psLsElem ≤ MaxFlowNum = 16` at parity, violating the declared bound; read as "this cycle's generation set" it is consistent with LoadUnit §3.1a #3 ("the whole **cycle's** generation set"). Neither file states the vector coalesce stage's per-cycle emission rate, which is what makes the ADR's own "k ≤ `LoadPorts`" parenthetical (§12 R3) true — and the natural knob, `FlowIssueRate`, is open gap [g-1]. **Fix:** in §3.1 replace "the whole set" with "the whole **of this cycle's** generation set (≤ `LoadPorts`: the vector coalesce stage emits at most one cflow per instance per cycle into LoadUnit §1.0 row 3, competing with row 4's scalar accepts)" and cross-ref [g-1] for the rate itself.

#### RVV-24 (L) — §4's intra-pass order says the prealloc "sees the same cycle's frees only next edge", though the frees are step (2) and the alloc is step (5)
LRQ §4:173 — "(5) **`generation_alloc`** (birth — after selection so a same-cycle new arrival cannot jump the queue, **and so the atomic prealloc sees the same cycle's frees only next edge, FL-2 parity**)". Within one `@update_once` pass step (2) (the s3 `enqueue` frees) precedes step (5), so the parenthetical holds only because `free_count` is the *committed* (FF) value — which the §4 timing row implies ("generation hold (`free_count < k`) → resumed | **the cycle after** enough frees land (FL-2)") but the step text does not say. **Fix:** "…and because `free_count` is read from committed state, the atomic prealloc sees this pass's frees only at the next edge (FL-2 parity)."

#### RVV-25 (L) — §3.8's liveness argument is scoped to LRQ-resident cflows, but for a **vector** uop the `C_SO`/`C_ST`/`C_MA` gates are consumed *before* generation
LRQ §3.8:157 argues each cause's wake is external; but LoadUnit §3.1a #3(ii)/§3.3 #1 hold "the **whole uop's cflow generation**" on a gate hit, so a gated vector uop holds **no LRQ entry** and is outside §3.8's scope entirely. Its hold lives in LoadUnit's single per-thread `state_coalesce[tid]` ("The **active** uop's operand set + the coalesce cursor"), so one gated uop serializes that thread's entire vector load path. No spec carries a liveness argument for that hold. **Fix:** one sentence in §3.8 — "For a vector uop the ordering gates are evaluated **pre-generation** (LoadUnit §3.1a #3(ii)); such a uop holds no LRQ entry and its liveness is LoadUnit's argument (the gates key on the same monotone frontiers and the hold releases when the frontier passes — no cycle, since the coalesce stage blocks no frontier producer)." Route the LoadUnit half.

#### RVV-26 (L) — §1.2 says `alloc_slot` and `vec_exec_context` are "**both parent-routed**", but row 1 of the same table lists `alloc_slot` as this block's own output
Vec §1.2:56 vs §1.2:55 and §1.0:38. `alloc_slot` is a VectorLSQ CallerIfcCL output fired "at `accept_vec_uop` of a load"; only `vec_exec_context` is the parent's (W2a). **Fix:** "the call ordering is `alloc_slot` (**this block's** output, dispatch) → `vec_exec_context` (**the parent's** W2a row, issue)."

#### RVV-27 (L) — `entry_id` is simultaneously a `VecLSQUop` **input** field and the combinationally **returned** reservation echo
Vec §1.1:46 ("the full `VecLSQUop` (Block §3.5(a))") vs §1.0:38 ("reservation echo **returned combinationally**") and §3.1 #1/#3 ("the **returned** `entry_id` echo names it"). Block §3.5(a) lists `entry_id` inside the payload struct *and* comments "same value as the `insert_*` return; admission is folded into this echo (B-10)". A callee cannot consume its own return value as an input. **Fix:** in §1.1 state that the `entry_id` member of the incoming `VecLSQUop` is **don't-care/ignored** and that the record's `entry_id` (§2:70) is latched from the return; route the Block §3.5(a) comment to say the field is an *output* of the dispatch pass, echoed for downstream consumers (MergeBuffer `alloc_slot`, VSQ/VLQ).

#### RVV-28 (L) — §0 claims "`uop_id` … **ONE definition**, Block §0" while the cited authority carries two
Vec §0:28 defines `uop_id := (entry_id, uop_idx)` and cites Block §0 as the one definition — but Block §0's **Uop** row says "the uop identity is **`(rob_idx, uopIdx)`**", Block §3.5(a) #3 repeats "`(rob_idx, uopIdx)` — the `uop_id` of §0", and **ADR 0043 §8** rules "the per-uop key is `uop_id = (rob_idx, uopIdx)`". Block §0's separate `uop_id` row is the `(entry_id, uop_idx)` form. Two definitions therefore coexist in the cited authority and in the ADR. VectorLSQ's `(entry_id, uop_idx)` form is *sound* (and, as §1.2:55 itself notes, redundant — "`entry_id` … already discriminates sibling uops"), but the "ONE definition" claim is not true at HEAD and an implementer of VSQ/VLQ/StoreUnit could pick either. **Fix:** keep the form, soften the claim to "the definition this file uses is Block §0's `uop_id` row (`(entry_id, uop_idx)`); Block §0's Uop row, Block §3.5(a) #3 and ADR §8 still spell the pair `(rob_idx, uopIdx)` — **routing item**, one spelling must win". Route to Block + ADR.

#### RVV-29 (L) — Participation is applied "at cflow formation" using `vl_eff`, a post-fault value unknowable at formation
Vec §2:83 ("Participation is applied **at cflow formation** (Vector-STA/LDU): element indices in `[vstart, min(vl, vl_eff)) ∩ mask` participate") and §4 #1:138; the same wording at LoadUnit §3.1a #1. Block §0 defines `vl_eff := fault_elem` only when a `fof` fault lands, i.e. **after** the access that faults. At the pre-access coalesce stage `vl_eff` can only be `vl`; elements later truncated are handled downstream (MergeBuffer §3.4 #3 "elements ≥ `fault_elem` become don't-care; their late arrivals are dropped"). **Fix:** "…`[vstart, min(vl, vl_eff)) ∩ mask`, where **`vl_eff = vl` at formation** and a `fof` truncation is applied at the MergeBuffer (MergeBuffer §3.4 #3) — cflows already generated for truncated elements are dropped there, not un-generated."

#### RVV-30 (L) — §8's open-item list omits three vector gaps whose vector-side home is this file
Vec §8 lists g-V1, g-V2 (closed), g-V3, g-V4, g-V5, L10, the `accept_vec_uop` naming pin, R6 (closed) and the `field_idx` item — but **not** **[g-V6]** (Q40 re-write-vs-skip; Vec §3.6:134 states the per-uop fire and §3.5 #3:130 the no-access re-issue, so the pin is visible from here), **[g-V7]** (whole-chunk × first-fault; the whole-chunk *flow model* is Vec §2:78/§3.4:119), or **[g-V8]** (`seqnum`; MergeBuffer §8 #3 presumes it rides `alloc_slot`, and Vec §1.2:55's `alloc_slot` payload — mirrored verbatim by MergeBuffer §1.1:44 — has **no `seqnum` field**). All three are carried only by MergeBuffer §8. **Fix:** add cross-ref entries to §8 ("[g-V6]/[g-V7]/[g-V8] — open, owned by MergeBuffer §8 #1/#2/#3; the vector-side surfaces they touch here are §3.6 / §2+§3.4 / §1.2's `alloc_slot` payload"), and either add `seqnum` to §1.2's `alloc_slot` payload or record that g-V8's presumed carrier does not carry it.

#### RVV-31 (L) — Two small hygiene items
**(a)** LRQ §1.1:37's `generation_alloc` payload field is named **`cf_low`** — an undefined symbol (presumably "cflow list"); no other spec uses it and §2/§3.1 speak of "cflows". Rename to `cf_list` or `cflows`.
**(b)** The load side of ADR §11's "**cflow translate Nack = entry-driven retry**" is addressed nowhere in either file: LoadUnit §3.2's `translate_result` is a 3-way **hit / fault / miss** with no Nack class, and LRQ's cause set has no Nack cause (§0:23 rules `C_NK` out of existence with I10). ADR §11's Nack bullet names only "the PSQ/ORB entry", so the load side is **ADR-silent** — correctly not invented, but not recorded either. **Fix:** add one line to LRQ §8 ("**[g-L13]** the load-side translate Nack: ADR §11's entry-driven retry names only the PSQ/ORB entry; LoadUnit §3.2's 3-way has no Nack class and no cause houses one. Either the DTLB never Nacks a load (state it) or a Nack maps to `C_TM` on the entry's own re-translation (needs a ruling).") and route to LoadUnit + DTLBProbeCL.

