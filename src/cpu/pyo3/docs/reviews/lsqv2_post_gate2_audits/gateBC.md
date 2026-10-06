# Gate-B/C closure audit — Review A M1–M22 / L1–L10, Review B C1-2…C1-12, F3-1/2/3, S1, Q1/N2

**Auditor:** independent (task-scoped). **Repo** `/home/chenpeng/gem5_workspace2`, HEAD `ad9903b463`.
**Live text:** the 15 `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md` last changed by `343ccf84b6` (working tree
clean). **Method:** every verdict below is from my own greps/reads of the live files — the fixlogs were read
only for the *claims*, never trusted. H1–H13/F1-1/F1-2/C1-1 are out of scope (another auditor).
**Authority:** ADR `0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` §1–§13.

## Verdict table — Review A MEDIUM (M1–M22)

| # | Restatement | Claimed fix | Live-text verification | Verdict |
|---|---|---|---|---|
| M1 | load-commit R1–R3 mirror has no Block home (`Block:380` pointed at `commit_loads`, which frees nothing) | Block §6.1 re-worded | `Block:423` — "the port **frees nothing** … corrected per M1"; `VLQ:119` agrees verbatim and cross-quotes Block; `VLQ:108/120` (§3.5) states the sink; `VLQ:192` test asserts it | **CLOSED** |
| M2 | Block §4 row 13 assigned cflow formation to VectorLSQ, which disclaims it | row 13 re-attributed | `Block:352` now says "**NOT** the cflow computation … performed in the vector STA/LDU pipelines (StoreUnit §3.1a / LoadUnit §3.1a)… (M2)"; `VectorLSQ:24/149` disclaim; `StoreUnit:117`/`LoadUnit:114` implement | **CLOSED** |
| M3 | `resolved_addr` lacked the VA the re-translate needs | add VA | `LRQ:80` — "**the VA + line PA + bank_map** … **M3**: the VA is included because the re-translate path needs it"; `LRQ:97` birth writes it; §3.6 re-translate + §1.3 `reissue_out` consistent; `LoadUnit:60/211` consume | **CLOSED** |
| M4 | `tlb_walk_done` had no producer rule; a "pulse" can't carry an epoch | define event + carrier | `Parent:138` — producer = W16 walk router at "no outstanding `translate_req`", carrier = **epoch-carrying LEVEL** (`state_tlb_walk_epoch`, `Parent:86`), per-entry latched epoch + re-arm rule; test `Parent:209`. Residual carrier identity → `[g-P4]` | **CLOSED** (flag carried) |
| M5 | `sq_empty` orphan input | publish it | `Parent:140` publishes it derived from the drain-frontier walk; `Parent:42` mesh row; `LRQ:54` §1.2 row; consumed `LRQ:122/124/125/131`; `LoadUnit:88` states it is *not* read there | **CLOSED** |
| M6 | age matrix has no state home (VSQ exports it; LQSupport credited PSQ) | ratify VSQ | `VSQ:59` — "**This structure is its HOME (M6)**"; `PSQ:68` "**No PSQ-side age matrix (M6)**"; `LQSupport:110/130` corrected to the VSQ; `Block:40/117` | **CLOSED** |
| M7 | `C_SMF` "wake on promote-or-drain" — promote half unhomed | state the promote wake | `PSQ:136` — "**wake on promote-or-drain** (ADR 0043 §4 — M7) … (i) promotion … (ii) drain"; `LRQ:126` `C_SMF` row `is_not_before(drain, block_ref) ∨ promoted(block_ref)`; tests `PSQ:240`, `LRQ:194` | **CLOSED** |
| M8 | entry-driven re-translation has no port; StoreUnit also claimed it | declare port + one owner | `PSQ:60` (§1.3) declares the `translate_req` re-issue output; `PSQ:201` firing rule; `StoreUnit:65/177` "**NOT this block's** … one owner per path"; `StoreUnit:254`. Residual = *which parent W-row* carries it → `[g-16]` | **CLOSED** (implementation reachability hole, see NEW-1) |
| M9 | empty-forward-window **asserted, never proven**; two preconditions unstated | ADR §12 R1 + the proof | `Block:438–441` proves it from pre-own-reserve `sq_snap` (a) drained-never-candidate + (b) own-half excluded by the boundary; `LoadUnit:200–202` carries the same proof; `PSQ:129` consumes (a). Genuinely proven, not restated | **CLOSED** |
| M10 | `aq_class` / `barrier` have no carrier to the execute port | name the carriers | `LoadUnit:58` `aq_class` = dispatch-latched Q-5′ pending table keyed by `lq_idx`; `StoreUnit:52` `barrier` rides the STA payload (dispatch-latched); `StoreUnit:115` short-circuit; `StoreUnit:264` `[g-18]` frozen-signature consequence flagged | **CLOSED** (flag carried) |
| M11 | parent routes to struck PSQ `sc_released` | strike the route | `Parent:124` — "**M11/C1-12 FIX — the PSQ `sc_released` route is STRUCK**"; `PSQ:102` struck-fields list; residual `[g-11]` at both; `Parent:223`, `PSQ:272` | **CLOSED** |
| M12 | StoreSetCL live `st_addr_ready_ptr` + phantom `st_addr_ready_vec` | re-key / delete | `StoreSetCL:119` — "[M12/F3-2 FIX: `_ptr` → `st_addr_ready_frontier` … `st_addr_ready_vec` is DELETED — it is a phantom"; `StoreSetCL:159/174`. Set-wide grep: **only** those (strike) lines mention either name | **CLOSED** |
| M13 | "outside the keep-window" undefined | define or strike | `Parent:110` (order 3) — "the v1 positional 'keep-window' is **STRUCK** … `redirect_clean(tid, boundary_vsq_id)`"; `Block:468` agrees. Residual live phrase: `Parent:109` order-2 row "cancel **by position**" (PRE-EXISTING, see NEW-3) | **CLOSED** (for the named site) |
| M14 | data-only ORB entry's free condition unstated (credit leak) | state the release | `PSQ:120` — two named events (consumed at STA; squash), "**no third case**", leak-check obligation `[g-17]`; `PSQ:171/187/216/240/241/276` | **CLOSED** (flag carried) |
| M15 | nf=0 segment unit merged fields vs the per-element cflow rule | ADR §13 R6 ruling | `VectorLSQ:85–89` — "**RULED by ADR 0043 §13 R6: a `SEGMENT ∧ nf = 0` arrival is a HARD RAISE**"; `VectorLSQ:95` (§3.1 #1 assert), `VectorLSQ:171` `test_nf_encoding.py`, `VectorLSQ:193/204`, `Block:493/539`. Ruling verified against ADR §13 | **CLOSED** |
| M16 | MB W5 mark payload omitted the uop key | add `lq_idx` | `MB:55` — `(tid, [(lq_idx, rob_idx)])` with "**The prior `(tid, rob_idx)` payload is struck**"; `MB:154` test; `VLQ:34` matches; `Parent:56` (W5). `MB:171` strike table | **CLOSED** |
| M17 | `vec_exec_context` has three claimed producers | one producer | `Parent:53` (W2a) fires it; `VectorLSQ:5/6/39/47` "**not** fired by this block"; `LoadUnit:59` "the call rides it" (reference, not a second producer); `MB:20` "**ONE producer (M17)**" | **CLOSED** |
| M18 | vector execute ports carry no per-uop selector | add `uop_idx` | `Block:307/308` both vector ports; `Parent:52` (W2); `VectorLSQ:47/48`; `StoreUnit:53`. **BUT `LoadUnit:59` (§1.1 `execute_vec_load` row) still omits `uop_idx`** — a consumer-side residual | **PARTIAL** |
| M20 | `flow_fault` still live vocab after the restyle | restyle | `MB:47` "**Naming (M20):** … the live signal; the pre-Gate-2 names `flow_fault` … are historical spellings"; `MB:103/172`; `LoadUnit:80` keeps `flow_fault` as its live **signal name** for the same edge — recorded as a cross-family naming item, not a second interface | **PARTIAL** (deliberate, recorded) |
| M21 | PSQ `cbo_blocked` unreachable (candidate filter excluded CBOs) | fix the filter/rule pair | `PSQ:125` — Blockers class added (`cbo(clean/flush/inval)` are candidates); `PSQ:135` rule 2 — "This is the branch C1-7 found unreachable — **reachable exactly because blockers are now candidates**"; test `PSQ:236` | **CLOSED** |
| M22 | StoreUnit cannot honour "RAW at PSQ promotion" | split ownership | `StoreUnit:80` — "The deferral is therefore **owned by the PSQ structure**"; §3.2 #1b fires only PSQ-resident slots; `PSQ:181` (§3.6) fires at promotion. Residual = the *residency notice* → `[g-19]` (`StoreUnit:265`) | **CLOSED** (flag carried) |

## Verdict table — Review A LOW (L1–L10)

| # | Restatement | Verification | Verdict |
|---|---|---|---|
| L1 | `Block §6a` ×5 dangling (LoadUnit :25/:50/:117, VLQ :34/:86) | `grep "Block §6a"` = **0 hits**. LoadUnit now cites `Block §6.4 step 3` (:25/:117) and `§1.2`; VLQ cites `Block §6.4 step 3` (:34/:86). `Block §6.4a` used only for store-side (correct, 6+ sites) | **CLOSED** |
| L2 | 10 dead ADR links in the Block header | My link-existence sweep over **all 15** files: **0 dead links**; the Block header's `0041`/`0042`/`0043` links resolve and the slugs were redone. `Block:498(e)` records the sweep obligation | **CLOSED** |
| L3 | `uopNum`/`vl_eff`/`sc_rec` undefined | `Block:136/137` (`uopNum`, `uopNum_max` rows with formulas); `Block:35` (`vl_eff` row); `Block:36` (`sc_rec` row, keyed on the VSQ id). **`uopNum_max = 8` is a bare literal in the §2 table**, but §2.2/§2.6 use it as the `MergeBufferSize`/`VStdEntries`/`VecUopEntries` floor — the I2 "named formula" claim is only half true | **CLOSED** (residual NIT) |
| L4 | `LqIdxW` vs `LQIdxW`; "bank map" vs `bank_map` | `LqIdxW`: live in **`VLQ:16` and `VLQ:27`** (the width **definition**), plus Block's own notes + strike table. `bank map`: 37 live occurrences across **9** files | **NOT-CLOSED** (both spellings still live; the Block sweep (d) claim "zero hits" is false on both halves) |
| L5 | "record frees at loop-end ∧ all-STA-acked" | `Block:204/457/552`, `VectorLSQ:111/189/198` — all strikes/closure notes. Sole residual: `LoadUnit:106` `state_coalesce` row "squash/**loop-end** frees" (a live state-table cell) | **PARTIAL** |
| L6 | CONTEXT.md missing coined terms | `BankAddrW`, `BytePresentW`, `VStdEntries`, `VecUopEntries`, `NSQSize`, `FlowIssueRate` are **all present** (CONTEXT.md:757–763) | **CLOSED** |
| L7 | `ElemIdxW` unconsumed / local constants | `ElemIdxW` is marked "**Reserved**" with a rationale (`Block:139`); `PsIdxW`/`OrbIdxW`/`VsIdxW` have §2 rows. **Still live**: `VLQ:27` `LqIdxW = ceil(log2(VLQSize))`, `RAR:31` `RarIdxW = …`, `RAW:33` `RawIdxW = …`, `PSQ:33` `PsIdxW/OrbIdxW = …`, `VSQ:31` `VsIdxW = …`, `VectorLSQ:32` `NsLsElemW = …` — the preamble (`Block:109/124/216`) claims no such line exists. `RAW:126` also mis-attributes the age matrix to "the PSQ's" | **NOT-CLOSED** |
| L8 | Block same-file ADR 0041 contradiction | `Block:248` — "**NOT frozen: ADR 0041's barrier placeholder shape** … (this line previously read 'ADR 0041 barrier placeholders' in the verbatim list, contradicting §6.5 — L8)"; §6.5 + §8 strike table agree | **CLOSED** |
| L10 | VectorLSQ `+1` bound | `VectorLSQ:46` now "≤ `VLoadPorts`" with the `+1` flagged (§8 #6, `VectorLSQ:202`); `Block:178/184` flags. **`Block:178` still *asserts* "the `accept_vec_uop` bound **is** `VLoadPorts+1` in VectorLSQ §1.1"**, which is now false | **PARTIAL** (residual in the Block parameter row) |

## Verdict table — Review B C1-2 … C1-12

| # | Restatement | Verification | Verdict |
|---|---|---|---|
| C1-2 | Block "loop-end ∧ all-STA-acked" vs VectorLSQ's free condition | `Block:204` + `Block:457` + `VectorLSQ:111` all state the SAME one statement ("STA completion ∧ STD trigger delivered"), `Block:204` explicitly "(C1-2, one statement)"; `Block:552`, `VectorLSQ:198` record g-V2 closed; `Block:488` test | **CLOSED** |
| C1-5 | LoadUnit two-RAR-registration vs RAR's one-registration law | `LoadUnit:183` — "**the pair registers ONE RAR entry, not two (C1-5 — RAR's law)** … the 'head+tail entry pair of RAR §3.5' reading is **struck**"; `LoadUnit:257` `test_misaligned.py` re-worded; `RAR:17/129/160` live one-per-cflow law; `RAR:109` margin re-scoped to two *distinct* cflows | **CLOSED** |
| C1-6 | MB W5 payload | = M16 above | **CLOSED** |
| C1-7 | PSQ `cbo_blocked` unreachable | = M21 above | **CLOSED** |
| C1-8 | PSQ `write_addr` entry-id keying parenthetical | `PSQ:33/40` — "the StoreUnit keys `sc_rec`/`amo_rec` on the **VSQ id** (`sq_phys_idx`) … (`ps_idx`/`orb_idx`) *not* a dispatch-time store key"; `StoreUnit:29/66/98` agree. Residual: the PSQ says entry ids are the "**links**" while `StoreUnit:66` calls them "the links the PSQ keeps" — the *link* datum (entry id per slot) is never returned in a usable form (see NEW-1) | **CLOSED** (ratified) |
| C1-9 | `write_addr` slot bound < a uop's cflow count | `PSQ:40` bound `≤ MaxFlowNum`; PSQ §3.1 "**Slot bound (H10/C1-9)**" para; `StoreUnit:66`; `RAW:40` `≤ MaxFlowNum per call`; PSQ §1.2 "RAW-side twin is RAW's to fix" — RAW fixed it. `Block:498` unchanged (no stale bound) | **CLOSED** |
| C1-10a | promotion-time RAW output undeclared | `PSQ:181` (§3.6) states the rule + that it leaves on the RAW interface; residual owner/port attribution → `[g-V4-adjacent]` (`PSQ:277`); `StoreUnit:80/127` `[g-19]` | **CLOSED** (flag carried; NEW-1 reachability) |
| C1-10b | VSQ `executed` setter undeclared | `VSQ:41` declares `set_executed(tid, uop_id)`; `VSQ:80` field row; `StoreUnit:69` producer row; `VSQ:230` `[g-V4-adjacent]` call-shape flag; `StoreUnit:139` `set_executed` at the RMW | **CLOSED** (flag carried) |
| C1-11 | `PSQCredits` double-owned | `Parent:83` — `state_psq_credits` "**DELETED**"; `PSQ:37` (§3.0) + `PSQ:32` single-owner; `Block:39/156/202`; `LQSupport:130`. ADR §12 R2 rules PSQ-owned; my read of all 15 finds no second counter | **CLOSED** (flags: NEW-2, NEW-6) |
| C1-12 | parent `sc_released` | = M11 above | **CLOSED** |

## Verdict table — F3-1/F3-2/F3-3, S1, Q1/N2

| # | Item | Verification | Verdict |
|---|---|---|---|
| F3-1 | `ByteMaskW` live in LQSupport | `LQSupport:56` now key = `BytePresentW` with an explicit 'no live use anywhere' note; set-wide grep: only `Block:143` (strike) + `LQSupport:56/143/147` (fix notes) | **CLOSED** |
| F3-2 | StoreSet `st_addr_ready_ptr` / phantom `_vec` | = M12 | **CLOSED** |
| F3-3 | LoadUnit two-RAR text | = C1-5 | **CLOSED** |
| S1 | `uopNum` parameterization / `ByteMaskW` / `MaxThreads` / the 8 dangling refs | `uopNum`: parameterized (`Block:136`, NIT `uopNum_max=8` literal). `ByteMaskW`: closed. `MaxThreads`: `Block:122` "not an LSQv2-owned constant" + `[GAP S1a]`. Refs: `Block §6a` ×5 = **0 hits** (fixed); `StoreUnit §3.6` ×2 in LoadUnit → now `StoreUnit §3.3` (both, `LoadUnit:205/242`); `RAW §3.4` in LRQ → now `RAW §3.1–§3.2` (`LRQ:129`) + `test`; `Block §6.6 "VSQ §4"` → **still present** (`Block:468` "snapshot-based VSQ restore, VSQ §4"; VSQ §4 is *Timing* — recovery is VSQ §3.3) and `Parent:109` repeats it. **NEW-4 survives** | **PARTIAL** |
| Q1/N2 (a) | LRQ `mb_link` self-contradiction | `LRQ:81` — "**`{mb_index, bank_map}` — the stored minimum** (Q1 fix: §2 now agrees with §8's [g-L12] disposition)"; `LRQ:197` test | **CLOSED** |
| Q1/N2 (b) | gap-ID collision [g-11]/[g-12] vs g-L11/g-L12 | `LRQ:215/216` and `LoadUnit:281` relabel to `g-L11`/`g-L12` with the collision explained; `Parent:223`/`PSQ:272` keep `[g-11]` = `sc_released`. **Residual**: `LRQ:49` and `LRQ:122` still write the bare `[g-L11]`, and `LRQ:216`'s cross-ref "§8 [g-L12]" — consistent enough; no bare `[g-11]` in the L files | **CLOSED** |
| Q1/N2 (c) | VLQ stale cross-family note | `VLQ:35` "**Cross-family note — LANDED** … the earlier 'their specs update in their own Gate-2 passes' caveat is stale and struck"; `VLQ:191` §8 updated. Residual: `VLQ:34`/`LoadUnit:76` still say the MB W5 alignment "is *being* fixed in the V family's pass" — but MB:55 shows it landed | **PARTIAL** (residual one-clause staleness) |
| Q1/N2 (d) | `allValid` used but never defined | `allValid` is used as a **PSQ entry predicate** (`PSQ:155` drain eligibility `allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed)`; `PSQ:143`; `VSQ:115/197`; `StoreUnit:137/170/220`). The PSQ §2 control table defines `addrValid`/`dataValid`/`has_exception`/`is_sc`/`canWB`/`in_flight` — **no `allValid` field or definition anywhere in the 15 files** | **NOT-CLOSED** |
| Q1/N2 (e) | `sc_eval(tid, rob_idx)` vs `sc_rec[vsq_id]` | `StoreUnit:57` still carries `sc_eval(tid, rob_idx)`; `StoreUnit:98` keys `sc_rec[vsq_id]`; `StoreUnit:1.3` (§1.3) reads "nothing else" — no `rob_idx→vsq_id` lookup exists, so the armed-intent call cannot find "the SC" (the §3.4 #2 text says it polls `sc_rec.valid`, which needs the key). `Parent:124` routes by `rob_idx` | **NOT-CLOSED** |
| Q1/N2 (f) | Block-only cause mnemonics | `Block:102–103` now carries a first-use gloss for all eight mnemonics | **CLOSED** |
| Q1/N2 (g) | PSQ state list lacked `age_matrix` (M6's form) | = M6 | **CLOSED** |
| Q1/N2 (h) | "SC/fence placeholders" phrase in PSQ §3.4 | `PSQ:143` still reads "for **SC/fence placeholders** 'executed' is the VSQ-side gate" — an SC is not a placeholder (VSQ §3.6 placeholders are fence/aq-load only) | **NOT-CLOSED** (NIT) |
| Q1/N2 (i) | StoreUnit §3.1 #3 `is_frag1` vs §1.2 payload | `StoreUnit:110` (§3.1 #3) issues `translate_req(..., is_frag1 per the UnalignQueue high side)`; `StoreUnit:65` (§1.2) payload = `(tag = … + is_frag1, vaddr, tid, cmd)`. Same fragment bit, differently ordered — the §1.2 omission the review named is no longer literal | **CLOSED** (drift only) |
| Q1/N2 (j) | `updateLFST` / `set_canWB` / `VsIdxW` naming | `updateLFST` key now `vsq_id` in StoreUnit/parent/StoreSet (`StoreUnit:68`, `Parent:55`, `StoreSetCL:46/65/166`); `set_canWB` → `set_can_wb` (`Parent:63`); `VsIdxW` has a Block §2 row that explicitly unifies the spelling (`Block:117`) | **CLOSED** |

## NEW defects (not in the two reviews)

- **NEW-1 (H) `PSQ:40` / `StoreUnit:66`, `StoreUnit:265` (`[g-19]`) — the promotion-time RAW fire and the
  PERMISSION to allocate are unreachable as specified.** `write_addr`'s **one call** carries the whole cflow set
  and allocates PSQ *or* ORB entries, but its return is *only* the entry-id list — there is no residency/kind
  discriminator. The StoreUnit must therefore fire `store_addr_writeback` "only for the slots the PSQ reports as
  PSQ-resident" while having no way to learn which those are (`StoreUnit:127/265` says so itself); the PSQ cannot
  fire the deferred ones either without the same discriminator (`PSQ:181`). The recommended safe reading
  (`StoreUnit:127`: "fires the slots the PSQ reports as PSQ-resident and leaves the rest") is not implementable
  from the declared payload. Related: the "**links**" the PSQ keeps (`PSQ:40`) are named but never return a
  slot↔entry-id correspondence either, so the §3.2 STA effect set has no wired path. The flags exist
  (`[g-19]`, `[g-19b]`, `[g-V4-adjacent]`) but they are recorded as *notices*, underselling that the **RAW
  registration of every ORB-routed cflow (and thus the visibility hold's foundation) has no producer**.
- **NEW-2 (H) `Parent:44` + `Parent:110` vs `PSQ:41`/`PSQ:120` (`[g-17]`) — the NSQ-parked uop's OWNER is
  unstated, and the promote-path credit count is therefore undefined.** A vector store uop that parks on credit
  shortfall has **no VSQ entry allocated** (`VSQ` §3.1 allocates only on the dispatch path with the credit/admission
  check) — yet promotion is "in VSQ order" (`Parent:158`, `Block:47`) and PSQ section state is keyed on `vsq_id`
  throughout (`PSQ:41/120/201`). Either the NSQ entry carries a pre-reserved VSQ id (then `sq_snap` and the
  `st_addr_ready`/`drain`/`visibility` frontiers must account for it under R4's no-reuse rule) or promotion must
  allocate one (then "VSQ order" needs its own ordering source). Also: the **data-only ORB entry** that
  STD-before-STA temp-stores (`PSQ:120` case (a)) is described as freeing its credit inside `write_addr`, but
  `write_addr`'s **one call** is the entry-allocating call for the same pass — losing the same pass's allocation
  result is unstated. `[g-17]` records only a *leak-check obligation*.
- **NEW-3 (L) `Parent:109` — live v1 positional phrasing ("same uop-granular cancel **by position**; snapshot-based
  pointer restore (VSQ §4)")** while the file strikes "keep-window" two rows later for exactly this reason, and
  **`Block:468` still cites "VSQ §4"** for recovery (VSQ §4 = Timing; recovery = VSQ §3.3). A grepper lands on the
  wrong section in both files.
- **NEW-4 (L) `Block:124` — a whole sentence is duplicated verbatim** ("Every sub-block spec that previously
  opened with a local `XIdxW = ceil(log2(...))` line now cites these rows instead …"). `VSQ §0` also carries the
  "R1 AMENDED" bullet three times (two verbatim-ish). Editorial, but it inflates the "single statement" claims.
- **NEW-5 (L) `Block:178`** still asserts the *superseded* bound as live fact ("`accept_vec_uop` bound **is**
  `VLoadPorts+1` in VectorLSQ §1.1") while `VectorLSQ:46/191/202` state `VLoadPorts`. Contradiction in a
  vocabulary-authority file, and it defeats the §7 sweep (d)-style greps.
- **NEW-6 (L) the consolidated record's "CORRECTIONS" pass is incomplete vs this task's own item set**: the class
  tallies (`audit…consolidated.md:9–12`) are still the wrong numbers, and §5's row-location errata / the
  "missing-IDs restored as g-16.." action item are not reflected anywhere. (g-8's tombstone *is* now present at
  `:67/73`.)

## Self-containment note

The set is now materially more self-contained than at Gate 2: every one of the 44 findings I was assigned has
live, greppable text, the four mechanism rulings (R1/R2/R3/R4) and the follow-up R5/R6 are wired on both sides of
each seam (R5's load-completion-gate strike is consistent across Block/PSQ/VSQ/LoadUnit/LRQ), and the two
cross-file key spaces (`uop_id` = `(entry_id, uop_idx)`, `sq_phys_idx` ≡ VSQ id) are uniform. **What still blocks
a reader outside the family:** (1) the RAW-registration producer chain for ORB-routed cflows (NEW-1) — an
architect ruling is needed, not a text fix, because it decides whether the store's RAW check is a PSQ output or a
StoreUnit obligation; (2) the NSQ/ORB-entry keying and ownership (NEW-2), which is the same class of question as
the CARRIED `[g-R5-facts]` flag; (3) `allValid` and `sc_eval`'s key (Q1/N2 d/e) are small but genuinely
un-resolvable from the text alone. Two items the fixlogs call closed are **not** closed on live text and should
not be recorded as such: **L4/L7's global spelling-and-width sweep** (the VLQ still *defines* `LqIdxW`, and five
sub-block specs still open with local `…IdxW = ceil(log2(...))` lines) and **S1's "all 8 dangling refs fixed"**
(`Block:468`'s "VSQ §4" survives). No `src/cpu/pyo3/**` file was modified by this audit; all artifacts are under
`/tmp/lsqv2-review/`.
