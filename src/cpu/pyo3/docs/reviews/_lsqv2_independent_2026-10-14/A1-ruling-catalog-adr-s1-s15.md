# A1 — Ruling Catalog extracted from ADR 0043, lines 1–179 (§1–§15)

- **Unit**: A1 (analyzer, Phase 1) — READ-ONLY extraction, no code/model run.
- **Source of truth**: `src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` lines 1–179.
- **Method**: one pass over lines 1–179 only (offset/limit reads; lines 150 and 173 exceed the 2000-char
  read cap and were completed with `awk 'NR==n' … | cut -c2001-6000`, so their tails are verbatim).
- **Independence**: no pre-existing review/audit/verification output was opened; no `status.md`;
  no `tools/diag/*_census.py`. All entries below are derived from the ADR text alone.
- **Home aliases used** (ADR token → alias in this catalog):
  `Block`=Block · `Parent`=LSQv2_LSQParentCL · `PSQ`=LSQv2_PhysicalStoreQueue ·
  `VSQ`=LSQv2_VirtualStoreQueue · `VLQ`=LSQv2_VirtualLoadQueue · `LRQ`=LSQv2_LoadQueueReplay ·
  `RAR`=LSQv2_LoadQueueRAR · `RAW`=LSQv2_LoadQueueRAW · `MB`/`MergeBuffer`=LSQv2_MergeBuffer ·
  `LoadUnit`=LSQv2_LoadUnit · `StoreUnit`=LSQv2_StoreUnit · `VectorLSQ`=LSQv2_VectorLSQ ·
  `StoreSetCL`=LSQv2_StoreSetCL · `LQSupport`=LSQv2_LQSupport · `TestbenchInjection`=LSQv2_TestbenchInjection.
  (LRQ→LSQv2_LoadQueueReplay confirmed by `grep -c LRQ` over `block_spec_cl/LSQv2_*.md`:
  LoadQueueReplay 56 — the only per-cflow load structure in the set.)
- **Out-of-alias homes**: `DTLBProbeCL`, `ReadOperand`, `WriteBack`, `IQ` are named by the ADR's
  `Homes:` clauses but are NOT in the LSQv2 alias set — flagged inline and in the summary.

Ruling-ID case is preserved exactly as the ADR spells it (`G-7` ≠ `g-7`; `g-5`/`g-5a`/`g-18` are
lowercase `[g-*]` grill ids and are recorded as such).

---

## RC-A1-01 -- Split hierarchy: instruction → uops → flows → cflows
- **Source**: ADR 0043 §1 (Decision 1), heading + first paragraph
- **Line**: 21, 23
- **Mandate**: "A vector load/store instruction splits at decode into up-to-`uopNum` uops (one per
  VLEN register slice, per XS §4.3.1). Each uop's **flow count** (`numLsElem`) is a static function
  of (vecMode, VLEN, EEW, nf)". Flow count is static; cflow count is runtime.
- **Key identifiers**: `uopNum`, `numLsElem`, `flow`, `cflow`, `vecMode`, `EEW`, `nf`
- **Homes**: must: `Block`, `LSQv2_VectorLSQ`, `LSQv2_StoreUnit`, `LSQv2_LoadUnit` ·
  should: `LSQv2_LSQParentCL`
- **asserts**: none
- **Check hint**: Block §3 / VectorLSQ §3.1 — `uopNum` and `numLsElem` both present in the decode-split
  paragraph; `grep -n "numLsElem" LSQv2_Block_Spec.md`.

## RC-A1-02 -- Vector-STA coalesces a uop's active flows into cflows by LINE MEMBERSHIP
- **Source**: ADR 0043 §1, "NEW:" clause
- **Line**: 23
- **Mandate**: "the Vector-STA coalesces the uop's active flows that fall into one 64 B line into one
  cflow — coalescing by *line membership* (not address contiguity), up to one byte per dcache bank per
  beat."
- **Key identifiers**: `cflow`, `Vector-STA`, `64 B line`
- **Homes**: must: `LSQv2_VectorLSQ`, `LSQv2_StoreUnit` · should: `Block`
- **asserts**: none
- **Check hint**: VectorLSQ §3.1 / StoreUnit §2 (coalesce stage) — the coalescing predicate must name
  line membership, not address contiguity.

## RC-A1-03 -- Bank geometry: banks = VLENB; one dcache beat per cflow; bank conflict splits
- **Source**: ADR 0043 §1, "Bank geometry" paragraph
- **Line**: 25
- **Mandate**: "banks = VLENB always (16/32/64 at VLEN=128/256/512). A PSQ entry's data buffer is
  VLEN-sized; buffer byte *n* is hard-aligned to dcache bank *n*; per-byte `bankaddr` =
  `log2(64/VLENB)` bits (2/1/0) … **One dcache beat per cflow.** A bank conflict within a line (two
  active bytes, same bank, different bankaddr) splits into a new cflow".
- **Key identifiers**: `VLENB`, `bankaddr`, `log2(64/VLENB)`, `bank conflict`, `dcache beat`
- **Homes**: must: `Block`, `LSQv2_PhysicalStoreQueue`, `LSQv2_VectorLSQ` ·
  should: `LSQv2_MergeBuffer`, `LSQv2_LoadUnit`, `LSQv2_StoreUnit`
- **asserts**: "buffer byte *n* is hard-aligned to dcache bank *n*" (byte↔bank ident predicate);
  "line offset = n + VLENB·bankaddr[n]"
- **Check hint**: Block §2 (geometry) — `VLENB` and `bankaddr` co-occur; `grep -n "bankaddr" LSQv2_Block_Spec.md`.

## RC-A1-04 -- Load-side cflow symmetry (Vector-LDU coalescing; reverse bank map to MergeBuffer)
- **Source**: ADR 0043 §1, "Symmetric on the load side"
- **Line**: 25
- **Mandate**: "Vector-LDU coalesces the uop's active flows into cflows (one translation + one dcache
  beat per cflow; a 64 B line never crosses a 4 K page), and the return beat scatters to the
  MergeBuffer via the reverse bank mapping."
- **Key identifiers**: `Vector-LDU`, `reverse bank map`, `4 K page`, `MergeBuffer`
- **Homes**: must: `LSQv2_LoadUnit`, `LSQv2_MergeBuffer`, `LSQv2_VectorLSQ` · should: `Block`
- **asserts**: none
- **Check hint**: LoadUnit §1.2 / MergeBuffer §2 — the return-beat scatter names the reverse bank map.

## RC-A1-05 -- Operand delivery, the B-6 fix in cflow form
- **Source**: ADR 0043 §1, "Operand delivery (the B-6 fix, cflow form)"
- **Line**: 27
- **Mandate**: "the vector execute ports carry the full address-operand set —
  `execute_vec_load`/`execute_vec_store` gain `base_vaddr`, `stride` (signed, STRIDED),
  `idx_operand[≤VLEN bits]` (INDEXED, one register slice), and `vma_mask[VLEN bits]` beside `old_vd` —
  read by **ReadOperand (Phase A)** … VectorLSQ never reads a register and never uses a dispatch-time
  register value for addressing; dispatch carries only what the range reservation needs (Q-2)."
- **Key identifiers**: `execute_vec_load`, `execute_vec_store`, `base_vaddr`, `stride`, `idx_operand`,
  `vma_mask`, `old_vd`, `ReadOperand (Phase A)`
- **Homes**: must: `LSQv2_LoadUnit`, `LSQv2_StoreUnit`, `LSQv2_VectorLSQ`, `Block` ·
  should: `LSQv2_LSQParentCL` (the Q-5′ pending/dispatch record)
- **asserts**: "a replayed cflow re-translates and re-queries from its **LRQ entry's stored resolved
  address** (line + bank map)"; "the operand group is never re-read on replay"
- **Check hint**: LoadUnit §1.0/§1.2 and StoreUnit §1.1 — `base_vaddr`+`stride`+`idx_operand`+`vma_mask`
  present on the execute call; replay row names the LRQ stored address, not a register re-read.

## RC-A1-06 -- PSQ free-list managed; dispatch reserves nsLsElem; STA releases the delta
- **Source**: ADR 0043 §2 (Decision 2)
- **Line**: 29, 31
- **Mandate**: "The PSQ is free-list-managed. At dispatch a vector store uop reserves its worst-case
  `nsLsElem` credits (free-counter decrement); at STA the cflows are computed and the over-reservation
  released (`free += nsLsElem − psLsElem`); actual entries are allocated from the free list at STA, one
  per cflow. Each uop allocates ONE VSQ entry at dispatch, in order."
- **Key identifiers**: `nsLsElem`, `psLsElem`, `free_credits`, `PSQSize`, `ORBSize`
- **Homes**: must: `LSQv2_PhysicalStoreQueue`, `LSQv2_StoreUnit`, `LSQv2_LSQParentCL` ·
  should: `Block`, `LSQv2_LQSupport`
- **asserts**: "free += nsLsElem − psLsElem" (STA release arithmetic, single named identity)
- **Check hint**: PSQ §1.1/§3.0 mutator list + StoreUnit §1.2 (STA) — `nsLsElem` and `psLsElem` co-occur
  in the release row.

## RC-A1-07 -- ORBSize = PSQSize/4 (the non-scaling thing is the window, not the size)
- **Source**: ADR 0043 §2, ORB clause
- **Line**: 31
- **Mandate**: "The ORB serves the dispatch→STA window — **that window, not the resulting size, is
  what does not scale with `PSQSize`; the size itself is `ORBSize = PSQSize/4`** (§17, reconciled at §20)."
- **Key identifiers**: `ORBSize`, `PSQSize`
- **Homes**: must: `Block` (§2 parameters), `LSQv2_PhysicalStoreQueue` · should: `LSQv2_LQSupport`
- **asserts**: none
- **Check hint**: Block §2.2/§2.6 parameter row — `ORBSize` bound expressed as `PSQSize/4`.
- **ADR-GAP:** the numeric value is stated with a cross-reference to §17/§20, which is OUTSIDE this
  unit's assigned range (1–179); the value itself is asserted here but its reconciliation is not.

## RC-A1-08 -- Masked-off / skipped flows allocate nothing
- **Source**: ADR 0043 §2, "Masked-off/skipped flows allocate nothing"
- **Line**: 33
- **Mandate**: "under STA-time cflow allocation, only participating, mask-active flows form cflows — a
  masked-off flow takes no PSQ entry, no credit is consumed for it beyond the worst-case reservation
  released at STA, and the born-`vec_inactive` PSQ convention is deleted (the entry simply does not
  exist). Load-side symmetry: a masked-off flow generates no cflow and no LRQ entry; its MergeBuffer
  bytes are covered by the exec-context call (B-4) and the completion rule (participating =
  `[vstart, min(vl,vl_eff)) ∩ mask`)."
- **Key identifiers**: `vec_inactive` (DELETED), `vstart`, `vl`, `vl_eff`, `mask`, `vma_mask`
- **Supersedes:** the Q-2(b) marker-bundle rule; the born-`vec_inactive` PSQ entry convention.
- **Homes**: must: `LSQv2_PhysicalStoreQueue`, `LSQv2_StoreUnit`, `LSQv2_LoadUnit`,
  `LSQv2_LoadQueueReplay`, `LSQv2_MergeBuffer` · should: `Block`, `LSQv2_VectorLSQ`
- **asserts**: "participating = `[vstart, min(vl,vl_eff)) ∩ mask`"
- **Check hint**: PSQ §1.1/§2 and LoadUnit §3.1a — `vec_inactive` must be absent;
  `grep -c vec_inactive LSQv2_*.md` should be 0.

## RC-A1-09 -- Store-side B-mechanics carried forward (B-5 / B-9 / B-10)
- **Source**: ADR 0043 §2, "Store-side B-mechanics carried forward"
- **Line**: 35
- **Mandate**: "`dest_vec_reg` rides the MergeBuffer `alloc_slot` payload (B-5; `reg_offset` is retired
  by construction — one uop writes exactly one VLEN register); STD delivery pacing is
  `VStoreDataPorts` with a named Block §2 bound `VStdEntries` (one per in-flight vector store uop in
  delivery, Q-3-amended, B-9); the VectorLSQ uop table is bounded by a Block §2 parameter with
  admission folded into the W1 reservation echo (B-10), and frees at loop-end ∧ all-STA-acked".
- **Key identifiers**: `dest_vec_reg`, `reg_offset` (RETIRED), `alloc_slot`, `VStoreDataPorts`,
  `VStdEntries`, `W1`, `VecUopEntries`
- **Supersedes:** `reg_offset` (retired by construction).
- **Homes**: must: `LSQv2_MergeBuffer`, `Block` (§2 bound), `LSQv2_VectorLSQ`,
  `LSQv2_LSQParentCL` (W1 echo) · should: `LSQv2_StoreUnit`
- **asserts**: "frees at loop-end ∧ all-STA-acked"; "`reg_offset` is retired"
- **Check hint**: MergeBuffer §1.1 `alloc_slot` payload row names `dest_vec_reg`; Block §2 has a
  `VStdEntries` row; `reg_offset` count = 0.

## RC-A1-10 -- Drain order (Q5): VSQ program order; retire/free only when fully drained
- **Source**: ADR 0043 §2a
- **Line**: 37, 39
- **Mandate**: "Cflow entries drain in **VSQ program order**; within one VSQ entry, up to K beats may be
  in flight simultaneously (K = DcacheWritePorts). A VSQ entry retires/frees only when its whole cflow
  link list is drained AND freed (and its ORB residency empty). `storesInFlight` counts **allocated
  cflow entries**, not reserved credits. I4 holds at uop granularity."
- **Key identifiers**: `K`, `DcacheWritePorts`, `storesInFlight`, `I4`
- **Homes**: must: `Block`, `LSQv2_VirtualStoreQueue`, `LSQv2_PhysicalStoreQueue` ·
  should: `LSQv2_LSQParentCL`, `LSQv2_StoreUnit`
- **asserts**: "`storesInFlight` counts allocated cflow entries, not reserved credits"
- **Check hint**: VSQ §3.2/§3.5 and PSQ §3.5 — the free condition names "whole link list drained ∧ freed
  ∧ ORB residency empty"; `storesInFlight` definition row.

## RC-A1-11 -- Age for forwarding: pre-computed age matrix over VSQ ids; linked entries
- **Source**: ADR 0043 §3
- **Line**: 41, 43
- **Mandate**: "store-to-load youngest-match uses a **pre-computed age matrix over VSQ ids**; each PSQ
  entry carries its VSQ id. Entries of one VSQ are linked; the VSQ entry holds the link head."
- **Key identifiers**: `age matrix`, `vsq_id`, `link head`
- **Homes**: must: `LSQv2_PhysicalStoreQueue`, `LSQv2_VirtualStoreQueue`, `Block` ·
  should: `LSQv2_LoadQueueRAW`, `LSQv2_LoadUnit`
- **asserts**: "each PSQ entry carries its VSQ id"
- **Check hint**: PSQ §1.1 entry fields include `vsq_id`; VSQ entry has the link head;
  `grep -n "age matrix\|age_matrix" LSQv2_Block_Spec.md`.

