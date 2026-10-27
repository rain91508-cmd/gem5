# LSQv2 spec set — comprehensive review against ADR 0043 and the related plan-sets

**Date:** 2026-10-08
**Subject:** the 15 `LSQv2_*` cycle-level specs (`docs/block_spec_cl/`), reviewed against ADR 0043 §1–§20 and the four LSQ plan-sets.
**State reviewed:** HEAD `27a31556db` ("round-3 verification + its fixes"), worktree clean over `docs/`.
**Method:** independent fresh pass. 10 scoped reviewers in parallel (ADR §1–§11 / §12–§15 / §16–§20 faithfulness, plan-sets, the W-row seam matrix, the flag/tombstone census, and four per-cluster quality reviews) plus a homes-list completeness audit and three adversarial verifiers. Every blocker/major finding below was re-read by the orchestrator or by a verifier before being recorded; **nothing is reported on a grep hit alone.**
**Supersedes nothing.** Prior rounds (`review_2026-10-07-*`, `verification_2026-10-07-*`) remain valid as the record of what they fixed; this review measures what remains.

**Evidence labels used throughout:**
`V` = verified directly by the orchestrator (cited text read here) · `A` = confirmed by an independent adversarial verifier · `S` = single-source, reported by one reviewer, **not yet independently confirmed**.

---

## 1. Verdict

**Faithfulness to ADR 0043: high, and the round-3 claim is substantially true.** Of the rulings that name `Homes:`, essentially every named home received its edit. The §8 registers — the layer round 2 left with ~21 false "STILL OPEN" presentations — are now genuinely clean: **zero of ~165 register entries across the 15 files presents a ruled flag as open** `A`. The override chains (§14 G-10 → §15 R1 → §20 M2; §12 R4 → §14 amendment → §20 ring-bound; §13 R5 → §14 G-6) propagate to both producer and consumer. No settled mechanism has been re-opened.

**The set is not yet implementable, and the reason is structural rather than editorial.** Three conclusions, in descending importance:

1. **ADR 0043's per-ruling checklist cannot serve as the set's verification instrument.** §20's closing note rules that a ruling is delivered as "a per-ruling checklist — each ruling names the files it must appear in", verified by two mechanical gates. In fact **the ADR carries 9 `Homes:` clauses against the 24 rulings in §20 alone** `V`, and **every shape-changing ruling except M4 was under-scoped** — including two cases where an *unlisted* dependent now drives a field value or a hardware width an implementer would build wrong (§20 M5 → the PSQ; §20 M6 → LQSupport and RAW). Both prescribed gates are blind to this by construction: a census keyed on listed homes cannot find an unlisted dependent.
2. **Two dependencies reach outside the 15 files and neither is satisfiable today** — the DTLBProbeCL E2 addendum was never written (§4), and the §20 IQ-entry record split has no home in the IQ spec (§5).
3. **Coherence holes: two blockers confirmed outright, two more reported and still single-source, and seven of ADR 0043's own rulings shown to be unsound rather than mis-applied** (§6.2). After adversarial verification, all four store-cluster "blockers" resolve to **two real blockers** (B-1's placeholder retire wedge, B-2's credit leak), **three majors** (the ORB liveness chain, the `drain`-frontier vacuity, the un-gated promotion fire site) — and **two of the nine reported majors were refuted outright** (the CBO `allValid` and SEGMENT-encoding claims). Both surviving blockers are **one-word defects in a single definition in one file**, invisible to every check in the set.

**Round 3's specific thesis — "a cross-file ruling propagates to the files that name it and stops at the site that references it" — is confirmed and is now measurable.** It is not bad luck. It is the predictable consequence of conclusion 1.

---

## 2. Axis A — Faithfulness

### 2.1 Where faithfulness holds

Verified present and faithful in both producer and consumer: the cflow hierarchy and bank geometry (§1), line-membership coalescing, the operand-delivery boundary, PSQ free-list + `nsLsElem`/`psLsElem` naming (§2/§2a/§7a), the age matrix and uniform forwarding key (§3/§4), the ORB swap and reader-guard (§5), the NSQ (§6), the load-side redesign (§6a), vector commit R1–R3 with the R5/M1 amendments (§8), StoreSet under cflows (§9), the aq/rl/FENCE placeholder package and AMO-DRAIN (§10), and §11's carry-over set `V/A`.

The five rulings that changed the *most* machinery all landed at their named homes: §20 M4 (shape fields on both vector ports — spelled identically and in the same order at `Block:364/365`, `Parent:55`, `VectorLSQ:47/48`, `LoadUnit:16/59`, `StoreUnit:16/54`) `A`; §20 M2 (`reserve_credits` keyed by `vsq_id`) `A`; §20 `mdp_wakeup`'s `vsq_ids` (identical at all three sites) `A`; §17's register-integrity actions `A`; §20 M3's two-trigger FREE `A`.

### 2.2 The homes-list is the binding constraint (O-1 … O-13)

`LSQv2_LQSupport_SubBlock_Spec.md` is not an accident of scale — §20 M6's list reached 3 files and the set has 15.

**[blocker] O-1 — §20 M6 vs LQSupport: a struck premise still derives a hardware width.** `V`
Homes: `PSQ §1.1/§3.1/§3.2, StoreUnit §3.1a/§3.2, Block §2.3` — LQSupport absent.
- `LQSupport:34` — "PSQ = **`MaxFlowNum`-derived** (… one `write_addr` call carries **one uop's whole cflow set** … **not** `storeAddrPorts`-derived: `do_allocate(count ≤ alloc_width)` must be able to take a maximal uop's ≤ `MaxFlowNum` slots in one call)"; repeated at `:35`, `:117` (§3.5), and as a **test obligation** at `:151`.
- Against `PSQ:132` — "`write_addr` is a **PER-CFLOW** call: ONE slot per call**, bound ≤ `storeAddrPorts + VStoreAddrPorts` calls/cycle", with `PSQ:134` striking the cited sentence verbatim.

Under a per-cflow call, every PSQ-side `do_allocate` has `count = 1`; no single call ever needs `MaxFlowNum`. The derivation is **inverted, not merely over-wide** — `:34` explicitly rejects the now-correct basis, and `:151` would encode the struck interface as golden behaviour. LQSupport §1.1 is the **sole normative site in the set** for the PSQ instance's `alloc_width` `A`.
*Fix:* restate `LQSupport §1.1/§3.5/§6` in per-cflow terms, **and** add LQSupport to M6's `Homes:`.

**[blocker] O-2 — §20 M6 vs RAW's CAM width.** `V`
`LSQv2_LoadQueueRAW_SubBlock_Spec.md:44` — the merged worst case is "a maximal vector store uop's whole cflow set (`≤ MaxFlowNum`) **delivered in one call plus the scalar STA slots that merge into the same call** (`storeAddrPorts`; H10/C1-9 aligned)", bound "1 call"; `RAW:83` sizes `P0Slots = MaxFlowNum + storeAddrPorts` from it. Legal per-cycle maximum after M6 is `storeAddrPorts + VStoreAddrPorts` **calls**, one slot each. RAW is not an M6 home. The bound is conservatively *large*, so behaviour is safe — but the stated justification is a struck interface and an implementer sizing a CAM fan-in will size it from the wrong census.

