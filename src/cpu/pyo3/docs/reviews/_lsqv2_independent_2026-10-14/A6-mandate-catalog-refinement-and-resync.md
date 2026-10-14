# A6 — Mandate catalog: LSQv2 refinement (2026-10-03) + LSQ spec resync / dead-ports (2026-10-01)

Analyzer unit A6, phase-1 independent review, 2026-10-14.
Sources fully read:

- `src/cpu/pyo3/docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md` (375 lines) — below: **P2**
- `src/cpu/pyo3/docs/superpowers/plans/2026-10-01-plan-set-lsq-spec-resync-dead-ports.md` (152 lines) — below: **P1**

Status is judged **only** from what the plan text itself records: `Applied` = the plan asserts it
landed; `Not applied` = the plan asserts it has *not* landed; `Unverifiable` = the plan records
neither (a recommendation awaiting a ruling, or subsumable by a later wave it does not track).

Alias note: P1 is written against the **v1** spec names `LSQ_Block_Spec.md` /
`LSQParentCL_SubBlock_Spec.md`. The tree now carries 15 `LSQv2_*` files; P1's file names are mapped
onto the aliases `Block` and `LSQv2_LSQParentCL` below. P1 never states that mapping — see PLAN-GAP.

---

## RC-A6-01 — Spec precedence, no-fallback removal, live producer+consumer invariant
- **Source**: P1 header/preamble, L3-5; invariant L64-65
- **Mandate**: "Spec-reference: `LSQ_Block_Spec.md` top-level §1 wins per its own layering ruling
  (§1.11 Q1-8). All code removals follow the no-fallback/raise-loudly directive: fixtures are
  updated, nothing is kept for tests only." + "no interface without a live producer AND consumer;
  spec describes implemented behavior only."
- **Key identifiers**: `predicated`, `inst_list_idx`, `ic_drain`, `squash_complete`, `_ldstq_count`, `bc_contribution`
- **Homes**: `must:` Block, LSQv2_LSQParentCL
- **Status**: `Not applied` (both violations recorded live in Items 1-5)
- **Check hint**: grep `LSQ_Block_Spec.md` for `^## 1` block; grep `no-fallback` in plan L5

## RC-A6-02 — One batched build, never an interim gate
- **Source**: P1 preamble, L18-19
- **Mandate**: "all model-file edits batched into ONE build (det-sched tie-break is
  `co_firstlineno`-sensitive — never gate an interim build), then re-gate."
- **Key identifiers**: `co_firstlineno`, det-sched tie-break
- **Homes**: `must:` LSQv2_LSQParentCL (all model edits, one build)
- **Status**: `Unverifiable` (process rule for the future; no result recorded)
- **Check hint**: git log per-model-file; assert single build commit covers all P1 files

## RC-A6-03 — Item 1: §1.2 STA/STD signature de-drift (spec-only)
- **Source**: P1 §Item 1, L23-31
- **Mandate**: "rewrite the two §1.2 rows to the exact implemented signatures." STA must lose
  `predicated=False` (`lsq_parent_cl.py:615` has no such arg; only `execute_load` has it — GAP-R3-1);
  STD must gain `inst_list_idx=0` unless Item 5 removes it.
- **Key identifiers**: `execute_store_addr`, `execute_store_data`, `execute_load`, `predicated`, `inst_list_idx`, `squashed`
- **Homes**: `must:` Block (§1.2); `should:` LSQv2_LSQParentCL
- **Status**: `Not applied` (drift recorded at L25-28)
- **Check hint**: grep `predicated` / `execute_store_addr` in Block §1.2; `lsq_parent_cl.py:615`

## RC-A6-04 — Item 2: ic_drain + whole IEW drain FSM removal (Scope B recommended)
- **Source**: P1 §Item 2, L33-65 (mechanism L43-63)
- **Mandate**: "**Scope B (full FSM removal — RECOMMENDED):** delete in IEW: `pending_stalls_drain`,
  `state_ic_drain`, `next_drained`, `up_commit_drain`, `up_broadcast_drain`, `up_check_drained`,
  `s.drain_complete` …, the 10 `ic_drain_*` output ports … Delete in every receiver (dispatch, iq,
  fu_pool, read_operand_base [covers the 5 RO variants], write_back, lsq_parent): the `ic_drain`
  CalleeIfcCL + `pending_ic_drain_*`/`state_ic_drain` state + the accept-gating branches keyed on it."
- **Key identifiers**: `ic_drain`, `pending_ic_drain_*`, `state_ic_drain`, `pending_stalls_drain`, `next_drained`, `up_commit_drain`, `up_broadcast_drain`, `up_check_drained`, `drain_complete`, `stalls_drain`, `BackwardCtrlBus.stalls_drain`
- **Homes**: `must:` Block (§1.3, §1.4), LSQv2_LSQParentCL (§1.5/§3.5/§3.10)
- **Status**: `Not applied` (dead machinery recorded still present, L36-41)
- **Check hint**: grep `ic_drain` model-wide; `o3_control_cl.py:312`; `fetch_cl.py:731-734`

## RC-A6-05 — Item 3: squash_complete removal
- **Source**: P1 §Item 3, L67-76
- **Mandate**: "delete the port + `pending_squash_complete` + the fire branch; delete spec §1.4 row
  and sub-block spec §1.14; update the three test sites (delete the two LSQParent tests; replace the
  TlbiController stub line)."
- **Key identifiers**: `squash_complete(tid)`, `pending_squash_complete` (`lsq_parent_cl.py:417`, fire `:1884`)
- **Homes**: `must:` Block (§1.4); `must:` LSQv2_LSQParentCL (§1.14 deleted)
- **Status**: `Not applied` (zero consumers still recorded)
- **Check hint**: `grep -rn squash_complete src/cpu/pyo3/pymtl3`, `test_tlbi_controller_cl.py:219`

## RC-A6-06 — Item 4: _ldstq_count removal (wiring alternative deferred)
- **Source**: P1 §Item 4, L78-86
- **Mandate**: "delete the method + spec §1.4 row (and the sub-block spec §3.10 mention)."
  Contested by GRILL-3: "if the Fetch SMT `LSQCount` policy is planned, the alternative is wiring
  `bc_ldstq_count` — new feature work, contrary to the directive."
