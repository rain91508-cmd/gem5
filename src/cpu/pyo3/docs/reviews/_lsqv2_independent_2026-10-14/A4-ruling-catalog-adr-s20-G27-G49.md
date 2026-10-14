# RC-A4 — ADR 0043 §20 ruling catalog (G-27 … G-49) + Consequences + Rejected alternatives

- **Source file**: `src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
- **Line window**: 301–378 (§20 G-27…G-49 at 301–346; Closing note 349; `## Consequences` 351–360; `## Rejected alternatives` 362–377)
- **Unit**: A4 · independent review, read-only · no CL model run, no simulation
- **Alias map used in `Homes:`** (ADR shorthand → alias token):
  Block → `Block` (LSQv2_Block_Spec.md) · Parent → `LSQv2_LSQParentCL` · StoreUnit → `LSQv2_StoreUnit` ·
  PSQ → `LSQv2_PhysicalStoreQueue` · VSQ → `LSQv2_VirtualStoreQueue` · LoadUnit → `LSQv2_LoadUnit` ·
  VLQ → `LSQv2_VirtualLoadQueue` · RAR → `LSQv2_LoadQueueRAR` · RAW → `LSQv2_LoadQueueRAW` ·
  **LRQ → `LSQv2_LoadQueueReplay` (INFERRED — the alias set has no LRQ file)** · MB → `LSQv2_MergeBuffer` ·
  VectorLSQ → `LSQv2_VectorLSQ` · StoreSetCL → `LSQv2_StoreSetCL` · LQSupport → `LSQv2_LQSupport` · TB → `LSQv2_TestbenchInjection`
- **No alias in the given set** (homes recorded as EXTERNAL, files exist): `DTLBProbeCL_SubBlock_Spec.md`,
  `Commit_Block_Spec.md`, `Dispatch_Block_Spec.md`, `IQ_Block_Spec.md`, `ReadOperand_Block_Spec.md`,
  `WriteBack_Block_Spec.md`, plus tooling `tools/diag/*.py` and `status.md`.

---

