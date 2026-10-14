# B1 — CFLOW MODEL FIDELITY (unit B1)

- **Unit**: B1 (verification sub-agent) — READ-ONLY over the 15 `block_spec_cl/LSQv2_*.md` specs.
- **Authority source**: the four catalogs produced by this review's own authority-extraction units —
  `A1-ruling-catalog-adr-s1-s15.md`, `A2-ruling-catalog-adr-s16-s20a.md`,
  `A3-ruling-catalog-adr-s20-G1-G26.md`, `A4-ruling-catalog-adr-s20-G27-G49.md`.
  **Rulings were pulled verbatim from those catalogs; no ruling was re-derived from the ADR.**
- **Independence**: no pre-existing review/audit/verification output was opened other than A1–A4;
  no `status.md`; no `tools/diag/*_census.py`; nothing else under `docs/reviews/`.
- **Method**: per-ruling (not per-file). For each ruling: take `Homes:` from the catalog (floor, not
  ceiling), grep the live (unstruck) text of each home for the ruling's key identifiers, read the
  containing row/section, and judge PRESENT-AND-CORRECT / PRESENT-BUT-WRONG-ROW /
  PRESENT-BUT-STALE / PARTIAL / ABSENT. The deciding line is quoted for each verdict.
- **Rulings owned**: ADR §1 (RC-A1-01…05) · §6a (RC-A1-18/19/21) · §7 + §15 R4 (RC-A1-23/24/87) ·
  §7a (RC-A1-25) · §20 M4 (RC-A2-25) · §20 M5 (RC-A2-26, as scoped by RC-A3-09) ·
  §20 M6 (RC-A2-27) · §20 G-13 (RC-A3-13).

---

## 0. Bottom line

The cflow model is stated **faithfully and consistently** in every file that actually owns a piece of
it. All eight rulings are PRESENT-AND-CORRECT in their `must:` homes, with three exceptions, all
MINOR or NIT and none of which would make an implementer build the wrong thing:

- `LSQv2_VectorLSQ` does not carry §15 R4 at all (RC-A1-87 names `VectorLSQ §0`), and carries only
  the split *rule*, not the `banks = VLENB` / `bankaddr` geometry, of §1 (RC-A1-03 names it `must:`).
- `LSQv2_Block_Spec.md:19` still presents the OLD per-flow allocation model as an **unstruck**
  blockquote bullet (only a trailing `[SUPERSEDED …]` marker) — the one place in the set where the
  retired model is not struck.
- §20 G-13's `StoreUnit` text sits in §3.1a, not the catalog's named §3.2.

Clean results worth recording: zero live occurrences of the old per-flow allocation model anywhere
else; zero `UnalignQueue`/`uq`/`uq_pending`/`paddr2`/`memory_type2` live text; exactly one normative
producer of the cflow→element mapping; no `flow`-used-for-`cflow` confusion found; no
PRESENT-BUT-WRONG-ROW case found (notably `is_frag1` is correctly split LOAD-splice vs
STORE-line-index in every file that carries it).

---

## 1. Per-ruling table

### R1 — ADR §1: instruction → LMUL uops → flows (static) → cflows (runtime)

