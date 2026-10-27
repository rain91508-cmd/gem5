# A9 — 15 份规格的跨文件一致性与接缝矩阵

Baseline: `27a31556db` (git HEAD), worktree clean, 2026-10-08.
Scope: 15 `LSQv2_*` specs in `block_spec_cl/`, authority `superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`.
Method: per-object grep sweep + targeted `Read` of non-truncated lines. Lines are WIDE (>2000 chars); many table rows truncate, so payload-field verification relies on the visible (non-omitted) line fragments plus the records the specs themselves carry about each seam. Each finding states verified/unverified.

## Summary (≤10 lines)
- 0 functional (B) divergences; 3 M-class naming seams; 4 m-class stray/derivation items.
- `seqnum` is **never** a functional key anywhere (all frozen pass-through) → functional-use count = 0.
- All flagged "should-have-been-renamed" legacy names (`numLsElem`, `UnalignQueue`, `paddr2`, `vec_inactive`, `storeSetHit`/`ssid`, `sq_idxs`→`vsq_ids`, `store_pc`/`store_rob_idx` on `nuke_out`, `VecUopEntries`/`uops[]`/`elem_to_cflow`, `set_canWB`) are **consistently retired or re-keyed** — no live contradiction.
- Seam matrix: **0 functional producer↔consumer mismatches** across W1–W21 + suffixed rows; 2 documented name seams (PAR-23, Q1).
- Cross-references sampled all resolve; no dangling § target confirmed.

## 1. Terminology divergences

**A9-M1 — `has_mask` survives in Block but is DELETED in MergeBuffer (ADR §20).** [M, verified]
- Block side: `LSQv2_Block_Spec.md:56` ("…per-element byte bitmap; mask/**has_mask** via `vec_exec_context`, §3.6") and `LSQv2_Block_Spec.md:175` ("per-element byte bitmap + mask/**has_mask**; bound ≥ 8").
- MergeBuffer side: `LSQv2_MergeBuffer_SubBlock_Spec.md:70` ("…generalizes `has_old_vd` and now the mask's flag too… the former **`has_mask` is deleted**, ADR §20") and `:221` ("`has_mask`'s consumer … RULED by ADR §20 … now their tombstones").
- The implementer reading Block §3.6/§2.2 would expect a `has_mask` field/signal on the merge-buffer slot; the authoring sub-block says the field is gone and the mask arrives as part of `vec_exec_context`. Same object, two different answers.
- Change: Block §3.6 and §2.2 should drop `has_mask` and read "mask via `vec_exec_context`" to match MergeBuffer §1.1/§2.

**A9-M2 — `squashed_num` (Block/parent) vs `squashed_sq_idx` (StoreSetCL) on the squash fan-out.** [M, verified, documented PAR-23]
- Parent side: `LSQv2_LSQParentCL_SubBlock_Spec.md:132` (W13 row 8: "`squash(squashed_sq_idx, tid)` … **PAR-23 name seam:** this row keeps the v1 argument name `squashed_num` in Block §6.6's fan-out signature").
- StoreSetCL side: `LSQv2_StoreSetCL_SubBlock_Spec.md:19`/`§1.1` declares `squashed_sq_idx`; `LSQv2_StoreSetCL_SubBlock_Spec.md:232` records the two-spelling seam.
- Payload is identical (the VSQ-id flush boundary); only the argument *name* differs. Flagged, not unilaterally renamed. Change: coordinated rename to `squashed_sq_idx` in parent W13 + Block §6.6 (author ruling).

**A9-M3 — port name `enq_alloc(uop)` (parent W1) vs `accept_vec_uop` (VectorLSQ callee).** [M, verified, ruled Q1]
- Parent: `LSQv2_LSQParentCL_SubBlock_Spec.md:54` (W1 names the route `enq_alloc(uop)`, generic because it fans out to VLQ/VSQ/VectorLSQ/StoreSetCL/NSQ).
- VectorLSQ: `LSQv2_VectorLSQ_SubBlock_Spec.md:46` (local callee port `accept_vec_uop`); `:60` ("**Q1 — CLOSED as a CONVENTION, ADR §~:** the two need not agree … RULED"). Precedent: LRQ declares `enqueue` while W6b describes the edge in prose.
- Not a functional gap; documented convention. Change: none required (ruled) — keep as a recorded seam.

**A9-m1 — `uopIdx` (camel) inside `accept_vec_uop` payload vs `uop_idx` everywhere else.** [m, verified]
- `LSQv2_VectorLSQ_SubBlock_Spec.md:46` payload lists `(tid, rob_idx, **uopIdx**, pc, is_load)` while `:47`/`LSQv2_LSQParentCL_SubBlock_Spec.md:55` (W2) and `LSQv2_Block_Spec.md:364` use `uop_idx`. Stray camel spelling of the same field.
- Change: VectorLSQ §1.1 `accept_vec_uop` row → `uop_idx`.

