# A3 — Ruling Catalog: ADR 0043 §20, rulings G-1 … G-26

**Unit**: A3 (independent, Phase-1 analyzer) · **Scope**: ADR 0043 §20, file lines **258–300** only.
**Source file**: `src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
**Entry count**: 26 (one per ruling id `G-1`…`G-26`; `G-7`/`G-8` share line 264 but are two distinct rulings and get two entries).
**Date**: 2026-10-14

## Alias table used in every `Homes:` line

| Alias | ADR short name |
|---|---|
| `Block` | LSQv2 Block spec |
| `LSQv2_LSQParentCL` | Parent |
| `LSQv2_StoreUnit` | StoreUnit |
| `LSQv2_PhysicalStoreQueue` | PSQ |
| `LSQv2_VirtualStoreQueue` | VSQ |
| `LSQv2_LoadUnit` | LoadUnit |
| `LSQv2_VirtualLoadQueue` | VLQ |
| `LSQv2_LoadQueueRAR` | RAR |
| `LSQv2_LoadQueueRAW` | RAW |
| `LSQv2_LoadQueueReplay` | LRQ |
| `LSQv2_MergeBuffer` | MergeBuffer |
| `LSQv2_VectorLSQ` | VectorLSQ |
| `LSQv2_StoreSetCL` | StoreSetCL / StoreSet |
| `LSQv2_LQSupport` | LQSupport |
| `LSQv2_TestbenchInjection` | TestbenchInjection / TB |

Non-alias (external, outside the 15-file set, recorded verbatim as the ADR names them):
`DTLBProbeCL_SubBlock_Spec.md`, `IQ_Block_Spec`, `WriteBack_Block_Spec`, `ReadOperand_Block_Spec`,
`status.md`, `CONTEXT.md`, `tools/diag/` (Gate 4).

## Catalog-level ADR-GAPs

- **ADR-GAP (catalog-1):** G-24 mandates that *every* §20 ruling introducing a field/payload/formula carry an `asserts:` clause. Within lines 258–300 only **G-23, G-24, G-25, G-26** carry one. Field-introducing rulings **G-1, G-5, G-9, G-11, G-14, G-17, G-19, G-20, G-22** carry none — machine-checkable predicates for them are **not derivable from the ADR** and are not invented here.
- **ADR-GAP (catalog-2):** `Homes:` for **G-18, G-24, G-25** name `Block §2`, `Block §7` and `Block §0` rows (`VSQIdW`/age-key width row, I19, R4 row, the gate's acceptance assertion) **without stating the row text**; no anchor beyond the section is given.
- **ADR-GAP (catalog-3):** **G-20** explicitly rules the `epoch` width has **no number**; any downstream check must not assert a width value.

---

## RC-A3-01 -- PSQ latches `psLsElem`; cancel returns `+1` per entry PLUS the latched residual

- **Source**: ADR 0043 §20 G-1
- **Line**: 258
- **Mandate**: "the PSQ **latches `psLsElem` at the allocation-beginning `write_addr` call** (already known there) into a per-uop record beside `sta_nsLsElem`, and §3.7's mutator 4 returns, per canceled uop: full `nsLsElem` if not-yet-STA'd; **`+1` per allocated entry PLUS `psLsElem_latched − k`** if STA'd. §15 R1's two-branch taxonomy gains this third branch."
- **Key identifiers**: `psLsElem_latched`, `sta_nsLsElem`, `nsLsElem`, `psLsElem`, `k`, `free_credits`, mutator 4, `redirect_clean`, `write_addr`
- **Homes**:
  - `must:` `LSQv2_PhysicalStoreQueue` §2 (per-uop record rows), §3.0 (the four-mutator sentence), §3.7 (mutator 4), §6 (`test_redirect_clean.py` conservation), §7 (its ledger row); ADR §15 R1 (amended)
  - `should:` `Block` §2/§3, `LSQv2_LQSupport` §5/§1, `LSQv2_LSQParentCL` §1/§2, `LSQv2_LoadQueueRAW` §0, `LSQv2_StoreSetCL` §5, `LSQv2_StoreUnit` §1/§4, `LSQv2_VectorLSQ` §1/§2, `LSQv2_VirtualStoreQueue` §1/§5
- **asserts**: `none`
- **Amends**: §15 R1; §20 M6(a). No `__Supersedes:__`/`__Deletes:__`.
- **Check hint**: `LSQv2_PhysicalStoreQueue` §3.7 mutator-4 row — grep `psLsElem_latched` co-occurring with `write_addr` in §2.

## RC-A3-02 -- `drained` carries the `sta_done` conjunct, with a mandatory placeholder carve-out

- **Source**: ADR 0043 §20 G-2
- **Line**: 259
- **Mandate**: "`drained` becomes `sta_done ∧ (link list empty ∧ ORB-empty)`, **carved out for a zero-cflow placeholder** — the carve-out is mandatory … `PSQ §3.8`'s 'All four' sentence is corrected to state what each of the four facts actually carries."
- **Key identifiers**: `drained`, `sta_done`, `visibility`, `drain_frontier`, `visibility_frontier`, `has_stores_to_wb`, `AMO-DRAIN`, `C_ST`, `C_SMF`, zero-cflow placeholder
- **Homes**:
  - `must:` `LSQv2_PhysicalStoreQueue` §1.2 (the per-entry fact row), §3.8 (the drain and visibility bullets); `LSQv2_LSQParentCL` §3.4 (`drain_frontier` and `visibility_frontier` rows); `Block` §0 (I18 / the frontiers row)
  - `should:` `LSQv2_LoadQueueRAR` §0, `LSQv2_LoadQueueReplay` §1/§2, `LSQv2_LoadUnit` §3/§1, `LSQv2_StoreUnit` §4, `LSQv2_VirtualStoreQueue` §3
- **asserts**: `none`
- **Note**: completes §20 M1; must not recreate BLK-1 (FENCE has no `sta_done`).
- **Check hint**: `LSQv2_PhysicalStoreQueue` §3.8 drain bullet — grep `drained` and require `sta_done` on the same row.

## RC-A3-03 -- `sta_done` clears at the admission edge

- **Source**: ADR 0043 §20 G-3
- **Line**: 260
- **Mandate**: "clear `sta_done[vsq_id]` **at the admission edge**, symmetric with the `nsLsElem_resv` latch, so a recycled id is refreshed at birth **regardless of which free path the previous occupant took** (drain pop, M3's placeholder retire-edge, or cancel)."
- **Key identifiers**: `sta_done`, `nsLsElem_resv`, `vsq_id`, `VSQSize`, `write_addr`, admission edge, `visibility`, `drain`
- **Homes**:
  - `must:` `LSQv2_PhysicalStoreQueue` §2 (the `sta_done` row), §3.0 (the admission edge); `Block` §0 (`sta_done`) and §2.6; `LSQv2_PhysicalStoreQueue` §6 (the new two-occupant test) + §7 (its ledger row); `LSQv2_VirtualStoreQueue` §7 (cross-ref)
  - `should:` `LSQv2_LSQParentCL` §3, `LSQv2_StoreUnit` §4, `LSQv2_LoadQueueReplay` §0 (I17 — consumer of the published `visibility`/`drain` frontiers)
- **asserts**: `none`
- **Rejected**: FREE/DEALLOC-clear (path-coverage dependency).
- **Check hint**: `LSQv2_PhysicalStoreQueue` §2 `sta_done` row — require "cleared at admission"/"admission edge" text.

## RC-A3-04 -- the load-side squash is keyed `(rob_idx, uop_idx)`

- **Source**: ADR 0043 §20 G-4
- **Line**: 261
- **Mandate**: "re-key the load side for parity with the store." Squash/redirect keys become the pair `(rob_idx, uop_idx)` across the whole load side, not `rob_idx` alone.
- **Key identifiers**: `rob_idx`, `uop_idx`, `boundary_pos`, `robIdx`, `state_redirect_rob_idx`, `squash_cancel`, `test_redirect_key.py`
- **Homes**:
  - `must:` `LSQv2_LoadQueueReplay` §3.5 (the free rule) and §1.3 (`squash_cancel` payload); `LSQv2_LoadQueueRAR` §3.3; `LSQv2_LoadQueueRAW` §3.2; `LSQv2_LoadUnit` §1.2 (the kill-filter payload); `LSQv2_MergeBuffer` §3 (stale-arrival filter); `LSQv2_VectorLSQ` §3 (record clear); `LSQv2_LSQParentCL` §3.2 — **the WHOLE squash/redirect fan-out table, row by row** (orders 1, 3b/3c, 4, 5, 7c); `Block` §6.6 (the boundary signature), §7 (`test_redirect_key.py` gains a load-side case)
  - `should:` `LSQv2_StoreUnit` §1, `LSQv2_VirtualLoadQueue` §1/§3
- **asserts**: `none`
- **Check hint**: `LSQv2_LSQParentCL` §3.2 fan-out table — every row must carry `uop_idx` alongside `rob_idx`.

## RC-A3-05 -- the LSQ→IQ interface is DECLARED, as an E4-class extension

- **Source**: ADR 0043 §20 G-5
- **Line**: 262
- **Mandate**: "(i) the **dispatch echo (W1)** writes `{entry_id, mb_index, dest_vec_reg}` into the IQ entry …; (ii) the **vector execute ports gain `iq_local_id`/`cluster_id`**, matching the scalar rows, so the entry is addressable at vector issue; (iii) the sizing argument … is therefore discharged **only once (i) and (ii) exist**."
- **Key identifiers**: `entry_id`, `mb_index`, `dest_vec_reg`, `iq_local_id`, `cluster_id`, W1, W2, `execute_vec_load`, `VecUopEntries` (deleted, not resurrected)
- **Homes**:
  - `must:` `Block` §3.5(a) (the vector port shape group + the new row), §1.2/§3 (W1's payload), §3.5(d) (the rule requiring W1 to carry the triple); `LSQv2_VectorLSQ` §1.1/§3.1 (the dispatch echo); `LSQv2_LSQParentCL` W1 and W2 rows (**not optional**); `IQ_Block_Spec` §4.6 (`:423`–`:425`) [external]
  - `should:` `LSQv2_LoadQueueReplay` §2, `LSQv2_LoadUnit` §2/§1, `LSQv2_MergeBuffer` §1/§4, `LSQv2_PhysicalStoreQueue` §0, `LSQv2_StoreUnit` §1, `ReadOperand_Block_Spec` §1 [external]
- **asserts**: `none`
- **Amends**: ADR §20's own record-split bullet.
- **Check hint**: `Block` §3.5(a) vector port row — grep `iq_local_id` and `cluster_id`; `Block` §1.2 W1 row — grep `dest_vec_reg`.

## RC-A3-06 -- the DTLBProbeCL E2 addendum is AUTHORING SCOPE-LOCKED to six consumed fields

- **Source**: ADR 0043 §20 G-6
- **Line**: 263
- **Mandate**: "author it now, scoped to: `translate_req`'s `cmd ∈ {ld, st, atom_w}`; `translate_result`'s `memory_type` + `epoch` + **`tlb_hint`**; the `tlb_hint_id` miss-arm; the **ADR-0022 tag re-spec** (`[is_sq][is_frag1][idx]` …); `DTLBPorts = 7`; and `g-P4`'s walk-drain signal name."
- **Key identifiers**: `cmd`, `memory_type`, `epoch`, `tlb_hint`, `tlb_hint_id`, `DTLBPorts = 7`, `[is_sq][is_frag1][idx]`, `g-P4`, `C_TM`
- **Homes**:
  - `must:` `DTLBProbeCL_SubBlock_Spec.md` [external — the addendum itself]; `Block` §3.1/§3.3 (the translate rows), §8 (the C-10 attribution gains the addendum's own citation); `LSQv2_LoadQueueReplay` §3.2 (`C_TM`); `LSQv2_LoadUnit` §3.1 (the miss arm); plan-set-4 X-9 / M13 (gate lifts)
  - `should:` `LSQv2_LSQParentCL` §1/§3, `LSQv2_PhysicalStoreQueue` §2/§1, `LSQv2_StoreUnit` §1/§4
- **asserts**: `none`
- **Note**: wholesale DTLBProbeCL rewrite is **out of scope** for this ruling.
- **Check hint**: `Block` §3.1 `translate_req` row — grep `cmd`; §3.3 `translate_result` row — grep `tlb_hint`.

## RC-A3-07 -- ReadOperand's vector operand set gets an OWNER and a BLOCKING BATCH

- **Source**: ADR 0043 §20 G-7
- **Line**: 264
- **Mandate**: "both are registered with a **named owner and a blocking batch** in `status.md`, `CONTEXT.md` and this ADR's homes list, **and authored in a dedicated pass before Batch-1**."
- **Key identifiers**: the eight vector operand tokens; "read by ReadOperand (Phase A)" (11 sites); `status.md` Open Issue
- **Homes**:
  - `must:` `ReadOperand_Block_Spec` §3.5 [external]; `Block` §3.5(a) and §8 (the producer-side citations); `LSQv2_LoadUnit` §1.1, `LSQv2_StoreUnit` §1.1, `LSQv2_VectorLSQ` §1.1; `LSQv2_LSQParentCL` §1.2b (W15/W2 — the consumers); `status.md` (new Open Issue)
  - `should:` `LSQv2_MergeBuffer` §1/§2, `LSQv2_VirtualLoadQueue` §1
- **asserts**: `none`
- **Rejected**: recording as bare ADR debt lines with no owner.
- **Check hint**: `Block` §3.5(a) — grep `ReadOperand`; `status.md` — grep a named owner for the vector operand set batch.

## RC-A3-08 -- WriteBack's `create_vec_load` sink gets an OWNER and a BLOCKING BATCH

- **Source**: ADR 0043 §20 G-8
- **Line**: 264
- **Mandate**: "both are registered with a **named owner and a blocking batch** in `status.md`, `CONTEXT.md` and this ADR's homes list, **and authored in a dedicated pass before Batch-1**."
- **Key identifiers**: `create_vec_load`, `rf_write`, `lsq_execute_resp_result`, `RegDataWidth`, VLEN load result
- **Homes**:
  - `must:` `WriteBack_Block_Spec` §3 [external]; `Block` §3.5(a) and §8 (the producer-side citations); `LSQv2_LSQParentCL` §1.2b (W15/W2); `status.md` (new Open Issue)
  - `should:` `LSQv2_LoadUnit` §1.1, `LSQv2_StoreUnit` §1.1, `LSQv2_VectorLSQ` §1.1, `LSQv2_MergeBuffer` §1/§2, `LSQv2_VirtualLoadQueue` §1
- **asserts**: `none`
- **Check hint**: `WriteBack_Block_Spec` §3 [external] — grep `create_vec_load` (currently 0 hits, ruled to be authored).

## RC-A3-09 -- M5 is SCOPED to `translate_req`; the PSQ gains a line-index field

- **Source**: ADR 0043 §20 G-9
- **Line**: 265
- **Mandate**: "(i) on `translate_req` the store-side `is_frag1` **is the cross-line line index** at all six sites …; (ii) the drain is **safe without it** …; (iii) **the line index cannot share `paddr`** …; (iv) PSQ §2 gains the field."
- **Key identifiers**: `is_frag1`, line index / `line_idx`, `paddr`, `phys_addr`, `vaddr`, `idx`, `dcache_store_pa_req`, `dcache_store_resp`, `in_flight`
- **Homes**:
  - `must:` `LSQv2_PhysicalStoreQueue` §1.3, §2 (the new field), §3.9, §5, §6, §7; `LSQv2_LSQParentCL` W4a
  - `should:` `DTLBProbeCL_SubBlock_Spec.md` §2/§3 [external], `LSQv2_LoadQueueReplay` §1/§2, `LSQv2_LoadUnit` §1/§4, `LSQv2_StoreUnit` §1/§4
- **asserts**: `none`
- **Correction carried**: M5's home list drops `Block §2.3` (phantom — 0 `is_frag1`).
- **Check hint**: `LSQv2_PhysicalStoreQueue` §2 — grep the line-index field row; `LSQv2_PhysicalStoreQueue` §5 — grep `is_frag1` on the re-issue path.

## RC-A3-10 -- the load-side stale re-arm fires ON THE MARK; the epoch level becomes a generation tag

- **Source**: ADR 0043 §20 G-10
- **Line**: 266
- **Mandate**: "the load side re-arms **on the mark**, matching the store; `state_tlb_walk_epoch[tid]` is retained solely as a **generation tag** carried on the re-issue … and **removes the epoch compare from the wake condition entirely**."
- **Key identifiers**: `state_tlb_walk_epoch[tid]`, `stale_epoch`, `stale`, `has_stale`, `tlbi_inv`, `tlbi_sync_comp`, `test_tlbi.py`
- **Homes**:
  - `must:` `LSQv2_LoadQueueReplay` §3.6 (the re-arm rule — **both paragraphs**; §3.x ends at §3.8, so "§3.10" was phantom); `LSQv2_LoadUnit` §3.10; `LSQv2_LSQParentCL` §3.4 (carrier (ii) row — re-scoped from trigger to tag); `Block` §6.7 / §7 (`test_tlbi.py` gains the no-outstanding-walk case); ADR §14 G-7 (amended in part)
  - `should:` `DTLBProbeCL_SubBlock_Spec.md` §3, `LSQv2_PhysicalStoreQueue` §1, `LSQv2_StoreUnit` §1
- **asserts**: `none`
- **ID NOTE (verbatim obligation)**: "**Every citation must carry its section prefix — `§14 G-n`, `§20 G-n`, or `[g-n]` — never a bare `G-n`.**"
- **Check hint**: `LSQv2_LoadQueueReplay` §3.6 — `stale_epoch` must NOT appear in the wake condition; `state_tlb_walk_epoch` remains as a carried tag.

## RC-A3-11 -- a returning `translate_result` is attributed by `tlb_hint` (load: `lrq_idx`; store: a TLB transaction table)

- **Source**: ADR 0043 §20 G-11 (+ G-11a)
- **Line**: 268
- **Mandate**: "(i) **`translate_req` and `translate_result` both gain `tlb_hint`** …; (ii) **load side:** `tlb_hint := lrq_idx` …; **no table, no back-pressure**; (iii) **store side:** a **store TLB transaction table** maps **`transaction id → the entry's CURRENT PSQ/ORB location`**, and **the table is what is updated on swap** … **size `2^n`, `n` a parameter, typical 3 or 4**; (iv) **table full ⇒ the requester schedules a RETRY** … a slot is **NOT freed on kill** … (v) **both paths allocate at issue (G-11a)**."
- **Key identifiers**: `tlb_hint`, `tlb_hint_id`, `lrq_idx`, `ps_idx`, `orb_idx`, `TLBTxnN` (`n` typical 3 or 4), `is_frag1`, `MaxFlowNum`, `ReqTagW`, `cflow_seq`, store TLB transaction table
- **Homes**:
  - `must:` `Block` §3.1 (both `translate_req` / `translate_result` rows gain the field), §2.1 (`ReqTagW` **unchanged** — the hint is off-tag), §2 (the `n` parameter), §7 (a table-full retry test **and** a swap-while-translate-outstanding test); `LSQv2_PhysicalStoreQueue` §1.3 / §2 (the table + its full-retry rule); `LSQv2_StoreUnit` §3.1 / §3.2 (issue side and the s1 pass identity); `LSQv2_LoadQueueReplay` §1.1 / §3.2 (`tlb_hint_id := lrq_idx`); `LSQv2_LoadUnit` §3.1 (the miss arm); `LSQv2_LSQParentCL` §3.4 (carrier (i) row — matched by `tlb_hint`, not by tag); `DTLBProbeCL_SubBlock_Spec.md` §1.1 / §1.6 [external]; ADR §14 G-7 (amended in part)
  - `should:` `LSQv2_LoadQueueRAR` §1/§2, `LSQv2_LoadQueueRAW` §1/§2, `LSQv2_StoreSetCL` §0, `LSQv2_VirtualStoreQueue` §3/§2
