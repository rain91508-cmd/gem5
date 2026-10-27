# A6a — VectorLSQ + MergeBuffer (the vector block and the merge buffer)

**Scope reviewed.** ADR 0043 §1, §2 (incl. B-5/B-10/Q-2b), §5, §6a, §11 (B-4/Q40), §13 R6, §14 G-11/G-2-E5, §15 R2/R5, §16 g-V6, §17 g-V7–g-V10/g-L12/g-15/g-P9, §18 (`accept_vec_uop` convention), §20 (the record SPLIT, M3, M4, `elem_to_cflow`, `has_mask`, loser re-arbitration, `seqnum`), plus the round-3 `ls_insts[]` admission-gate finding — against `LSQv2_VectorLSQ_SubBlock_Spec.md` (252 lines) and `LSQv2_MergeBuffer_SubBlock_Spec.md` (234 lines), with the cross-file seams pulled from Block/LoadUnit/StoreUnit/Parent/VLQ/PSQ/Testbench where the ruling's homes sit outside my two files.

**Method.** Read both files end to end (windowed `sed`/Read, lines up to 6.9 KB) and the ADR §1–§20 end to end; then per requirement found its home(s) and grepped the whole 15-file set for the mechanism's key tokens (`VecUopEntries`, `uops[`, `has_mask`, `ls_insts`, `flowNum`, `elem_to_cflow`, `field_idx`, `chunk_idx`, `discharged`, `VecUopEntries`, `gate`/`BLK-09`, `vec_inactive`, `link_head`, `g-L12`, `ring-distance`). Every verdict below is read from the live normative text; struck/tombstone/`~~…~~` spans are not treated as evidence.

---

## 1. Verdict tally

| Verdict | Count |
|---|---|
| APPLIED | 20 |
| PARTIAL | 9 |
| MISSING | 2 |
| CONTRADICTED | 3 |
| OVERCLAIM | 2 |
| N/A | 1 |
| **Total** | **37** |

---

## 2. S1 findings (an implementer builds the wrong hardware)

### R-1 `field_idx` / `chunk_idx` reach neither cflow former — the M4 shape group omits them — CONTRADICTED (ADR §20 M4 under-delivers), S1