- **Key identifiers**: `_ldstq_count(tid)` (`lsq_parent_cl.py:1066-1072`), `bc_ldstq_count` (Issue 13)
- **Homes**: `must:` Block (§1.4); `should:` LSQv2_LSQParentCL (§3.10)
- **Status**: `Not applied` (method present, zero consumers)
- **Check hint**: grep `_ldstq_count`, `bc_ldstq_count` across model + Block §1.4

## RC-A6-07 — Item 5: inst_list_idx full removal
- **Source**: P1 §Item 5, L88-105
- **Mandate**: "**Mechanism (GRILL-2):** full removal — drop the parameter from the three execute
  signatures, the pending slot dicts, the `FUCompleteBundle.inst_list_idx` field
  (`fu_complete_ifc.py`), the ReadOperand setter, and the two FUPool fire sites
  (`fu_pool_cl.py:2293/2343`); update tests that pass `inst_list_idx=ILIDX`."
- **Key identifiers**: `inst_list_idx`, `ILIDX`, `FUCompleteBundle.inst_list_idx`, buffers `lsq_parent_cl.py:579/631/659`, dead comments `:1484/1704`, `lq_core_cl.py:307`, `sq_store_cl.py:302`
- **Homes**: `must:` Block (§1.2), LSQv2_LSQParentCL, LSQv2_LQSupport
- **Status**: `Not applied` (write-only plumbing recorded still in place, L94-98)
- **Check hint**: `grep -rn inst_list_idx src/cpu/pyo3/pymtl3` — expect zero non-test hits

## RC-A6-08 — Item 6: document bc_contribution (spec-only)
- **Source**: P1 §Item 6, L107-115
- **Mandate**: "add a §1.4 subsection: `bc_contribution` CallerIfcCL(Type=BackwardCtrlBus), fired
  every cycle from `up_bc_contribute` (@update_once); fills exactly `bc_free_lq_entries[tid]` /
  `bc_free_sq_entries[tid]` / `bc_iew_has_stores_to_wb` …; the fence.i constraints
  `M(commit_stores) < U(up_bc_contribute)`, `M(store_complete) < U(up_bc_contribute)`."
- **Key identifiers**: `bc_contribution`, `up_bc_contribute`, `bc_free_lq_entries`, `bc_free_sq_entries`, `bc_iew_has_stores_to_wb`, consumers `rename_cl.py:1543-1544`, `commit_cl.py:797`
- **Homes**: `must:` Block (new §1.4 subsection); `should:` LSQv2_LSQParentCL
- **Status**: `Not applied` (spec has no such subsection per plan text)
- **Check hint**: grep `bc_contribution` in Block §1.4; grep `up_bc_contribute` in `lsq_parent_cl.py`

## RC-A6-09 — Item 7a: ADR 0033 output-family interface table
- **Source**: P1 §Item 7, L117-125
- **Mandate**: "add a §1 interface table (new §1.14 or extension of §1.4) for:
  `fu_real_complete(cluster_id, iq_local_id)` → `iq.fu_real_complete_from_lsq` …;
  `sb_setReg(dest_phys_reg)` → `scoreboard.wb_set_req_from_lsq` (cycle N);
  `fu_early_complete(cluster_id, iq_local_id, seqnum=0)` → `iq.fu_early_complete_from_lsq` …;
  `fu_nack(cluster_id, iq_local_id)` → `iq.fu_nack`."
- **Key identifiers**: `fu_real_complete`, `fu_early_complete`, `fu_nack`, `sb_setReg`, `iq.fu_real_complete_from_lsq`, `iq.fu_early_complete_from_lsq`, `wb_set_req_from_lsq`, `sq_store_*_bridge`
- **Homes**: `must:` Block (§1.4 or new §1.14); `should:` LSQv2_LSQParentCL
- **Status**: `Not applied`
- **Check hint**: grep each of the four names in Block §1; grep `sq_store_.*_bridge`

## RC-A6-10 — Item 7b: §1.6/§1.5 tag formula correction
- **Source**: P1 §Item 7, L126-128
- **Mandate**: "Fix §1.6 tag formula (ADR 0022 bit-field `[is_sq:1][is_frag1:1][idx:N]`,
  `cfg_tag_n = ceil(log2(max(LQSize,SQSize)))`, frag1 tag = `(1<<cfg_tag_n)|idx`) replacing
  `LQSize + SQ index`; fix §1.5's `base + LQSize + SQSize` the same way."
- **Key identifiers**: `cfg_tag_n`, `is_sq`, `is_frag1`, `idx`, `LQSize`, `SQSize`
- **Homes**: `must:` Block (§1.5, §1.6)
- **Status**: `Not applied` (old formula recorded in §1.6)
- **Check hint**: grep `cfg_tag_n` / `base + LQSize` in Block §1.5/§1.6

## RC-A6-11 — Item 7c: tlbi_inv addr disposition (unruled)
- **Source**: P1 §Item 7, L129-130
- **Mandate**: "§1.9 `tlbi_inv(tid, addr=0)` — document the `addr` arg as carried-but-unused under
  the ADR 0020 full-flush ruling (or remove — GRILL-4)."
- **Key identifiers**: `tlbi_inv(tid, addr=0)`, ADR 0020
- **Homes**: `should:` Block (§1.9); `should:` LSQv2_LoadUnit
- **Status**: `Unverifiable` (GRILL-4 records no ruling)
- **Check hint**: grep `tlbi_inv` in Block §1.9 and LSQv2_LoadUnit §1.x port table

## RC-A6-12 — Item 8: LSQParentCL sub-block spec full re-sync
- **Source**: P1 §Item 8, L132-140
- **Mandate**: "delete/banner the dead sections (§1.10 Done Index, §1.11-1.13 retry/block/unblocked,
  §1.14 squash_complete per Item 3, §1.21 ro_inst_executed, §1.5/§3.5 drain per Item 2), rewrite
  §1.1/1.2/3.1/3.2/3.4 to implemented signatures (ADR 0024 form, STA/STD split, boundary_pos), add
  the missing outputs (… per Items 6-7), reconcile §1.15/§3.7 TLBI sync with the G7 two-sub-block
  condition, fix §3.10 status list (drop `ldstq_count`/`drain_done`)."