- **asserts**: `none`
- **Amended by**: §20 G-16 (the slot-free rule).
- **Check hint**: `Block` §3.1 — `translate_req` and `translate_result` rows both carry `tlb_hint`; `LSQv2_LoadQueueReplay` §3.2 — `tlb_hint_id` defined as `lrq_idx`.

## RC-A3-12 -- a zero-participation STORE uop completes vacuously, mirroring §15 R2's load rule

- **Source**: ADR 0043 §20 G-12
- **Line**: 269
- **Mandate**: "StoreUnit's **coalesce stage** … fires **`set_executed` with no cflows and no `write_addr`**, and **that same edge releases the full `nsLsElem` reservation** …; the three frontiers exclude it by reading **'with store bytes' as `psLsElem > 0`**."
- **Key identifiers**: `vl = 0`, `vstart ≥ vl`, `set_executed`, `psLsElem = 0` / `psLsElem > 0`, `sta_done`, `executed`, `drain`, `visibility`, `retire_ready`, `nsLsElem`
- **Homes**:
  - `must:` `LSQv2_StoreUnit` §3.1a / §3.3 (the vacuous-completion edge); `LSQv2_PhysicalStoreQueue` §3.0 (the credit release), §3.8 (the `drain` / `visibility` / `retire_ready` carve-outs, read as `psLsElem = 0`); `LSQv2_VirtualStoreQueue` §3.2 (retire); `Block` §0 and §7 (§15 R2's row gains its store half + a test), §6 (the store narrative); ADR §15 R2 (amended to cover the store side)
  - `should:` `LSQv2_LSQParentCL` §1/§3, `LSQv2_LoadQueueRAW` §7, `LSQv2_LoadQueueReplay` §0, `LSQv2_MergeBuffer` §6/§7, `LSQv2_StoreSetCL` §8, `LSQv2_VectorLSQ` §2, `LSQv2_VirtualLoadQueue` §1
- **asserts**: `none`
- **Amended by**: §20 G-21 (must RETIRE vacuously) and §20 G-22 (release transport).
- **Check hint**: `LSQv2_StoreUnit` §3.1a — grep `set_executed` with `psLsElem` = 0 / no `write_addr`.

## RC-A3-13 -- `vl`/`vstart` are INSTRUCTION-level on both the record and the execute port

- **Source**: ADR 0043 §20 G-13
- **Line**: 271
- **Mandate**: "`vl` and `vstart` are the **instruction-level CSR snapshot, identical for every sibling uop**, on the record (`ls_insts[rob_idx]` …) **and** on `execute_vec_load`/`execute_vec_store`. The uop's slice is derived from **`uop_idx`, which already rides the port**; one name, one meaning." The participation formula must intersect `[uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`.
- **Key identifiers**: `vl`, `vstart`, `vl_eff`, `uop_idx`, `ls_insts[rob_idx]`, `nsLsElem` (deliberately omitted from the record), `execute_vec_load`, `execute_vec_store`, `VLEN/EEW`
- **Homes**:
  - `must:` **every site that restates the participation formula** — `Block` §3.5(a) (`VecLSQUop` field comment — value KEPT, citation DELETED), `Block` `:367`/`:526`/`:624`/`:722`; `LSQv2_LoadUnit` §3.1a #1 and §1.1; `LSQv2_MergeBuffer` completion condition `:20/:47/:77/:90/:156/:190`; `LSQv2_VirtualLoadQueue` `:86/:123`; `LSQv2_VectorLSQ` `:83`; `LSQv2_StoreUnit` §3.2 (the `vl`/`vstart` enumeration); `LSQv2_LSQParentCL` W2; `LSQv2_TestbenchInjection` §3/§4/§5 (`:65/:67/:70` — drop *"pre-slices"*); `LSQv2_VectorLSQ` §2 / §3.1; `Block` §7 (two siblings identical `vl`/`vstart`, different `nsLsElem`)
  - `should:` `LSQv2_LoadQueueReplay` §2, `LSQv2_PhysicalStoreQueue` §0, `LSQv2_VirtualStoreQueue` §2, `ReadOperand_Block_Spec` §3.5 [external]
- **asserts**: `none`
- **__Deletes:__** the citation *"ADR §20: never a per-uop value; there is no decode pre-slice"* — fabricated, "must be **deleted, not kept**".
- **Not a dependent**: `LSQv2_LoadQueueRAR`.
- **Check hint**: `LSQv2_LoadUnit` §3.1a #1 — grep `uop_idx` inside `[vstart, min(vl, vl_eff)) ∩ mask`.

## RC-A3-14 -- the LRQ's `free_width` is a DRAIN RATE over a pending-free mask, not an accept cap

- **Source**: ADR 0043 §20 G-14
- **Line**: 273
- **Mandate**: "`LQSupport §2` gains **`state_free_mask`**, a pending set: a squash's frees are accepted into the mask at **full width** (≤ `LRQSize` in one call), and the drain pops **≤ `free_width` per cycle** until the mask is empty. `free_width` is therefore restated as … **a drain rate, not an accept bound**."
- **Key identifiers**: `state_free_mask`, `free_width` (= 4 XS), `free`, `alloc_width = MaxFlowNum`, `LRQSize`, `popcount`, `FL-2`, `require(size % freeWidth == 0)`
- **Homes**:
  - `must:` `LSQv2_LQSupport` §2 (the `state_free_mask` field), §1.1 (the `free` row re-typed as a drain rate), §3 (the drain step), §6 (the burst test — `LRQSize` entries drain over `⌈LRQSize / free_width⌉` cycles); `Block` §2 (the `free_width` row **plus** the `LRQSize % free_width = 0` constraint), §7 (the burst obligation); `LSQv2_LoadQueueReplay` §3.5 (cross-ref)
  - `should:` `DTLBProbeCL_SubBlock_Spec.md` §1, `LSQv2_LSQParentCL` §1/§3, `LSQv2_LoadQueueRAR` §4/§1, `LSQv2_LoadQueueRAW` §4/§1, `LSQv2_LoadUnit` §1/§3, `LSQv2_VectorLSQ` §2, `LSQv2_VirtualLoadQueue` §0, `LSQv2_VirtualStoreQueue` §7
- **asserts**: `none`
- **Check hint**: `Block` §2 `free_width` row — require the `LRQSize % free_width = 0` constraint on the same row.

## RC-A3-15 -- `create_vec_load.squashed` means "complete, but the value must not reach the PhysRegFile"; narrowed to case (ii)

- **Source**: ADR 0043 §20 G-15 (+ G-15a)
- **Line**: 278
- **Mandate**: "`squashed` is **redefined to cover both** — *'the uop completes; `fu_real_complete` and `sb_setReg` fire; `rf_write` does not.'*" — **(G-15a) NARROWED:** "`squashed` carries **case (ii) only**; case (i) keeps `isSquashed`, and where `create_vec_load` has already fired with `squashed = False` when the redirect lands, `isSquashed` is the filter."
- **Key identifiers**: `create_vec_load`, `squashed`, `isSquashed`, `fu_real_complete`, `sb_setReg`, `rf_write`, `ic_squash`, `seqnum`, `tid`, `dest_vec_reg`, `data`, `fault_info`, `vl_new`, `vstart`
- **Homes**:
  - `must:` `Block` §3.5(b) (the signature's `squashed` definition — and the split: which field owns which case), §7 (two cases, each firing completion edges and producing **no** `rf_write`); `LSQv2_MergeBuffer` §1/§3.4/§3.5 **and its `create_vec_load` port row** (add the field, state both cases); `WriteBack_Block_Spec` §3.4 [external — names `isSquashed` for case (i) and `squashed` for case (ii)]; ADR §17 `g-V6` (tombstone gains this carrier)
  - `should:` `IQ_Block_Spec` §2/§3, `LSQv2_LSQParentCL` §1/§2, `LSQv2_LoadQueueReplay` §1/§2, `LSQv2_LoadUnit` §1/§3, `LSQv2_StoreUnit` §1, `LSQv2_VectorLSQ` §1, `ReadOperand_Block_Spec` §1/§2
- **asserts**: `none`
- **Check hint**: `LSQv2_MergeBuffer` `create_vec_load` port row — must list `squashed` (a live arity defect independent of `g-V6`).

## RC-A3-16 -- a TLB transaction's identity outlives the kill: the slot is held until its response lands

- **Source**: ADR 0043 §20 G-16
- **Line**: 280
- **Mandate**: "the slot (store transaction table) and the identity (`lrq_idx`, load side) are **held until the response that used them has landed and been matched-and-dropped**; they are never recycled on kill alone."
- **Key identifiers**: `lrq_idx`, `tlb_hint`, `epoch`, transaction table slot, match-and-drop
- **Homes**:
  - `must:` `LSQv2_PhysicalStoreQueue` §1.3/§2 (the table's slot-free rule and its full-retry interaction); `LSQv2_LoadQueueReplay` §1.1/§3.5 (the `lrq_idx` hold); `LSQv2_StoreUnit` §3.1/§3.2 (the issue side); `LSQv2_LoadUnit` §3.1 **and §3.2 #4** (the issue side and the miss latch); `Block` §7 (a test that issues a translate, kills the pass, and asserts the response is **dropped**)
  - `should:` `DTLBProbeCL_SubBlock_Spec.md` §1, `LSQv2_LSQParentCL` §1/§3, `LSQv2_LoadQueueRAR` §1/§2, `LSQv2_LoadQueueRAW` §1/§2, `LSQv2_VirtualStoreQueue` §3
- **asserts**: `none`
- **__Supersedes:__** §20 G-11's "on consume AND on kill" slot-free form (declared WRONG).
- **Check hint**: `LSQv2_PhysicalStoreQueue` §2 — the slot-free rule must NOT list kill as a freeing event.

## RC-A3-17 -- `ls_insts[]`'s depth is its OWN parameter, `LsInstEntries`; two structures become explicit inputs

- **Source**: ADR 0043 §20 G-17
- **Line**: 275
- **Mandate**: "the depth is a **dedicated parameter with its own Block §2 row**, defaulting to **`ceil((VectorLsIqSize + NSQSize) / 2)`** … `VectorLsIqSize` is an **interface the LSQ requires of the IQ** … it is a **stall bound, never a capacity proof**, and it cannot corrupt."
- **Key identifiers**: `LsInstEntries`, `VectorLsIqSize`, `NSQSize` (= 16 = `MaxFlowNum`), `ls_insts_free`, `ls_insts[rob_idx]`, `popcount(valid)`, `IntIQSize`, `FloatIQSize`
- **Homes**:
  - `must:` `Block` §2 (the `LsInstEntries` row with the default expression, **plus the new `VectorLsIqSize` row, marked as sourced from the IQ**), §2.6 (`:177`/`:195`/`:240` — the three "open parameterization item" cells become the row's citation), §7 (a config-sweep test asserting the default expression, and a full-table stall case); `IQ_Block_Spec` §2.1 (`:52`) / §9 (`:1278`) [external]; `LSQv2_VectorLSQ` §1.2/§3.1 (the gate's owner-side statement, citing Block §2)
  - `should:` `LSQv2_LSQParentCL` §2/§1, `LSQv2_LoadQueueReplay` §6, `LSQv2_LoadUnit` §1/§2, `LSQv2_MergeBuffer` §1, `LSQv2_PhysicalStoreQueue` §7, `LSQv2_StoreUnit` §7, `LSQv2_VirtualLoadQueue` §7, `LSQv2_VirtualStoreQueue` §7
- **asserts**: `none`
- **Rejected**: `VLQSize + VSQSize`; `ceil((PSQSize + ORBSize)/8)`; leaving it an open parameterization item.
- **Check hint**: `Block` §2 — grep `LsInstEntries` and `VectorLsIqSize`; `Block` §2.6 `:177` — "open parameterization item" must be gone.

## RC-A3-18 -- the VSQ age key becomes an `(n+2)`-bit serial number; a stale target is never compared

- **Source**: ADR 0043 §20 G-18 (+ G-18a)
- **Line**: 282
- **Mandate**: "**(1) The key.** … extend it with **`e = 2` extra high bits** … ids form a **modulo-`2^m` sequence number with `m = n + e = 9`**. Ages compare by **sign of the subtraction** … **(2) The liveness gate** … **a reference is never compared unless its target is live** … a **stale target RESOLVES the dependency**." **(G-18a):** "the assert becomes **`surviving-reference span < VSQSize`**."
- **Key identifiers**: `n` (= 7), `e` (= 2), `m` (= 9), `VSQSize` (= 128), `VSQIdW`, `age_matrix`, `is_before`/`is_after`, `block_ref`, `ss_dep.sq_idx`, `allocated`, `2^(m−1) = 256`
- **Homes**:
  - `must:` `Block` §2 (the `VSQIdW` / age-key width row — `m = n + 2`), §0 (`is_before`/`is_after` restated as the sign-of-subtraction rule), §0 I19, §2 `VSQSize` tier row, §7 R4, §7 (two cases: a live-target compare orders correctly; a stale-target compare resolves instead of inverting); `LSQv2_VirtualStoreQueue` §1.3/§3.4 (the `age_matrix` export and its key form), §3.3b(iii) + §8 (**the re-scope**: all residual classes named, the RAR registration added, the liveness gate stated), §3.3 (R4's no-alias half); `LSQv2_LoadQueueReplay` §3.2 / `LSQv2_LoadQueueRAW` / `LSQv2_LoadUnit`'s `C_MA` path (the gate at the compare); `LSQv2_StoreSetCL` §3 (`ss_dep.sq_idx` — the gate); `LSQv2_LoadQueueRAW` §3.2 (the stale-target release arm) **and** §3.3 (the gate); `LSQv2_LoadQueueRAR` §3.3 (the registration's gate)
  - `should:` `DTLBProbeCL_SubBlock_Spec.md` §1, `LSQv2_PhysicalStoreQueue` §5
- **asserts**: `none` (hard assert re-based to `surviving-reference span < VSQSize`, but no `asserts:` clause is given)
- **__Supersedes:__** `[ring-distance-sizing]`'s half-ring premise; G-18a re-bases the hard assert.
- **Not a dependent**: `LSQv2_LSQParentCL` (its only hit is the substring `e = 2` inside `free = 20`).
- **Check hint**: `Block` §2 `VSQIdW` row — grep `n + 2` / `m = 9`; `LSQv2_VirtualStoreQueue` §3.3b(iii) — grep the liveness gate and the RAR registration.

## RC-A3-19 -- the transaction table's alloc edge is a direct StoreUnit→PSQ callee; the table's HOME is the PSQ

- **Source**: ADR 0043 §20 G-19
- **Line**: 284
- **Mandate**: "the table **stays in the PSQ**, and StoreUnit reaches it through **a new PSQ callee on the `write_addr` (W4) pattern** — allocate at s0, returning the id; the **match-and-drop free and the swap-relocate stay PSQ-internal** … so exactly **one** new edge is created."
- **Key identifiers**: `alloc_tlb_txn` (new callee), `write_addr` (W4), `state_psq[tid]`, `orb[j]`, `ORBSize`, `location` field, `MaxFlowNum`, s0
- **Homes**:
  - `must:` `LSQv2_PhysicalStoreQueue` **§1.1 (CalleeIfcCL — a callee is not declarable in §1.3, which is Outputs)** + §2 (the table **and its callee's signature**); `LSQv2_StoreUnit` §3.1 (the s0 alloc call and the returned id), §1.2/§3.2 (the callee's presence in the port list); `LSQv2_LSQParentCL` §1.2b (the W4-family row if one is needed to carry it); `Block` §3.1 (the callee's census row **only if it crosses the block boundary — it does not**); `Block` §7 (a callee test: alloc at s0, `write_addr` rewrites `location`, response match-and-drop frees)
  - `should:` (none named in the ruling)
- **asserts**: `none`
- **Check hint**: `LSQv2_PhysicalStoreQueue` §1.1 — grep the new callee name (on the `write_addr` pattern); must NOT be declared in §1.3.

## RC-A3-20 -- `epoch` is stamped on `translate_req` and echoed on `translate_result`

- **Source**: ADR 0043 §20 G-20
- **Line**: 286
- **Mandate**: "the requester stamps `epoch` on the in-flight entry at issue, the DTLB **echoes it unchanged**, and the entry's stored `xlate_epoch` is compared against it — a response issued in era N and returning after a TLBI that moved the entry to N+1 **mismatches and is rejected**." Width: "**RULED: leave it numeric-free** … same width on both ports … **off-tag** (`ReqTagW` unchanged), and monotone."
- **Key identifiers**: `epoch`, `xlate_epoch`, `tlb_hint`, `lrq_idx`, `s1_l`, `ReqTagW`, `TlbHintW`, `TLBTxnN`
- **Homes**:
  - `must:` `Block` §3.1 (both port rows gain `epoch` on the request side — the response already has it), §2 (the field's width — **config row with a contract and no number**), §7 (a test that a response issued pre-TLBI and returning post-TLBI is **rejected**); `DTLBProbeCL_SubBlock_Spec.md` §1.1 (request carries it) / §1.6 (response echoes it) [external]; `LSQv2_StoreUnit` §3.1/§3.2 (the stamp at issue and `xlate_epoch`'s compare); `LSQv2_LoadUnit` §3.1/§3.2 (the `s1_l` outcome); `LSQv2_PhysicalStoreQueue` §2/§3.9 (the stored `xlate_epoch` and the once-per-(cflow, epoch) fire); `LSQv2_LSQParentCL` §1.2a (the fan-out carries it)
  - `should:` `LSQv2_LoadQueueRAR` §1/§2, `LSQv2_LoadQueueRAW` §1/§2, `LSQv2_LoadQueueReplay` §1/§2, `LSQv2_VirtualStoreQueue` §3
- **asserts**: `none`
- **ADR-GAP:** `Block` §2's `epoch` width row is ruled numeric-free; no width token is checkable.
- **Check hint**: `Block` §3.1 — `translate_req` row must now carry `epoch`; `LSQv2_PhysicalStoreQueue` §3.9 — grep `once per (cflow, epoch)`.

## RC-A3-21 -- FREE/DEALLOC FOLLOWS RETIRE; no class reaches `1a` without a prior retire

- **Source**: ADR 0043 §20 G-21
- **Line**: 288
- **Mandate**: "FREE/DEALLOC **follows** RETIRE for every class; `VSQ §3.2`'s *'CAN pass'* note and `§3.3b(iii)(b)` are **re-scoped** to the truth … **§20 G-12's zero-participation store must RETIRE VACUOUSLY** … so that it too passes through the normal walk."
- **Key identifiers**: `1a`, `canWB`, `allocated`, `enq_alloc`, `entries[i].allocated`, link list, `allValid`, `has_exception`, `sc_failed`, `psLsElem > 0`, `sta_done`, retire pointer / dealloc pointer
- **Homes**:
  - `must:` `LSQv2_VirtualStoreQueue` §3.2 (the ordering note, re-scoped) and the third-exit bullet, §3.3b(iii)(b) and §8 (the residual class); `LSQv2_StoreUnit` §3.1a/§3.3 (the vacuous-completion edge — **gains the retire**); `LSQv2_PhysicalStoreQueue` §3.8 (the `psLsElem > 0` carve-outs), §3.5 (cursor eligibility `allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed)`); `Block` §0 and §7 (§15 R2's row gains its **store** half, plus a `vl = 0` / `vstart ≥ vl` store retires-and-frees-in-one-pass test); ADR §15 R2 (amended); ADR §20 G-12 (amended by this ruling); `LSQv2_LSQParentCL` §1.2b/§3.2 (the retire walk and frontier publication); `LSQv2_VectorLSQ` §2/§3.1
  - `should:` (none — `LSQv2_LoadQueueRAW`/`LSQv2_LoadQueueRAR`/`LSQv2_LoadQueueReplay`/`LSQv2_MergeBuffer`/`LSQv2_VirtualLoadQueue`/`DTLBProbeCL` are explicitly **NOT dependents**)
- **asserts**: `none`
- **__Deletes:__** the cancel-then-survive example (withdrawn — no rule re-sets `entries[i].allocated` after a cancel).
- **Check hint**: `LSQv2_VirtualStoreQueue` §3.2 — the *"CAN pass"* note must be re-scoped; grep `canWB` as `1a`'s gate.

## RC-A3-22 -- the zero-participation store's credit release rides the parent's fan-out row; the PSQ DECLARES ITSELF A LISTENER

- **Source**: ADR 0043 §20 G-22
- **Line**: 290
- **Mandate**: "`Parent W19` carries `uop_id = (vsq_id, uop_idx)`, and the PSQ reads `nsLsElem` from its **own** `nsLsElem_resv[vsq_id]` — so **`PSQ §1.1` declares the PSQ as a second listener of that row**, and no new port, no new producer and no timing change follow. The release still happens **at the coalesce edge**, as `G-12` ruled, not at the ROB head."
- **Key identifiers**: `W19`, `uop_id = (vsq_id, uop_idx)`, `nsLsElem_resv[vsq_id]`, `nsLsElem`, listener declaration, coalesce edge, existing callees (`reserve_credits`, `alloc_tlb_txn`, `write_addr`, `write_data`, `forward_query`, `set_can_wb`, `redirect_clean`, `mark_stale`)
- **Homes**:
  - `must:` `LSQv2_PhysicalStoreQueue` §1.1 (the listener declaration) and §3.0 (already states the route — now consistent); `LSQv2_LSQParentCL` §1.2b `W19` and §3.2 (the delivering row); `LSQv2_StoreUnit` §3.1a (the producing edge); `Block` §3.1 (only if the edge is census-listed); `Block` §7 (a test that a `vl = 0` store's credits return at the coalesce edge, not at retire)
  - `should:` (none — `LSQv2_LQSupport`, `LSQv2_LoadUnit`, `LSQv2_StoreSetCL`, `LSQv2_VectorLSQ`, `LSQv2_VirtualStoreQueue`, `WriteBack_Block_Spec` are explicitly **NOT dependents**)
- **asserts**: `none`
- **Check hint**: `LSQv2_PhysicalStoreQueue` §1.1 — grep a listener declaration naming `W19`; §1.1 must still list exactly the eight existing callees.

## RC-A3-23 -- the clear-at-admission doctrine (generalized from G-3)

- **Source**: ADR 0043 §20 G-23
- **Line**: 293
- **Mandate**: "**Every per-occupancy field — per VSQ id, per PSQ/ORB slot, per MergeBuffer slot, per StoreUnit record — is either written at the admission/alloc edge or cleared there.**" The five §2 column heads are renamed **`Set / cleared by`**; the VSQ carve grows 5 → 9 fields.
- **Key identifiers**: `executed`, `barrier_processed`, `fault`, `link_head`, `psLsElem_latched`, `data_only`, `amo_rec`, `enq_alloc`, `allocated`, `Set / cleared by`, `Written by (single writer)`, `Written when`
- **Homes**:
  - `must:` ADR §20 (this bullet); `LSQv2_VirtualStoreQueue` §2 (the four rows) and §3.1 (the carve), §6 (a two-occupant walk per field); `LSQv2_PhysicalStoreQueue` §2 (`psLsElem_latched`, `data_only`); `LSQv2_StoreUnit` §2 (`amo_rec`); `LSQv2_MergeBuffer` §2 (the slot fields); `Block` §0 (the doctrine as a set-wide invariant); `LSQv2_StoreSetCL` §2 and `LSQv2_VectorLSQ` §2 (the `Written when` heads this doctrine converts); the five §2 column heads renamed
  - `should:` (none — `LSQv2_LSQParentCL` and `LSQv2_LoadQueueReplay` are explicitly **NOT dependents**)
- **asserts**: `enq_alloc` => `barrier_processed`; `psLsElem_latched` => `clear`; `data_only` => `set`; !`Written by (single writer)`; !`Written when`
- **Rejected**: extending FREE/DEALLOC-clear.
- **Check hint**: `LSQv2_VirtualStoreQueue` §3.1 — grep 9 field names; every `§2` table in the five named files — the column head must read `Set / cleared by`.

## RC-A3-24 -- a ruling that introduces a field carries `asserts:`; Gate 4 greps them

- **Source**: ADR 0043 §20 G-24
- **Line**: 295
- **Mandate**: "any §20 ruling that introduces a field, a payload or a formula carries an **`asserts:`** clause of **co-occurrence predicates** … which **Gate 4** greps across the ruling's homes. Predicates are keyed on the **target** token, so a missing *producer* fails the same check as a missing consumer."
- **Key identifiers**: `asserts:`, `Homes`, Gate 4, `applied_form_census`, GATE 4, `field_idx`, `line_idx`, `execute_vec_load(`
- **Homes**:
  - `must:` ADR §20 (this bullet and every `asserts:` clause below it); `tools/diag/` (Gate 4); `Block` §7 (the gate's own acceptance assertion)
  - `should:` (none named)
- **asserts**: `asserts` => `Homes`; `applied_form_census` => `GATE 4`
- **Rejected**: extending Gate 3 to resolve `Homes:` to a section (still an open register item).
- **ADR-GAP:** retrospective coverage — field-introducing rulings earlier in this range carry no `asserts:` clause (see catalog-1).
- **Check hint**: `tools/diag/` — grep `GATE 4` / `applied_form_census`; `Block` §7 — grep the gate's acceptance assertion row.

## RC-A3-25 -- the ORB age-exchange is a STANDING rule, not something a new issue has to trigger

- **Source**: ADR 0043 §20 G-25
- **Line**: 297
- **Mandate**: "the exchange is **standing** — whenever the PSQ is full and the ORB's **oldest eligible** entry is older than the PSQ's youngest, they are exchanged, and the exchange is **atomic**: both free lists are unchanged by it, so **no free ORB slot and no external trigger are required**."
- **Key identifiers**: `promote-oldest`, `evict-youngest`, `PSQSize`, `ORBSize` (= `PSQSize/4`), `free_credits`, `cflow-resident`, `canWB`, `addrValid`, reader-guard, `test_orb.py`
- **Homes**:
  - `must:` ADR §13 (the liveness argument re-stated at the uop quantifier); `LSQv2_PhysicalStoreQueue` §3.6 (the standing rule + the proof), §0 and §6 (`test_orb.py` gains the straddling-head case); `Block` §7; `LSQv2_VirtualStoreQueue` §0 (R1-AMENDED consequence (d)) and §6 (the §13-liveness-invariant mapping row)
  - `should:` (none — `LSQv2_LSQParentCL` and `LSQv2_StoreUnit` are explicitly **NOT dependents**)
- **asserts**: `promote-oldest` => `standing`; `test_orb.py` => `straddl`
- **Rejected**: reserving one ORB slot; relaxing `cflow-resident`; `ORBSize ≥ MaxFlowNum` with no partial admission.
- **Check hint**: `LSQv2_PhysicalStoreQueue` §3.6 — grep "standing" and "atomic" with the proof; §6 — grep `test_orb.py` straddling-head case.

## RC-A3-26 -- the drain cursor SKIPS a deferred node; it never stalls on one

- **Source**: ADR 0043 §20 G-26
- **Line**: 299
- **Mandate**: "each cycle the cursor selects the **oldest VSQ id whose `canWB` holds and which has at least one PSQ-resident link node**, issues from that list, and **defers rather than blocks** on ORB-resident or stale/Nacked nodes — including passing over a VSQ whose resident set is empty." "Release is unchanged: `drained = link list empty ∧ ORB-empty`."
- **Key identifiers**: `canWB`, drain cursor, `evict-youngest`, `drained`, `test_drain.py`, `visibility` clause (a), `state_stores_to_wb`
- **Homes**:
  - `must:` `LSQv2_PhysicalStoreQueue` §3.5 (the skip rule + the ordering argument), §6 (`test_drain.py` gains a uop with a parked node and later resident nodes); `Block` §7
  - `should:` (none — `LSQv2_LSQParentCL` and `LSQv2_VirtualStoreQueue` are explicitly **NOT dependents**)
- **asserts**: `drain cursor` => `defer`; `test_drain.py` => `park`
- **Rejected**: stalling at the parked node.
- **Check hint**: `LSQv2_PhysicalStoreQueue` §3.5 — grep "defer" / "skip" with `canWB`; §6 — grep `test_drain.py` parked-node case.