- **Requirement (ADR §20 M4; Q-4's "no `mod` arithmetic in the LSQ"):** `execute_vec_load`/`execute_vec_store` each gain `(vecMode, eew, nf, vl, vstart, nsLsElem)`; the SEGMENT address `base + (e×(nf+1) + field_idx) × (EEW/8)` is **consumed by Vector-STA/LDU at cflow formation** (VectorLSQ §3.4's own header), with `field_idx` an **explicit payload field on `VecLSQUop`** (Q-4 — no `mod` arithmetic).
- **Home checked:** `LSQv2_Block_Spec.md:364-365` (both port signatures), `LSQv2_VectorLSQ_SubBlock_Spec.md:47-48` (both payload rows), `LSQv2_VectorLSQ_SubBlock_Spec.md:126` (the formula), `LSQv2_LoadUnit_SubBlock_Spec.md:115` (§3.1a #1's input list), `LSQv2_StoreUnit_SubBlock_Spec.md:121` (§3.1a's input list). `grep -c field_idx LoadUnit = 0, StoreUnit = 0, LSQParent = 0`.
- **What the text says:** "The uop SHAPE this computation needs — `vecMode`, `eew`, `nf`, `vl`, `vstart` — arrives on the SAME port (`execute_vec_load`, §1.1's ADR §20 M4 group)" (`LSQv2_LoadUnit_SubBlock_Spec.md:115`).
- **Consequence:** a SEGMENT uop's flow→address computation has **no carrier**: `field_idx` is per-uop (decode splits the fields across uops, so it cannot come from the per-instruction record either), it is not in the M4 shape, not on either execute port, not in the parent's Q-5′ pending table (`LSQv2_LSQParentCL_SubBlock_Spec.md:74` W18a field list), not in the declared IQ-entry half, and `field_idx`/`chunk_idx` have zero occurrences in LoadUnit/StoreUnit — so an implementer either recomputes it with `mod` (forbidden by Q-4) or silently addresses every field at `field_idx = 0`, corrupting every segment load/store.
- **Suggested fix:** extend the §20 M4 shape group (both port signatures in Block §3.5(a) and VectorLSQ §1.1, plus LoadUnit §1.1/§3.1a #1 and StoreUnit §1.1/§3.1a) with `field_idx` and `chunk_idx`; the ADR's M4 field list is the side that is wrong (the spec faithfully implemented an incomplete ruling).

### R-2 The `ls_insts[]` admission gate exists only in Block — absent from the two blocks that run the admission conjunction and from VectorLSQ's tests — PARTIAL→CONTRADICTED, S1

- **Requirement (ADR §2 B-10, as amended by round-3's fix):** the record table is bounded **with admission folded into the W1 reservation echo**; the restructure "preserved the field set but **not** the gate… The fix **added the admission term** — verify it is present".
- **Home checked:** gate present at `LSQv2_Block_Spec.md:64` (I1 *Check*, `ls_insts_free := remaining = depth − popcount(valid) ≥ 1`), `LSQv2_Block_Spec.md:177` (§2.2 admission-gate clause), `LSQv2_Block_Spec.md:238` (§2.6). **Absent** from `LSQv2_VectorLSQ_SubBlock_Spec.md:100` (§3.1 #2 — the block that latches the record), `LSQv2_LSQParentCL_SubBlock_Spec.md:113` (§3.1 #2 load conjunction), and `LSQv2_VectorLSQ_SubBlock_Spec.md:184` (`test_alloc_contract.py`, which names the `VecUopEntries`-slot deletion but never the table-full case).
- **What the text says:** "**load uop:** VLQ-free ∧ MergeBuffer-slot-free (`mb_free_count` is part of the admission conjunction — Block §3.5(a) #2)." (`LSQv2_LSQParentCL_SubBlock_Spec.md:113`) vs. "**A vector LOAD uop's admission additionally requires its instruction's `ls_insts[]` record**" (`LSQv2_Block_Spec.md:64`).
- **Consequence:** two normative statements of the *same* conjunction disagree; the parent's §3.1 #2 is the site that actually runs `rdy()`, so an implementer building from Parent/VectorLSQ omits the term and over-subscribes the record table — the exact `BLK-09` defect the fix was supposed to close, surviving in its delivery.
- **Suggested fix:** add the `ls_insts_free` conjunct to Parent §3.1 #2's load bullet and to VectorLSQ §3.1 #2, plus a table-full row in VectorLSQ §6.

### R-3 LoadUnit (the accept site) states a per-accept free on the deleted `uops[]` / `VecUopEntries` — contradicting ADR §20 and its own §6 — CONTRADICTED, S1

- **Requirement (ADR §14 G-11 as re-scoped by §20; §15 R5):** the record frees **when the instruction's LAST uop frees**; `uops[]` and `VecUopEntries` are **DELETED** (replaced by `ls_insts[rob_idx]`).
- **Home checked:** `LSQv2_LoadUnit_SubBlock_Spec.md:107` (§2 `state_coalesce` row) and `LSQv2_LoadUnit_SubBlock_Spec.md:118` (§3.1a #4) — both live; versus the same file's own correct §6 rows at `LSQv2_LoadUnit_SubBlock_Spec.md:251`, `:257`, `:286` ("frees when the instruction's **last** load uop reaches this accept").
- **What the text says:** "**this block is the release edge**; the record's own free logic is VectorLSQ §3.2 #4's… Without that release `VecUopEntries` leaks one record per vector load and vector-load dispatch wedges after `VecUopEntries` loads." (`LSQv2_LoadUnit_SubBlock_Spec.md:118`)
- **Consequence:** LoadUnit names itself as the accept/release site and states the free **unconditionally at every `execute_vec_load` accept**, with no "last sibling" qualifier — an implementer wiring the release edge from this paragraph frees the shared per-instruction record at a non-last sibling, dropping the config the remaining siblings need (the very failure VectorLSQ §2's free-condition text exists to prevent), and sizes it against a deleted parameter.
- **Suggested fix:** re-point §2 and §3.1a #4 at `ls_insts[rob_idx]` with the "instruction's LAST uop" qualifier and the open depth; align with the file's own §6 rows.

---

## 3. S2 findings

### R-4 `has_mask` is still live in Block §0/§2.2/§3.6 while §20/MergeBuffer delete it — CONTRADICTED, S2
- **Requirement (ADR §20):** `has_mask` and `has_exec_context` are **one field under two names**; **keep `has_exec_context`**.
- **Homes:** `LSQv2_MergeBuffer_SubBlock_Spec.md:69-70` (correct — mask/`has_exec_context`, `has_mask` DELETED), `:77`, `:158`, `:189`, `:233` (tombstones only). **Stale in Block:** `LSQv2_Block_Spec.md:56` ("mask/`has_mask` via `vec_exec_context`"), `LSQv2_Block_Spec.md:175` ("per-element byte bitmap + mask/`has_mask`"), `LSQv2_Block_Spec.md:388` ("the MergeBuffer slot gains mask/`has_mask`").
- **What the text says:** "the MergeBuffer slot gains mask/`has_mask`" (`LSQv2_Block_Spec.md:388`).
- **Consequence:** Block is the normative core an implementer reads first; three live sites invite re-introducing a second flag the ruling deleted — exactly the "both spellings live as separate fields" failure the brief asks to check for.
- **Fix:** reword the three Block rows to `mask` + `has_exec_context` (the all-ones `vm = 1` encoding already lives in MergeBuffer §0/§1.1/§2).

### R-5 `ls_insts[]` has **no declared reader**, and the two halves of the spec contradict each other about it — CONTRADICTED (internal), S2
- **Field audit:** the record is `{valid, tid, rob_idx, vecMode, sew, eew, nf, fof, sext, vl, vstart, vma, vta}` (`LSQv2_VectorLSQ_SubBlock_Spec.md:70`). **Writers:** latch at first accepted uop (`:101`), free condition, squash (`:160`). **Readers: none declared anywhere.** The load path's shape needs (`vecMode, eew, nf, vl, vstart, nsLsElem`) are on the execute ports (`:47`); `sew/vma/vta/fof/sext` are read by the **MergeBuffer slot** via `alloc_slot` (`LSQv2_MergeBuffer_SubBlock_Spec.md:46`, `:67`); `nsLsElem` is excluded from the record by design (`LSQv2_VectorLSQ_SubBlock_Spec.md:70`).
- **What the text says:** "**The first accepted uop of the instruction writes it; its siblings read it**" (`LSQv2_VectorLSQ_SubBlock_Spec.md:101`) vs. "**the shape reaches the cflow formers off the `ports`… the record is a pure config holder**" (`:109`) and "this block's record is never consulted for it" (`:107`).
- **Consequence:** either the record is read (in which case the reader and its port are undeclared and unbuildable) or it is write-only dead state, in which case §2's/§3.1 #3's free-condition *rationale* — "an edge that frees on the FIRST sibling's completion would drop the config its remaining siblings' cflow computations still read" — is false as wired, and the last-sibling discipline rests on a reason the file elsewhere denies.
- **Fix:** either name the reader (a port/call) or restate the free condition's rationale as pure liveness/area, and delete "its siblings read it".

### R-6 "The instruction's LAST uop" has no discriminator in any payload — MISSING, S2
- **Requirement (ADR §20 / G-11 re-scope):** the free edge is the **last** sibling's accept (load) or its STA-ack ∧ STD-trigger (store).
- **Homes:** `LSQv2_VectorLSQ_SubBlock_Spec.md:39`, `:47`, `:70`, `:109`, `:115`, `:138`, `:146`, `:187`; `LSQv2_Block_Spec.md:247`.
- **What the text says:** "free the instruction record if this is the instruction's last uop to free" (`LSQv2_VectorLSQ_SubBlock_Spec.md:47`) — with `VecLSQUop` (`LSQv2_Block_Spec.md:322-351`) carrying `uopIdx` but **no `uopNum` and no `is_last`**, and `set_store_delivery_done(tid, uop_id)` naming only *which sibling*, not whether it is the last.
- **Consequence:** `uopIdx == uopNum − 1` is the obvious test and **`uopNum` is on no payload, no record and no port** (it is Block §2.1's decode constant only), so an implementer must invent the test — freeing too early drops sibling config (R-5's failure), never freeing wedges dispatch (G-11's stated failure mode).
- **Fix:** put `uopNum` (or `is_last`) on `VecLSQUop` and the two execute ports / the notification payload, and state the test in §2's free-condition sentence.

### R-7 MergeBuffer §3.1 #1 carries a live "FLAGGED FOR THE ARCHITECT" that §8 says does not exist — OVERCLAIM + §8-discipline, S2
- **Requirement (brief §8 discipline; ADR §20's loser/`entry_id` package):** §8 must be empty or list items with an owner; no live open presentation for a *ruled* flag.
- **Homes:** `LSQv2_MergeBuffer_SubBlock_Spec.md:83` vs `:221`.
- **What the text says:** "**FLAGGED FOR THE ARCHITECT — not determined here:** Block I19's surviving-reference enumeration… does not list `lq_idx`… Until one of the two lands, the `entry_id` filter is **conditionally** sound." (`:83`) vs "**No genuine open architect ruling remains in this file.**" (`:221`).
- **Consequence:** the block's stale-arrival filter — the thing that stops a stale beat corrupting a reallocated slot — is declared *conditionally* sound in §3.1 #1, the residual is **not** registered as any §8 item, and §8 simultaneously certifies that no architect ruling is owed; a reader of §8 (or of the §8 preamble's "items 9/10 are the two §20 rulings") concludes the file is closed.
- **Fix:** register the `lq_idx` ring-distance residual as an owned §8 item (mirroring `VSQ §8`'s `[ring-distance-sizing]`), or drop the "conditionally sound" hedge if the architect rules it.

### R-8 The completion arbiter's "total order" is asserted, not derived — OVERCLAIM, S2
- **Requirement (ADR §20 loser ruling):** losers re-arbitrate "oldest `(rob_idx, entry_id)` first"; "the key is a total order over the candidate set".
- **Home:** `LSQv2_MergeBuffer_SubBlock_Spec.md:99` (§3.2 #6), `:96`, `:71`.
- **What the text says:** "**The ordering key is what guarantees progress:** the key is a total order over the candidate set" (`:99`).
- **Assessment (the brief's hunt question):** **termination itself is sound** — the candidate set is finite (≤ `MergeBufferSize` = 16/8), each fire removes the oldest, candidates are created only by *younger* instructions (rob_idx ascends with program order), so rank strictly decreases and no slot starves; `mb_free_count` counting a `complete_pending` slot as occupied (`:96`) keeps admission honest. **But totality/exactness is only asserted**: `rob_idx`'s half-range exactness under ring wrap is never stated (Block §0's predicate row makes half-range exactness conditional, and Block I19's enumeration covers `sq_snap`/VSQ/LRQ/PSQ/ORB — **not** `rob_idx` and not `lq_idx`), and the `entry_id` half inherits the same conditional soundness R-7 flags. Unlike `VSQ §8`, no residual is registered.
- **Fix:** either state the ring-exactness premise for `(rob_idx, entry_id)` in §3.2 #6, or register it as an architect item next to R-7's.

### R-9 `VecUopEntries` still live in Testbench (and a stale `uops[]` in StoreUnit's M4 rationale) — CONTRADICTED, S2 (sibling files)
- **Requirement (ADR §20):** `VecUopEntries` **DELETED**; `uops[]` **replaced**.
- **Homes checked set-wide:** tombstones/corrections only in VectorLSQ (13), Block (13), PSQ (1), MergeBuffer (1); **live** in `LSQv2_TestbenchInjection_Spec.md:18` ("its `test_uop_record_free` counterpart asserts the `VecUopEntries` slot is released there") and `:158` ("the `VecUopEntries` record + VLQ entry + MB slot all free… wedges after `VecUopEntries` such loads"); stale record name at `LSQv2_StoreUnit_SubBlock_Spec.md:54` ("the VectorLSQ `uops[]` record is freed at this very accept").
- **Consequence:** the TB will assert release of a parameter the ADR deleted and a per-accept free (see R-3) that §20 forbids; StoreUnit's M4 rationale names a deleted table.
- **Fix:** TB → `ls_insts[]` + last-sibling + "record slots exhaust at the open depth"; StoreUnit:54 → `ls_insts[]` + "last uop".

### R-10 VectorLSQ §1.1 still presents the `accept_vec_uop` pin as an unresolved rename choice — PARTIAL, S2
- **Requirement (ADR §18):** §1.1 states it as a **convention** and §8 #7 shows it **closed**; renaming rejected in both directions.
- **Homes:** `LSQv2_VectorLSQ_SubBlock_Spec.md:60` (§1.1 — convention stated ✓) and `:249` (§8 #7 — CLOSED ✓).
- **What the text says:** "**This spec does not re-name the port** — either the parent's W1 row should name `accept_vec_uop`… or this file's port should be renamed… the choice is the parent's (a cross-family naming pin). Flagged as §8 #7." (`:60`).
- **Consequence:** the ruling keeps **both** names and closed the pin, yet §1.1's closing sentences still ask for a decision — a live "still open" presentation of a §18-ruled flag in the block's primary interface section (the recurring defect class); §8 #7 itself labels that framing "Superseded… (it asked for a rename)", so the two halves of the same file disagree.
- **Fix:** delete the last three clauses of §1.1's Port-name reconciliation (keep only the convention statement and the "both names are kept" sentence).

---

## 4. S3 findings (clarity / naming / citation / hygiene — one line each)

1. `LSQv2_MergeBuffer_SubBlock_Spec.md:46` — cites "the VectorLSQ record key is `uop_id = (entry_id, uop_idx)`, VectorLSQ §0", which VectorLSQ §0 (`:28`) and Block §0 (`:41`) have both superseded (`uop_id` is *no longer* the VectorLSQ record key) — a dangling citation to a struck claim.
2. `LSQv2_MergeBuffer_SubBlock_Spec.md:46`,`:67` — the slot latches `vecMode` and `nsLsElem` at `alloc_slot` and **no rule in §3 reads either** (the assembly uses `sew/eew/vma/vta/vl/vstart/fof/sext`; participation uses `vstart/vl/mask`) — two dead fields per slot.
3. `LSQv2_MergeBuffer_SubBlock_Spec.md:72`,`:96`,`:99` — `done` is written at every fire and **read nowhere**; the claimed "exactly-once guard for `create_vec_load`" is actually the slot-free that accompanies it (§3.2 #3 frees in the same pass), so the flag is redundant state and the guard attribution is an overclaim.
4. `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:86` — R2's counterfactual says "its `uops[]` record would leak" (stale name; the same file's `:190` correctly says `ls_insts[]`).
5. `LSQv2_VectorLSQ_SubBlock_Spec.md:243-245` (§8) — §2/§3.1 #3/Block §2.2 all call the `ls_insts[]` **depth** an open parameterization item, but §8 lists no such item with an owner and item 3 declares "No open question remains on this item's own subject" — an open item presented as closed, inverting the §8 rule the other way.
6. `LSQv2_VectorLSQ_SubBlock_Spec.md:73`/`:99` vs `LSQv2_Block_Spec.md:353` — `flowNum` is spelled both `flowNum(uop)` and `flowNum(vecMode, VLEN, EEW, nf)` for one function.
7. `LSQv2_StoreUnit_SubBlock_Spec.md:121` — cites "VectorLSQ §3" (no subsection) for the addressing formulas whose actual home is VectorLSQ **§3.4** (an imprecise/dangling section citation).
8. `g-L12` appears in LRQ(5)/RAW/RAR/Parent/Block but **0 times in LoadUnit** — the block that actually performs the reverse-bank-map scatter and would do the re-derivation; if the ruling has a load-side home, it is there (MergeBuffer's 0 citations are correct: it *consumes* the key set, §3.1 #2).

---

## 5. Full requirement checklist

| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
| 1 | §1 / I15: `nsLsElem = flowNum(vecMode, VLEN, EEW, nf)` is static; a full table over every legal mode | APPLIED | VectorLSQ:23 (I15 bullet), :73–:81 (5-row table: UNIT_STRIDE, UNIT_STRIDE_WHOLE+`EEW=64`, STRIDED, INDEXED, SEGMENT), :99 (§3.1 #1 assertion) |
| 2 | §1: the flow count is **computable from the text alone** (self-containment) | APPLIED | VectorLSQ:73–:81 + Block:353 restates the same per-mode rows; `VLENB = VLEN/8` defined at Block:151 |
| 3 | §1: VectorLSQ never reads a register / never uses a dispatch-time reg value for addressing | APPLIED | VectorLSQ:23 (§0 B-6 bullet), :124/:125 (STRIDED/INDEXED "never a dispatch-time value"), :168 (§5 "No register reads here") |
| 4 | §1 / V8: §3.4 addressing formulas are stated per mode and attributed to STA/LDU | APPLIED | VectorLSQ:120–:126 (§3.4 header + 5 rows) |
| 5 | §2 / B-10: record bounded by a Block §2 parameter | APPLIED | Block:177 (§2.2 `ls_insts[]` row, depth open), Block:153/225 (VecUopEntries deleted) |
| 6 | §2 / B-10: **admission folded into the W1 reservation echo** (round-3's `ls_insts_free` term) | **CONTRADICTED** | gate at Block:64/177/238 only; **absent** VectorLSQ:100, Parent:113, VectorLSQ:184 — **R-2** |
| 7 | §2 / B-5: `dest_vec_reg` rides `alloc_slot`; `reg_offset` retired | APPLIED | VectorLSQ:55 (§1.2 row), MergeBuffer:19/21 (§0 + §2) |
| 8 | §13 R6: `SEGMENT ∧ nf = 0` is a HARD-RAISE contract assertion | APPLIED | VectorLSQ:99 (§3.1 #1), :79–:81 (§2 rationale), :192 (`test_nf_encoding.py`), :251 (§8 #8); Block:576/671 |
| 9 | §14 G-11: record frees at `execute_vec_load` accept | PARTIAL | VectorLSQ:39/:47/:109/:146 ✓ (re-scoped to last sibling); **LoadUnit:107/:118 per-accept** — **R-3** |
| 10 | §15 R5: G-11 scoped to the VectorLSQ record **only** (LoadUnit's coalesce record keeps its lifetime) | APPLIED | VectorLSQ:70 (scope note), LoadUnit:107/:118/:286, MergeBuffer:22 (§0 cross-ref), VectorLSQ:188 (test) |
| 11 | §20: `uops[]` → `ls_insts[]`, keyed `rob_idx`, cross-uop config only, **not replicated per-uop** | APPLIED | VectorLSQ:70 (field list = the ADR's ten: 6 encoding + 4 CSR), :28 (§0), :101 (§3.1 #3), :186 (grep-level absence test) |
| 12 | §20: per-uop fields **not** mis-homed into `ls_insts[]` | APPLIED | VectorLSQ:186 (`entry_id, mb_index, dest_vec_reg, nsLsElem, uop_idx, is_load` asserted absent), Block:41 |
| 13 | §20: **`VecUopEntries` DELETED**, no live use / no parameter table sizing it | **PARTIAL** | VectorLSQ:245, Block:153/177/195/225/236/578/645 ✓; **live Testbench:18/:158**, stale `uops[]` StoreUnit:54 — **R-9** |
| 14 | §20: the **IQ-entry interface** requirement is stated by the VectorLSQ | APPLIED | VectorLSQ:6 (header), :12 (intro), :46 (§1.1), :70 (§2), :101 (§3.1 #3); Block:41/177 |
| 15 | §20: store post-issue state needs **no new home** (`executed` on the VSQ entry) | APPLIED | VectorLSQ:48 (§1.1), :70 (§2 (ii)), :113 (§3.3 #1), Block:177 |
| 16 | §20: `elem_to_cflow` leaves the uop record → per-PSQ/ORB-entry data buffer | APPLIED | VectorLSQ:64 (§1.3), :114–:115 (§3.3 #2), :198 (§7 strike); Block:41/357; **no live "reach via the VSQ link head" claim for the map** (VectorLSQ:114/:115 cite `link_head` only for the cflow link list, which §20 also rules) |
| 17 | §20 M3: placeholders scalar-only — the VectorLSQ's half | N/A (state lives elsewhere) | Parent:110 ("Placeholders are scalar-only"); VectorLSQ has no barrier/placeholder path to state (grep = 0); VSQ:17/:85/:104/:197 carry the two-trigger free |
| 18 | §20 M4: `(vecMode, eew, nf, vl, vstart, nsLsElem)` on **both** execute ports | APPLIED | Block:364-365, VectorLSQ:47/:48, LoadUnit:16/:59, StoreUnit:16/:54/:121, Parent:55 |
| 19 | §20 M4: the three "role is discharged at that accept" sites corrected | **PARTIAL** | corrected Block:247 ("carried by the accept, **not** discharged by it"), Block:367, Block:721; **retained** StoreUnit:54 and LoadUnit:107 (with a gloss) — **R-3/R-9** |
| 20 | §20 M4: after G-11's free-at-accept nothing downstream reads the record; the shape comes from the **port** | APPLIED (as the carrier) / **CONTRADICTED** (as the free rationale) | VectorLSQ:47/:107/:146 state port-carrier + "never consulted"; but §2/:70 and :101 claim siblings read it — **R-5** |
| 21 | §18: `accept_vec_uop` closed as a **CONVENTION**, both names kept, §8 #7 closed | **PARTIAL** | VectorLSQ:249 (§8 #7 CLOSED ✓), :60 (convention stated ✓ **but** the last clause re-opens a rename) — **R-10** |
| 22 | §16 g-V6: a below-`vstart` re-issued uop **skips the value write** | APPLIED | MergeBuffer:131–:135 (§3.5 #1–#3), :64 (§1.2 "data write is CONDITIONAL"), :56 (§2 `dest_vec_reg`), :139 (§7 tombstone), :224 (§8 #1) |
| 23 | §11 Q40: per-uop `create_vec_load`; scoreboard ready-bit per-uop-destination | APPLIED | MergeBuffer:15 (§0 E4b), :64 (§1.2), :98 (§3.2 #5), :165/:171 (tests); VectorLSQ:138 (§3.6), :158 (§4 #2) |
| 24 | §2 / Q-2(b): masked-off/skipped flows allocate nothing; born-`vec_inactive` convention **DELETED** | APPLIED | VectorLSQ:16 (§0), :102 (§3.1 #4), :157 (§4 #1); MergeBuffer:77/:85; `vec_inactive` survives only inside supersession/struck spans (VectorLSQ:16/:102/:198; Block:64/673; PSQ:16/116/190/283) |
| 25 | §5: vector PSQ entry's data buffer is VLEN-sized; byte *n* hard-aligned to bank *n* | APPLIED | PSQ:15/:97/:130/:138; Block:24/:33/:34 |
| 26 | §6a: one slot per uop, per-element bitmap; beats write via the reverse bank map; re-issued cflows idempotent; exec-context rides the uop-level execute call | APPLIED | MergeBuffer:12 (intro), :20 (§0 V15-identity), :85 (§3.1 #2), :87 (§3.1 #3), :48 (§1.1 `vec_exec_context` on `execute_vec_load` edge) |
| 27 | §11 B-4: `vec_exec_context(tid, mb_index, vma_mask, old_vd)` with `execute_vec_load`; slot gains mask; completion counts `[vstart, min(vl,vl_eff)) ∩ mask` | APPLIED in MergeBuffer / **PARTIAL** set-wide | MergeBuffer:48/:69/:77 (§1.1/§2/participation) ✓; **Block:56/175/388 say "mask/`has_mask`"** — **R-4** |
| 28 | §15 R2: zero-participation completes vacuously at the `alloc_slot`/`vec_exec_context` edge; **MergeBuffer §3.2 is the named home** | APPLIED | MergeBuffer:90 (§3.2 #1 — full statement incl. `complete_pending`), :96, :153 (`test_zero_participation.py`); VectorLSQ:85/:109/:138 (cross-refs); **VLQ half APPLIED** at VLQ:86/:190 (VLQ:86 uses the stale `uops[]` — S3 #4) |
| 29 | §20: `has_mask` is **not** a second field; keep `has_exec_context`; `vm = 1 ⇒ vma_mask = all-ones` encoding stated | APPLIED in MergeBuffer / **PARTIAL** set-wide | MergeBuffer:12, :20, :48, :69, :77, :189, :233 ✓ (encoding at :48/:69/:77; test :158); **Block:56/175/388** — **R-4** |
| 30 | §20: loser keeps `has_exec_context`+bitmap and re-arbitrates next cycle; **the slot IS the holding state**; R2 is an explicit arbiter input; terminates | APPLIED (mechanism) / **PARTIAL** (totality justification) | MergeBuffer:71 (`complete_pending`), :90 (R2 as arbiter input), :96 (§3.2 #3), :99 (§3.2 #6 + termination argument), :103 (§3.3), :148 (§5), :229 (§8 #10), :161 (`test_completion_arbitration.py`); totality premise asserted — **R-8** |
| 31 | §17 g-V7: fault key set → truncating range via the min-faulted-element rule | APPLIED | MergeBuffer:107 (§3.4 #1 (i)–(iii)), :143 (§5), :163 (test), :225 (§8 #2) |
| 32 | §17 g-V8: `seqnum` is the dispatch pass-through on `alloc_slot` | APPLIED | MergeBuffer:46/:66 (§1.1/§2), :175 (test); **upstream leg landed** at VectorLSQ:55 (§1.2 carries `seqnum`) |
| 33 | §17 g-V9: only the truncating uop fires `vl_new` | APPLIED | MergeBuffer:111 (§3.4 #6a), :64 (§1.2), :164 (test), :226 (§8 #4) |
| 34 | §17 g-V10: a disagreeing re-write is a HARD ERROR | APPLIED | MergeBuffer:87 (§3.1 #3), :20 (§0), :50 (§1.1), :117 (§3.4 #8), :156 (`test_rewrite_mismatch_hard_error.py`), :227 (§8 #5) |
| 35 | §14 G-2/E5: the MergeBuffer's return-path text agrees with the LoadUnit's beat shape | APPLIED | MergeBuffer:49 (`(mb_index, rob_idx, entry_id, byte-key set, data)`) ↔ LoadUnit:118 (`entry_id` + `mb_index` + `rob_idx`, reverse bank map); LoadUnit:72 (the `VLENB` + `bank_map` request side); `idx`/`is_frag1`/`memory_type` are correctly absent (L1 request-tag fields, Block:287) |
| 36 | §17 g-L12 + §20: element→byte-key map re-derived from stored `mb_index`+`bank_map`; `elem_to_cflow` moved per-entry; **MergeBuffer's citations updated** | APPLIED (MB side) / **PARTIAL** set-wide | MergeBuffer:85 consumes the beat's key set (no stored map) ✓; `g-L12` = 0 in MergeBuffer (correct) and **0 in LoadUnit** (the re-deriver) — S3 #8; `elem_to_cflow` per-entry at PSQ:23/:71/:97 and VectorLSQ:114-:115 |
| 37 | §8 discipline: no live open presentation of a ruled flag | **PARTIAL** | VectorLSQ:243–:252 all CLOSED/SUPERSEDED ✓ but omits the open depth (S3 #5) and §1.1:60 re-opens §18 (**R-10**); MergeBuffer:221 vs its own **:83** live architect flag (**R-7**) |

---

## 6. Flags for the architect (spec gaps, open decisions)

1. **§20 M4's field list is incomplete — an ADR-side defect, not a spec-side one.** The ruled shape `(vecMode, eew, nf, vl, vstart, nsLsElem)` omits **`field_idx`** and **`chunk_idx`**, which Q-4 made mandatory per-uop payload fields and which §3.4's SEGMENT formula consumes at cflow formation. Since Q-4 forbids `mod` recomputation and `VecLSQUop`'s dispatch copy cannot reach either cflow former, the ports must carry them. Decision needed: extend the M4 group on both execute ports (recommended) or re-home `field_idx` explicitly.
2. **The `ls_insts[]` depth has no value at either sizing tier.** `MinimalLsqV2Config` and the VLEN=128 parity config both list `VStdEntries`/`MergeBufferSize` and **explicitly exclude** `ls_insts[]` (Block:195, :225). The gate `remaining = depth − popcount(valid) ≥ 1` is therefore unimplementable until a number is ruled. The ADR left this open deliberately ("a far smaller and natural number"); it needs an owner and a value (derived from the ROB's in-flight vector-instruction window), and VectorLSQ §8 should register it as an owned open item rather than declaring no open question remains.
3. **`lq_idx`/`rob_idx` ring-distance residual (MergeBuffer §3.1 #1, :83).** The block's own text says Block I19's surviving-reference enumeration omits `lq_idx`, that the `VLQSize`-vs-span inequality "has no construction guarantee stated anywhere", and that the filter is **conditionally** sound — while §8 (:221) certifies no architect ruling is owed, and §3.2 #6 (:99) builds the arbiter's progress guarantee on the same un-derived totality. The set already has the precedent form for this: `VSQ §8`'s `[ring-distance-sizing]` (architect sizing item, generation-tag fallback available). Needs either (i) `lq_idx` **and** `rob_idx` added to Block I19's enumeration with the span inequality proved, or (ii) the ADR 0042 generation-bit ruling on `entry_id`.
4. **Is `ls_insts[]` read at all?** If the cflow formers genuinely take all their inputs off the execute ports (which §20 M4 asserts, and R-1's gap aside is true), then the record's only observable role is **occupancy** (a dispatch gate + a leak risk), and the free condition's "keep the config for the remaining siblings" rationale is dead text. The architect should say which it is — a live read surface (then it must be declared) or a pure occupancy token (then §2/§3.1 #3's rationale and the "never free early" rule need restating). Right now the file asserts both.
5. **`has_mask` needs a Block-side sweep** (§0 `:56`, §2.2 `:175`, §3.6 `:388`) — the three remaining live sites of a field §20 deleted; the MergeBuffer half is already clean, so this is the set-wide follow-through the ADR §20 delivery-unit rule anticipates.
6. **Routed to sibling owners (dedupe against their reports):** `LoadUnit:107`/`:118` (R-3, S1) · `LoadUnit:251`/`:257`/`:286` (the file's own correct §6 rows, for the fix) · `StoreUnit:54`/`:121` (R-9, S3 #7) · `Parent:113` (R-2's conjunction half) · `Testbench:18`/`:158` (R-9) · `VLQ:86` (S3 #4) · `Block:56`/`:175`/`:388` (R-4) and `Block:64`/`:177`/`:238` (R-2's gate) · PSQ:15/97/130/138 (requirement 25, verified APPLIED).
7. **Unverified seams (stated for honesty, not counted as findings):** I did not re-read `LoadUnit §1.2`'s vector return-beat scatter *row* line-by-line (I verified §3.1a #4 and §1.1 instead, which is the sender's normative statement), and I did not open each of PSQ's four `vec_inactive` occurrences individually to confirm all four are supersession spans rather than live convention text (Block's two are confirmed tombstones; the pattern and count are consistent with tombstones).