## RC-A1-12 -- Uniform forwarding key {line PA, 64-bit byte-present bitmap}
- **Source**: ADR 0043 §4 (body; heading superseded in part, see RC-A1-13)
- **Line**: 45, 49
- **Mandate**: "Every PSQ entry presents one uniform forwarding key `{line PA, 64-bit byte-present
  bitmap}` … Coverage = requested ⊆ entry bitmap, single-entry youngest match, no merge; uncovered
  (incl. two cflows of the same uop) → `C_SMF`, wake on promote-or-drain. RAW at line granularity — one
  payload slot per cflow".
- **Key identifiers**: `line PA`, `byte-present bitmap`, `C_SMF`, `promote-or-drain`
- **Homes**: must: `LSQv2_PhysicalStoreQueue` (§3.3 forward CAM), `LSQv2_LoadQueueRAW`,
  `LSQv2_LoadUnit`, `Block` · should: `LSQv2_LSQParentCL`, `LSQv2_MergeBuffer`
- **asserts**: "Coverage = requested ⊆ entry bitmap"; "single-entry youngest match, no merge"
- **Check hint**: PSQ §3.3 and RAW §3.3 — bitmap coverage rule; `C_SMF` wake row names
  "promote-or-drain".

## RC-A1-13 -- Intra-uop guard (site set later narrowed to TWO by §14 G-5)
- **Source**: ADR 0043 §4 + its `[SUPERSEDED IN PART by §14 G-5]` banner
- **Line**: 47, 49
- **Mandate**: "cflow-vs-cflow matching (forward CAM, RAW query, RAW registration eligibility) requires
  line match ∧ bitmap overlap ∧ **different VSQ uop**"; G-5 then rules **match-site-only**: the list
  "reduces to the **forward CAM (PSQ §3.3) + the RAW query P1 (RAW §3.3)**; *RAW registration
  eligibility* is **dropped**". "**§4's prose is kept unchanged as the historical record** … every spec
  states two (Block I16, LoadUnit §0, Parent W3, RAW §0)."
- **Key identifiers**: `I16`, `W3`, `C_SMF`
- **Supersedes:** v1's AMO self-skip, A's HD-2, C-1's forwarding half.
- **Homes**: must: `Block` (I16), `LSQv2_LoadUnit` (§0), `LSQv2_LSQParentCL` (W3),
  `LSQv2_LoadQueueRAW` (§0), `LSQv2_PhysicalStoreQueue` (§3.3)
- **asserts**: "every spec states two" (site-count predicate: Block I16 / LoadUnit §0 / Parent W3 /
  RAW §0 each enumerate exactly 2 sites)
- **Check hint**: `grep -n "I16" LSQv2_Block_Spec.md` — the enumerated site list has exactly two entries
  and names PSQ §3.3 + RAW §3.3 only.

## RC-A1-14 -- ORB: smart PSQ extension, full bidirectional swap
- **Source**: ADR 0043 §5
- **Line**: 51, 53
- **Mandate**: "free-list + linked-list managed per-thread with age order; entries lacking address or
  data prefer to stay; the oldest-best entry promotes into PSQ; a new issue may replace the youngest
  PSQ entry into ORB … **Full bidirectional swap is allowed, including addr-ready evictions**".
- **Key identifiers**: `ORB`, `promote`, `evict`, `oldest-best`, `youngest record`
- **Homes**: must: `LSQv2_PhysicalStoreQueue`, `Block` · should: `LSQv2_LSQParentCL`,
  `LSQv2_LQSupport`, `LSQv2_VirtualStoreQueue`
- **asserts**: none
- **Check hint**: PSQ §3.6 (promotion) and §3.7 (eviction) — both directions present; "addr-ready
  evictions" explicitly allowed.

## RC-A1-15 -- Visibility frontier: the correctness rest of ORB swap
- **Source**: ADR 0043 §5, visibility-frontier sentence
- **Line**: 53
- **Mandate**: "correctness rests on the **visibility frontier**: the address-ready frontier never
  passes a VSQ entry that has any cflow outside the real PSQ; a younger load may not complete until
  every older VSQ entry is PSQ-visible or drained, woken on promote-or-drain."
- **Key identifiers**: `visibility_frontier`, `addr_ready frontier`, `promote-or-drain`
- **Homes**: must: `Block`, `LSQv2_PhysicalStoreQueue`, `LSQv2_LSQParentCL`, `LSQv2_LoadUnit`,
  `LSQv2_LoadQueueRAW` · should: `LSQv2_VirtualStoreQueue`, `LSQv2_LoadQueueReplay`
- **asserts**: none
- **Check hint**: Parent §3.4 publication table has a `visibility_frontier` row; LoadUnit §3.4 names it
  as a completion gate.

## RC-A1-16 -- Reader-guard on swap; free-counter init; ORB never forwards/translates
- **Source**: ADR 0043 §5, reader-guard and closing sentences
- **Line**: 53
- **Mandate**: "**Reader-guard:** a swap stalls while any reader is mid-flight on the target entry
  (forward query, RAW P0–P3, `C_SMF` block_ref, frontier advance, drain comparator, LFST walk). The free
  counter's init = PSQ + ORB entries. ORB entries never forward and never translate."
- **Key identifiers**: `P0–P3`, `block_ref`, `LFST walk`, `free counter init`
- **Homes**: must: `LSQv2_PhysicalStoreQueue` · should: `Block`, `LSQv2_LoadQueueRAW`,
  `LSQv2_LoadQueueRAR`, `LSQv2_StoreSetCL`
- **asserts**: "The free counter's init = PSQ + ORB entries"; "ORB entries never forward and never
  translate" (two negative co-occurrence predicates on ORB entries)
- **Check hint**: PSQ §1.1/§2 — init row = `PSQSize + ORBSize`; ORB entry field row has no forward and
  no translate call.

## RC-A1-17 -- NSQ: vector-only non-scheduling queue (dispatch backpressure form SUPERSEDED)
- **Source**: ADR 0043 §6 + its `[SUPERSEDED by §20 NSQ HEAD PRIORITY]` banner
- **Line**: 55, 57
- **Mandate**: "When the free counter cannot admit a vector store uop's worst case, its STA/STD halves
  park in a **vector-only NSQ** … Promotion is in VSQ order when the counter covers the head uop's worst
  case; STA+STD halves promote together. A symmetric VLD-side NSQ was considered and **withdrawn**".
  Live admission form (per the supersession banner): "vector-store admission gains
  `∧ (NSQ empty ∨ the head's promotion fits this cycle)`".
- **Key identifiers**: `NSQ`, `STA/STD halves`, `VSQ order`
- **Supersedes:** "Dispatch's vector-store backpressure = VSQ full OR NSQ full" (this section's own
  sentence) — superseded by §20 NSQ HEAD PRIORITY (back-pressure stops at NSQ-`non-empty`).
- **Homes**: must: `LSQv2_PhysicalStoreQueue`, `LSQv2_LSQParentCL` (W1 admission row), `Block` ·
  should: `LSQv2_VirtualStoreQueue`, `LSQv2_StoreUnit`, `LSQv2_LQSupport`
- **asserts**: "STA+STD halves promote together"; "no load-side NSQ and no load-side ORB"
- **Check hint**: Parent W1 admission row — VSQ-full/NSQ term present AND the strike of "NSQ full" in
  favour of "NSQ empty ∨ head fits".

## RC-A1-18 -- VLQ = per-UOP ledger (closes A-2, B-13)
- **Source**: ADR 0043 §6a, first bullet
- **Line**: 59, 63
- **Mandate**: "**VLQ = per-UOP ledger** (mirrors the VSQ): one entry per load uop at dispatch, freed at
  uop completion (scalar load = 1 uop = 1 entry). Retires the per-flow range reservation and
  whole-range marking (per-uop mark instead)".
- **Key identifiers**: `VLQ`, `per-flow range reservation` (RETIRED), `whole-range marking` (RETIRED)
- **Homes**: must: `LSQv2_VirtualLoadQueue`, `Block` · should: `LSQv2_LoadUnit`,
  `LSQv2_LSQParentCL`, `LSQv2_VectorLSQ`
- **asserts**: none
- **Check hint**: VLQ §1.1 — allocation is per-uop at dispatch; "range reservation"/"whole-range"
  tokens absent.

## RC-A1-19 -- LRQ = the load's per-CFLOW physical structure (PSQ+ORB analog)
- **Source**: ADR 0043 §6a, second bullet
- **Line**: 64
- **Mandate**: "**LRQ = the load's per-CFLOW physical structure** (the PSQ+ORB analog): EVERY load
  cflow — scalar or vector — allocates one LRQ entry at generation and frees it at completion, out of
  order; replay reuses the same entry with a cause code; RAR registration rides the entry. **LRQ-full
  stalls cflow generation at the source** — hence no load-side NSQ and no load-side ORB. LRQSize is an
  independent Block §2 throughput parameter (I12's LRQ==VLQ tie superseded)."
- **Key identifiers**: `LRQ`, `LRQSize`, `cause code`, `generation`, `I12` (SUPERSEDED)
- **Supersedes:** I12's `LRQ == VLQ` tie.
- **Homes**: must: `LSQv2_LoadQueueReplay`, `Block` (§2 parameter), `LSQv2_LoadUnit`,
  `LSQv2_LoadQueueRAR` · should: `LSQv2_LSQParentCL`, `LSQv2_VirtualLoadQueue`
- **asserts**: "No-cycle: a stalled generator holds no LRQ entry and blocks no wake producer";
  "**Scalar loads are uniform**: 1 flow = 1 cflow = 1 LRQ entry"
- **Check hint**: LRQ §1.1/§3.1 — generation-time allocation; Block §2.2 has an `LRQSize` row that is
  NOT tied to VLQ.

## RC-A1-20 -- Load commit mirrors R1–R3
- **Source**: ADR 0043 §6a, third bullet
- **Line**: 65
- **Mandate**: "per-uop MergeBuffer writeback at the ROB head; parked/failing uops hold the entry open;
  the load's own fault (or vleff's vl truncation) plays the R2/R3 role (Spike VI_LD leaves vd[0..i-1]
  dirty at traps)."
- **Key identifiers**: `vleff`, `vl truncation`, `vd[0..i-1]`
- **Homes**: must: `LSQv2_MergeBuffer`, `LSQv2_VirtualLoadQueue`, `LSQv2_LoadUnit` ·
  should: `Block`, `LSQv2_LSQParentCL`
- **asserts**: none
- **Check hint**: MB §3.2 / VLQ §3.5 — writeback at ROB head is per-uop; fault/truncation row present.

## RC-A1-21 -- MDP/ordering gates are per-uop
- **Source**: ADR 0043 §6a, fourth bullet
- **Line**: 66
- **Mandate**: "**MDP/ordering gates are per-uop** (ss_dep/C_MA with block_ref = the predicted VSQ
  entry, C_SO, C_ST): the uop's whole cflow generation is held until the gate passes."
- **Key identifiers**: `ss_dep`, `C_MA`, `block_ref`, `C_SO`, `C_ST`
- **Homes**: must: `LSQv2_LoadUnit`, `LSQv2_StoreSetCL`, `LSQv2_LSQParentCL` ·
  should: `Block`, `LSQv2_VectorLSQ`
- **asserts**: "block_ref = the predicted VSQ entry"
- **Check hint**: LoadUnit §1.1/§3.3 — gate applied to the whole cflow generation, with block_ref typed
  as a VSQ id.

## RC-A1-22 -- MergeBuffer unchanged in shape
- **Source**: ADR 0043 §6a, fifth bullet
- **Line**: 67
- **Mandate**: "one slot per uop, per-element byte bitmap; cflow return beats write their bytes via the
  reverse bank map; re-issued cflows re-write idempotently; the exec-context call (mask+old_vd) rides
  the uop-level execute call."
- **Key identifiers**: `byte bitmap`, `reverse bank map`, `idempotent`, `mask`, `old_vd`
- **Homes**: must: `LSQv2_MergeBuffer` · should: `LSQv2_LoadUnit`, `LSQv2_VectorLSQ`
- **asserts**: "re-issued cflows re-write idempotently"
- **Check hint**: MB §1.1/§2 — one slot per uop; idempotent re-write stated.

## RC-A1-23 -- PSQ entry: single address; cross-line scalar = TWO cflows; UnalignQueue DELETED
- **Source**: ADR 0043 §7 + its `[SUPERSEDED by §15 R4]` banner
- **Line**: 69, 71
- **Mandate**: "The PSQ keeps **one address per entry** (XS-style; drops v1's in-entry `paddr2`/`cross`)."
  Live consequence (§15 R4): "A cross-line scalar store is TWO ordinary cflows, one per line, linked
  under one VSQ entry, each with its own PA and `memoryType`; there is no second-address home and no
  scalar-only path."
- **Key identifiers**: `paddr2` (STRUCK), `cross` (STRUCK), `UnalignQueue` (DELETED), `memoryType`
- **Supersedes:** the UnalignQueue; the "serves SCALAR cross-page stores only" sentence of §7 itself.
- **Homes**: must: `Block`, `LSQv2_PhysicalStoreQueue`, `LSQv2_StoreUnit` ·
  should: `LSQv2_LSQParentCL`, `LSQv2_VirtualStoreQueue`, `LSQv2_VectorLSQ`
- **asserts**: "each with its own PA and `memoryType`"; "a FENCE and a CBO are never the same VSQ entry"
  (adjacent §11 rule)
- **Check hint**: `grep -rn "UnalignQueue\|paddr2\|uq_pending\|is_frag1" LSQv2_*.md` must be 0;
  StoreUnit §3.6 emits two cflows for a crossing store.
- **ADR-GAP:** the ADR itself states "§15 R4 came later and this heading/body were never revisited — the
  fault was in this document, not in the specs." §7's heading therefore still reads "scalar cross-line =
  two cflows; vector unaligned raises" while its body still carries struck text — a home reading §7
  alone cannot tell which half is live.

## RC-A1-24 -- Vector unaligned raises address-misaligned (load and store)
- **Source**: ADR 0043 §7, vector-unaligned sentence
- **Line**: 71
- **Mandate**: "**Vector unaligned access is unsupported in LSQv2**: a vector element/flow whose address
  is not naturally aligned to its EEW raises address-misaligned (the LoadUnit/StoreUnit s0 alignment
  check gains a vector term)."
- **Key identifiers**: `address-misaligned`, `EEW`, `s0 alignment check`
- **Supersedes:** the F-61 misaligned-vector-flow merge rules (deleted at Gate 2) and the F-62
  `memory_type2` fix direction.
- **Homes**: must: `LSQv2_LoadUnit`, `LSQv2_StoreUnit`, `Block` · should: `LSQv2_VectorLSQ`
- **asserts**: none
- **Check hint**: LoadUnit §1.2 s0 and StoreUnit §2 s0 — alignment check has a vector/EEW term;
  `memory_type2` absent.

