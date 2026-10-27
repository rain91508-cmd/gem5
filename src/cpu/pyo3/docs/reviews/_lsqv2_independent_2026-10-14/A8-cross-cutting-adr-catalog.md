# A8 — Cross-Cutting ADR Mandate Catalog (LSQv2 authority frame)

**Unit:** A8 (analyzer, Phase 1, `pyo3-debug` two-phase workflow)
**Date:** 2026-10-14 · **Mode:** READ-ONLY, independent review
**Verified against:** the 15 `LSQv2_*.md` specs in `src/cpu/pyo3/docs/block_spec_cl/`
**Method:** every ADR read in full; its `## Status:` line captured verbatim; every mandated mechanism then checked for a *live* (unstruck) home in the LSQv2 set, and every *retired/forbidden* mechanism swept for live survivors.

> ADR 0043 is the LSQv2 authority. The nine ADRs below are cross-cutting: they were written for v1, but their
> normative cores still bind the LSQv2 spec set unless ADR 0043 explicitly re-keys them. An entry marked
> **`n.c.` (no conflict)** below was swept and found clean in the LSQv2 set.

---

## RC-A8-01 — Pure placeholders are VSQ-ONLY (ADR 0041's PSQ-slot shape retired for LSQv2)
- **Source:** ADR 0041, Status supersession note (`:12`) + ADR 0043 §10; re-stated Block `:565`
- **Status line (ADR 0041):** `> **Status:** Implemented (2026-09-26, commit `c30271d5f5`). Accepted (grilled 2026-09-05).` … followed by `> **Superseded (partial) by [ADR 0043] §10 (2026-10-05, LSQv2 only)**`
- **Mandate:** FENCE and aq-load anchors occupy ONE VSQ entry only — no PSQ slot, no free-list credit, never NSQ/ORB, no `write_addr`.
- **Key identifiers:** `VSQ-only placeholder`, `no PSQ slot`, `no free-list credit`, `never NSQ/ORB`, `emit_barrier(kind ∈ {fence, aq_anchor, rl_anchor}, …)`
- **Homes:** `must:` LSQv2_VirtualStoreQueue, LSQv2_PhysicalStoreQueue, LSQv2_StoreUnit, LSQv2_TestbenchInjection · `should:` LSQv2_LSQParentCL (insert routing), LSQv2_Block
- **Check hint:** grep `VSQ-only` / `no PSQ slot` | `n.c.`

## RC-A8-02 — The barrier *concept* survives: born frontier-holding, released at the ROB head
- **Source:** ADR 0041 §3 Placeholder lifecycle + §10 re-expression note
- **Status line:** same as RC-A8-01 (partial supersession; concept retained)
- **Mandate:** an active placeholder holds younger operations; it is released by a completion event at the ROB head, not by a commit itself.
- **Key identifiers:** `barrier`, `barrier_processed`, `set_barrier_processed`, `nonSpecInstReady(rob_idx)`, `visibility frontier`'s barrier clause
- **Homes:** `must:` LSQv2_VirtualStoreQueue (`barrier_processed` on entry ctrl, retire gate = `barrier_processed`, SG-5), LSQv2_LSQParentCL (producer = the rob-keyed ROB-head walk, `g-10`) · `should:` LSQv2_Block
- **Check hint:** grep `barrier_processed` | `n.c.`

