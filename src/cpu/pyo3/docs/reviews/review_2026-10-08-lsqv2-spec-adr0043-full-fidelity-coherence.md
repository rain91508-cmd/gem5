# LSQv2 Spec Set — Full Fidelity + Coherence Review against ADR 0043 and its Plan-Sets

**Date:** 2026-10-08
**Reviewer:** main agent (per explicit instruction to override the parallel sub-agent dispatch)
**Working tree:** `/mnt/envd/gem5` (`pycpu`), docs synced from the server working tree (`ma.chenp.win:8800/gem5`, which is newer than git HEAD `3dd6b98e2c` — ADRs 0035–0043 and the `LSQv2_*` set are uncommitted there).
**Authority under review:** ADR 0043 (§1–§20) + the three plan-sets (`2026-10-02-plan-set-lsq-v2.md`, `…-spec-set.md`, `2026-10-03-…-refinement.md`).
**Object:** the 15 `LSQv2_*` spec files + `docs/superpowers/o3_execute/CONTEXT.md`.
**Baseline for delta:** the six-review adjudication `response_2026-10-07-lsqv2-six-review-adjudication.md` (all six reviewed `eabc1d9e62`). This pass re-derives claims first-hand from the current text.

---

## 1. Method

Per ADR 0043 §20's closing note, a ruling is verified as a **per-ruling checklist** through two mechanical gates, not a per-file wave:

- **GATE-1 — live-open-flag census:** grep for open markers *and* for staleness of a register/§0/§7 cell against the surviving ruling.
- **GATE-2 — W-row seam matrix:** for each producer→consumer edge, does the payload agree, does the row exist.

Plus a **§12–§20 Homes coverage table** (every ruling grepped for its declared home files) and a **coherence/clear/self-contained** read of the densest specs (PSQ in full, VectorLSQ in full, Block §0–§3.5, parent §1.2b/§3.x, LoadUnit/StoreUnit M4 consumers, TB).

---

## 2. Verdict

**Fidelity: high.** Every §12–§20 ruling named in the ADR's "Homes:" lists resolves to a matching statement in the spec body of the cited files. The four defect classes the 2026-10-07 adjudication mapped (6 MECH, 11 SEAM, ~21 REGISTER, ~10 RECORD) are **closed** in the current text — re-derived below (§5, §6).

**Coherence: substantially coherent, with two real residual defects — both introduced by §20 itself, not carried from `eabc1d9e62`:**

| ID | Severity | Class | Summary |
|---|---|---|---|
| **F-1** | **HIGH** | self-containment (new in §20) | The §20 record-split parks VectorLSQ's per-uop dispatch→issue state on the **IQ entry** as "an interface the LSQ requires of the IQ", but no W-row or port declares the LSQ→IQ write edge, and the claim "every execute port carries `iq_local_id`/`cluster_id`" is **false for the vector ports**. |
| **F-2** | **MEDIUM** | record-layer residue (new in §20) | `PSQ §8 [g-2]` tombstone restates the "ORB absorbs one uop's over-reservation / holds at every tier" claim that **ADR §20 explicitly struck**, contradicting the corrected Block §2.4/§2.6 and §20 itself. |
| **F-3** | LOW | clarity | ORB marks counted in `stale_count` while `mark_stale`/ORB-no-drain rules read as PSQ-array-only; self-consistent but unstated. |
| **F-4** | LOW (known) | compliance | Change-history prose embedded in normative §0 / §7 (§254 parent wave-history block, 865 ruling-citations set-wide) — the pre-existing COMPLY class, not re-litigated as a new defect. |

**No settled mechanism was re-opened** — this is the eighth consecutive wave where the architecture survives unchanged; only propagation and one §20 boundary assumption fail.

---

## 3. Fidelity coverage matrix (§12 → §20)

Each row = an ADR ruling, its declared Homes, and the verified landing site in the current text.