## RC-A1-25 -- Naming: nsLsElem / psLsElem (Gate-2 switch)
- **Source**: ADR 0043 §7a
- **Line**: 73, 75
- **Mandate**: "nsLsElem (non-scheduling) = the static worst-case credit count reserved at dispatch
  (XS's `numLsElem` repurposed); psLsElem (post-scheduling) = the actual allocated entry count, known at
  STA. The E4a payload, admission checks, and free-counter arithmetic switch to these names at Gate 2."
- **Key identifiers**: `nsLsElem`, `psLsElem`, `numLsElem`, `E4a`
- **Homes**: must: `Block`, `LSQv2_PhysicalStoreQueue`, `LSQv2_StoreUnit`, `LSQv2_LSQParentCL`,
  `LSQv2_LQSupport` · should: `LSQv2_VectorLSQ`, `LSQv2_StoreSetCL`
- **asserts**: "psLsElem ≤ nsLsElem" (from §11 admission rule)
- **Check hint**: `grep -c "numLsElem" LSQv2_*.md` — should survive only as the XS-historical gloss;
  `nsLsElem`/`psLsElem` present in the E4a payload row.

## RC-A1-26 -- One ROB entry per vector INSTRUCTION
- **Source**: ADR 0043 §8, lead-in
- **Line**: 77, 79
- **Mandate**: "One ROB entry per vector **instruction** (XS parity), with three companion rules"
  (Spike-grounded; `VI_ST_INDEX:1328` / `VI_LD:1245` / `VI_LDST_FF:1377`).
- **Key identifiers**: `ROB entry`, `VI_ST_INDEX`, `VI_LD`, `VI_LDST_FF`
- **Homes**: must: `Block`, `LSQv2_LSQParentCL` · should: `LSQv2_VectorLSQ`
- **asserts**: none
- **Check hint**: Block §3.5 / Parent commit rows — one ROB entry per instruction, per-uop drain beneath.

## RC-A1-27 -- R1 Head-early per-uop drain (+ §13 R1 amendment)
- **Source**: ADR 0043 §8 R1 + its `[AMENDED by §13 R5]` banner
- **Line**: 81, 138
- **Mandate**: "at the ROB head, each EXECUTED (fault-resolved) uop's VSQ entry retires and its cflows
  drain immediately in uop order, freeing PSQ credits." Amendment: "'executed' for a store now
  additionally requires its **cflows to be PSQ-resident AND its RAW check complete** — so an
  ORB-resident store holds the ROB head until it promotes."
- **Key identifiers**: `set_can_wb`, `executed`, `PSQ-resident`, `RAW check complete`, `stores_to_wb`
- **Homes**: must: `Block`, `LSQv2_VirtualStoreQueue`, `LSQv2_PhysicalStoreQueue`,
  `LSQv2_LSQParentCL` · should: `LSQv2_StoreUnit`
- **asserts**: "`set_can_wb`'s fire condition gains both conjuncts" (PSQ-resident ∧ RAW-check-complete)
- **Check hint**: VSQ §3.2 retire walk — `set_can_wb` fire condition lists executed ∧ all-cflows
  PSQ-resident ∧ check-complete.

## RC-A1-28 -- R2 Drain-then-trap with computed vstart
- **Source**: ADR 0043 §8 R2
- **Line**: 82
- **Mandate**: "a later uop's fault waits until every older sibling uop's cflows have drained, then
  traps with `vstart = uop_idx·(VLEN/EEW) + elem`. Memory state at trap is byte-exact Spike: elements
  < vstart in memory, ≥ vstart not written."
- **Key identifiers**: `vstart`, `uop_idx`, `VLEN/EEW`, `elem`
- **Homes**: must: `Block`, `LSQv2_LSQParentCL`, `LSQv2_VirtualStoreQueue` ·
  should: `LSQv2_StoreUnit`, `LSQv2_LoadUnit`, `LSQv2_MergeBuffer`
- **asserts**: "elements < vstart in memory, ≥ vstart not written"
- **Check hint**: Parent §3.1 / VSQ §3.2 — vstart formula present verbatim.

## RC-A1-29 -- R3 Post-vstart cancel
- **Source**: ADR 0043 §8 R3
- **Line**: 83
- **Mandate**: "the fault cancels younger siblings' VSQ entries and undrained cflows pre-drain;
  re-execution from `vstart` treats uops fully below vstart as no-access no-ops."
- **Key identifiers**: `vstart`, `no-access no-ops`
- **Homes**: must: `Block`, `LSQv2_VirtualStoreQueue`, `LSQv2_LSQParentCL` ·
  should: `LSQv2_PhysicalStoreQueue`, `LSQv2_VectorLSQ`
- **asserts**: none
- **Check hint**: VSQ §3.3 / Parent squash rows — cancel row names "younger siblings" + "pre-drain".

## RC-A1-30 -- vstart three-case semantics
- **Source**: ADR 0043 §8, "vstart three-case semantics"
- **Line**: 84
- **Mandate**: "(1) redirect/RAW-nuke: vstart=0 at re-execution by invariant (vstart is set only by a
  taken trap; R2 computes it at trap time at the head, never speculatively — assertable); (2)
  trap-resume: vstart IS the R2/R3 mechanism (Spike `VI_ELEMENT_SKIP` shape); (3) interrupt mid-R1-drain:
  drain-then-interrupt (the interrupt waits for the head's full drain + commit)."
- **Key identifiers**: `vstart`, `VI_ELEMENT_SKIP`, `drain-then-interrupt`
- **Homes**: must: `Block`, `LSQv2_LSQParentCL`, `LSQv2_VectorLSQ` ·
  should: `LSQv2_LoadUnit`, `LSQv2_StoreUnit`, `LSQv2_VirtualLoadQueue`
- **asserts**: "vstart is set only by a taken trap … — assertable" (the ADR marks this as an assert
  site); "Squash itself is uop-granular (no ranges to split)"
- **Check hint**: Block §8 — three cases enumerated; the invariant is stated as assertable, so a
  `test_*.py` or spec assert row should carry it.

## RC-A1-31 -- STD routing and STD-before-STA
- **Source**: ADR 0043 §8, "STD routing"
- **Line**: 85
- **Mandate**: "STD stays uop-granular (`vstd[uop]` latch); a per-cflow `write_data` loop routes bytes
  via the STA-computed element→cflow map (on the uop record / VSQ link head); ORB entries carry their
  own data bytes. **STD-before-STA**: early STD data is temp-stored in an ORB entry (data-only, no line
  yet) and read out + routed when STA computes the cflows."
- **Key identifiers**: `vstd[uop]`, `write_data`, `element→cflow map`, `data-only ORB entry`
- **Homes**: must: `LSQv2_StoreUnit`, `LSQv2_PhysicalStoreQueue`, `LSQv2_VirtualStoreQueue` ·
  should: `Block`, `LSQv2_VectorLSQ`
- **asserts**: none
- **Check hint**: StoreUnit §1.2/§5 — STD-before-STA path names a data-only ORB entry with no line.

## RC-A1-32 -- "Partial drain at head is unsound" REJECTED
- **Source**: ADR 0043 §8, closing paragraph
- **Line**: 87
- **Mandate**: "An earlier 'partial drain at head is unsound' claim was **rejected as wrong**: a
  head-of-ROB instruction cannot be squashed by younger-path events under I4; its own later-uop fault is
  the only cancel, which is the ISA-blessed partial-completion case."
- **Key identifiers**: `I4`
- **Homes**: must: `Block` · should: `LSQv2_LSQParentCL`, `LSQv2_VirtualStoreQueue`
- **asserts**: none
- **Check hint**: Block §3.5/§7 — no "unsound" caveat survives near the head-drain rule.

## RC-A1-33 -- Vector stores DO get LFST entries, CSR-gated, per-uop
- **Source**: ADR 0043 §9
- **Line**: 89, 91
- **Mandate**: "Vector stores DO get LFST entries (reversing the no-vector-MDP posture), **CSR-gated**
  by a custom register controlling whether vector stores get LFST entries. Entries are per-uop (not
  per-cflow …); vector-load SSIT query/training stays at instruction PC. Correctness remains backstopped
  by the per-cflow RAW query; the LFST path is performance-only for vectors."
- **Key identifiers**: `LFST`, `SSIT`, `CSR-gated`, `per-uop`, `64-entry LFST`
- **Homes**: must: `LSQv2_StoreSetCL`, `Block` · should: `LSQv2_LSQParentCL`, `LSQv2_LoadUnit`,
  `LSQv2_LoadQueueRAW`
- **asserts**: none
- **Check hint**: StoreSetCL §1.1 — CSR gate row + per-uop entry granularity; vector-load SSIT keyed at
  instruction PC.

## RC-A1-34 -- VSQ-only barrier placeholders + six companions
- **Source**: ADR 0043 §10, first bullet
- **Line**: 95
- **Mandate**: "FENCE and aq-load anchors occupy ONLY a VSQ entry — no PSQ slot, no free-list credit,
  never NSQ/ORB." Companions: "`barrier_processed` on the VSQ entry ctrl; the addr-ready frontier holds
  at `barrier ∧ ¬processed`; the visibility frontier gains the barrier clause; the drain gate
  holds/skips on the VSQ flag (a processed barrier retires with its rob_idx — no pop exists); H1's
  no-op-pop classes lose the barrier class; placeholders are scalar-only (RVV vector memory carries no
  aq/rl). rl-stores/aq-AMOs keep real PSQ entries."
- **Key identifiers**: `barrier_processed`, `no-op-pop classes`, `H1`
- **Supersedes:** ADR 0041's PSQ-slot shape for pure placeholders.
- **Homes**: must: `Block`, `LSQv2_VirtualStoreQueue`, `LSQv2_LSQParentCL` ·
  should: `LSQv2_StoreUnit`, `LSQv2_LoadUnit`, `LSQv2_PhysicalStoreQueue`
- **asserts**: "the addr-ready frontier holds at `barrier ∧ ¬processed`"; "placeholders are scalar-only"
- **Check hint**: VSQ §1.1/§3.x — `barrier_processed` ctrl bit; the three frontiers each carry a barrier
  clause; H1 no-op-pop class list has no barrier class.

## RC-A1-35 -- VSQ-id ordering frontiers; sq_snap is a VSQ id
- **Source**: ADR 0043 §10, second bullet
- **Line**: 96
- **Mandate**: "st_addr_ready, drain, and visibility are VSQ-id prefix pointers published by the parent;
  `sq_snap` becomes a VSQ id; C_ST/C_SMF/C_MA/AMO-DRAIN arithmetic is `is_not_before(frontier, sq_snap)`
  over VSQ ids — the age matrix's space."
- **Key identifiers**: `st_addr_ready`, `drain_frontier`, `visibility_frontier`, `sq_snap`,
  `is_not_before`
- **Supersedes / closes:** fixes C-5/F-7; dissolves A-4.
- **Homes**: must: `Block`, `LSQv2_LSQParentCL`, `LSQv2_LoadUnit`, `LSQv2_LoadQueueRAW`,
  `LSQv2_PhysicalStoreQueue` · should: `LSQv2_VirtualStoreQueue`, `LSQv2_LoadQueueReplay`
- **asserts**: "C_ST/C_SMF/C_MA/AMO-DRAIN arithmetic is `is_not_before(frontier, sq_snap)`"
- **Check hint**: Parent §3.4 publication table — three (later four, per G-3) VSQ-id prefix pointers;
  `sq_snap` typed as a VSQ id everywhere.

## RC-A1-36 -- AMO-DRAIN, scope AMO+LR+SC
- **Source**: ADR 0043 §10, third bullet
- **Line**: 97
- **Mandate**: "the atomic's load half is marked `aq_class` at dispatch (from the frozen `is_atomic`), so
  the existing C_ST cause holds its PA read until `drain_frontier ≥ sq_snap`. At pass, the forward window
  is provably empty … and the RMW hook fires exactly once. NC/MMIO atomics fault (C-8) instead of
  draining. The SQ half is a real PSQ entry (one cflow) holding the frontiers as an ordinary store."
- **Key identifiers**: `aq_class`, `is_atomic`, `C_ST`, `drain_frontier`, `RMW hook`
- **Homes**: must: `Block`, `LSQv2_LoadUnit`, `LSQv2_StoreUnit`, `LSQv2_PhysicalStoreQueue`,
  `LSQv2_LSQParentCL` · should: `LSQv2_LoadQueueRAW`, `LSQv2_StoreSetCL`
- **asserts**: "the RMW hook fires exactly once"
- **Check hint**: LoadUnit §1.1/§1.2 — `aq_class` latched at dispatch from the frozen `is_atomic`;
  C_ST row holds until `drain_frontier ≥ sq_snap`.

## RC-A1-37 -- Retention package (XS blanket NoSpec+BlockBack REJECTED)
- **Source**: ADR 0043 §10, fourth bullet
- **Line**: 98
- **Mandate**: "XS's blanket NoSpec+BlockBack is **rejected** …; v2 keeps per-instruction aq/rl marks +
  placeholders. The ROB-head aq-disable timing is kept with the delta recorded. A placeholder VSQ entry
  carries the anchor's rob_idx (an aq-load anchor shares the load's rob_idx — what makes
  `nonSpecInstReady` routing work). The squash fan-out gains LoadUnit/StoreUnit rows (rsv clear via the
  rob_idx boundary; redirect-register publisher named)."
- **Key identifiers**: `NoSpec+BlockBack` (REJECTED), `nonSpecInstReady`, `rob_idx`, `redirect-register`
- **Homes**: must: `Block`, `LSQv2_LSQParentCL`, `LSQv2_LoadUnit`, `LSQv2_StoreUnit`,
  `LSQv2_VirtualStoreQueue` · should: `LSQv2_StoreSetCL`
- **asserts**: none
- **Check hint**: Parent §3.2 squash fan-out has LoadUnit and StoreUnit rows naming a rob_idx boundary
  and a named redirect-register publisher.

## RC-A1-38 -- C-6 SC verdict and C-7 sc_eval armed-intent (unchanged from Analyzer C)
- **Source**: ADR 0043 §10, C-6/C-7 clause
- **Line**: 98
- **Mandate**: "C-6 (SC verdict = `valid ∧ same-line ∧ LR-older`) and C-7 (`sc_eval` armed-intent,
  polled under `sc_rec.valid ∧ addrValid`) ride along unchanged from Analyzer C."
- **Key identifiers**: `sc_eval`, `sc_rec.valid`, `addrValid`, `LR-older`
- **Homes**: must: `LSQv2_LoadUnit`, `LSQv2_StoreUnit` · should: `Block`, `LSQv2_PhysicalStoreQueue`
- **asserts**: "SC verdict = `valid ∧ same-line ∧ LR-older`"; "`sc_eval` … polled under
  `sc_rec.valid ∧ addrValid`"
- **Check hint**: LoadUnit/StoreUnit SC rows — both predicates verbatim.

## RC-A1-39 -- C-2 RMW hook and its pair transport
- **Source**: ADR 0043 §10 AMO package, C-2
- **Line**: 102
- **Mandate**: "LoadUnit §1.2 gains an internal `amo_old_value(sq_phys_idx, data, size)` call fired at
  the completing `is_amo_half` cflow's final completion (same once-per-completion discipline as
  `set_reservation`); StoreUnit keeps an `amo_rec[sq_phys_idx] = {rs2, amo_op, size, old, fired}` written
  at STD accept and completed by that call, then issues the slot's ONE `write_data` with `f(old, rs2)`.
  Pair transport: the AMO's `sq_phys_idx` reaches LoadUnit via the Q-5′ dispatch-latched pending table
  (keyed by `lq_idx`); dispatch allocates the SQ half first and stamps its position into the LQ half's
  pending record."