| ruling | home | verdict | deciding quote |
|---|---|---|---|
| RC-A1-01 hierarchy (`uopNum` / `numLsElem` / flow static, cflow runtime) | Block | PRESENT-AND-CORRECT | `LSQv2_Block_Spec.md:32` — "Flows are the **static** reservation unit (`nsLsElem` = the uop's flow count, I15); the **runtime** access unit is the cflow." |
| RC-A1-01 | VectorLSQ | PRESENT-AND-CORRECT | `LSQv2_VectorLSQ_SubBlock_Spec.md:24` — "the uop → flows → **cflows** computation (line-membership coalescing, bank-conflict splits, per-cflow PSQ/LRQ …)" |
| RC-A1-01 | StoreUnit | PRESENT-AND-CORRECT | `LSQv2_StoreUnit_SubBlock_Spec.md:123` — "compute the uop's **active flows** … then **coalesce by line membership** into cflows" |
| RC-A1-01 | LoadUnit | PRESENT-AND-CORRECT | `LSQv2_LoadUnit_SubBlock_Spec.md:11` — "The cflow — not the flow — is the runtime access unit on BOTH sides" |
| RC-A1-01 | Parent (should) | PRESENT-AND-CORRECT | `LSQv2_LSQParentCL_SubBlock_Spec.md:55` — W2 carries `execute_vec_load(… uop_idx, …)` |
| RC-A1-02 coalesce by line membership | VectorLSQ | PRESENT-AND-CORRECT | `:114` — "Vector-STA computes the uop's cflows (**line-membership coalescing**; bank conflicts split into new cflows; worst case = the flow count)" |
| RC-A1-02 | StoreUnit | PRESENT-AND-CORRECT | `:123` — "**coalesce by line membership** into cflows: all active element bytes of the uop falling into ONE 64 B line form one cflow" |
| RC-A1-02 | Block (should) | PRESENT-AND-CORRECT | `:33` — "coalescing is by **line membership**, not address contiguity" |
| RC-A1-03 bank geometry (banks = VLENB, 1 beat/cflow, conflict splits) | Block | PRESENT-AND-CORRECT | `:33` — "Banks = `VLENB` always (16/32/64 at VLEN=128/256/512); … per-byte `bankaddr = log2(64/VLENB)` bits … **One dcache beat per cflow.**" |
| RC-A1-03 | PSQ | PRESENT-AND-CORRECT | `:15` — "**ADR 0043 §1 (bank geometry):** a PSQ entry's data buffer is **VLEN-sized**; buffer byte *n* is hard-aligned to dcache bank *n*; banks = `VLENB` always" |
| RC-A1-03 | VectorLSQ | **PARTIAL** (split rule yes, geometry no) | `:114` (split rule) and `:169` "**Cflow formation is not here** … bank-conflict splits … belong" to Block §0/StoreUnit §3.1a — file has **0** `bankaddr` hits and its 6 `VLENB` hits are all `VLENB/8` whole-chunk flow counts |
| RC-A1-03 | MergeBuffer (should) | PRESENT-AND-CORRECT | `:12` — "one slot per in-flight vector load uop … **reverse bank map**"; `:132` "the beat is a `VLENB`-wide + byte-key-set payload" |
| RC-A1-03 | LoadUnit (should) | PRESENT-AND-CORRECT | `:72` — "`data` is the **`VLENB`-wide cflow beat** (one byte per dcache bank; …) and `bank_map` is the **per-byte bank-address key set**" |
| RC-A1-03 | StoreUnit (should) | PRESENT-AND-CORRECT | `:305` — "one beat carries up to `VLENB` bytes (one per bank), **bank-scattered**" |
| RC-A1-04 load-side mirror + reverse bank map | LoadUnit | PRESENT-AND-CORRECT | `:117` — "**One translation + one dcache beat per cflow; a 64 B line never crosses a 4 K page**" |
| RC-A1-04 | MergeBuffer | PRESENT-AND-CORRECT | `:48` — "cflow return beat … `(mb_index, rob_idx, uop_idx, entry_id, byte-key set from the reverse bank map, data)`" |
| RC-A1-04 | VectorLSQ | PRESENT-AND-CORRECT | `:107` — "Vector-LDU coalesces the uop's active flows into cflows … the return beat scatters into the MergeBuffer slot via the reverse bank map" |
| RC-A1-04 | Block (should) | PRESENT-AND-CORRECT | `:33` — "Symmetric on the load side: Vector-LDU coalesces … and the return beat scatters to the MergeBuffer via the reverse bank_mapping" |
| RC-A1-05 `execute_vec_*` carries base_vaddr/stride/idx/vma_mask | LoadUnit | PRESENT-AND-CORRECT | `:16` — "the vector execute ports carry the full address-operand set (`execute_vec_load(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN], …)` … read by **ReadOperand (Phase A)**" |
| RC-A1-05 | StoreUnit | PRESENT-AND-CORRECT | `:16` — "`execute_vec_store` carries `base_vaddr`, `stride` (signed, STRIDED), `idx_operand[≤VLEN bits]` (INDEXED, one register slice), `vma_mask[VLEN bits]`" |
| RC-A1-05 | VectorLSQ | PRESENT-AND-CORRECT | `:47` — `execute_vec_load` payload row, identical field set |
| RC-A1-05 | Block | PRESENT-AND-CORRECT | `:279` — "`execute_vec_load`/`execute_vec_store` carry `(base_vaddr, stride, idx_operand, vma_mask[, old_vd])` (Q-2/B-6)" |
| RC-A1-05 replay from LRQ-stored address | LoadUnit | PRESENT-AND-CORRECT | `:16` — "**A LIVE-ENTRY replay re-translates and re-queries from its LRQ entry's stored resolved address (VA + line + bank map)** — the operand group is never re-read." |

### R2 — ADR §6a: VLQ per-uop ledger / LRQ per-cflow / MDP gates per-uop

| ruling | home | verdict | deciding quote |
|---|---|---|---|
| RC-A1-18 VLQ = per-UOP ledger | VLQ | PRESENT-AND-CORRECT | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:10` — "**ONE entry per load uop** at dispatch (a scalar load = 1 uop = 1 entry), allocated in program order … freed at **uop completion**" |
| RC-A1-18 (per-flow range reservation retired) | VLQ | PRESENT-AND-CORRECT (retired, struck) | `:14` — "[**SUPERSEDED:** the per-flow range reservation (`num_ls_elem` consecutive entries) … whole-range marking …]" |
| RC-A1-18 | Block | PRESENT-AND-CORRECT | `:172` — "**ONE entry per load uop** (scalar = 1 uop = 1 entry; per-flow ranges superseded — ADR 0043 §6a)" |
| RC-A1-18 | LoadUnit / Parent (should) | PRESENT-AND-CORRECT | `LoadUnit:77` — "VLQ `mark_committed` … one `(lq_idx, rob_idx)` pair per completing load uop"; `Parent:59` — "the per-flow `mark_range_committed(start, num)` is superseded" |
| RC-A1-19 LRQ = per-CFLOW physical structure | LRQ | PRESENT-AND-CORRECT | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:11` — "**EVERY load cflow — scalar or vector — allocates ONE LRQ entry at generation**, frees it at completion, out of order; a replayed cflow reuses the SAME entry" |
| RC-A1-19 | Block §2 param (LRQ independent) | PRESENT-AND-CORRECT | `:75` — "`LRQSize` is an independent throughput parameter (the `LRQSize == VLQSize` tie is superseded)" |
| RC-A1-19 | LoadUnit | PRESENT-AND-CORRECT | `:25` — "every load cflow — scalar or vector — allocates ONE LRQ entry at **generation** … **LRQ-full stalls cflow generation at the source**" |
| RC-A1-19 | RAR | PRESENT-AND-CORRECT | `LSQv2_LoadQueueRAR_SubBlock_Spec.md:16` — "RAR registration **rides the LRQ entry** — every load cflow (scalar = 1 flow = 1 cflow = 1 LRQ entry) registers ONE line-granular entry" |
| RC-A1-19 | Parent (should) | PRESENT-AND-CORRECT | `:60` — W6a "`generation_alloc` — **One LRQ entry per load cflow at generation**" |
| RC-A1-21 MDP/order fences per-uop | LoadUnit | PRESENT-AND-CORRECT | `:140` — "**Ordering gate — PER-UOP** … the coalesce stage holds the whole uop's cflow generation on a gate hit" |
| RC-A1-21 | StoreSetCL | PRESENT-AND-CORRECT | `:76` — "at most one live entry per `vsq_id` (per-uop: two sibling uops of one vector instruction are two VSQ ids …)" |
| RC-A1-21 | Parent | PRESENT-AND-CORRECT | `:53` — W3 "RAR `alloc_and_query` (one per in-flight load **cflow** …); RAW `register` (per cflow …)" |
| RC-A1-21 | Block / VectorLSQ (should) | PRESENT-AND-CORRECT | `Block:143` region / `VectorLSQ:152` — "cflow generation is gated downstream by the LRQ `free_count`/credit admission at the STA/LDU" |