| Ruling | Declared Homes | Verified landing | Status |
|---|---|---|---|
| §12 R1 `sq_snap` pre-own-reserve | Block §3.5(a)/§6.3, LoadUnit, VSQ, RAW | "before the instruction's own SQ/LQ" → 4 files (RAW,LoadUnit,VSQ,Block) | ✅ |
| §12 R2 PSQ owns `PSQCredits` | PSQ, parent | Block §0 `PSQCredits` row + `parent §12 R2` deletion of `state_psq_credits`; `free_credits` single site (PSQ §2/§3.0) | ✅ |
| §12 R3 LRQ allocate at generation | Block/LoadUnit/LRQ | "at generation" → 6 files; `generation_alloc` returns `lrq_idx` (LRQ §1.1/W6a) | ✅ |
| §12 R4 RETIRE vs FREE named | PSQ/VSQ/Block | PSQ §1.2/§3.5, VSQ §3.2; two triggers incl. M3 placeholder | ✅ |
| §13 R5 visibility hold / R1 amend | Block/PSQ/VSQ/parent | "PSQ-resident AND its RAW check" → 4 files; `set_can_wb` three conjuncts | ✅ |
| §13 R6 `SEGMENT∧nf=0` hard-raise | VectorLSQ §3.1 | VectorLSQ §2/§3.1 #1/§6 `test_nf_encoding.py` | ✅ |
| §14 G-1 deferred RAW fire + vacuous carve-out | PSQ/RAW/Block | "deferred fire" → 7 files; PSQ §3.9 third site, `once per (cflow, epoch)` → 5 files | ✅ |
| §14 G-2/E5 VLENB beat + width align | Block/PSQ/StoreUnit | `VLENB` → 8 files; `LoadToDCacheReq(paddr,size,data,bank_map,…)` (Block §287) **symmetric** — closes V2 | ✅ |
| §14 G-3 retire_ready frontier + settled escape | Block/parent/PSQ/VSQ | `retire_ready_frontier` → 4 files; G-3 AMENDMENT escape (PSQ §3.4/§3.8) | ✅ |
| §14 G-4 RAR owns lifetime / G-5 match-site-only / G-6 squash+refetch / G-7 tlb split / G-8 fold-into-visibility | RAR/RAW/LoadUnit/LRQ/parent | "squash + refetch, unconditionally" → 3 files; `visibility_frontier` → 9 files; `stale_epoch` → 4 | ✅ |
| §15 R1 PSQ computes cancel return (amended by §20 M2) | PSQ/VSQ | PSQ §1.1/§3.0/§3.7 — keyed `vsq_id`; parent §3.2 order 3 no `credit_return` | ✅ |
| §15 R2 zero-participation vacuous complete | MergeBuffer/VLQ | "completes VACUOUSLY" → 5 files; TB `test_empty_participation_uop.py` | ✅ |
| §15 R3 generation handle | LRQ/LoadUnit | `generation_alloc` → `[(lq_idx,lrq_idx)]` (W6a) | ✅ |
| §15 R4 cross-line = 2 cflows; **UQ DELETED**; `nsLsElem=2` scalar | Block/PSQ/StoreUnit/parent | "UnalignQueue" appears only as **deleted/struck** (10 files); `nsLsElem = 2` → 6 files | ✅ |
| §15 R5 G-11 scope = uop record only | VectorLSQ/LoadUnit | LoadUnit §2 `state_coalesce` scope note + VectorLSQ | ✅ |
| §16/§17 grill (g-1…g-PE) | 15 files | `ORBSize = PSQSize/4` → 4 files; `slvpredctl.VEC_LFST_ENABLE` bit 9 `0x5C2` → 3 files; `data_ready_frontier` 5th → 6 files | ✅ |
| **§20 M1 sta_done** | Block/PSQ/parent/VSQ | "sta_done" → 5 files; `sta_done[vsq_id]` at write_addr edge, PRE-STA HOLDS / DRAINED LEAVES / EXCEPTING PASSES three cases (PSQ §3.4) | ✅ |
| **§20 M2 reserve_credits keyed vsq_id** | PSQ/VSQ/parent | `reserve_credits(tid, [(vsq_id, nsLsElem)])` (PSQ §1.1, parent §3.1); `nsLsElem_resv[vsq_id]` (§2) | ✅ |
| **§20 M3 placeholder vacuous free** | VSQ/PSQ | "no cflow link list" → 2 files; second trigger = VSQ retire edge, `uop_drained` not overloaded (PSQ §3.5) | ✅ |
| **§20 M4 shape on execute ports** | Block/LoadUnit/StoreUnit/VectorLSQ | `(vecMode, eew, nf, vl, vstart, nsLsElem)` → 6 files incl. TB stub; LoadUnit §3.1a/StoreUnit §1.1 read it | ✅ |
| **§20 M5 store-side is_frag1 = line index** | StoreUnit/Block/PSQ | StoreUnit §1.1/§3.1 #3; Block §2.1 row; **but see F-1/F-3 note on PSQ §0 "LOAD-ONLY"** | ✅ (mechanism) |
| **§20 M6 write_addr per-cflow** | PSQ/StoreUnit/Block | "one slot per call" → 4 files; `[g-5-adjacent]` inference struck; credit release re-homed to first call | ✅ |
| **§20 W4a/W4b reconciliation** | parent/PSQ/StoreUnit/VSQ | parent W4a = DTLB re-issue only, W4b = both PSQ RAW fires; §17 sentence struck | ✅ |
| **§20 ORBSize §2.3-vs-§17** | ADR/Block | Block §2.4 line 190/§2.6 line 233 corrected ("§2.3 = rationale; PSQCredits ≥ MaxFlowNum is the ONLY liveness constraint") — **but PSQ §8 tombstone stale → F-2** | ⚠️ |
| **§20 ls_insts split / VecUopEntries DELETED** | Block/VectorLSQ/PSQ/… | `ls_insts` → 11 files, `VecUopEntries` → only DELETED/stuck cites — **but the IQ-entry home is undeclared → F-1** | ⚠️ |
| **§20 elem_to_cflow per-entry / xlate_epoch stored / link_head / stale_count export / vsq_ids naming / nuke store_vsq_id / write_data signature** | as listed | all resolve in cited homes (PSQ §2/§3.1/§1.2; RAW §3.3/§3.4; StoreSetCL §1.1) | ✅ |