- **Key identifiers**: `Done Index`, `ro_inst_executed`, `boundary_pos`, `STA/STD split`, `G7 two-sub-block`, idents from Items 2/3/4/6/7
- **Homes**: `must:` LSQv2_LSQParentCL; `should:` Block
- **Status**: `Not applied` (dead §1.10-1.13/§1.21 recorded present)
- **Check hint**: grep `^### 1\.1[0-3]`, `1\.21`, `boundary_pos` in LSQv2_LSQParentCL

## RC-A6-13 — Verification gate + ruling-column bookkeeping
- **Source**: P1 §Verification gate, L144-151
- **Mandate**: "Full local block-test sweep (11 suites) — zero new failures … det=1 four-ELF gate
  (add / bne / sw / illegal + lrsc): cycles cycle-EXACT vs pre-batch canonical + full stream diff vs
  Spike where applicable … N≥3 default-env halt runs (`# HALTED` required — large cycle budget) …
  `status.md` update + this plan-set's ruling column finalized post-grill."
- **Key identifiers**: 11 suites, four-ELF gate (`add`,`bne`,`sw`,`illegal`,`lrsc`), `# HALTED`, ruling column
- **Homes**: `must:` LSQv2_TestbenchInjection (test obligations); `should:` Block
- **Status**: `Unverifiable` (no gate result recorded)
- **Check hint**: `pytest` 11 suites; `run_o3_trace.py` four ELFs det=1; grep `# HALTED`

---

## RC-A6-14 — Authority order: ADR 0043 §1–§20 wins; prior §8 rulings frozen
- **Source**: P2 header, L3-8
- **Mandate**: "**ADR 0043 is the binding authority** (§1–§20)"; "Authority order: **ADR 0043 §1–§20 >**
  existing plan-set R9/R10 > spec-set S3/S4 > Block §2/§3/§5 > sub-block. **SUPERSEDED (ADR 0043
  §1–§20):** these plan-sets are historical"; prior rulings in `response_2026-10-03-…md` §8
  (Q-1…Q-13, F-57…F-62, seqnum ban, INV-RECOVER) "are **authoritative and not re-litigated**."
- **Key identifiers**: `ADR 0043`, `R9/R10`, `S3/S4`, `Q-1…Q-13`, `F-57…F-62`, `seqnum ban`, `INV-RECOVER`
- **Homes**: `must:` Block; `should:` LSQv2_LSQParentCL
- **Status**: `Applied` (plan records delivery to the 15 LSQv2 specs, commits `fc69d93e7c`→`e8cf02c66b`)
- **Check hint**: grep `ADR 0043` headers in the 15 `LSQv2_*.md`; `git log --oneline fc69d93e7c..e8cf02c66b`

## RC-A6-15 — Docs-only Phase-1 scope
- **Source**: P2 header L15
- **Mandate**: "**Session type:** docs-only (Phase 1). No model code, no test run, no `sa-*` copy. Nothing committed."
- **Key identifiers**: `sa-*`, docs-only
- **Homes**: `should:` LSQv2_TestbenchInjection
- **Status**: `Applied` (asserted for that session)
- **Check hint**: `git status` cleanliness of the 2026-10-03 commits referenced in §8

## RC-A6-16 — Gate 0: unapplied-ruling sweep of response §8
- **Source**: P2 §0 L33-38 and §6 L328-330
- **Mandate**: "Before any Gate-2 work, re-verify every §8 ruling against the files"; "**Gate 0 (new, do
  first) — unapplied-ruling sweep.** Re-verify every §8.1/§8.2/§8.4 ruling against the files; apply the
  twelve missing edits + Q-6's rob-keyed VSQ re-wording. … the unapplied state is **not inert** (it
  leaves three deadlocks)."
- **Key identifiers**: twelve edits, `Q-6` rob-keyed VSQ retire re-wording, files missing from the record: PSQ, StoreUnit §3.5, VectorLSQ §1.1/§1.2/§3.1/§3.3/§5
- **Homes**: `must:` LSQv2_PhysicalStoreQueue, LSQv2_StoreUnit, LSQv2_VectorLSQ, LSQv2_VirtualStoreQueue, Block
- **Status**: `Not applied` (plan text explicitly records all as unapplied)
- **Check hint**: diff each named § against `response_2026-10-03-lsq-v2-spec-set-reviews.md` §8.1/§8.2/§8.4

## RC-A6-17 — Cross-fix X-1…X-9 merge order / single-author assignments
- **Source**: P2 §1 table L48-64 (+ recap L344-346)
- **Mandate**: X-1 one combined `write_addr` edit authored by the B pass; X-2 PSQ lifecycle serialized
  (1) H1+B-8 slot lifecycle, (2) C-4 per-cycle traversal + C-3 `write_data` discipline, (3) A rows last;
  X-3 StoreUnit §3.x **single author pass, C → B → A**; X-4 A owns RAW semantics, B owns sizing paired
  with Block §2.6; X-5 Block §0 invariant block authored once; X-6 D-1 ruled first then ONE parent §1.4
  status table; X-7 three frontier rules stated together in Block §0 / PSQ §3.6–§3.8; X-8 AMO-DRAIN
  subsumes HD-2; X-9 one translate-path pass after DTLBProbeCL E2 (M13).
- **Key identifiers**: `write_addr`, `fence_store`, `vec_active`, `pop_eligible`, `issue_vs_noop`, `vec_inactive`, `MAX Series` none; `area:` X-1…X-9
- **Homes**: `must:` LSQv2_PhysicalStoreQueue, LSQv2_StoreUnit, LSQv2_LoadQueueRAW, LSQv2_LSQParentCL, LSQv2_VectorLSQ, Block
- **Status**: `Unverifiable`
- **Check hint**: grep `X-1`…`X-9` rows; verify single-author provenance per section in the 15 specs