## RC-A8-03 — `rl`-stores / aq-AMOs keep REAL PSQ entries
- **Source:** ADR 0041 §1 Store with `rl` + §10
- **Status line:** Implemented (see RC-A8-01)
- **Mandate:** a release-store or aq-AMO is not a pure placeholder — it keeps cflows and a real PSQ entry, gated normally.
- **Key identifiers:** `is_release`, `is_sc`, `real PSQ entry`, `AMO pair`, `sc_rec`
- **Homes:** `must:` LSQv2_StoreUnit (barrier uop short-circuit carve-out §3.2 #4), LSQv2_PhysicalStoreQueue · `should:` LSQv2_VirtualStoreQueue
- **Check hint:** grep `aq-AMO` / `rl-store` | `n.c.`

## RC-A8-04 — Retired 0041/0029 machinery must not reappear
- **Source:** ADR 0041 §4 "What is removed"; ADR 0029 (the source of the removed machinery)
- **Status line (ADR 0029):** `> **Status:** Accepted` … `> **Supersedes:** ADR 0020 Decision 4 ("FENCE does NOT allocate an LQ/SQ entry")` — and ADR 0029 is itself superseded in part by ADR 0041 §4, and its dummy-LQ half for LSQv2 by ADR 0043 §10
- **Mandate:** no seqnum age scan, no dummy LQ fence entry, no separate barrier-SN sets, no `fence_complete` CAM chain anywhere in the LSQv2 set.
- **Key identifiers:** `is_load_barred`, `is_store_barred`, `is_fence_load`, `loadBarrierSNs`, `storeBarrierSNs`, `insert_fence`, `pending_fence_complete`
- **Homes:** `must:` (absence) every alias; VSQ owns the replacement flag (`barrier_processed`; "v1's `fence_complete` is dead")
- **Check hint:** grep the six identifiers | `n.c.` — zero live hits

## RC-A8-05 — The Rev-6b release channel is dead (ADR 0042 supersession of 0041 §6 items 1–2)
- **Source:** ADR 0042 §B commit-hold paragraph + ADR 0041 closing note (`:160`)
- **Status line (ADR 0042):** `## Status: Accepted (implemented and merged 2026-09-26; Design B selector corrected 2026-09-26 — load-side `older_stores_scanned` bit, §B)` … `> **Extended by [ADR 0043] §3/§10 (2026-10-05, LSQv2)**`
- **Mandate:** no per-LQ-entry youngest-older-store pointer, no `clear_youngest_pointer` LQ-wide equality scan, no SQ→LQ clear broadcast. The hold is derived from the SQ side.
- **Key identifiers:** `youngest_older_store_sq_idx`, `clear_youngest_pointer`, `sq_oldest_unscanned`, `oldest_unscanned_update`, `older_stores_scanned`
- **Homes:** `must:` LSQv2_VirtualLoadQueue explicitly retires it ("The v1 `older_stores_scanned` commit-hold does not gate anything here") · `should:` LSQv2_LoadQueueRAW (visibility condition replaces it)
- **Check hint:** grep the five identifiers | `n.c.`

## RC-A8-06 — THE SEQNUM BAN (set-wide, highest-severity cross-cutting mandate)
- **Source:** ADR 0042 Motivation + Checker policy; ADR 0041 Motivation ("`seqnum` must be diagnostic-only")
- **Status line:** ADR 0042 — Accepted / implemented and merged 2026-09-26 (see RC-A8-05)
- **Mandate:** the fetch seqnum is diagnostic-only end-to-end. It may ride a frozen signature as a pass-through; it must NEVER be compared, matched, or used as an age/ordering key.
- **Key identifiers:** `seqnum`, `youngest_seqnum`, `load_seq`, `producer_seqnum`, `rob_idx`, `alloc_no`, `VSQ id`, `sq_snap`, `dispatch_slot`
- **Homes:** `must:` every alias; the set-wide statement lives in LSQv2_Block §3.1 (`:314`) and §7 (`:653`)
- **Check hint:** grep `seqnum` across `LSQv2_*.md` → **see the live-hit verdict table below. ONE BLOCKER-CLASS FINDING.**

## RC-A8-07 — Age keys are narrow position/slot counters, not 48-bit seqnums
- **Source:** ADR 0042 §A/§B/§C; extended by ADR 0043 §3/§10
- **Status line:** ADR 0042 — Accepted (extended by ADR 0043)
- **Mandate:** every age decision keys on a narrow counter with a wrap-aware half-range rule: ROB allocation position (Commit guard), store-side allocation snapshot (violation scan), dispatch bundle slot (same-cycle pair), VSQ id (LSQv2 frontiers).
- **Key identifiers:** `VSQIdW` (`n + 2`), `is_after` / `is_not_before` (cyclic half-range over `2·VSQSize`), `sq_snap`, `vsq_snap`, `lq_snap`, `alloc_pos`, `boundary_pos`, `dispatch_slot`
- **Homes:** `must:` LSQv2_Block §0 predicate row, LSQv2_VirtualLoadQueue, LSQv2_VirtualStoreQueue, LSQv2_StoreSetCL, LSQv2_LoadQueueRAW · `should:` LSQv2_LoadQueueReplay
- **Check hint:** grep `VSQIdW` / `is_after` / `is_not_before` | `n.c.`

## RC-A8-08 — Violation/trap anchor law: `rob_idx` + `sre_id`, never seqnum
- **Source:** ADR 0042 §B (extended by ADR 0016 amendment `:40`, ADR 0034 §6 amendment)
- **Status line:** ADR 0042 — Accepted
- **Mandate:** every violation report carries the anchor instruction's `rob_idx` (identity) and `sre_id` (epoch) so Commit's guard (an SRE cancel test) can act without a seqnum compare. `load_seq`/`load_pc` are diagnostic residue.
- **Key identifiers:** `violation_signal(tid, load_seq, load_pc, load_rob_idx, load_sre_id, kind)`, `load_rob_idx`, `load_sre_id`, `nuke_out(valid, load_rob_idx, load_sre_id, load_pc, store_vsq_id)`, `I13`/`I14`
- **Homes:** `must:` LSQv2_LoadQueueRAW, LSQv2_LoadQueueRAR, LSQv2_Block §3.1 `:297`, LSQv2_LoadUnit · `should:` LSQv2_LSQParentCL (W7/W8)
- **Check hint:** grep `load_sre_id` | `n.c.`

## RC-A8-09 — Checker policy: retired seqnum verdict stays as a RAISING checker
- **Source:** ADR 0042 "Checker policy (all three sites)"
- **Status line:** Accepted
- **Mandate:** where a seqnum comparison was retired, the model recomputes it at the same site and **raises on disagreement**, unconditionally (not env-gated).
- **Key identifiers:** `_sn_rej != _sre_rej`, `old_younger != load_younger`, `_c_slot != _c_seq`
- **Homes:** `should:` LSQv2_TestbenchInjection (no such checker is defined in the LSQv2 set) — **GAP: the LSQv2 set nowhere specifies an equivalent raising checker for the retire key; see finding F-1.**
- **Check hint:** grep `checker` / `raise` in LSQv2_*

## RC-A8-10 — The LSQ owns memory re-execution; the IQ is out of the loop
- **Source:** ADR 0020 Decision (title) + §5
- **Status line:** `> **Status:** Accepted` / `> **Date:** 2026-07-06` / `> **Supersedes:** ADR 0004 (Unified retry)`
- **Mandate:** all memory re-execution state lives in the LSQ. The five LSQ→IQ feedback paths (reschedule/replay/retry/block/defer) do not exist.
- **Key identifiers:** `loss-of-loop`, `insert_load`/`insert_store` at dispatch, `LSQ-private` predictor
- **Homes:** `must:` LSQv2_Block, LSQv2_LSQParentCL · `should:` LSQv2_LoadQueueReplay (replaces v1's in-entry polling + `fu_nack` retry, `:235`)
- **Check hint:** grep `reschedule` / `replayMemInst` in LSQv2_* | `n.c.`

## RC-A8-11 — Dispatch-time allocation; the StoreSet query is combinational at insert
- **Source:** ADR 0020 §1 + Option B rejection; ADR 0024 D1
- **Status line:** ADR 0020 — Accepted
- **Mandate:** LQ/SQ (VSQ) entries are allocated at dispatch via `insert_load`/`insert_store`; the predictor is queried combinationally in the same cycle and the prediction rides the uop.
- **Key identifiers:** `insert_load`, `insert_store`, `check_inst(pc)`, `ss_dep{valid, sq_idx, strict}`, `alloc_store`, `lq_idx`/`vsq_id` combinational return
- **Homes:** `must:` LSQv2_LSQParentCL, LSQv2_StoreSetCL, LSQv2_LoadUnit · `should:` LSQv2_VirtualLoadQueue, LSQv2_VirtualStoreQueue
- **Check hint:** grep `check_inst` / `alloc_store` | `n.c.`

## RC-A8-12 — The per-SQ-entry `dependents` bit vector is retired in v2
- **Source:** ADR 0020 §3 Added (v1 mechanism) vs LSQv2 replacement
- **Status line:** ADR 0020 — Accepted (its §3 mechanism is a v1-only construct; LSQv2 replaces it)
- **Mandate:** whether expressed as the v1 dependents bit vector or otherwise, the wake/park mechanism must be keyed on VSQ ids and frontiers, not on per-entry SeqNum lists.
- **Key identifiers:** `dependents`, `pending_producers`, `mdp_wakeup`, `DependentBroadcastWidth`, `C_MA`
- **Homes:** `must:` LSQv2_StoreSetCL (`NEW CallerIfcCL output mdp_wakeup (W14): the v1 dependents bit-v… is retired`, `:191`) · `should:` LSQv2_LoadQueueReplay
- **Check hint:** grep `dependents` / `pending_producers` | `n.c.` (only retirement hits)

## RC-A8-13 — TLBI is full-flush + eager, and re-homed per structure
- **Source:** ADR 0021 C3 decisions 1–6
- **Status line:** `> **Status:** Accepted` / `> **Date:** 2026-07-06` / `> **Supersedes:** Partially supersedes ADR 0013 (TLBI interface …)`
- **Mandate:** `tlbi_inv(tid)` marks all translated-but-unresponded in-flight entries stale (full flush, no addr range); each structure owns its own stale flag and re-issues the translate eagerly; the parent asserts `tlbi_sync_comp` only when every structure reports zero stale.
- **Key identifiers:** `tlbi_inv`, `tlbi_sync_comp`, `stale`, `stale_epoch`, `has_stale[tid]`, `stale_count[tid]`, `state_tlb_walk_epoch[tid]`, `W4a`
- **Homes:** `must:` LSQv2_LSQParentCL (W16 TLBI router), LSQv2_LoadQueueReplay, LSQv2_LoadUnit, LSQv2_StoreUnit, LSQv2_PhysicalStoreQueue · `should:` LSQv2_TestbenchInjection
- **Check hint:** grep `tlbi_inv` | `n.c.` — note the v1 field name `has_stale_translation` has **zero** occurrences; re-spelled `stale`/`stale_epoch` in v2.

## RC-A8-14 — Snoop ReExec without a DTLB re-trigger — SUPERSEDED in LSQv2
- **Source:** ADR 0021 C4; superseded for LSQv2 by ADR 0043 E1
- **Status line:** ADR 0021 — Accepted; but **this mechanism is explicitly retired inside LSQv2** (Block `:10` lists ADR 0016 as superseded; LoadQueueRAR `:170`/`:172` retire the v1 `snoop_inv` semantics and the blanket re-exec)
- **Mandate (residual):** the *v1 blanket* `possible_load_violation` + re-exec form must not survive; the replacement is LoadQueueRAR's selective `flushAfter`.
- **Key identifiers:** `possible_load_violation`, `snoop_inv`, `released`, `kind='rar_flush_after'`, `old_vd`
- **Homes:** `must:` LSQv2_LoadQueueRAR · `must-not:` any other alias
- **Check hint:** grep `possible_load_violation` | `n.c.` (only retirement hits)

## RC-A8-15 — Split/unaligned: per-fragment D-Cache access, no forwarding for split
- **Source:** ADR 0021 C10
- **Status line:** ADR 0021 — Accepted
- **Mandate:** a page-crossing access is issued as two independent cflows each carrying its own PA and `memory_type`; neither relies on forwarding.
- **Key identifiers:** `is_frag1`, `cflow`, `line_paddr`, `cross-line`, `no UQ` (the UnalignQueue is deleted, ADR §15 R4)
- **Homes:** `must:` LSQv2_StoreUnit (`g-frag1`, cross-line two-cflow form), LSQv2_PhysicalStoreQueue, LSQv2_LoadUnit · `should:` LSQv2_Block §3.4
- **Check hint:** grep `is_frag1` | `n.c.`

## RC-A8-16 — Squash range keyed by ALLOCATION POSITION, never by seqnum
- **Source:** ADR 0034 Amendment (P7, 2026-09-26)
- **Status line:** `**Status:** Implemented (verified live 2026-09-16 …). Original: Draft … **Amended 2026-09-26 (P7): the range key is an allocation position, not a seqnum — see the Amendment section below and ADR 0010.**`
- **Mandate:** every functional squash-range predicate keys on the ROB allocation position `(rob_idx, window-generation)`; any `inst.seqnum > sre.boundary` spelling is historical and must not be reintroduced.
- **Key identifiers:** `boundary_pos`, `youngest_pos`, `last_retired_pos`, `alloc_no`, `boundary_rob_idx`, `alloc_pos`, `lq_snap`/`vsq_snap`
- **Homes:** `must:` LSQv2_Block §6.6, LSQv2_LSQParentCL §3.2, LSQv2_VirtualLoadQueue §3.4, LSQv2_LoadQueueReplay | `n.c.`
- **Check hint:** grep `boundary_pos` vs `boundary` alone

## RC-A8-17 — `sre_id` is carried, and `rob_sre_query` has two consumers
- **Source:** ADR 0034 §4/§6 amendment (ADR 0042 Design A′)
- **Status line:** ADR 0034 — Implemented (amended P7)
- **Mandate:** each memory uop carries its SRE epoch id from dispatch so the squash path and Commit's IEW-squash guard can index one SRE (a direct lookup, never a CAM scan).
- **Key identifiers:** `sre_id`, `ic_misp_sre_id`, `ic_squash_sre_id`, `insert_load(…, sre_id)`, `rob_sre_query`
- **Homes:** `must:` LSQv2_Block §3.1 `:283`, LSQv2_LoadUnit §1.1, LSQv2_LoadQueueRAW/RAR (`entries[i].sre_id`) · `should:` LSQv2_TestbenchInjection (`emit_vec_uop(…, sre_id)`)
- **Check hint:** grep `sre_id` | `n.c.`

## RC-A8-18 — LFST populated at DISPATCH, keyed by the store-side index
- **Source:** ADR 0035 Decision §1–§2 (reverses ADR 0024 D5)
- **Status line:** `**Date:** 2026-08-05` / `**Status:** Accepted` / `**Supersedes:** ADR 0024 Decision 5 (only D5; ADR 0024 D1-D4, D6 stand)`
- **Mandate:** `alloc_store` writes `LFST[ssid]` at dispatch; the key is the per-uop store index (`vsq_id` in v2), never a seqnum; `issue_store` (populate at execute) is dead.
- **Key identifiers:** `alloc_store`, `state_lfst[LFSTEntries]{valid, vsq_id, rob_idx}`, `issue_store` (retired), `check_inst → (ssit_hit, ssid, strict, lfst_valid, producer_sq_idx)`
- **Homes:** `must:` LSQv2_StoreSetCL §0/§3.1 | `n.c.`

## RC-A8-19 — LFST clearing must be UNCONDITIONAL (never gated on `fsm`/`addr_ready`)
- **Source:** ADR 0035 Decision §3 + V2-F3 addendum
- **Status line:** ADR 0035 — Accepted
- **Mandate:** no `fsm=="idle"`-style gate may ever suppress a `clear_lfst`; every squashed and every deallocating store clears its LFST row, and an acceptance counter must prove it fires.
- **Key identifiers:** `clear_lfst`, `clear_lfst_fires > 0`, `free_store(tid, vsq_id)`, row `8b`, `LFST liveness` invariant
- **Homes:** `must:` LSQv2_StoreSetCL §3.4 #2/#5, LSQv2_LSQParentCL rows 8/8b | `n.c.`
- **Note:** ADR 0035 §3 additionally mandates clear **at address translation**; see finding **F-2**.

## RC-A8-20 — Load-on-load violation — SUPERSEDED for LSQv2
- **Source:** ADR 0016 (whole), amendment `:40`
- **Status line:** `> **Status:** Accepted` / `> **Date:** 2026-07-05`
- **Mandate (residual):** whatever replaces it must still carry `rob_idx` + `sre_id` on its fire site.
- **Key identifiers:** `possible_load_violation`, `LSQCheckLoads`, `kind='rar_flush_after'`
- **Homes:** `must:` LSQv2_LoadQueueRAR (E1 replacement) | no other home
- **Check hint:** Block `:10` declares it superseded | `n.c.`

## RC-A8-21 — STA/STD is the ONLY store path
- **Source:** ADR 0027 Decision
- **Status line:** `## Status` / `Accepted (grilling session 2026-07-08; **2026-07-10 grilling: remove SplitStoreMicroOps gating, STA/STD is the ONLY path, remove legacy execute_store**)`
- **Mandate:** stores always decompose into STA (address) + STD (data); the unified `execute_store` CalleeIfcCL does not exist; STD may arrive before STA and buffers without a transition.
- **Key identifiers:** `execute_store_addr`, `execute_store_data`, `execute_store` (removed), `store_uop ∈ {ADDR, DATA}`, `write_addr`, `write_data`
- **Homes:** `must:` LSQv2_StoreUnit §1.1, LSQv2_Block §3.1 `:286`/`:287` · `should:` LSQv2_PhysicalStoreQueue
- **Check hint:** grep `execute_store\b` (unified form) | `n.c.`

## RC-A8-22 — The per-entry SQ FSM (`idle→waiting_addr→…→executed`) is retired in v2
- **Source:** ADR 0027 "SQ entry FSM (single unified path)" vs LSQv2 replacement
- **Status line:** ADR 0027 — Accepted (its FSM is a v1 construct)
- **Mandate (residual):** the *timing discipline* survives — every store-readiness event must fire at the address/data **write edge**, never at a Q-level FSM state.
- **Key identifiers:** V2-F2, `write_addr`/`write_data` edge, `found_waiting_data`, `waiting_sq_idx`, `mark_store_addr_ready`
- **Homes:** `must:` LSQv2_StoreUnit V2-F2 (`:22`, `:257`) · `must-not:` no Q-level FSM anywhere (Block `:514` states v2 has no queue-level FSM to tabulate) | `n.c.`

## RC-A8-23 — FENCE never allocates a *dummy LQ* entry; no separate barrier-SN storage
- **Source:** ADR 0029 Decision (superseded for LSQv2 by ADR 0041 §4, and its dummy-LQ half further superseded by ADR 0043 §10)
- **Status line:** `> **Status:** Accepted` / `> **Date:** 2026-07-10` / `> **Supersedes:** ADR 0020 Decision 4`
- **Mandate:** barrier state lives inside LSQ entries (in v2: one VSQ entry), never in Python `set()` side-storage.
- **Key identifiers:** `state_loadBarrierSNs`, `state_storeBarrierSNs`, `is_fence_load`, `is_fence_store`
- **Homes:** `must:` absence set-wide. Surviving `is_fence_store` occurrences are the frozen v1 `insert_store` signature only (Block `:284`). | `n.c.`
- **Check hint:** grep `BarrierSNs` / `is_fence_load`

## RC-A8-24 — D-1=B: one ROB entry per instruction (all sibling uops share `rob_idx`)
- **Source:** ADR 0034 logical consequence + ADR 0043 D-1=B; cross-cuts every per-uop key above
- **Status line:** ADR 0043 — LSQv2 authority
- **Mandate:** every per-uop record/map/arbitration key must include a uop component (`uop_id` / `(vsq_id, uop_idx)`); `rob_idx` alone is legal only for a genuinely per-INSTRUCTION record.
- **Key identifiers:** `uop_id`, `uop_idx`, `ls_insts[rob_idx]`, `D-1=B`
- **Homes:** `must:` LSQv2_Block §7 sweep (a), LSQv2_VectorLSQ, LSQv2_VirtualStoreQueue | `n.c.`
- **Check hint:** grep `D-1=B`

---

# LIVE-CARRYOVER SWEEP RESULTS

## S-1 — `seqnum` live-hit verdict table (all 15 `LSQv2_*.md`)

Every occurrence below is **LIVE (unstruck)** in the file as read on 2026-10-14.
Classification: **(a) functional key use = BLOCKER · (b) debug/trace/payload/prose mention = ok · (c) struck = ok.**

| # | file:line | quote (trimmed to the anchor) | class |
|---|---|---|---|
| 1 | `LSQv2_Block_Spec.md:9` | "`[0042](../…/0042-seqnum-age-keys-positions.md)` (anchor law)" | (b) ADR cross-ref |
| 2 | `LSQv2_Block_Spec.md:283` | "`insert_load` \| … `(seqnum, tid, pc, …)`" | (b) frozen payload field |
| 3 | `LSQv2_Block_Spec.md:284` | "`insert_store` \| … `(seqnum, tid, pc, … is_fence_store …)`" | (b) frozen payload field |
| 4 | `LSQv2_Block_Spec.md:290` | "`commit_loads` / `commit_stores` \| … `(tid, youngest_seqnum, retire_pos)`" | (b) frozen port signature |
| 5 | `LSQv2_Block_Spec.md:302` | "`fu_real_complete` / … \| `(cluster_id, iq_local_id[, seqnum])`" | (b) diagnostic trailing arg |
| 6 | **`LSQv2_Block_Spec.md:313`** | "**the authoritative retire key is `youngest_seqnum` (semantically youngest `rob_idx`)**" | **(a) BLOCKER** |
| 7 | `LSQv2_Block_Spec.md:314` | "**Seqnum ban (Q-6 §8.2, set-wide):** `seqnum` is a frozen-signature pass-through only" | (b) the ban itself |
| 8 | `LSQv2_Block_Spec.md:398` | "`create_vec_load(seqnum, tid, dest_vec_reg, …)`" | (b) pass-through completion payload |
| 9 | `LSQv2_Block_Spec.md:524` | "Commit: `commit_loads(tid, youngest_seqnum, retire_pos)` — the port **frees nothing**" | (b) but see S-1 verdict note |
| 10 | `LSQv2_Block_Spec.md:586` | prose within the write-skip carrier row | (b) prose |
| 11 | `LSQv2_Block_Spec.md:653` | "**Seqnum ban (set-wide audit, Q-6 §8.2):** … never a functional key" | (b) the ban itself |
| 12 | **`LSQv2_LSQParentCL_SubBlock_Spec.md:155`** | "`commit_loads` → VLQ `pop_by_retire_pos(tid, retire_pos)` (ADR 0010; **advisory watermark** — the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx`, Q-6 …)" | **(a) BLOCKER** |
| 13 | `LSQv2_LoadUnit_SubBlock_Spec.md:194` | "`fu_early_complete(cluster_id, iq_local_id, seqnum=0)`" | (b) diagnostic trailing arg |
| 14 | `LSQv2_MergeBuffer_SubBlock_Spec.md:10` | ADR cross-ref line | (b) cross-ref |
| 15 | `LSQv2_MergeBuffer_SubBlock_Spec.md:19` | "`create_vec_load(seqnum, tid, …)` per uop" | (b) payload |
| 16 | `LSQv2_MergeBuffer_SubBlock_Spec.md:46` | "`alloc_slot` \| … `(tid, rob_idx, uop_idx, seqnum, dest_vec_reg, …)`" | (b) payload |
| 17 | `LSQv2_MergeBuffer_SubBlock_Spec.md:56` | "`create_vec_load` \| … `(seqnum, tid, dest_vec_reg, …)`" | (b) payload |
| 18 | `LSQv2_MergeBuffer_SubBlock_Spec.md:66` | "**Functionally inert** (the set-wide seqnum ban, Block §3.1): never compared" | (b) explicit inertness statement |
| 19 | `LSQv2_MergeBuffer_SubBlock_Spec.md:173` | "`test_seqnum_passthrough.py` … re-emitted on the completion **unchanged**" | (b) test of inertness |
| 20 | `LSQv2_MergeBuffer_SubBlock_Spec.md:225` | "[g-V8] — CLOSED / TOMBSTONED" | (b) tombstone |
| 21 | `LSQv2_MergeBuffer_SubBlock_Spec.md:234` | tombstone register header | (b) prose |
| 22 | `LSQv2_MergeBuffer_SubBlock_Spec.md:238` | `~~**`create_vec_load` `seqnum` field [g-V8]**~~ — RULED` | **(c) struck — ok** |
| 23 | `LSQv2_MergeBuffer_SubBlock_Spec.md:241` | "`seqnum`'s upstream leg is now STATED … LANDED, not open" | (b) tombstone closure |
| 24 | `LSQv2_StoreSetCL_SubBlock_Spec.md:17` | "**Key migration (V-keys, Block §2):** v1's seqnum-keyed tables are re-keyed to **`sq_idx`/`rob_idx`**" | (b) migration note (correct direction) |
| 25 | `LSQv2_StoreSetCL_SubBlock_Spec.md:91` | XS §11.1 mapping note | (b) prose |
| 26 | `LSQv2_StoreSetCL_SubBlock_Spec.md:188` | "**Ports re-keyed:** seqnum → `(sq_idx, rob_idx)` throughout" | (b) migration note (correct direction) |
| 27 | `LSQv2_StoreSetCL_SubBlock_Spec.md:189` | "`check_inst` return widened: `(valid, producer_seqnum)` → `(ssit_hit, ssid, strict, lfst_valid, producer_sq_idx)`" | (b) historical-form migration note |
| 28 | `LSQv2_StoreSetCL_SubBlock_Spec.md:190` | OLD NAME rename row (`g-P2`) | (b) rename record |
| 29 | `LSQv2_TestbenchInjection_Spec.md:64` | "`emit_vec_uop(VecLSQUop, pc, seqnum, rob_idx, dispatch_slot, sre_id)`" | (b) TB payload mirror |
| 30 | `LSQv2_TestbenchInjection_Spec.md:92` | "`emit_barrier(kind ∈ {fence, aq_anchor, rl_anchor}, rob_idx, pc, seqnum)`" | (b) TB payload mirror |
| 31 | `LSQv2_VectorLSQ_SubBlock_Spec.md:55` | "MergeBuffer `alloc_slot` \| … `(tid, rob_idx, uop_idx, seqnum, …)`" | (b) payload |
| 32 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:116` | "The external `commit_loads(tid, youngest_seqnum, retire_pos)` port stays frozen and callable" | (b) but see S-1 verdict note |
| 33 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:121` | "`youngest_seqnum` is a **diagnostic mirror** (v1 parity), ignored functionally (the seqnum ban)" | (b) explicit inertness |
| 34 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:127` | "**`commit_loads` frees nothing** … plus the `youngest_seqnum` diagnostic mirror" | (b) explicit inertness |
| 35 | **`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:37`** | "`retire_walk` \| Commit router (W12; the frozen `commit_stores(tid, youngest_seqnum, retire_pos)`) \| `(tid, youngest_seqnum, retire_pos)`" | **(a) BLOCKER (store side)** |
| 36 | **`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:123`** | "Walk VSQ entries from `state_retire_ptr` while the entry's `rob_idx` is covered by the head instruction's retire (**rob-keyed, per `youngest_seqnum`; `retire_pos` advisory**)" | **(a) BLOCKER (store side)** |

### S-1 verdict — the one real defect (F-1)

Six hits are self-consistent explicit-inertness statements (rows 18, 33, 34) or pass-through payloads (correct under RC-A8-06).
**Five rows are not** — rows **6, 12, 35, 36** name `youngest_seqnum` as the **authoritative retire key** with `retire_pos` demoted to an *advisory* watermark, in direct contradiction of the set's own ban at rows 7/11 and of VLQ's row 33. Row 9 is the same claim restated for the load side.

Two defects compound it:
1. **Direct self-contradiction inside one file.** `LSQv2_Block_Spec.md:313` (authoritative key = `youngest_seqnum`) sits two lines below `:314` (seqnum is never a functional match key). Both are unstruck normative sentences.
2. **Cross-file contradiction.** The load side (VLQ `:121`) calls `youngest_seqnum` a *diagnostic mirror* while the store side (VSQ `:123`, parent `:155`) makes it *authoritative*. Two files, two verdicts, one frozen port argument.
3. **Semantic hazard.** The parenthetical "**≡ youngest `rob_idx`**" asserts an identity between a 48-bit fetch seqnum and a narrow ROB position. That identity is exactly the age-key conflation ADR 0042 retired: it is unbounded under squash-and-refetch epochs, has no wrap rule, and no LSQv2 file states whether the walk compares the seqnum value against `entries[i].rob_idx` (types disagree) or against nothing at all. The comparison is **unspecified**.
4. **No raising checker.** ADR 0042's policy (RC-A8-09) requires a recomputed seqnum verdict that raises on disagreement. No LSQv2 file specifies one for the retire key.

**Recommendation:** the set needs a single ruling — either re-key the retire walk's input to the frozen `retire_pos`/youngest `rob_idx` (making `:313` a strike) or declare `youngest_seqnum` dead input and name the `rob_idx` field the walk reads. Until then the store-side retire walk has no well-defined key.

## S-2 — ADR 0041 barrier-placeholder supersession sweep

All pre-0043 barrier shapes are correctly retired. Evidence:

| pre-0043 shape | where it is retired | verdict |
|---|---|---|
| "SQ entry + PSQ slot" placeholder | `LSQv2_LSQParentCL:18` — `~~ADR 0041: barrier placeholders are ordinary VSQ entries with `reqNum = 1`~~` — **SUPERSEDED for pure placeholders (ADR 0043 §10)**` | struck — ok |
| `fence_complete` chain | `LSQv2_VirtualStoreQueue:202` — "v1's `fence_complete` is dead, Block §3.1" | no live user — ok |
| PSQ-side §3.6 barrier text | `LSQv2_PhysicalStoreQueue:24`, `:224` — "the old §3.6 barrier text is superseded" | superseded — ok |
| `is_fence_load` dummy LQ entry | zero occurrences set-wide | clean |
| `_is_load_barred` / `_is_store_barred` | zero occurrences set-wide | clean |
| `clear_youngest_pointer` / `youngest_older_store_sq_idx` | zero occurrences set-wide | clean |

Positive evidence the 0043 shape IS specified: Block `:565`, VSQ `:200`, PSQ `:24`, StoreUnit `:119`, LSQParentCL `:110`, TestbenchInjection `:92`, VSQ test `:256`. **No live pre-0043 barrier carryover found.**

## S-3 — ADR 0035 LFST reversal sweep

No pre-0035 LFST behaviour survives:

- `issue_store` (populate-at-execute) — zero occurrences set-wide, retired at `LSQv2_StoreSetCL:18` ("v1 wrote LFST at store execute (`issue_store`) … The execute-time write is retired").
- No "populate at `fsm='executed'`" wording; `alloc_store` at dispatch is normative (`StoreSetCL:18`, §3.1).
- No seqnum-keyed LFST: `state_lfst[] = {valid, vsq_id, rob_idx}` (`StoreSetCL:67`).
- `producer_seqnum` appears **once**, inside the widened-return migration note (`:189`) — historical form only, ok.
- `set_dependent_by_seq` — zero occurrences.
- **Residual (F-2):** ADR 0035 §3 mandates the LFST clear **at store address translation**. LSQv2 deliberately does not do that — `StoreSetCL:115` states "The LFST table is **not** modified here" — and instead clears at two later edges: `squash` (§3.4 #2, at the G-42 mark) and `free_store` on VSQ FREE/DEALLOC (§3.4 #5). That is a **deliberate widening of the LFST lifetime beyond ADR 0035's invariant** ("LFST valid ⟺ store dispatched but not yet translated"). No file records the supersession or re-proves the §3.5 properties (LFST liveness §2 #1, uniqueness §2 #2) against the longer lifetime. Safety appears to rest on the `vsq_id`-match guard plus the frontier-based strict gate, but that argument is nowhere written down. **Flag for the main agent: either ADR 0043 supersedes ADR 0035 §3 and nobody wrote it down, or the invariance needs restating.**

## S-4 — other sweeps (clean)

| mechanism | result |
|---|---|
| `dependents` bit vector / `pending_producers` (ADR 0020 §3) | retired at `StoreSetCL:191`; replaced by `mdp_wakeup` + LRQ `C_MA` frontier poll — clean |
| five LSQ→IQ feedback paths (ADR 0020 §5) | zero occurrences — clean |
| unified `execute_store` (ADR 0027) | zero occurrences; only the split pair exists — clean |
| Q-level SQ FSM `waiting_addr`…`executed` (ADR 0027) | zero occurrences; Block `:514` states v2 has no queue-level FSM — clean |
| `possible_load_violation` (ADR 0016/0021 C4) | only within explicit retirement notes (Block `:10`/`:320`, RAR `:170`/`:172`, RAW `:173`, LoadUnit `:282`) — clean |
| `has_stale_translation` (ADR 0021 C3 field name) | zero occurrences; re-spelled `stale`/`stale_epoch` per structure with eager re-issue (W4a) — clean |
| seqnum-keyed SRE range (ADR 0034 historical form) | zero functional occurrences; every site uses `boundary_pos`/`alloc_pos` + `sre_id` — clean |
| `state_loadBarrierSNs` / `state_storeBarrierSNs` (ADR 0029) | zero occurrences — clean |

---

## Summary table — entries per ADR

| ADR | Status line captured verbatim | entries | live carryover found |
|---|---|---|---|
| 0041 fence-aq-rl barrier placeholder | `Implemented (2026-09-26, commit c30271d5f5). Accepted (grilled 2026-09-05).` + `Superseded (partial) by ADR 0043 §10 (2026-10-05, LSQv2 only)` | 5 (RC-A8-01…05) | none |
| 0042 seqnum age-keys positions | `Accepted (implemented and merged 2026-09-26; Design B selector corrected 2026-09-26 …)` + `Extended by ADR 0043 §3/§10` | 4 (RC-A8-06…09) | **F-1 (5 rows) — see S-1** |
| 0020 LSQ owns re-execution | `Accepted` / `2026-07-06` / `Supersedes: ADR 0004` | 3 (RC-A8-10…12) | none |
| 0021 TLBI / snoop / split | `Accepted` / `2026-07-06` / `Supersedes: Partially supersedes ADR 0013` | 3 (RC-A8-13…15) | none (C4 superseded in v2; field renamed) |
| 0034 squash range entry (SRE) | `Implemented (verified live 2026-09-16 …). Original: Draft … Amended 2026-09-26 (P7): the range key is an allocation position, not a seqnum` | 2 (RC-A8-16…17) | none |
| 0035 LFST reverse 0024 D5 | `2026-08-05` / `Accepted` / `Supersedes: ADR 0024 Decision 5 (only D5 …)` | 2 (RC-A8-18…19) | **F-2 — see S-3** |
| 0016 load-on-load violation | `Accepted` / `2026-07-05` | 1 (RC-A8-20) | none (explicitly superseded for LSQv2) |
| 0027 STA/STD decomposition | `Accepted (grilling session 2026-07-08; 2026-07-10 grilling: remove SplitStoreMicroOps gating …)` | 2 (RC-A8-21…22) | none |
| 0029 fence tracks via LSQ entries | `Accepted` / `2026-07-10` / `Supersedes: ADR 0020 Decision 4` | 2 (RC-A8-23…24) | none |

**Total entries: 24** (0041:5, 0042:4, 0020:3, 0021:3, 0034:2, 0035:2, 0016:1, 0027:2, 0029:2).

### ADRs whose Status says Superseded/Deferred but whose mechanism still appears live
- **ADR 0029** (Superseded in part by ADR 0041, and for LSQv2 by ADR 0043 §10): its dummy-LQ fence entry and `is_load_barred`/`is_store_barred` seqnum scans are **absent** from the LSQv2 set — correctly applied. Its *retained* half survives re-shaped as `barrier_processed` on a VSQ entry. **Nothing live to strike.**
- **ADR 0016** (Status still plaintively `Accepted` — never updated): its mechanism is **superseded inside LSQv2** by LoadQueueRAR's `flushAfter`, and the set says so at Block `:10`. **Nothing live to strike**; the ADR's own Status header is stale and should be marked.
- **ADR 0021 C4** (partially superseded): retired inside LSQv2 in favour of E1/RAR. **Nothing live to strike.**
- No ADR was found whose *mechanism* (as opposed to its name) survives live in the LSQv2 set. The only live carryover is the **`youngest_seqnum` retire key (F-1)**, and it is a violation of **ADR 0042** — an ADR whose own Status is `Accepted`, i.e. fully live.