---

## 4. GATE-1 — live-open-flag census (clean)

Per-file count of live open markers (`STILL OPEN`/`**OPEN**`/`[OPEN`): **all 15 files = 0**, except:
- **MergeBuffer** (5) — all are `[g-V6]`…`[g-V10]` **CLOSED/TOMBSTONED** rows quoting the pre-ruling text; not live opens.
- **Block** (1) — `ls_insts[]` depth "the exact value is an open parameterization item"; this is a **legitimate** §20-sanctioned OPEN (ADR §20 deliberately fixes no constant).

No §8 register presents a ruled flag as still-open. The ~21-site stale-open class from `eabc1d9e62` is **closed**.

---

## 5. GATE-2 — W-row seam matrix (the six reviews' dominant unit)

| Seam | Producer→consumer | Payload agreement | Status |
|---|---|---|---|
| **W2 execute_vec_load** | parent → LoadUnit/VectorLSQ/TB | `(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand, vma_mask, old_vd, mb_index, lq_idx, vecMode, eew, nf, vl, vstart, nsLsElem)` — identical at Block §3.5(a):364, parent:55, LoadUnit:59, TB:67 (V10 four-site divergence closed) | ✅ |
| **W2a vec_exec_context** | parent fires (M17) → MergeBuffer | single producer, VectorLSQ does not double-fire (VectorLSQ §1.2, `test_exec_context.py`) | ✅ |
| **W4 / W4a / W4b** | STA / DTLB re-issue / both PSQ RAW fires | §20 reconciliation applied: W4a = re-issue only, W4b = promotion + deferred fire; §17 sentence struck; 13 sites cite consistently | ✅ |
| **W6a/W6b** | LRQ birth / s3 fate | `generation_alloc` returns `[(lq_idx, lrq_idx)]`, `enqueue` carries it back; no bare `W6` (census 28 rows) | ✅ |
| **W18a/W18b** | dispatch → Q-5′ pending table | `mb_index` in the latch field list (§1.2b W18a line 74) — resolves the prior W18a/§3.7 mismatch | ✅ |
| **W19b set_store_delivery_done** | StoreUnit VStd → VectorLSQ | names `uop_id=(vsq_id,uop_idx)`; consumer-side only in VectorLSQ §1.3 | ✅ |
| **W20 uop_drained** | PSQ drain pop → VSQ FREE | event edge, strict meaning preserved (not overloaded for placeholder, M3) | ✅ |
| **W14 mdp_wakeup** | StoreSetCL → parent → LRQ | `vsq_ids` spelling unified §20 (parent W14 + LRQ §1.2 corrected from `sq_idxs`) | ✅ |
| **W7 violation** | RAW `nuke_out` → StoreSetCL | store operand = `store_vsq_id` (RAW §3.4, StoreSetCL §3.2 #0) — third re-key instance | ✅ |
| **PSQ→parent stale_count** | PSQ export (union PSQ∪ORB) → parent W16 | `tlbi_sync_comp` store term now has a producer | ✅ |
| **IQ entry (M4/§20 record-split)** | VectorLSQ dispatch → IQ entry → execute port | **no W-row declares the LSQ→IQ write; vector ports lack `iq_local_id`/`cluster_id`** | ❌ **F-1** |

---

## 6. Re-derivation of the prior six-review classes (all closed)

Verified directly from the current text, mirroring the adjudication's §2 table:

- **V1 is_before inversion → FIXED.** Block §0:58 now reads `is_before(a,b) ≡ 0 < ((b − a) mod 2N) < N` "a strictly older" — operand order matches the prose and ADR 0042; `is_after` defined on the same row (D1/D3); RAW:23 cites it, redefines nothing.
- **V2 load beat half-applied → FIXED.** `LoadToDCacheReq(paddr,size,data,bank_map,idx,is_frag1,memory_type)` at Block:287 and LoadUnit:72 — symmetric with G-2.
- **V6 storeList.pc → FIXED.** StoreSetCL §1.1:45/§2 `storeList` record now carries `pc` (the `[g-store-pc-carrier]` resolver input).
- **V10 execute_vec_load arity → FIXED.** all four sites 16-field (see W2 above).
- **V13 parent 1-credit → FIXED.** parent §3.1 #1:178 reads **2-credit** (`nsLsElem = 2`, ADR §15 R4); the "1-credit" struck note is present.
- **V15 whole_line polarity → FIXED.** RAW:16 and LQSupport:105 both state `whole_line` **widens** the match.
- **V17 stale-open class → FIXED** (GATE-1 clean).
- **V18 TB squash 0 occurrences → FIXED.** `squash` now appears (redirect/squash injection, F-22).

---

## 7. Findings

### F-1 (HIGH) — the §20 IQ-entry home is undeclared inside the spec set

ADR 0043 §20 (line ~236) and the specs that applied it (Block §2.2:177, VectorLSQ §0/§1.1/§4/§6.4) move the VectorLSQ per-uop dispatch→issue state — `entry_id`, `mb_index`, `dest_vec_reg`, reservation-echo validation — onto the **IQ entry**, described as *"an interface the LSQ requires of the IQ … recorded as a requirement, not an edit here"*, justified by *"the LSQ already addresses it by the `iq_local_id`/`cluster_id` every execute port carries"*.

Two gaps, both introduced by §20:
1. **No producer edge.** VectorLSQ *creates* `mb_index`/`entry_id` at dispatch (`accept_vec_uop`, §1.2/§3.1) and expects to re-read them on the `execute_vec_load` payload at issue ("travels via the IQ entry and this payload", §3.2 #1). No W-row, port, or Block §3 table declares how the LSQ **writes** those values **into** the IQ entry at the dispatch edge. The IQ is an external block, so within the 15-file set the round-trip is not self-contained — it rests on an unstated external contract.
2. **"every execute port carries `iq_local_id`/`cluster_id`" is false for the vector ports.** The vector port payloads (Block §3.5(a):364–365, parent W2:55, TB:67) carry `(tid, rob_idx, uop_idx, …)` and **no** `iq_local_id`/`cluster_id`. Only the **scalar** `execute_load`/`execute_store_addr` (Block §3.1:274–275) carry them. So even the addressing mechanism §20 relies on to "reach the uop's own IQ entry" is not present on the vector surface the ruling targets.

**Impact:** an implementer of the vector path cannot form the IQ-entry read/write loop from the spec set alone; the record-split's "the IQ's own depth is the bound, sizing deleted by construction" argument (§2.2) is sound **only if** that interface is stated.
**Recommended action (architect):** either (a) declare the LSQ→IQ interface — the dispatch echo (W1) writes `{entry_id, mb_index, dest_vec_reg}` into the IQ entry and the vector execute ports **add** `iq_local_id`/`cluster_id` (matching the scalar ports) so the entry is addressable — as an E4-class extension with a Block §3 row + a W-row; or (b) re-home those fields back onto a named in-LSQ per-uop carrier. Do not leave it as a bare external-block assumption.

### F-2 (MEDIUM) — `PSQ §8 [g-2]` tombstone contradicts ADR §20

`PSQ §8` `[g-2]` CLOSED note (line 343) states the ORB sizing basis as *"must absorb one uop's over-reservation (≤ MaxFlowNum) plus slop, and `ORBSize = PSQSize/4` satisfies `ORBSize ≥ MaxFlowNum` at every tier by construction (tight at parity 16=16, and … 20 ≥ 16 scaled)"*.

ADR §20 (ORBSize reconciliation) **struck exactly this**: it holds that *"the ORB must absorb one uop's over-reservation"* is a **performance** expectation that does **NOT** hold at `MinimalLsqV2Config` (`ORBSize = 4 < MaxFlowNum = 16`), and struck Block §2.2/§2.4's *"holds at every tier"* claim; the only liveness bound is `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` (20 ≥ 16, which the note also states but frames under the wrong heading). Block §2.4:190 and §2.6:233 were corrected per §20, but the PSQ §8 tombstone was not — the §20 "delivery unit" failure mode recurring one generation later, at the register layer.

**Impact:** medium — a text-only contradiction; an implementer reading the PSQ §8 tombstone re-learns a struck claim. No mechanism changes.
**Recommended action:** rewrite the PSQ §8 `[g-2]` note to §20's wording (formula `ORBSize=PSQSize/4` is the size; the dispatch→STA window is the rationale; the "holds at every tier" over-reservation absorb claim is struck; `PSQCredits ≥ MaxFlowNum` is the sole liveness constraint). Add it to the §20 checklist so the sibling registers re-read.

### F-3 (LOW) — ORB mark coverage unstated

`PSQ §1.2:54` counts `stale_count` over "the PSQ array **and the ORB array**", and §1.3/§3.9 issue entry-driven `translate_req` for stale/Nacked **ORB** entries; but §0/§3.9 phrase `mark_stale` as PSQ-array-resident ("sets `no_valid_translation` on every in-flight translated entry"). The two are reconcilable (ORB entries are "this structure's" entries under §2's per-thread record), but "mark_stale also marks ORB entries" is never said outright. **Action:** one clause in §3.9.

### F-4 (LOW, known) — compliance (change-history in normative regions)

The pre-existing COMPLY class persists (~64 hits / 865 ruling-citations set-wide; worst at parent §7:254, a full wave-history block inside a §7; change-history prose in §0 frozen-decision regions). This is a **clarity/self-containment-of-the-frozen-region** concern, not a buildability one, and was already accepted as post-Mech queue Pass-4/Pass-5 work. Not re-litigated here.

---

## 8. Overall

The LSQv2 set now carries the full ADR 0043 authority (§1–§20) faithfully in the mechanism layer: the eighth-wave reviews found **no** re-opened mechanism, GATE-1 and GATE-2 are clean except the two §20-boundary items above, and the entire `eabc1d9e62` defect map (MECH/SEAM/REGISTER/RECORD) re-derives as closed. The spec set is **buildable** except at **F-1**, which is the one place where the §20 record-split pushes a required interface outside the 15 files without declaring it. F-2/F-3/F-4 are text/compliance fixes with no architectural change.

**Suggested sequence:** (1) rule F-1 (it is the only item needing an architect decision + an E4-class interface), (2) mechanical sweep for F-2/F-3 (add to §20's per-ruling checklist so siblings are re-read), (3) Pass-4/Pass-5 compliance as already planned, then Batch-1.
