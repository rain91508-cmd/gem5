# A7a — the W-row seam matrix (producer → consumer), set-wide

**Scope reviewed.** All 28 W-numbered rows of the parent's §1.2b wiring table
(`docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:54–81`, index at `:50`) against the §1
interface tables of all 14 child specs, plus the two non-W route rows the ADR §16/§20 rulings created
(`§3.2` orders `8b`/`7c`) and the parent's §1.3 CallerIfcCL outputs.

**Method.** Extracted every W-row (id, direction, callee, payload expression, bound) from the parent by
`awk`-splitting the table rows (rows are single lines up to 3.9 KB); extracted every child §1 port/call
row mechanically; joined on port name; then swept the whole set for (a) W-ids cited but absent from the
parent table, (b) parent-facing child ports with no W-row or single-wire statement, (c) payload key
spelling (`vsq_id` vs `sq_idx` vs `sq_phys_idx` vs `rob_idx`), (d) frontier-count and retired-name
survivors. All line numbers are from `grep -n` / direct line reads at git `HEAD`.

---

## 1. The full matrix

`parent payload` is the parent row's own payload expression (abbreviated to field names). `callee port`
is the name the callee's §1 declares. `key` is the age/identity key each side uses.

| W# | parent file:line | parent payload (fields) | callee port (file:line) | callee payload (fields) | key | bound (parent ↔ callee) | verdict |
|---|---|---|---|---|---|---|---|
| W1 | 54 | `enq_alloc(uop)`; `reserve_credits (tid,[(vsq_id,nsLsElem)]≤StoreInsertPorts)`; `check_inst(tid,pc)`; `alloc_store(tid,pc,sq_idx,rob_idx,is_vector_uop?)` | VLQ `enq_alloc`:33 · VSQ `enq_alloc`:36 · PSQ `reserve_credits`:39 · VectorLSQ `accept_vec_uop`:46 · StoreSetCL `check_inst`:45, `alloc_store`:46 | `(tid,reqs:[(rob_idx,isvec)]≤LoadInsertPorts)` · `(tid,reqs:[(rob_idx,uop_idx,nsLsElem,barrier,is_placeholder_anchor)]≤StoreInsertPorts)` · `(tid,[(vsq_id,nsLsElem)]≤StoreInsertPorts)` · `VecLSQUop+(tid,rob_idx,uopIdx,pc,is_load)` · `alloc_store (tid,pc,vsq_id,rob_idx,is_vector_uop?)` | `vsq_id` ✔ / `rob_idx` ✔ | 1 call ↔ 1 call ✔ | **CLEAN** (route cell omits PSQ — S3, R-9) |
| W2 | 55 | `execute_load`; `execute_vec_load(tid,rob_idx,uop_idx,base_vaddr,stride,idx_operand,vma_mask,old_vd,mb_index,lq_idx,vecMode,eew,nf,vl,vstart,nsLsElem)`; `execute_store_addr`; `execute_vec_store(...same shape)`; `execute_store_data` | LoadUnit `execute_load`:58/`execute_vec_load`:59 · VectorLSQ `execute_vec_load`:47/`execute_vec_store`:48 · StoreUnit `execute_store_addr`:53/`execute_vec_store`:54/`execute_store_data`:55 | identical field sets incl. `uop_idx`, `mb_index`, `lq_idx` and the M4 shape group | `rob_idx`+`uop_idx` ✔ | 1 call ↔ 1 call ✔ | **CLEAN** |
| W2a | 56 | `vec_exec_context(tid,mb_index,vma_mask[VLEN],old_vd[VLEN])` | MergeBuffer `vec_exec_context`:47 | `(tid,mb_index,vma_mask[VLEN],old_vd[VLEN])` | `mb_index` ✔ | (parent states none) ↔ `1 call` | **CLEAN** |
| W3 | 57 | RAR `alloc_and_query`; RAW `register`; PSQ `forward_query` | RAR `alloc_and_query`:41 · RAW `register`:43 · PSQ `forward_query`:42 | `(tid,reqs:[(slot,lq_idx,lrq_idx,rob_idx,paddr,is_nc_or_device,data_valid)]≤LoadPorts)` · `(tid,reqs:[(slot,lq_idx,lrq_idx,sq_snap,rob_idx,vsq_ref,sre_id,pc,paddr,byte_present)]≤LoadPorts)` · `(tid,reqs:[(slot,line_paddr,byte_set[64],sq_snap,pair_vsq_ref?)]≤LoadPorts)` | `lq_idx` ✔ (`sq_snap` is a VSQ id ✔) | (parent states none) ↔ 1 call / 1 call / 1 call | **CLEAN** |
| W4 | 58 | RAW `store_addr_writeback`; PSQ `write_addr (tid,vsq_id,nsLsElem,slot:[(vaddr,line_paddr,bank_map,size,memory_type,xlate_epoch,has_exception,cbo_class,is_sc)])`; StoreSetCL `mark_store_addr_ready(vsq_id)` | RAW `store_addr_writeback`:44 · PSQ `write_addr`:40 · StoreSetCL `mark_store_addr_ready`:48 | RAW `(tid,stores:[(rob_idx,vsq_id,paddr,byte_present,whole_line)]≤MaxFlowNum+storeAddrPorts)` · PSQ `(tid,vsq_id,nsLsElem,slot:(vaddr,line_paddr,bank_map,size,memory_type,xlate_epoch,has_exception,cbo_class,is_sc))` · `(vsq_id)` | `vsq_id` ✔ | `≤ storeAddrPorts + VStoreAddrPorts` ↔ same ✔ | **CLEAN** |
| **W4a** | 79 | `translate_req` re-issue `(tag=is_sq=1+is_frag1=0, vaddr, tid, cmd∈{st,atom_w}, epoch-checked)` | PSQ §1.3 re-issue output (`:61`) — no §1.1 port row (declared in §1.3 prose) | same tuple | `tag`+`epoch` ✔ | (`DTLBPorts=7` budget: parent §1.3:85; no calls/cycle) ↔ n/a | **CLEAN** |
| **W4b** | 80 | `store_addr_writeback(vsq_id, paddr(line), byte_present, whole_line)` | RAW `store_addr_writeback`:44 (sites 2/3) | `(tid,stores:[(rob_idx,vsq_id,paddr(line),byte_present,whole_line)]…)` | `vsq_id` ✔ | none stated ↔ 1 call (shared with W4) | **MISMATCH** — parent omits the stored `rob_idx` element and states no bound (S3, R-10) |
| W5 | 59 | VLQ `mark_committed(lq_idx)` scalar / vector per-uop mark | VLQ `mark_committed`:34 · MergeBuffer VLQ-mark:57 · LoadUnit:77 | `(tid,marks:[(lq_idx,rob_idx)]≤LoadPorts+VLoadPorts)` | `lq_idx` ✔ | none stated ↔ 1 call | **MISMATCH** — parent payload is scalar-only and omits `rob_idx`/`tid`/list shape (S2, R-2) |
| W6a | 60 | `generation_alloc`; returns `[(lq_idx,lrq_idx)]`; bound `k ≤ MaxFlowNum`, `free_count ≥ k` | LRQ `generation_alloc`:40; LoadUnit `:71` also lists `generation_hold`/`write_resolved_addr` under "parent W6a" | `(tid,cflows:[(cflow,uop,cause,block_ref,resolved_addr,mb_link?)]≤MaxFlowNum)` | `lq_idx`/`lrq_idx` ✔ | `k ≤ MaxFlowNum` ↔ `≤ MaxFlowNum` ✔ | **CLEAN** (but see R-4: two ports are attributed here that the row does not carry) |
| W6b | 61 | LRQ `enqueue(cflow,cause,…)` — fate edge | LRQ `enqueue`:39 | `(tid,reqs:[(lrq_idx,cflow,cause,block_ref,tlb_hint_id?)]≤LoadPorts)` | `lrq_idx` ✔ | none stated ↔ 1 call | **CLEAN** |
| W7 | 62 | `violation_signal(kind='raw_nuke',…)`; StoreSet trains `violation(store_vsq_id, load_pc)` | RAW `nuke_out`:56 · StoreSetCL `violation`:47 | `(valid,load_rob_idx,load_sre_id,load_pc,store_vsq_id)` · `violation(store_pc, load_pc)` "transport is the store's `vsq_id`" | `vsq_id` ✔ (alias stated) | none ↔ `≤1/cycle` | **CLEAN** (arg-name alias declared; §1.1 vs §3.2 #0 spelling — S3, R-11) |
| W8 | 63 | `violation_signal(kind='rar_flush_after', payload=violating older load)` | RAR `resp[slot].violation`:48 → LoadUnit `violation_req`:78 | `(kind='rar_flush_after', payload=rob_idx+sre_id, target=own pc)` | `rob_idx`+`sre_id` ✔ | none ↔ sticky until ack | **CLEAN** |
| W9 | 64 | arbiter: one payload register + RAW/RAR class-pending bits | (parent-internal §3.5 table, `:163–169`) | — | — | n/a | **CLEAN** |
| W10 | 65 | `dcache_store_pa_req` in VSQ program order, K=`DcacheWritePorts` | PSQ §1.3 `:61` (bridge) | `StoreToDCacheReq(phys_addr,size,data,bank_map,cbo_type,idx,is_frag1,memory_type)` | `idx` ✔ | up to K in flight ↔ §3.5 K ✔ | **CLEAN** |
| W11 | 66 | `LoadDCacheResp`/`StoreDCacheResp` by `idx`/`is_frag1`; vector beats scatter to MergeBuffer | no child port row (Block §3.1 external inputs, `Block:283`); MergeBuffer's beat:48 names Vector-LDU s3 | `LoadDCacheResp(idx,is_frag1,data,fault)` / `StoreDCacheResp(...)` | `idx`+`is_frag1` ✔ | n/a | **PARTIAL** — no callee port declared for the responses; the vector-beat leg is 2-hop but stated as 1 (S3, R-12) |
| W12 | 67 | `commit_loads`→VLQ `pop_by_retire_pos`; `commit_stores`→VSQ walk→PSQ `set_can_wb` | VLQ `pop_by_retire_pos`:37 · VSQ `retire_walk`:37 · PSQ `set_can_wb`:43 | `(tid,retire_pos)` · `(tid,youngest_seqnum,retire_pos)` · `(tid,vsq_id)` | `rob_idx` ✔ / `vsq_id` ✔ | none ↔ 1 call / ≤1/cycle | **CLEAN** |
| W13 | 68 | §3.2 ordered table (13 rows) | VLQ `cancel_after`:36 · VSQ `cancel_after`:38 · PSQ `redirect_clean`:44 · RAR/RAW `squash_cancel`:44/46 · LRQ `squash_cancel`:43 · StoreSetCL `squash`:49 · VectorLSQ/MergeBuffer `squash`:49/50 + parent-owned 3b/3c/7b/7c | per-child `flushed_rob_idx_set` / boundary | `rob_idx`/`vsq_id` ✔ | 1 call each ✔ | **CLEAN** |
| W14 | 69 | `mdp_wakeup(tid, vsq_ids ≤ DependentBroadcastWidth)` | LRQ `mdp_wakeup`:46 | `(tid, vsq_ids ≤ DependentBroadcastWidth)` | `vsq_ids` ✔ (all three files) | `DependentBroadcastWidth` ✔ | **CLEAN** |
| W15 | 70 | per-uop `create_vec_load` + scoreboard set + `fu_real_complete` | MergeBuffer §1.2 `:56`; LoadUnit §1.2 `:82` | `(seqnum,tid,dest_vec_reg,data,fault_info,vl_new)` / v1 payloads | `seqnum`/`uop_id` ✔ | none | **PARTIAL** — no child table names a W15 route; the two carriers list the ports without the label (S3, R-13) |
| W16 | 71 | `tlbi_inv`; `tlb_walk_done[tid]`; `tlbi_sync_comp` = LRQ `stale_count`/`has_stale` **AND** PSQ's | LRQ `tlbi_inv`:44 + `stale_count`/`has_stale`:70 · LoadUnit `tlbi_inv`:62 + `has_stale`:85 · StoreUnit `tlbi_inv`:59 + `has_stale`:75 · **PSQ `mark_stale`:45** + `stale_count`/`has_stale`:54 | `(tid)` each; PSQ pair is a union over PSQ+ORB arrays | `tid` ✔ | 1 call ✔ | **MISMATCH** — PSQ's port is `mark_stale`, the parent names only `tlbi_inv`; no alias convention stated (S3, R-3) |
| W17 | 72 | §3.4 status publication table | children's read rows (`VLQ `free_count`:44 · VSQ `vsq_free`:57 · PSQ `:52/55` · RAR `rar_full`:54 · RAW `raw_full`:62`) | — | — | every cycle ✔ | **CLEAN** |
| W18 | 73 | `amo_old_value(sq_phys_idx, data, size)` | StoreUnit `amo_old_value`:57 | `(sq_phys_idx, data, size)` — "`sq_phys_idx` = the VSQ id" | `sq_phys_idx` ≡ `vsq_id` ✔ (alias declared) | none ↔ 1 call | **CLEAN** |
| W18a | 74 | latch record `{lq_idx,rob_idx,uop_idx,sq_snap,ss_dep{valid,sq_idx,strict},aq_class,strictly_ordered,pc,is_vector_uop,amo_sq_phys_idx,sc_rec_ref,mb_index}` | parent §2 `:98` / §3.7 #1 `:189` (parent-owned) | same 13-field list (all three sites end at `mb_index`) | `lq_idx` ✔ | Layer 1 ✔ | **CLEAN** |
| W18b | 75 | comb. reads: LoadUnit `amo_pending`, §3.3 #1 gate; StoreUnit `amo_rec`/`sc_rec` | LoadUnit `amo_pending`:61 · StoreUnit §2 `sc_rec`:100/`amo_rec`:101 | `(lq_idx → sq_phys_idx)`; `(rob_idx,uop_idx)` for the vector path | `lq_idx` ✔ | combinational ✔ | **CLEAN** |
| **W19** | 76 | `set_executed(tid, uop_id)` — route **"StoreUnit / VectorLSQ → VSQ"** | VSQ `set_executed`:40 · StoreUnit `:70` | `(tid, uop_id, fault: none | (faulting-cflow id, elem, FaultInfo))`, `uop_id := (vsq_id, uop_idx)` | `uop_id` ✔ | ≤1/cycle ✔ | **MISMATCH** — route names **VectorLSQ**, which declares no such output and is disclaimed in the same row (S2, R-1) |
| W19b | 77 | StoreUnit VStd → VectorLSQ `set_store_delivery_done(tid, uop_id)` | VectorLSQ §1.3 `:64` · StoreUnit §1.2 `:70`-adjacent (§3.5) | `(tid, uop_id)`; "one edge, two consumers" | `uop_id` ✔ | ≤1/cycle ✔ | **CLEAN** |
| W20 | 78 | PSQ drain pop → VSQ `uop_drained(tid, vsq_id)` | VSQ `:48` (listed as parent-delivered input) · PSQ §3.5 `:194` | `(tid, vsq_id)` | `vsq_id` ✔ | ≤1/cycle ✔ | **CLEAN** (VSQ row 48 is a malformed table row — S3, R-14) |
| **W21** | 81 | "The parent's Q-5′ pending table → LoadUnit / Vector-LDU coalesce stage" `(rob_idx,uop_idx) → lq_idx` | LoadUnit `execute_vec_load`:59 (the `lq_idx`/`mb_index` fields) | the two echoes on the **W2 payload** | `(rob_idx,uop_idx)` ✔ (unused by any consumer) | combinational | **CONTRADICTED** — the row's route cell states a table→consumer direction its own body forbids (S1, R-0) |
| 8b | §3.2:133 | StoreSetCL `free_store(tid, vsq_id)` on the VSQ FREE/DEALLOC event | StoreSetCL `free_store`:50 | `(tid, vsq_id)` | `vsq_id` ✔ | none | **CLEAN** |
| 7c | §3.2:131 | parent's own Q-5′ table squash clear | parent-internal | `≤ VLQSize` records, one pass | `rob_idx` ✔ | total in one cycle ✔ | **CLEAN** |

**Known reconciliations verified (current state, not assumed):**

* **W4a / W4b (§20) — APPLIED at every end.** `W4a` = the entry-driven `translate_req` re-issue only
  (`LSQParentCL:79`); `W4b` owns both PSQ-side RAW fires (`:80`); `W4` keeps site-1-only scope (`:58`
  last sentence). The callees agree: PSQ `:61` ("`W4a` is the DTLB re-issue row and nothing else —
  `W4b` owns BOTH PSQ-side RAW fires"), `:243`, `:321`, `:352`; StoreUnit `:82`, `:281`, `:283`, `:9`;
  VSQ `:277`, `:295`, `:302`, `:9`; RAW `:209`; StoreSetCL `:197`. **No site still attributes both PSQ
  fires to `W4a`** — the residual 13-site misattribution is gone. One stray survivor: **StoreUnit's
  ADR-carried header (`:9`) still reads "`g-16` … rides the parent's NEW `W4a`, §1.2/§3.8),
  `g-V4-adjacent` (SPLIT: … the PSQ's two RAW-fire port owners are `g-16`'s — `W4a` again, §1.2)"** —
  the struck §17 attribution restated un-marked in the header while the same file's §8 marks it
  STRUCK (S3, R-8).
* **W1 — APPLIED.** Parent `:54` and PSQ `:39` both carry `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`;
  §3.1 #2 `:112` and §3.6 rule 2 `:179` repeat the key. PSQ §2 `free_credits:85` "keyed `vsq_id` — §20 M2". ✔
* **W4a / g-16 distinct from W16 and W4 — APPLIED** (`:79`, and PSQ `:243`/StoreUnit `:281` restate it;
  Testbench `:132`/`:162` drive the re-issue through `W4a`). ✔
* **W14 — APPLIED.** `vsq_ids` (not `sq_idxs`) at parent `:69`, StoreSetCL `:56`, LRQ `:46`; the only
  `sq_idxs` occurrences in the set are the strike note at StoreSetCL `:231`. ✔
* **W16 aggregation — APPLIED.** Parent `:71` reads **both** the LRQ pair (`:70`) and the PSQ's
  (`PSQ:54`), refuses the optional reading ("neither side is optional"), and PSQ `:54` states the union
  is over the PSQ **and ORB** arrays with a level (not pulse) form. ✔
* **W7 — APPLIED.** `violation(store_vsq_id, load_pc)` at parent `:62`, StoreSetCL §3.2 `:92`/`:96`;
  RAW `nuke_out` is `(valid, load_rob_idx, load_sre_id, load_pc, store_vsq_id)` (`:56`). ✔
* **W6 SPLIT — APPLIED.** No bare `W6` exists in the parent table; the 14 bare-`W6` textual occurrences
  are the labelled SPLIT note and the census's own "there is NO bare `W6`" assert (`:50`, `:60`, `:250`).
  `W6b` is the replay `enqueue` edge (`LRQ:39`), an s3 fate edge never an allocation. ✔
* **8b — APPLIED.** Parent `:133` and StoreSetCL `:50`/`:121` agree on `free_store(tid, vsq_id)`, driven
  by W20's `uop_drained`. ✔
* **g-P5 — APPLIED.** `uop_drained(tid, vsq_id)` exists as W20 (`:78`); VSQ `:48`/`:105`/`:108` and PSQ
  `:194`/`:196` agree; §20 M3's second (retire-edge) trigger is present at PSQ `:196` and VSQ `:104`. ✔
* **g-L11 — APPLIED.** The fifth frontier `data_ready_frontier` is published (parent `:145`, `:153`),
  produced by the PSQ's `dataValid` (`PSQ:52`), sole consumer the LRQ `C_FF` (`LRQ:55`, `:131` with the
  `drain` disjunct dropped). ✔
* **G-3 — APPLIED.** The fourth pointer `retire_ready_frontier` (parent `:152`) with the settled escape,
  read by the VSQ retire walk (`VSQ:46`), with the two PSQ-produced facts (`PSQ:164`/`:165`). ✔

---

## 2. S1 / S2 findings (most severe first)

### R-0 W21's route direction is contradicted by W21's own body — **CONTRADICTED**, S1
- **Seam:** the row title's direction "The parent's Q-5′ pending table → LoadUnit / Vector-LDU coalesce
  stage" (`LSQv2_LSQParentCL_SubBlock_Spec.md:81`, and the census at `:50`) vs the same row's normative
  body: the carrier is the **port** (W2), and a table read is forbidden.
- **file:line:** `LSQv2_LSQParentCL_SubBlock_Spec.md:81`; consumers `LSQv2_LoadUnit_SubBlock_Spec.md:59`
  and `LSQv2_VectorLSQ_SubBlock_Spec.md:247`.
- **What the text says:** "THE CARRIER IS THE PORT, NOT THE TABLE … So the table's
  `mb_index`/`rob_idx`/`uop_idx` members exist to **produce** the echo at W18a; no consumer performs a
  `(rob_idx, uop_idx)` lookup on the table." — under the row heading "→ LoadUnit / Vector-LDU coalesce
  stage".
- **Consequence:** the row's asserted artifact (`test_wrow_census.py`, `:250`, asserts the row set and
  the W21 field) says "table drives consumers while the body says "port drives consumers"; an
  implementer who wires what the title says builds a table lookup the body declares a Block §3.5(a)/§3.6
  breach, and one who wires what the body says wires nothing the title names. The row cannot be
  satisfied as titled.