**[blocker] O-3 — §20 M5 vs the PSQ: three sites hard-wire to 0 the bit M5 made load-bearing.** `V`
§20 M5 ruled that on the **store** side `is_frag1` becomes the cross-line **line index** (`0` ⇒ low line, `1` ⇒ high line) precisely so a cross-line store's two translations can be told apart when `idx` is the same `vsq_id` for both.
- `PSQ:61` (§1.3) — the re-issue output is declared `(tag = ADR 0022 is_sq=1` + **`is_frag1=0`** … "the store side never sets `is_frag1`, ADR §15 R4")
- `PSQ:237` (§3.9) — same declaration, verbatim, for the **stale/Nacked entry-driven re-translate**
- `Parent:79` (W4a) — same `(tag = ADR 0022 is_sq=1 + is_frag1=0 …)`
Both PSQ sites cite **§15 R4**, i.e. the pre-M5 authority. The entry-driven re-translate is exactly the path on which a cross-line store's high line re-requests translation. Consequence: the two re-issue responses are indistinguishable (same `idx`, same `is_frag1`) — wrong PA into the wrong entry — and `PSQ:283`'s §6 test would **fail a correct implementation**. Note the PSQ's *drain*-side claims (`PSQ:29/:184/:266`) are correct: M5 says "the drain path unaffected"; the defect is confined to the `translate_req` sites.

**[major] O-7/O-8 — §20 M1 `sta_done` never reached its consumers.** `V`
Direct measurement of `sta_done` occurrences: **Block 20, PSQ 26, Parent 3, StoreUnit 2 — and VSQ 0, RAW 0, LRQ 0.**
M1's homes list (`Block §0, PSQ §3.1a/§3.4/§3.8, parent §3.4`) names only the *producer and publication* side. The three files that restate the facts as their own rule carry the pre-M1 form:
- `VSQ:49–51` — `cflow-resident` = "every cflow … has a real PSQ entry"; `raw_check_complete` = "reached its outcome **or is vacuous**", unqualified; `VSQ` has zero `sta_done`.
- `RAW:11/19/92/167` — "an **addr-unknown store has no PSQ entry yet** … and is therefore *outside the PSQ*, exactly like an ORB-resident store: one condition covers both" — this is **verbatim the claim M1 shows to be an empty-set-universal error**.
Block §2.6:244 itself points at the missing home: "then consumed by the VSQ's retire walk (VSQ §1.2/§3.2 #1b)". This is the direct cause of blocker B-1 in §6.

**Other confirmed omissions** (all `A` or `V`): O-4/O-5/O-6 (the record split — see §5), O-9 (NSQ head-priority term absent from `Block:531`, `VSQ:18`, `VSQ:96`, `VectorLSQ:100`, `Parent:45`), O-10 (`ssid` in the TB stub), O-13 (`has_mask` in Block), O-11 (M2's struck rationale "both terms from `write_addr`" surviving at `Block:39/:243`, `VSQ:47`), O-12 (M3's second trigger invisible to `Parent:78/:133` and the StoreSetCL chain rows).

### 2.3 Citation and register hygiene

