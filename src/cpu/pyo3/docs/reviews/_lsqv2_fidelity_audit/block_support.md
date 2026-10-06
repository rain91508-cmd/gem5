# LSQv2 Fidelity + Coherence Audit — Block / LQSupport / TestbenchInjection

- **Scope:** DOCS-ONLY review of the three specs below against ADR 0043 + the 2026-10-03 plan-set editorial fixes (B-14/B-15/B-16) and the unified naming list. No canonical file edited.
- **Specs reviewed:** `block_spec_cl/LSQv2_Block_Spec.md` (617 lines), `block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md` (154 lines), `block_spec_cl/LSQv2_TestbenchInjection_Spec.md` (107 lines).
- **Authority:** ADR 0043 (binding; supersedes plan-set vector sections). Plan-set §3.1a (static-count re-verification), B-14/B-15/B-16 (Gate-3 editorial), Gate-4 F-11 (§2.7 table).

---

## A. Faithful-update gaps

| ADR / plan ref | Status | Spec evidence (file:line) | Note |
|---|---|---|---|
| ADR §1 split hierarchy (instr→uops→flows→cflows) + bank geometry (banks=VLENB; VLEN-sized PSQ buffer; per-byte `bankaddr=log2(64/VLENB)`; one beat/cflow; bank-conflict splits; symmetric load+store) | **PRESENT** | Block §0 `Cflow` row (line 33); `Uop` row (line 34) | Full bank geometry reproduced verbatim incl. `line offset = n + VLENB·bankaddr[n]`. Symmetric load side named. |
| ADR §1 operand delivery B-6 cflow form (`execute_vec_load`/`execute_vec_store` gain `base_vaddr`/`stride`/`idx_operand[≤VLEN]`/`vma_mask[VLEN]`, read by ReadOperand Phase A; replay re-translates from LRQ stored resolved address) | **PRESENT** | Block §3.5 E4a (lines 314–323); §3.5(a) `VecLSQUop` (line 304); replay rule (line 323) | Signature table carries `uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN]`. Replay reads "LRQ entry's stored resolved address (line + `bank_map`)". |
| ADR §2.6/§2.7 sizing & parameters | **PARTIAL** | Block §2.1–§2.6 present (lines 132–214); **no §2.7 exists** | §2.6 credit-metered sizing is present and correct. The dedicated Block **§2.7 parameters table** that plan-set Gate-4 (F-11 pending item) called for is **absent** — there is no `### 2.7` heading anywhere in the Block spec. All the parameters themselves exist in §2.1–§2.3, so this is an editorial-structural gap, not a missing value. Low severity. |
| ADR §3.5(a) payloads (cflow E4a operand set) | **PRESENT** | Block §3.5(a) `VecLSQUop` (lines 282–304) + E4a table (lines 316–321) | All cflow operands present; dispatch carries no address operand (line 304). |
| ADR §11 credit-metered sizing (`PSQCredits = PSQ+ORB ≥ MaxFlowNum`; `LRQ ≥ MaxFlowNum`; `MB ≥ 8`; `RAR/RAW ≥ 2`; no instruction-level PSQ constraint) | **PRESENT** | Block §2.6 (lines 200–204); §2.2 tables (lines 149–164) | `PSQCredits = PSQSize+ORBSize ≥ MaxFlowNum` (200); `LRQSize ≥ MaxFlowNum` (201); `MergeBufferSize ≥ uopNum_max (=8)` (202); `RARSize ≥ 2 and RAWSize ≥ 2` (204); "NO instruction-level PSQ constraint exists" (200). Matches ADR §11 exactly. |
| ADR §14 G-2 (`StoreToDCacheReq` gains `VLENB`-wide beat + per-byte bank-address map; D-Cache data width aligns to `VLEN`; `LoadToDCacheReq` widens symmetrically) | **PRESENT** | Block §2.1 `ElemDataW` (line 146); §8 G-2 row (line 592) | "StoreToDCacheReq gains a `VLENB`-wide beat-data field plus the per-byte bank-address map … D-Cache read/write data width aligns to `VLEN` (LoadToDCacheReq widens symmetrically) … Supersedes the `[g-5]` flag". Closure recorded. |
| Plan-set B-14 (strike "capped by `vl`-derived participation" in Block §3.5(a) #1) | **PRESENT** | Block §3.5(a) #1 (line 307): "the 'capped by `vl`-derived participation' wording is deleted — B-14" | Explicit strike + cross-ref. |
| Plan-set B-15 (`numLsElem` from `(VLEN, EEW, vecMode, nf)`, drop `vl`) | **PRESENT** | TestbenchInjection §3 (line 58): "computes `nsLsElem` from `(VLEN, EEW, vecMode, nf)` … `vl` is NOT a formula term"; §6 test (line 93) | Derivation pinned; `vl`-sweep invariance asserted. |
| Plan-set B-16 (`vecMode` fixed at decode; alignment never selects mode) | **PRESENT** | Block §3.5(a) `vecMode` enum comment (line 296); TestbenchInjection §3 (line 57) | Both cite B-16 verbatim. |
| Unified naming: `uop_id := (entry_id, uop_idx)` | **PRESENT** | Block §0 (line 41); TestbenchInjection §3 (lines 56, 59) | Single definition; record key throughout. |
| Unified naming: `sq_phys_idx = VSQ id` | **PRESENT** | Block §0 (line 46); §3.6 (line 333); §6.3 (line 458); §7 (line 514) | Consistently the store-side age key; never a PSQ/ORB entry id. |
| Unified naming: `sq_snap` = pre-own-reserve VSQ id | **PRESENT** | Block §0 (line 47); §3.6 (line 333); §6.3 (lines 452–453) | "taken BEFORE the instruction's own SQ/LQ halves reserve". R1 pre-own-reserve cycle broken. |
| Unified naming: `nsLsElem` (dispatch worst-case) / `psLsElem` (STA actual) | **PRESENT** | Block §0 (lines 37–38); §3.5(a) (line 285); §6.4a (line 471); TestbenchInjection §3 (lines 57, 60) | Only live uses are `nsLsElem`/`psLsElem`; the legacy token `numLsElem` appears only in struck/strike-context text (Block line 11 strike; TestbenchInjection line 63 "retired"). No live normative `numLsElem`. |
| Unified naming: `PSQCredits` owned by PSQ (init=`PSQSize+ORBSize`); parent reads `free_credits` combinationally | **PRESENT** | Block §0 (line 39); §2.2 (line 160); §2.6 (line 206); LQSupport §1.1a (line 40) | "parent holds no credit FF … reads combinationally"; single storage site asserted. |
| Unified naming: LRQ allocates at GENERATION; s3 `enqueue` = replay re-enqueue only | **PRESENT** | LQSupport §1.1 (line 32); §3.5 (line 110); Block §6.1 step5 (line 436) | "birth edge is at GENERATION, not s2/s3"; replay reuses same entry with cause code. |
| Unified naming: VSQ "retire" (R1 `set_can_wb` + retire pointer) and "free/dealloc" (drain gate + dealloc pointer) = TWO named events | **PRESENT** | Block §1 (line 86); §6.2 step4 (retire pointer, line 444) / step6 (dealloc pointer=`state_dealloc_ptr`, line 446); §7 R4 row (line 501) | Distinct pointers, distinct conditions; entry stays `allocated` after retire. |
| Unified naming: RAR owns registration lifetime (born `None` at `generation_alloc`) | **OUT OF SCOPE (coherent)** | Block §8 (line 601): "G-4 RAR lifetime … are load/store-family mechanisms with no Block-side site; they land in the RAR/LRQ/PSQ/VSQ/StoreUnit passes" | Correctly delegated to RAW/RAR sub-spec (not among the three reviewed files). No contradiction within the three specs. |
| Unified naming: four VSQ-id frontiers `st_addr_ready`, `drain`, `visibility`, `retire_ready_frontier` | **PRESENT** | Block §0 (line 48); §3.6 publication table (line 335) | `retire_ready` is the bare canonical form; `_frontier` pointer form also accepted (Block §7 line 519 sweep). Both spellings match the unified list. |
| Unified naming: `st_data_ready_vec` RETIRED | **PRESENT** | Block §3.6 (line 338) | Explicit retirement; consumer superseded by per-uop gate. |
| Unified naming: a nuke = squash + refetch unconditionally | **PRESENT** | Block §3.5 (line 323); §6.1 step5 (line 436); §6.4 (line 464) | "squash + refetch, unconditionally … fresh dynamic instance". |
| Unified naming: vector unaligned RAISES; UnalignQueue scalar-only | **PRESENT** | Block §0 `UnalignQueue` (line 56); §1 (line 104); §3.5(a) (line 296, load-only whole-chunk); TestbenchInjection §3 (line 62) | Consistent across all three specs. |
| Unified naming: AMO-DRAIN scope = AMO + LR + SC | **PRESENT** | Block §6.3 (line 450): "AMO-DRAIN, scope **AMO+LR+SC**" | Matches ADR §10. |

**Summary of A:** Every ADR decision and every plan-set editorial fix in scope is **PRESENT** in the three specs. The two non-PRESENT items are (i) the editorial Block **§2.7** table (plan-set F-11, never mandated by ADR — low severity), and (ii) G-4 RAR lifetime, which is **correctly out-of-scope** (delegated to the RAW/RAR pass and explicitly noted as such in Block §8). No ADR decision is CONTRADICTED or MISSING in these three specs.

---

## B. Internal inconsistencies

| # | Severity | Location | Description |
|---|---|---|---|
| B-1 | **MINOR** | TestbenchInjection §8 line 104 vs Block §2.1 line 146 / §8 line 592 | TestbenchInjection §8 still lists **`[g-5]` as OPEN** ("The responder's §4 #6 obligation is stated conditionally on the Block resolution; **no shape invented here**"), but Block §2.1 explicitly states G-2 "**Supersedes the `[g-5]` flag**" and Block §8 line 592 records G-2 as the closing ruling for g-5. The injection spec's open-item is stale and contradicts the Block spec's own closure claim. Recommend tombstoning `[g-5]` in TestbenchInjection §8 (and §7 line 100's `[g-5]` reference). |
| B-2 | **MINOR** | Block §2.6 line 206 (cancel credit) vs ADR §14 G-10/g-20 | Block §2.6 summarizes the squash-cancel credit path as "**cancel + via the parent's PSQ squash fan-out row**" — a simple `+` increment, whereas ADR §14 G-10 (amended g-20) rules the conserving carrier `credit_return` = *still-outstanding-at-cancel* (not-yet-STA'd uop ⇒ whole `nsLsElem`; STA'd uop ⇒ 0 because `nsLsElem − psLsElem` already released at STA). The unified-naming term `credit_return` does **not** appear in any of the three specs; the G-10/g-20 arithmetic is delegated to PSQ/VSQ passes (Block §8 line 601). Not a contradiction, but the three specs under-specify the cancel credit and omit the `credit_return` term — a reader of these three specs alone cannot verify conservation. |
| B-3 | **MINOR** | Block §2.2 line 159 / §2.6 line 200 (PSQCredits numeric init) | `PSQCredits = PSQSize + ORBSize` is the stated init/bound, but `ORBSize` is **`TBD [g-2]`** at every config (parity and scaled). So the numeric init of the free counter is unpinned; only the *formula* is fixed. This is flagged (not contradictory) and consistent with ADR §2 (ORB is a constant for the dispatch→STA window), but a reader cannot compute the concrete admission threshold at parity. Relies on the PSQ pass to set `ORBSize`. |
| B-4 | **INFO** | Block §2.2 line 159 vs §2.6 line 206 citation | §2.2 cites `PSQCredits` as "(ADR 0043 §2/§7a)" — but §7a is the **naming** sweep (`nsLsElem`/`psLsElem`), while the credit init/ownership actually lives in ADR §2/§5/§12 R2. Citation imprecision only; the substance (init=`PSQSize+ORBSize`, PSQ-owned) is correct. |

No BLOCKER or MAJOR internal inconsistency found within the three specs. The cross-spec naming (`nsLsElem`/`psLsElem`, `uop_id`, `sq_phys_idx`, `sq_snap`, the four frontiers) is mutually consistent across all three files.

---

## C. Unclear / under-specified / not self-contained

1. **ORBSize / NSQSize TBD (`[g-2]`/`[g-3]`).** Block §2.2 / §2.4 leave both `TBD`; the parent NSQ spec home is named (§3.6) and the PSQ ORB spec home is named, but the concrete constant is not set in these three specs. A reader cannot size `PSQCredits` numerically (see B-3). Flagged, not contradictory.
2. **G-10 conserving `credit_return` not visible here (see B-2).** The cancel-credit arithmetic that prevents over-return is delegated to PSQ/VSQ passes; the three specs only assert "single owner" (§2.6 line 206) without naming the `credit_return` carrier or the `not-yet-STA'd ⇒ whole nsLsElem / STA'd ⇒ 0` distinction.
3. **`FlowIssueRate` GAP `[g-1]` (Block §2.3 line 185).** ADR §6a rules only LRQ-full generation stalling + credit/NSQ admission; cflow-generation rate-limiting is left "retained pending a ruling". Under-specified but flagged.
4. **`MaxThreads` GAP `S1a` (Block §2 line 126).** The spec set does not own the thread-count constant; `IdxW(1)=0` is degenerate. Flagged (not in the consolidated gap register yet per Block §7 line 521).
5. **Vector-LFST CSR name/address `[g-9]` (Block §2.3 line 186; TestbenchInjection §8 line 105).** CSR-gated vector LFST entries (ADR §9) are specified, but the CSR identity is TBD. Under-specified; flagged.
6. **Cross-line scalar high-side Nack / re-inject (`[g-13]`) and ORB linked-list primitive (`[g-P1]`, LQSupport §1.1a/§8).** Both flagged-open in their respective specs; consistent with ADR §13 G-13 / §5 (ORB = PSQ-internal). Per ADR these are "left as stated, not resolved" — acceptable, but a reader cannot implement them from the three specs alone.
7. **TestbenchInjection §4 #6 / §7 are display-truncated in the source but the content (byte-key-set form, `entry_id` stale key, g-5 conditional width) is internally reconciled with Block §3.5(a) and MergeBuffer §3.1 #1.** The responder correctly records that g-5's *width* is Block's problem while the *byte-key-set semantics* are settled (H13). Coherent once Block §2.1 resolves g-5 — but TestbenchInjection §8's stale `[g-5]` (B-1) must be tombstoned.
8. **`retire_ready` vs `retire_ready_frontier` spelling.** Block §0/§3.6 use the bare `retire_ready`; the unified naming list uses `retire_ready_frontier`. Block §7 line 519 sweep explicitly permits both `{bare, _frontier}` spellings, so this is self-consistent — noted only so implementers do not treat it as a defect.

None of C-1..C-6 is a self-contradiction; each is a flagged open parameter or a delegated detail. The three specs are individually readable but **not fully self-contained** for ORB/NSQ sizing, cancel-credit arithmetic, and the LFST CSR — all correctly delegated to sibling passes.

---

## D. Coherence assessment

**Top-level invariants (INV-RECOVER).** Block §0 is the normative anchor: it defines Flow / Cflow / Uop / `uop_id` / `nsLsElem`/`psLsElem` / `PSQCredits` / VSQ-id age key / the four frontiers / `canWB` / `vstart` three-case / ORB / NSQ / UnalignQueue / `reqNum`/`Range` supersession. INV-RECOVER is stated as I19 (line 80) with the `frontier := min(frontier, redirect_boundary)` re-base rule. The split hierarchy (instr→uops→flows→cflows) is fully defined in §0 and re-used by §3.5/§6.

**Sizing self-containment.** §2.1–§2.6 are the single parameter home; all three specs reference §2 (LQSupport §0 line 14; TestbenchInjection §0 line 13) rather than redefining constants. Index widths are centralized in §2's "one width home" table (Block §2 line 115); LQSupport/TestbenchInjection do not open local `XIdxW` defs. This matches the §7 sweep (c). Coherent.

**Standalone readability of sub-block specs.**
- LQSupport is readable standalone: it consumes Block §2 (sizes) and §4 (match kinds) and clearly scopes itself as the shared FreeList/CAM library (§0 line 9, §1). Its §1.1a boundary statement on `PSQCredits` ownership matches Block §2.2/§2.6 exactly.
- TestbenchInjection is readable standalone as a harness obligation: it drives Block §3 surfaces and asserts Block-level invariants (I1, I15, B-14/B-15/B-16). Its §3 derivation matches Block §3.5(a) #1.
- Both sub-specs correctly cite the `retire`/`free` two-event split (Block §6.2) and the G-2 beat width (Block §2.1).

**Gaps in coherence (non-blocking):**
- The only cross-spec *stale* reference is TestbenchInjection §8 `[g-5]` (B-1) — it still presents g-5 as open after Block §2.1/§8 have closed it. This is a coherence defect between the two specs' open-item registers, not a semantic contradiction.
- G-4 / G-9 / G-10 / G-13 are explicitly noted (Block §8 line 601) as landing in other passes; this is correct scoping, not a dropped requirement. A reviewer reading only the three specs will not find the RAR-lifetime or cancel-credit detail, but the ADR's own text places those in the RAR/RAW/PSQ/VSQ/StoreUnit passes.

**Verdict:** the Block spec consistently defines the top-level invariants, the split hierarchy, and the sizing such that the LQSupport and TestbenchInjection sub-block specs can be read standalone with Block as the anchor. Coherence is high; the single coherence blemish is the stale `[g-5]` open-item in TestbenchInjection (B-1).

---

## E. Top findings (≤10)

1. **(MINOR) TestbenchInjection §8 `[g-5]` is stale** — still flagged OPEN while Block §2.1 (line 146) + §8 (line 592) close it via ADR §14 G-2. Contradicts the Block spec's own closure claim. *Fix: tombstone `[g-5]` in TestbenchInjection §8 (and §7 line 100).*
2. **(MINOR/EDITORIAL) Block §2.7 parameters table absent** — plan-set Gate-4 F-11 called for a dedicated §2.7; all values exist in §2.1–§2.3 but there is no `### 2.7`. No ADR mandate; low severity.
3. **(MINOR) G-10 conserving `credit_return` (g-20) not in the three specs** — Block §2.6 summarizes cancel as a flat `+`, omitting the VSQ-computed `credit_return` / "not-yet-STA'd ⇒ whole nsLsElem" rule. Delegated to PSQ/VSQ passes (Block §8 line 601); under-specified here, not contradictory.
4. **(MINOR) `ORBSize`/`NSQSize` TBD (`[g-2]`/`[g-3]`)** — `PSQCredits = PSQSize + ORBSize` init is formula-fixed but numerically unpinned at parity. Flagged, consistent with ADR §2.
5. **(INFO) Block §2.2 cites `PSQCredits` as "(ADR §2/§7a)"** — §7a is the *naming* sweep, not the credit-ownership section (that is §2/§5/§12 R2). Citation imprecision; substance correct.
6. **(VERIFIED) All ADR §1 split hierarchy + B-6 operand set, §11 credit-metered sizing, §14 G-2 cflow beat, and plan-set B-14/B-15/B-16 are faithfully PRESENT** and mutually consistent across the three specs.
7. **(VERIFIED) Unified naming terms — `uop_id`, `sq_phys_idx`, `sq_snap`, `nsLsElem`/`psLsElem`, `PSQCredits` ownership, LRQ generation-alloc, VSQ retire/free two events, four frontiers, `st_data_ready_vec` retired, nuke=squash+refetch, vector-unaligned-raises, AMO-DRAIN scope — all PRESENT and consistent.**
8. **(COHERENT) G-4 RAR lifetime / G-9 / G-13 correctly out-of-scope** — Block §8 line 601 explicitly delegates them to the RAW/RAR/PSQ/VSQ/StoreUnit passes; no gap in the three specs.
9. **(INFO) Flagged open params `[g-1]` FlowIssueRate, `S1a` MaxThreads, `[g-9]` LFST CSR** — present and owned as open items; not contradictions.
10. **Net result: no BLOCKER / MAJOR finding.** The three specs are faithful to ADR 0043 and the plan-set editorial fixes; remaining items are low-severity editorial/stale-flag/parameter-TBD hygiene.

---

*Audit method: full read of ADR 0043 (14 sections), plan-set (§3.1a, Gate-3 B-14/B-15/B-16, Gate-4 F-11), and the three target specs; grep-verified naming (`numLsElem`/`nsLsElem`/`psLsElem`, `st_data_ready_vec`, `[g-*]` flags, RAR-lifetime terms). No canonical file modified.*