- **Key identifiers**: `amo_old_value`, `is_amo_half`, `set_reservation`, `amo_rec`, `sq_phys_idx`,
  `lq_idx`, `Q-5′ pending table`
- **Homes**: must: `LSQv2_LoadUnit`, `LSQv2_StoreUnit`, `LSQv2_LSQParentCL` ·
  should: `Block`, `LSQv2_PhysicalStoreQueue`
- **asserts**: "then issues the slot's ONE `write_data`" (single-write per AMO slot)
- **Check hint**: LoadUnit §1.2 has `amo_old_value`; StoreUnit has `amo_rec` with the 5-field shape;
  Parent W1 latches `sq_phys_idx` keyed by `lq_idx`.

## RC-A1-40 -- C-3 single-write discipline for atomic slots
- **Source**: ADR 0043 §10 AMO package, C-3
- **Line**: 103
- **Mandate**: "STD accept for an `is_atomic` slot does NOT call PSQ `write_data`; the RMW result is the
  slot's only data write (PSQ §3.2's double-write hard assert holds by construction)."
- **Key identifiers**: `is_atomic`, `write_data`, `double-write hard assert`
- **Homes**: must: `LSQv2_StoreUnit`, `LSQv2_PhysicalStoreQueue` · should: `Block`
- **asserts**: "PSQ §3.2's double-write hard assert holds by construction"
- **Check hint**: StoreUnit STD-accept row skips `write_data` for `is_atomic`; PSQ §3.2 keeps the assert.

## RC-A1-41 -- C-4 retired by R1 (AMO VSQ entry retires only when executed)
- **Source**: ADR 0043 §10 AMO package, C-4
- **Line**: 104
- **Mandate**: "the retire-but-never-`committed` hang is closed by R1's executed-gated per-uop retire
  (an AMO's VSQ entry retires only when executed — the RMW has landed — so the head drain can never pass
  an un-`allValid` slot)."
- **Key identifiers**: `allValid`, `executed`, `set_can_wb`
- **Homes**: must: `LSQv2_VirtualStoreQueue`, `Block` · should: `LSQv2_LSQParentCL`, `LSQv2_StoreUnit`
- **asserts**: none
- **Check hint**: VSQ §3.2 retire gate carries the `executed` conjunct (same site as RC-A1-27).

## RC-A1-42 -- C-9 misaligned AMO raises
- **Source**: ADR 0043 §10 AMO package, C-9
- **Line**: 105
- **Mandate**: "an AMO/SC whose address is not aligned to its size (2/4/8 B) completes with
  `FaultInfo(addr_misaligned)` — no fragment split, no second translate."
- **Key identifiers**: `FaultInfo(addr_misaligned)`, `2/4/8 B`
- **Homes**: must: `LSQv2_LoadUnit`, `LSQv2_StoreUnit` · should: `Block`, `LSQv2_PhysicalStoreQueue`
- **asserts**: none
- **Check hint**: LoadUnit/StoreUnit s0 alignment row — AMO/SC size alignment produces
  `FaultInfo(addr_misaligned)`.

## RC-A1-43 -- C-10 atomic translate command class (3-valued is_load)
- **Source**: ADR 0043 §10 AMO package, C-10
- **Line**: 106
- **Mandate**: "`translate_req`'s `is_load` becomes a 3-valued command (`ld`/`st`/`atom_w`, XS
  `TlbCmd.atom_write` parity for non-LR atomics) so store-only pages fault with the store class; owned
  by the DTLBProbeCL E2 addendum."
- **Key identifiers**: `translate_req`, `is_load`, `atom_w`, `TlbCmd.atom_write`, `E2 addendum`
- **Homes**: must: `DTLBProbeCL` (E2 addendum — OUT OF the LSQv2 alias set), `LSQv2_LoadUnit`,
  `LSQv2_StoreUnit` · should: `Block`, `LSQv2_PhysicalStoreQueue`
- **asserts**: none
- **Check hint**: `translate_req` payload row — `is_load` enumerated as `ld`/`st`/`atom_w`.
- **ADR-GAP:** home `DTLBProbeCL` is not an `LSQv2_*` spec; no alias exists in the block→spec map, so
  the checkable home for this ruling inside the LSQv2 set is only the caller-side payload row.

## RC-A1-44 -- C-8 NC/MMIO atomics fault
- **Source**: ADR 0043 §10 AMO package, C-8
- **Line**: 107
- **Mandate**: "the predicate is `¬isCacheable(memory_type)`; the load half completes with the
  access-fault FaultInfo, the store half takes `write_addr(has_exception=True)` + no-op drain; applies to
  LR/SC alike."
- **Key identifiers**: `isCacheable`, `memory_type`, `has_exception`, `no-op drain`
- **Homes**: must: `LSQv2_LoadUnit`, `LSQv2_StoreUnit` · should: `Block`, `LSQv2_PhysicalStoreQueue`
- **asserts**: "the store half takes `write_addr(has_exception=True)` + no-op drain"
- **Check hint**: LoadUnit/StoreUnit NC/MMIO row names `¬isCacheable(memory_type)` and the
  `has_exception=True` `write_addr` call.

## RC-A1-45 -- TLBI: stale-on-entry + epoch (no squash)
- **Source**: ADR 0043 §11, first bullet
- **Line**: 111
- **Mandate**: "stale marks live on LRQ (load cflows) / PSQ+ORB (store cflows) entries — every
  translated thing is housed; both frontiers hold at stale entries; per-entry re-translation;
  epoch-stamped translate responses (ADR 0022 tag + epoch) so a re-issue can never consume the
  pre-invalidation result; `tlbi_sync_comp` = zero stale entries across the three structures."
- **Key identifiers**: `stale`, `mark_stale`, `stale_epoch`, `xlate_epoch`, `tlbi_sync_comp`, `ADR 0022`
- **Homes**: must: `LSQv2_LoadQueueReplay`, `LSQv2_PhysicalStoreQueue`, `LSQv2_LSQParentCL`, `Block` ·
  should: `LSQv2_LoadUnit`, `LSQv2_StoreUnit`, `LSQv2_LoadQueueRAW`, `LSQv2_VirtualStoreQueue`
- **asserts**: "`tlbi_sync_comp` = zero stale entries across the three structures"; "epoch-stamped
  translate responses (ADR 0022 tag + epoch)" → a line naming a translate response names both a tag and
  an epoch
- **Check hint**: LRQ §2/§3.6, PSQ §3.9, Parent §1.6/§3.6, Block §8 — `stale` bit + `stale_epoch` +
  `tlbi_sync_comp` present; both frontiers carry a stale hold.

## RC-A1-46 -- Violation register: class-pending bits
- **Source**: ADR 0043 §11, second bullet
- **Line**: 112
- **Mandate**: "one payload register + RAW/RAR class-pending bits; detectors never drop their own
  detections; same-class retry dropped only when its window is covered (RAW always — inclusive-squash
  anchor law; RAR only vs an older-or-equal pending anchor); StoreSet trains per presented payload. ADR
  0003's frozen port untouched."
- **Key identifiers**: `class-pending bits`, `inclusive-squash anchor law`, `ADR 0003`
- **Homes**: must: `LSQv2_LoadQueueRAW`, `LSQv2_LoadQueueRAR`, `LSQv2_StoreSetCL`, `Block` ·
  should: `LSQv2_LoadUnit`, `LSQv2_LSQParentCL`
- **asserts**: "detectors never drop their own detections"
- **Check hint**: RAW §1.1/§3.x and RAR §1.1 — one payload register + two class-pending bits; drop rule
  differs per class (RAW always / RAR older-or-equal).

## RC-A1-47 -- Addressed CBOs are real PSQ entries
- **Source**: ADR 0043 §11, third bullet
- **Line**: 113
- **Mandate**: "cbo.zero = a real cflow of zero bytes; clean/flush/inval = real entries with whole-line
  bitmaps and no data, drain issues the maintenance action; a FENCE and a CBO are never the same VSQ
  entry — the dual-class encoding dissolves. Addressless ops stay VSQ-only."
- **Key identifiers**: `cbo.zero`, `cbo.clean/flush/inval`, `whole-line bitmap`, `dual-class encoding`
- **Homes**: must: `LSQv2_PhysicalStoreQueue`, `LSQv2_StoreUnit`, `LSQv2_VirtualStoreQueue`, `Block` ·
  should: `LSQv2_LSQParentCL`
- **asserts**: "a FENCE and a CBO are never the same VSQ entry"
- **Check hint**: StoreUnit §2/§5 — addressed CBO allocates a real PSQ entry; VSQ entry has no dual-class
  encoding field.

## RC-A1-48 -- Scalar misaligned: IN-LINE native (live half of the §11 bullet)
- **Source**: ADR 0043 §11, fourth bullet (the struck half is superseded by §15 R4)
- **Line**: 114
- **Mandate**: "the live half of this bullet is the **in-line** rule …: in-line misalignment is one
  bank-mapped entry (the per-byte map represents it natively), and loads are symmetric (high-side
  completion splice at line granularity)."
- **Key identifiers**: `bank-mapped entry`, `high-side completion splice`
- **Supersedes:** v1's `paddr2`; the "one entry + second PA in the UnalignQueue" line-crossing sentence
  (superseded in full by §15 R4).
- **Homes**: must: `LSQv2_StoreUnit`, `LSQv2_LoadUnit`, `LSQv2_PhysicalStoreQueue` · should: `Block`
- **asserts**: none
- **Check hint**: StoreUnit §2 / LoadUnit §1.2 — in-line misalignment handled by the per-byte bank map;
  `UnalignQueue`/`xhold` absent.

## RC-A1-49 -- Store admission: credit edge + NSQ slack
- **Source**: ADR 0043 §11, fifth bullet
- **Line**: 115
- **Mandate**: "admission = VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free), credits at the admission
  edge; the free list can never go negative (psLsElem ≤ nsLsElem)."
- **Key identifiers**: `nsLsElem`, `psLsElem`, `VSQ-free`, `NSQ-slot-free`
- **Homes**: must: `LSQv2_LSQParentCL` (W1), `LSQv2_PhysicalStoreQueue`, `Block` ·
  should: `LSQv2_LQSupport`, `LSQv2_VirtualStoreQueue`
- **asserts**: "psLsElem ≤ nsLsElem"; "credits at the admission edge"
- **Check hint**: Parent W1 admission row — the conjunction verbatim, with `vsq_id` key per §20 M2 (see
  RC-A1-84).

## RC-A1-50 -- Cflow translate Nack: entry-driven retry
- **Source**: ADR 0043 §11, sixth bullet
- **Line**: 116
- **Mandate**: "a Nacked cflow keeps its mark in the PSQ/ORB entry (same machinery as TLBI stale) and
  drives its own re-translation; the VectorLSQ uop record frees at loop end — the entry is the retry
  producer."
- **Key identifiers**: `Nack`, `loop end`, `PSQ/ORB entry mark`
- **Homes**: must: `LSQv2_PhysicalStoreQueue`, `LSQv2_StoreUnit`, `LSQv2_VectorLSQ` ·
  should: `Block`, `LSQv2_LoadQueueReplay`, `LSQv2_LoadUnit`
- **asserts**: none
- **Check hint**: PSQ §3.9 / StoreUnit §2 — Nack keeps the entry mark and the entry is the retry
  producer (not the VectorLSQ uop record).

## RC-A1-51 -- fu_early_complete: entry-deduped compensation
- **Source**: ADR 0043 §11, seventh bullet
- **Line**: 117
- **Mandate**: "one compensating real-complete per early, deduped by the LRQ entry (early_fired bit);
  fired at final completion or kill; replays don't re-early; NC cflows never probe."
- **Key identifiers**: `fu_early_complete`, `early_fired`, `real-complete`
- **Homes**: must: `LSQv2_LoadQueueReplay`, `LSQv2_LoadUnit` · should: `Block`, `LSQv2_MergeBuffer`
- **asserts**: "replays don't re-early"; "NC cflows never probe"
- **Check hint**: LRQ §1.1/§3.x — `early_fired` bit; compensation fires at final completion or kill only.

## RC-A1-52 -- Credit-metered sizing (per-uop bounds only)
- **Source**: ADR 0043 §11, eighth bullet
- **Line**: 118
- **Mandate**: "correctness constraints are per-uop bounds only (PSQCredits = PSQ+ORB ≥ MaxFlowNum; LRQ ≥
  MaxFlowNum; MB ≥ 8); no instruction-level PSQ constraint (credit metering + NSQ replace it); RAR/RAW
  are throughput knobs (occupancy ≤ LRQSize), hard rule ≥ 2; XS sizes at VLEN=128 parity, VLEN-tiered
  above."
- **Key identifiers**: `PSQCredits`, `MaxFlowNum`, `LRQSize`, `MB ≥ 8`
- **Homes**: must: `Block` (§2 parameters) · should: `LSQv2_PhysicalStoreQueue`,
  `LSQv2_LoadQueueReplay`, `LSQv2_MergeBuffer`
- **asserts**: "PSQCredits = PSQ+ORB ≥ MaxFlowNum"; "LRQ ≥ MaxFlowNum"; "MB ≥ 8"
- **Check hint**: Block §2.2/§2.6 — the three bounds present; no instruction-level PSQ bound row.