## RC-A4-01 — admission vs a RUNNING credit balance
- **Source**: ADR 0043 §20 G-27
- **Line**: 301
- **Mandate**: "the parent evaluates the conjunction **in program order against a running `avail`**, and the two edges draw from that **one** balance." The dispatch edge and the NSQ-promotion edge spend from one balance; no per-request stale combinational read of `free_credits`. `ADR §11`'s non-negativity proof is per-uop (`psLsElem ≤ nsLsElem`) and never covered a bundle sum.
- **Key identifiers**: `avail`, `free_credits`, `reserve_credits`, `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)`, `nsLsElem`, `psLsElem`, `VLoadPorts`, `StoreInsertPorts`
- **Homes**: `must:` Block (§2 sizing assert `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)`), Block (§0 I1), `LSQv2_LSQParentCL` (§3.1 #2), `LSQv2_VirtualStoreQueue` (§3.1), `LSQv2_PhysicalStoreQueue` (§3.0) · `should:` Block (§7), `LSQv2_LSQParentCL` (§6 reset-edge bundle test)
- **asserts**: `reserve_credits` => `avail`; `PSQCredits` => `StoreInsertPorts`
- **Check hint**: `LSQv2_LSQParentCL_SubBlock_Spec.md` §3.1 #2 store-uop conjunction — token `running \`avail\`` (present at :112); `LSQv2_Block_Spec.md` §2 credit rows — token `PSQCredits ≥ MaxFlowNum` (present at :243)

## RC-A4-02 — head priority evaluated POST-TAKE
- **Source**: ADR 0043 §20 G-28
- **Line**: 303
- **Mandate**: "the term is evaluated on **`avail − its_takes`** — an arrival may take credits only if what remains still covers the parked head's promotion (vacuous when the NSQ is empty)." Makes dispatch/promotion same-cycle ordering definitional, not load-bearing.
- **Key identifiers**: `avail − its_takes`, `head.nsLsElem`, NSQ head priority, `free_credits`
- **Homes**: `must:` `LSQv2_LSQParentCL` (§3.6 rule 0, §3.6 rule 2, §3.6 rule 3, §3.1 #2), `LSQv2_PhysicalStoreQueue` (§3.0 dispatch-edge conjunction), `LSQv2_VectorLSQ` (§1 + §3.1 admission-conjunction restatements) · `should:` `LSQv2_VirtualStoreQueue` (§3.1), Block (§0 NSQ row), `LSQv2_LSQParentCL` (§6 `test_nsq_park_promote.py` starvation case)
- **asserts**: `head.nsLsElem` => `avail`
- **Check hint**: `LSQv2_LSQParentCL_SubBlock_Spec.md` §3.6 rule 0 — token `POST-TAKE` (present at :197)

## RC-A4-03 — DTLB in-flight state keyed by IDENTITY
- **Source**: ADR 0043 §20 G-29
- **Line**: 305
- **Mandate**: "both tables are indexed **`(is_sq, tlb_hint)`** … unique per in-flight request by construction"; `state_next_tag` is **deleted**; "The tag stays on the wire as routing only, exactly as `G-11` ruled."
- **Key identifiers**: `state_in_flight`, `state_pending_pa`, `(is_sq, tlb_hint)`, `state_next_tag` (deleted), `tlb_txn`, `ReqTagW` (unchanged), `LRQSize`, `tlb_hint_id := lrq_idx`
- **Homes**: `must:` EXTERNAL `DTLBProbeCL_SubBlock_Spec.md` (§2 two tables + `state_next_tag` deleted; §3.1/§3.2 save sites; §6 `test_translate_req_tag.py` + a new duplicate-request test), `LSQv2_PhysicalStoreQueue` (§2 `tlb_txn` table, struck `line_idx`/`is_frag1` rows) · `should:` Block (§2.1 `ReqTagW` unchanged — stated as *why*), Block (§7)
- **asserts**: `state_in_flight` => `tlb_hint`; !`state_next_tag`
- **Check hint**: grep `state_next_tag` across `docs/block_spec_cl/DTLBProbeCL_SubBlock_Spec.md` — expect **0**; grep `state_in_flight` — `LSQv2_Block_Spec.md` only (Block §3.x census row)
- **ADR-GAP:** G-29's primary home (`DTLBProbeCL`) has **no alias** in the A4 alias set; the A4 home list cannot express it.

## RC-A4-04 — generation tag advances at the TLBI MARK
- **Source**: ADR 0043 §20 G-30
- **Line**: 307
- **Mandate**: "the TLBI router increments `state_tlb_walk_epoch[tid]` **at the mark, before latching `stale_epoch`**, so the counter counts TLBIs — a real generation — and `tlb_walk_done[tid]` keeps only its *'outstanding set is empty'* meaning; one quantity becomes two."
- **Key identifiers**: `state_tlb_walk_epoch`, `tlb_walk_done`, `stale_epoch`, `mark`, `xlate_epoch` (kept, retargeted to the mark path)
- **Homes**: `must:` EXTERNAL `DTLBProbeCL_SubBlock_Spec.md` (§2/§3.4 producer split; §6 `test_walk_drain_event.py` re-scoped to the MARK), `LSQv2_LSQParentCL` (§3.4 W16 bump-then-latch), `LSQv2_LoadQueueReplay` (LRQ §2/§3.6/§3.10 `stale_epoch` latch order), `LSQv2_LoadUnit` (§3.1/§3.10), `LSQv2_StoreUnit` (§3.2 s1 compare against the CURRENT level) · `should:` `LSQv2_PhysicalStoreQueue` (§2 `xlate_epoch`), Block (§6.7, §7)
- **asserts**: `state_tlb_walk_epoch` => `mark`
- **Check hint**: `LSQv2_StoreUnit_SubBlock_Spec.md` §3.2 — token `epoch-checked` + `current level`; `LSQv2_PhysicalStoreQueue` §2 row `xlate_epoch` (:121)
- **__Amends:__** ADR §14 G-7 (as stated in the ruling)

## RC-A4-05 — Nacked slot keeps pre-translation fields; `line_idx` deleted
- **Source**: ADR 0043 §20 G-31
- **Line**: 310
- **Mandate**: (i) "the list splits by **when the value becomes known**. `vaddr`/`bank_map`/`size`/`cbo_class` are computed at s0 and **are written**; only `line_paddr`/`memory_type` … **are skipped**." (ii) "the slot gains **`nack:1`** — the third arm beside the payload's existing `has_exception:1`". (iii) "**`line_idx` is deleted**".
- **Key identifiers**: `nack:1`, `has_exception:1`, `line_idx` (deleted), `vaddr`, `bank_map`, `size`, `cbo_class`, `line_paddr`, `memory_type`, `is_frag1` (presented as 0), `alloc_untranslated`
- **Homes**: `must:` `LSQv2_PhysicalStoreQueue` (§1.1 slot tuple; §2 `line_idx` row deleted, `addrValid`/`no_valid_translation` rows re-pointed; §3.1 three-arm effect set; §3.9), `LSQv2_StoreUnit` (§1.2, §3.2 #3) · `should:` `LSQv2_LSQParentCL` (W4), Block (§3.1 census row, §2.1, §7 `test_stale_nack.py` re-scoped), `LSQv2_LoadUnit` (§0 store-side `is_frag1` note)
- **asserts**: `write_addr` => `nack`; !`line_idx`
- **Check hint**: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §2 — row `~~\`line_idx\`~~` struck (present at :122); grep live `line_idx` outside struck spans = 0
- **__Supersedes:__** ADR §20 M5 / G-9 "marked superseded in part by this bullet"

## RC-A4-06 — faulting vector store clips at producer AND at retry
- **Source**: ADR 0043 §20 G-32
- **Line**: 312
- **Mandate**: "The **StoreUnit** for an in-order fault at `write_addr`: it latches the faulting element, masks the faulting cflow's `bank_map`/`byte_present` to elements `< elem`, and sends every later cflow of that uop `has_exception=True`"; plus "The **PSQ §3.9 handler** when a fault arrives on a **retry after a Nack**". Ordering premise: "a Nacked or stale cflow makes `cflow-resident` false **for the whole uop**".
- **Key identifiers**: `elem`, `bank_map`, `byte_present`, `has_exception`, `cflow-resident`, `set_can_wb`, `FaultInfo`, `tlb_hint`, `vstart`
- **Homes**: `must:` `LSQv2_StoreUnit` (§2 fault latch, §3.1 #1c, §3.2 #4, §3.6), `LSQv2_PhysicalStoreQueue` (§3.9 fault arm, §3.5), `LSQv2_VirtualStoreQueue` (§3.2 R2/R3) · `should:` Block (§7 `test_first_fault.py` straddling-cflow case), `LSQv2_LoadUnit` (§3.1a #3, §3.5)
- **asserts**: `cflow-resident` => `settled`; `bank_map` => `element`
- **Check hint**: `LSQv2_StoreUnit_SubBlock_Spec.md` §3.2 — token `FaultInfo` + `bank_map` mask; `LSQv2_PhysicalStoreQueue` §3.9

## RC-A4-07 — load side gets its own age-key width `LQIdW`
- **Source**: ADR 0043 §20 G-33
- **Line**: 314
- **Mandate**: "**`LQIdW = IdxW(VLQSize) + 2`** is the load age key and **`LQIdxW`** the slot index, mirroring the store half." Also: "`StoreSetCL` is corrected in the same pass: it **stored** keys at `VsIdxW` and **compared** at `VSQIdW`".
- **Key identifiers**: `LQIdW`, `LQIdxW`, `VLQSize`, `VsIdxW`, `VSQIdW`, `is_before`, `flushAfter`, `lq_idx`
- **Homes**: `must:` Block (§2 new `LQIdW` row + `LQIdxW` re-described; §0 space clause), `LSQv2_LoadQueueRAR` (§2/§3.3/§3.5), `LSQv2_VirtualLoadQueue` (§2/§4 wrap wording corrected), `LSQv2_LoadQueueReplay` (§3.2), `LSQv2_MergeBuffer` (§3), `LSQv2_StoreSetCL` (§2 storage width) · `should:` Block (§7 live-pair counterexample test)
- **asserts**: `LQIdW` => `VLQSize`; `lq_idx` => `LQIdW`
- **Check hint**: `LSQv2_Block_Spec.md` §2 width table — token `LQIdW` (present; also RAR/Parent/Replay/StoreSetCL/VLQ)

## RC-A4-08 — `kill_real_complete` gets its identity pair
- **Source**: ADR 0043 §20 G-34
- **Line**: 316
- **Mandate**: "`generation_alloc`'s payload gains **`{cluster_id, iq_local_id}`** per cflow and the entry stores them"; rate: "one `fu_real_complete` per killed entry at the IQ completion-port width per cycle, the remainder **queued, never dropped**".
- **Key identifiers**: `generation_alloc`, `cluster_id`, `iq_local_id`, `kill_real_complete`, `fu_real_complete`, `early_fired`, `LRQSize`
- **Homes**: `must:` `LSQv2_LoadQueueReplay` (LRQ §1.1 payload, §1.3 kill row + rate, §2 entry field, §6 test), `LSQv2_LoadUnit` (§3.1a #3 producing call), `LSQv2_LSQParentCL` (§1.2b W6a payload enumeration) · `should:` Block (§3.1 `fu_real_complete` rate), Block (§7)
- **asserts**: `generation_alloc` => `iq_local_id`; `kill_real_complete` => `fu_real_complete`
- **Check hint**: `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.1 `generation_alloc` row — token `iq_local_id`; `LSQv2_LSQParentCL` W6a
- **ADR-GAP:** home written as `LRQ`; the alias set has no LRQ file — mapped to `LSQv2_LoadQueueReplay` by inference.

## RC-A4-09 — per-cflow partial writeback; first arrival initialises the rest
- **Source**: ADR 0043 §20 G-35
- **Line**: 318
- **Mandate**: "each cflow writes **its own elements, partially**, into the renamed destination … arrivals may come **out of order**"; "The undisturbed problem is solved **once, at the first arrival** … also **initialises every remaining element from the policy value**"; "The MB keeps only the exec-context mask and the per-element completion bitmap"; "`create_vec_load` is unchanged: still **one per uop**".
- **Key identifiers**: `mb_link`, `bank_map`, `old_vd`, `vma`, `vta`, `vstart`, completion bitmap, `alloc_slot`, `create_vec_load`, `dst_initialised` (VLQ initialised flag)
- **Homes**: `must:` `LSQv2_MergeBuffer` (§1.2/§2 storage drop, §3 first-arrival initialisation), `LSQv2_LoadUnit` (§3.1a #4, §3.5 direct write), `LSQv2_VirtualLoadQueue` (§2 initialised flag) · `should:` Block (§3.5(a) `old_vd` consumed at first arrival), Block (§7 `test_exec_context_merge.py` out-of-order case), `LSQv2_LoadQueueReplay` (§2 `mb_link`)
- **asserts**: `create_vec_load` => `per uop`; `mb_link` => `bank_map`
- **Check hint**: `LSQv2_MergeBuffer_SubBlock_Spec.md` §1.2/§2 — token `gather` struck (present at :12); `LSQv2_VirtualLoadQueue` §2 — token `dst_initialised`

## RC-A4-10 — RAW store check bypasses the CAM write latency
- **Source**: ADR 0043 §20 G-36
- **Line**: 320
- **Mandate**: "`store_addr_writeback`'s P0 match becomes **CAM match OR same-pass incoming registrations** — a bypass around the write latency, comparing the store's address against the pending `register` payload, which is already in the same pass."
- **Key identifiers**: `store_addr_writeback`, `num_w_delay = 2`, P0 match, `register`, `staNukeQueryReq` (XS claim retracted), `byte_present`, `nuke_pipe.p0`
- **Homes**: `must:` `LSQv2_LoadQueueRAW` (§3 P0, §1.2 register payload, §4 latency row + bypass, §3.3 XS claim retracted, §6 same-cycle test) · `should:` `LSQv2_StoreUnit` (§5 no-broadcast rule re-pointed), Block (§7)
- **asserts**: `store_addr_writeback` => `same-pass`; !`no behavioral gap`
- **Check hint**: `LSQv2_LoadQueueRAW_SubBlock_Spec.md` §3 P0 row — token `same-pass` (or `num_w_delay`); §3.3 — the XS `staNukeQueryReq` sentence must carry a retraction

## RC-A4-11 — RAR separates allocation width from query width
- **Source**: ADR 0043 §20 G-37
- **Line**: 322
- **Mandate**: "**Allocation stays ≤ `LoadPorts`/cycle, parallel**; the **query is ≤ 1/cycle behind a staging array** — excess queries enter a free `rar_p0` slot and are scanned on later cycles, **never dropped**, and `resp[slot]` is registered when *that* query is scanned".
- **Key identifiers**: `alloc_and_query`, `rar_p0`, `resp[slot]`, `rar_full`, `LoadPorts`, `nuke_pipe.p0[]`, `P0Slots`, `forward_resp[slot]`
- **Homes**: `must:` `LSQv2_LoadQueueRAR` (§2 staging array, §3 one-per-cycle scan, §3.5 `rar_full` sizing, §4 response timing, §110 contradiction replaced, §6 staged-query test) · `should:` `LSQv2_LQSupport` (§5 **unchanged** — one query/cycle), Block (§7)
- **asserts**: `alloc_and_query` => `staged`; `rar_p0` => `LoadPorts`
- **Check hint**: `LSQv2_LoadQueueRAR_SubBlock_Spec.md` §2/§3 — token `rar_p0` (present; also Block)

## RC-A4-12 — squash boundary is a ROB slot; the ROB names the range
- **Source**: ADR 0043 §20 G-38
- **Line**: 325
- **Mandate**: "The boundary is **instruction-granular**. The **ROB entry stores the dispatch-time frontiers `vsq_snap`/`lq_snap`** — two fields, not an array — and the squash emits them, so the VSQ/VLQ take a **range** argument … **No CAM over `rob_idx`, no pair→key expansion, no parent resolution, no `uop_idx` anywhere.**" `ic_include_squash_inst` selects `≥` vs `>`.
- **Key identifiers**: `vsq_snap`, `lq_snap`, `boundary_rob_idx`, `include_inst`, `ic_include_squash_inst`, `redirect_clean`, `cancel_after`, `boundary_vsq_id` (struck), `boundary_pos` (retired), `uop_idx` (not a squash key)
- **Homes**: `must:` Block (§2 ROB's two fields, §3.2/§6.6 fan-out contract), EXTERNAL `Commit_Block_Spec.md` (§2/§3 emitted range), `LSQv2_LSQParentCL` (§3.2 orders 1–3, 7b/8/8b range args), `LSQv2_VirtualLoadQueue` (§1.1/§3.4 delegation retired), `LSQv2_VirtualStoreQueue` (§3.3), `LSQv2_LoadQueueReplay` (§3.5), `LSQv2_LoadQueueRAW` (§1.4/I13-14), `LSQv2_VectorLSQ` (§6 range match), `LSQv2_MergeBuffer` (§0/§3.3 range membership, §6), `LSQv2_PhysicalStoreQueue` (§1.1/§3.7 `redirect_clean` carries `vsq_snap`, §6) · `should:` Block (§7 `test_squash_fanout.py`)
- **asserts**: `boundary_pos` => `range`; `cancel_after` => `rob_idx`; !`boundary_vsq_id`
- **Check hint**: `LSQv2_VectorLSQ_SubBlock_Spec.md` § — struck `(\`rob_idx\`, \`uop_idx\`)` (present at :132); `LSQv2_MergeBuffer` §3.3 `instruction-granular membership` (present at :99)
- **__Supersedes:__** VLQ §3.4 delegation · Block §6.6 single `boundary_pos` field · RAW "from the named load inclusive" → "from the named load's **instruction** inclusive" · G-4's "surviving siblings" **withdrawn for the squash key only** (stands for the LRQ kill filter's per-cflow identity)
- **Suspect Homes:** the ruling both introduces `vsq_snap` (PSQ §3.7 home) and asserts `!boundary_vsq_id` — a Gate-4 token-divergence risk if a child still spells the field `boundary_vsq_id`.

## RC-A4-13 — ADR 0033's returning dispatch interface is integrated (G-5's producer)
- **Source**: ADR 0043 §20 G-39
- **Line**: 327
- **Mandate**: "that returning interface is **integrated**; Dispatch computes `(cluster_id, iq_local_id)` and puts the pair on the insert ports; the LSQ stores it on the uop record so W1's echo has a source; and **§20 G-5's `Homes:` gain ADR 0033**."
- **Key identifiers**: `iq_dispatch_echo`, `cluster_id`, `iq_local_id`, `insert_load`, `insert_store`, `VecLSQUop`, `dispatch_slot`, `VecUopEntries` (deleted)
- **Homes**: `must:` EXTERNAL `IQ_Block_Spec.md` (§4.6 returning interface) and `Dispatch_Block_Spec.md` (§2/§3 producer), Block (§3.5(d), §3.1 `iq_dispatch_echo`, §3 W1 payload), `LSQv2_LSQParentCL` (§1.2b W1), `LSQv2_VectorLSQ` (§1.1/§3.1) · `should:` Block (§7 end-to-end test dispatch → insert → echo)
- **asserts**: `iq_dispatch_echo` => `insert_load`; `iq_local_id` => `Dispatch`
- **Check hint**: `LSQv2_VectorLSQ_SubBlock_Spec.md` §3.1 / §1.1 — token `iq_local_id` (present at :101 tail); Block §3 W1 payload row

## RC-A4-14 — the redirect source is not an LSQ concern; no field on the frozen port
- **Source**: ADR 0043 §20 G-40
- **Line**: 329
- **Mandate**: "no source field on the frozen port; the test obligation is `test_vstart_resume.py` (`g-V6`) plus `test_first_fault.py`, which already own it; the flag is **registered in §8** and the citation corrected." (Citation corrected: semantics live at ADR §8 and Block §0, not "ADR §15/§16".)
- **Key identifiers**: `ic_squash`, `ic_squash_rob_idx`, `vstart` (three-case), `mispredict`, `trap`, `test_vstart_resume.py`, `test_first_fault.py`
- **Homes**: `must:` `LSQv2_TestbenchInjection` (§0/§3 citation corrected, §4, §8 **flag registered**) · `should:` Block (§0 three-case, cited from the TB; §3.1 `ic_squash` unchanged — stated as why; §7)
- **asserts**: `vstart` => `three-case`; `ic_squash` => `source` (negative — the source field must NOT exist)
- **Check hint**: `LSQv2_TestbenchInjection_Spec.md` §8 — token `[G-40` registered (present at :186); §0/§3 struck ADR §15/§16 citation (present at :106)

## RC-A4-15 — the D-Cache round trip carries the per-cflow id `cflow_hint := lrq_idx`
- **Source**: ADR 0043 §20 G-41
- **Line**: 331
- **Mandate**: "`LoadToDCacheReq` and `LoadDCacheResp` gain **`cflow_hint := lrq_idx`** …; s3's tag match becomes the **`cflow_hint`** match against `pass.lrq_entry_id`; and **G-16's hold extends verbatim to this echo**". "No bank mask is needed once attribution is per-cflow."
- **Key identifiers**: `cflow_hint`, `lrq_idx`, `lrq_entry_id`, `LoadToDCacheReq`, `LoadDCacheResp`, `bank_map`, `idx`/`is_frag1` (routing only), `memory_type`
- **Homes**: `must:` Block (§2.1 `dcache_load_resp`/`dcache_load_pa_req` rows), `LSQv2_LoadUnit` (§1.1/§1.2 request row; s3 tag-match row and :224 latency row become `cflow_hint` matches), `LSQv2_LoadQueueReplay` (§1.1/§3.5 G-16 hold's D-Cache half), `LSQv2_TestbenchInjection` (§4 responder echoes `cflow_hint`) · `should:` Block (§7 `test_bank_split_attribution.py`)
- **asserts**: `cflow_hint` => `lrq_idx`; `LoadDCacheResp` => `cflow_hint`
- **Check hint**: `LSQv2_Block_Spec.md` §3.1 port census — `LoadDCacheResp(idx, is_frag1, data, fault, cflow_hint)` (present at :295)

## RC-A4-16 — squash becomes mark-and-drain
- **Source**: ADR 0043 §20 G-42
- **Line**: 333
- **Mandate**: (i) "**the mark pass is one cycle**" — parallel write to every child; (ii) "**logical death is instantaneous, physical release is not**" — frontier walks skip marked positions, enqueue pointers do not roll back, forward-only allocation; (iii) "**no done-counter, no dispatch gate**"; (iv) "**conservation: credits return with the async free, never with the mark**". Dividing principle: "non-conserved side effects fire AT THE MARK; conserved resources drain together."
- **Key identifiers**: `mark`, `boundary_rob_idx`, `free_credits`, `done_counter` (forbidden), `redirect_clean`, `cancel_after`, five-frontier skip, StoreSet LFST/storeList clear, G-16 identity hold
- **Homes**: `must:` `LSQv2_LSQParentCL` (§3.2 orders become parallel mark deliveries; sequence/`SQ_R`/recovery-squash-phase struck; §3.4 frontier publication), every child's squash/cancel port row — `LSQv2_VirtualStoreQueue` (§3.3), `LSQv2_VirtualLoadQueue` (§3.4), `LSQv2_PhysicalStoreQueue` (§3.7 free-without-drain arm, §3.0 credit mutator 4 fires at the async free, §3.8 walk), `LSQv2_LoadQueueReplay` (§3.5 free = marked ∧ no-G-16-hold), `LSQv2_LoadQueueRAW`/`LSQv2_LoadQueueRAR` (§3 free laws), `LSQv2_MergeBuffer` (§3.3), `LSQv2_StoreSetCL` (§3.4 mark-time clear), `LSQv2_LoadUnit`/`LSQv2_StoreUnit` (kill filters: marked ⇒ pass dies), EXTERNAL `Commit_Block_Spec.md` (§3.7/§2 emission is marks) · `should:` Block (§6.6 fan-out contract, §7 + each child §6 `test_mark_drain.py`)
- **asserts**: `mark` => `boundary_rob_idx`; `free_credits` => `free`; !`done_counter`
- **Check hint**: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.7 — token `free-without-drain`; `LSQv2_LSQParentCL` §3.2 orders 1–8b — the `SQ_R` sequence text must be struck
- **__Supersedes:__** the eager ordered W13 fan-out as landed (incl. its `SQ_R ≤ 4` walk and the recovery FSM's multi-step squash phase)

## RC-A4-17 — g-V10 re-write mismatch: LIVE structural, value-equality at TEST layer
- **Source**: ADR 0043 §20 G-43
- **Line**: 335
- **Mandate**: (i) LIVE/MB: "a re-write never un-sets `elem_valid` bits (monotone), and the beat's keys map inside the uop's element range — structural RAISEs"; (ii) TEST-layer/TB: "a **cacheable** re-write must be value-equal … else RAISE"; (iii) "**NC: last-write-wins by rule**". Rationale: "**G-35 struck the comparison operand** (`data_bytes`)".
- **Key identifiers**: `elem_valid` (monotone), `value-equality`, `data_bytes` (struck operand), `memory_type`, `C_TM`, `isCacheable`
- **Homes**: `must:` `LSQv2_MergeBuffer` (§3.1 #3 split + "live signal" residue struck; §8 item 11 closed), `LSQv2_LoadUnit` (§3.1a #4 write path) · `should:` Block (§7), `LSQv2_TestbenchInjection` (§6 value-equality / NC last-write-wins / duplicate-beat RAISE tests)
- **asserts**: `elem_valid` => `monotone`; `value-equality` => `test`
- **Check hint**: `LSQv2_MergeBuffer_SubBlock_Spec.md` §3.1 #3 — token `monotone`; §8 item 11 closed

## RC-A4-18 — NC/MMIO loads issue non-speculatively at the ROB head, one shot
- **Source**: ADR 0043 §20 G-44
- **Line**: 336
- **Mandate**: "an NC load pass **holds until it is the ROB head** … issues **exactly one** access, completes, retires"; mechanism is "a **head-authorization** input on the NC pass (issued from Commit's head publication), gating only `¬isCacheable` passes". "**I11** is amended — its normal-pipeline/no-head-ordering clause is struck".
- **Key identifiers**: `head-authorization`, `isCacheable`/`¬isCacheable`, `ROB head`, `canWB`, `squash ∩ canWB = ∅`, `barrier_processed`, `test_nc_head_only.py`
- **Homes**: `must:` Block (§0/I11 amended invariant, §5 probe-skip unchanged), `LSQv2_LoadUnit` (§3.1 #3 NC pass holds + head-auth term), EXTERNAL `Commit_Block_Spec.md` (§1/§2 head publication), `LSQv2_TestbenchInjection` (§3 constructible NC-at-head), `LSQv2_MergeBuffer` (§3.1 #3(iii)/§6/§8 #11 `¬isCacheable` last-write-wins arm), `LSQv2_LSQParentCL` (§5 struck "no MMIO ROB-head ordering" half of I11) · `should:` Block (§7 `test_nc_head_only.py`)
- **asserts**: `head-authorization` => `isCacheable`; `NC` => `ROB head`
- **Check hint**: `LSQv2_Block_Spec.md` §0 I11 — the struck clause (present at :23, marked "[MODIFIED by ADR §20 G-44]"); `LSQv2_LoadUnit` §3.1 #3 — token `head-authorization`
- **__Reverses:__** I11's "no MMIO ROB-head ordering"; the probe-skip (§5) and C-8 NC-atomic-fault rule are untouched. Store-side NC drain symmetry recorded **VERIFIED CLOSED, no new obligation**.

## RC-A4-19 — vector early + compensation re-base to the UOP
- **Source**: ADR 0043 §20 G-45
- **Line**: 338
- **Mandate**: (i) "**the early is per-uop**: at most ONE `fu_early_complete` per uop … carried by a new **`uop_early_fired` bit in `state_coalesce`**"; (ii) "**the compensation is per-uop**: settled by exactly one real — the MergeBuffer's normal per-uop fire … or … **one uop-level kill real** … gated by the same `uop_early_fired` bit"; (iii) a per-cflow kill with the uop alive settles nothing; (iv) scalar path untouched. Invariant: "*one `fu_real_complete` per vector uop issue*".
- **Key identifiers**: `uop_early_fired`, `state_coalesce`, `fu_early_complete`, `fu_real_complete`, `sb_setReg`, `kill_real_complete`, `wbOutstanding`, `create_vec_load`
- **Homes**: `must:` `LSQv2_LoadUnit` (§2 `state_coalesce` gains the bit + set/clear edges; §3.8 early discipline per-uop for vector, Q36 verbatim for scalar), `LSQv2_LoadQueueReplay` (§3.7 kill half), `LSQv2_MergeBuffer` (§1.2/§3.3 — the MB fire is THE settlement; §8 item 12 closed) · `should:` Block (§3.1 producer note, §7 `test_vector_early_dedupe.py`)
- **asserts**: `uop_early_fired` => `state_coalesce`; `kill_real_complete` => `uop_early_fired`
- **Check hint**: `LSQv2_LoadUnit_SubBlock_Spec.md` §2 `state_coalesce` — token `uop_early_fired` (present); `LSQv2_MergeBuffer` §8 item 12

## RC-A4-20 — `MinimalLsqV2Config` legalised by widening its ORB
- **Source**: ADR 0043 §20 G-46
- **Line**: 340
- **Mandate**: "at `MinimalLsqV2Config` only, `ORBSize` takes the **tier-override formula `PSQSize/2`** — `16/2 = 8` — making `PSQCredits = 16 + 8 = 24 ≥ 22`; `PSQSize` stays **16** …; `StoreInsertPorts` stays **4**." "Parity and the scaled tiers keep `ORBSize = PSQSize/4`".
- **Key identifiers**: `ORBSize`, `PSQSize`, `PSQCredits`, `MinimalLsqV2Config`, `StoreInsertPorts`, `MaxFlowNum`, `orb_free_list`, `NsqSize`
- **Homes**: `must:` Block (§2.2 tier-table minimal column + formula note override; §2.4 scaled `ORBSize` 4→8 and `20 ≥ 16` → `24 ≥ 22`; §2.6 tension paragraph replaced; §7 config-sweep assert includes minimal) · `should:` `LSQv2_PhysicalStoreQueue` (§0 V13/I2 size bullet, §2 `orb_free_list` value row, §7/§8 `g-2` index row), `LSQv2_LSQParentCL` (§3.1 #2/§6 bundle-bound example, `test_insert_routing.py`)
- **asserts**: `ORBSize` => `PSQSize/2`; `MinimalLsqV2Config` => `24`
- **Check hint**: `LSQv2_Block_Spec.md` §2.2/§2.4/§2.6 — tokens `ORBSize` and `24 ≥ 22`

## RC-A4-21 — the gate suite completes: Gate 1, Gate 2, Gate 4 per-home scoping
- **Source**: ADR 0043 §20 G-47
- **Line**: 342
- **Mandate**: (i) Gate 2 `tools/diag/wrow_census.py`: "extract the **backticked identifier set** from the W-row's payload cell and from the callee's port row … **PASS iff the two sets are equal** (symmetric difference empty)"; unresolved callee/port = FAIL, never a silent skip. (ii) Gate 1 `tools/diag/open_flag_census.py`: "infer **semantic status from the surviving text**: the marker counts LIVE unless its own line/span carries `CLOSED`/`RULED`/`TOMBSTONE`/a strike; keyed on the flag-id, not on spelling"; PASS iff zero live markers outside the printed REGISTERED-OPEN list. (iii) Gate 4 gains per-home scoping `A@File => B` (co-occurrence required *in File specifically*).
- **Key identifiers**: `wrow_census.py`, `open_flag_census.py`, `applied_form_census.py`, `REGISTERED-OPEN`, `@File`, `TOMBSTONE`, `flushed_uop_set`, `boundary_vsq_id`, `cflow_hint`
- **Homes**: `must:` EXTERNAL `tools/diag/wrow_census.py`, `tools/diag/open_flag_census.py`, `tools/diag/applied_form_census.py` · `should:` `LSQv2_LSQParentCL` (§1.2b — the index Gate 2 reads, no text change), Block (§7 three gates' acceptance assertions join Gate 4's), EXTERNAL `status.md` (four gates, four artefacts)
- **asserts**: `wrow_census` => `backticked`; `open_flag_census` => `semantic`
- **Check hint**: `LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2b W-row table — the producer→consumer index Gate 2 parses (rows W1–W21)
- **ADR-GAP:** the three gate artefacts are tooling, not `LSQv2_*` specs; the A4 alias vocabulary cannot express them, and none is in the spec set to verify against.

## RC-A4-22 — the VLQ entry (and `lq_idx`) is held until the D-Cache echoes land
- **Source**: ADR 0043 §20 G-48
- **Line**: 344
- **Mandate**: "**the VLQ entry, and with it `lq_idx`, is not freed and therefore not recyclable until every D-Cache response issued under that uop's cflows has landed and been matched-or-dropped**; under G-42 the marked async free waits on the same condition." Three stated properties: normal completion unaffected; the MB §3.1 #1 filter remains as **defense-in-depth**; cost = G-16's accepted cost relocated.
- **Key identifiers**: `lq_idx`, `entry_id`, `VLQSize`, G-16 hold, `LQIdW`, `cflow_hint`, `dst_initialised`, ADR 0042 generation bit (still rejected)
- **Homes**: `must:` `LSQv2_VirtualLoadQueue` (§3.2/§3.4 free rule gains the in-flight-echo hold), `LSQv2_LoadQueueReplay` (§1.1/§3.5 G-16 hold cross-reference), `LSQv2_MergeBuffer` (§3.1 #1 FLAGGED closed; ring-bound paragraph → lifetime invariant; filter demoted), Block (§0 I19 lists `lq_idx` as **lifetime-protected**) · `should:` Block (§7 `test_vlq_hold.py`)
- **asserts**: `lq_idx` => `held`; `entry_id` => `defense-in-depth`
- **Check hint**: `LSQv2_MergeBuffer_SubBlock_Spec.md` §3.1 #1 — the `entry_id` filter + lifetime invariant; `LSQv2_VirtualLoadQueue` §3.2/§3.4 free condition
- **__Supersedes:__** the window-arithmetic proof (`MaxRefLifetime · VLoadPorts < VLQSize`) — now unnecessary; ADR 0042's generation bit stays rejected.

## RC-A4-23 — below-`vstart` preservation unifies under the `old_vd` initialisation
- **Source**: ADR 0043 §20 G-49
- **Line**: 346
- **Mandate**: (i) "**a uop fully below `vstart` generates nothing**"; (ii) "the carrier is the initialization path, and it already operates on the WHOLE register … on the **resume**, `old_vd` … **is the committed pre-trap partial result**, which requires the **faulting instruction's destination to commit at trap entry**"; (iii) "the **all-below edge** … the zero-participation vacuous completion … performs the same whole-register initialization from `old_vd` at the completion edge" — "which is exactly what g-V6's 'no value write' half forbade, so **that half is STRUCK as a pre-renaming truth**".
- **Key identifiers**: `old_vd`, `vstart`, `dst_initialised`, `create_vec_load.data`, `rf_write`, `squashed`, `test_vstart_resume_preserve.py`
- **Homes**: `must:` `LSQv2_MergeBuffer` (§3.2 #1 vacuous completion = all-below resume carrier; §3.5 write-skip restated — no-access stands, no-value-write struck), `LSQv2_LoadUnit` (§3.1a #1/#4 participation-window `< vstart` exclusion + first-arrival whole-register scope), Block (§0 `vstart` three-case, case 2), EXTERNAL `Commit_Block_Spec.md`/Rename trap path, EXTERNAL `ReadOperand_Block_Spec.md` (§1.4 `old_vd` Phase-A read), EXTERNAL `WriteBack_Block_Spec.md` (§1.2, §3.4 below-`vstart` re-issue class) · `should:` Block (§7 `test_vstart_resume_preserve.py`)
- **asserts**: `old_vd` => `committed`; `vstart` => `initialisation`
- **Check hint**: `LSQv2_MergeBuffer_SubBlock_Spec.md` §3.5 (:119–:123) — `~~SKIPS the value write~~` struck, no-access half standing
- **__Deletes:__** g-V6's "no value write" half (the no-access half stands); g-V6's separate skip class dissolves.

---

## Consequences (ADR 0043 :351–:360) — machine-checkable closure claims

| # | Consequence (verbatim core) | Check hint |
|---|---|---|
| C1 (:353) | Analyzer B's **B-1/B-3/B-5/B-6/B-8/B-9/B-11** superseded or re-scoped; **B-13 closes by construction** (per-uop queues, no ranges); **A-2 closes** (one retire space); **F-61/F-62 superseded**; **Q-2(b)'s marker-bundle rule and the born-`vec_inactive` PSQ convention superseded** (masked-off flows never allocate; H1's `vec_inactive` no-op-pop class deleted); **SG-5** closes (executed-gate = R1), **SG-7** closes (no CBO/fence dual-class, §11), **SG-8** closes (credit-metered sizing) | grep `vec_inactive` / `marker-bundle` across `LSQv2_*.md` |
| C2 (:354) | PSQ `write_addr`/forwarding/RAW sections rewritten at cflow granularity; the dual-address store model superseded by **§15 R4's two-ordinary-cflows rule**; **the UnalignQueue is itself deleted** | grep `UnalignQueue` |
| C3 (:355) | Load side restructured: VLQ per-uop, LRQ per-cflow physical (scalar-uniform); **I12's LRQ==VLQ sizing superseded**; **VLD-NSQ withdrawn** (generation-side backpressure replaces it) | `LSQv2_LoadQueueReplay` §0/§2; grep `VLD-NSQ` |
| C4 (:356) | MergeBuffer stays byte-keyed per-uop; the B-4 exec-context fix rides the uop-level execute call | `LSQv2_MergeBuffer` §1/§3 |
| C5 (:357) | `vstart` becomes first-class architectural state on BOTH sides (R2/R3 + load mirror), three-case semantics; interrupts use drain-then-interrupt | Block §0 `vstart` row |
| C6 (:358) | Q-8 ±10% perf window must be re-baselined after implementation | Block §7 perf note |
| C7 (:359) | **Naming sweep at Gate 2: `numLsElem` → `nsLsElem` (worst-case credits) + `psLsElem` (actual allocated)** | grep `numLsElem` — every hit must be struck or provenance-only |
| C8 (:360) | Gate-0 note: this ADR lands **before** the twelve unapplied §8 edits; Gate-2 vector edits must be re-authored against the cflow model | plan-set §0 |

## Rejected alternatives (ADR 0043 :362–:377) — reason + live-hit scan

| Alt (line) | Rejected mechanism | Reason (verbatim core) | Live-hit scan in `LSQv2_*.md` |
|---|---|---|---|
| R1 (:364) | **D-1=A (one ROB entry per uop)** | "closes the deadlock by construction but costs ≤8× ROB entries and diverges from XS's shared-robIdx" | `D-1=A` → **0 hits**; only `D-1=B` (the accepted form) appears |
| R2 (:365) | **Strict global FIFO cflow drain** | "simplest ordering proof, serializes every multi-line scatter" | `global FIFO` → 0; `FIFO` hits are VLQ/VSQ queue-shape words (Block :172/:176/:221), **not** the cflow-drain rule |
| R3 (:366) | **Two-rule forwarding CAM (scalar vs cflow)** | "same information, more rules" | `two-rule` → **0 hits** |
| R4 (:367) | **ORB as credit slack only (no physical entries)** | "reduces to a delayed dispatch stall; the IQ entry is as precious as the PSQ" | `credit slack` → **0 hits** |
| R5 (:368) | **Bounded swap (evict non-visible only)** | "rejected in favor of full swap with the frontier carrying all correctness" | `bounded swap` → **0 hits**; the surviving `swap` hits (Block :560, Parent :37, Replay :127) describe the ACCEPTED full bidirectional swap; Block :560's `~~a new issue may swap~~` is struck |
| R6 (:369) | **Vector misaligned via UnalignQueue / F-61 fragment merge** | "rejected; vector unaligned raises (scope cut)" | `UnalignQueue`: 20 hits, **all** negations/supersession/do-not-re-introduce (Block :57 :107 :699 :738 :760 :763; Parent :250; RAW :198; PSQ :19 :108 :298 :326 :346 :383; StoreUnit :19 :47 :93 :104 :115 :117 :174 :177 :178 :224 :260 :306; TB :20 :23 :135). `F-61`: StoreUnit :117 "(F-61 deleted)". **No affirmative live mechanism** |
| R7 (:370) | **VLD-NSQ** | "withdrawn during the grill; the LRQ's generation-side backpressure replaces it" | `LSQv2_LoadQueueReplay:200` — "**No load-side NSQ, no load-side ORB** … (the VLD-NSQ was withdrawn in the grill)" — negation ✓ |
| R8 (:371) | **Whole-instruction-only load commit** | "rejected; loads mirror R1–R3 (a head entry held open by a parked uop would block all younger commits)" | `whole-instruction` → MB :18 only, in the unrelated sense "the scalar whole-instruction [fault model]" — **not** the rejected commit rule |
| R9 (:372) | **PSQ-slot barrier placeholders (ADR 0041 shape)** | "superseded for pure placeholders by VSQ-only entries (no PSQ credit under the free list)" | VSQ :198/:263 supersession; Parent :18 struck ADR 0041 row; Block :565 "supersedes ADR 0041's PSQ-slot shape" — **no live PSQ-slot rule** |
| R10 (:373) | **PSQ-position ordering frontiers** | "superseded by VSQ-id prefix pointers (a position is not an age under the free-list PSQ)" | Parent :44 "(a VSQ id — I17; **the PSQ-position form is superseded**)" ✓; Block :80/:126 `VSQIdW`/I17 are the surviving rule |
| R11 (:374) | **AMO-only drain gate / speculative-RMW recompute**; **NC/MMIO drain-gating** | "rejected in favor of AMO+LR+SC scope; NC/MMIO drain-gating rejected (fault, per I11)" | `AMO-only`, `speculative-RMW`, `drain gate`/`drain-gating` → **0 hits**; `RMW` hits are the ACCEPTED C-2 `amo_old_value` hook (Block :406 :540 :545, Parent :73) |
| R12 (:375) | **XS blanket NoSpec+BlockBack** | "rejected (G-5): deletes the aq/rl information the frozen ports carry, needs ROB/Dispatch machinery, per-atomic drain+refetch cost, blows the Q-8 window" | VSQ :209 "XS's blanket NoSpec+BlockBack is **REJECTED**" — recorded rejection ✓ |
| R13 (:376) | **Within-bundle admission subtraction (A-6's fix)** | "subsumed by credit-at-edge + NSQ slack" | `within-bundle` → **0 hits**; the surviving rule is G-27's running `avail` (Block :243, Parent :112) |
| R14 (:377) | **IQ re-issue for cflow translate Nacks** | "rejected in favor of entry-driven retry (unifies with TLBI stale; frees the VectorLSQ record)" | StoreUnit :143 "**no IQ re-issue**", :227 "No store replay queue / IQ re-issue for translate Nacks", :238 "zero IQ re-issue", :248 "no IQ re-issue" — all negations ✓ |

### BLOCKER / WARN findings from the live-hit scan

- **BLOCKER: none.** No rejected mechanism is stated affirmatively (unstruck, as live design) in any `LSQv2_*.md`.
- **WARN-1 — `numLsElem` (rejected per-flow allocation + the C7 naming sweep).**
  `LSQv2_Block_Spec.md:19` — `> - **One LSQ entry per flow; \`numLsElem = flowNum\` (R5/V5).** XiangShan's *designed* allocation … Dispatch reserves \`[start, start+numLsElem)\` atomically; redirect cancels whole ranges.` The bullet is annotated `[SUPERSEDED by ADR 0043 §2/§6a: …]` at the end of the same line, but the `numLsElem = flowNum` token itself is **unstruck** inside the superseded sentence (`LSQv2_Block_Spec.md:11` is properly struck). Per C7 (`numLsElem → nsLsElem`), this is a naming-sweep miss and a Gate-1 semantic-status trap.
- **WARN-2 — `vec_inactive` (C1: born-`vec_inactive` convention superseded, H1's no-op-pop class deleted).**
  `LSQv2_VectorLSQ_SubBlock_Spec.md:102` — "**Masked-off/skipped flows allocate nothing** (supersedes the prior born-`vec_inactive` rule)" — supersession note with an **unstruck** `vec_inactive` token. (`LSQv2_PhysicalStoreQueue:214` is properly struck: `~~**vec_inactive**~~`.) Not a live mechanism; flagged as a strike-sweep miss.
- **Note:** `LSQv2_Block_Spec.md:37` uses `numLsElem` as etymology ("XS's `numLsElem` repurposed") — provenance, acceptable; recorded so the sweep does not "fix" it.

---

## ADR-GAP / suspect-Homes register (this unit's line range only)

1. **ADR-GAP (G-29 / RC-A4-03):** primary home `DTLBProbeCL §2/§3.1/§3.2/§6` — no alias in the A4 alias vocabulary (file exists as `DTLBProbeCL_SubBlock_Spec.md`).
2. **ADR-GAP (G-30 / RC-A4-04):** same for `DTLBProbeCL §2/§3.4/§6`; `Block §6.7` cited without a stated row.
3. **ADR-GAP (G-34 / RC-A4-08):** homes written as `LRQ §…`; the alias set has no LRQ file — mapped to `LSQv2_LoadQueueReplay` by inference. If LRQ is a distinct structure/file, every RC-A4-08/16/22 home is suspect.
4. **ADR-GAP (G-38 / RC-A4-12):** `ROB`/`Commit §2/§3` home has no alias (`Commit_Block_Spec.md` external); the ROB's two new fields `vsq_snap`/`lq_snap` are owned "Block §2 (if owned here)" — the ADR itself flags the ownership as conditional.
5. **ADR-GAP (G-39 / RC-A4-13):** homes `IQ §4.6` and `Dispatch §2/§3` — no aliases (`IQ_Block_Spec.md`, `Dispatch_Block_Spec.md` external).
6. **ADR-GAP (G-49 / RC-A4-23):** homes `ReadOperand §1.4`, `WriteBack §1.2`/`§3.4`, `Commit/Rename`'s trap path — no aliases; the "faulting instruction's destination commits at trap entry" requirement therefore has **no LSQv2 home** and cannot be Gate-3/Gate-4 checked inside the LSQv2 set.
7. **ADR-GAP (G-47 / RC-A4-21):** all three gate homes are tooling (`tools/diag/*.py`) + `status.md`; the catalog cannot verify them from the spec set.
8. **Suspect Homes (G-38 / RC-A4-12):** the ruling introduces `vsq_snap` (home PSQ §3.7) while asserting `!boundary_vsq_id`; a child still spelling the field `boundary_vsq_id` passes a token-present Gate-4 but fails the semantic one — use the per-home form `vsq_snap@LSQv2_PhysicalStoreQueue`.
9. **Silence (G-42 / RC-A4-16):** the ruling prices "no G-31 nack-pressure invented for that window" but names no home for the conservation invariant beyond `PSQ §3.0` credit mutator 4; no assert covers "a credit exists iff a slot is free" as a standalone predicate.
10. **Silence (G-27 / RC-A4-01):** the ruling cites `ADR §11`'s per-uop non-negativity proof as never having addressed a bundle sum, but does not restate or amend ADR §11's proof text (only "ADR §11 and §302 (restated)" as a home).