### R3 — ADR §7 + §15 R4: one address per entry; cross-line scalar store = TWO cflows; UQ deleted; nsLsElem = 2

| ruling | home | verdict | deciding quote |
|---|---|---|---|
| RC-A1-23 one address per entry | Block | PRESENT-AND-CORRECT | `:57` — "Each cflow carries **its own line PA + its own `memoryType`** — so the high side is a first-class PSQ entry" |
| RC-A1-23 | PSQ | PRESENT-AND-CORRECT | `:108` — "`vaddr`, `paddr` … **this cflow's own line PA** (the `paddr2` second-fragment field is superseded). **There is no second-PA field and no UnalignQueue**" |
| RC-A1-23 | StoreUnit | PRESENT-AND-CORRECT | `:174` heading — "Scalar misaligned store — in-line native / cross-line = TWO cflows (ADR 0043 §7 + ADR §15 **R4**; supersedes ADR 0005's in-entry `paddr2` AND the UnalignQueue)" |
| RC-A1-24 vector unaligned RAISES | LoadUnit | PRESENT-AND-CORRECT | `:127` — "**Vector unaligned raises** … a vector element/flow whose address is not naturally aligned to its EEW raises address-misaligned" |
| RC-A1-24 | StoreUnit | PRESENT-AND-CORRECT | `:117` — "**Vector misaligned:** a vector element/flow whose address is not naturally aligned to its EEW → **`FaultInfo(addr_misaligned)`** — no split, no UnalignQueue, no second translate" |
| RC-A1-24 | Block | PRESENT-AND-CORRECT | `:107` — "Vector unaligned / misaligned support | Raises at s0 (ADR 0043 §7)" |
| RC-A1-87 R4: two cflows, UQ deleted, nsLsElem = 2 | Block | PRESENT-AND-CORRECT | `:57` — "**Cross-line scalar store (two cflows — ADR §15 R4; no UnalignQueue)** … the **UnalignQueue is DELETED**" |
| RC-A1-87 | StoreUnit | PRESENT-AND-CORRECT | `:177` — "**Line-crossing — TWO ORDINARY CFLOWS (ADR §15 R4; the UnalignQueue is DELETED):** the pass derives **both line addresses from the one EA + size at s0** and produces **two cflow slots**" |
| RC-A1-87 | PSQ | PRESENT-AND-CORRECT | `:298` — "**There is NO UnalignQueue (ADR §15 R4 — it is DELETED).** A **cross-line scalar store is two ordinary cflows** under one VSQ entry, each with its own PA + `memoryType`" |
| RC-A1-87 | Parent | PRESENT-AND-CORRECT | `:250` — "**No UnalignQueue, and no cross-line store special case (ADR §15 R4 — the UQ is DELETED):** a scalar store crossing a 64 B line is **two ordinary cflows under one VSQ entry**" |
| RC-A1-87 | VSQ | PRESENT-AND-CORRECT | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:278` — "**ADR §15 R4** — a cross-line scalar store is TWO cflows (the UnalignQueue is deleted); **`nsLsElem = 2` for every scalar store**" |
| RC-A1-87 | LoadUnit | PRESENT-AND-CORRECT | `:180` — "**The store side has no analogue at all under R4:** a cross-line **scalar store** is **two ordinary cflows with two PSQ entries** … the UnalignQueue / high-side `is_frag1` translate pass / `xhold` pending half are **deleted**" |
| RC-A1-87 | StoreSetCL | PRESENT (partial form — carries the credit consequence, not the cflow form) | `LSQv2_StoreSetCL_SubBlock_Spec.md:169` — "The scalar store's static credit count is **2** (ADR §15 …)" — no "two cflows / UQ deleted" sentence in the file |
| RC-A1-87 | **VectorLSQ §0** | **ABSENT** | `LSQv2_VectorLSQ_SubBlock_Spec.md` has **0** hits for `R4`, `UnalignQueue`, `cross-line`, `is_frag1` |
| RC-A1-23/87 `nsLsElem = 2` for scalars | Block | PRESENT-AND-CORRECT | `:37` — "a scalar **store** = **2** — the cross-line worst case … a scalar **load** = **1**" |
| RC-A1-23/87 | StoreUnit | PRESENT-AND-CORRECT | `:113` — "the **static `nsLsElem = 2`** it will place in the `write_addr` calls"; `:136` — "**For a SCALAR store the released amount is `2 − psLsElem`**" |
| RC-A1-23/87 | Parent | PRESENT-AND-CORRECT | `:198` — "**2-credit** reservation (`nsLsElem = 2` — ADR §15 R4's cross-line worst case …)" — **the ADR's recorded half-applied instance (§3.6 saying "1-credit") is NOT present** |
| RC-A1-23/87 | TestbenchInjection | PRESENT-AND-CORRECT | `:82` — "**Scalar `nsLsElem = 2`** … aligned ⇒ `−2 / +1` at STA / `+1` at drain; line-crossing ⇒ `−2 / 0` at STA / `+1 / +1` per cflow" |

### R4 — ADR §7a: `nsLsElem` / `psLsElem` naming switch

| ruling | home | verdict | deciding quote |
|---|---|---|---|
| RC-A1-25 | Block | PRESENT-AND-CORRECT | `:37`/`:38` — "`nsLsElem` | **Non-scheduling** count (ADR 0043 §7a) … `psLsElem` | **Post-scheduling** count (ADR 0043 §7a): the actual allocated PSQ entry count — the cflow count — known at STA" |
| RC-A1-25 | PSQ | PRESENT-AND-CORRECT | `:41` — `write_addr` payload `(tid, vsq_id, nsLsElem, slot: (…))`; `:81` — "`sta_nsLsElem[vsq_id]`" |
| RC-A1-25 | StoreUnit | PRESENT-AND-CORRECT | `:136` — "the credit release `nsLsElem − psLsElem` fires once, on the first call of the uop's run" |
| RC-A1-25 | Parent | PRESENT-AND-CORRECT | `:58` — W4 `write_addr` payload carries `nsLsElem` |
| RC-A1-25 | LQSupport | PRESENT-AND-CORRECT | `:153` — "STA-time **per-cflow** allocation — one `do_allocate(1)` per `write_…`" (file carries 5 `nsLsElem` / 6 `psLsElem`) |
| RC-A1-25 | VectorLSQ / StoreSetCL (should) | PRESENT-AND-CORRECT | `VectorLSQ:83`/`StoreSetCL:169` |
| RC-A1-25 `numLsElem` survives only as gloss | all 15 | PRESENT-AND-CORRECT | only 5 hits set-wide: `Block:11` (struck), `Block:19` (**unstruck** — see F-3), `Block:37` (gloss "XS's `numLsElem` repurposed"), `TB:71` (retired-range gloss) |

### R5 — ADR §20 M4: both vector execute ports carry the SHAPE TUPLE incl. `field_idx`, `chunk_idx`

| ruling | home | verdict | deciding quote |
|---|---|---|---|
| RC-A2-25 | Block §3.5(a) | PRESENT-AND-CORRECT | `:382` — "**Both ports also carry the uop SHAPE — `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)` — added by ADR 0043 §20 M4**" (the earlier store-only form is struck in the same line) |
| RC-A2-25 | Block §3.5(a) port rows | PRESENT-AND-CORRECT | `:377` / `:378` — `execute_vec_load` and `execute_vec_store` both list `… nsLsElem, **field_idx, chunk_idx**, cluster_id, iq_local_id` |
| RC-A2-25 | LoadUnit §1.1 | PRESENT-AND-CORRECT | `:59` — "`… nsLsElem, **field_idx, chunk_idx**, cluster_id, iq_local_id)` … **`field_idx` = SEGMENT's per-uop field-group ordinal and `chunk_idx` = the chunking modes' per-uop chunk ordinal**" |
| RC-A2-25 | StoreUnit §1.1 | PRESENT-AND-CORRECT | `:54` — "`(… **vecMode, eew, nf, vl, vstart, nsLsElem**, **field_idx, chunk_idx**, cluster_id, iq_local_id)` … **ADR §20 M4 — the SHAPE fields ride this port**" |
| RC-A2-25 | VectorLSQ §1.1 | PRESENT-AND-CORRECT | `:47` — `execute_vec_load` row carries the same 8-field group; `:55` `alloc_slot` row carries `vl, vstart, vecMode, …` |
| RC-A2-25 | Parent (should) | PRESENT-AND-CORRECT | `:55` — W2 `execute_vec_load(… nsLsElem, **field_idx, chunk_idx**, …)` |
| RC-A2-25 | TestbenchInjection (dependent) | PRESENT-AND-CORRECT | `:67` — "the shape fields `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)` ride **both** vector execute ports" |
| RC-A2-25 asserts | LoadUnit / StoreUnit | PRESENT-AND-CORRECT | `LoadUnit:116` participation formula; `StoreUnit:136` "`nsLsElem − psLsElem`" |

### R6 — ADR §20 M5: the dead store-side `is_frag1` bit is a LINE INDEX (0 low / 1 high); `idx` unchanged

| ruling | home | verdict | deciding quote |
|---|---|---|---|
| RC-A2-26 | StoreUnit §1.2 `translate_req` row | PRESENT-AND-CORRECT | `:66` — "**`is_frag1` = the cross-line LINE INDEX** (ADR §20 M5: `0` ⇒ low line, `1` ⇒ high line; a single-line access presents `0`) — `idx` stays **the VSQ id** and is therefore **identical** for a cross-line pair's two requests" |
| RC-A2-26 | StoreUnit §3.1 #2b / §3.6 #2 | PRESENT-AND-CORRECT | `:116` — "sharing the **SAME `idx` (the VSQ id)** and distinguished by the **`is_frag1` LINE INDEX** (ADR §20 M5; `g-cc-split` RULED, §3.6)" |
| RC-A2-26 | Block §2.1 (`g-frag1` row) | PRESENT-AND-CORRECT | `:145` — "**M5 — the store side USES the bit it kept: on a store `translate_req` it is the cross-line LINE INDEX (ADR 0043 §20 M5)**"; `:718` — "`0` = low, `1` = high" |
| RC-A2-26 | PSQ §1.3/§2/§3.9/§5/§6/§7 | PRESENT-AND-CORRECT (as re-scoped by RC-A3-09 / G-31) | `:346` — "**the store DRAIN presents `is_frag1 = 0`** (on a store `translate_req` the bit is the cross-line line index)"; `:122` — `~~line_idx~~` struck row "(ADR §20 G-31)" |
| RC-A2-26 | Parent §W4a | PRESENT-AND-CORRECT | `:40` — `alloc_tlb_txn` "`(tid, vsq_id, is_frag1)` → the allocated `tlb_txn` slot id (the `tlb_hint`)" |
| RC-A2-26 | LoadUnit (should) | PRESENT-AND-CORRECT — **correct row, correct side split** | `:21` — "the store side **does** set it, as the **cross-line LINE INDEX** on a store **`translate_req`** (`0` = low line, `1` = high line …) … The **load** side keeps its two-pass splice and therefore keeps `is_frag1` as a *fragment*" |
| RC-A2-26 | RAW (should) | PRESENT-AND-CORRECT | `LSQv2_LoadQueueRAW_SubBlock_Spec.md:210` — "`g-frag1` — KEEP the store-side `is_frag1` bit in `ReqTagW` (**NORMATIVE HOME = Block §2.1**)" |
| RC-A2-26 §16 `g-cc-split` contradiction | — | RESOLVED IN THE SPECS (no finding) | no spec retains "`is_frag1 = 0` + distinct `idx`"; StoreUnit `:308` — "`[g-cc-split]` — CLOSED … **with the tag discriminator CORRECTED by ADR §20 M5**" |

### R7 — ADR §20 M6: `write_addr` delivers ONE cflow per call; bound = storeAddrPorts + VStoreAddrPorts

| ruling | home | verdict | deciding quote |
|---|---|---|---|
| RC-A2-27 | PSQ §1.1 (authoritative callee) | PRESENT-AND-CORRECT | `:41` — "`write_addr` … `(tid, vsq_id, nsLsElem, slot: (vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, nack, cbo_class, is_sc))` → the allocated entry id"; `:152` — "**One call, one cflow — the interface form (ADR §20 M6).** `write_addr` is a **PER-CFLOW**" |
| RC-A2-27 | StoreUnit §1.2 caller row | PRESENT-AND-CORRECT | `:68` — "PSQ §1 payload — **one cflow slot per call** (ADR §20 M6), **adopted verbatim from the callee (PSQ §1.1, which is authoritative …)**" |
| RC-A2-27 | StoreUnit §3.1a / §3.2 #1a | PRESENT-AND-CORRECT | `:136` — "**ONE SLOT PER CALL** (§3.1a; ADR §20 M6 — `psLsElem` calls in all, one cflow each, bound `≤ storeAddrPorts + VStoreAddrPorts` calls/cycle)" |
| RC-A2-27 | Parent §1.2b W4 | PRESENT-AND-CORRECT | `:58` — "PSQ `write_addr` — a **per-cflow call: ONE slot per call**, `(tid, vsq_id, nsLsElem, slot: (…))`" |
| RC-A2-27 | Block §0 | PRESENT-AND-CORRECT | `:39` — "`write_addr` is a **per-cflow** call (ADR §20 M6 — one slot per call, `≤ storeAddrPorts + VStoreAddrPorts` calls/cycle)" |
| RC-A2-27 | Block §8 (M6 ledger row) | PRESENT-AND-CORRECT | `:790` — "**M6 — `write_addr` delivers ONE cflow per call** (per-cflow form, `≤ storeAddrPorts + VStoreAddrPorts` calls/cycle …)" |
| RC-A2-27 | LQSupport §1.1/§6 | PRESENT-AND-CORRECT | `:153` — "one `do_allocate(1)` per `write_…`" |
| RC-A2-27 (a) release fires once | StoreUnit / PSQ | PRESENT-AND-CORRECT | `StoreUnit:136` — "The credit release `nsLsElem − psLsElem` fires once, on the first call of the uop's run" |
| RC-A2-27 supersession of `PSQ:122 [g-5-adjacent]` | PSQ | PRESENT-AND-CORRECT | `:154` — "**Slot bound — superseded by the per-cflow ruling (§20 M6).** ~~The `slots` payload is bounded by `psLsElem ≤ MaxFlowNum` …~~ **STRUCK**" |

### R8 — ADR §20 G-13: `vl`/`vstart` are INSTRUCTION-level on both the record and the execute port

| ruling | home | verdict | deciding quote |
|---|---|---|---|
| RC-A3-13 | Block §3.5(a) `VecLSQUop` comment | PRESENT-AND-CORRECT (value KEPT, fabricated citation absent) | `:338` — "`vl, vstart: int  # … the INSTRUCTION's decode-time CSR snapshot, identical for every sibling uop: instruction-level, never a per-uop value, never a decode-time per-uop pre-slice (the uop's own slice is derived from `uop_idx`, which rides the port — one name, one meaning)`" — **no "ADR §20:" citation is attached**, so RC-A3-13's `__Deletes:__` obligation is met |
| RC-A3-13 | Block §7 test row | PRESENT-AND-CORRECT | `:584` — "**G-13 / `vl`/`vstart` are INSTRUCTION-level (ADR §20):** two sibling uops of ONE instruction present **identical** `vl`/`vstart` … while presenting **different** `nsLsElem`" |
| RC-A3-13 | Block `:35` / `:552` / `:688` / `:720` | PRESENT-AND-CORRECT | all four carry the third term `[uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))` |
| RC-A3-13 | LoadUnit §3.1a #1 / §1.1 | PRESENT-AND-CORRECT | `:116` — "`vl` and `vstart` in that group are the INSTRUCTION-level CSR snapshot, identical for every sibling uop (ADR §20 G-13 …). Participation = `[vstart, min(vl, vl_eff)) ∩ mask ∩ [uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`" |
| RC-A3-13 | MergeBuffer `:77` / `:90` / `:106` / `:152` / `:199` | PRESENT-AND-CORRECT | `:77` — "**Participation (normative):** element `e` **participates** iff `vstart ≤ e < min(vl, vl_eff)` AND `mask[e]` AND `[uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))` — **the third term is the uop's own element range (ADR §20 G-13)**" |
| RC-A3-13 | VLQ `:88` | PRESENT-AND-CORRECT | `:88` — "participating = `[vstart, min(vl, vl_eff)) ∩ mask ∩ [uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`" |
| RC-A3-13 | VectorLSQ `:83` / §2 / §3.1 | PRESENT-AND-CORRECT | `:83` — "**Participation is applied at cflow formation**" with the same three-term window; `:70` record carries the instruction-level `vl, vstart` |
| RC-A3-13 | **StoreUnit (catalog names §3.2; text is in §3.1a)** | **PRESENT-AND-CORRECT, wrong section vs catalog** | `:123` — "with the uop's own element range `[uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))` as the third term of that bound — `vl`/`vstart` are the INSTRUCTION-level CSR snapshot, identical for every sibling uop (ADR §20 G-13) … participation is `[vstart, min(vl, vl_eff)) ∩ mask ∩ [uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`, the store twin of LoadUnit §3.1a #1" |
| RC-A3-13 | Parent W2 | PRESENT-AND-CORRECT | `:55` — W2 carries `vl, vstart` on `execute_vec_load` |
| RC-A3-13 | TestbenchInjection §3 (`:65`/`:67`/`:70`) | PRESENT-AND-CORRECT | `:65` — "the **instruction-level `vl`/`vstart` pair — ONE decode-time CSR snapshot for the whole instruction, IDENTICAL on every sibling uop (ADR §20 G-13: the stub emits no per-uop `vl`/`vstart` pre-slice …)**" |
| RC-A3-13 | RAR (explicit NOT a dependent) | correctly absent | no `VLEN/EEW` participation term in RAR — consistent |