- **GEN-1** `A` — **12 sites mis-cite the LRQ handle ruling as "§15 R3"**, which is actually `DTLBPorts = 7` (only `Block:212/:248` cite §15 R3 correctly). The correct authority is `§14`'s "R3 AMENDMENT (review LOD-2)" at ADR:164 — physically under the `### 14` header, and the string "§15 R3" appears **zero** times in the ADR. `Block:638` already contains the correct form, so the set contradicts itself. Mechanism present; pointer wrong.
- **PSQ-1** `V` — `PSQ:343` (§8, `[g-2]`) asserts "`ORBSize = PSQSize/4` satisfies `ORBSize ≥ MaxFlowNum` **at every tier by construction**". False at `MinimalLsqV2Config` (`ORBSize = 4`, `MaxFlowNum = 16`), and struck by §17 and §20's ORBSize reconciliation; `Block:237` carries the corrected size-vs-rationale split. `PSQ:86` compounds it: "ORB sizing is a dispatch→STA-window constant, **independent of `PSQSize`**" sitting beside `ORBSize = PSQSize/4`.
- **F1B-1** `A` — `StoreUnit:133` (§3.2 #1b, a **named** F1-B home) still says "the once-per-cflow discipline"; F1-B ruled once-per-`(cflow, epoch)`. `grep F1-B StoreUnit` = **0**: the named home never received the ruling.
- **SU-2** `A` — `StoreUnit:53/:54` point at "row 3"/"row 2" of a §1.0 table that is now two rows after §15 R4 deleted the priority-1 row; "row 2" now resolves to the **scalar** row while describing vector.
- **RAW-1 — REJECTED as a fabricated quote.** Two reviewers attributed to `RAW:118` the sentence "it remains in `store_addr_writeback`, where the guard and age keys use it". **No such text exists in the file** `V`; `RAW:118` carries the *correct* `store_vsq_id` form, and `RAW:22/:110/:156` all key age/guard on `vsq_id`. See §9.1.
- **VSQ-1** `V` — `VSQ:264` says "§1.3 (frontier-facts row: **four pointers**)" while `:257`, `:266`, `:299` all say five.

---

## 3. Axis B — Consistency

### 3.1 Cross-file

| # | Defect | Evidence | Label |
|---|---|---|---|
| C-1 | **`set_executed`'s `fault` leg has no producer.** VSQ declares `(tid, uop_id, fault)`; Parent W19 and the sole producer fire `(tid, uop_id)`. | `VSQ:40/82/188/285` vs `Parent:76`, `StoreUnit:70` `A` | **major** |
| C-2 | **W6a claims a line PA no producer has at birth.** `Parent:60` "`resolved_addr` = VA + **line PA** + bank_map" vs `LRQ:42/88` "VA + bank_map only … the PA is an s1 product". `LU:71`'s "(parent W6a; LRQ §1.1)" umbrella wrongly attributes a non-birth edge to a birth-only row. | `A` | major |
| C-3 | **`write_addr` loses `tid` at the caller** — `StoreUnit:67/:130` vs `PSQ:40`. This is the same class §20 ruled closed for `write_data` ("the callee is authoritative"), and `write_addr` is the one site left unfixed. | `A` | major |
| C-4 | **The load-side squash is keyed two incompatible ways.** `LRQ:152` "free entries whose `uop.rob_idx` is flushed — **uop-granular**", `LRQ:43 squash_cancel(tid, flushed_rob_idx_set)`, echoed by RAR:71 / RAW:46 — against `VLQ:102` "Clear `allocated` on every entry with position > boundary_pos" and `VLQ:15` "`rob_idx` is **NOT** unique per uop" (D-1=B shares it). A `rob_idx`-keyed cancel necessarily over-kills surviving siblings' cflows. | `S` | **blocker** |
| C-5 | **`vl`/`vstart` per-uop vs per-instruction.** `Block:325` "`vl, vstart` … **decode pre-slices per uop**" vs `VectorLSQ:70/:101` "**identical across siblings by construction … never per-uop values**" — for fields stored in the per-*instruction* record and also carried in the per-uop port shape group. | `V` | major |
| C-6 | **`uopNum_max` used as a per-uop bound** at `Block:176` (`VStdEntries` = 8 per in-flight vector **store uop**) and `Block:175`/`§2.6:235` (`MergeBufferSize ≥ uopNum_max`, per-uop slots) — the identical category error §20 deleted `VecUopEntries` for. §20 named only `VecUopEntries`, so no struck-id grep finds this. | `S` | major |
| C-7 | **`has_mask` vs `has_exec_context`.** Block — the self-declared "single source of every constant" — lists `has_mask` **3×** (`:56`, `:175`, `:388`) and `has_exec_context` **0×**; MergeBuffer deleted the former per §20. An implementer working from Block alone builds two flags for one exec context. | `V` | major |
| C-8 | **`ssid` survives as live text** in the TB's emitted store payload (`TestbenchInjection:80`) and in StoreSetCL §3 (`:90`)/§7 (`:184`) as "the uop `ssid` echo (W4)", against `StoreUnit:53` and ADR:244. (`ssid` legitimately remains as the SSIT index and `check_inst` return member — only the W4-echo clauses are stale.) | `A` | major |
| C-9 | **`VecUopEntries` live in test obligations and normative prose** at `LoadUnit:107/:118` and `TestbenchInjection:18/158` — while `LoadUnit:286` carries the corrected `ls_insts[]` form, so LoadUnit contradicts itself. | `V` | major |
| C-10 | **`tlbi_sync_comp`'s scope**: LoadUnit:62/106/212 mark **in-flight passes** stale and OR them into `has_stale` (`StoreUnit:75` "pipeline passes only"), while `Block:547`/`:292` scope the assertion to **entries** in LRQ/PSQ/ORB. Either the sync assertion is weaker than the mechanism, or the pass term is dead plumbing. | `V` | major |

### 3.2 Intra-file

- **W21 / §3.7 / VectorLSQ on the Q-5′ table.** `Parent:75` "combinational reads keyed `lq_idx` **(and `(rob_idx, uop_idx)` for the vector path**)" and `:195` "the load side's resolution surface **is this table**", against `Parent:81` "**THE CARRIER IS THE PORT, NOT THE TABLE** … no consumer performs a `(rob_idx, uop_idx)` lookup on the table … an implementer who wires a lookup … has breached Block §3.5(a)/§3.6" — in the same file, with W21's own Timing column reading "combinational". `A`
- **§6's narrative restates I1 in pre-ruling form.** `Block:64`'s I1 carries three conjuncts including the 2026-10-07 head-priority term and the `ls_insts[]`-free term; `Block:531` (§6.4a step 1), `Block:523` (§6.4 step 1) and `Parent:113`/`Parent:241` (§6 test) give the older two-term gate. **§6 is the narrative an implementer reads first, and `Parent:241` asserts the superseded gate as the red test.** `A`
- **I5 vs §3.1.** `Block:68`/`:741` "≤ 1 call per interface per cycle, multi-entry payloads, **never repeated calls**" against `Block:286` `translate_req` "≤ `DTLBPorts`/cycle" and `:287` `dcache_load_pa_req` "≤ `DcacheReadPorts`/cycle", both single-entry; and `:277`/`:283` bound rows as "**≥** port width, FIFO'd", which is not an upper bound at all. `S`
- **`§2.2` value-vs-formula:** `LRQSize` parity column **120** but Rule column "`LRQSize = 8·MaxFlowNum`" (= 128) `S`; `MergeBufferSize` "does not scale with VLEN" yet prints 16→8→8 `S`.
- **VSQ's withdrawn headroom argument still deployed** at `VSQ:138` ("2× headroom") against `VSQ:176`/`:319` withdrawing it as the derivation. `A`

### 3.3 The flag/register layer is clean — with one exception

`A` — zero flags presented as OPEN across all 15 registers; every `open/pending/awaiting/deferred` hit is inside a struck, CLOSED/RULED or supersession sentence, or is mechanism prose (`state_pending_lq`, "holds the VLQ entry **open**"). §17's register-integrity actions all landed (`g-21`/`g-22`/`g-V4-adjacent` split, the 6 disagreements reconciled on both sides) **except** the `g-8` tombstone, which has no landing site — `[g-8]` occurs 0 times set-wide, so the id §14 ruled can be re-registered as new.

---

## 4. Axis C — Self-containment: the owner gap outside the 15 files

**[blocker] The DTLBProbeCL E2 addendum was never written.** `V`

`block_spec_cl/DTLBProbeCL_SubBlock_Spec.md` (7,822 bytes, last modified **Oct 3** — before the cflow rework) contains **zero** occurrences of `memory_type` · `memoryType` · `epoch` · `tlb_hint` · `atom_w` · `isCacheable` · `PMA` · `PBMT` · `LSQv2`.

| What the LSQv2 set consumes | What the owner declares |
|---|---|
| `Block:277` — `translate_result(tag, paddr, fault, l1_hit, l1_data, **memory_type, epoch**)` | `DTLBProbeCL:48` — `translate_result(tag, paddr, fault, l1_hit, l1_data)` (5 fields) |
| `StoreUnit:116` — `cmd ∈ {ld, st, atom_w}` | `DTLBProbeCL:17/:64` — `translate_req(tag, vaddr, tid, **is_load: bool**, force_virt)` (no `cmd`) |
| `Block:132` — `ReqTagW = IdxW(max(VLQSize,VSQSize)) + 2`, the ADR-0022 bit-field `[is_sq][is_frag1][idx]` (which **§20 M5's line-index semantics are built on**) | `DTLBProbeCL:17` — "`tag` = LQ index (loads) or **LQSize+SQ index** (stores)" — a different encoding |
| `Block:212`, `Parent:85` — `DTLBPorts = **7**` | `DTLBProbeCL:108` — "Upper bound = `LoadPorts + storeAddrPorts`" = **5** |
| `LoadUnit:39` — the 3-way hit/fault/**miss(`tlb_hint_id`)** encoding, "the encoding is DTLBProbeCL's" | no `tlb_hint` token in the file |

Six LSQv2 specs consume fields and a command class that **no spec declares**, attributed to a document that does not contain them. This is not an oversight in the specs — the ADR repeatedly assigns ownership *outward*: §10 C-10 "owned by the DTLBProbeCL E2 addendum"; §17 `g-P4` "the walk-drain signal's **name** is the DTLBProbeCL E2 addendum's". Plan #2 §6 says "keep + **amend**"; plan #4 §1 X-9 conditions the translate-path pass on it; §5 Gate-3 lists it as **C-10 "Yes"**; the response records "**M13 — blocks Batch MEM**". **The addendum that three plan generations and four ADR sections make a precondition was never authored, and because it sits outside the 15 files, three rounds of in-set review did not see it.**

This is also the root cause of the `C_TM` wake hole (§6 B-5): ADR §14 G-7 ruled that "`C_TM`'s wake keys on the **per-request** TLB response matching the entry's `tlb_hint_id`", assuming a hint field on `translate_result` that the owner spec does not have and the addendum that would add it does not exist.

**Set-internal dangling references** `A/S`: `PSQ §3.1a` cited by M1's own homes list — **the PSQ has no §3.1a** (`StoreUnit:140` already records the cite as dangled); `LRQ §2` `free_count` labelled "internal" while `LoadUnit:89` polls it and the parent publishes only `mb_free_count` — **I12's entire backpressure mechanism has no declared carrier**; `real_fired` read at `LRQ:71` with no field and no writer; five rowless edges (`write_resolved_addr`, `set_early_fired`, `reissue_out`/`lrq_reissue`, `alloc_slot` as an edge, `kill_real_complete`) — though `reissue_out`'s rowlessness is *deliberate and argued* at `LRQ:69`, and `set_early_fired` **is** declared at `LoadUnit:193`, so the seam reviewer's F-5 is a §1.2-table omission plus a false LRQ aside, not an undeclared producer; `Q16`/`Q25` cited as authority in `StoreSetCL:20` and `VectorLSQ:115` but resolving only in **unrelated** plan-sets — the exact disease ADR §5 struck for its own `Q`-numbers, and §5's own enumeration of the missing band (Q17–Q20, Q22–Q24) **omits precisely these two** `V`; `TestbenchInjection:175` "see the new inconsistencies below" with nothing below it.

---

## 5. Self-containment, continued: the §20 record split has no home

**[blocker] O-4 — the IQ requirement is dangling and unowned.** `V`

§20 ruled that the VectorLSQ uop record splits three ways, with per-uop dispatch→issue state (`entry_id`, `mb_index`, `dest_vec_reg`) riding **the IQ entry**, and "the IQ's own depth is the bound". Checked:
- `IQ_Block_Spec.md` — **zero** occurrences of `mb_index` or `dest_vec_reg`; its entry fields are `valid/inst/src_ready/can_issue/issued/executed/can_commit/squashed/inIQ/fu_idx/no_capable_fu/broadcast_wakeup_pending` — **no `entry_id`**.
- **No LSQ→IQ write edge exists** anywhere in the set.
- The claim "the LSQ already addresses it by the `iq_local_id`/`cluster_id` **every execute port carries**" (`VectorLSQ:12/:70`) is **false for the vector ports**: in Block, `iq_local_id`/`cluster_id` appear at the *scalar* rows (`:274/:275`, and `:290/:301/:588`) — **not** on the E4a vector rows.
- `VectorLSQ:70` itself: "recorded as a requirement, **not implemented here** (the IQ is an external block; no IQ spec is edited by this change)".

So three fields have no producer, no address, and no owner, and the sizing argument that replaced `VecUopEntries` cannot be verified. **This is a defect in the ruling, not in its application** — an ADR homes-list correction cannot fix it; it needs an owner outside the 15 files or a different home.

**Compounding, and independently verified:** `VecLSQUop` (`Block:322–347`) carries `uopIdx` but **no `uopNum` and no `isLastUop`** `V`, while `VectorLSQ §3.2 #4` frees the record at "the **last sibling's** `execute_vec_load` accept" and §1.3/§3.3 #3 free the store half on a per-sibling `sta_acked ∧ std_trigger_delivered` conjunction — yet `VectorLSQ:70` states "**there is NO execute-edge write: the record is read-only after the latch**" `V`. Both free edges require per-sibling state the §20 split deleted, tracked by writes the same section forbids. Consequence: the record either never frees (the dispatch wedge G-11 exists to close) or frees on the first sibling. `S`

**And O-5:** the `ls_insts[]` admission gate lives **only** in Block (`:64`, `:238`) — `ls_insts_free` occurs nowhere else in the set — while the normative evaluator `Parent:113` reads "load uop: VLQ-free ∧ MergeBuffer-slot-free" and `VectorLSQ:100` repeats the two-term form. Block:64 also scopes it to vector **loads** while `VectorLSQ:70` latches records for stores too. `A`

---

## 6. Axis D — Logical coherence: the blocker set

All store-side items here have been through adversarial verification (§9.1): two of the reported majors
were **refuted** and four **downgraded**. The two `S`-labelled load-side blockers are single-source and
should be **verified before being edited**, not assumed — prior rounds show a reviewer finding the right
site with the wrong direction is the common failure mode.

**B-1 — a VSQ-only placeholder can never retire; the ROB head wedges at the first FENCE.** `V+A` **blocker — the review's single most important finding**
Converged from three independent reviewers and confirmed by an adversarial verifier that actively searched for a surviving path and found **none** — the failure runs the *opposite* way from how the reviewer framed it: not that a placeholder might slip through, but that it can **never** pass. The mechanism: `PSQ:77` sets `sta_done` **only at the `write_addr` edge**; `PSQ:52/:77/:164/:165` make both retire facts `sta_done` ∧ (…); `PSQ:230` defines `retire_ready` = "the oldest VSQ entry that is live and **not yet (`sta_done` ∧ all cflows PSQ-resident ∧ RAW check complete)**", restated identically at `Block:49` and `Parent:153`. A placeholder takes "no PSQ slot, no credit" and never calls `write_addr` (`StoreUnit:117`) — so `sta_done` is permanently false. Because the retire walk's test is "**the pointer covers this entry**" (`VSQ:46`, `VSQ:123`), the consequence is not one stuck entry but **every store after the first FENCE becoming unretirable**.
**The decisive evidence is an asymmetry inside one file:** `PSQ:228` qualifies `st_addr_ready` as "the oldest VSQ entry **(with store bytes)**…" — the placeholder exemption **is applied there**, and `Block:49` uses the same qualifier for `data_ready` — while `PSQ:230`'s `retire_ready` omits it. `VSQ:16/:132/:108/:127` all assert the intended behaviour ("conjuncts 2 and 3 are **vacuously true** for it; its retire gate is exactly `barrier_processed`") — **the consumer states the right rule and the three files that own the fold do not**, which is why a per-file pass cannot catch this.
**Why every prior check missed it:** it is a one-word omission on the retire gate's own definition, invisible to the flag census (no flag names it), to the W-row matrix (no seam disagrees — the parent publishes exactly what §3.8 says), and to per-file review (the reading file is correct).
**`visibility` is NOT broken** — `PSQ:231` carries ADR §10's barrier clause, and after `barrier_processed` the entry is also vacuously drained, so it passes correctly. Round-3's §20 M3 fix ("128 FENCEs wedge dispatch permanently") is voided specifically on `retire_ready`, the fourth frontier M3's own §10 companion list never re-touched.
*Minimal fix:* add "(with store bytes)" to `retire_ready` at **`PSQ §3.8`, `Block §0` I17, `Parent §3.4`**. Do **not** fix it by letting `set_barrier_processed` set `sta_done` — the PSQ owns that edge, no port exists, and it would falsely record a placeholder as "STA ran" for `st_addr_ready`/`data_ready`.

**B-2 — a mid-allocation cancel strands `psLsElem − k` credits.** `V+A` **blocker — a real leak, not merely an undeclared contract**
The four `free_credits` mutators (`PSQ:85`, `PSQ:124`): `reserve_credits(−nsLsElem)` at admission; release `+(nsLsElem − psLsElem)` **once, at the call that begins the allocation**, with §20 M6(a) explicitly stating "**no counter, no partial-release rule**"; `+1` per popped post-STA entry; the cancel return. Since M6 makes `write_addr` a per-cflow call, a uop's `psLsElem` entries are allocated across `psLsElem` calls. A cancel after `k < psLsElem` calls nets **`−nsLsElem + (nsLsElem − psLsElem_full) + k < 0`**. `PSQ:220`'s STA'd branch is "`+1` per allocated `psLsElem` entry … and returns **nothing extra**", where the allocated count *is* k. Monotone drift ⇒ dispatch wedge; `PSQ:288`'s "zero net drift" assertion cannot pass.
The verifier confirmed the interleaving is **reachable**, not hypothetical: the run is explicitly multi-cycle (`PSQ:132`, `SU:183`), `redirect_clean` executes at intra-pass **step 1, before** `write_addr` (`PSQ:260`), and `PSQ:132`'s own rule ("a slot named in this cycle's `redirect_clean` drops the write silently") plus `SU:194`'s kill filter prove the remaining calls never happen — while `PSQ:132`'s "double-STA = protocol bug" makes the remainder unrecoverable. Indivisibility is declared nowhere, so it cannot be assumed.
*Fix:* latch `psLsElem` at the allocation-beginning call (already known there, `PSQ:130`) and have §3.7/§3.0 mutator 4 return `+1` per freed entry **plus `psLsElem_latched − k`**. Owner: `PSQ §3.7` + §3.0's four-mutator sentence + `PSQ §2`'s `sta_nsLsElem` row.

**B-3 — the `drain` frontier is a fourth `sta_done`-vacuous universal.** `A` **major**
Not flagged by any reviewer; found while adjudicating B-1. §20 M1's homes list names `PSQ §3.4/§3.8` and claims (at `PSQ:224`) that "**all four** of the residency/check/address facts carry the `sta_done` conjunct". `PSQ:228`/`:230`/`:231` do; **`PSQ:229`'s `drain` does not** — "the oldest VSQ entry not fully drained (**link list empty ∧ ORB-empty**)" is vacuously true for a pre-STA entry with zero cflows, and `PSQ:52`'s per-entry `drained` fact is the same form. So `visibility`'s own escape clause (`PSQ:231`: "…unless it is drained") and the AMO `C_ST` gate ("holds its PA read until `drain_frontier ≥ sq_snap`", `SU:147`) both pass an un-translated older store — **reopening the exact stale-load class M1 was ruled to close, through the one conjunct M1 missed.**
The verifier declined blocker severity, and correctly: `Parent:150` defines the frontier advance in **event form** ("whole cflow link list drained **+ freed**"), which is non-vacuous, so the parent already rules the right answer — and event form is the *right* form here, because a store with `nsLsElem − psLsElem > 0` never creates the un-allocated cflows that would keep a per-entry "link list empty" false forever.
*Fix:* state at `PSQ §3.8`/`§1.2` that `drain` is the parent's **event-form** prefix (`uop_drained` settle), not the per-entry "link list empty" predicate, and correct §3.8's "all four" claim to three.

**B-4 — the ORB "no deadlock" chain is asserted, not closed, and one stated mechanism actively inverts its own invariant.** `A` **major (blocker at the scaled tier)**
`PSQ:21`/`:180` claim "oldest cflows PSQ-resident ⇒ retires ⇒ drains ⇒ frees a slot ⇒ promotes next-oldest. Monotone; no deadlock." The verifier **refuted the chain** rather than merely questioning it:
- **Evict-youngest inverts the age invariant.** `PSQ:206` evicts the *youngest* PSQ entry to admit the incoming cflow, which is the youngest in the machine — so the displaced entry is **older** than the slot's new tenant, and after one swap `min(ORB) < max(PSQ)`. The premise "PSQ holds the oldest in-flight cflows", which §0's liveness note cites from `ADR:138`, is **false of the very mechanism that produces it**.
- **"Eligible" is undefined** — the term occurs **once** in the entire set (`PSQ:205`) — and the promotion trigger "…or a swap is taken" is ambiguous. Under the reading where the *new arrival* takes the vacated slot, a permanent stall constructs: PSQ full of younger uops' cflows (normal — VSQ id ≠ execution order, `PSQ:130`), the oldest live VSQ entry V0's cflows parked; V0 cannot retire (residency false) ⇒ the in-order drain cursor pops nothing ⇒ no slot ever frees ⇒ V0 never promotes; swaps only churn.
- **The starter argument is mis-cited and false.** `PSQ:21` credits §3.0 with "credits admit up to `PSQSize` before any park"; §3.0 (`PSQ:120–126`) says nothing of the kind, and credits meter **reservations**, not PSQ occupancy.
- **Undefined at the scaled tier.** With `ORBSize = 4 < MaxFlowNum = 16` (`MinimalLsqV2Config`), a maximal uop has neither PSQ residency nor ORB space — and **no text anywhere covers the case where the ORB is also full**.
Aggravated by the reader-guard being scoped two ways: `PSQ:88` ("covers the **same-cycle** swap race") vs `PSQ:216` ("**any** reader mid-flight", nine sites including the multi-cycle `C_SMF block_ref`) — and since `block_ref` is a **VSQ id**, it is swap-invariant, so the nine-site list contains at least one site the guard cannot need.
*Fix:* make evictions **age-preserving** (evict the PSQ entry closest to the ORB's front, or restrict eviction to entries younger than the incoming cflow), define "eligible" positively with the promotion-arbitration reading stated, delete or re-derive the §3.0 starter claim, and rule the "no PSQ slot ∧ no ORB slot" case.

**B-5 — a Nacked/stale *and* ORB-resident cflow has no defined RAW fire site.** `A` **major**
Site 3's justification asserts such a cflow is "already PSQ-resident, **not ORB-routed**" (`PSQ:165/:212/:241`) — but a Nacked slot still **allocates** (`PSQ:132`) and `write_addr` returns `ps_idx`**`/orb_idx`** (`PSQ:40`), and §3.6/§1.3/`:243` explicitly admit **stale/Nacked ORB entries** ("fired from a PSQ **or ORB** entry"). Meanwhile site 2 (promotion) fires with "the **entry's own translated fields** (it is already translated — that is the point of the ORB post-STA kind)" (`PSQ:212`) and is **not gated**, while `addrValid` stays false for that entry (`PSQ:108`). So the un-gated fire presents an untrustworthy or absent PA — a mis-nuke or a missed violation. §3.9's deferred fire already covers the entry wherever it lives, so the fix is small: gate `PSQ §3.6` site 2 on `addrValid ∧ ¬no_valid_translation`, and correct site 3's justification to "a cflow that is ORB-resident **and** untranslated gets neither (i) nor (ii)".

**B-6 — both `tlb_walk_done` carriers are unformable or unarmable.** `S` **blocker, pending verification**
(i) `C_TM` wakes on "the DTLB response whose `tlb_hint` matches this entry's `tlb_hint_id`" (`LRQ:132`) — but `translate_result` has no hint field (`Block:277`) and `grep tlb_hint DTLBProbeCL` = 0, and `C_TM` has **no other wake disjunct**, so a TLB-missed load cflow can never be woken. Root cause is §4.
(ii) Stale re-arm fires iff `state_tlb_walk_epoch[tid] ≠ stale_epoch`; the level advances only at a **walk-drain event**. If `tlbi_inv` lands when the tid has no outstanding walk and all its translated work is LRQ-resident, the level never moves, the entries never re-arm, `has_stale` never drops and `tlbi_sync_comp` never asserts. `Parent:156` rules the **store** side re-issues "on the **mark alone**" — proving the mark is a sufficient trigger and the load side's epoch dependency is gratuitous.

**B-7 — the load-side squash cannot express the set's own per-uop boundary** — see C-4. `S` **blocker, pending verification**

### 6.1 Mechanism-level majors, after adversarial verification

Two of the nine store-cluster "majors" were **refuted** and three were **downgraded**; the verdicts are recorded with the findings rather than hidden.

- **`sta_done` has no clearer on the normal FREE path.** `A` **major** — `nsLsElem_resv` "cleared at the uop's free/dealloc" (`PSQ:69`) and `sta_nsLsElem` likewise (`:75`), but `sta_done` (`:77`) names **only a setter**; the sole clear is the cancel's (`PSQ:220`) and `PSQ:192` clears "entry ctrl" only; `Block:45` says "set at the `write_addr` edge and **clear until then**". No other edge clears it — the VSQ dealloc has no PSQ-side record clear, and W13's fan-out routes through §3.7. **VSQ is a ring**, so a reused id dispatches pre-STA with `sta_done` already set ⇒ both retire facts read vacuous-TRUE ⇒ **B-1's class re-opens on every reused VSQ id.** *Fix:* add "cleared at the uop's FREE/DEALLOC settle (`PSQ §3.5`/`uop_drained`)" to `PSQ §2`'s `sta_done` row and `Block §0`.
- **No per-cflow translation rule for the vector route — and M5's 1-bit discriminator cannot cover it.** `A` **major (gap; the reviewer's census sub-claim refuted)** — `Block:212` charges the vector store path at `VStoreAddrPorts` = 1 request/cycle spread over `psLsElem` cycles, so **`DTLBPorts = 7` does accommodate a `MaxFlowNum`-cflow uop**; the port census is sound and should not be re-litigated. The real gap is sharper than reported: `StoreUnit §1.0` fixes **one** `translate_req` at s0 and **one** `translate_result` at s1 *per pass*, and `:121` then emits `psLsElem` `write_addr` calls "at s1 (hit)", while `:141` concedes the cflow set "can hit several pages". No section states the number, pacing or epoch structure of vector translates — and §20 M5's discriminator is a **1-bit** line index, which cannot tell apart up to 16 same-`idx` requests even when correctly paced. *(See §6.2 item 3.)*
- **`[ring-distance-sizing]` is stated with two incompatible scopes.** `A` **minor (spec-vs-ADR), but it blocks the one open architect item** — `VSQ:163–166` enumerates four carriers; `VSQ:171–176` and `§8` name only the placeholder + cancel-then-survive classes as unpinned, whereas `ADR:248` names "**(b) the predicted-store carriers (`block_ref`, `ss_dep.sq_idx`)**, which name a store id that neither lemma bounds", and `VSQ §3.3b(i)` omits the RAR registration ADR §20 adds. **An answer to the spec's version does not discharge the authority's.** *Fix:* add class (b) to `VSQ §3.3b`(iii)/§8 and `Block` I19.
- **The cancel-then-survive class has no producing rule for `allocated`.** `A` **minor, with one real residue** — the store reviewer's wedge claim **fails**: `VSQ:116` already states a third exit ("an entry leaves the structure only through 1a **or through a cancel**"), `VSQ §3.3` step 1 clears `allocated` directly, `vsq_free = VSQSize − valid_entries` (`VSQ:57`) is a popcount of `allocated` rather than a pointer delta so capacity still returns, and `drain`'s VSQ input re-bases under the I19 min-rule (`VSQ:146`); a non-prefix-contiguous advance is implementable since both triggers fire in program order. What *is* defective: `VSQ:113`'s STO-5 note requires `allocated` set "**again**" after the cancel, and **nothing re-sets it** — yet that class is the load-bearing unpinned half of `[ring-distance-sizing]`.
- **The link head's two definitions are cosmetic, not architectural.** `A` **minor (downgraded from major)** — "first `write_addr` **arrival**" (`PSQ:130`) vs "the **low line** is the VSQ link head" (`PSQ:132/:186`) is reconciled by `SU:172` ("PSQ's link order preserves the payload order"), and intra-uop inter-line order is **not architecturally observable**: line-crossing implies a misaligned scalar store (RISC-V grants it no cross-line atomicity), the drain is VSQ-ordered so no other uop interleaves, and SC/AMO/CBO are single-cflow (`PSQ:187`). Residual: nothing states that the StoreUnit issues per-cflow calls in flow order when the low line Nacks and the high hits (`SU:141/:174`) — per-requester DTLB response ordering is **assumed, not declared**.
- **NSQ admission: the credit leak is refuted; two wording residuals.** `A` **minor (downgraded from major)** — the parent already rules the hypothesised correct form: credits taken "**at the promotion edge** — the admission edge of the promoted uop" (`Parent:223`, §3.6 rule 2) and "their credits were **never** taken — a parked uop holds no credit" (`Parent:130` row 7b). So `PSQ:39`'s tripwire is not fired by a parked uop, and a parked uop cancelled pre-promotion returns 0 from an unwritten `nsLsElem_resv`, which conserves. Residuals: `PSQ §3.0`/`:39` say only "at the admission edge" with no promotion-edge cross-reference, and `VSQ:18/:96` restate the disjunct without the vector-only qualifier `Parent §3.1 #1`/§3.6 rule 1 carries.
- **REFUTED — the CBO `allValid` "never drains" claim.** `A` **false positive** — the StoreUnit's marker write **is** the producer: `SU:145` states "a non-zero CBO (clean/flush/inval) delivers a marker write (data don't-care) **so the entry reaches `allValid`**", and `dataValid`'s setter is `write_data` (`PSQ:110`). One rule, stated in two files — not a contradiction. Only a real nit survives: `allValid` is used in the PSQ but defined **only** at `Block:692`; `PSQ §3.5`'s eligibility term should cite it.
- **REFUTED — the SEGMENT / sub-byte-EEW encoding claim.** `A` **false positive** — a cflow is bounded by one byte per bank = `VLENB` positions, and a VLEN-uop's total (element, field) positions is `VLEN/EEW` ≤ `VLENB` = 16 at VLEN=128 **including SEGMENT** (`nf` multiplies fields and divides elements: e8/nf8 = 2 segments × 8 fields = 16). 16 positions × 4 b = **8 B** — the sizing holds, and the spec's own VLEN=512 figure (64 × 6 b = 48 B) is internally consistent. RVV has **no sub-byte EEW** (minimum e8), so the `EEW < VLENB·8` premise names nothing.
- **F9-vector** `S` — the MergeBuffer idempotence HARD ERROR (`:85/:117`) is unqualified for non-cacheable cflows, and no cluster file contains `uncached`/`isCacheable`/`device`; a legal MMIO vector replay raises instead of completing.
- **F17-vector** `S` — the load-side R2 trap `vstart` has no producer: VSQ owns `vstart = uop_idx·(VLEN/EEW) + elem` and walks **store** entries, while `create_vec_load(...)` carries no `uop_idx` and the MB slot deliberately omits it.
- **g-7's test obligation is empty** `A` — §19 re-homed the `publish == 0 ⟺ rdy() refuses a scalar store` boundary assertion **onto** `test_status_aggregation.py`; that row (`Parent:245`) enumerates five frontiers, `g-P2`, `g-3`, G-3/G-7, `st_data_ready_vec`, `state_psq_credits` — and **not** the `/2` gate. `TestbenchInjection:137` defers to "the boundary case's host is Parent §6". Both point at each other; neither carries it.
- **§18 `accept_vec_uop` reopened** `S` — `VectorLSQ:60` still offers "either the parent's W1 row should name `accept_vec_uop` … or this file's port should be renamed … the choice is the parent's", though §18 ruled renaming **rejected in both directions**; its own §8 #7 marks the framing CLOSED.
- **Minor cluster** `A` — `SU:266` still says "**one** call, `psLsElem ≤ MaxFlowNum`" (the form §20 M6 struck at `PSQ:134`); `write_data`'s bound is stated three ways (`PSQ:41` bound column "1 call" vs `PSQ:41` payload "≤ `storeDataPorts + VStoreDataPorts`" vs `SU:166` "paced by `VStoreDataPorts`") and **1 call/cycle contradicts per-cflow delivery of a 16-cflow uop**; `slot: (…)` (`PSQ:40/:132`) vs `slot: [(…)]` (`SU:67`, `ADR:226`); `VSQ:138` still deploys the withdrawn "`VSQSize=128` vs `PSQSize=64` ⇒ 2× headroom" derivation that `VSQ:176`/`:319` and `ADR:248` strike; `PSQ:167` announces "**THREE** cases, three behaviours" and then lists four bullets (`167–171`).

### 6.2 Design concerns — defects in ADR 0043's own rulings, not in their application

Not spec-editing gaps. Each needs the architect, because the specs faithfully implement what the ADR said.

1. **§13/§0's ORB liveness "proof" is not a proof, and §5's own eviction rule inverts it.** `ADR:138`'s "credits admit up to `PSQSize` before any park" is unsound — credits meter *reservations*, not PSQ occupancy — §20 voids the stronger premise, and **evict-youngest + insert-newest breaks "the PSQ holds the oldest in-flight cflows"**, the very premise the monotonicity argument rests on. §5 defines neither "eligible" nor promotion arbitration, yet "Monotone; no deadlock" is declared on that basis. *(→ B-4)*
2. **§20 M6's four consequences are jointly non-conserving.** M6(a) (release the whole delta at the first call) + M6(d) (a `psLsElem`-cycle run) + §15 R1's two-branch cancel make the **partially-allocated uop unrepresentable** — R1's taxonomy is missing a case. *(→ B-2)*
3. **§20 M5 is under-scoped.** A **1-bit** line index cannot discriminate a vector uop's up-to-16 same-`idx` translates, and the ADR never rules how many translates a vector uop issues. *(→ §6.1, the vector-translate gap)*
4. **§20 M1 is incomplete.** It added `sta_done` to the two retire facts but left `drained`/`drain` — which `visibility` conjoins — **vacuous for zero-cflow live entries**. *(→ B-3)*
5. **§10/§20 M3's placeholder carve-out reached three of four frontiers**, never `retire_ready`, whose G-3 fold plus M1's conjunct produce the wedge. *(→ B-1)*
6. **§16 `g-PE` contradicts §5.** "the guard = the same-cycle swap race" and "a swap stalls while **any** reader is mid-flight (nine sites)" are both in the authority — and `block_ref` is a VSQ id, hence swap-invariant, so the nine-site list over-counts. *(→ B-4)*
7. **§20's IQ ruling presumes an interface that does not exist** — see §5.

---

## 7. Axis E — Clarity

**The set's clarity is now its second-largest risk, and it is measurable.** Several normative sites are single table cells that stack three-to-six supersessions with no extractable current rule:

| Site | Size | What it stacks |
|---|---|---|
| `Block:177` (`ls_insts[]` cell) | 4,675 chars | three-way lifetime split + a deleted parameter + a struck defence + an open depth + an admission gate |
| `Block:49` (VSQ-id frontiers row) | 4,094 chars | five frontiers × (conjunct + settled escape + barrier clause + M1 caveat + supersession) |
| `Parent:58` (W4) | 3,586 chars | per-cflow `write_addr` + credit release + `mark_store_addr_ready` shrink + g-P2 rename + site-1-vs-W4b reassignment |
| `Parent:81` (W21) | — | "retained, NOT vestigial, and NOT a read surface", with its own Timing column ("combinational") contradicting its conclusion |
| `TestbenchInjection:168` | ~9,000 chars | a single paragraph asserting both "`[g-5]` … nothing to apply" **and** "`[g-5]` … still governing the payload shape" |

Three specific clarity problems with real cost: (1) **the same ruling is restated 4×** with different emphasis (`Block:172/:190/:199/:237` on ORBSize) — and only three of the four are correct, which is how PSQ-1 survived; (2) **§8 mislabels** — `Block:623` places "R2 (**ADR §15**)" inside the "**ADR 0043 §12** R1–R4" table and duplicates it at `:632`; (3) **amendment-by-negation** — `Parent:75` and `Parent:81` each state a rule and its opposite in adjacent sentences of one cell, so the current rule cannot be extracted without reading ADR 0043, which defeats the specs' stated purpose.

**Recommendation:** the specs need a *normalisation* pass distinct from a *correction* pass — one normative statement per mechanism at one home, with ruling history moved out of table cells into the §8 registers or the ADR. History embedded in the payload column is what caused three rounds to keep finding the same class.

---

## 8. Honest open-items register

`A` — the flag layer reports no hidden opens; these five are the real list.

| # | Item | Class | Where |
|---|---|---|---|
| 1 | `[ring-distance-sizing]` — proof for the unpinned classes, or the `sq_snap` generation tag | **architect decision** (and **re-scope first**: §6 M9 / F-4a) | `VSQ:319`, `§3.3b`, Block I19 |
| 2 | `ls_insts[]` depth — bound stated as an open parameterization item; gate exists, value does not | **sizing parameter** | `Block:64/:177/:238`, `VectorLSQ:70` |
| 3 | **The DTLBProbeCL E2 addendum** (E2 `memory_type`, epoch stamp, 3-way result incl. `tlb_hint_id`, 3-valued `cmd`, probe-skip, service width) | **external artifact not authored; blocks Batch MEM (M13)** | `DTLBProbeCL_SubBlock_Spec.md` |
| 4 | **The LSQ→IQ interface requirement** (`entry_id`/`mb_index`/`dest_vec_reg` on the IQ entry; `iq_local_id`/`cluster_id` on the vector ports) | **cross-family requirement, no owner** | `VectorLSQ:12/:70` |
| 5 | `g-testplan` — the 15 `docs/block_testplan/` files | deferred batch (closed as a flag, open as work) | `Block:432/:584` |
| 6 | `g-P4` second half — the walk-drain signal's *name* | external naming debt, follows item 3 | `TestbenchInjection:175` |

**Also recorded as an open defect in the gate list:** `Block:71`'s I8 asserts "pass = **zero dangling test paths in either direction**: no obligation names a non-existent file". **Zero** `pymtl3/o3-block-tests/LSQv2_*` directories exist `V`, so every §6 obligation in all 15 files currently dangles. This is not a coverage gap for Batch-1 (plan #4's F-56/Q7 create-the-dirs item is still open) — the defect is that **an invariant is written as satisfied while its pass condition is unachievable today.**

---

## 9. Process assessment

### 9.1 Reviewer reliability — measured, not assumed

Three verifiers ran against ~45 sub-assertions. Aggregate:

| Reviewer | Substance survived | Line-anchor errors | Notes |
|---|---|---|---|
| seam matrix | **6/8** | 4/~30 | 0 fabricated; two sub-claims refuted (F-3's "no merge rule" is answered by `RAW §3.3`/`P0Slots`; F-5's `set_early_fired` is declared at `LU:193`). Both negative spot-checks held. ≈80% |
| faithfulness (§12–§15) | 7/8 after Batch-2 | 3/25 | **one fabricated quote** (RAW-1) not reproduced in Batch 2; ≈85% on existence, ≈75% on classification |
| store cluster | **12 of 15** | — | **2 refuted outright** (M7 CBO `allValid`, M8 SEGMENT encoding — both wrong on the arithmetic/mechanism); 3 downgraded major→minor (link-head order, NSQ leak, dealloc-trigger wedge); 1 blocker→major (ORB liveness stays, but the "blocker at parity" reading failed). ≈80% on *existence*, ≈67% on *stated mechanism*: it reliably finds the right **site** and often the wrong **direction** (B1 asked "how could a placeholder pass" when the failure is that it can never pass; M5 missed that `parent:223/:130` already rule the fix; M3 treated an architecturally unobservable order as a correctness requirement) |
| census/tombstone | flag axis excellent | — | **one false negative:** classified all 43 `VecUopEntries` hits as tombstones; `LoadUnit:107/:118` are live `V` |

**Two failure modes to correct for in future rounds.** First, **quote fabrication**: a reviewer attributed a sentence to `RAW:118` that does not exist in the file — and a *second, independent* reviewer reproduced the *same* nonexistent sentence with the *same* line cite. Convergence between reviewers is therefore **not** evidence; two agents agreeing on a fabricated quote is exactly what happened, and only exact-phrase grep caught it. Second, **anchor drift**: citing the note rather than the bullet, `:271` for `:266`, `§8` for the `§7` tail. Findings should be treated as high-yield leads requiring re-anchoring, not as settled verdicts.

### 9.2 Attestations: §20's order did not land

§20 rules that in-spec "`grep = 0`/verified" attestations are "**deleted rather than re-certified** — four of seven were false and two were unachievable." **≥22 attestation sentences survive across 10 files** `A`, three materially false:

- `Parent:123` — "`grep psLsElem` in the VSQ = **0**". Measured: **6 occurrences** (`VSQ:18/38/47/146/267/312`) `V`. All are negations, so the *semantic* claim survives and the *measurement* does not.
- **ADR 0043 itself**, `:229` — "the 15 specs are clean (`grep = 0`)" for `UnalignQueue`. Measured: **87 occurrences across 10 files** `V` — all tombstones, so semantically right, literally false, and it is the sentence a future sweep would cite as its own evidence.
- `StoreSetCL:126` — the *corrected* count is also wrong: claims 3 surviving `st_addr_ready_ptr` occurrences; measured 6 `A`.

The self-refuting form (the asserting sentence being the token's only occurrence) is present at `Parent:66` and was already named by §20. **Recommendation: delete the attestation class outright.** A count that is wrong is worse than an admitted guess, and a spelling grep proves only that a string was renamed — which `Block:589` already states correctly.

### 9.3 The corrective discipline §20 ruled needs inverting

§20's closing note prescribes (i) a live-open-flag census and (ii) the W-row seam matrix. Both were run here and both work — they found real defects (the matrix found 6; the census found the register layer clean and located `g-8`). **Neither can find a dependent the ruling never listed.** The fix is to invert the direction: derive the dependent set mechanically from an **identifier-and-consequence census** (the changed field, plus anything that *derives* a width/bound/test obligation from it, plus §6 narratives, §7 counts and the TB), and treat the ADR's `Homes:` as a **floor, never a ceiling**. Concretely, for each ruling: grep the identifier across all 15 files *and* the owner docs outside the set, and require an explicit verdict per hit — not per listed home.

---

## 10. Recommended fix sequence

**Pass 0 — outside the 15 files (unblocks the most):** author the **DTLBProbeCL E2 addendum** (§4) and assign an **owner to the LSQ→IQ requirement** (§5). Both are preconditions, not cleanups; no in-set edit can substitute.

**Pass 1 — the confirmed blockers and their neighbours, all single-definition edits in one file each:**
`B-1` add "(with store bytes)" to `retire_ready` at `PSQ §3.8` + `Block §0` I17 + `Parent §3.4` — *not* by making `set_barrier_processed` set `sta_done` ·
`B-2` latch `psLsElem` at the allocation-beginning call and return `+1`/freed entry **plus `psLsElem_latched − k`** (`PSQ §3.7`/§3.0) ·
`B-3` redefine `drain` as the parent's **event-form** settle, not the per-entry "link list empty" predicate, and correct §3.8's "all four" claim to three ·
`sta_done` clearer at FREE/DEALLOC settle (`PSQ §2` row + `Block §0`) ·
`B-5` gate the promotion fire on `addrValid ∧ ¬no_valid_translation` (`PSQ §3.6`) and fix site 3's justification ·
`O-3` remove the `is_frag1 = 0` hard-wire at `PSQ:61`, `PSQ:237`, `Parent:79` ·
`C-1` widen `set_executed` to the VSQ's 3-arity (callee-authority rule, as §20 applied to `write_data`) ·
`B-6`/`B-7` — the two still-single-source blockers — **verify before editing**: re-arm on the mark for LRQ/PSQ parity, and re-key the load-side squash on a uop-granular boundary.

**Pass 2 — propagate §20 M1/M5/M6 to their *unlisted* dependents, correcting the ADR's homes lists in the same commit** (O-1, O-2, O-7/O-8): `LQSupport`, `RAW`, `VSQ`, `LRQ`. Without the ADR-side correction the next round re-litigates the same three files. Include `B-4`'s ORB fixes here, since they are §5/§13 ruling work, not spec edits: make evictions age-preserving, define "eligible" and the promotion-arbitration reading, and delete or re-derive the §3.0 starter claim.

**Pass 3 — the record split's missing state** (§5 tail): sibling counting or a single-fire ruling for the free edges, `uopNum`/`isLastUop` on `VecLSQUop`, the `ls_insts_free` term at `Parent §3.1 #2` **and** `VectorLSQ §3.1 #2`, and the shape/echo latch named.

**Pass 4 — narrative and register normalisation:** §6.4/§6.4a restated to I1's three conjuncts (`Block:531/:523`, `Parent:113`, `Parent:241`) · TB payload (`:80` drop `ssid`, add `cluster_id`/`iq_local_id`, drop `VecUopEntries`, add the `ls_insts[]`-full injector) · the §6 flows for head-priority · `Block:56/:175/:388` `has_mask`→`has_exec_context` · `PSQ:343`/`:86` ORB sizing · `Block:176/:175/:235` `uopNum_max` per-uop sizing · GEN-1 re-cites · the `g-8` tombstone · §7/§8 duplicate row (`Block:623`).

**Pass 5 — clarity** (§7): one normative statement per mechanism per home; amendment history out of payload cells.

**Pass 6 — re-scope `[ring-distance-sizing]`** before answering it (M9/F-4a), and mark I8 explicitly "pending F-56" rather than satisfied.

---

## 11. Bottom line

**Faithfulness: strong.** The ADR's rulings reached the specs the ADR named, the §8 register recurrence that round 2 fixed has not returned, and no settled mechanism was re-opened across seven review generations. That result is real and should not be discounted by what follows.

**Readiness: not there, and the gap is narrower than it looks but structural.** The confirmed work concentrates at exactly three seams — **§20 M1** (its carve-out, its consumers, and the `drain` conjunct it left vacuous), **§20 M6** (its granularity ripple), and **§20's record split** (whose new home has no owner). **B-1 and B-2 are each a one-word/one-term defect in a single definition in `PSQ §3.8`/`§3.7`, and both deadlock the machine** — B-1 at the first FENCE, the most common barrier in real RISC-V code. The DTLB addendum and the IQ requirement are authorship tasks, not edits.

**The single most valuable lesson for the next round is about detection, not correction.** B-1 was missed by seven review generations because **the file that reads the rule states it correctly and the files that write it do not**: `VSQ` says placeholders pass vacuously, `PSQ`/`Block`/`Parent` say the frontier requires `sta_done`, and no per-file pass can see the pair. The W-row matrix catches it only if run over the *definition*, not the payload — the seam agrees; the semantics do not. **Any gate that reads one file at a time will keep missing this class.**

**The finding to act on beyond any individual defect:** ADR 0043's per-ruling checklist is the set's verification instrument, and it is **not fit for that purpose** — 9 `Homes:` clauses against 24 rulings in §20 alone, every shape-changing one except M4 under-scoped, one dangling cite (`PSQ §3.1a`) and three over-scoped ones (`Block §2.3` named by M5, M6 and `g-7`, none of which it carries). Both prescribed gates are blind to unlisted dependents by construction. **Inverting that instrument — derive dependents mechanically, treat `Homes:` as a floor — is the change that ends this cycle**, and it would have caught every item in §2.2, §4 and §5 before the specs shipped.
