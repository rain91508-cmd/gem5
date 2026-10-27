# R4 — the LSQv2 store side under review

**Panel:** R4 of six (store side: StoreUnit · VirtualStoreQueue · PhysicalStoreQueue (PSQ+ORB) · StoreSetCL).
**Scope:** consistency, clarity, self-containment and logical coherence of the store-side set; faithful application of ADR 0043 §20's rulings at their named homes; payload agreement with the parent W-rows, LRQ/RAR/RAW and DTLBProbeCL.
**Corpus state:** `LSQv2_StoreUnit_SubBlock_Spec.md` (311) · `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (332) · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (388) · `LSQv2_StoreSetCL_SubBlock_Spec.md` (239) at HEAD, plus ADR 0043 §20. All seven blockers of the 2026-10-08 response are **ruled and applied** here (BLK-1's placeholder carve-out at `retire_ready`/`drain`; BLK-2's `psLsElem_latched` residual; BLK-3's `sta_done` conjunct on `drained`; BLK-4's admission-edge `sta_done` clear; BLK-5's `(rob_idx, uop_idx)` kill key; M1–M6; G-1…G-22), and the DTLBProbeCL E2/G-6 **addendum now exists** (`epoch` + `tlb_hint` on both ports) — so BLK-6's premise has changed. Findings below are live at this corpus state; nothing re-reports a settled item.

---

### F1-1 · `line_idx` is declared on the PSQ entry but has no carrier on any `write_addr` payload
- **Severity:** F1 (blocks faithful implementation)
- **Where:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:122` (the `line_idx` ctrl row) against `:41` (`write_addr` payload), `:152` (the Nacked-slot write), `:261` (§3.9's re-issue); `LSQv2_StoreUnit_SubBlock_Spec.md:68` (the caller row, adopted verbatim); `LSQv2_LSQParentCL_SubBlock_Spec.md:58` (W4)
- **Quote:**
  > `| line_idx | 0 | write_addr (the slot's own call — the same line the pass requested) | … It is the value §3.9's re-issue and §1.3's translate_req output present as the ADR-0022 tag's is_frag1 …`
  > `| write_addr | … | (tid, vsq_id, nsLsElem, slot: (vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, is_sc)) → the allocated entry id …`
  > `A Nacked slot (translate Nack, StoreUnit §3.2 #3) allocates the entry but writes the no_valid_translation mark instead of the address fields (§3.9)`
- **Defect:** PSQ §2 names exactly one writer for `line_idx` — `write_addr` — but the slot tuple is **authoritative set-wide** (PSQ §1.1, adopted verbatim by StoreUnit §1.2, the parent's W4 and ADR §20 M6) and contains **no `is_frag1`/`line_idx` member**. The value also cannot be derived from `line_paddr`: a Nacked/stale slot writes no address fields at all, and that is precisely the entry §3.9's re-issue fires from. So the field's only stated producer is unformable, and the re-issue's tag necessarily presents `is_frag1 = 0` for a high-line cflow.
- **Why it matters:** ADR §20 G-9 (iv) rules "PSQ §2 gains the field" as the fix for M5's indistinguishable cross-line pair; §6's `test_stale_nack.py` obligation asserts the re-issue presents `1` for a high-line cflow. As wired the assertion cannot pass, and the entry's own line identity is lost on the one path that has no `paddr` to recover it from.
- **Fix:** add `is_frag1` to the slot tuple at all four sites (PSQ §1.1, StoreUnit §1.2/§3.2, parent W4, and note the amendment in ADR §20 M6's record) — the payload already rides every call, so the change is one field — or state an explicit derivation rule for the hit path plus a carrier for the Nack path.

---

### F2-1 · RAW's `store_addr_writeback` payload declares a `rob_idx` the two PSQ-side fire sites cannot form
- **Severity:** F2 (major cross-file consistency)
- **Where:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:44` (the payload row), `:22` and `:76` (the PSQ holds none); `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:267`; `LSQv2_LSQParentCL_SubBlock_Spec.md:80` (W4b)
- **Quote:**
  > `(tid, stores: [(rob_idx, vsq_id, paddr(line), byte_present, whole_line)] ≤ MaxFlowNum + storeAddrPorts slots per call …)` — RAW §1.1
  > `**`W4b` owns BOTH PSQ-side RAW fires** … the callee's declared payload verbatim (RAW §1.1, which is authoritative and carries BOTH `tid` and `rob_idx` …)`
- **Defect:** RAW's operative text removes the store's `rob_idx` from `nuke_out` ("the PSQ holds **neither** a `pc` nor a `rob_idx` … a payload carrying them would be **unformable at those sites**", §3.4) and re-keys every compare on `vsq_id`, yet the *inbound* payload row still declares `rob_idx` per store slot, and the parent's W4b — the row that carries both PSQ-side fires — demands that payload **verbatim**. The PSQ §3.9 statement is explicit that it holds no `rob_idx` and needs no VSQ reverse export. `S.rob_idx` is read nowhere in RAW's P0/P1/P2/P3 or in the merge.
- **Why it matters:** an implementer building W4b from the parent's row must synthesize a `rob_idx` the PSQ does not have; the one field RAW did keep from the old shape is the one no producer can supply at 2 of its 3 sites. It is dead payload on a frozen interface — the class the §20 W-row seam matrix exists to catch.
- **Fix:** drop `rob_idx` from RAW §1.1's stores tuple (the VSQ-id pair already carries the age key and the tie-break is load-side), and correct the parent's W4b "carries BOTH `tid` and `rob_idx`" clause to `tid` + the VSQ-id key.

---

### F2-2 · the parent's `free_store` fan-out row is chained to trigger (a) only, so the no-link-list classes have no producer
- **Severity:** F2 (major cross-file consistency with a concrete re-opened defect)
- **Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:147` (row 8b) and `:78` (W20's own scope note); `LSQv2_StoreSetCL_SubBlock_Spec.md:111`, `:124`; `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:106`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:212`/`:216`
- **Quote:**
  > `**ADR §16 g-P5 supplies the driving event — the PSQ drain pop's uop_drained edge, W20 in §1.2b).** … The event chain, stated once …: the PSQ's drain pop fires `uop_drained(tid, vsq_id)` (W20) → the VSQ's FREE/DEALLOC step consumes it (VSQ §3.2 #1a) → **this row** is the StoreSet-direction fan-out of that same dealloc`
  > `The storeList entry still leaves through its ordinary second removal edge, free_store(tid, vsq_id) at the VSQ FREE/DEALLOC (§3.4 #5)` — StoreSetCL §3.3
- **Defect:** ADR §20 M3 gives the VSQ's FREE/DEALLOC **two** triggers, and StoreSetCL §3.4 #5 is explicit that `free_store` fires on the **event**, agnostic between them. W20 correctly flags its own scope ("this row is trigger (a) of TWO") — but the parent's 8b row, the only surface that reaches StoreSetCL, names only the W20 chain in both its driving-event sentence and its event-chain sentence. For a zero-participation store (and any no-link-list class) no drain pop exists, so no W20 is ever fired.
- **Why it matters:** a zero-participation store's `storeList` entry would never be removed. Its `vsq_id` is then recycled and the next store uop inserts a second live entry with the same key — re-breaking StoreSetCL §2 #2's uniqueness and §3.3's `mark_store_addr_ready` CAM lookup, which is exactly the defect M11/`free_store` was ruled to close. StoreSetCL's own `test_storelist_removal_edges.py` would fail.
- **Fix:** state on row 8b (and on the W20 row's consumer list) that the fan-out fires on the **FREE/DEALLOC event**, from either trigger — W20 for the drainable class and the VSQ retire edge for an entry with no cflow link list (ADR §20 M3) — mirroring StoreSetCL §3.4 #5's own wording.

---

### F2-3 · the parent's W2 row omits `field_idx`/`chunk_idx` from `execute_vec_store`
- **Severity:** F2 (major cross-file consistency)
- **Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:55` (W2) against `LSQv2_Block_Spec.md:375` (§3.1's census row) and `LSQv2_StoreUnit_SubBlock_Spec.md:54` (the callee row)
- **Quote:**
  > `execute_vec_store(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], vecMode, eew, nf, vl, vstart, nsLsElem, cluster_id, iq_local_id)` — parent W2
  > `… vma_mask[VLEN], **vecMode, eew, nf, vl, vstart, nsLsElem**, **field_idx, chunk_idx**, cluster_id, iq_local_id)` — StoreUnit §1.1 / Block §3.1
- **Defect:** Block §3.1 owns the port census and states the reason the two extra members exist ("without them the Vector-STA cannot address a SEGMENT store's field group or an INDEXED-with-chunking store's chunk"); StoreUnit §1.1's callee row carries them; the parent's routing row for the same call does not. The parent's `execute_vec_load` half of W2 carries an acknowledged drift note for its own payload; the store half carries none.
- **Why it matters:** the SEGMENT/INDEXED store address is computed only at §3.1a, from the port. A reader taking the parent's W2 as the payload — the W-row seam matrix's producer side — builds a port that cannot compute those two addressing modes.
- **Fix:** add `field_idx, chunk_idx` to W2's `execute_vec_store` tuple, before the trailing `cluster_id`/`iq_local_id` pair, and cite Block §3.1's ownership sentence.

---

### F2-4 · `ls_insts_free` is absent from every store-side restatement of the admission conjunction
- **Severity:** F2 (major clarity/consistency; the store half of a previously registered item is still live)
- **Where:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:96` and `:18`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:140`, `:16`, `:39`; `LSQv2_LSQParentCL_SubBlock_Spec.md:112`; against `LSQv2_Block_Spec.md:64` (I1) and ADR 0043 `:272` (G-17)
- **Quote:**
  > `NACK unless not recovering AND vsq_free ≥ |reqs| AND — the parent's vector-store conjunction … (NSQ-empty ∨ free_credits ≥ head.nsLsElem) ∧ (PSQ credits ≥ nsLsElem ∨ NSQ-slot-free)` — VSQ §3.1 #1
  > `**A vector LOAD uop's admission additionally requires its instruction's ls_insts[] record: the conjunction gains the ls_insts[]-free term** … **Without this term the table is a hard bound with no gate and can over-subscribe**` — Block §0 I1
- **Defect:** ADR §20 G-17 rules the gate over "a vector **instruction**" and its `Homes:` clause names `StoreUnit §7`, `PSQ §7` and `VirtualStoreQueue §7` — all three empty of the term (0 occurrences in each file). Meanwhile Block §0 I1 (three sites) scopes the term to a vector **load** uop and the parent's §3.1 #2 gives the store row no term. So either the store-side restatements are missing the term or Block's load-only scoping contradicts the ruling's instruction-level language; nothing in the set resolves which.
- **Why it matters:** the store-side conjunction is restated in six places and the term is in none of them, so a store-side implementer gates admission on a form that can over-subscribe `ls_insts[]` if the ruling's instruction-level reading is the intended one. This is the still-live store half of the item the 2026-10-08 response registered as `ls_insts_free lives in exactly one place`.
- **Fix:** rule the scope (instruction-level per G-17, or load-only per Block), then either add the term to the store row of parent §3.1 #2, VSQ §3.1 #1/§0 I1, PSQ §3.0/§1.1, or record the store side as an explicit not-a-dependent — and correct G-17's `Homes:` in the same pass.

---

### C1-1 · StoreUnit's `write_addr` row still carries the phantom `Block §2.3` home
- **Severity:** C1 (hygiene — a known-struck cite, still live)
- **Where:** `LSQv2_StoreUnit_SubBlock_Spec.md:68`; ADR 0043 `:228` (M6's corrected homes)
- **Quote:**
  > `… §8's [g-5] tombstone now points here. Homes: PSQ §1.1/§3.1/§3.2, Block §2.3. |`
- **Defect:** ADR §20 M6 explicitly dropped `Block §2.3` from its `Homes:` list — "the former `Block §2.3` pointer was phantom: §2.3 is the Ports section and carries 0 `write_addr`" (verified: the Ports section has 0 occurrences) — and replaced it with Block §0 (`PSQCredits`/`sta_done` rows), §2.6, §6.2 step 4, §7 and §8. StoreUnit's row keeps the phantom pointer and carries none of the corrected ones.
- **Why it matters:** the set's own gate (iii) exists because a homes clause pointing at the wrong section is invisible to both other gates; this is the fourth instance of the same class in this file family.
- **Fix:** replace `Block §2.3` with ADR §20 M6's corrected Block list in the same pass as any other M6 edit.

---

### C1-2 · the PSQ's own ADRs-carried header cites a section it does not have
- **Severity:** C1 (dangling `§x.y` reference)
- **Where:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:9`
- **Quote:**
  > `g-15 (the element→cflow map builder is the StoreUnit STA — [g-15] CLOSED, §3.1a)`
- **Defect:** the PSQ's sections are §3.0–§3.9; §3.1a is StoreUnit's heading. ADR §20 M1 already ruled this exact cite phantom for this exact file ("that spec has no §3.1a; the set edge is §3.1"), and the PSQ's own §8/§7 registers use the corrected `§3.1` form — the header was not updated with them.
- **Why it matters:** the header is the file's self-declared authority inventory; a reader following it lands on a non-existent section, in the one file the ADR called out for this defect.
- **Fix:** change the header's `§3.1a` to `§3.1` (the STA-write section).

---

### C1-3 · two ADR `Homes:` entries for this panel are empty, and the VSQ's only related text sits in a different section
- **Severity:** C1 (homes-clause drift)
- **Where:** ADR 0043 `:270` (G-14 names `VirtualStoreQueue §7`) and `:272` (G-17 names `StoreUnit §7`, `PSQ §7`, `VirtualStoreQueue §7`); `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:216` (§4.1 step 3)
- **Quote:**
  > `pending_enq_alloc — admission against committed free counts (freed-this-cycle entries allocatable next edge — FL-2 parity **per drained slot**: on a draining FreeList instance a k-entry burst becomes allocatable over ⌈k / free_width⌉ cycles …` — VSQ §4.1
- **Defect:** G-14's and G-17's homes clauses name §7 in three store-side files; §7 in each is the v1-Delta section and carries none of the terms (0 occurrences of `free_width`, `LsInstEntries`, `ls_insts_free` in those sections). The VSQ's only `free_width` text is §4.1 step 3 — the intra-pass order, not the delta. Since the VSQ is a monotone ring (no FreeList instance of its own), G-14's home here is arguably mis-addressed rather than unfilled; either way the clause does not resolve to the text that carries the rule.
- **Why it matters:** an empty homes entry is invisible to both §20 gates — the same instrument defect recorded in the prior response's §4.5, still producing hits in this panel.
- **Fix:** re-point G-14's VSQ home to §4.1 (or record the VSQ as not-a-dependent, since its dealloc pacing is `≤ 1 + uopNum_max`/cycle and not a FreeList width), and either fill or delete G-17's three §7 entries (see F2-4).

---

### C1-4 · the parent's W1 spells `alloc_store`'s key `sq_idx` while the callee declares `vsq_id`
- **Severity:** C1 (naming seam at a W-row)
- **Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:54` (W1) against `LSQv2_StoreSetCL_SubBlock_Spec.md:46` (§1.1) and `:17`/`:198` (the key-space gloss)
- **Quote:**
  > `StoreSet alloc_store(tid, pc, sq_idx, rob_idx, is_vector_uop?) is the W1 store-dispatch call` — parent W1
  > `(PAR-28: the argument is written `vsq_id` here to match `mark_store_addr_ready` and StoreUnit §1.2/§3.2` — StoreSetCL §1.1
- **Defect:** StoreSetCL's gloss lists the parent's **W4** among the sites that write `vsq_id`, but not W1; the parent's W1 still passes `sq_idx` on the same edge that its `reserve_credits`/`enq_alloc` rows key by `vsq_id`. The value is identical and the alias is declared once at StoreSetCL §0, so this is a seam, not a defect in the mechanism — but the rename the callee made was not carried to the routing row.
- **Why it matters:** the same edge now carries the same store's id under two spellings; the parent's own row-8/8b squash preamble already keys both StoreSet rows on `vsq_id`, so W1 is the lone hold-out.
- **Fix:** rename W1's argument to `vsq_id` (a two-file edit — StoreSetCL's PAR-28 note records that the rename touches both).

---

## Verification notes (what was checked and found consistent)

- **The cflow delivery law (§20 M6/M5/M3/G-9/G-2/G-3):** stated and non-contradictory at every named home. `write_addr` is per-cflow with the `storeAddrPorts + VStoreAddrPorts` bound at StoreUnit §1.2/§3.1a/§3.2 #1a/§4/§6 and PSQ §1.1/§3.1/§4/§6; the release `nsLsElem − psLsElem` and the `sta_nsLsElem` latch are re-homed to the allocation-beginning call in both files; the cross-line pair's two translations are told apart by `is_frag1` at all six sites (StoreUnit §1.2/§3.1 #3/§3.6 #2/§4/§5/§6, PSQ §1.3/§2/§3.9/§5, parent W4a); the placeholder free edge and the admission-edge `sta_done` clear are stated at VSQ §3.2 #1a/§3.6 #4/§6, PSQ §2/§3.0/§3.5/§6. **No site still claims the old one-call-per-uop shape** (PSQ §3.1's struck paragraph is the only survivor, correctly struck).
- **Frontiers:** all four are evaluable and agree with the parent's §3.4 publication table row by row — `drain`/`visibility` carry the `sta_done` conjunct and the placeholder carve-out (G-2), `retire_ready` carries BLK-1's exclusion plus the G-3 AMENDMENT settled escape and the `psLsElem > 0` reading (G-12), and the parent's rows carry the same three-case discipline (PRE-STA HOLDS · DRAINED LEAVES · EXCEPTING-AT-STA PASSES). No vacuous-true universal over an empty set survives anywhere in the four.
- **Link list and drain:** `link_head` on the VSQ entry (VSQ §2, written by the PSQ's first `write_addr`), `link_next` per PSQ/ORB entry (PSQ §2 ctrl), parent link = the existing `vsq_id`, threaded in arrival order (PSQ §3.1: "linked in arrival order so the low line is the VSQ link head"). The G-21 FREE-FOLLOWS-RETIRE argument is stated with its three-point proof at VSQ §3.2 #1a and its re-scoped assert at #5. Credit conservation closes arithmetically in all four mutators including G-1's third branch (PSQ §3.0/§3.7) and G-9's data-only no-credit rule.
- **TLB transaction table + epoch (G-11/G-11a/G-16/G-19/G-20):** table home at PSQ §1.3/§2, `alloc_tlb_txn(tid, vsq_id, is_frag1)` as the one new direct edge (StoreUnit §1.2/§3.1 #3, Block §3.1 census), slot held until match-and-drop, `xlate_epoch` stored per entry, `epoch` stamped on `translate_req` and echoed by the now-authored DTLBProbeCL addendum, the deferred RAW fire keyed once per `(cflow, epoch)`, F1-B's re-promotion re-fire, and `stale_count`/`has_stale` exported for the parent's `tlbi_sync_comp`. `DTLBPorts = 7` is consistent with both PSQ fire-site censuses.
- **VSQ specifics:** the `(n+2)`-bit `m = VsIdxW + 2` key with the re-based `< VSQSize` assert and the liveness gate (VSQ §1/§3.3b), the "stale target is never compared" rule stated at each consumer compare (LRQ §3.2, RAW §3.3 P0, RAR §3.3, StoreSetCL §3.1 #3), the dealloc pacing bound, the `uop_drained` edge meaning and its settle role, and the cancel path's credit-return carrier (PSQ-computed, no `credit_return` payload anywhere).
- **StoreSetCL:** `vsq_ids` is the normative spelling at the producer (StoreSetCL §1.2) and at **both** consumers (parent W14:69, LRQ §1.2:46); the per-`vsq_id` `storeList` `pc` resolves `store_pc` for `violation(store_vsq_id, load_pc)`; the `mdp_wakeup` predicate is formable; training is per-PRESENTED-payload and per-uop, never per-cflow.
- **Retired spellings:** `set_canWB`, `updateLFST`, `credit_return` on any payload, `uq`/`xhold`/`uq_pending`, `stale_count` in StoreUnit/VSQ (correctly absent per ADR §20's not-a-dependent ruling) — no live occurrence in the four files.

---

## Severity tally

| Severity | Count | Findings |
|---|---|---|
| **F1** | 1 | F1-1 |
| **F2** | 4 | F2-1, F2-2, F2-3, F2-4 |
| **C1** | 4 | C1-1, C1-2, C1-3, C1-4 |

**Finding list:** F1-1 `line_idx` has no carrier on any `write_addr` payload · F2-1 RAW's `store_addr_writeback` payload declares a `rob_idx` the PSQ-side fire sites cannot form · F2-2 the parent's `free_store` row 8b is chained to trigger (a) only, leaving the no-link-list classes with no producer · F2-3 the parent's W2 omits `field_idx`/`chunk_idx` from `execute_vec_store` · F2-4 `ls_insts_free` is absent from every store-side restatement of the admission conjunction · C1-1 StoreUnit's `write_addr` row keeps the phantom `Block §2.3` home · C1-2 the PSQ header cites `§3.1a`, a section it does not have · C1-3 G-14/G-17's store-side `Homes:` entries are empty · C1-4 the parent's W1 spells `alloc_store`'s key `sq_idx` against the callee's `vsq_id`.
