# A4 — the load pipeline (LoadUnit + LoadQueueReplay)

**Scope reviewed.** ADR 0043 §1 (load half), §6a, §7 (vector-unaligned half), §10 (C-2/C-9), §11 (fu_early / TLBI / Nack / Q40), §12 R3 (+ AMENDMENT), §12 R4 (load-side analogue), §14 G-6/G-7/G-11/G-12, §15 R2/R3/R5, §16 g-L15 / g-1/g-P6, §17 g-L12/g-V10, §20 M4 / `scheduled` / `retranslate`. Files read end-to-end: `docs/block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md` (305) and `docs/block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md` (255); seams checked against `LSQv2_Block_Spec.md`, `LSQv2_LSQParentCL_SubBlock_Spec.md`, `LSQv2_LQSupport_SubBlock_Spec.md`, `LSQv2_VectorLSQ_SubBlock_Spec.md`, `LSQv2_MergeBuffer_SubBlock_Spec.md`, `LSQv2_StoreUnit_SubBlock_Spec.md`, `DTLBProbeCL_SubBlock_Spec.md`.
**Method.** Read both assigned files in section windows (`awk`/`sed`); extracted every normative requirement as a numbered claim; for each, grepped the whole 15-file set for the mechanism's key tokens (`generation_alloc`, `lrq_entry_id`, `retranslate`, `stale_epoch`, `scheduled`, `kill_real_complete`, `set_early_fired`, `write_resolved_addr`, `tlb_hint`, `sched_index`, `VecUopEntries`, `uops[]`/`ls_insts[]`, `free_width`, `FlowIssueRate`); computed the §2 sizing bounds at both tiers; checked every producer/consumer seam in both directions (callee row ↔ caller row ↔ parent W-row).

---

## 1. Verdict tally

| Verdict | Count |
|---|---|
| APPLIED | 31 |
| PARTIAL | 4 |
| MISSING | 1 |
| CONTRADICTED | 1 |
| OVERCLAIM | 1 |
| N/A (superseded or out of these files) | 2 |
| **Total requirement rows** | **40** |

Severity tally: **S1 = 4**, **S2 = 8**, **S3 = 6**.

---

## 2. S1 findings (an implementer builds the wrong hardware)

### R-1 `tlb_hint_id` has no carrier on `translate_result`, so `C_TM` can never wake — PARTIAL→(G-7), S1
- **Requirement (ADR §14 G-7 (i)):** "`C_TM`'s wake keys on the **per-request** TLB response matching the entry's `tlb_hint_id` (the DTLB `translate_result`, XS's `tlb_hint`)".
- **Home checked:** `LSQv2_Block_Spec.md:277` (the frozen `translate_result` row), `:311`, `:393`; `LSQv2_LoadQueueReplay_SubBlock_Spec.md:132` (the wake), `:93` (the field); `LSQv2_LoadUnit_SubBlock_Spec.md:134`; `DTLBProbeCL_SubBlock_Spec.md` (0 occurrences of `tlb_hint`/`hint`).
- **What the text says:** `Block:277` — "`translate_result` | in | CalleeIfcCL | `(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch)`"; `LRQ:132` — "**the per-request `translate_result` match** — the DTLB response whose `tlb_hint` matches this entry's `tlb_hint_id`".
- **Consequence:** the wake predicate compares an id against a field the response does not carry, so `C_TM` never clears; a TLB-miss load cflow blocks forever, `LRQSize` fills, and generation-side backpressure wedges the load path permanently (every miss is fatal). LoadUnit `:39`/`:131` compounds it by claiming the miss arm *is* `miss(tlb_hint_id)` "the encoding is DTLBProbeCL's" — DTLBProbeCL declares no such encoding (dangling "see file F").
- **Suggested fix:** add `tlb_hint_id` to Block §3.3's `translate_result` tuple (and to DTLBProbeCL's E2 row), or re-key `C_TM`'s wake on the returning `tag`'s `idx` if that is the intent.