---

## 2. Coherence checks

### 2.1 Is the `flow` vs `cflow` distinction stated identically everywhere?

Yes. `flow` is used set-wide only in its static sense (one element access; the unit `nsLsElem`
counts) and `cflow` only in its runtime sense (one line-coalesced access = one translate, one dcache
beat, one PSQ/LRQ entry). The canonical definition is single-homed at `LSQv2_Block_Spec.md:32-33`
(the `Flow` and `Cflow (coalesced flow)` rows of §0) and every other file's `flow` usage defers to
it. `LSQv2_LoadUnit_SubBlock_Spec.md:11` states the boundary in one sentence ("The cflow — not the
flow — is the runtime access unit on BOTH sides").

A bare-word sweep (`(^|[^A-Za-z_-])flow([^A-Za-z_-]|$)` excluding `cflow`) returned 17 hits; all 17
are legitimate static-flow usages (element addressing, `flowNum`, `MaxFlowNum`, flow counts).

**No place was found where `flow` is used where `cflow` is meant.** Zero findings.

### 2.2 Does any spec still contain a LIVE (unstruck) description of the OLD per-flow allocation model?

Sweep of `UnalignQueue`, `uq_pending`, `paddr2`, `memory_type2`, `numLsElem`, `born-vec_inactive`,
`marker bundle`, `per-flow PSQ slot`, `flowNum`, `per-flow`, `atomic range reservation`,
`vec_inactive`:

| file:line | token | struck? | verdict |
|---|---|---|---|
| `LSQv2_Block_Spec.md:11` | `per-flow vector allocation (numLsElem = flowNum)` | **Y** (`~~…~~`) | clean |
| **`LSQv2_Block_Spec.md:19`** | **`One LSQ entry per flow; numLsElem = flowNum (R5/V5)` … "Deliberate deviation … do not 'fix' back."** | **N** — only a trailing `[SUPERSEDED by ADR 0043 §2/§6a: …]` marker | **F-3 (MINOR)** |
| `LSQv2_Block_Spec.md:62` | `~~Range~~` (per-flow ranges) | Y | clean |
| `LSQv2_Block_Spec.md:166` | per-flow byte masks | Y | clean |
| `LSQv2_Block_Spec.md:738` | per-flow range reservation + whole-range marking | N, but it is the "Superseded v2-draft mechanisms (struck at Gate 2) … **do not re-introduce**" list — the sentence's object is the retirement | clean |
| `LSQv2_LSQParentCL_SubBlock_Spec.md:14` | `per-flow allocation; atomic range reservation; redirect cancels whole ranges` | **Y** | clean |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:132` | `cross`/`paddr2`/`memory_type2`, `uq_pending` | **Y** | clean |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:214` | `~~vec_inactive~~` | **Y** | clean |
| `LSQv2_VectorLSQ_SubBlock_Spec.md:102` | born-`vec_inactive` | N, but the sentence is "**Masked-off/skipped flows allocate nothing** (supersedes the prior born-`vec_inactive` rule)" | clean |
| `LSQv2_VectorLSQ_SubBlock_Spec.md:198` | per-flow load/store flow loops | N — it is the "Superseded v2-draft mechanisms (struck at Gate 2 … do not re-introduce)" list | clean |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:14`, `:35`, `:201` | per-flow range reservation / whole-range marking / `mark_range_committed` | **Y** (`:35` struck row; `:14` `[SUPERSEDED:]`; `:201` retirement record) | clean |
| `LSQv2_LoadUnit_SubBlock_Spec.md:283`, `LSQv2_MergeBuffer_SubBlock_Spec.md:179` | per-flow `vec_flow` transport; whole-range | N — both are the "Retired/Superseded v2-draft mechanisms … do not re-introduce" lists | clean |
| `LSQv2_StoreUnit_SubBlock_Spec.md:168`, `:258` | V12's per-flow delivery | N — both state it is superseded ("supersedes V12's per-flow delivery") | clean |

`born-vec_inactive`, `marker bundle`, `per-flow PSQ slot`, `numLsElem = flowNum` as a live mandate:
**only `LSQv2_Block_Spec.md:19`** (F-3).

### 2.3 Is there more than one home that NORMATIVELY defines the cflow→element mapping?

**No — exactly one producer.** Chain of custody:

- Producer: `LSQv2_StoreUnit_SubBlock_Spec.md:127` — "**The compute's owner — and the map's ([g-15], RULED — ADR §16; this section is the NORMATIVE HOME).** The STA **is** the element→cflow map builder."
- Block-level ratification: `LSQv2_Block_Spec.md:445` (§4 row 12) — "**Vector-STA cflow computation + the element→cflow map (ADR 0043 §1/§8; the map builder is THIS block's STA — ADR §16 `g-15`, not the VectorLSQ record, §4 row 13)**".
- Explicit non-producer: `LSQv2_Block_Spec.md:446` (§4 row 13) — "**NOT the cflow computation, and NOT the element→cflow map builder (ADR §16 `g-15` — the map's owner is the StoreUnit STA, not this record)**"; reinforced at `LSQv2_VectorLSQ_SubBlock_Spec.md:129` and `:169`.
- Storage (not a second producer): `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:110` / `LSQv2_StoreUnit_SubBlock_Spec.md:128` — the map is decomposed **per PSQ/ORB entry** into that entry's data buffer.
- Load-side twin: `LSQv2_LoadUnit_SubBlock_Spec.md:114-119` (§3.1a) — the LDU coalesce stage; attributed at `LSQv2_Block_Spec.md:444` (§4 row 11).
- The former second home ("stored on the uop record" / "reachable via the VSQ link head") is struck at `LSQv2_StoreUnit_SubBlock_Spec.md:128`.

**Zero duplicate producers. Zero findings.**

---

## 3. Findings (severity-ranked)

### [MINOR] F-1 — §15 R4 has no home in `LSQv2_VectorLSQ`
**Ruling:** ADR §7 + §15 R4 (RC-A1-23 should-home / RC-A1-87 must-home `VectorLSQ §0`).
**File:line:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md` (whole file — 0 hits)
**Finding:** RC-A1-87's verbatim `Homes:` names `VectorLSQ §0`, and RC-A1-23 names VectorLSQ as a
should-home, but the file contains **zero** occurrences of `R4`, `UnalignQueue`, `cross-line`,
`is_frag1` or "two ordinary cflows" — so the reader who starts at VectorLSQ (the file that owns the
vector uop model) gets no statement that the UnalignQueue is deleted and that a cross-line scalar
store is two cflows under one VSQ entry.
**Strike:** N/A (absent, not struck).
**Why MINOR and not MAJOR:** a cross-line **scalar** store never traverses VectorLSQ, so no
implementer of that file can build the wrong thing from the silence; the deletion is stated
verbatim in the five files that do own it (Block §0 `:57`, StoreUnit §3.6 `:174-178`, PSQ `:298`,
Parent `:250`, LoadUnit `:180`).
**Deciding quote:** `LSQv2_VectorLSQ_SubBlock_Spec.md:169` — "**Cflow formation is not here** (the
prior §3.2/§3.3 flow loops are superseded)" — the file disclaims the store-side mechanism but does
not disclaim/carry R4 itself.