**A9-m2 — suspect zero-width space inside `nsLsElem` token in VectorLSQ.** [m, unverified]
- Grep/Read of `LSQv2_VectorLSQ_SubBlock_Spec.md` (e.g. `:46`,`:47`,`:70`,`:73`) renders the token as `ns<E2><80><8B>LsElem` (= `ns` + U+200B zero-width space + `LsElem`) in some tooling, whereas the same token matches cleanly elsewhere (parent W1/W2, PSQ, StoreUnit). If a U+200B is physically present it is a latent defect that would break a string match on `nsLsElem`.
- Change: confirm and strip any U+200B in VectorLSQ (verify with a hex/Unicode grep).

**A9-m3 — `sq_idx` retained as consumer-facing store key while `vsq_id` is canonical (documented alias).** [m, verified, intentional]
- StoreSetCL keeps `ss_dep.sq_idx` / `producer_sq_idx` (`LSQv2_StoreSetCL_SubBlock_Spec.md:195`,`:209`) with the alias declared once at §0; `LSQv2_Block_Spec.md:122` defines `SQIdxW = IdxW(VSQSize)` "the VSQ entry id (`sq_idx`, `entry_id` for a store)". The key-space is one (VSQ id); the two spellings are declared equivalent. Low risk because declared, but it is exactly the "old name that survived" the task asked to report.
- Change: none required (alias declared); optionally normalize to `vsq_id` for reader clarity.