## RC-A6-18 — A-2 retire_pos / A-4 sq_snap reference semantics
- **Source**: P2 §2.1 rows A-2 (L77), A-4 (L78)
- **Mandate**: A-2 "`retire_pos`: one number, two queues, two spaces … Parent (the only component holding
  the pair map) translates per receiver; comparison becomes advisory"; A-4 "`sq_snap` producer split …
  VSQ `enq_alloc` returns it read-back; add the coexistence invariant to INV-RECOVER."
- **Key identifiers**: `retire_pos`, `phys_enq_ptr`, `sq_snap`, `enq_alloc`, `INV-RECOVER`, `F-16`, `Q-6`
- **Homes**: `must:` LSQv2_LSQParentCL, LSQv2_VirtualStoreQueue; `must:` Block (§0 INV-RECOVER, §2.6)
- **Status**: `Unverifiable` (Q-6 re-wording recorded unapplied per §0)
- **Check hint**: grep `retire_pos`, `sq_snap`, `INV-RECOVER` in Block §0 and LSQv2_VirtualStoreQueue §3.x

## RC-A6-19 — A-6 admission count + within-bundle subtraction
- **Source**: P2 §2.1 row A-6, L79
- **Mandate**: "Insert admission vs the backward-bus count … Parent publishes the count + a
  within-bundle running subtraction; child keeps its all-or-nothing check as a tripwire."
- **Key identifiers**: `num_ls_elem`, `req_num`, admission count, tripwire
- **Homes**: `must:` LSQv2_LSQParentCL (§1.4 status table per X-6); `must:` Block (§2.6)
- **Status**: `Unverifiable`
- **Check hint**: grep admission/free-count terms in LSQv2_LSQParentCL §1.4 and Block §2.6

## RC-A6-20 — A-12 / HD-3 fence_store bit resolution at STA s1
- **Source**: P2 §2.1 row A-12 L80; Gate-1 row HD-3 L273
- **Mandate**: "One `cbo_type` + `barrier` cannot express v1's `is_fence_store = (cbo_type==ZERO)` …
  StoreUnit resolves at STA s1 into one `fence_store` bit in `write_addr`; PSQ no-op-pops it."
- **Key identifiers**: `fence_store`, `cbo_type`, `barrier`, `write_addr`, `is_fence_store`, `ZERO`, no-op-pop, `SG-7`
- **Homes**: `must:` LSQv2_StoreUnit (§1.2, §3.1), LSQv2_PhysicalStoreQueue; `should:` Block (§3.5)
- **Status**: `Unverifiable` (recommendation (a) contingent on SG-7)
- **Check hint**: grep `fence_store` in LSQv2_StoreUnit §1.2/§3.x and LSQv2_PhysicalStoreQueue no-op-pop list

## RC-A6-21 — A-17 SC-violation-scan restatement
- **Source**: P2 §2.1 row A-17 L81; X-8 L57
- **Mandate**: "'SC violation scan kept' is false — v2 has **no** SC-side scan; the repair is RAW
  registration + nuke (strictly stronger) … Restate normatively; make the paired-slot self-skip
  explicit and insert-order independent."
- **Key identifiers**: SC-side scan, RAW registration + nuke, paired-slot self-skip, `d_sq==0`
- **Homes**: `must:` LSQv2_LoadQueueRAW, LSQv2_StoreUnit; `should:` Block (§0)
- **Status**: `Unverifiable` (X-8 re-scopes HD-2 to an assert)
- **Check hint**: grep "SC violation scan" / "self-skip" in LSQv2_LoadQueueRAW §3.3

## RC-A6-22 — A-20 / HD-4 TLBI staleness by epochs
- **Source**: P2 §2.1 row A-20 L82; Gate-1 row HD-4 L274
- **Mandate**: "Stale set = in-flight *passes* via a per-pass `xlate_epoch` vs a per-`tid` `tlbi_epoch`;
  PSQ freeze-or-defer (**HD-4**)." HD-4 recommends (b) defer-the-write if the epoch form lands, else
  (a) freeze-on-stale (`ctrl.translate_stale` gates the frontier walk).
- **Key identifiers**: `xlate_epoch`, `tlbi_epoch`, `ctrl.translate_stale`, `stale`, `SG-1…SG-3`
- **Homes**: `must:` LSQv2_LoadUnit, LSQv2_StoreUnit, LSQv2_PhysicalStoreQueue; `should:` Block (§3.1)
- **Status**: `Unverifiable`
- **Check hint**: grep `xlate_epoch`, `tlbi_epoch`, `translate_stale` in the three specs

## RC-A6-23 — A-21 / HD-1 violation-register shape
- **Source**: P2 §2.1 row A-21 L83; Gate-1 HD-1 L271; Gate-3 L306
- **Mandate**: "A literal one-register drop **loses a RAR `flushAfter`** … Detection-side drop vs
  output-side hold, one class-pending bit (**HD-1**)" — option (b) recommended.
- **Key identifiers**: violation register, RAR `flushAfter`, class-pending bit, detection-side drop / output-side hold
- **Homes**: `must:` LSQv2_LoadQueueRAR, LSQv2_LoadQueueReplay; `should:` LSQv2_LSQParentCL
- **Status**: `Unverifiable`
- **Check hint**: grep `flushAfter` / "violation register" in LSQv2_LoadQueueRAR §3.x

## RC-A6-24 — Gap verdicts + A's ten spec gaps
- **Source**: P2 §2.2 L85-93; §2.3 L95-102
- **Mandate**: "**Gap 1 (`predicated` fast path): DROP.** … Record `predicated` as vestigial in Block
  §3.1/§8." "**Gap 2 (execute-time `squashed`): ADAPT.** … Only the disposition + a sweep of the
  v1-carrying paragraphs are missing." SG-1…SG-10 recorded for Gate 5/6.
- **Key identifiers**: `predicated` (vestigial), `squashed`, `SG-1` stale store addresses, `SG-2` parked pass, `SG-3` response routing, `SG-4` AMO LQ-half, `SG-5` `non_spec_release`, `SG-6` early-complete, `SG-7` ADR 0041 barrier table, `SG-8` VLEN identity, `SG-9` XS `mmio`, `SG-10` none
- **Homes**: `must:` Block (§3.1, §8); `should:` LSQv2_StoreUnit, LSQv2_LoadUnit, LSQv2_PhysicalStoreQueue
- **Status**: `Unverifiable`
- **Check hint**: grep `predicated` in Block §3.1/§8; grep `SG-` ids in the A-referenced sections