### [MINOR] F-2 — `LSQv2_VectorLSQ` states the bank-conflict SPLIT but not the `banks = VLENB` geometry
**Ruling:** ADR §1 (RC-A1-03, `must:` Block / PSQ / **VectorLSQ**).
**File:line:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:114`, `:169`
**Finding:** RC-A1-03's identifiers `VLENB` (as bank count), `bankaddr` and `log2(64/VLENB)` do not
appear as geometry anywhere in VectorLSQ — the file's six `VLENB` hits are all `VLENB/8` whole-chunk
flow-count arithmetic, and `bankaddr` has **0** hits. Only the consequence ("bank conflicts split
into new cflows") is carried, as a pointer to Block §0 / StoreUnit §3.1a.
**Strike:** N/A.
**Why MINOR:** the file explicitly disclaims ownership (`:169` "Cflow formation is not here") and
the geometry is single-homed and correct at `LSQv2_Block_Spec.md:33` and
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:15`; the split rule — the part VectorLSQ actually needs
for its `nsLsElem`-vs-`cflow_count` claim — is present.
**Deciding quote:** `LSQv2_VectorLSQ_SubBlock_Spec.md:114` — "Vector-STA computes the uop's cflows
(line-membership coalescing; bank conflicts split into new cflows; worst case = the flow count —
Block §0, **StoreUnit §3.1a** …)".