## RC-A1-53 -- Parent status publication table: rob_head, tlb_walk_done, mb_free_count; st_data_ready_vec RETIRED
- **Source**: ADR 0043 §11, ninth bullet
- **Line**: 119
- **Mandate**: "rob_head (C_SO wake — a strictly-ordered load completes only when it IS the head) and
  tlb_walk_done (an epoch/event pulse re-arming stale entries' re-translation, Q30) join the publication
  table; mb_free_count joins the admission conjunction; **st_data_ready_vec is RETIRED** (its only
  consumer, the non-strict C_MA single-slot disjunct, is superseded by Q21's per-uop gate)."
- **Key identifiers**: `rob_head`, `tlb_walk_done`, `mb_free_count`, `st_data_ready_vec` (RETIRED), `Q21`
- **Homes**: must: `LSQv2_LSQParentCL` · should: `Block`, `LSQv2_LoadUnit`, `LSQv2_MergeBuffer`
- **asserts**: "a strictly-ordered load completes only when it IS the head"
- **Check hint**: Parent §3.4 publication table has `rob_head` + `tlb_walk_done`; admission conjunction
  has `mb_free_count`; `grep -c st_data_ready_vec LSQv2_*.md` = 0.

## RC-A1-54 -- Exec-context call ratified (B-4's fix)
- **Source**: ADR 0043 §11, tenth bullet
- **Line**: 120
- **Mandate**: "`vec_exec_context(tid, mb_index, vma_mask, old_vd)` fired with `execute_vec_load`; the MB
  slot gains mask/has_mask; completion counts `[vstart, min(vl,vl_eff)) ∩ mask`."
- **Key identifiers**: `vec_exec_context`, `mb_index`, `vma_mask`, `old_vd`, `has_mask`
- **Homes**: must: `LSQv2_MergeBuffer`, `LSQv2_LoadUnit`, `LSQv2_VectorLSQ` ·
  should: `Block`, `LSQv2_VirtualLoadQueue`
- **asserts**: "completion counts `[vstart, min(vl,vl_eff)) ∩ mask`"
- **Check hint**: MB §1.1/§3.2 — `mask`/`has_mask` fields; the call signature verbatim at the execute
  edge.

## RC-A1-55 -- Per-uop create_vec_load (Q40)
- **Source**: ADR 0043 §11, eleventh bullet
- **Line**: 121
- **Mandate**: "uop k's `create_vec_load` fires when uop k's bitmap fills (not the instruction's); the
  vector scoreboard ready-bit is per-uop-destination; vstart-resume uops below vstart re-issue with
  no-access semantics."
- **Key identifiers**: `create_vec_load`, `per-uop-destination`, `no-access`
- **Homes**: must: `LSQv2_MergeBuffer`, `LSQv2_LoadUnit`, `LSQv2_VectorLSQ` · should: `Block`
- **asserts**: none
- **Check hint**: MB §3.2 / LoadUnit §3.1a — per-uop trigger on uop k's bitmap fill.

## RC-A1-56 -- §11 TLBI: squash-on-TLBI REJECTED, stale-on-entry + epoch stands
- **Source**: ADR 0043 §11 closing bullet
- **Line**: 123
- **Mandate**: "**§11 — the TLBI path: squash-on-TLBI is REJECTED; stale-on-entry + epoch stands.**"
  Grounds: (i) "`tlbi_inv` is **not** a CMO instruction … but a **core-external** invalidation arriving as
  a snooped packet flagged `isTlbiExtSync()` (gem5 `LSQ::recvTimingSnoopReq`), carrying only `tid`; so
  'cancel everything younger' is undefined"; (ii) "The mark is the **stronger** primitive: it reaches a
  store whose instruction has **retired but not yet drained**"; (iii) "The fence-completion condition
  already exists as `tlbi_sync_comp`".
- **Key identifiers**: `isTlbiExtSync()`, `recvTimingSnoopReq`, `tlbi_sync_comp`, `TLBI_EXT_SYNC_COMP`
- **Homes**: `Homes:` clause in ADR — "ADR 0021 C3 (cited) · Parent §1.6/§3.6 · LRQ §2/§3.6 · PSQ §3.9 ·
  Block §8" → must: `LSQv2_LSQParentCL`, `LSQv2_LoadQueueReplay`, `LSQv2_PhysicalStoreQueue`, `Block`
- **asserts**: "`entry.valid() && entry.hasRequest()`" (the retired-not-drained store the mark reaches);
  "The parked-pass problem dissolves — no unhoused pipeline passes exist"
- **Check hint**: Parent §1.6 trigger/§3.6 barrier; PSQ §3.9; LRQ §3.6; Block §8 — no squash-on-TLBI
  branch anywhere; `tlbi_sync_comp` defined as zero stale entries.

---

## RC-A1-57 -- §12 R1: sq_snap includes the instruction's own reserves
- **Source**: ADR 0043 §12 R1
- **Line**: 130
- **Mandate**: "`sq_snap` = the VSQ allocation frontier at the **instruction's** dispatch position,
  taken **before the instruction's own SQ/LQ halves reserve**." Consequences: (a) an AMO's own SQ half
  lands at `vsq_id ≥ sq_snap`, so `C_ST`'s `drain_frontier ≥ sq_snap` requires only strictly-older stores
  drained; (b) the forwarding window `vsq_id < sq_snap` excludes the pair by construction; (c) ordinary
  loads unchanged; (d) an `aq`-load anchor excludes its own placeholder. "The `pair_vsq_ref`/I16 guard
  stays as the general same-instruction rule."
- **Key identifiers**: `sq_snap`, `pair_vsq_ref`, `I16`, `vsq_id`, `C_ST`, `drain_frontier`
- **Homes**: `Homes:` verbatim — "Block §0/§3.6/§7 · LoadUnit §0/§3.9 · VSQ §0/§3.3a/§3.3b · RAW §0 ·
  Parent §1.2a/§3.4 · PSQ §1.1 · LRQ §3.2 · StoreUnit §0/§7" plus apply-row "Block §3.5(a)/§6.3,
  LoadUnit §1.1/§3.9, VSQ §2/§3.2" → must: `Block`, `LSQv2_LoadUnit`, `LSQv2_VirtualStoreQueue`,
  `LSQv2_LoadQueueRAW`, `LSQv2_LSQParentCL`, `LSQv2_PhysicalStoreQueue`, `LSQv2_LoadQueueReplay`,
  `LSQv2_StoreUnit`
- **asserts**: "an AMO's own SQ half lands at `vsq_id ≥ sq_snap`"; "the forwarding window
  `vsq_id < sq_snap` excludes the pair by construction"
- **Check hint**: LoadUnit §1.1/§3.9 — `sq_snap` snapshot taken pre-own-reserve; Block §6.3 AMO-DRAIN
  row uses `drain_frontier ≥ sq_snap`.

## RC-A1-58 -- §12 R2: the PSQ owns PSQCredits; the parent's FF is DELETED
- **Source**: ADR 0043 §12 R2
- **Line**: 131
- **Mandate**: "`free_credits` lives in the PSQ (init `PSQSize + ORBSize`); the parent's
  `state_psq_credits` FF is **deleted** and the parent **reads** PSQ `free_credits` combinationally for
  the admission test (`credits ≥ nsLsElem ∨ NSQ-slot-free`)". All mutators are PSQ-side: parent W1
  `reserve_credits(−nsLsElem)`; StoreUnit STA release (`+nsLsElem − psLsElem`); PSQ drain frees (`+1`)";
  the cancel increment rides the parent's existing PSQ squash-fan-out row.
- **Key identifiers**: `free_credits`, `state_psq_credits` (DELETED), `reserve_credits`, `PSQSize`,
  `ORBSize`
- **Supersedes:** the parent's `state_psq_credits` FF.
- **Homes**: `Homes:` verbatim — "Block §0/§2.2/§2.6 · PSQ §0/§1.1/§1.2/§2/§5/§7 · Parent §2/§1.2a/§3.1 ·
  LQSupport §0/§1.1a/§5 · VSQ §0/§1.1/§1.3/§2/§5 · VLQ §1.1/§1.2 · VectorLSQ §0 · StoreUnit §7 ·
  StoreSetCL §5" → must: `Block`, `LSQv2_PhysicalStoreQueue`, `LSQv2_LSQParentCL`, `LSQv2_LQSupport`,
  `LSQv2_VirtualStoreQueue`, `LSQv2_VirtualLoadQueue`, `LSQv2_VectorLSQ`, `LSQv2_StoreUnit`,
  `LSQv2_StoreSetCL`
- **asserts**: "init `PSQSize + ORBSize`"; "LQSupport §1.1a re-worded to 'the PSQ's counter, read by the
  parent'"
- **Check hint**: `grep -c state_psq_credits LSQv2_*.md` = 0; PSQ §1.1 owns `free_credits`; Parent reads
  it (§1.2a) rather than holding it; LQSupport §1.1a wording.

## RC-A1-59 -- §12 R3: LRQ entries allocate at GENERATION
- **Source**: ADR 0043 §12 R3
- **Line**: 132
- **Mandate**: "every load cflow allocates its LRQ slot **at generation** … The s3 `enqueue` edge is the
  **replay re-enqueue only** (cause/`block_ref` rewrite, `sched_index` reuse — never a second slot);
  `LRQ:94`'s 'FreeList empty at s3 ⇒ hard raise' moves to **generation**; the multi-generator race closes
  by stating the hold as `free_count ≥ k` where k = cflows generating this cycle (≤ `LoadPorts`), with an
  atomic combined prealloc".
- **Key identifiers**: `generation`, `s3 enqueue`, `replay re-enqueue`, `sched_index`, `free_count`,
  `k`, `LoadPorts`
- **Homes**: `Homes:` verbatim — "Block §2.3/§7 · LRQ §1.1/§3.1/§7 · LoadUnit §1.0/§1.2/§3.1a · LQSupport
  §1.1/§3.5 · Parent §1.2b" → must: `Block`, `LSQv2_LoadQueueReplay`, `LSQv2_LoadUnit`,
  `LSQv2_LQSupport`, `LSQv2_LSQParentCL`
- **asserts**: "`free_count ≥ k` where k = cflows generating this cycle (≤ `LoadPorts`)"; "never a second
  slot"
- **Check hint**: LRQ §1.1/§3.1 — allocation site is generation; the s3 edge is labelled replay
  re-enqueue; the "FreeList empty ⇒ hard raise" text is at generation, not s3.

## RC-A1-60 -- §12 R4: VSQ RETIRE and FREE are two named events; the slot frees at fully-drained
- **Source**: ADR 0043 §12 R4
- **Line**: 133
- **Mandate**: "**RETIRE** … fires `set_can_wb`, advances a **retire pointer**, feeds `stores_to_wb`/fence.i
  — the entry **stays `allocated`**. **FREE/DEALLOC** (link list drained ∧ freed ∧ ORB-empty, PSQ §3.5):
  clears `allocated`, advances the **dealloc pointer** (= the current `state_deq_ptr`), feeds `vsq_free`
  and the drain frontier." Fix `VSQ:94`'s "clear `allocated` at retire".
- **Key identifiers**: `RETIRE`, `FREE/DEALLOC`, `set_can_wb`, `retire pointer`, `dealloc pointer`,
  `state_deq_ptr`, `allocated`, `stores_to_wb`, `vsq_free`
- **Homes**: `Homes:` verbatim — "Block §0/§2.6/§3.6/§7/§8 · VSQ §0/§1.1/§1.2/§3.2/§7 · PSQ
  §1.1/§1.2/§2/§3.5 · Parent §1.2b/§2/§3.4" → must: `Block`, `LSQv2_VirtualStoreQueue`,
  `LSQv2_PhysicalStoreQueue`, `LSQv2_LSQParentCL`
- **asserts**: "An entry holds its **slot and its VSQ-id age key** from enqueue to fully-drained";
  "a uop holds a VSQ slot dispatch→drained (VSQ 128 vs PSQ 64 ⇒ 2× headroom)"
- **Check hint**: VSQ §1.2/§3.2 — two pointers (retire/dealloc) named distinctly; `allocated` cleared only
  at FREE.

---

## RC-A1-61 -- §13 R5: the I18 visibility hold, unified
- **Source**: ADR 0043 §13 R5
- **Line**: 137
- **Mandate**: "The load's RAW registration AND release key on the **visibility condition** — an older
  store that is **neither (PSQ-resident ∧ its RAW check complete) nor drained** … This **subsumes the
  addr-ready condition** … The **store's RAW check fires when the store enters the PSQ** (STA s1 for
  straight-to-PSQ; **PSQ promotion** for ORB-routed)."
- **Key identifiers**: `RAW registration`, `RAW release`, `visibility condition`, `visibility_frontier`,
  `PSQ-resident`, `check complete`, `PSQ promotion`, `sta_done`
- **Homes**: `Homes:` verbatim — "Block §0/§3.6/§7/§8 · RAW §0/§1.1/§1.4/§3.1/§3.2 · LRQ §1.2/§3.2/§3.2a ·
  PSQ §0/§1.2/§3.4/§3.6/§3.8 · Parent §3.4 · LoadUnit §3.4 · VSQ §3.2/§3.3b · VLQ §7" →
  must: `Block`, `LSQv2_LoadQueueRAW`, `LSQv2_LoadQueueReplay`, `LSQv2_PhysicalStoreQueue`,
  `LSQv2_LSQParentCL`, `LSQv2_LoadUnit`, `LSQv2_VirtualStoreQueue`, `LSQv2_VirtualLoadQueue`
- **asserts**: "an addr-unknown store has **no PSQ entry yet** (allocation is at STA)"
- **Check hint**: RAW §1.4/§3.1 — registration and release both key on the visibility condition, not on
  addr-ready.
- **ADR-GAP:** the ADR records "**[SUPERSEDED IN PART by §20 M1: … §20 M1 adds an explicit `sta_done`
  conjunct to each.]**" — `sta_done` is introduced by §20, which is OUTSIDE this unit's range, so the
  live predicate cannot be fully stated from §13 alone. The ADR here notes the defect ("both facts this
  ruling rests on are empty-set universals and read TRUE for a pre-STA store") but does not supply the
  `sta_done` text in lines 1–179.

## RC-A1-62 -- §13 R1 AMENDED: retire requires PSQ-residency AND RAW-check-complete
- **Source**: ADR 0043 §13, "R1 AMENDED (this ruling)"
- **Line**: 138
- **Mandate**: "a store **retires only when its cflows are PSQ-resident AND its RAW check has completed**
  (`set_can_wb`'s fire condition gains both conjuncts). An ORB-resident store therefore **holds the ROB
  head** until it promotes; a younger load is held **by program order**, so **no separate load retire-gate
  is needed** … The *check-completed* conjunct covers the check's P0–P3 latency".
- **Key identifiers**: `set_can_wb`, `PSQ-resident`, `RAW check complete`, `P0–P3`
- **Homes**: `Homes:` verbatim — "Block §0/§2.6/§3.1/§7 · PSQ §1.1/§1.2/§3.4 · VSQ §0/§1.1/§1.2 ·
  Parent §1.2b" → must: `Block`, `LSQv2_PhysicalStoreQueue`, `LSQv2_VirtualStoreQueue`,
  `LSQv2_LSQParentCL`
- **asserts**: "`set_can_wb`'s fire condition gains both conjuncts"; "no separate load retire-gate is
  needed"
- **Check hint**: VSQ §3.2 / PSQ §3.4 — `set_can_wb` gate lists PSQ-residency ∧ check-complete (the
  P0–P3 latency).

## RC-A1-63 -- Row-6b park REPLACED; RAW nuke is squash + refetch unconditionally
- **Source**: ADR 0043 §13, "The row-6b park is REPLACED"
- **Line**: 139
- **Mandate**: "no in-place s2 re-query loop for the visibility case (the park stays for the D-Cache
  wait, LoadUnit row 5). **On a violation the RAW nuke is squash + refetch, unconditionally** — both
  triggers (a RAW violation and RAR's `flushAfter`) are redirects to the load's own PC via the anchor
  law's `rob_idx + sre_id + pc` payload, so the nuked load **re-executes as a fresh dynamic instance with
  a fresh generation-time LRQ entry**."
- **Key identifiers**: `row-6b park` (REPLACED), `s2 re-query`, `flushAfter`, `rob_idx + sre_id + pc`,
  `sre_id`
- **Supersedes:** the phrase "the load replays from its LRQ entry's stored VA" (struck by §14 G-6 for
  the nuke case; survives only for a LIVE-ENTRY LRQ replay).
- **Homes**: `Homes:` verbatim — "Block §0/§7 · RAR §0/§5 · RAW §7 · LoadUnit §3.4/§3.5" →
  must: `Block`, `LSQv2_LoadQueueRAR`, `LSQv2_LoadQueueRAW`, `LSQv2_LoadUnit`
- **asserts**: none
- **Check hint**: LoadUnit §3.4 (no s2 re-query loop) / §3.5 (nuke = squash + refetch);
  `grep -n "replays from its LRQ entry" LSQv2_*.md` = 0 except live-entry contexts.

## RC-A1-64 -- Accepted cost: ORB's ROB-freeing benefit is reduced
- **Source**: ADR 0043 §13, "Accepted cost (recorded per the ruling)"
- **Line**: 140
- **Mandate**: "the ORB's ROB-freeing benefit is **reduced** — an ORB-resident store holds the ORB head
  until it promotes, bounded by PSQ drain progress. This is a deliberate trade against the row-6b park's
  pipe-instance stall."
- **Key identifiers**: none new (cost record)
- **Homes**: `Homes:` verbatim — "Block §0 · PSQ §3.6 · VSQ §0" → must: `Block`,
  `LSQv2_PhysicalStoreQueue`, `LSQv2_VirtualStoreQueue`
- **asserts**: none
- **Check hint**: Block §0 — the trade-off is recorded as an accepted cost, not an open item.

## RC-A1-65 -- §13 R6: vecMode = SEGMENT ∧ nf = 0 is a hard-raise
- **Source**: ADR 0043 §13 R6
- **Line**: 141
- **Mandate**: "**R6 — `vecMode = SEGMENT ∧ nf = 0` is a hard-raise** (VectorLSQ §3.1 #1 contract
  assertion) … the encoding field `0` ⇒ **1 field** ⇒ **non-segment** — segment-ness is *derived* from
  `nf ≠ 0`, so `SEGMENT ∧ nf=0` is unencodable and can only arise from a decode bug."
- **Key identifiers**: `vecMode`, `SEGMENT`, `nf`, `v_nf()`, `VI_LD(0, (i*nf+fn), …)`
- **Homes**: `Homes:` verbatim — "VectorLSQ §2/§3.1 · Block §8" → must: `LSQv2_VectorLSQ`, `Block`
- **asserts**: "(nf=0 in the payload is the normal non-segment flag)"
- **Check hint**: VectorLSQ §3.1 #1 — contract assertion on `SEGMENT ∧ nf == 0`.

## RC-A1-66 -- Liveness invariant: ORB cannot drain; promotion is the only path (monotone, no deadlock)
- **Source**: ADR 0043 §13, "Liveness invariant (2026-10-05 …)"
- **Line**: 143
- **Mandate**: "(1) **ORB cflows cannot drain** — the ORB has **no D-Cache interface**; the drain engine
  issues `dcache_store_pa_req` for **PSQ-resident** entries only … (2) The ORB's **promote-oldest /
  evict-youngest** policy keeps the PSQ holding the **oldest** in-flight cflows … **Monotone; no
  deadlock.** The starter is guaranteed because the PSQ fills before the ORB overflows (credits admit up
  to `PSQSize` before any park)."
- **Key identifiers**: `dcache_store_pa_req`, `promote-oldest / evict-youngest`, `PSQSize`
- **Homes**: `Homes:` verbatim — "Block §0/§2.2/§2.6/§3.1 · PSQ §0/§1.1/§1.2/§2/§3.5 · VSQ
  §0/§1.1/§1.2/§7 · Parent §1.2b/§2 · LQSupport §0" → must: `Block`, `LSQv2_PhysicalStoreQueue`,
  `LSQv2_VirtualStoreQueue`, `LSQv2_LSQParentCL`, `LSQv2_LQSupport`
- **asserts**: "the ORB has **no D-Cache interface**"; "the drain engine issues `dcache_store_pa_req` for
  **PSQ-resident** entries only"
- **Check hint**: PSQ §3.5 drain row — PSQ-resident-only guard; ORB §/PSQ §1.1 states no D-Cache
  interface on ORB entries.

---

## RC-A1-67 -- §14 G-1: the third `raw-check-complete` fire site (deferred fire at PSQ §3.9)
- **Source**: ADR 0043 §14 G-1 (AMENDED 2026-10-06 from review MC-13)
- **Line**: 150
- **Mandate**: "(i) add the **deferred fire** — PSQ §3.9's fresh epoch-stamped-result handler, which
  today only clears the mark and writes the address fields, ALSO fires the RAW slot
  (`store_addr_writeback`) with the now-valid PA, tagged with the new epoch, **replacing** (not
  duplicating) the pre-TLBI slot, once per **(cflow, epoch)**; (ii) define the fact as *'the check reached
  its outcome **or is vacuous**'* — a `has_exception`/NC store has no address to check, so its check is
  trivially complete; (iii) strike RAW's producer-less `tlb_miss` payload field / §3.3 #4 suppression."
- **Key identifiers**: `raw-check-complete`, `store_addr_writeback`, `rob_idx`, `vsq_id`, `tlb_miss`
  (STRUCK), `epoch`, `PSQ §3.9`
- **Homes**: `Homes:` verbatim — "Block §0 · Parent §1.2b/§3.4 · RAW §1.1/§3.3/§4 · PSQ
  §1.1/§2/§3.6/§3.9 · StoreUnit §1.2/§3.2 · VSQ §1.2/§1.3 · StoreSetCL §1.1 · LoadUnit §1.1 ·
  VectorLSQ §1.1" → must: `Block`, `LSQv2_LSQParentCL`, `LSQv2_LoadQueueRAW`,
  `LSQv2_PhysicalStoreQueue`, `LSQv2_StoreUnit`, `LSQv2_VirtualStoreQueue`, `LSQv2_StoreSetCL`,
  `LSQv2_LoadUnit`, `LSQv2_VectorLSQ`
- **asserts**: "once per **(cflow, epoch)**"
- **Check hint**: PSQ §3.9 handler fires `store_addr_writeback` with the new epoch; RAW has no `tlb_miss`
  payload field.
- **ADR-GAP:** the payload-key problem is recorded as an unresolved either/or — "(a) widen the PSQ entry /
  the §3.9 handler's inputs with the store's `rob_idx` … **or (b)** re-key RAW's age compare on `vsq_id`
  for this fire site … **Recommend (b)**". The ADR explicitly says "Resolution (pick one, stated in both
  files)" — lines 1–179 do NOT record which was adopted, so the checkable value at PSQ §3.9 / RAW §3.3 is
  undetermined within this range.

## RC-A1-68 -- §14 G-2: the 5th frozen-port extension (g-5) — VLENB-wide beat data + bank map
- **Source**: ADR 0043 §14 G-2
- **Line**: 151
- **Mandate**: "approve the **5th frozen-port extension** — `StoreToDCacheReq` gains a `VLENB`-wide
  beat-data field + the per-byte bank-address map (key set), so one cflow beat rides one call as §1
  rules; **and align the D-Cache read/write data width to `VLEN`** … `LoadToDCacheReq` widens
  symmetrically."
- **Key identifiers**: `StoreToDCacheReq`, `LoadToDCacheReq`, `VLENB`, `bank-address map`, `VLEN`
- **Homes**: `Homes:` verbatim — "Block §2.1/§2.3/§3.1 · PSQ §1.1/§3.5 · StoreUnit §1.2 · LoadUnit §1.2 ·
  MergeBuffer §1.1/§2 · VectorLSQ §2 · Parent §1.2b" → must: `Block`, `LSQv2_PhysicalStoreQueue`,
  `LSQv2_StoreUnit`, `LSQv2_LoadUnit`, `LSQv2_MergeBuffer`, `LSQv2_VectorLSQ`, `LSQv2_LSQParentCL`
- **asserts**: "one cflow beat rides one call"
- **Check hint**: Block §2.1/§2.3 — `StoreToDCacheReq`/`LoadToDCacheReq` carry a VLENB-wide data field and
  the per-byte bank-address map; the 64-bit-only shape is gone.

## RC-A1-69 -- §14 G-3: the retire-fact carrier = `retire_ready_frontier`
- **Source**: ADR 0043 §14 G-3
- **Line**: 152
- **Mandate**: "the parent publishes them — a **fourth VSQ-id prefix pointer `retire_ready_frontier`** in
  the §3.4 publication table (the oldest VSQ entry not yet all-PSQ-resident ∧ check-complete); the VSQ
  retire walk reads it and ANDs its own `executed` conjunct."
- **Key identifiers**: `retire_ready_frontier`, `executed`
- **Homes**: `Homes:` verbatim — "Block §0/§2.6/§3.6/§7/§8 · Parent §3.4 · PSQ §1.2/§8 · VSQ §8" →
  must: `Block`, `LSQv2_LSQParentCL`, `LSQv2_PhysicalStoreQueue`, `LSQv2_VirtualStoreQueue`
- **asserts**: none
- **Check hint**: Parent §3.4 publication table has FOUR VSQ-id prefix pointers, the fourth named
  `retire_ready_frontier`.

## RC-A1-70 -- §14 G-4: RAR owns the registration lifetime; LRQ's `rar_reg` is a back-reference or deleted
- **Source**: ADR 0043 §14 G-4
- **Line**: 153
- **Mandate**: "**RAR owns the lifetime** — born `None` at `generation_alloc`, written at the s2
  `alloc_and_query` response, freed by RAR's own law (`deq_not_block` = ¬is_before(ld_wb_ptr, lq_idx) /
  squash / revoke), NOT by the LRQ free. LRQ's `rar_reg` becomes a back-reference (or is deleted; RAR's
  `lrq_idx` associates). Strike 'dies with it' (LRQ :36/:86/:101)."