**Verified-removed (NOT findings — all consistent retirements):**
- `numLsElem`: only historical/strike context (`Block:11` struck; `TestbenchInjection:71` "retired with the range echo"). No live functional use.
- `UnalignQueue` / `paddr2` / `uq` / `uq_pending` / `xhold`: all struck "DELETED (ADR §15 R4)" in StoreUnit:9/47/92/102/113/115/169/172/219/271/297, PSQ:94/114/186, VSQ:269, VectorLSQ:16, MergeBuffer:10/217/231, Block:57/88/106/137. No live second-PA mechanism.
- `vec_inactive`: PSQ:190 struck; VectorLSQ:102 "supersedes the prior born-`vec_inactive` rule". Removed.
- `storeSetHit` / `ssid` as `mark_store_addr_ready` args: DELETED → single `vsq_id` (parent W4 `:58`; StoreSetCL §1.1/§3.3; StoreSetCL:136/177/184/232). `ssid` still appears in `check_inst` *return* `(ssit_hit, ssid, strict, lfst_valid, producer_sq_idx)` (StoreSetCL:184) — that is a different call and is consistent.
- `sq_idxs` → `vsq_ids`: RULED ADR §20 (LoadQueueReplay:46; StoreSetCL:231; parent W14 `:69`).
- `store_pc` / `store_rob_idx` on `nuke_out`: re-keyed to `store_vsq_id` by ADR §20 (parent W7 `:62`; StoreSetCL §3.2 #0 `:173`/`:212`); `store_pc` is resolved *internally* inside StoreSetCL from `state_storeList[vsq_id].pc`. No fire site carries `pc`/`rob_idx`.
- `VecUopEntries` / `uops[]` / `elem_to_cflow`: migrated to `ls_insts[]` (per-instruction, ADR §20) and PSQ/ORB-entry-local `elem_to_cflow` map (VectorLSQ:64/70/206; Block:175/177/195). Surviving `uops[]` mentions are all in deletion context.
- `set_canWB`: appears only inside "retired set-wide (N2)" notes (parent `:67`/`:254`); canonical `set_can_wb` used everywhere.
- `seqnum` functional-use count = **0**: every occurrence is a frozen pass-through — MergeBuffer:66 (`functionally inert … never compared, never an ordering key`), Block:301/588 (`seqnum ban … never a functional match key`), VSQ:37/115 (`youngest_seqnum` advisory/diagnostic, ignored functionally), Testbench:92 (`emit_barrier … seqnum` pass-through). No functional path keys on `seqnum`.

## 2. Parameter/constant divergences

Consistent across citing files (verified):
- `PSQSize` 64/16, `ORBSize = PSQSize/4` (16/4), `VSQSize` 128/32, `MaxFlowNum` 16 (parity) / 32 / 64 (tiers), `NSQSize = MaxFlowNum` (16 everywhere), `StoreInsertPorts = 4`, `storeAddrPorts = 2`, `VStoreAddrPorts = 1`, `VLoadPorts = 1`, `DTLBPorts = 7`, `FlowIssueRate = 1`, `DependentBroadcastWidth = 4`, `VStdEntries = 8`. `MinimalLsqV2Config` vs parity values agree; the ADR §20 strike that `ORBSize=4 < MaxFlowNum=16` fails the *performance* expectation at minimal is itself consistent (intentional tombstone, not a divergence).
- StoreSetCL cites Block §2.2 for `SSITEntries=1024`/`LFSTEntries=64`/`StoreSetClearThreshold=250000`/`strictResetPeriod=8192`; Block §2.2 (`:178`–`:181`) matches verbatim.

**A9-m4 — `LRQSize` derivation drift *within* Block §2.2.** [m, verified — internal, not cross-file]
- `LSQv2_Block_Spec.md:191` states `LRQSize = 8·MaxFlowNum` ("the formula is the tier default") but the same row's text says the parity point "sits at `7.5·MaxFlowNum`" (= 120), and `:169` (the parity/scaled-down table) gives the scaled-down value 24. Two different multiplier statements (8 vs 7.5) and two different "scaled" values (24 vs 256/512) for the same parameter in the same file.
- Change: reconcile the `LRQSize` formula line with the stated parity 120 = 7.5·MaxFlowNum (either state the parity exception explicitly or fix the 8× formula).

No cross-file parameter value divergence found.

## 3. Invariant divergences

- **Five-frontier set** (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`): Block §0/§3.6 and parent §3.4 publication table both state **five**; parent `:145` warns "a reader who finds four has a stale copy". RAW/StoreSetCL/RAR consumers reference the correct count. No divergence.
- **`sta_done` conjunct (ADR §20 M1)** added to both `visibility` and `retire_ready` frontiers: present in Block §0 and parent §3.4 (`:151`/`:152`) identically. No divergence / no weakening.
- **I1 credit invariant** (`nsLsElem = 2` for scalar store; release `nsLsElem − psLsElem` at STA): Block §0/§6.4, PSQ §3.0/§3.1, StoreUnit §3.1a, parent §3.1 #1 all agree.
- **`sq_phys_idx` means "the VSQ id"**: Block §301/§588; consistent with PSQ/ORB entry-id names (`ps_idx`/`orb_idx`). No sub-block re-defines it as a PSQ slot.
- No sub-block local rule was found to weaken a Block §0 invariant. Restatements are consistent.

## 4. Seam matrix gaps (producer ↔ consumer)

Method: for each W-row, locate producer `file:line`, consumer `file:line`, compare payload field names/order/bounds and confirm the row exists on both sides. **Result: 0 functional mismatches.** Verified seams:

| Seam | Producer | Consumer | Payload agreement |
|---|---|---|---|
| W1 `reserve_credits(tid,[(vsq_id,nsLsElem)]≤StoreInsertPorts)` | parent `:54` | PSQ §1.1/§3.0 (`VSQ:274`,`PSQ:312`) | keyed `vsq_id` ✓ |
| W4 `write_addr(tid,vsq_id,nsLsElem,slot[(vaddr,line_paddr,bank_map,size,memory_type,xlate_epoch,has_exception,cbo_class,is_sc)])` | parent `:58` | PSQ §1.1/§2 (`:94` – `paddr`="this cflow's own line PA", `paddr2` superseded); bound `storeAddrPorts+VStoreAddrPorts` (parent) vs `psLsElem≤MaxFlowNum` (StoreUnit `:266`) — both per-cflow ✓ |
| W4 `mark_store_addr_ready(vsq_id)` | parent `:58` | StoreSetCL §1.1; StoreUnit §1.2/§3.2 ✓ |
| W6a `generation_alloc` returns `[(lq_idx,lrq_idx)]` | parent `:60` | LRQ §1.1/§2/§3.1; LoadUnit latches `lrq_entry_id` (`:99`/`:285`) ✓ |
| W7 `nuke_out→violation(store_vsq_id,load_pc)` | parent `:62`; RAW §1.3 | StoreSetCL §3.2 #0 (`:173`/`:212`) ✓ |
| W14 `mdp_wakeup(tid,vsq_ids≤DependentBroadcastWidth)` | parent `:69` | StoreSetCL §1.2; LRQ §3.2; ruled `vsq_ids` ✓ |
| W20 `uop_drained(tid,vsq_id)` | parent `:78` | PSQ §1.2/§3.5/§3.8 (`:229`/`:329`); VSQ §3.2 #1a (`:85`/`:105`/`:224`); StoreSetCL 8b ✓ |
| W2a `vec_exec_context(tid,mb_index,vma_mask[VLEN],old_vd[VLEN])` | parent `:56` | MergeBuffer §1.1; VectorLSQ §1.2 (`:56` "NOT produced here") ✓ |
| W18a/W18b Q-5′ pending table `{lq_idx,rob_idx,uop_idx,sq_snap,ss_dep{valid,sq_idx,strict},aq_class,strictly_ordered,pc,is_vector_uop,amo_sq_phys_idx,sc_rec_ref,mb_index}` | parent §2 `:98` | LoadUnit §1.1/§3.3 #1; StoreUnit (W18b `:75`) ✓ |
| W19 `set_executed(tid,uop_id)` / W19b `set_store_delivery_done(tid,uop_id)` (`uop_id=(vsq_id,uop_idx)`) | parent `:76`/`:77` | VSQ §1.1; StoreUnit §3.5 #3; VectorLSQ §3.3 #3 ✓ |
| W2 `execute_vec_load`/`execute_vec_store` (M18 `uop_idx`, M4 shape group) | parent `:55` | VectorLSQ §1.1 (`:47`/`:48`); LoadUnit §1.1; StoreUnit ✓ |
| W12 `set_can_wb` | parent `:67` | PSQ §1.1/§3.4; VSQ §1.2 (canonical `set_can_wb`; `set_canWB` only in retired notes) ✓ |

Name seams (documented, not functional gaps):
- **PAR-23** (`squashed_num` vs `squashed_sq_idx`) — see A9-M2.
- **Q1** (`enq_alloc(uop)` route vs `accept_vec_uop` port) — see A9-M3.

No "producer without consumer" or "consumer without producer" on any functional path was found. (`snoop_inv`→RAR is routed via the §1.2a mesh row, not a W-row — acceptable; `tlbi_inv`/`tlb_walk_done`/`tlbi_sync_comp` all have producer+consumer.)

## 5. Cross-reference integrity

- All 15 inter-file markdown `[file](file)` links resolve (all 15 targets exist in `block_spec_cl/`).
- Sampled § targets all exist: Block §6.6 (`:541`), §6.4 (`:521`), §3.5 (`:317`), §2.2/§2.3/§2.6, §0, §3.1, §3.4. `Block §6.6` cited from parent `:132` resolves.
- Self-corrected citation found and already fixed: VectorLSQ `:226` ("§8 #6's citation fixed: **Block §2.3's `VLoadPorts` row** (was '§1.2's')").
- No dangling cross-reference confirmed in the sampled set. **Exhaustive enumeration not performed** (volume of `§x.y` references is very high); recommend a scripted pass as follow-up. Count of confirmed dangling = 0.

## 6. Duplicated normative text with drift

- The **seqnum-ban** paragraph is duplicated in Block §3.1 (`:301`) and Block §2 (`:588`) — near-verbatim, both state `sq_phys_idx` means VSQ id and PSQ/ORB entry ids are `ps_idx`/`orb_idx`. No drift.
- The **`sta_done` conjunct** explanation is duplicated in parent §3.4 `visibility` and `retire_ready` rows (`:151`/`:152`) — identical wording, no drift.
- The **"Block §2 is the single source of every constant"** rule is repeated in StoreSetCL §0/§5/§7 — consistent.
- The **five-frontier / data_ready (g-L11)** rationale is duplicated in Block §3.6 and parent §3.4 — consistent.
- No content/condition/bound drift detected in the sampled duplicates. (The `nsLsElem−psLsElem` release arithmetic is stated identically in Block §0, PSQ §3.0/§3.1, StoreUnit §3.1a, parent §3.1 #1.)

## Coverage & limits
- Lines exceed 2000 chars in nearly every table row; `Read` and `Grep` truncate them. Payload-field verification for the longest rows (e.g. W2/W4 full field lists) relies on visible fragments + the seam records each spec carries; full byte-exact payload comparison of every W-row was not possible.
- Legacy-name sweep is near-exhaustive per the task's enumerated list; all listed names resolve to consistent retirements or documented seams.
- Parameter sweep covers all enumerated parameters plus the VLEN tier table; cross-file values agree except the internal Block `LRQSize` drift (A9-m4).
- Cross-reference enumeration is sampled, not exhaustive.
- `A9-m2` (zero-width space) is unverified pending a Unicode-aware grep.

## Counts: B=0  M=3  m=4
- B: 0
- M: A9-M1 (`has_mask`), A9-M2 (`squashed_num`/`squashed_sq_idx`, PAR-23), A9-M3 (`enq_alloc`/`accept_vec_uop`, Q1)
- m: A9-m1 (`uopIdx` camel), A9-m2 (suspect U+200B in `nsLsElem`), A9-m3 (`sq_idx`/`vsq_id` alias), A9-m4 (`LRQSize` 8× vs 7.5× derivation drift)
- Seam-matrix functional gaps: **0** (2 documented name seams).
- `seqnum` functional-use count: **0**.