### [MINOR] F-3 — the old per-flow allocation model survives UNSTRUCK at `LSQv2_Block_Spec.md:19`
**Ruling:** ADR §7a (RC-A1-25) / the per-flow→per-cflow model switch (RC-A1-01, RC-A1-18).
**File:line:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_Block_Spec.md:19`
**Finding:** the "Architectural context (plan-set 2026-10-02, R1–R9)" blockquote still carries, with
**no `~~strikethrough~~`**, the retired model as an imperative bullet — "**One LSQ entry per flow;
`numLsElem = flowNum` (R5/V5).** … Dispatch reserves `[start, start+numLsElem)` atomically; redirect
cancels whole ranges. **Deliberate deviation from the shipped XiangShan value — do not "fix" back.**"
— with the supersession only as a trailing `[SUPERSEDED by ADR 0043 §2/§6a: …]` bracket. Every other
survival of this model in the set is struck (`Block:11`, `Parent:14`, `VLQ:35`, `PSQ:132`,
`PSQ:214`). A reader scanning the context block reads three sentences of live-looking mandate
(including an explicit "do not fix back") before reaching the bracket.
**Strike:** **N** (inline `[SUPERSEDED …]` marker only — not struck).
**Why MINOR:** the marker is unambiguous and sits in the same bullet; but it is the single
inconsistency in an otherwise disciplined strike convention, and it is the first architectural
bullet a new implementer reads.
**Deciding quote:** `LSQv2_Block_Spec.md:19` — "> - **One LSQ entry per flow; `numLsElem = flowNum`
(R5/V5).** … **[SUPERSEDED by ADR 0043 §2/§6a:** ONE VSQ/VLQ entry per uop + `nsLsElem` credit
reservation at dispatch; PSQ entries allocated from a free list at STA, one per cflow; squash is
uop-granular — no ranges.]"

### [NIT] F-4 — G-13's StoreUnit text sits in §3.1a, not the catalog's named §3.2
**Ruling:** ADR §20 G-13 (RC-A3-13).
**File:line:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md:123` (catalog names "`LSQv2_StoreUnit` §3.2 (the `vl`/`vstart` enumeration)")
**Finding:** the content is present, complete and correct — the three-term participation formula,
the instruction-level `vl`/`vstart` claim, and the G-13 citation — but it lives in §3.1a (the
Vector-STA cflow computation), not §3.2 (STA s1 — translate result and the effect set). A home
checker keyed on the catalog's section number will score StoreUnit as ABSENT for G-13.
**Strike:** N/A (mis-homed, not struck).
**Why NIT:** zero implementation risk; §3.1a is in fact the more correct home (that is where the
store-side `vl`/`vstart` enumeration happens).
**Deciding quote:** `LSQv2_StoreUnit_SubBlock_Spec.md:123` — "participation is
`[vstart, min(vl, vl_eff)) ∩ mask ∩ [uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`, the store twin of
LoadUnit §3.1a #1".