### R-2 LoadUnit's s0 alignment four-way has no atomic term, but §3.9 asserts C-9's raise — CONTRADICTED, S1
- **Requirement (ADR §10 C-9):** "an AMO/SC whose address is not aligned to its size (2/4/8 B) completes with `FaultInfo(addr_misaligned)` — no fragment split, no second translate"; brief: "Check the s0 alignment check's scope."
- **Home checked:** `LSQv2_LoadUnit_SubBlock_Spec.md:122` (§3.1 #1, the four classes), `:127` (§3.1 #6), `:207` (§3.9's C-9 claim), `:155` (row 2), `:269` (test).
- **What the text says:** `:122` — "(a) **aligned** … (b) **in-line misaligned** … ONE cflow natively … (c) **line-crossing head** … scalar only (d) **vector-unaligned → raise** … **Classes (b) and (c) are scalar-only; class (d) is vector-only.**"; `:127` — "an in-line misaligned scalar access … is **ONE cflow**"; `:207` — "A **misaligned AMO/SC raises** `addr_misaligned` (C-9 … the scalar §3.6 line-crossing path does not serve atomics)".
- **Consequence:** an AMO/SC at e.g. `0x1001`, size 4, is in-line misaligned *within* one 64 B line, so it takes class (b) — one cflow, one translate, normal completion — and never produces `FaultInfo(addr_misaligned)`. C-9's load half (which is the half §3.9 names) is unreachable, and the AMO would issue its RMW `write_data` at a misaligned address. Note `StoreUnit:115` **does** carry the term ("**Misaligned AMO/SC raises the same way** (C-9)"), so the two s0 classifiers disagree and only the store half is wired.
- **Suggested fix:** add an atomic term to LoadUnit §3.1 #1's classification — e.g. class (e) `is_amo_half ∨ is_sc ∧ ¬(addr mod size == 0)` → `addr_misaligned` raise, pre-empting (b)/(c) the way (d) pre-empts them.

### R-3 LRQ's squash free burst exceeds the FreeList `free` port at both sizing tiers — S1
- **Requirement (defect the rulings did not anticipate; §6a "frees it at completion, out of order" + the brief's sizing check):** every bound must hold at `MinimalLsqV2Config` and the VLEN=128 parity config.
- **Home checked:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:43` (`squash_cancel`), `:152` (§3.5), `:223` (test); `LSQv2_LQSupport_SubBlock_Spec.md:31` (`free` bound), `:34` (per-consumer widths); `LSQv2_Block_Spec.md:152` (`MaxFlowNum = VLEN/8`), `:205` (`LoadPorts = 3`).
- **What the text says:** `LQSupport:31` — "`free` | CalleeIfcCL | `(one_hot_mask: size bits)` … | 1/cycle, **popcount ≤ free_width**"; `:34` — "… **free width = 4 (XS)**"; `LRQ:152` — "free entries whose `uop.rob_idx` is flushed — uop-granular (**all cflows of a flushed uop die** …)".
- **Consequence:** a maximal vector load uop holds up to `MaxFlowNum` LRQ entries (16 at parity, 64 at VLEN=512 — `cflows per uop = flow count`, Block `:152`), and a redirect flushes a *set* of `rob_idx`, so one `squash_cancel` asks for ≥16 simultaneous frees against a declared popcount bound of **4**. The bound fails at **both** tiers (16>4, 64>4). An implementer either trips the FreeList's `free` assert on a legal squash or drops frees — entries never return, `free_count` falls, and generation-side stalling wedges the load path after a few squashes. No chunking rule exists anywhere in LRQ §3.5/§1.1.
- **Suggested fix:** state the burst explicitly — either raise `free_width` to `MaxFlowNum` (with `alloc_width`, the same `g-1/g-P6` shape) or rule a multi-cycle free drain for `squash_cancel` and bound the payload accordingly.

### R-4 `kill_real_complete`'s payload cannot form the frozen `fu_real_complete` signature, and no route exists — S1
- **Requirement (ADR §11 + ADR §14 H13's second half):** a killed `early_fired` cflow with no pass in flight gets its one compensating `fu_real_complete`, deduped by the LRQ entry.
- **Home checked:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:71` (the output), `:152` (§3.5's path (b)), `:164`; `LSQv2_Block_Spec.md:290` (the frozen row), `LSQv2_LSQParentCL_SubBlock_Spec.md` (`kill_real_complete` = 0 occurrences; "All Block §3.1 CallerIfcCL rows are fired **from the parent**", `:85`).
- **What the text says:** `LRQ:71` — "`kill_real_complete` | **`(tid, lrq_idxs ≤ LRQSize)`** …"; `Block:290` — "`fu_real_complete` / `fu_early_complete` / `fu_nack` | out | CallerIfcCL | **`(cluster_id, iq_local_id[, seqnum])`**".
- **Consequence:** the LRQ holds **no IQ identity at all** (`grep cluster_id|iq_local_id` in the LRQ = 0), so it cannot produce the frozen payload it claims to fire; and the edge has **no parent W-row** and no Block §3.6 declaration, while the parent is the only legal firer of Block §3.1 outputs. The no-pass kill compensation therefore either never reaches the IQ/scoreboard — the exact permanent-pending wedge H13 was ruled to close — or an implementer invents an identity the LRQ does not hold. The payload also disagrees on shape between the only two documents that name it.
- **Suggested fix:** make the LRQ's output a per-entry event that the **parent** (or LoadUnit) fans out into `fu_real_complete(cluster_id, iq_local_id)`, which requires `cluster_id`/`iq_local_id` to ride `generation_alloc`'s `uop` payload (they are not there today) — or re-scope H13's no-pass half back to the LoadUnit with a `lrq_kill` event.

---

## 3. S2 findings

### R-5 LoadUnit §2's `s2_l` row says `lrq_entry_id` is "None on Nack/skip" — contradicts the §15 R3 AMENDMENT it is restating — CONTRADICTED, S2
- **Requirement (ADR §12 R3 AMENDMENT):** `generation_alloc` returns `lrq_idx`; the LoadUnit **latches it** into its pass (`lrq_entry_id`); the s3 fate edge carries it back.
- **Home checked:** `LSQv2_LoadUnit_SubBlock_Spec.md:101`.
- **What the text says:** "+ query bookkeeping `{rar_alloc_id, raw_alloc_id, lrq_entry_id}` **(None on Nack/skip)**" … "**`lrq_entry_id`'s PRODUCER (ADR §15 R3 AMENDMENT … this field had none):** it is the `lrq_idx` that `generation_alloc` returned … latched at the **generation/s0-accept edge**".
- **Consequence:** the brace includes `lrq_entry_id` in the None-on-Nack group. A table-transcribing implementer clears it on a `C_RAR`/`C_RAW` s2 Nack — a hot path — and then the row-3 replay `enqueue` carries no id, so the entry cannot be reused and a **second** slot is allocated: exactly the LOD-2 defect the amendment exists to close. The cell self-corrects two sentences later, which is why this is S2 and not S1.
- **Suggested fix:** split the brace — `{rar_alloc_id, raw_alloc_id}` (None on Nack/skip) and `lrq_entry_id` (never None; birth-latched).

### R-6 `stale` is absent from the normative selection predicate — PARTIAL, S2
- **Requirement (ADR §11 TLBI):** a stale entry "is not selectable by normal selection"; "the stale mark itself blocks selection".
- **Home checked:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:144` (§3.3), `:158` (§3.6 (i)), `:186` (§4 step 3/4).
- **What the text says:** `:144` — "Candidates = **`allocated ∧ ¬scheduled ∧ ¬blocking`**" (the formula, quoted as "the predicate's load-bearing premise"); `:186` — "(3) … stale entries excluded from selectable-by-staleness …; (4) selection … **the predicate `allocated ∧ ¬scheduled ∧ ¬blocking` now excludes every cflow with a pass in flight**".
- **Consequence:** §3.3's formula — the one an implementer codes — has no `¬stale` conjunct, and §4's step (4) re-states it identically one line after step (3) claims the exclusion. A stale entry selected under `retranslate = 0` (§3.6: "Every other selection sets `retranslate = 0`") re-issues against a possibly-invalid `resolved_addr` — the precise consumption §3.6 (i) forbids — and, because the normal path never re-translates, `stale` never clears and `tlbi_sync_comp` cannot reach zero.
- **Suggested fix:** write `allocated ∧ ¬scheduled ∧ ¬blocking ∧ ¬stale` in §3.3 and in §4 step (4).

### R-7 `set_early_fired` has no caller-side declaration and no parent W-row — MISSING (of the row), S2
- **Requirement (ADR §11 Q36 / H13):** the LRQ entry's `early_fired` bit has a declared write edge from LoadUnit s2.
- **Home checked:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:45` (callee row, caller = "LoadUnit s2"); `LSQv2_LoadUnit_SubBlock_Spec.md:193` (§3.8 names the port) but **§1.2's CallerIfcCL table (lines 65–90) has no row** (`grep set_early_fired` in §1.2 = 0); parent W-table = 0 occurrences.
- **What the text says:** `LRQ:45` — "`set_early_fired` | **LoadUnit s2** (the `fu_early_complete` fire site — LoadUnit §3.8) | `(tid, lrq_idxs ≤ LoadPorts)`".
- **Consequence:** this is the same defect class LRQ itself recorded as H13 ("§2 and LoadUnit §3.8 both said … but no port carried it") — the callee half was added and the caller half was not. LoadUnit §1.2 is the file's normative output declaration, so an implementer wiring the outputs table never creates the edge and `early_fired` stays `False`: the dedupe point never arms, every early gets no compensation, and the Q36 exactly-once property degenerates.
- **Suggested fix:** add the row to LoadUnit §1.2 and, if the parent routes it, a W-row (or state explicitly that LoadUnit drives it through W3's LRQ interface).

### R-8 `write_resolved_addr`'s routing citation is wrong and no W-row exists — S2
- **Requirement (ADR §12 R3's address half / the F-22 erosion fix):** the entry's line PA has a declared writer.
- **Home checked:** `LSQv2_LoadUnit_SubBlock_Spec.md:71` (caller row: "LRQ (**parent W6a**; LRQ §1.1)"); `LSQv2_LSQParentCL_SubBlock_Spec.md:60` (W6a — carries **only** `generation_alloc`; `grep write_resolved_addr` in W6a = 0); `LSQv2_LoadQueueReplay_SubBlock_Spec.md:42` ("the parent's W-table **carries no W# for it**, and LoadUnit §1.2's row claims none").
- **What the text says:** three documents give three different routings — "parent W6a" / "no W row" / "LoadUnit §1.2's row claims none" (the last is false: §1.2 does claim W6a).
- **Consequence:** the parent is the router; a reader following W6a wires `generation_alloc` only, so `resolved_addr.line_paddr` is never written. Every replay then departs from an entry with a VA and a `bank_map` but no line PA — `LRQ:88`'s F-22 note and `test_replay_from_entry`'s "refreshes on re-translation" both fail, and the stored-address replay key is half-populated by construction.
- **Suggested fix:** give `write_resolved_addr` its own W-row (or attach it to W3's s2-class edges) and correct LoadUnit §1.2's citation to match.

### R-9 `generation_alloc`'s `cause`/`block_ref` payload members have no defined value at a cause-free birth — S2
- **Requirement (ADR §12 R3; LRQ §1.1 H12 payload completeness):** the payload carries every field the mutation discipline says the birth writes.
- **Home checked:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:40` (payload), `:100` (mutation discipline: `cause` written at birth), `:90` ("One of the 8 causes … **Asserted one-hot at free**"), `:106` ("`False` for a **cause-free** generation"), `:205` (test: "one-hot cause at free"); `LSQv2_LoadUnit_SubBlock_Spec.md:71` (caller payload lists `cause`) — LoadUnit never states **what** it passes.
- **What the text says:** `LRQ:40` — "`cause` + `block_ref` **in their §3.2 initial forms**"; §3.2 supplies only per-cause `blocking` initials, not an initial `cause`.
- **Consequence:** a first-pass generation has no cause, yet `cause` is a required payload member, `§0`'s set has 8 values with no "none", and §2 + `test_enqueue_kinds` assert one-hot **at free**. An implementer must invent a value: a bogus real cause (a wrong wake key and a wrong one-hot report) or an out-of-set value (the hard assert fires on a legal first-pass completion).
- **Suggested fix:** either delete `cause`/`block_ref` from the birth payload and make the replay rewrite their only write, or define a birth value (e.g. "unblocked, `blocking=False`, `cause` only written at the first replay") and scope the one-hot-at-free assert to entries that have replayed.

### R-10 the load-side translate Nack is claimed but has no mechanism — OVERCLAIM, S2
- **Requirement (ADR §11 B-7):** "a Nacked cflow keeps its mark in the [entry] … and drives its own re-translation".
- **Home checked:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:42` and `LSQv2_LoadUnit_SubBlock_Spec.md:71` both cite "**a Nack re-issue**" as a second writer of `write_resolved_addr`; `LSQv2_LoadUnit_SubBlock_Spec.md:100`/`:131` (the 3-way `translate_result` = hit/fault/miss — **no nack arm**); `LSQv2_LoadUnit_SubBlock_Spec.md:210–212` (§3.10 covers TLBI only); `LSQv2_TestbenchInjection_Spec.md:132` (`translate_nack(tag)` exercises "parent `W4a`, **PSQ §3.9**"); load-side `Nack` occurrences in LoadUnit are all RAR/RAW s2 nacks.
- **What the text says:** `LRQ:42` — "first translation and every re-translation alike (§3.6's stale refresh **and a Nack re-issue** both land here)". The ADR's own B-7 bullet names only "the **PSQ/ORB** entry".
- **Consequence:** the specs assert a load-side entry-driven Nack retry that no block implements (no s1 nack outcome, no entry mark, no cause, no selection class) and no test drives (the TB's `translate_nack` reaches only the store path). A load `translate_req` that the TB Nacks has no s1 arm to consume it. Either the claim must be struck from `write_resolved_addr`'s justification, or the load half of B-7 must be built (mirror `no_valid_translation` on the LRQ entry + a selection class).
- **Suggested fix:** state B-7's load-side scope explicitly; if it is store-only, delete "and a Nack re-issue" from both `write_resolved_addr` rows.

### R-11 LoadUnit §0/§1.1/§2/§3.1a name the **deleted** `uops[]` record and a per-accept free edge — PARTIAL (G-11/§20), S2
- **Requirement (ADR §14 G-11 as re-scoped by §20):** the record frees when the instruction's **last** load uop reaches `execute_vec_load` accept, and the record is `ls_insts[rob_idx]` (`uops[]` and `VecUopEntries` are deleted).
- **Home checked:** `LSQv2_LoadUnit_SubBlock_Spec.md:16` (§0), `:59` (§1.1), `:107` (§2), `:118` (§3.1a #4) vs the file's own `:251` and `:257` (§6); `LSQv2_VectorLSQ_SubBlock_Spec.md:109` (`§3.2 #4` — "**the instruction's LAST uop**"); `LSQv2_Block_Spec.md:247`.
- **What the text says:** `:118` — "the **VectorLSQ `uops[]` record** frees at **`execute_vec_load` accept** — **this stage's entry edge** … **This block is the accept site, so this block is the release edge**"; `:107` — "without the release `VecUopEntries` leaks one record per vector load and vector-load dispatch wedges after `VecUopEntries` loads"; `:251` — "the VectorLSQ instruction record (`ls_insts[]`) frees **when the instruction's last load uop** reaches this accept".
- **Consequence:** four normative sites name a table ADR §20 deleted, a parameter §20 called a category error, and a **per-accept** free with no "last sibling" qualifier — while the same file's two test obligations and VectorLSQ §3.2 #4 state the per-instruction/last-uop form. Coding §3.1a #4 literally frees `ls_insts[rob_idx]` at the *first* sibling's accept, dropping the cross-uop config VectorLSQ `:109` says remaining siblings "still read".
- **Suggested fix:** sweep `uops[]` → `ls_insts[]`, `VecUopEntries` → "the instruction record", and add the last-sibling qualifier at all four sites.

### R-12 `sched_index` rides `reissue_out` but is undeclared and not carried by the consumer — S2
- **Requirement (ADR §12 R3 AMENDMENT):** one handle, `lrq_idx`, on every edge.
- **Home checked:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:69` (output payload), `:212` (test refers to `sched_index` as the *old* path); §2's field table (`:83–98`) — **no `sched_index` row**; `LSQv2_LoadUnit_SubBlock_Spec.md:60` (`lrq_reissue` payload lists "stored resolved address + cause echo + `retranslate`" — **no `sched_index`**).
- **What the text says:** `LRQ:69` — "`reissue_out` | `(cflow payload incl. the entry's resolved-address identity, **`sched_index`**, `retranslate: 1 bit`)**".
- **Consequence:** a field with no §2 declaration, no stated value (the entry index? `lrq_idx`? a selection slot?), and no consumer row — the two ends of the `reissue_out` → `lrq_reissue` seam disagree about what rides the edge. It is also redundant with the ruled `lrq_idx`.
- **Suggested fix:** delete `sched_index` (the payload's entry identity is `lrq_idx`) or declare it in §2 and add it to LoadUnit §1.1's `lrq_reissue` row.

---

## 4. S3 findings (clarity / naming / citation / hygiene — one line each)

1. **`has_mask` survives in Block despite ADR §20 collapsing it into `has_exec_context`** — `LSQv2_Block_Spec.md:56`, `:175`, `:388` all say "mask/**has_mask**" while `LSQv2_MergeBuffer_SubBlock_Spec.md:189` records the flag as "**DELETED (ADR §20)**"; one field, two names, in the normative core.
2. **`ss_dep.sq_idx` is a VSQ id spelled `sq_idx`** — `LSQv2_LoadUnit_SubBlock_Spec.md:58` glosses "`sq_idx` (a VSQ id)"; ADR §20 ruled `vsq_id` the canonical spelling for exactly this id class (`g-P2`'s rename rationale) — a known former-instance risk the brief lists.
3. **LoadUnit §1.2's `dcache_load_pa_req` row never says what `idx` carries** — `LSQv2_LoadUnit_SubBlock_Spec.md:72` and `LSQv2_Block_Spec.md:287` both list `idx` with no value, while the translate path *does* state it (`idx=lq_idx`, `LoadUnit:123`) and W11 routes D-Cache responses "by `idx`/`is_frag1`" (`parent:66`) — the response key is unresolvable from the row that produces it.
4. **`LRQ §1.4` says "Not 'None' any more (§1.3 carries three outputs)"** — `LSQv2_LoadQueueReplay_SubBlock_Spec.md:75` — but two of the three are internal interfaces (`reissue_out`, `kill_real_complete`) and one of them has no route (R-4); the heading "CallerIfcCL Outputs" invites the parent-routing reading that does not exist.
5. **LoadUnit §7's `g-1` tombstone points at "§1.1's `generation_hold` row, §3.1a #3, and §3.8"** — `LSQv2_LoadUnit_SubBlock_Spec.md:302` — `§3.8` is the ADR-0033 signal-discipline section and contains no `FlowIssueRate`/`k ≤ generation width` statement (`grep` = 0); a dangling section citation in a closure note.
6. **LRQ §7's `g-11` note self-falsifies its own grep** — `LSQv2_LoadQueueReplay_SubBlock_Spec.md:247` asserts "no live occurrence of either symbol" while the note itself spells `sc_released`/`non_spec_release` (the file does hedge this correctly by scoping to "live normative use", so this is hygiene only, not a false attestation).

---

## 5. Full requirement checklist

| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
| 1 | §1 vector-LDU coalesces active flows into cflows; 1 translation + 1 dcache beat per cflow; return beat scatters via reverse bank map | APPLIED | LoadUnit:116,118,125,189; :72 (VLENB beat + `bank_map`); :80 (scatter payload) |
| 2 | §1 vector execute ports carry the full address-operand set, read by ReadOperand (Phase A) | APPLIED | LoadUnit:16,59; Block:367 |
| 3 | §1 VectorLSQ/LoadUnit never reads a register, never a dispatch-time register value | APPLIED | LoadUnit:16,139; VectorLSQ:107 |
| 4 | §1 a replayed cflow re-translates/re-queries from the entry's stored resolved address; operands never re-read | APPLIED | LRQ:30,69,88,106; LoadUnit:16,60,156,260 |
| 5 | §20 M4 the uop SHAPE rides the port (not the record, not the pending table) | APPLIED | LoadUnit:59,115; Block:367; StoreUnit:54; VectorLSQ:47 |
| 6 | §6a LRQ = the load's per-CFLOW structure; alloc at generation, free at completion out of order | APPLIED | LRQ:13,85,106,110; LoadUnit:76 |
| 7 | §6a replay reuses the same entry with a cause code | APPLIED | LRQ:111; LoadUnit:156 |
| 8 | §6a "RAR registration rides the entry" | N/A (superseded by §14 G-4 + §17 `g-L13`) | LRQ:29,94 (deletion stated); LoadUnit:73 |
| 9 | §6a LRQ-full stalls generation at the source; no load-side NSQ/ORB | APPLIED | LRQ:16,20,192; LoadUnit:117 |
| 10 | §6a `LRQSize` is an independent throughput parameter | APPLIED | LRQ:22; Block:191,225 |
| 11 | §6a scalar loads uniform: 1 flow = 1 cflow = 1 LRQ entry | APPLIED | LoadUnit:50,76,125; LRQ:13,106 |
| 12 | §6a load commit mirrors R1–R3 (parked holds the entry open; a fault is a completion) | APPLIED | LoadUnit:25,155,172 |
| 13 | §6a MDP/ordering gates are per-uop; whole cflow generation held until the gate passes | APPLIED | LoadUnit:25,117,139,258; LRQ:26 |
| 14 | §6a MergeBuffer unchanged in shape | APPLIED | LoadUnit:118; MergeBuffer:12 (§6a bullet) |
| 15 | §12 R3 entries allocate at generation; s3 `enqueue` is the fate edge only | APPLIED | LRQ:39,106,113; LoadUnit:76 |
| 16 | §12 R3 multi-generator race closes via `free_count ≥ k` + atomic combined prealloc | APPLIED | LRQ:41,168,207; LoadUnit:117 |
| 17 | §12 R3 AMENDMENT `generation_alloc` returns `lrq_idx` combinationally; LoadUnit latches `lrq_entry_id`; s3 carries it back | PARTIAL | LoadUnit:71,99,101,254; LRQ:40,212 — **but LoadUnit:101's "(None on Nack/skip)"** (R-5) |
| 18 | §12 R4 VSQ retire/free split (load-side analogue) | N/A | no load-side analogue in these two files (store-side: VSQ/PSQ) |
| 19 | §14 G-11 VectorLSQ record frees at `execute_vec_load` accept | PARTIAL | LoadUnit:16,59,107,118 (per-accept, `uops[]`, `VecUopEntries`) vs LoadUnit:251,257 + VectorLSQ:109 (last sibling, `ls_insts[]`) — R-11 |
| 20 | §15 R5 LoadUnit's `state_coalesce` keeps its lifetime, outlives hold/park | APPLIED | LoadUnit:107,118,257 |
| 21 | §14 G-12 parent owns the dispatch-latched pending table with the 5 marks; LoadUnit §1.1 names it, not `VecLSQUop` | APPLIED | LoadUnit:58,139,268; parent:74,75 |
| 22 | §14 G-6 nuke = squash + refetch unconditionally; fresh dynamic instance + fresh generation-time entry | APPLIED | LoadUnit:16,159,172,225,260,270; LRQ:117,154,182 |
| 23 | §14 G-6 "replays from its stored VA" is the live-entry kind only | APPLIED | LoadUnit:16,159,162; LRQ:63,117,122 |
| 24 | §15 R2 zero-participation load uop completes vacuously at the `alloc_slot`/`vec_exec_context` edge | APPLIED | LoadUnit:115; MergeBuffer:87 (§3.2 #1); VLQ:178,190 |
| 25 | §11 `fu_early_complete` entry-deduped compensation (one per early, final completion or kill) | APPLIED | LoadUnit:193–196; LRQ:164; LRQ:45 (setter port) |
| 26 | §11 the setter's **caller** row (`set_early_fired`) | MISSING | LRQ:45 declares it; LoadUnit §1.2 (65–90) has no row; parent W-table = 0 — R-7 |
| 27 | §11 TLBI stale-on-entry: marks on LRQ entries, per-entry re-translation, epoch-stamped responses, `tlbi_sync_comp` = 0 | APPLIED | LRQ:44,95,96,158,183; LoadUnit:212,285; parent:71; Block:547 |
| 28 | §11 "both frontiers hold at stale entries" (load side: the stale mark blocks selection) | PARTIAL | LRQ:158,186 claim it; **§3.3:144's predicate has no `¬stale`** — R-6 |
| 29 | §11 cflow translate Nack entry-driven retry (B-7), load side | OVERCLAIM | LRQ:42; LoadUnit:71 cite "a Nack re-issue"; no load nack arm (LoadUnit:100/131/210) ; TB:132 routes only PSQ/W4a — R-10 |
| 30 | §11 per-uop `create_vec_load`; per-uop-destination scoreboard; vstart-resume no-access | APPLIED | LoadUnit:189,195; MergeBuffer:96 (Q40), 123 (`g-V6` skip) |
| 31 | §10 C-2 `amo_old_value(sq_phys_idx, data, size)` at the completing `is_amo_half` cflow's **final** completion, once-per-completion = `set_reservation`'s | APPLIED | LoadUnit:84,206,269; Block:387; parent:73 (W18) |
| 32 | §10 C-2 `sq_phys_idx` reaches LoadUnit via the parent's pending table keyed `lq_idx` | APPLIED | LoadUnit:61,206; parent:74,75 (W18b) |
| 33 | §10 C-9 misaligned AMO/SC → `FaultInfo(addr_misaligned)`, no split/second translate; **s0 alignment check scope** | CONTRADICTED | LoadUnit:207 asserts vs :122/:127's four-way (no atomic class); StoreUnit:115 has it — R-2 |
| 34 | §7 vector unaligned raises; the s0 alignment check gains a vector term | APPLIED | LoadUnit:17,122,126,155,252 |
| 35 | §14 G-7 `C_TM` re-keys on the per-request response matching `tlb_hint_id` | PARTIAL | LRQ:93,132; LoadUnit:134 — **Block:277/311 `translate_result` carries no hint field; DTLBProbeCL = 0** — R-1 |
| 36 | §14 G-7 LRQ §2 gains `stale_epoch` | APPLIED | LRQ:96,235 |
| 37 | §16 `g-L15` `mb_index` + vector `lq_idx` ride `execute_vec_load` | APPLIED | LoadUnit:59; Block:367; VectorLSQ:47 |
| 38 | §17 `g-L12` element→byte-key map re-derived from stored `mb_index` + `bank_map` | APPLIED | LRQ:89 (normative home); LoadUnit:118 (cites it) |
| 39 | §20 `scheduled` set at GENERATION, cleared at the s3 FATE; `¬scheduled` means "no pass in flight" | APPLIED | LRQ:31,86,100,108,144,176,186,213 (predicate, kill split, timing table, test all consistent) |
| 40 | §20 `retranslate` = 1-bit field on `reissue_out` + the `lrq_reissue` row; producer declared and written | APPLIED | LRQ:69,160 ("every other selection sets `retranslate = 0`"); LoadUnit:60,212 |

*(Rows 39–40 and the §16/§17 `g-V6`/`g-V10` rows are the two most cleanly-delivered rulings in this area: every hop of the `scheduled` lifecycle and both halves of the `retranslate` carrier are stated on both ends.)*

---

## 6. Flags for the architect (spec gaps, open decisions)

1. **Sizing: the FreeList `free_width = 4` cannot absorb the LRQ's squash burst** (R-3). Either `free_width` becomes a per-consumer parameter like `alloc_width` (LRQ = `MaxFlowNum`), or `squash_cancel` needs a ruled multi-cycle drain. This is a **parameter gap, not a wording gap** — the value is inherited from XS and was never re-derived for the cflow era, where one uop owns up to `MaxFlowNum` entries.
2. **`translate_result` needs a `tlb_hint_id` field** (R-1), or G-7 (i)'s `C_TM` wake needs re-keying. Owner: Block §3.3 + the DTLBProbeCL E2 addendum (neither is in the 15-file LSQ set for the addendum half).
3. **H13's no-pass kill compensation has no route and an unformable payload** (R-4). Needs an architect decision: does the LRQ gain `cluster_id`/`iq_local_id` on `generation_alloc`'s `uop`, or does the compensation move back behind a LoadUnit event? The current text claims it fires `fu_real_complete` itself, which Block §3.1 forbids for a non-parent block.
4. **Is B-7's entry-driven translate retry load-side at all?** (R-10) The ADR names PSQ/ORB only; the specs claim a load-side instance; the TB drives only the store side. One ruling closes it either way.
5. **`generation_alloc`'s `cause`/`block_ref` at a cause-free birth** (R-9) is an open interface question: the H12 payload-completeness rule and the "one-hot cause at free" assert cannot both hold without a defined birth value.
6. **C-9's load-half home** (R-2): if the AMO/SC misalignment check belongs at s0 in the LoadUnit, §3.1 #1 needs a fifth class; if it belongs only in the StoreUnit STA, §3.9's claim ("completes with `FaultInfo(addr_misaligned)`) must be re-scoped, because the load half *is* the LoadUnit's pass.
7. **Open-items discipline in these two files is clean** — LoadUnit §8 (4) and LRQ §8 (5) are all tombstoned with an ADR ruling cited; no live "STILL OPEN" presentation for a ruled flag was found in either file. The defect class in these two files is **stale normative prose** (R-5, R-11) rather than open registers.
8. **Sizing checks that *do* pass** (computed, both tiers): `k ≤ MaxFlowNum` vs `alloc_width = MaxFlowNum` (16/32/64) with `LRQSize` ≥ `MaxFlowNum` (parity 120≥16, minimal 24≥16); `FlowIssueRate = 1` + `LoadPorts = 3` ⇒ per-cycle union ≤ 4 ≤ 16; `enqueue ≤ LoadPorts` consistent with one shared s0–s3 instance set; `generation_alloc ≤ MaxFlowNum` vs `LRQSize` at both tiers. Only the **free** side (R-3) fails.
