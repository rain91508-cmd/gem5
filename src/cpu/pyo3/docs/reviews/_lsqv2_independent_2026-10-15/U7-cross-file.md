# U7 — Cross-File Consistency Review (independent unit U7)

- **Date:** 2026-10-15
- **Baseline:** git commit `004886cdf8`
- **Scope:** all 15 `LSQv2_*` specs, cross-file consistency (checks a–e)
- **Method:** Grep-driven. All 15 specs swept by mechanical cross-reference and token scans (awk checker over every `§x.y` citation, ~6,000 citation instances); selective reads of the sections around hits. Authority read in full first: ADR 0043 §1–§20 (all 378 lines), Plan-set Rev S3, CONTEXT.md term records from line 589 to end, `_TEMPLATE_CL_Block_Spec.md`. Nothing under `docs/reviews/` was read; no other `docs/` file was opened.
- **Independence:** no prior review report, response, fixlog, or `_lsqv2_*` subfolder was consulted; no WebSearch.

---

## Check (a) — Cross-reference resolution

A checker extracted every `§`-citation (explicit-file, continuation, and bare-internal forms) from the 15 files and verified the token against the target file's actual heading set (headings `##`–`####`, including letter suffixes such as `3.1a`/`3.3b`/`6.4a`).

- Explicit-file citations (≈40 short-name/full-name spellings × all files): **all resolve**. The historically phantom cites the ADR declared fixed are gone: no bare `W6` cite anywhere (only `W6a`/`W6b`), no live `LRQ §3.9/§3.10` cite, no `PSQ §3.1a` in explicit form (but see U7-1 for a bare-form survivor), no live `Block §2.3` `is_frag1` home.
- Bare internal citations: two unresolved instances found (U7-3).
- One live phantom cite of the `PSQ §3.1a` class survived (U7-1).
- External cites (`IQ_Block_Spec.md §4.6/§9`, `DTLBProbeCL §1.1/§1.6`, `Rename_Block_Spec.md`, `MemDepUnit_Block_Spec.md §2.1–2.4`, `ReadOperand`, `WriteBack`, `Dispatch`, ADR 0033/0035/0039) are out of the 15-file set and were not resolved.

## Check (b) — Token / mechanism consistency

Swept all ~60 tokens in the task list. Results for the ruled/deleted tokens — **all survive only as strikes, tombstones, or negative assertions** (verified by reading each hit):

`line_idx` (G-31) · `sq_idxs` (§20 `vsq_ids` bullet) · `rar_reg` (g-L13; LRQ §6 pins its *absence*) · `UnalignQueue`/`uq_pending`/`xhold` (§15 R4) · `paddr2`/`memory_type2` (§7/§15 R4) · `sc_released`/`non_spec_release` (g-11) · `VecUopEntries` (§20 record split) · `uops[` (replaced by `ls_insts[rob_idx]`; VectorLSQ §2 carries the split) · `ssid`/`storeSetHit` (§20 shrink) · `vec_inactive` (born- convention deleted, VectorLSQ:102 states the supersession) · `promoted(` (G-8 phantom, 0 live hits) · `st_data_ready_vec` (retired, tombstones only) · `numLsElem` (retired; only the `NsLsElemW` rename note survives) · `boundary_pos` (retired as a squash key per G-38; retained only as the frozen `ic_squash` param and the VLQ parameter re-purposed to carry `lq_snap` — matching G-38's "the VLQ takes a range argument") · `boundary_vsq_id` (superseded by G-38's `(tid, boundary_rob_idx, vsq_snap, include)`, consistent at Parent order 2/3, VSQ §1.1/§1.2, PSQ §1.1/§3.7).