### [NIT] F-5 — StoreSetCL carries only §15 R4's credit consequence, not its cflow form
**Ruling:** ADR §15 R4 (RC-A1-87, must-home `StoreSetCL §5`).
**File:line:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md:169`
**Finding:** RC-A1-87's must-home list names `StoreSetCL §5`; the file states the ruling's credit
consequence ("The scalar store's static credit count is **2** (ADR §15 …)") but never states the
cflow form ("two ordinary cflows under one VSQ entry / the UnalignQueue is deleted"). The file has
**0** `UnalignQueue` and **0** `cross-line` hits.
**Strike:** N/A.
**Why NIT:** StoreSetCL is explicitly off the credit/cflow path ("This spec is on NO credit path —
`nsLsElem` is cited here, never restated"), and the credit number it does carry is correct.
**Deciding quote:** `LSQv2_StoreSetCL_SubBlock_Spec.md:169` — "**This spec is on NO credit path —
`nsLsElem` is cited here, never restated (R3 F-08's boundary for this file).** The scalar store's
static credit count is **2**".

---

## 4. Explicitly clean (no finding issued)

- **`is_frag1` row discipline (M5)** — no PRESENT-BUT-WRONG-ROW case. The LOAD/STORE role split is
  stated explicitly at `LSQv2_LoadUnit_SubBlock_Spec.md:21`, `LSQv2_Block_Spec.md:145`/`:147`,
  `LSQv2_StoreUnit_SubBlock_Spec.md:66`, and `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:346`
  (drain presents 0). The §16 `g-cc-split` "distinct `idx`" contradiction is **not** carried into
  any spec.
- **`psLsElem` never appears on a load-side row** — 0 occurrences in LoadUnit, MergeBuffer, VLQ;
  the two hits in LRQ/RAW are cross-references to the store-side zero-participation ruling only.
- **M6's `≤ storeAddrPorts + VStoreAddrPorts` bound is identical** at all five sites
  (Block `:39`, `:790`; PSQ `:152`, `:353`; StoreUnit `:68`, `:136`; Parent `:58`).
- **`write_addr` slot ordering / `tid` prefix** identical in the callee (PSQ §1.1) and both callers
  (StoreUnit §1.2, Parent W4).
- **flow/cflow vocabulary** — no `flow`-used-for-`cflow` instance (see §2.1).
- **Single cflow→element-map producer** (see §2.3).
- **`UnalignQueue` / `uq` / `uq_pending` / `paddr2` / `memory_type2` live-text count = 0** across
  all 15 files; every survival is struck or inside an explicit "deleted / do not re-introduce"
  sentence.