- **Key identifiers**: `rar_reg`, `generation_alloc`, `alloc_and_query`, `deq_not_block`, `ld_wb_ptr`,
  `lq_idx`, `lrq_idx`
- **Homes**: `Homes:` verbatim — "RAR §0/§1.1/§2/§3.3 · LRQ §1.1/§2/§3.1/§7 · LoadUnit §1.2/§3.4 · Block
  §2/§3.1 · Parent §1.2b/§3.2 · RAW §1.1/§2 · VSQ §3.3b/§7" → must: `LSQv2_LoadQueueRAR`,
  `LSQv2_LoadQueueReplay`, `LSQv2_LoadUnit`, `Block`, `LSQv2_LSQParentCL`, `LSQv2_LoadQueueRAW`,
  `LSQv2_VirtualStoreQueue`
- **asserts**: "`deq_not_block` = ¬is_before(ld_wb_ptr, lq_idx) / squash / revoke"; "born `None` at
  `generation_alloc`"
- **Check hint**: `grep -n "dies with it" LSQv2_*.md` = 0; RAR §2 owns the alloc/free; LRQ §1.1 `rar_reg`
  is a back-reference or absent.

## RC-A1-71 -- §14 G-5: the I16 site set is TWO (match-site-only)
- **Source**: ADR 0043 §14 G-5
- **Line**: 154
- **Mandate**: "**RULED:** **match-site-only.** ADR §4's list narrows to the forward CAM (PSQ §3.3) + the
  RAW query P1 (RAW §3.3); **'RAW registration eligibility' is dropped** (registration has no store
  candidate to compare against — H12). Align Block I16 (:73), LoadUnit §0 (:26), Parent W3 to the narrowed
  list (RAW §0:17 already correct)."
- **Key identifiers**: `I16`, `H12`, `W3`, `forward CAM`, `P1`
- **Supersedes:** §4's third site "RAW registration eligibility" (and §4's heading "all match sites").
- **Homes**: `Homes:` verbatim — "Block §0 · LoadUnit §0 · PSQ §3.3 · RAW §0/§3.3 · Parent §1.2b" →
  must: `Block`, `LSQv2_LoadUnit`, `LSQv2_PhysicalStoreQueue`, `LSQv2_LoadQueueRAW`,
  `LSQv2_LSQParentCL`
- **asserts**: "(RAW §0:17 already correct)" — RAW §0 already enumerates two; the other four sites must
  match
- **Check hint**: count the enumerated match sites at Block I16 / LoadUnit §0 / Parent W3 = 2 each.

## RC-A1-72 -- §14 G-6: the nuke-replay address source
- **Source**: ADR 0043 §14 G-6
- **Line**: 155
- **Mandate**: "a nuke is **squash + refetch, unconditionally** — both triggers (RAW violation, RAR
  `flushAfter`) are redirects to the load's own PC (the anchor law's `rob_idx+sre_id+pc` payload), so the
  nuked load re-executes as a **fresh dynamic instance** with a fresh generation-time LRQ entry. The
  'replays from its LRQ entry's stored VA' phrasing applies ONLY to **live-entry LRQ replays**
  (cause-driven re-issue). Reword ADR §13 R5 + LoadUnit §3.4/§3.5; fix RAW §2's dangling `lrq_idx`."
- **Key identifiers**: `squash + refetch`, `rob_idx+sre_id+pc`, `lrq_idx` (dangling in RAW §2), `flushAfter`
- **Homes**: `Homes:` verbatim — "Block §0/§7 · RAW §7 · LRQ §3.5 · LoadUnit §3.4/§3.5 · RAR §0/§3.3" →
  must: `Block`, `LSQv2_LoadQueueRAW`, `LSQv2_LoadQueueReplay`, `LSQv2_LoadUnit`, `LSQv2_LoadQueueRAR`
- **asserts**: none
- **Check hint**: RAW §2 has no dangling `lrq_idx`; LoadUnit §3.4/§3.5 use squash+refetch wording.

## RC-A1-73 -- §14 G-7: `tlb_walk_done` splits into TWO carriers
- **Source**: ADR 0043 §14 G-7 (SUPERSEDED IN PART by §20 G-10 and §20 G-30)
- **Line**: 156
- **Mandate**: "**RULED:** **split.** (i) `C_TM`'s wake keys on the **per-request** TLB response matching
  the entry's `tlb_hint_id` (the DTLB `translate_result`, XS's `tlb_hint`) — not an epoch. (ii) **stale
  re-arm** keys on the per-tid **epoch LEVEL** `state_tlb_walk_epoch[tid]` — a monotone counter bumped
  each time the thread's outstanding-`translate_req` count reaches zero (walk-drained) … an entry latches
  `stale_epoch` at mark time and re-arms iff ≠."
- **Key identifiers**: `tlb_walk_done`, `C_TM`, `tlb_hint_id`, `translate_result`, `tlb_hint`,
  `state_tlb_walk_epoch[tid]`, `stale_epoch`