## RC-A6-25 — Static reservation count asserted + required boundary sentence
- **Source**: P2 §3.1 L112-118, §3.1a L122-140
- **Mandate**: "**Static** (reserved at dispatch): `numLsElem = flowNum(vecMode, VLEN, EEW, nf)` …
  **Runtime** (per-flow, at execute): `vl`, `vstart`, mask bits, stride/index operands, base,
  alignment — which select **which** already-reserved flows issue"; accompanied by the adversarial
  re-verification verdict "the claim STANDS".
- **Key identifiers**: `numLsElem`, `flowNum`, `vecMode`, `EEW`, `VLEN`, `nf`, `vl`, `vstart`, `GenRealFlowNum`
- **Homes**: `must:` Block (§3.5(a) #1, §3.5(a) #4), LSQv2_VectorLSQ (§2), LSQv2_TestbenchInjection (§3)
- **Status**: `Applied` for the claim itself; text landing `Unverifiable` (see B-14/15/16 below)
- **Check hint**: grep `numLsElem` in Block §3.5 and LSQv2_VectorLSQ §2

## RC-A6-26 — B-14 / B-15 / B-16 verifier text defects (Gate 3)
- **Source**: P2 §3.1a L142-151; Gate-3 rows L307-309
- **Mandate**: B-14 "Strike it" — remove "capped by `vl`-derived participation" from `Block §3.5(a) #1`;
  B-15 "Drop `vl`" — `TestbenchInjection §3` must compute `numLsElem` from `(VLEN, EEW, vecMode, nf)`;
  B-16 add the sentence "`vecMode` is fixed by the instruction form at decode; alignment never selects
  the mode."
- **Key identifiers**: `capped by \`vl\`-derived participation`, `numLsElem`, `UNIT_STRIDE_WHOLE`, `VLENB/8`, `VLEN/EEW`
- **Homes**: `must:` Block (§3.5(a) #1), LSQv2_TestbenchInjection (§3), LSQv2_VectorLSQ (§4 #5, §2)
- **Status**: `Not applied` (plan records them as defects still in the files)
- **Check hint**: grep `capped by` in Block §3.5; grep `numLsElem` in LSQv2_TestbenchInjection §3

## RC-A6-27 — B-6 / Q-5 / E4a: vector execute operand set = THE gather/scatter blocker
- **Source**: P2 §3.1b L153-169; Gate-1 row L275
- **Mandate**: "**B-6 is not 'one of several gaps' — it is THE gather/scatter blocker.** … extend
  `execute_vec_load`/`execute_vec_store` with `base_vaddr`/`stride`/`idx_operand[≤VLEN]`/`vma_mask[VLEN]`,
  read by ReadOperand (Phase A)"; "**promoted to the primary Gate-1 vector deliverable** — not a
  Gate-2 refinement."
- **Key identifiers**: `execute_vec_load(tid, rob_idx, old_vd)`, `execute_vec_store(tid, rob_idx)`, `accept_vec_uop`, `base_vaddr`, `stride`, `idx_operand[≤VLEN]`, `vma_mask[VLEN]`, `dest_vec_reg`, `reg_offset`, `vaddr`
- **Homes**: `must:` LSQv2_VectorLSQ (§3.4 addressing table, §1.1/§1.2/§3.1/§3.3/§5), LSQv2_LoadUnit, LSQv2_StoreUnit; `should:` LSQv2_MergeBuffer, Block (§3.1)
- **Status**: `Not applied` (plan records no transport exists)
- **Check hint**: grep `execute_vec_load` signature in LSQv2_VectorLSQ/LSQv2_LoadUnit port tables

## RC-A6-28 — B-4: mask never reaches MergeBuffer (DEADLOCK)
- **Source**: P2 §3.2 row B-4 L175; Gate-1 row L277
- **Mandate**: extend `old_vd_write` → `vec_exec_context(tid, mb_index, vma_mask, old_vd)` fired with
  `execute_vec_load` — "**Yes** — one call, no new port; closes the deadlock"; `alloc_slot` currently
  carries only `vma`/`vta` *policy* bits at dispatch.
- **Key identifiers**: `alloc_slot`, `vma`, `vta`, `old_vd_write`, `vec_exec_context`, `mb_index`, `vma_mask`, `old_vd`, `Q-2`, Nack/hang
- **Homes**: `must:` LSQv2_MergeBuffer (§1.x port table, §3.x); `must:` LSQv2_VectorLSQ, LSQv2_LoadUnit
- **Status**: `Not applied`
- **Check hint**: grep `old_vd_write` / `vec_exec_context` in LSQv2_MergeBuffer

## RC-A6-29 — B-1 / B-3 / B-13: unsound key + two D-1-conditioned deadlocks
- **Source**: P2 §3.2 rows L176-178
- **Mandate**: B-1 "`uop_id := rob_idx` asserted 'unique per in-flight uop by ROB construction' — **false
  for vector**" (shared `delivered` bitmap = corruption); B-3 max vector store needs ≤512 PSQ slots vs
  64 → deadlock **iff** the instruction's uops share a `rob_idx`; B-13 a nuke/redirect boundary landing
  **inside** a vector range → MergeBuffer waits forever → permanent hang.
- **Key identifiers**: `uop_id`, `rob_idx`, `vstd[rob_idx]`, `delivered` bitmap, `sq_drain_ptr` adjacency, `PSQ slots vs 64`
- **Homes**: `must:` LSQv2_PhysicalStoreQueue, LSQv2_VectorLSQ, LSQv2_MergeBuffer; `must:` Block (§0, §2.6)
- **Status**: `Not applied` / contingent on D-1 (see PLAN-GAP D-1)
- **Check hint**: grep `uop_id` in LSQv2_VectorLSQ; grep 64/512 capacity rows in LSQv2_PhysicalStoreQueue §2

## RC-A6-30 — Remaining B mechanisms + capacity/sizing constraints
- **Source**: P2 §3.3 L182-190, §3.4 L192-204, Gate-2 rows L288-289, Gate-4 L313-315
- **Mandate**: B-2 `SEGMENT` flowNum becomes `VLEN/EEW` + `field_idx` (H2 accepted, **unapplied**);
  B-5 `dest_vec_reg` has no producer / `reg_offset` wrong field; B-7 STA TLB-miss Nack re-issue has no
  producer; B-8 marker-bundle rule unapplied + bundle lacks `vec_active`; B-9 `VStoreDataPorts` pacing +
  `vstd` bound absent from Block §2; B-10 `uops[]` unbounded, `flow_map` re-derivability unwritten,
  `phys_start` origin unnamed; **B-11** `RAWSize ≥ MaxFlowNum`; `RARSize ≥ 2·MaxFlowNum`; B-12 §8.4
  formula is instruction-level, so a per-uop table is 8× wrong.
- **Key identifiers**: `MaxFlowNum`, `RAWSize=56`, `RARSize=96`, `PSQ=64`, `VStdEntries`, `VStoreDataPorts`, `uops[]`, `flow_map`, `phys_start`, `vec_active`, `field_idx`
- **Homes**: `must:` LSQv2_LoadQueueRAW, LSQv2_LoadQueueRAR, LSQv2_PhysicalStoreQueue, LSQv2_VectorLSQ, Block (§2.6/§2.7)
- **Status**: `Not applied` for B-2 (explicitly "unapplied"); rest `Unverifiable`
- **Check hint**: grep the numeric literals `56`, `96`, `64`, `MaxFlowNum` in the sizing sections

## RC-A6-31 — Gate-1 contract-stability cluster (D-1, G-1…G-4, F-7/C-5)
- **Source**: P2 §5 Gate-1 table L262-276
- **Mandate**: **D-1** ROB identity of a v2 vector uop → rec A (one ROB entry per uop); **G-1** AMO read
  ordering → AMO-DRAIN; **G-2** drain-gate scope → AMO+LR+SC; **G-3** AtomicsUnit boundary → LSQ-internal;
  **G-4** commit-scan → traverse `[deq_ptr, retired_ptr)` every cycle; **F-7/C-5** publish
  `sq_drain_ptr` (+ `rob_head`, `tlb_walk_done`, `st_data_ready_vec`) promoted to Gate 1; **B-4** (above).
- **Key identifiers**: `D-1`, `G-1…G-4`, `AMO-DRAIN`, `aq_class`, `is_atomic`, `sq_drain_ptr`, `rob_head`, `tlb_walk_done`, `st_data_ready_vec`, `fu_drained()`, `C_ST`
- **Homes**: `must:` LSQv2_PhysicalStoreQueue (G-4, F-7/C-5), LSQv2_StoreUnit (G-1/G-2, C-6/C-7), LSQv2_LoadUnit, LSQv2_LSQParentCL (§1.4 publisher table)
- **Status**: `Applied` for D-1=G? no — see PLAN-GAP D-1; cluster otherwise `Unverifiable`
- **Check hint**: grep `AMO-DRAIN`, `sq_drain_ptr`, `aq_class` in LSQv2_StoreUnit/PSQ; grep `[deq_ptr, retired_ptr)` in PSQ §3.4

## RC-A6-32 — Gate-2 vector batch (D-2…D-6)
- **Source**: P2 §5 Gate-2 table L279-289
- **Mandate**: **D-6** VLEN road map → (c) VLEN-tiered config table; **D-2** store-side flow identity at
  STD time → (a) `virtual_pos` + combinational VSQ `phys_start_of(vpos)`; **D-3** keep worst-case
  reservation V5/R5 (reject partial release per I1); **D-4** transport `vma_mask[VLEN]` on
  `execute_store_data`; **D-5** VectorLSQ uop-record lifetime → (b) hold until loop-end ∧ all STA acks ∧
  STD arrival, bounded table; **B-2**, **B-11** re-affirmed.
- **Key identifiers**: `virtual_pos`, `phys_start_of(vpos)`, `vma_mask[VLEN]`, `V5`, `R5`, `VStdEntries`, `VStoreDataPorts`, `MaxFlowNum`
- **Homes**: `must:` LSQv2_VirtualStoreQueue, LSQv2_VectorLSQ, LSQv2_StoreUnit, LSQv2_MergeBuffer; `should:` Block (§2.6/§2.7)
- **Status**: `Unverifiable` (per header, Gate 2 must be re-authored against ADR 0043)
- **Check hint**: grep `virtual_pos`, `phys_start_of` in LSQv2_VirtualStoreQueue §1.x; grep tiered table in Block §2.7

## RC-A6-33 — Gate-3/4/5-6 correctness + validation floor + new test obligations
- **Source**: P2 §5 Gate-3 L291-309, Gate-4 L311-316, Gate-5/6 L318-322, §7 L350-364
- **Mandate**: **C-6** SC verdict = three terms (`reservation_valid ∧ same-line ∧ LR-older-than-SC`,
  `sq_store_cl.py:2650-2655`); **C-7** `sc_eval` armed-intent polled under `sc_rec.valid ∧ addrValid`;
  **C-8** NC/MMIO atomics → access fault; **C-9** misaligned atomics → `addr_misaligned` (no split);
  **C-10** atomic translate command class `atom_write`; **C-11** squash fan-out rows + `rsv` clear;
  **C-12** aq placeholder shares the aq load's `rob_idx`; **G-5** reject XS blanket NoSpec+BlockBack;
  **G-6** keep ROB-head aq-disable timing, record the delta; **G-8** INV-RECOVER suffices + one sentence;
  Gate-4 config discipline incl. one new Block §2.7 parameters table and re-running the I2 grep audit
  **from inside WSL**; Gate-5/6 F-43→S4, F-56 test dirs/Q7, F-55 CRLF rule; validation floor = Block §7
  parity suite in both configs, `rv64ua-p/v/vv-lrsc` violation counts are C-6's acceptance gate, the
  Q-8 ±10% report-only window with **no absolute cycle claim in this plan-set**.
- **Key identifiers**: `sc_eval`, `sc_rec.valid`, `addr_misaligned`, `atom_write`, `translate_req`, `rsv`, `I1`, `I2`, `F-11`, `F-43`, `F-55`, `F-56`, `Q-8`, `±10%`
- **Homes**: `must:` LSQv2_StoreUnit (C-6…C-9, C-11), LSQv2_LoadUnit (C-10/C-11), LSQv2_StoreSetCL (C-11 `rsv`), LSQv2_LSQParentCL (aq placeholder C-12), Block (§2.7, §3.1, §7); `must:` LSQv2_TestbenchInjection (new tests)
- **Status**: `Unverifiable`
- **Check hint**: grep `sc_eval`, `atom_write`, `addr_misaligned` in LSQv2_StoreUnit/LoadUnit; grep `## 2.7` in Block; run the I2 grep from WSL

## RC-A6-34 — Rev S3: ADR 0043 re-grills the gather/scatter architecture
- **Source**: P2 §8 revision history row S3, L374
- **Mandate**: "**THE ARCHITECT GRILLED A NEW GATHER/SCATTER ARCHITECTURE (25 rulings) — ADR 0043
  supersedes this plan-set's vector sections.**" New ruling concepts: **cflows** (coalesced per-line,
  bank-shaped VLEN-sized entries, bank-conflict splits, symmetric load+store), **free-list PSQ**
  (dispatch reserves `nsLsElem` worst case, STA allocates `psLsElem` actual + releases delta), **ORB**
  (PSQ extension, bidirectional swap incl. addr-ready evictions, visibility frontier as sole
  correctness pillar, reader-guard), **VST NSQ**, **VSQ-id age matrix** for forwarding, **uniform
  line+bitmap forwarding key + intra-uop match guard**, **D-1=B + R1 head-early per-uop drain / R2
  drain-then-trap / R3 post-vstart cancel**, **VLQ per-uop / LRQ per-cflow physical** (I12 superseded),
  **VLD-NSQ withdrawn**, vector unaligned RAISES (F-61/F-62 superseded), **UnalignQueue DELETED**
  (§15 R4), CSR-gated vector LFST entries, uop-granular squash + vstart 3-case, STD uop-granular with
  per-cflow routing + ORB temp-store; "**Gate 2 must be re-authored against ADR 0043**".
- **Key identifiers**: `cflows`, `nsLsElem`, `psLsElem`, `ORB`, `VST NSQ`, `VSQ-id age matrix`, `D-1=B`, `R1`, `R2`, `R3`, `VLD-NSQ`, `UnalignQueue`, `LFST`, `vstart`, `F-61`, `F-62`, `I12`, `§15 R4`
- **Homes**: `must:` LSQv2_VectorLSQ, LSQv2_PhysicalStoreQueue, LSQv2_VirtualLoadQueue, LSQv2_VirtualStoreQueue, LSQv2_MergeBuffer, Block; `should:` LSQv2_TestbenchInjection
- **Status**: `Applied` (header records delivery to the 15 LSQv2 specs, commits `fc69d93e7c`→`e8cf02c66b`)
- **Check hint**: grep `cflow`, `nsLsElem`, `psLsElem`, `ORB` in the 15 specs; confirm `UnalignQueue` has zero live mentions

---

## Dead-port / rename table — every interface the 2026-10-01 plan declares dead or new

P1 contains **zero renames**: every change is a deletion, a parameter drop, or a brand-new addition.
Target port tables: `LSQ_Block_Spec.md` §1.2 / §1.3 / §1.4 (new §1.14) → alias `Block`;
`LSQParentCL_SubBlock_Spec.md` §1.1/§1.2/§1.5/§1.10–§1.14/§1.21/§3.5/§3.7/§3.10 → alias `LSQv2_LSQParentCL`.

| # | Old name (as declared dead) | Fate / New name | Also deleted alongside | Spec file + §1.x table | Line |
|---|---|---|---|---|---|
| 1 | STA row param `predicated=False` on `execute_store_addr` | DELETED from the §1.2 row (code has no such arg; `execute_load` alone keeps it — GAP-R3-1) | — | Block §1.2 | L25-26 |
| 2 | STD row `(sq_idx, data, tid, squashed=False)` | REWRITTEN (+`inst_list_idx=0`) then reduced again by #6 | — | Block §1.2 | L27-31 |
| 3 | `inst_list_idx` param ×3 (`execute_load`, `execute_store_addr`, `execute_store_data`) | DELETED | pending slot dicts `lsq_parent_cl.py:579/631/659`; `FUCompleteBundle.inst_list_idx` (`fu_complete_ifc.py`); ReadOperand setter; FUPool fires `fu_pool_cl.py:2293/2343`; tests `inst_list_idx=ILIDX` | Block §1.2; LSQv2_LSQParentCL §1.1/§1.2 | L88-105 |
| 4 | `lsq.ic_drain` callee port + per-receiver copy | DELETED | `pending_ic_drain_*`, `state_ic_drain`, accept-gating branches in all 10 receivers (dispatch, iq, fu_pool, read_operand_base ×5 RO variants, write_back, lsq_parent) | Block §1.3 | L44-53 |
| 5 | 10 IEW output ports `ic_drain_*` | DELETED (names not enumerated; inferred `ic_drain_dispatch`, `ic_drain_iq`, `ic_drain_fu_pool`, `ic_drain_write_back`, `ic_drain_lsq_parent` + 5 ReadOperand variants) | `s.drain_complete`; IEW internals below | Block §1.3 | L49-50 |
| 6 | IEW drain FSM internals `pending_stalls_drain`, `state_ic_drain`, `next_drained`, `up_commit_drain`, `up_broadcast_drain`, `up_check_drained` | DELETED | `bc_ldstq_count`-adjacent bus decode | Block §1.3/§1.4 | L47-49 |
| 7 | `BackwardCtrlBus.stalls_drain` (+ `from_dict` entry) | DELETED bus field | `o3_control_cl.py:312` resize only writer | Block §1.3; LSQv2_LSQParentCL §1.5 | L55-57 |
| 8 | Fetch consumptions `_next_stalls_drain`, `pt_stalls_drain`, `per_thread_fetch_ifc.pt_stalls_drain`, `pt_new_stalls_drain`, `StallFlags.drain` | DELETED | `fetch_cl.py:731-734`, `per_thread_fetch_cl` handling | Block §1.3 | L53-56 |
| 9 | `dispatch.drain_complete`, `write_back.drain_complete` | CONDITIONAL DELETE (only if IEW is their sole consumer; `fu_drained()` verification left open) | — | Block §1.4 | L57-58 |
| 10 | `drain_done[tid]` §1.4 row + `state_drain_done` term in IEW `next_drained` | DELETED row | LSQParentCL §1.5/§3.5/§3.10 drain parts | Block §1.4; LSQv2_LSQParentCL §1.5 | L61-62 |
| 11 | `squash_complete(tid)` caller port (`lsq_parent_cl.py:417`, fire `:1884`) | DELETED port | `pending_squash_complete` + fire branch; LSQParent existence test `:180`, pulse test `:198`; `test_tlbi_controller_cl.py:219` stub | Block §1.4; LSQv2_LSQParentCL §1.14 (whole § deleted) | L67-76 |
| 12 | `_ldstq_count(tid)` method (`lsq_parent_cl.py:1066-1072`) | DELETED method (NOT renamed) | Block §1.4 row; LSQParentCL §3.10 mention. Rejected alternative: wire `bc_ldstq_count` (GRILL-3) | Block §1.4; LSQv2_LSQParentCL §3.10 | L78-86 |
| 13 | (new) §1.4 subsection interface `bc_contribution` | ADDED — CallerIfcCL(Type=BackwardCtrlBus), fired from `up_bc_contribute` (@update_once) | fills `bc_free_lq_entries[tid]`, `bc_free_sq_entries[tid]`, `bc_iew_has_stores_to_wb` | Block §1.4 (new subsection) | L107-115 |
| 14 | (new) outputs `fu_real_complete(cid, iq_local_id)`, `sb_setReg(dest_phys_reg)`, `fu_early_complete(cid, iq_local_id, seqnum=0)`, `fu_nack(cid, iq_local_id)` | ADDED → targets `iq.fu_real_complete_from_lsq`, `scoreboard.wb_set_req_from_lsq`, `iq.fu_early_complete_from_lsq`, `iq.fu_nack` | SQ-side bridges `sq_store_*_bridge` required by 1-to-1 `//=` | Block §1.4 or new §1.14 (undecided) | L117-125 |
| 15 | §1.6 tag `LQSize + SQ index` and §1.5 `base + LQSize + SQSize` | REPLACED by ADR 0022 bit-field `[is_sq:1][is_frag1:1][idx:N]`, `cfg_tag_n = ceil(log2(max(LQSize,SQSize)))`, frag1 `(1<<cfg_tag_n)\|idx` | — | Block §1.5, §1.6 | L126-128 |
| 16 | `tlbi_inv(tid, addr=0)` — `addr` arg | DISPOSITION UNRULED: document as carried-but-unused (ADR 0020) **or** remove (GRILL-4) | — | Block §1.9 | L129-130 |

---

## PLAN-GAP items

- **PLAN-GAP-1 (P1, Item 2)** — GRILL-1 offers Scope A / Scope B and recommends B, but records **no
  ruling id and no numeric payoff**; the cross-fix table (L11) still lists `lsq_parent_cl.py` for
  Item 2 without stating which scope applies. Nine dead receivers survive under Scope A.
- **PLAN-GAP-2 (P1, Items 1 ↔ 5)** — internal contradiction / unresolved ordering: Item 1 mandates
  rewriting §1.2 rows to the *current implemented* signatures (which still carry `inst_list_idx=0`),
  while Item 5 deletes that same parameter. The two rows' final states conflict unless sequenced, and
  the plan says only "Resolution of Item 5 decides the STD row's final form" (L31).
- **PLAN-GAP-3 (P1, Item 4 / GRILL-3)** — no ruling on whether `bc_ldstq_count` should be wired
  instead; the plan notes it is "contrary to the directive" but leaves the Fetch SMT `LSQCount`
  dependency undecided, with no numeric threshold.
- **PLAN-GAP-4 (P1, Item 7)** — the new output-family table's destination is undecided: "a §1 interface
  table (new §1.14 or extension of §1.4)"; and `tlbi_inv`'s `addr` is left to GRILL-4 with no ruling id.
- **PLAN-GAP-5 (P1, Item 2)** — the ten `ic_drain_*` output port names are **never enumerated** (only
  their receivers), and `dispatch.drain_complete` / `write_back.drain_complete` deletion is conditional
  on an unresolved `fu_drained()` consumer check.
- **PLAN-GAP-6 (P1, verification gate)** — "cycles cycle-EXACT vs pre-batch canonical", "full stream
  diff vs Spike **where applicable**" (applicability undefined) and "N≥3 default-env halt runs …
  **large cycle budget**" carry **no numeric values**; suite list is a bare count (11) with no names.
- **PLAN-GAP-7 (P1, file targeting)** — the whole plan is written against the retired v1 file names
  (`LSQ_Block_Spec.md`, `LSQParentCL_SubBlock_Spec.md`); it never states whether the same §1.x changes
  must also land in the 15 current `LSQv2_*` specs, nor how §1 section numbers map after the v2 rewrite.
- **PLAN-GAP-8 (P2, D-1)** — direct internal contradiction: Gate-1 row recommends **A** (one ROB entry
  per uop, L266) while rev S3 records the ruling as **D-1=B** (L374). The row was never struck.
- **PLAN-GAP-9 (P2, ADR 0043 delegation)** — the wave-2 work is delegated wholesale to "ADR 0043
  §15–§20" (the 25 rulings, the `[g-*]` grill, three closing rulings, two final rulings) **without
  ruling ids**; only one is citable (`§15 R4`, UnalignQueue deletion). No numeric values are given for
  the new parameters `nsLsElem`, `psLsElem`, ORB size, `VStdEntries`, `VStoreDataPorts`, VLEN tiers, or
  CSR-gated LFST entries.
- **PLAN-GAP-10 (P2, validation)** — the Q-8 ±10% window exists but no re-baselined numbers are
  recorded, and the plan explicitly forbids any absolute cycle claim, leaving the acceptance gate
  numerically empty; the §0 counts (A 10 gaps / B 12 gaps / C 12 gaps) are never reconciled against the
  ~45-row consolidated grill list in §5.
