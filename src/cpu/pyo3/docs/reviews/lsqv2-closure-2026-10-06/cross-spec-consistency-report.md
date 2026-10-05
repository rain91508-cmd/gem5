# LSQv2 Whole-Set Cross-Spec Consistency Sweep

**Reviewer role:** 1 of 10 parallel independent reviewers — owner of the *seams between all 15 specs* (vocabulary uniformity, producer/consumer interface agreement, parameter/width agreement, cross-reference & link integrity, retired-term leakage, line-ending hygiene).
**Mode:** DOCS-ONLY. No repo file was edited; no tests run. The only write is this report.
**Authority baseline:** ADR 0043 (read in full — §12 R1–R4, §13 R5–R6 + R1 amendment + liveness invariant), `.qoder/skills/pyo3-debug/IMPORTANT.md` (spec-first + ADR-supersession), Block §0 (concepts) / §2 (parameters/widths) as the declared normative homes for shared vocabulary.
**Set audited:** the 15 `LSQv2_*.md` under `src/cpu/pyo3/docs/block_spec_cl/`.

---

## §0 Method, tooling, and positive controls (mandatory disclosure)

**Tooling caveat honored.** Every search ran INSIDE WSL against a local copy (`/tmp/lsqv2/`), never over the `\\wsl.localhost\...` UNC mount (which the task warns produces silent false-negatives / `os error 1450`). Setup: `mkdir -p /tmp/lsqv2 && cp .../block_spec_cl/LSQv2_*.md /tmp/lsqv2/` (+ ADR 0043 → `ADR0043.md`, CONTEXT.md). Scripts were written to `C:\Users\chenpeng\AppData\Local\Temp\lsqv2-review-2026-10-06\`, `tr -d '\r'` into `/tmp/`, and run via `wsl.exe -d Ubuntu-22.04 -- bash /tmp/x.sh`. (The UNC working directory also dropped mid-session — `EIO`/`UNKNOWN` on `Read` and "Working directory does not exist" on `Bash`; worked around with a local `dir_path` and WSL-side `sed`/`cat`, exactly the prescribed fallbacks.)

**Positive controls (known-present strings — all returned non-zero, so grep was live):**
| control | target | result |
|---|---|---|
| `sq_snap` in Block | expect >0 | 18 |
| `uop_id` in Block | expect >0 | 16 |
| `PSQSize` in Block | expect >0 | 11 |
| `visibility` in RAW | expect >0 | 21 |
| `visibility_frontier` in RAW | expect >0 | 16 |
| `§` in Block | expect >0 | 194 |
| `nf` in VectorLSQ | expect >0 | 25 |

**Negative controls (absent strings — all returned 0/none):** `ZZZ_NOT_PRESENT_XYZ`, `QQQ_NOPE`, `QQQ_NOPE_QQQ` → 0 in every run.

**Null results relied upon were independently confirmed by reading the verbatim lines, not just counts:** LoadUnit `uop_idx`=0 (both signature lines read raw, CS-1); Block `sq_empty`=0 (§3.6 text read raw, CS-3); Block `RarIdxW`/`RawIdxW`=0 (width table read raw, CS-4); Block `SSITEntries`/`LFSTEntries`=0 (§2 read raw, CS-11). No `os error 1450` or silent-fail was observed; the controls prove the searches were sound.

---

## Summary

The set is **highly consistent at the seams** — the fix commit's headline claims verify: `uop_id := (entry_id, uop_idx)`, `sq_phys_idx ≡ VSQ id`, and `sq_snap` = pre-own-reserve VSQ id are uniform across the set; R5 and R6 propagated coherently; links, section cross-refs, parameter values, and line endings are clean; retired terms appear only in struck/historical context. **11 seam defects remain**, mostly low-severity documentation drift left behind by the M4/M5/M18/g-P2 fix waves. Two are MEDIUM (a canonical interface signature that missed the M18 `uop_idx` fix, and a superseded release-key that survived R5 in RAW §0).

| id | sev | axis | one-line |
|---|---|---|---|
| CS-1 | MED | interface / retired-signature | LoadUnit `execute_vec_load` omits `uop_idx` (M18) that every other spec carries |
| CS-2 | MED | retired-key leakage | RAW §0 I17 bullet still states the release test on `st_addr_ready_frontier` (R5 replaced it with `visibility_frontier` two bullets above) |
| CS-3 | LOW-MED | interface enumeration | Block §3.6 publication-table enumeration is stale vs parent §3.4 (omits `sq_empty` M5; calls `tlb_walk_done` a "pulse", parent M4 made it a level) |
| CS-4 | LOW-MED | width homing (L7) | `RarIdxW`/`RawIdxW` defined locally, not homed in Block §2; Block §3's absolute "no local IdxW=ceil(log2) line exists" is false for 6 sub-specs |
| CS-5 | LOW | vocabulary | VLQ uses deprecated `LqIdxW`; Block L4 rules `LQIdxW` canonical |
| CS-6 | LOW | vocabulary | Block §0 names `ldWbPtr`; all consumers spell `ld_wb_ptr` (no alias recorded) |
| CS-7 | LOW | vocabulary / xref | parent W14 says `wakeup(sq_idx)` + cites Block §6.3; canonical is `mdp_wakeup(…, vsq_id)` and §6.3 has no wakeup text |
| CS-8 | LOW | vocabulary | R5 fact spelled `raw-check-complete` (PSQ/Block) vs `check_complete`/`check-complete` (VSQ) |
| CS-9 | LOW | vocabulary | frontiers bare (`st_addr_ready`/`drain`/`visibility`, Block+LRQ) vs `_frontier`-suffixed (parent/RAW/StoreSet) |
| CS-10 | LOW | stale status note | VLQ §1.1/§7 call MB's `mark_committed` payload an open residual; MB §1.2 already landed `(lq_idx, rob_idx)` |
| CS-11 | LOW | I2 tension | StoreSet bare numerics (`SSITEntries=1024`, `LFSTEntries=64`, `ssid[6]`) not homed in Block §2 |

---

## Findings (with file:line evidence)

### CS-1 — MEDIUM — LoadUnit `execute_vec_load` omits the M18 `uop_idx` selector
`LSQv2_LoadUnit_SubBlock_Spec.md:16` (§0) and `:59` (§1.1) both give:
`execute_vec_load(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])` — **no `uop_idx`**. `uop_idx`/`uopIdx` occurs **0 times in the entire LoadUnit spec**.
Every other carrier of this port includes it: Block §3.5(a) canonical (`:307`), parent W2 (`LSQv2_LSQParentCL_SubBlock_Spec.md:52`), VectorLSQ §1.1/§3.2 (`:47`,`:102`), the store twin `execute_vec_store` in StoreUnit §1.1 (`:53`), and TestbenchInjection (`:59`, which explicitly warns "the stub MUST supply a distinct `uop_idx` per emitted uop or the DUT cannot address it").
Block §3.5(a) is explicit: *"without it neither the `sta_issued` marking nor the `mb_index` join can address a specific uop mid-instruction"* and *"any `(tid, rob_idx)`-only payload in a sub-block spec is a defect to align."* LoadUnit is exactly where the vector-load coalesce + `mb_index` join happen (§3.1a). This is both a producer/consumer signature mismatch and a pre-M18 signature leakage, in the set's own named defect class.
*Contrast (not a defect):* MergeBuffer's `alloc_slot` (`:44`) omits `uop_idx` **by sound explicit reasoning** — it carries `entry_id` (= the uop-unique `lq_idx`) instead; the vector *execute* ports carry no `lq_idx`, which is why they need `uop_idx`.

### CS-2 — MEDIUM — RAW §0 retains the superseded `st_addr_ready` release key
`LSQv2_LoadQueueRAW_SubBlock_Spec.md:21` (§0, the "ADR 0043 §10 (VSQ-id frontiers, I17)" bullet):
*"the release test is `is_not_before(st_addr_ready_frontier, sq_snap)` over VSQ ids."*
This contradicts, in the same file: `:19` (§0 R5 bullet) — *"the release condition is `is_not_before(visibility_frontier, sq_snap)` … `is_before(st_addr_ready_frontier, sq_snap)` is stricter-or-equal in the wrong direction for the release test … and is therefore **replaced, not supplemented**"*; `:56` (§1.3 — `st_addr_ready_frontier` demoted to "diagnostic/status read only … this spec NO LONGER uses [it] as its registration/release key"); `:57`/`:93` (§1.3/§3.2 key on `visibility_frontier`); and Block §0 I18 / §3.6. The R5 re-key (addr-ready→visibility) landed everywhere **except this one §0 line**, which still names the retired key as the release test. Directly at odds with the commit's "every superseded term now clears" / "R5 applied" claim.

### CS-3 — LOW-MED — Block §3.6 publication-table enumeration is stale vs the producer (parent §3.4)
Block §3.6 (`LSQv2_Block_Spec.md:324`) enumerates the parent status publication table as: the three frontiers, `rob_head`, `tlb_walk_done`, `mb_free_count`.
(a) **`sq_empty` missing.** Parent §3.4 (`LSQv2_LSQParentCL_SubBlock_Spec.md:140`) publishes `sq_empty[tid]` (M5 fix) and LRQ §1.2/§3.2 (`:54`,`:122`,`:124`,`:125`) normatively consume it for the `C_FF`/`C_MA`/`C_ST` wake disjuncts. `sq_empty` count in Block = **0**. Block §3.6 presents itself as the enumeration of that table, so it is incomplete.
(b) **`tlb_walk_done` "pulse" vs "level".** Block §3.6 calls it *"an epoch/event pulse"*; the producer parent §3.4/§1.2a (`:138`,`:43`) corrects it to *"an epoch-carrying LEVEL"* and marks the pulse form superseded (**M4 FIX — was "an epoch/event pulse" with no producing event**). Block §3.6 was not updated for M4/M5.

### CS-4 — LOW-MED — Width homing (L7): `RarIdxW`/`RawIdxW` have no Block §2 home; Block §3's absolute claim is false
Block §2 (`:107` ff) is "the one width home … index widths are defined here too (not locally in the sub-block specs — L7)"; Block §3 (`:216`) states *"no local `...IdxW = ceil(log2(...))` line exists in any `LSQv2_*` spec (L7)."*
But `RarIdxW`/`RawIdxW` are **absent from Block §2** (Block mention count = 0) and are defined only locally: `LSQv2_LoadQueueRAR_SubBlock_Spec.md:31` `RarIdxW = ceil(log2(RARSize))`; `LSQv2_LoadQueueRAW_SubBlock_Spec.md:33` `RawIdxW = ceil(log2(RAWSize))`. Additionally, literal `XIdxW = ceil(log2(...))` lines exist in VLQ (`:27`), VSQ (`:31`), PSQ (`:33`), VectorLSQ (`:32`) — contradicting Block §3's absolute "no … line exists." (PSQ/VectorLSQ preface "Widths per Block §2:" — a citation; VLQ/VSQ/RAR/RAW preface only "Widths:". Block §2 line 123 sanctions "formula unchanged there; only the home moved," so the substantive gap is RarIdxW/RawIdxW, which have no home at all.)

### CS-5 — LOW — VLQ uses the deprecated `LqIdxW` spelling
Block §2 L4 note (`:126`): *"`LQIdxW` (not `LqIdxW`) is the canonical spelling."* `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:16` and `:27` use `LqIdxW` (2×) and never `LQIdxW`. L4 defers alignment to "their next pass," so it is a known outstanding item — but it is a live contradiction of an explicit Block naming ruling.

### CS-6 — LOW — `ldWbPtr` (Block §0) vs `ld_wb_ptr` (all consumers)
Block §0 concept table (`:48`), §4 (`:344`), §6.1 (`:423`) name it `ldWbPtr` (camelCase, 3×; `ld_wb_ptr` = 0). Every implementer/consumer spells it `ld_wb_ptr`: VLQ 8×, RAR 9×, LRQ 3× (LRQ also mixes in `ldWbPtr` 1×). Block §0 is the declared vocabulary home yet does **not** list `ld_wb_ptr` as an alias (contrast the `uop_id` row, which enumerates its three legacy spellings). Same object; undocumented camel/snake split between the normative home and every consumer.

### CS-7 — LOW — parent W14 names the StoreSet→LRQ wake `wakeup(sq_idx)` and mis-cites Block §6.3
`LSQv2_LSQParentCL_SubBlock_Spec.md:65` (W14): *"LFST wakeup: `wakeup(sq_idx)` unblocks LRQ `C_MA` waiters (Block §6.3)."* Canonical name is `mdp_wakeup` (StoreSet producer §3.3 `:101`,`:106`; LRQ consumer §3.2 `:40`,`:124`), and `sq_idx` is the retired key spelling g-P2 migrated to `vsq_id` (StoreSet §3.3 `:171`). Block §6.3 (LR/SC/AMO flow, `:434`–`:446`) contains **no** wakeup/mdp text. Mechanism is intact (`mdp_wakeup` is spurious-benign; the frontier poll is the normative backstop), so this is cosmetic naming + a loose citation on one wiring row.

### CS-8 — LOW — R5 fact name spelled two ways across the PSQ↔VSQ seam
The two retire-gate facts: `raw-check-complete` in PSQ (8×) and Block (2×); `check_complete` (6×) / `check-complete` (7×) in VSQ (drops the `raw-` prefix). `cflow-resident` is spelled consistently. Producer (PSQ §3.4) and consumer (VSQ §3.2 #1b) agree on the relationship and both flag `[g-R5-facts]`, so this is cosmetic prefix/hyphen drift on a shared name.

### CS-9 — LOW — frontier names: bare vs `_frontier` suffix
Block §0 I17/§3.6 and LRQ use bare `st_addr_ready`/`drain`/`visibility`; parent §3.4, RAW, StoreSet use `st_addr_ready_frontier`/`drain_frontier`/`visibility_frontier`. Same three pointers (Block §0 I17 defines the bare names as the published prefix pointers). Systematic but benign; the suffixed forms are not recorded as aliases in Block §0.

### CS-10 — LOW — VLQ's cross-family status note about MergeBuffer is stale
`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:35` (§1.1) and `:191` (§7) say *"The only residual is MB §1.2's payload tuple — the `(tid, rob_idx)` form must gain the `lq_idx` (C1-6)."* But `LSQv2_MergeBuffer_SubBlock_Spec.md:55` (§1.2) already reads `(tid, [(lq_idx, rob_idx)])` and states *"The prior `(tid, rob_idx)` payload is struck."* The seam is aligned in substance; VLQ's note describing MB as unfixed is obsolete.

### CS-11 — LOW — StoreSet bare numeric capacities not homed in Block §2 (I2 tension)
`LSQv2_StoreSetCL_SubBlock_Spec.md:24`/`:63`/`:81`: `SSITEntries=1024`, `LFSTEntries=64`, `state_ssit[1024]`, `ssid[6]`, `& (SSITEntries-1)`. Block §2 has no `SSITEntries`/`LFSTEntries` row (count = 0). I2 (`LSQv2_Block_Spec.md:60`) says *"no spec … contains a bare numeric capacity … the only numeric literals are in §2 tables and the scaled-down config."* These are XS-parity predictor constants (StoreSet is performance-only for vectors per ADR 0043 §9), so arguably outside core LSQ sizing — but they are bare numerics outside §2 as I2 mandates. (`storeList = SQSize-class`, `:24`, also references `SQSize`, not a Block §2 parameter — Block has `VSQSize`.)

---

## Axes that PASSED (bounded, with controls)

- **Line-ending hygiene — PASS.** All 15 specs + ADR0043.md + CONTEXT.md are LF-only (0 CR bytes each via `grep -c $'\r'`; `file` reports "Unicode text, UTF-8 text" with no CRLF marker). No mixed/EOL defects.
- **Link integrity — PASS.** Every markdown `](...)` target across the 15 resolves (E1: 0 MISSING over ~40 distinct targets — all `LSQv2_*` siblings, `../superpowers/o3_execute/adr/0005…0043`, `../superpowers/o3_control/adr/0010`, `../xiangshan/xiangshan-lsq-spec.md`, sibling `*_Block_Spec.md`). All 20 referenced ADRs exist. plan-set + the review/response/fixlog docs exist. The two "NOT-IN-DOCS" tokens (`_SubBlock_Spec.md`, `_Test_Plan.md`) are placeholder fragments of `LSQv2_<Block>/…` / `<snake_case>_cl.py` in I8 & code-layout prose — not links.
- **Section cross-references — PASS.** Automated `(Abbrev §N.M)` existence check over all 15 found **0 broken refs**. The single hit ("RAW §3.6" in PSQ `:147`) is a regex false-positive: the bare `§3.6` there refers to PSQ's *own* §3.6 (ORB); "RAW" is the tail of "presented to RAW." All headings are uniform — every sub-spec has §0–§8 with §6 (red tests, I8) and §7 (v1 delta, I7) present.
- **Parameter / width values — PASS.** Every capacity/port quoted in a sub-spec matches Block §2.2/§2.3/§2.4: VLQSize 120/24, VSQSize 128/32, PSQSize 64/16, RARSize 96/24, RAWSize 56/12, LRQSize 120/24, MergeBufferSize 16/8, VStdEntries/VecUopEntries 8, LoadPorts 3, storeAddrPorts/storeDataPorts 2, V-ports 1, DcacheWritePorts=K. RAR 16-bit hash / RAW 24-bit key (`paddr[27:4]`) agree with LQSupport §3.1/§3.2. `nsLsElem ≤ MaxFlowNum` per-uop bound and the struck `SEGMENT=(nf+1)·(VLEN/EEW)` row are consistent (VectorLSQ §2 `:81`, Block §3.5(a) #1). (Only exception: CS-4 RarIdxW/RawIdxW homing, CS-11 StoreSet numerics.)
- **Retired-term leakage — PASS (one exception, CS-2).** `reqNum`, `lsqIdxStart/End`, `numLsElem`/`NumLsElemW`, `st_data_ready_vec`, `ByteMaskW`, `vec_inactive`, `paddr2`/`memory_type2`/`cross`, `StoreQueueMultiple`, `possible_load_violation`, `C_DM`/`C_BC`/`C_DR`/`C_NK`/`C_WF`/`C_MF`, `13-cause`, row-6b visibility park, `mark_range_committed`, `set_canWB`, `ic_drain`/`fence_complete`/`squash_complete`/`ldstq_count`/`ro_inst_executed` all appear **only** in struck / superseded / historical / "do not re-introduce" context. VectorLSQ's `is_load` (`:46`,`:70`) is a uop-record field (load vs store half), **not** the retired `translate_req is_load` — VectorLSQ issues no `translate_req` (verified: 0 matches). The only *live* superseded-key usage anywhere is CS-2 (RAW §0 `st_addr_ready` release test).
- **Shared-name uniformity (commit claims verified true).** `uop_id := (entry_id, uop_idx)` [stores `(vsq_id, uop_idx)`, loads `(lq_idx, uop_idx)`] consistent across Block §0 `:41`, VectorLSQ `:70`, StoreUnit `:249`, VSQ `:77`, MergeBuffer (K7). `sq_phys_idx ≡ VSQ id` (never `ps_idx`/`orb_idx`) consistent, with Block §0 `:42` / §2 `:116` / §8 `:549` **sanctioning** `sq_idx ≡ vsq_id ≡ sq_phys_idx` as one key space (so StoreSet's `sq_idx` and the widespread `vsq_id` are authorized aliases, not defects). `sq_snap` = pre-own-reserve VSQ id consistent across Block/LoadUnit/StoreUnit/RAW/VSQ/PSQ/StoreSet.
- **R5 propagation — PASS (except CS-2).** Visibility re-key (RAW §1.3/§3.1/§3.2), R1-amended store-retire gate with PSQ-produced `cflow-resident`+`raw-check-complete` facts consumed by VSQ §3.2 #1b, row-6b park struck (LoadUnit §3.4/§3.5, LRQ §3.2a), and the ORB-no-drain liveness invariant (PSQ §3.5/§3.6, Block I18) are coherent set-wide.
- **R6 propagation — PASS.** `SEGMENT ∧ nf=0` hard-raise consistent: ADR §13 → VectorLSQ §2 `:85-89` / §3.1 #1 `:95` / §6 `test_nf_encoding.py` `:171` / §8 #8 `:204` (former "neutral pending ruling" M15 posture explicitly struck) → Block §7 `:493` / §8 `:539` → TB.
- **Interface producer/consumer (strong agreements).** `vec_exec_context` (single producer = parent W2a, stated identically in Block/parent/MB/VectorLSQ/LoadUnit/TB — no double-fire), `create_vec_load`, `amo_old_value`+`amo_rec`, `set_can_wb(tid, vsq_id)` + retire-vs-free (R4), `generation_alloc` + `free_count ≥ k` (R3), `store_addr_writeback` (two arrival sites: STA-s1 / PSQ-promotion), `write_addr`, `violation_signal(kind)`, `snoop_inv→release`, `translate_req(cmd ∈ {ld,st,atom_w})` — all agree producer↔consumer. Parent W1–W18 wiring table and §3.4 publication table are the authoritative seam map and match the children (subject to CS-3/CS-7).

---

## Notes for the synthesizer
- CS-1 and CS-2 are the two that contradict the commit's "consistent end-to-end / every superseded term clears / R5 applied" declaration and should be re-fixed before the set is called done. CS-1 is the same M18/H4/C1-1 defect class the set already fixed in 5 of 6 carriers.
- CS-3…CS-11 are documentation-drift residues of the M4/M5/M18/g-P2/N2 fix waves (a producer moved ahead of a consumer's prose, or a canonical-spelling ruling not yet applied in one file). None breaks a mechanism; all are cheap alignments.
- CONTEXT.md (glossary) was spot-checked and aligns with Block §0 (sq_snap pre-own-reserve `:740`, frontiers `:684`, visibility `:768`, BytePresentW-replaces-ByteMaskW `:758`, nsLsElem/psLsElem with an explicit "avoid numLsElem" `:669`); its `numLsElem` mentions are historical/XS with retirement guidance — not a live leak.