- **Supersedes:** the single `tlb_walk_done` row in the publication table; LRQ §3.2's `tlb_hint_id ∈
  <level>` (a type error).
- **Homes**: `Homes:` verbatim — "Block §2/§3.1/§3.6/§6.7/§7 · LRQ §1.2/§2/§3.2 · LoadUnit §3.2/§3.10 ·
  Parent §2/§3.4 · DTLBProbeCL §1.6/§3.5 · PSQ §1.2" → must: `Block`, `LSQv2_LoadQueueReplay`,
  `LSQv2_LoadUnit`, `LSQv2_LSQParentCL`, `LSQv2_PhysicalStoreQueue` · should: `DTLBProbeCL` (out of
  alias set)
- **asserts**: "an entry latches `stale_epoch` at mark time and re-arms iff ≠"
- **Check hint**: Parent §3.4 — one `tlb_walk_done` row split into two named carriers;
  LRQ §3.2 `C_TM` keys on `tlb_hint_id` match.
- **ADR-GAP:** clause (ii) is struck by §20 G-10/G-30 (outside this range): "the stale re-arm fires ON THE
  MARK … `state_tlb_walk_epoch[tid]` survives only as a generation tag carried on the re-issue, never as
  a wake term". So within lines 1–179 the two-carrier text is present but clause (ii)'s wake form is
  already known-dead.

## RC-A1-74 -- §14 G-8: delete `promoted()`; C_SMF's second wake folds into visibility
- **Source**: ADR 0043 §14 G-8
- **Line**: 157
- **Mandate**: "fold into visibility — `C_SMF`'s wake = `is_not_before(drain, block_ref) ∨
  is_not_before(visibility_frontier, block_ref)`; promotion advances the visibility frontier (PSQ §3.6),
  so the promote case IS the visibility advance. Delete the phantom `promoted()`."
- **Key identifiers**: `promoted()` (DELETED), `C_SMF`, `block_ref`, `visibility_frontier`
- **Homes**: `Homes:` verbatim — "Block §0/§3.6/§7 · PSQ §3.6 · LRQ §3.2 · Parent §3.4 · LoadUnit §3.4"
  → must: `Block`, `LSQv2_PhysicalStoreQueue`, `LSQv2_LoadQueueReplay`, `LSQv2_LSQParentCL`,
  `LSQv2_LoadUnit`
- **asserts**: "`C_SMF`'s wake = `is_not_before(drain, block_ref) ∨ is_not_before(visibility_frontier,
  block_ref)`"
- **Check hint**: `grep -c "promoted(" LSQv2_*.md` = 0; LRQ §3.2 C_SMF wake row has the two-term
  disjunction.

## RC-A1-75 -- §14 G-9: the ORB data-only entry draws from the already-reserved pool (no new decrement)
- **Source**: ADR 0043 §14 G-9
- **Line**: 158
- **Mandate**: "**RULED:** **no new decrement** — it draws from the uop's already-reserved `nsLsElem`
  pool. The credit is accounted at **STA** when the address arrives (`psLsElem` allocated,
  `nsLsElem − psLsElem` released); if STA never comes, the cancel path (G-10) returns the reservation.
  §3.0's 'four mutators' stays exhaustive; delete the two 'and its credit' clauses (§3.2/§3.7)."
- **Key identifiers**: `nsLsElem`, `psLsElem`, `four mutators`, `data-only ORB entry`
- **Homes**: `Homes:` verbatim — "PSQ §3.0/§3.2/§3.7 · Block §0/§2.6/§7 · LQSupport §1.1/§5 · VSQ §0 ·
  StoreSetCL §5" → must: `LSQv2_PhysicalStoreQueue`, `Block`, `LSQv2_LQSupport`,
  `LSQv2_VirtualStoreQueue`, `LSQv2_StoreSetCL`
- **asserts**: "§3.0's 'four mutators' stays exhaustive"
- **Check hint**: PSQ §3.0 lists exactly four mutators; §3.2/§3.7 have no "and its credit" clause.

## RC-A1-76 -- §14 G-10: the cancel-path credit-return carrier (SUPERSEDED by §15 R1)
- **Source**: ADR 0043 §14 G-10 + its `[SUPERSEDED by §15 R1]` banner and AMENDED arithmetic
- **Line**: 159
- **Mandate**: (superseded form) "the **VSQ computes** the credit return (it owns the reservation record,
  `entries[i].nsLsElem`) and carries it on the squash fan-out: `redirect_clean`'s payload extends to
  `(tid, boundary_vsq_id, credit_return)`; the PSQ does `free_credits += credit_return`." AMENDED
  arithmetic (the conserving composition): "`credit_return` is the credit **still outstanding at the
  cancel**, NOT a raw `Σ nsLsElem` — a **not-yet-STA'd** uop contributes its whole `nsLsElem`, while a uop
  that **reached STA** contributes one per allocated `psLsElem` entry … because its
  `nsLsElem − psLsElem` over-reservation was **already released at STA**".
- **Key identifiers**: `credit_return` (DELETED as a payload field), `redirect_clean`,
  `boundary_vsq_id`, `entries[i].nsLsElem`, `[g-20]`
- **Supersedes:** (later superseded BY) §15 R1 deletes `credit_return`; §15 R1 also supersedes `[g-20]`.
- **Homes**: `Homes:` verbatim — "PSQ §3.7 · VSQ §1.1/§1.2/§3.3 · Block §2.6 · Parent §1.2b/§3.2 ·
  LQSupport §5" → must: `LSQv2_PhysicalStoreQueue`, `LSQv2_VirtualStoreQueue`, `Block`,
  `LSQv2_LSQParentCL`, `LSQv2_LQSupport`
- **asserts**: "a uop that **reached STA** contributes one per allocated `psLsElem` entry"; "its
  `nsLsElem − psLsElem` over-reservation was **already released at STA**"
- **Check hint**: `redirect_clean` payload in VSQ/Parent = `(tid, boundary_vsq_id)` with NO
  `credit_return` field; PSQ §3.7 owns the return.

## RC-A1-77 -- §14 G-11: the load uop-record frees at `execute_vec_load` accept
- **Source**: ADR 0043 §14 G-11
- **Line**: 160
- **Mandate**: "the load record frees at **`execute_vec_load` accept** (the load analogue of the store's
  STA-ack ∧ STD-trigger) — its role (shape + the `mb_index` link to the coalesce stage) is discharged
  there. Add the load branch to `test_uop_record_free.py`. Closes the `VecUopEntries` leak."
- **Key identifiers**: `execute_vec_load`, `mb_index`, `VecUopEntries`, `test_uop_record_free.py`
- **Homes**: `Homes:` verbatim — "Block §2.6/§4/§6.4a/§7/§8 · VectorLSQ §2/§3.2 · LoadUnit §2/§3.1a ·
  MergeBuffer §0 · IQ §4.6" → must: `LSQv2_VectorLSQ`, `LSQv2_LoadUnit`, `LSQv2_MergeBuffer`, `Block` ·
  should: `IQ` (out of alias set)
- **asserts**: none
- **Check hint**: VectorLSQ §3.2 — free condition is `execute_vec_load` accept; the test file has a load
  branch.
- **ADR-GAP:** home `IQ §4.6` is not an `LSQv2_*` spec.

## RC-A1-78 -- §14 G-12: the vector uop's ordering-mark carrier (PARENT owns the table)
- **Source**: ADR 0043 §14 G-12 + its AMENDED owner clause
- **Line**: 161
- **Mandate**: "extend the **Q-5′ dispatch-latched pending table** (keyed `lq_idx`, the parent W1 path) to
  carry the vector uop's ordering marks too: `sq_snap`, `ss_dep{valid, sq_idx, strict}`, `aq_class`,
  `strictly_ordered`, `pc`. `VecLSQUop` stays shape-only (Q-2's dispatch/execute boundary preserved)."
  Owner amendment: "**RULED (owner): the PARENT owns the table** … add the parent §2 state row + the
  `insert_load`/`insert_store` fire sites + LoadUnit's citation to the parent's table."
- **Key identifiers**: `Q-5′ pending table`, `lq_idx`, `sq_snap`, `ss_dep`, `aq_class`,
  `strictly_ordered`, `pc`, `VecLSQUop`, `W18`
- **Homes**: `Homes:` verbatim — "Block §3.1/§3.5/§3.6/§4/§7 · Parent §1.2b/§2/§3.7 · LoadUnit
  §1.1/§3.3/§7 · VectorLSQ §1.1/§2 · StoreSetCL §1.0/§1.1 · StoreUnit §1.1 · MergeBuffer §1.1" →
  must: `Block`, `LSQv2_LSQParentCL`, `LSQv2_LoadUnit`, `LSQv2_VectorLSQ`, `LSQv2_StoreSetCL`,
  `LSQv2_StoreUnit`, `LSQv2_MergeBuffer`
- **asserts**: "`VecLSQUop` stays shape-only" (no ordering marks on the shape record)
- **Check hint**: Parent §2 state row + `insert_load`/`insert_store` fire sites carry the five marks;
  `grep -c "ss_dep\|strictly_ordered" LSQv2_LSQParentCL_SubBlock_Spec.md` > 0 (the AMENDED clause records
  it was 0/0 at review time).

## RC-A1-79 -- §14 G-13: the cross-line scalar store's high-side Nack / re-inject (SUPERSEDED by §15 R4)
- **Source**: ADR 0043 §14 G-13 + its `[SUPERSEDED by §15 R4]` banner
- **Line**: 162
- **Mandate**: (deleted model, retained as record) "the high side is a **pipeline half, not an entry** —
  a high-side Nack keeps `xhold` and re-issues the high side via the StoreUnit's **own `translate_req`**
  … after a low-side Nack re-translates successfully, the high side **re-injects from `xhold` at s0
  priority 1**."
- **Key identifiers**: `xhold` (DELETED), `is_frag1` (DELETED), `UnalignQueue` (DELETED), `high side`
- **Supersedes:** (later superseded BY) §15 R4 — "the UnalignQueue and `xhold` are DELETED, and there is
  no 'high side' to Nack or re-inject".
- **Homes**: `Homes:` verbatim — "Block §0/§8 · StoreUnit §2/§3.6/§5/§7 · PSQ §0/§5 · Parent §5" →
  must (as a DELETION check): `Block`, `LSQv2_StoreUnit`, `LSQv2_PhysicalStoreQueue`,
  `LSQv2_LSQParentCL`
- **asserts**: none
- **Check hint**: `grep -rn "xhold\|is_frag1\|UnalignQueue" LSQv2_*.md` = 0.

## RC-A1-80 -- G-3 AMENDMENT: `retire_ready` needs the SETTLED escape
- **Source**: ADR 0043 §14, "G-3 AMENDMENT (2026-10-06, post-text-pass review F1-A)"
- **Line**: 164
- **Mandate**: "`retire_ready` = the oldest VSQ entry that is **live (not yet retired/deallocated)** and
  not yet (all cflows PSQ-resident ∧ check-complete) — a **drained / freed / retired entry is SETTLED and
  leaves the frontier set** … State the escape in PSQ §3.4/§3.8 + the parent §3.4 `retire_ready` row +
  VSQ §3.2 #1b (the walk advances past settled entries), and name the single home of the 'drained ⇒
  freed' fact (PSQ §3.5's pop already clears the ctrl; the VSQ dealloc (R4) is the settling event)."
- **Key identifiers**: `retire_ready`, `SETTLED`, `live`, `VSQ dealloc`
- **Homes**: `Homes:` verbatim — "Block §0/§2.6/§3.6 · Parent §3.4 · PSQ §1.2/§3.4/§3.5/§3.8 · VSQ
  §3.2/§8 · LRQ §0 · RAW §7 · StoreSetCL §8" → must: `Block`, `LSQv2_LSQParentCL`,
  `LSQv2_PhysicalStoreQueue`, `LSQv2_VirtualStoreQueue`, `LSQv2_LoadQueueReplay`,
  `LSQv2_LoadQueueRAW`, `LSQv2_StoreSetCL`
- **asserts**: "retired ⟹ settled"; "the VSQ dealloc (R4) is the settling event"
- **Check hint**: Parent §3.4 `retire_ready` row carries the escape clause; PSQ §3.8 names the single
  home of "drained ⇒ freed".

## RC-A1-81 -- F1-B / [g-22]: the RAW fire becomes once per (cflow, epoch)
- **Source**: ADR 0043 §14, "F1-B / [g-22]"
- **Line**: 165
- **Mandate**: "a **re-fire on re-promotion** is correct and required (the re-promoted entry may have a
  *different* address after a stale/Nack re-translation, and the epoch differs) — so the once-per-cflow
  discipline becomes **once per (cflow, epoch)**, uniformly with G-1's deferred fire. The check-complete
  fact is therefore **'the current epoch's check has completed'**, not a sticky per-slot bit; the PSQ
  clears the old-epoch fact when the epoch advances."
- **Key identifiers**: `[g-22]`, `re-promotion`, `epoch`, `check-complete`, `PSQ §3.6/§3.9`
- **Homes**: `Homes:` verbatim — "PSQ §3.6/§3.9 · StoreUnit §3.2 · RAW §3.3" →
  must: `LSQv2_PhysicalStoreQueue`, `LSQv2_StoreUnit`, `LSQv2_LoadQueueRAW`
- **asserts**: "once per (cflow, epoch)"; "the check-complete fact is therefore 'the current epoch's check
  has completed', not a sticky per-slot bit"
- **Check hint**: PSQ §3.6 promotion row re-fires RAW; §3.9 clears the old-epoch fact on epoch advance.

## RC-A1-82 -- R4 AMENDMENT: the no-aliasing claim rests on the ring-distance bound
- **Source**: ADR 0043 §14, "R4 AMENDMENT (2026-10-06, post-text-pass review H-3)"
- **Line**: 167
- **Mandate**: "the no-alias property rests on the **ring-distance bound**, not the free rule … **State**
  in VSQ §3.3 (R4) / Block I19 that (i) the free rule is necessary but not sufficient, (ii) the
  sufficient condition is the half-range/ring-distance bound, and (iii) a hard assert that the
  surviving-reference span < `VSQSize/2`. If the bound cannot be guaranteed by construction, the
  alternative is a **generation tag** on `sq_snap` (the ADR 0042 `extended`-counter form) — an architect
  choice; the bound is preferred."
- **Key identifiers**: `half-range discipline`, `ring-distance bound`, `VSQSize/2`, `I19`,
  `generation tag`, `ADR 0042 extended`
- **Homes**: `Homes:` verbatim — "VSQ §0/§3.3b/§8 · Block §0/§2 · RAW §0/§1.4 · LRQ §0/§1.2/§3.2a ·
  RAR §0 · StoreSetCL §2" → must: `LSQv2_VirtualStoreQueue`, `Block`, `LSQv2_LoadQueueRAW`,
  `LSQv2_LoadQueueReplay`, `LSQv2_LoadQueueRAR`, `LSQv2_StoreSetCL`
- **asserts**: "a hard assert that the surviving-reference span < `VSQSize/2`"
- **Check hint**: VSQ §3.3b / Block I19 — three stated items (necessary-not-sufficient / sufficient
  bound / assert) present.
- **ADR-GAP:** the ADR calls the generation-tag alternative "**an architect choice**; the bound is
  preferred" — i.e. the fallback is offered but not ruled, so a home finding the bound unguaranteed has
  no mandated resolution in lines 1–179.

## RC-A1-83 -- R3 AMENDMENT: `generation_alloc` returns the allocated `lrq_idx`
- **Source**: ADR 0043 §14, "R3 AMENDMENT (2026-10-06, review LOD-2)"
- **Line**: 169
- **Mandate**: "`generation_alloc` **returns the allocated `lrq_idx` per cflow** (combinational, ADR 0024
  D1 discipline — the same shape as `insert_*`/`alloc_slot`), the LoadUnit latches it into its pass
  (`lrq_entry_id`), and the s3 fate edge carries it back. State in LRQ §1.1/§2 + LoadUnit §1.2/§2."
- **Key identifiers**: `generation_alloc`, `lrq_idx`, `lrq_entry_id`, `ADR 0024 D1`, `s3 fate edge`
- **Homes**: `Homes:` verbatim — "LRQ §1.1/§2/§3.1/§3.3/§3.5 · LoadUnit §1.0/§1.2/§2/§3.2 · Parent §1.2b ·
  Block §3.5/§3.6 · MergeBuffer §1.1" → must: `LSQv2_LoadQueueReplay`, `LSQv2_LoadUnit`,
  `LSQv2_LSQParentCL`, `Block`, `LSQv2_MergeBuffer`
- **asserts**: "the s3 fate payload `(cflow, cause, block_ref, tlb_hint_id?)` carries no id" → the AMENDED
  payload must carry the id
- **Check hint**: LRQ §1.1 — `generation_alloc` declared with a return value; LoadUnit §2 latches
  `lrq_entry_id`; s3 fate edge carries it.

---

## RC-A1-84 -- §15 R1: the PSQ computes `credit_return` (three branches, `reserve_credits` keyed by `vsq_id`)
- **Source**: ADR 0043 §15 R1 + its `[AMENDED by §20 G-1]` and `[AMENDED by §20 M2]` clauses
- **Line**: 173
- **Mandate**: "the **PSQ** computes the whole cancel return — it knows `nsLsElem` (from `write_addr`)
  and `psLsElem` (what it allocated): a **not-yet-STA'd** uop returns its full `nsLsElem` (no entry
  exists), a **STA'd** uop returns `+1` per allocated entry on the normal drain free.
  `redirect_clean`'s payload stays `(tid, boundary_vsq_id)` (no `credit_return` field); the VSQ needs **no
  new state**." §20 G-1 amendment: "the PSQ **latches `psLsElem` at the allocation-beginning call** into a
  per-uop record beside `sta_nsLsElem`, and §3.7's mutator 4 returns, per canceled uop: full `nsLsElem` if
  not-yet-STA'd; **`+1` per allocated entry PLUS `psLsElem_latched − k`** if STA'd — three branches, not
  two." §20 M2 amendment: "`reserve_credits`' payload carries no `vsq_id` to key a return on … §20 M2 keys
  `reserve_credits` by `vsq_id`".
- **Key identifiers**: `credit_return`, `redirect_clean`, `boundary_vsq_id`, `reserve_credits`, `vsq_id`,
  `sta_nsLsElem`, `psLsElem_latched`, `k`, `write_addr`
- **Supersedes:** §14 G-10's "the VSQ sums … and carries `credit_return`" wording, and the `[g-20]`
  composition flag (in full).
- **Homes**: `Homes:` verbatim — "Block §0/§2.2/§2.6/§7/§8 · PSQ §1.1/§2/§3.0/§3.7/§6/§7 · Parent
  §3.1/§3.2 · LQSupport §5 · VSQ §1.2/§3.3/§5/§7 · StoreSetCL §5" → must: `Block`,
  `LSQv2_PhysicalStoreQueue`, `LSQv2_LSQParentCL`, `LSQv2_LQSupport`, `LSQv2_VirtualStoreQueue`,
  `LSQv2_StoreSetCL`
- **asserts**: "PSQ §4's own intra-pass order puts `redirect_clean` at step 1 and `write_addr` at step 4,
  so a cancel may land between two calls of the run" — **Indivisibility of the run is NOT assumed**;
  "the PSQ's own 'post-cancel `free_credits` equals pre-dispatch' obligation"
- **Check hint**: PSQ §3.7 mutator 4 enumerates three branches; `sta_nsLsElem` + `psLsElem_latched`
  co-occur in the per-uop record; `reserve_credits` payload carries `vsq_id`.
- **ADR-GAP:** both live amendments are attributed to §20 G-1 / §20 M2, which lie OUTSIDE lines 1–179.
  The ADR states the pre-§20 text is *false for the very class the ruling exists to serve* ("a uop
  squashed **before** STA never reached `write_addr` … so the not-yet-STA'd branch had no input and the
  G-10 leak survived"), so §15 R1 as written in this range is incomplete — the `vsq_id` key is missing.

## RC-A1-85 -- §15 R2: a zero-participation load (and store) uop completes VACUOUSLY
- **Source**: ADR 0043 §15 R2 + its `(AMENDED 2026-10-08 — §20 G-12 / G-21)` clause
- **Line**: 174
- **Mandate**: "it **completes with no memory access** at the `alloc_slot` / `vec_exec_context` edge —
  `create_vec_load` with the undisturbed `old_vd` per the `vta` policy (no bytes gathered), the VLQ mark
  fires, and the record + VLQ entry free normally. State in MergeBuffer §3.2 + VLQ §3.5." Store-side
  amendment: "a zero-participation **store** (`vl = 0`, `vstart ≥ vl`) also completes vacuously:
  StoreUnit's coalesce stage fires `set_executed` with **no cflows and no `write_addr`**, that edge
  **releases the full `nsLsElem` reservation**, and it **retires through the normal walk**".
- **Key identifiers**: `alloc_slot`, `vec_exec_context`, `create_vec_load`, `old_vd`, `vta`, `vl`,
  `vstart`, `set_executed`, `sta_done`, `psLsElem`
- **Homes**: `Homes:` verbatim — "Block §3.5/§7 · MergeBuffer §2/§3.2/§3.5/§6 · VLQ §3.2/§3.5/§7 ·
  VectorLSQ §2 · LoadUnit §3.1a · ReadOperand §1.4 · WriteBack §1.2" → must: `Block`,
  `LSQv2_MergeBuffer`, `LSQv2_VirtualLoadQueue`, `LSQv2_VectorLSQ`, `LSQv2_LoadUnit` ·
  should: `ReadOperand`, `WriteBack` (out of alias set), `LSQv2_StoreUnit` (per the store-side amendment)
- **asserts**: "`vstart ≥ vl` is **legal RVV**"; "`sta_done` never sets, which is why the three frontiers
  read *'with store bytes'* as the **settled** `psLsElem > 0` — pre-STA is unaffected and still held by
  `sta_done` (`§20 M1`)"
- **Check hint**: MB §3.2 + VLQ §3.5 carry the vacuous-completion edge; StoreUnit coalesce stage fires
  `set_executed` with no `write_addr` and releases the full reservation.
- **ADR-GAP:** the store-side half is sourced to §20 G-12 / G-21 (outside this range); its `Homes:` clause
  in §15 R2 is the LOAD-side list only — no `StoreUnit`/`VSQ` home is given for the store half.

## RC-A1-86 -- §15 R3: `DTLBPorts` = 7 (update target is §2.3, not §2.2)
- **Source**: ADR 0043 §15 R3 + its `[CORRECTED: …]` clause
- **Line**: 175
- **Mandate**: "the declared requesters are `LoadPorts`(3) + `storeAddrPorts`(2) + `VStoreAddrPorts`(1) +
  the entry-driven re-translation(1) = **7**, so a legal cycle can present 7. **RULED:** `DTLBPorts = 7`
  (or re-derived to cover every requester)". CORRECTED: "the update target is **§2.3, not §2.2** — §2.3 is
  the Ports section …; §2.2 is Queue capacities and carries no `DTLBPorts` row".
- **Key identifiers**: `DTLBPorts`, `LoadPorts`, `storeAddrPorts`, `VStoreAddrPorts`, `entry-driven
  re-translation`
- **Homes**: `Homes:` verbatim — "Block §2.3/§2.6 · DTLBProbeCL §0/§1.1/§5/§7 · Parent §1.2b · StoreUnit
  §1.2 · PSQ §1.1" → must: `Block`, `LSQv2_LSQParentCL`, `LSQv2_StoreUnit`,
  `LSQv2_PhysicalStoreQueue` · should: `DTLBProbeCL` (out of alias set)
- **asserts**: "LoadPorts(3) + storeAddrPorts(2) + VStoreAddrPorts(1) + the entry-driven
  re-translation(1) = 7"
- **Check hint**: Block §2.3 row — `DTLBPorts` = 7 (not 5); §2.2 must NOT carry a `DTLBPorts` row.
- **ADR-GAP:** the ADR's own text is self-contradictory here — the struck `~~§2.2~~` and the
  `[CORRECTED …]` clause were added after the fact; a reader of the unstruck sentence would edit the wrong
  section. Also `DTLBProbeCL` is out of alias set.

## RC-A1-87 -- §15 R4: cross-line scalar store = TWO cflows; UnalignQueue DELETED; nsLsElem = 2 for scalars
- **Source**: ADR 0043 §15 R4
- **Line**: 176
- **Mandate**: "drop the single-address-with-UQ model — a cross-line scalar store emits **two ordinary
  cflows**, one per line, linked under one VSQ entry. **Consequences:** the **UnalignQueue is deleted**
  (Block §0/§4/§11, StoreUnit §2/§3.6, PSQ §2/§3.5) along with `uq`/`uq_pending` state and the
  `translate_req` `is_frag1` high-side pass; **[g-6]**, **[g-12]** and the **F-62 `memory_type2` fix** are
  all **closed by construction** … **Cost (accepted):** **`nsLsElem = 2` for every scalar store** (aligned
  stores release 1 at STA via `nsLsElem − psLsElem`) — the scalar-store credit reservation doubles."
- **Key identifiers**: `UnalignQueue` (DELETED), `uq`, `uq_pending`, `is_frag1` (DELETED), `[g-6]`,
  `[g-12]`, `memory_type2` (F-62, closed), `nsLsElem = 2`
- **Supersedes:** §7's UnalignQueue sentence; §11's cross-line scalar bullet; §14 G-13 (`xhold`); ADR §7's
  "one address + second PA" model.
- **Homes**: `Homes:` verbatim — "Block §0/§2/§2.6/§4/§6.2/§7/§8 · StoreUnit §2/§3.6/§5/§7 · PSQ
  §0/§1.1/§2/§5/§7 · Parent §1.2b/§5 · VSQ §0/§7 · LoadUnit §3.6 · StoreSetCL §5 · VectorLSQ §0" →
  must: `Block`, `LSQv2_StoreUnit`, `LSQv2_PhysicalStoreQueue`, `LSQv2_LSQParentCL`,
  `LSQv2_VirtualStoreQueue`, `LSQv2_LoadUnit`, `LSQv2_StoreSetCL`, `LSQv2_VectorLSQ`
- **asserts**: "`nsLsElem = 2` for every scalar store"; "each cflow carries its own PA + `memoryType`";
  "the drain order is the **VSQ link-list order** (both cflows belong to one uop)"
- **Check hint**: Block §3.1 #1 / Parent §3.1 — `nsLsElem = 2` for scalars (the ADR's §7 application-state
  line records a half-applied instance: "the parent's §3.1 #1 says `nsLsElem = 2`, its §3.6 still says
  '1-credit'"); `UnalignQueue`/`uq`/`is_frag1`/`memory_type2` counts all 0.

## RC-A1-88 -- §15 R5: G-11's free-at-accept is scoped to the VectorLSQ `uops[]` record ONLY
- **Source**: ADR 0043 §15 R5
- **Line**: 177
- **Mandate**: "The LoadUnit's own **coalesce/state record** keeps its existing lifetime (it must outlive
  the hold/park); the two were conflated. One-line scope note in VectorLSQ §2 + LoadUnit §2."
- **Key identifiers**: `uops[]`, `coalesce/state record`, `hold/park`
- **Homes**: `Homes:` verbatim — "VectorLSQ §0/§2 · LoadUnit §2/§7 · MergeBuffer §0 · Block
  §2.2/§2.6/§4 · IQ §4.6 · Parent §1.2b" → must: `LSQv2_VectorLSQ`, `LSQv2_LoadUnit`,
  `LSQv2_MergeBuffer`, `Block`, `LSQv2_LSQParentCL` · should: `IQ` (out of alias set)
- **asserts**: none
- **Check hint**: VectorLSQ §2 + LoadUnit §2 — one-line scope note distinguishing `uops[]` from the
  LoadUnit coalesce/state record.
- **ADR-GAP:** home `IQ §4.6` is not an `LSQv2_*` spec.

---

# Consolidated `ADR-GAP:` register (all flagged inline above)

1. **RC-A1-07** — `ORBSize = PSQSize/4` is asserted but its reconciliation lives in §17/§20 (outside
   lines 1–179); the value is checkable, its derivation is not present in this range.
2. **RC-A1-23** — §7's heading/body still carry struck UnalignQueue text; the ADR itself admits
   "this heading/body were never revisited". A home that reads §7 cannot determine which half is live.
3. **RC-A1-43 / RC-A1-73 / RC-A1-77 / RC-A1-85 / RC-A1-86 / RC-A1-88** — `Homes:` names
   `DTLBProbeCL`, `IQ`, `ReadOperand`, `WriteBack`, which are not `LSQv2_*` specs; no mapping to the
   alias set is given by the ADR.
4. **RC-A1-61** — §13 R5 is superseded in part by §20 M1's `sta_done` conjunct; §20 is outside this
   range, so the live predicate (and the `sta_done` token itself) is undefined within lines 1–179.
5. **RC-A1-67** — §14 G-1 leaves the payload key as an explicit either/or, "Resolution (pick one,
   stated in both files)", with only a recommendation (option (b), re-key RAW's age compare on
   `vsq_id`). No adopted value is recorded in lines 1–179.
6. **RC-A1-73** — §14 G-7 clause (ii) is already struck by §20 G-10/G-30 (outside range); the
   epoch-compare wake text is present but known-dead.
7. **RC-A1-82** — the R4 AMENDMENT offers the generation-tag alternative as "**an architect choice**;
   the bound is preferred" and never rules it; no mandated resolution exists if the ring-distance bound
   cannot be guaranteed.
8. **RC-A1-84** — §15 R1's live form depends on two §20 amendments (G-1 three-branch arithmetic, M2
   `vsq_id` key on `reserve_credits`); the ADR states the pre-§20 text "is false for the very class the
   ruling exists to serve", so this range's text is provably incomplete.
9. **RC-A1-85** — §15 R2's store-side half is sourced to §20 G-12/G-21 and its `Homes:` clause lists
   only load-side homes; `StoreUnit`/`VSQ` get no home for the store branch.
10. **RC-A1-86** — §15 R3 is self-contradictory as written (struck `~~§2.2~~` + a later `[CORRECTED …]`
    clause): the sentence's own rationale names §2.3 while the struck edit target says §2.2.
11. **Cross-cutting (§1–§11)** — Decisions §1, §2, §2a, §3, §5, §6, §6a, §7a, §8, §9, §10 and most of
    §11 carry **no `Homes:` clause at all**. Only the §11 TLBI bullet (line 123) and §12 onward supply
    one. Every `Homes:` value in RC-A1-01…RC-A1-56 that is not inside a quoted `Homes:` clause is
    therefore INFERRED by this catalog from identifiers, and is marked `should:` where confidence is
    lower. This is the single largest machine-checkability defect of lines 1–179.