Normative tokens — one meaning each, matching the ADR: `nsLsElem`/`psLsElem` (I15 static, §7a) · `sta_done` (M1 setter `write_addr`, G-3 clear at the admission edge — PSQ:81/140; G-2 `drained` conjunct with the placeholder carve-out — PSQ:54) · `free_credits`/`PSQCredits` (R2 single owner; parent reads combinationally — Parent:95, PSQ:98/144, Block §2.2/§2.6) · `reserve_credits` keyed `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` (M2 — PSQ:39, Parent W1) · `nsLsElem_resv`/`sta_nsLsElem`/`psLsElem_latched` (PSQ §2, G-1/M6/G-23) · `vsq_id`/`sq_phys_idx ≡ VSQ id`/`lq_idx`/`lq_snap`/`sq_snap`/`vsq_snap` (R1 pre-own-reserve at VSQ §3.3a; G-38 ROB-slot range) · `tlb_hint` wire field vs the latched `tlb_hint_id` (G-11 (ii): value = `lrq_idx`, stated at LRQ:95/:224) — see U7-5 for the seam-spelling residue · `cflow_hint := lrq_idx` (G-41 — Block/LoadUnit/LRQ/TB) · `xlate_epoch`/`stale_epoch`/`state_tlb_walk_epoch` (G-30 mark-time advance, tag-only role — Parent §2/W16, LRQ §1.1/§3.6) · `link_head`/`link_next` (§20) · `uop_drained` (two-trigger form, M3 — VSQ §3.2 #1a/Parent W20) · `retire_ready_frontier`/`data_ready_frontier`/`visibility_frontier`/`drain_frontier`/`st_addr_ready_frontier` (five frontiers, G-3 + g-L11) · `st_addr_ready`/`drain_frontier`/`visibility_frontier` conjuncts · `kill_real_complete` with the `{cluster_id, iq_local_id}` identity (G-34 — LRQ:40/:224, Parent W6a) · `create_vec_load` (one per uop; `squashed` = below-vstart only per G-15a, reconciled with G-49 at Block §3.5(b)/MB §3.5) · `alloc_width = MaxFlowNum`/`free_width` drain rate/`state_free_mask` (g-1/g-P6/G-14 — LQSupport §1.1/§2, Block §2.3) · `FlowIssueRate = 1`/`MaxFlowNum`/`ORBSize` (G-46 minimal override = 8 present in the tier table)/`NSQSize`/`LsInstEntries = ceil((VectorLsIqSize + NSQSize)/2)` + `VectorLsIqSize` IQ-sourced row (G-17)/`LQIdW = IdxW(VLQSize)+2` vs `LQIdxW` slot index (G-33)/`VsIdxW`/`VSQIdW = n+2` (G-18) · `is_frag1` = the cross-line **line index on the initial store `translate_req` only** (M5/G-9 as re-scoped by G-31: `0` on the re-issue and the drain, stated at StoreUnit:66, PSQ:361, Parent W4a/W11) · `nack:1` third outcome arm (G-31 — PSQ §1.1/§1.3, Parent W4) · `has_exec_context` (one field; `has_mask` deleted — MB:198) · `sta_done`-carrying `drained` · `numLsElem` retired · `G-18a` assert re-based to `< VSQSize` (VSQ §3.3b) · `nsLsElem = 2` for every scalar store (I15/§15 R4 — CONTEXT, Block, admission notes).

No live token drift found beyond U7-4 and U7-5.

## Check (c) — Restated-rule agreement

- **Participation formula** (`[vstart, min(vl, vl_eff)) ∩ mask` + uop element range, G-13): every restatement found carries the third term — Block:552/:688/:786, MergeBuffer:77/:90/:152/:199, VLQ:88, LoadUnit §3.1a #1 (LoadUnit:116), VectorLSQ §2 (via :83's static-`nsLsElem` statement), TB:65–:67 (instruction-level `vl`/`vstart`, derived `uopIdx` slice). **All agree.**
- **Vector-store admission conjunction incl. NSQ head priority on `avail − its_takes`** (§11 + §20 NSQ HEAD PRIORITY + G-27 running balance + G-28 post-take): Block I1 (:64) and the flow narrative (:557), Parent §1.2a mesh row (:45), §3.1 #2 (:112), §3.6 rules 0/2/3 (:195–:200), VSQ §3.1 #1 (:97), VectorLSQ §3.1 #2 (:100, both the load and store forms), PSQ §3.0 (:140). All carry the three-term post-take form — **except U7-4's spelling residue at PSQ:140.**
- **Frontier rows and their `sta_done` conjuncts** (M1/G-2/G-12/G-21): Parent §3.4 rows (:167–:179, incl. `(with store bytes)` = `psLsElem > 0`), PSQ §1.2/§3.4/§3.8 (:183–:188, :254–:259, the three-case `sta_done` doctrine and the zero-participation `psLsElem = 0` reading), VSQ §3.2 (settled escape, placeholder carve-out), LRQ §0/:25. **All agree.**
- **Credit arithmetic / four mutators + the G-1 third cancel branch**: PSQ §3.0 exhaustive-mutator sentence (:146), `psLsElem_latched` record (:79, admission-edge clear per G-23, cancel reads only), §3.7 mutator-4 three-branch return, G-42's "credits move with slots" async-free increment (:140), conservation test (:321). Parent W1/state row (:94–:95) and Block §2.6 bundle bound (`PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)`, G-27) agree. **All agree.**
- **Clear-at-admission doctrine** (G-23): VSQ §3.1 #2's `enq_alloc` carve explicitly clears all per-occupancy fields (`barrier_processed/executed/fault/link_head/marked`); PSQ `sta_done`/`psLsElem_latched` clear at `reserve_credits`' accept; MB `mask`/`has_exec_context` cleared at `alloc_slot` (MB:69–:70). **All agree.**
- **Kill/squash keying** (G-38 instruction-granular ROB-slot boundary; G-42 mark-and-drain): Parent §3.2 orders 1, 2, 3, 3b, 3c, 4, 5, 6, 7, 7b, 7c all take the `lq_snap`/`vsq_snap` range form; children (LRQ §1.1 `squash_cancel(tid, lq_snap, include_inst)`/§3.5, RAW §3.2, MB §1.1 `squash`, VLQ §3.4 "MARK not free", VSQ §3.3, PSQ §3.7 :246) match. **All agree.**

## Check (d) — §8 registers vs bodies

All 15 §8 sections swept for OPEN/FLAGGED/REPORTED/ARCHITECT-ITEM markers. **No §8 presents an ADR-ruled flag as open, and no open item is presented as ruled.** Spot-verified the sensitive ones: TB §8 registers G-40 as RULED-not-open (:186); MB §8 items 11–12 marked RULED (G-43/G-45) and applied (:232); VectorLSQ §8 "all closed unless noted" holds; Block §8's G-44/I11 amendment is present (:74/:98); PSQ §8's W4a/W4b correction (:354/:376/:390) and G-1 third branch (:358) match their bodies. The registered-open items CONTEXT records (load-beat attribution; eager-cancel-vs-mark-and-drain) are both resolved downstream (G-41 and G-42 respectively) and no spec resurrects them as open.

## Check (e) — W-row seam (Parent §1.2b W1–W21 + six suffixed rows)

Compared producer payload cells against the named child callee/port rows. Rows verified (identifier sets equal unless noted):

- **W1** ↔ VLQ `enq_alloc` / VSQ `enq_alloc` / VectorLSQ `accept_vec_uop` (naming-convention note present, VectorLSQ:5) / StoreSetCL `check_inst`+`alloc_store(tid, pc, vsq_id, rob_idx, …)` / PSQ `reserve_credits` (M2 keying both sides) / the `{cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg}` echo (G-5/G-39) — **PASS**.
- **W2** ↔ VectorLSQ:47/:48, LoadUnit:59, StoreUnit:54 — the full M4 shape group + `uop_idx` + the identity pair on both vector ports; `execute_vec_store` carries no `old_vd`/`mb_index`/`lq_idx` on any of the three sites — **PASS**.
- **W2a** ↔ MB `vec_exec_context(tid, mb_index, vma_mask[VLEN], old_vd[VLEN])` (M17 single producer) — **PASS**.
- **W3** ↔ RAR `alloc_and_query` (:41) / RAW `register` (:43) / PSQ `forward_query` — LoadUnit:73 defers to the callee's declared payloads (house convention) — **PASS**.
- **W4** ↔ PSQ `write_addr` per-cflow tuple **with `nack`** (verbatim match incl. `xlate_epoch`, G-31/M6) and `mark_store_addr_ready(vsq_id)` with `ssid`/`storeSetHit` deleted both sides — **PASS**.
- **W4a/W4b** ↔ PSQ §1.3 re-issue (`is_frag1 = 0`, `epoch`, `tlb_hint` txn slot) and RAW §1.1 `store_addr_writeback(tid, stores: [(rob_idx, vsq_id, paddr(line), byte_present, whole_line)] ≤ MaxFlowNum + storeAddrPorts)` — **PASS** (but RAW:221's register prose still carries the struck attribution — U7-2).
- **W5** ↔ VLQ `mark_committed(tid, marks: [(lq_idx, rob_idx)] ≤ LoadPorts + VLoadPorts)` and MB's W5 output row — **PASS**.
- **W6a/W6b** ↔ LRQ `generation_alloc` payload incl. `{cluster_id, iq_local_id}` (G-34) and `no rar_reg`, and the s3 fate `enqueue` — **PASS**.
- **W7** ↔ RAW `nuke_out(valid, load_rob_idx, load_sre_id, load_pc, store_vsq_id)` (third re-key applied) and StoreSetCL §3.2 #0 resolver — **PASS**.
- **W12** ↔ VLQ `pop_by_retire_pos`, VSQ retire walk, PSQ `set_can_wb(tid, vsq_id)` (`set_can_wb` canonical spelling) — **PASS**.
- **W14** ↔ StoreSetCL §1.2/§3.3 (`mdp_wakeup(tid, vsq_ids ≤ DependentBroadcastWidth)`, normative-spelling note :238) and LRQ:46 — **PASS**.
- **W18/W18a/W18b** ↔ Parent-owned Q-5′ table (§2 field list incl. `mb_index`), LoadUnit `amo_pending`/§3.3 #1, StoreUnit reach — **PASS** (G-12's circularity is resolved: the parent owns the table).
- **W19/W19b** ↔ VSQ `set_executed(tid, uop_id, fault)` (:40, zero-participation arm + fault leg present) and VectorLSQ's `sta_acked ∧ std_trigger_delivered` consumer — **PASS**.
- **W20** ↔ VSQ:48 `uop_drained(tid, vsq_id)` input row + the two-trigger scope note (M3) — **PASS**.
- **W21** ↔ Block §3.5(a) #3 identity law; carrier = the W2 port, table = latch (Block:383 convention quoted both sides) — **PASS**.
- **W15** ↔ MB `create_vec_load` output row carries `squashed` (G-15's arity correction applied) — **PASS**.
- **W16** ↔ LRQ `tlbi_inv` mark row (epoch at the mark, `stale_epoch` latch order, G-30) and PSQ `mark_stale`/`stale_count`/`has_stale` export (§20) — **PASS**.

**Seam verdict: 1 FAIL-class residue (U7-2, in RAW's register prose rather than a port row); all port-row payload sets equal.**

---

## Findings

### U7-1
- **Severity:** M
- **Category:** self-containment (and fidelity to the ADR's declared correction)
- **Location:** `LSQv2_StoreUnit_SubBlock_Spec.md:99` (elem→cflow housing paragraph); ADR §20 M1
- **Finding:**
  > "…housed **per PSQ/ORB entry**, in that entry's own data buffer; PSQ §2/§3.1/§3.2, §3.1a). Its BUILDER is th…"
  The trailing `§3.1a` continues the PSQ citation chain (`PSQ §2/§3.1/§3.2, §3.1a`), and **PSQ has no §3.1a** (its §3.x runs §3.0–§3.9; the set edge is §3.1).
- **Expected:** ADR §20 M1: "**the former `PSQ §3.1a` cite was phantom (that spec has no §3.1a; the set edge is §3.1)**".
- **Fix direction:** re-point the trailing token to `PSQ §3.1` (the set edge) or to StoreUnit's own §3.1a if the file-local section was meant; make the referent explicit.

### U7-2
- **Severity:** M
- **Category:** consistency
- **Location:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:221` (§7 register note); ADR §20 W4a/W4b reconciliation
- **Finding:**
  > "`g-16`/`g-V4-adjacent`/`g-V4` (the two PSQ-side RAW-fire **port attributions** ride **W4a**; the **deferred re-query edge itself** … is the parent's **`W4b`** …"
  The first clause states the **struck** attribution: per ADR §20, `W4b` owns **both** PSQ-side RAW fires (site 2 promotion and site 3 deferred) and `W4a` is the DTLB re-issue only. The corrected form is present at PSQ:354/:376/:390, StoreUnit:290/:292, VSQ:292/:310, and Parent W4a/W4b — RAW, the consumer of both fires, is the one file still carrying the pre-reconciliation sentence without a strike.
- **Expected:** ADR §20: "**`W4a` keeps only the DTLB re-issue** …; **`W4b` owns BOTH PSQ-side RAW fires** — site 2 (the promotion fire) and site 3 (§3.9's `G-1` deferred fire)". Parent W4b: "BOTH PSQ-side RAW fires ride this row".
- **Fix direction:** strike/reword RAW:221's first clause to the `W4b` attribution (the row itself, RAW §1.1:44, is already correct).

### U7-3
- **Severity:** m
- **Category:** self-containment
- **Location:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:171`; `LSQv2_VectorLSQ_SubBlock_Spec.md:237`
- **Finding:**
  - VSQ:171: "`block_ref` — … which carries `C_FF`/`C_SMF`'s blocking store and, for `C_ST`, the load's own `sq_snap` **(§3.2a)**." VSQ has **no §3.2a** (its sections are §3.1, §3.2, §3.3, §3.3a, §3.3b, …); the intended target is presumably LRQ §3.2a (the visibility/C_ST carrier) or VSQ §3.3a (`sq_snap`).
  - VectorLSQ:237: "The builder is the **StoreUnit STA** **(§3.1a** — it computes the cflows…)" — VectorLSQ has **no §3.1a**; the cite resolves only through the adjacent prose ("StoreUnit STA"), not through the citation itself.
- **Expected:** Template checklist item 11: "cross-references use exact § numbers"; bare internal cites must resolve in the same file.
- **Fix direction:** name the file on both cites (`LRQ §3.2a` / `StoreUnit §3.1a`) or re-point to the local section actually meant.

### U7-4
- **Severity:** m
- **Category:** consistency
- **Location:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:140` (§3.0); ADR §20 G-27/G-28
- **Finding:**
  > "…after the full conjunction `VSQ-free ∧ (NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem) ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`"
  The third conjunct is spelled **`credits ≥ nsLsElem`** — the pre-bundle `free_credits` reading — while the other three restatements of the same conjunction (Block I1 :557/:64, Parent §3.1 #2 :112, VectorLSQ :100) spell **`avail ≥ nsLsElem ∨ NSQ-slot-free`** against the running per-bundle balance. `credits` is exactly the spelling whose drift produced G-27's overdraft (`free_credits` driven to −2 by a legal bundle).
- **Expected:** ADR §20 G-27: "the parent evaluates the conjunction **in program order against a running `avail`**"; Block I1: "`… ∧ (avail ≥ nsLsElem ∨ NSQ-slot-free)`".
- **Fix direction:** re-spell PSQ:140's third conjunct as `avail ≥ nsLsElem ∨ NSQ-slot-free` (or "the same running `avail`") so all four restatements use one token.

### U7-5
- **Severity:** m
- **Category:** clarity (naming seam)
- **Location:** `LSQv2_LoadUnit_SubBlock_Spec.md:101` (§2 `s1_l` latch row), `LSQv2_LoadQueueReplay_SubBlock_Spec.md:95` (§2 `entries[i].tlb_hint_id` row) vs Parent §1.3 (`tlb_hint` fan-out) and Block §3.3; ADR §20 G-11 (i)
- **Finding:** the DTLB response's per-request identity field is spelled **`tlb_hint`** on the wire (Parent §1.3: "`translate_req` carries the requester's id and `translate_result` echoes it, and the parent fans the response out **by `tlb_hint`**"; StoreUnit:36 "attributed by `tlb_hint`"), but the two consumer-side rows latch/poll it as **`tlb_hint_id`** (LoadUnit `s1_l`'s translate-outcome field list; LRQ §2's entry field and `C_TM` poll). The value identity (`tlb_hint_id := lrq_idx` on the load side) is stated (LRQ:95/:224), but the token itself differs across the response seam, so a mechanical Gate-2 identifier-set comparison of the response fan-out vs the consumer rows would not be empty.
- **Expected:** ADR §20 G-11 (i): "**`translate_req` and `translate_result` both gain `tlb_hint`**"; the set's own Gate-2 convention: PASS iff the producer's and consumer's backticked identifier sets are equal.
- **Fix direction:** either rename the two consumer-side fields to `tlb_hint`, or add one stated sentence (in Block §3.3 or the parent §1.3) that the latched entry field `tlb_hint_id` IS the echoed wire field `tlb_hint` — one name per concept, one place declaring the mapping.

---

## Notes for the record (non-defects)

- **Duplication (for U8):** the set's W-row discipline intentionally restates every cross-file ruling at a normative home plus citing halves; the heaviest gross duplications are the per-ruling delta tables in §7/§8 of PSQ/StoreUnit/VSQ/VectorLSQ/RAR/RAW/LRQ (each ruling's text restated 2–4× per file beyond its normative home). The W4a/W4b reconciliation alone is restated in ≥6 files. No contradiction was found *inside* this duplication except U7-2.
- **Coherence:** no cross-file circularity found. The one historical circle (G-12's Q-5′ table ownership) is resolved at Parent §3.7/W18a/W18b; the ORB liveness chain (R1-amended retire → canWB → drain → promote) is stated consistently with G-25's standing exchange and G-26's skip rule (PSQ §3.5/§3.6, 7 G-25/G-26 markers).
- **Positive verification:** all four restatement families (participation formula, admission conjunction, frontier/`sta_done` rows, credit arithmetic with the third cancel branch), the clear-at-admission doctrine, and the instruction-granular squash keying are restated **identically** everywhere they appear; every deleted token survives only as a strike/tombstone/negative assertion.

---

## Totals

| Severity | Count |
|---|---|
| B (blocker) | 0 |
| M (major) | 2 |
| m (minor) | 3 |
| **Total** | **5** |

| Category | Count |
|---|---|
| consistency | 2 (U7-2, U7-4) |
| self-containment | 2 (U7-1, U7-3) |
| clarity | 1 (U7-5) |
| faithfulness | 0 (U7-1 carries a fidelity aspect; counted under self-containment) |
| coherence | 0 |
| duplication | 0 (gross-duplication note deferred to U8) |

## Three most important findings

1. **U7-2** — RAW:221 still attributes both PSQ-side RAW fires to `W4a`, the exact sentence ADR §20 struck; every other file carries the corrected `W4b` form, so the consumer of both fires is the one file left with the stale wiring claim.
2. **U7-1** — a live `PSQ §3.1a` phantom cite survives at StoreUnit:99 despite ADR §20 M1 explicitly declaring that cite phantom and corrected — the "declared-applied but not applied at every home" class the ADR's own delivery ruling exists to prevent.
3. **U7-4** — PSQ:140 spells the admission conjunction's credit term `credits ≥ nsLsElem` (the pre-bundle reading) where the three sibling restatements say `avail ≥ nsLsElem`; this is the precise spelling drift that produced G-27's `free_credits` overdraft, and the set's own experience says it must not be allowed to re-form.