- **Suggested fix:** retitle the row to its actual subject (e.g. "the `g-V5` seam obligation: the
  `(rob_idx,uop_idx)→lq_idx` resolution and `mb_index` echo are carried on the W2 payload, latched by
  W18a"), keeping the body verbatim.

### R-1 W19's route names a callee that declares no such output — **MISMATCH**, S2
- **Seam:** parent W19 route "**StoreUnit / VectorLSQ → VSQ**" (`:76`) vs VectorLSQ's caller-output list.
- **file:line:** `LSQv2_LSQParentCL_SubBlock_Spec.md:76`; `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:40`;
  `LSQv2_VectorLSQ_SubBlock_Spec.md:53–56` (§1.2 lists only MergeBuffer `alloc_slot` and the
  `set_store_delivery_done` consumer half).
- **What the text says:** the route cell: "**StoreUnit / VectorLSQ → VSQ**"; the row body: "The
  **VectorLSQ half of VSQ §1.1's "and VectorLSQ" attribution is NOT this edge** — VectorLSQ declares no
  such output (it never completes uops)".
- **Consequence:** the route cell is the row's asserted title; an implementer wiring the parent's fan-out
  from it creates a producer-less edge, and `test_wrow_census.py` asserts the same title. (The in-row
  disclaimer bounds the damage, which is why this is S2 rather than S1.)
- **Suggested fix:** drop `VectorLSQ` from W19's route cell; keep the disclaimer.

### R-2 W5's payload shape disagrees with the merged callee port — **MISMATCH**, S2
- **Seam:** parent W5 payload `VLQ mark_committed(lq_idx)` scalar + "vector per-uop completion mark" vs
  the VLQ's single merged port.
- **file:line:** `LSQv2_LSQParentCL_SubBlock_Spec.md:59`; `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:34`;
  also `LSQv2_MergeBuffer_SubBlock_Spec.md:57` and `LSQv2_LoadUnit_SubBlock_Spec.md:77`.
- **What the text says:** callee: "`(tid, marks: [(lq_idx, rob_idx)] ≤ LoadPorts + VLoadPorts)`"; parent:
  "VLQ `mark_committed(lq_idx)` scalar; vector per-uop completion mark (ONE per load uop…)".
- **Consequence:** the parent's W5 payload omits `rob_idx`, `tid` and the list form; an implementer
  reading the parent for the call builds a scalar-port `(lq_idx)`-only payload, while the VLQ's own
  dequeue/flush filter (§3) and the MergeBuffer both require the `rob_idx` element.
- **Suggested fix:** state W5's payload as the callee's merged form verbatim and drop the
  scalar/vector split from the payload column.

### R-3 W16's PSQ callee port is named `mark_stale`, and no convention is stated — **MISMATCH**, S3 (raised for the naming rule)
- **Seam:** parent W16 route "`tlbi_inv` → mark stale the matching in-flight translated entries ON their
  housing structures (LRQ load cflows / PSQ+ORB store cflows)".
- **file:line:** `LSQv2_LSQParentCL_SubBlock_Spec.md:71`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:45`
  (port `mark_stale`, "1 call", caller "TLBI router (W16)").
- **What the text says:** the parent names one token, `tlbi_inv`, over three callees; LRQ (`:44`),
  LoadUnit (`:62`) and StoreUnit (`:59`) do declare `tlbi_inv`, the PSQ does not — it declares
  `mark_stale`. Per the brief's rule 2, a differing name pair is acceptable only when *both* names and
  the convention are stated; the PSQ states `mark_stale`, the parent never does.
- **Consequence:** a name-based wiring pass cannot resolve the PSQ's fan-out edge; an implementer either
  adds an undeclared `tlbi_inv` callee port or leaves the PSQ's stale-marking unwired.
- **Suggested fix:** add `mark_stale` to W16's payload/calles text (or state the alias explicitly, as
  ADR §18 does for `accept_vec_uop`).

### R-4 Three live sibling edges have no W-row and no single-wire statement — **MISSING**, S2
- **Seam:** ports every child declares as parent-facing but which no parent route carries.
- **file:line (callee) / producer / parent:** RAW `revoke` `LSQv2_LoadQueueRAW_SubBlock_Spec.md:45` and
  RAR `revoke` `LSQv2_LoadQueueRAR_SubBlock_Spec.md:43`, both "LoadUnit s3 (W3 return path)" — the
  parent's W3 (`:57`) lists only `alloc_and_query`/`register`/`forward_query`. LRQ `set_early_fired`
  `LSQv2_LoadQueueReplay_SubBlock_Spec.md:45` ("LoadUnit s2 … 1 call") — `grep set_early_fired
  LSQv2_LSQParentCL_SubBlock_Spec.md` = **0**, and LoadUnit §1.2 declares no producer row for it (the
  producer appears only in prose, `LSQv2_LoadUnit_SubBlock_Spec.md:193`). LRQ `reissue_out`→LoadUnit
  `lrq_reissue` `LSQv2_LoadQueueReplay_SubBlock_Spec.md:69` / `LSQv2_LoadUnit_SubBlock_Spec.md:60` —
  `reissue_out`/`lrq_reissue` occur 0 times in the parent. LRQ `write_resolved_addr`
  `LSQv2_LoadQueueReplay_SubBlock_Spec.md:42` — the callee itself records "the parent's W-table carries
  no W# for it, and LoadUnit §1.2's row claims none", while `LSQv2_LoadUnit_SubBlock_Spec.md:71` files it
  under "LRQ (parent W6a)", a row whose subject is `generation_alloc`.
- **What the text says (representative):** "`set_early_fired` | LoadUnit s2 (the `fu_early_complete` fire
  site — LoadUnit §3.8) | `(tid, lrq_idxs ≤ LoadPorts)` | 1 call".
- **Consequence:** four cross-child edges are left to be wired ad hoc: an implementer must invent the
  producer-side port row (`set_early_fired` has none on the LoadUnit side), the call bound, and the
  parent's routing. The `set_early_fired` case is the sharpest — it is the write edge of the LRQ's
  `early_fired` dedupe bit (Q36), whose absence from the parent is what H13 was raised for.
- **Suggested fix:** one route per edge: either a W-row (as `W22`-class rows are handled) or an explicit
  "child-internal edge; parent routes nothing" sentence beside §3.2's sibling edges. For
  `set_early_fired`, also add the LoadUnit §1.2 producer row.

### R-5 W11 declares no callee port for the D-Cache responses — **PARTIAL**, S2
- **Seam:** parent W11 route "D-Cache resp ports → LoadUnit / PSQ / MergeBuffer".
- **file:line:** `LSQv2_LSQParentCL_SubBlock_Spec.md:66`; `LSQv2_Block_Spec.md:283`;
  `LSQv2_MergeBuffer_SubBlock_Spec.md:48`.
- **What the text says:** "`LoadDCacheResp`/`StoreDCacheResp` routed by `idx`/`is_frag1` per ADR 0022;
  vector return beats scatter to the MergeBuffer via the reverse bank map (Block §6.4 step 2)."
- **Consequence:** no child §1 declares a response callee port (the responses are Block §3.1 external
  inputs), so W11's callee set cannot be resolved mechanically; and the MergeBuffer's return beat is
  declared to come from **Vector-LDU s3** (LoadUnit), a second hop the row collapses into one. An
  implementer wiring per the row would route beats straight from the response port to the MergeBuffer,
  bypassing the LoadUnit's scatter stage.
- **Suggested fix:** state the two hops separately (DCache → LoadUnit → MergeBuffer) and name the
  LoadUnit's `dcache_load_resp` as the landing port.

### R-6 W15's callee is unnameable — **PARTIAL**, S3
- **Seam:** parent W15 route "MergeBuffer → WriteBack ports".
- **file:line:** `LSQv2_LSQParentCL_SubBlock_Spec.md:70`; `LSQv2_MergeBuffer_SubBlock_Spec.md:56`;
  `LSQv2_LoadUnit_SubBlock_Spec.md:82`.
- **What the text says:** "per-uop `create_vec_load` (Q40 …) + per-uop-destination vector scoreboard set
  + `fu_real_complete`".
- **Consequence:** neither child table cites W15 (LoadUnit §3.8's LOD-3 carve-out assigns
  `fu_real_complete`/`sb_setReg` to the MergeBuffer in prose only), so the row's callee is a free-text
  destination, and the "vector scoreboard set" has no named port anywhere.
- **Suggested fix:** name the destination ports (`lsq_execute_resp`, `fu_real_complete`, `sb_setReg`) as
  W2a's row does, and cite the row from MergeBuffer §1.2 / LoadUnit §1.2.

---

## 3. Orphan ports (callee port with no row)

Classified after excluding: (a) parent-owned/child-internal single-wire edges the set explicitly
declares, and (b) edges the parent's own §3.2/§3.3 prose routes under a non-W label.

**Unresolved (no W-row, no single-wire statement) — see R-4/R-5:**
`RAW revoke` (RAW:45), `RAR revoke` (RAR:43), `LRQ set_early_fired` (LRQ:45), `LRQ reissue_out`→
`LoadUnit lrq_reissue` (LRQ:69 / LoadUnit:60), `LRQ write_resolved_addr` (LRQ:42 — partially attributed
to W6a by LoadUnit:71), `LRQ generation_hold` (LRQ:41), `LRQ kill_real_complete` (LRQ:71),
`MergeBuffer cflow return beat` (MergeBuffer:48), `MergeBuffer cflow return fault` (MergeBuffer:49),
`PSQ forward_resp[slot]` (PSQ:51).

**Resolved by an explicit single-wire statement (NOT defects):** MergeBuffer `alloc_slot` →
VectorLSQ §1.2 (`MergeBuffer:46` ← `VectorLSQ:55`; "Wiring note (normative)", `VectorLSQ:58`);
StoreUnit `set_reservation` ← LoadUnit §3.9 (`StoreUnit:56` ← `LoadUnit:83`, both declare the 4-argument
form); LQSupport's library ports ← LRQ `free_list` (`LRQ:98`; the parent cites the `alloc_width =
MaxFlowNum` knob at W6a `:60`).

---

## 4. Dangling W citations (row id cited but nonexistent)

**None.** A full sweep of `\bW[0-9]+[ab]?\b` across all 15 files yields 29 ids — exactly the parent
table's 28 rows plus the bare `W6` token. Every bare-`W6` occurrence is inside a labelled SPLIT note,
the census's own "there is NO bare `W6`" assert, or the `W6a`/`W6b` disambiguation
(`LSQParentCL:50`, `:60`, `:250`; `LSQv2_LoadQueueReplay_SubBlock_Spec.md:28`) — no citation is a claim
that a `W6` row exists. The historical "three citations to a nonexistent `W6`" class is closed.

**Rows cited by no file: none.** The two lowest-citation rows are `W15` (parent-only, 3×) — see R-6 —
and `W9` (parent 4, RAW 4, LoadUnit 4, RAR 2, StoreSetCL 1). `W15`'s callee is resolvable in prose
(MergeBuffer §1.2), so it is not an unresolvable row.

---

## 5. S3 findings (clarity / naming / citation / hygiene)

* **R-7 (stale routing in the ADR §20 mechanism home).** `LSQv2_TestbenchInjection_Spec.md:132` and
  `:162` say `translate_nack(tag)` "triggers the entry-driven re-issue (parent `W4a`, PSQ §3.9 …)",
  while `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:9` and the parent `:254` state that `W4b` was created
  **because** "PSQ §3.9 and RAW §3.3 both cite 'the parent's `W4a`' for an edge `W4a` does not carry".
  The TB is that same stale citation, left in the ADR §20 pass's own home.
* **R-8 (struck §17 attribution restated un-marked).** `LSQv2_StoreUnit_SubBlock_Spec.md:9` (the
  ADR-carried header) still reads "`g-V4-adjacent` (SPLIT: the `set_executed` shape is `g-V4`'s, the
  PSQ's two RAW-fire port owners are `g-16`'s — `W4a` again, §1.2)", the very sentence the same file's
  §8 (`:283`) and §20 record as STRUCK.
* **R-9 (W1's route cell omits a callee).** W1's title lists "VLQ / VSQ / VectorLSQ / StoreSetCL / NSQ"
  (`:54`) while the row body fires the PSQ's `reserve_credits`; PSQ §1.1 `:39` names W1 as its caller.
* **R-10 (W4b's payload/bound).** The parent's `store_addr_writeback(vsq_id, paddr(line), byte_present,
  whole_line)` (`:80`) omits the `rob_idx` element RAW's slot tuple carries (`RAW:44`) and states no
  per-cycle bound; RAW declares "1 call".
* **R-11 (`violation`'s arg name).** StoreSetCL §1.1 still spells the first argument `store_pc`
  (`StoreSetCL:47`) with an inline alias note, while its own §3.2 #0 spells it `store_vsq_id`
  (`StoreSetCL:92`).
* **R-12 (W11's two-hop collapse).** See R-5.
* **R-13 (W15 unlabelled).** See R-6.
* **R-14 (malformed table rows in VSQ §1.2).** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:48` (the W20
  `uop_drained` row) — and its siblings `:49–:51` — are 4-cell rows in a 4-column table
  (`| Output | Payload | Per-cycle bound | Semantics |`): the payload text is folded into the *Output*
  cell, the semantic column is absent, and bold markers nest (`**…**W20**…**`). The wiring is correct;
  the row shape is not, and it is the only W20 producer-side declaration on the VSQ side.
* **R-15 (the `accept_vec_uop` convention is stated in one file only).** The ADR §18 convention is
  declared at `LSQv2_VectorLSQ_SubBlock_Spec.md:60` and its §8 #7 (`:249`) opens "CLOSED as a
  CONVENTION" but closes by restating the superseded rename framing ("the choice is the parent's");
  the parent's W1 row (`:54`) never names `accept_vec_uop`. Both halves exist; neither cites the other.
* **R-16 (residual `sq_idx` spellings).** Not a defect where the alias is declared (`StoreSetCL:30`
  "`SQIdxW` is the same width under a legacy spelling"; `Block:122` "the VSQ entry id (`sq_idx`,
  `entry_id` for a store)"), but `LSQv2_StoreSetCL_SubBlock_Spec.md:17`/`:183` assert the v1→v2 key
  migration is "to **`sq_idx`/`rob_idx`**", which reads as the current key rather than the legacy alias.
* **R-17 (`amo_pending` cites a superseded owner).** `LSQv2_LoadUnit_SubBlock_Spec.md:61` gives the
  caller as "Q-5′ dispatch-latched pending table (**Block §3.6**)" while the parent's W18b (`:75`) and
  §3.7 (`:187`) rule that W18 **does not defer to Block §3.6** and that the parent owns the table —
  the exact circular-ownership defect (MC-12/PAR-1) those rulings closed, left standing on one read row.
* **R-18 (`has_stale` scope mismatch).** `LSQv2_StoreUnit_SubBlock_Spec.md:75` exports "bool per `tid` —
  pipeline passes only; entry marks aggregate at the PSQ", while `LSQv2_LoadUnit_SubBlock_Spec.md:85`
  exports the OR of in-flight marks **and** entry marks. Both cite W16; the union stays correct only
  because the PSQ's own `stale_count`/`has_stale` (`PSQ:54`, union over PSQ+ORB) covers the entry term.
  Worth one sentence at W16 stating what each child's `has_stale` term is for.
* **R-19 (nested bold at the top of the W-row table).** `LSQv2_LSQParentCL_SubBlock_Spec.md:50` contains
  "**Row census (keep this list and the table in sync — the table is the home, this is the index. **The
  census is EXHAUSTIVE …**" — a bold run opened and never closed before the next one opens.

---

## 6. Tally

| Verdict | Count |
|---|---|
| Rows checked (W1–W21 + W2a/W18a/W18b/W19b/W4a/W4b = 28, plus the non-W routes 8b / 7c) | **30** |
| CLEAN | **24** |
| MISMATCH (name / payload / bound disagreement) | **4** — W4b, W5, W16, W19 |
| PARTIAL (callee unnameable or undeclared) | **2** — W11, W15 |
| CONTRADICTED (row self-contradiction) | **1** — W21 |
| MISSING (row required, absent) | **0 rows** — but **4–5 live seam edges** with neither a row nor a single-wire statement (R-4, R-5) |
| Dangling W citations | **0** |
| Parent rows with no citing file | **0** (W15 is parent-only but resolvable) |
| S1 | 1 (R-0) |
| S2 | 4 (R-1, R-2, R-4, R-5) |
| S3 | 12 (R-3, R-6 … R-19) |

**Overall.** The W-seam gate is in substantially better shape than the historical record: the four
ADR §20 reconciliations (W4a/W4b attribution, W1's re-key, W14's `vsq_ids`, W16's two-sided aggregation)
and the three §16/§20 additions (W20, W19b, g-L11/G-3 frontiers) are applied at **both** ends with the
same keys — including the three `rob_idx`→`vsq_id` re-keys, which now agree on every producer and
consumer I could resolve. The remaining defects are one self-contradictory row (W21), four naming/shape
mismatches, and a cluster of undeclared sibling edges whose common cause is that the parent's §1.2b
table is the only routing home and it has no row class for "sibling-to-sibling, parent routes nothing".

---

## 7. Flags for the architect

1. **A "no parent route" row class is needed.** R-4/R-5 list five live edges (`RAW revoke`, `RAR
   revoke`, `LRQ set_early_fired`, `LRQ reissue_out`→`lrq_reissue`, `LB write_resolved_addr`) that are
   real calls with real bounds on the callee side and no routing on the parent side. Whatever the answer
   is (W-rows, or a stated convention), it should be uniform: today `MergeBuffer alloc_slot` and
   `StoreUnit set_reservation` are left to single-wire prose, `write_resolved_addr` is *claimed* by
   W6a, and the rest are silent.
2. **W21 should be retitled or deleted as a *route*.** It is a genuine seam obligation but not an edge;
   as titled it contradicts its own body. The row itself already prescribes the deletion procedure
   ("must delete it from all three in-file sites together"), so the decision is the architect's.
3. **`mark_stale` vs `tlbi_inv`** needs the same one-line alias treatment ADR §18 gave
   `accept_vec_uop` (rule 2 of the brief's seam shapes), or the PSQ port renamed.
4. **W19's route cell** should drop `VectorLSQ` (or VSQ §1.1 should stop disclaiming it) — the two are
   currently incompatible.
