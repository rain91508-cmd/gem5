# VEC+MB family review — LSQv2 spec set (2026-10-06, post-grill)

**Files reviewed:**
`/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md` (235 lines) ·
`/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md` (227 lines)
Cross-read for ownership/wiring/carrier checks (read-only): `LSQv2_Block_Spec.md` (720) ·
`LSQv2_LSQParentCL_SubBlock_Spec.md` (275) · `LSQv2_StoreUnit_SubBlock_Spec.md` (301) ·
`LSQv2_LoadUnit_SubBlock_Spec.md` (305) · `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (328) ·
`LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (196) · `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (252) ·
`LSQv2_LQSupport_SubBlock_Spec.md` (158) · `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (283) ·
`LSQv2_TestbenchInjection_Spec.md` (115).
**Shorthands used below:** `Vec` = VectorLSQ, `MB` = MergeBuffer, `Block` = LSQv2_Block_Spec,
`parent` = LSQv2_LSQParentCL, `PSQ`/`VSQ`/`VLQ`/`LRQ`/`LoadUnit`/`StoreUnit`/`LQSupport`/`TB` = the same-directory specs,
`CONTEXT` = `superpowers/o3_execute/CONTEXT.md`.

**Authority read:** ADR 0043 **in full** (§1–§19, incl. the §14 amendments G-1/G-3/G-10/G-12 + R4/R3/F1-B and §12 R1–R4, §13 R5/R6, §15 R1–R5, §16 g-P5/g-1/g-P6/g-15/g-16/g-PE/g-L15/g-cc-split/g-L11, §17 sizing/g-11/g-13/g-17/g-19b/g-L13/g-V7–g-V10/g-V4/g-V5/g-P4/g-P9/singletones, §18 g-9 + `accept_vec_uop` + g-store-pc-carrier, §19 g-7/g-10) ·
`.qoder/skills/pyo3-debug/IMPORTANT.md` · `reviews/lsqv2-post-grill-2026-10-06/00_BRIEF.md` ·
`Block §0/§2.1/§2.2/§2.3/§2.6/§3.1/§3.5(a)–(c)/§3.6/§4 rows 11–14/§6.1–§6.7/§7/§8` (read in full) ·
`CONTEXT.md` "LSQv2 gather/scatter" section (grepped) · `plans/2026-10-03-plan-set-lsq-v2-refinement.md` §1/§3.1a/§5/§6 (§3 vector material treated as historical, per instruction) ·
claims (verified, never trusted): `fixlog_2026-10-06-grill-V-vectorlsq.md`, `fixlog_2026-10-06-grill-V-mergebuffer.md`,
`fixlog_2026-10-06-grill-final-two.md`, `fixlog_2026-10-06-fixpass-P-parent-support.md`, `fixlog_2026-10-06-textpass-V-vector.md`,
`lsqv2-comprehensive-review-2026-10-06/04_vector.md` (all 13 findings re-checked against live text).

## Verdict

**1. FAITHFULNESS.** The pair is the most faithfully-converted family in the set: every §16/§17 ruling with a
MergeBuffer home (`g-V6`…`g-V10`, the `g-5` tombstone) and every VectorLSQ home (`g-V3`, `g-V4`, `g-V5`, `g-15`,
`g-P9`, plus §14 G-11/G-12, §15 R2/R5, §13 R6) is present with the ruled content, and §18's `accept_vec_uop`
convention is written down. Three ruled items are, however, **half-landed**: §16 `g-L15` (`mb_index`/`lq_idx` on
`execute_vec_load`) is absent from this family's port row and from the parent's W2 row although Block §3.5(a) and
LoadUnit §1.1 carry it; §17 `g-V8`'s `seqnum` pass-through has the receiving leg but no producer leg; and §16
`g-1`/`g-P6`'s ratification of `FlowIssueRate` never reached Vec §0.

**2. SUPERSESSION.** Inside the two files: clean — every retired term (`numLsElem`, `vec_inactive`,
`ByteMaskW`, `reg_offset`, `paddr2`/`memory_type2`, `xhold`/`uq`/`UnalignQueue`, `st_data_ready_vec`,
`set_can_wb_range`, `promoted(`, `reqNum`, `lsqIdxStart/End`, `flow_map`, `flow_cursor`/`flow_done`,
`(nf+1)·(VLEN/EEW)`, "loop-end ∧ all-STA-acked", the bare-`rob_idx` arrival filter, the `(tid, rob_idx)` W5 mark)
is either absent or inside a strike/retirement note, with near-miss spellings also clean. **The supersession
misses are outside the pair**: `parent:19` and `PSQ:249` still assign cflow/flow address production to VectorLSQ
(the exact assignment ADR §1 + §16 `g-15` moved to the StoreUnit STA / LoadUnit coalesce stage), and
`CONTEXT:596–597` still uses `numLsElem` as the reserved count in the very record that §7a renamed.

**3. CONSISTENCY.** One `uop_id` definition, one free condition per side, one beat shape, one `entry_id` filter
key — all verified. Four divergences: the two-file `alloc_slot` payload lists (MB has `seqnum`, Vec does not);
the three-way `execute_vec_load` payload (Block/LoadUnit with the two echoes, Vec/parent without); `std_trigger_delivered`'s
set event stated two ways inside Vec (§1.3 vs §3.3 #3); and MB §3.2 #6 calling its `(rob_idx, entry_id)`
arbitration tuple "the `uop_id` pair" (Block §0 fixes `uop_id := (entry_id, uop_idx)`).

**4. SELF-CONTAINMENT.** An RTL implementer can build both blocks except at four points: the MB's arbitration
loser has no stated slot state (it is simultaneously "done"/freed and "re-fires next cycle"); the beat/fault
arrival bound (`≤ LoadPorts`) has no home in Block §2 and contradicts MB's own I5 row; the `g-V3` ceiling rests
on a decoder clamp and **no spec anywhere states the instruction-space contract (`LMUL×(nf+1) ≤ 8`) or the
behaviour of a legal encoding above it**; and `seqnum`/`mb_index` arrive at MB/LoadUnit from legs Vec does not
declare.

**5. COHERENCE / IMPLEMENTABILITY.** The cflow boundary is coherent (Vec disclaims the compute in six places and
StoreUnit/LoadUnit own their halves), the vacuous-completion path closes the §15 R2 wedge correctly on both
sides, and the R5 scope note (ADR §15) is properly de-conflated. Two "cannot both hold" pairs remain (I5 vs the
`LoadPorts` beat bound; `done`+free vs loser re-fire), and three positive claims do not prove what they assert:
`entry_id` "unique per uop **by construction** / **never aliases**" (the inference ADR §14's R4 AMENDMENT ruled
invalid for recycled VSQ ids, with no ring-distance bound stated for `lq_idx`), the `g-V3` "true ceiling", and
"g-V4's" two-edge notification collapsed into one call.

## Ruling → spec coverage table

| Authority ruling | Home in spec (file:line) | Applied as ruled? | Note |
|---|---|---|---|
| §1 split hierarchy; **Vector-STA / Vector-LDU own coalescing** | Vec:6, 12, 24, 107, 114, 153; MB:12, 147; Block §4 row 13:414; StoreUnit:123/125; LoadUnit §3.1a | **Yes in the pair — NO set-wide** | `parent:19` and `PSQ:249` still name VectorLSQ as the compute territory → VM-1/VM-2 |
| §1 bank geometry (`banks = VLENB`, `bankaddr = log2(64/VLENB)`, line offset `n + VLENB·bankaddr[n]`) | MB:48 (verbatim), 165 | Yes | Vec states no geometry — correct (it computes no cflows) |
| §1 one dcache beat per cflow; bank-conflict split; worst case = flow count | Vec:17, 87, 114; MB:12, 48 | Yes | |
| §1 B-6/Q39 operand set on the execute ports; "VectorLSQ never reads a register" | Vec:23, 47, 48, 124, 125, 155 | Yes | |
| §2 per-uop entry + `nsLsElem` credits at the edge; masked-off flows allocate nothing; born-`vec_inactive` deleted | Vec:16, 83, 102, 142; MB:76 | Yes | |
| §2 B-5 (`dest_vec_reg` on `alloc_slot`; `reg_offset` retired by construction) | Vec:55; MB:21, 56, 65; Block:332 | Yes | VEC-3 (prior) fixed — `dest_vec_reg` now in `VecLSQUop` |
| §2 B-9 / Q-3-amended (`VStoreDataPorts` pacing, `VStdEntries` bound) | Vec:22, 25 | Yes | named Block §2.2 bound present |
| §2 B-10 (record bounded by a Block §2 parameter, admission folded into the W1 echo) | Vec:46, 70, 101 | Yes | |
| §2/§11 entry-driven Nack retry makes loop-end free safe | Vec:116, 152, 182 | Yes | the "loop-end" wording is struck, not live |
| §2a drain order, K = `DcacheWritePorts` | Vec:147 | Yes (cross-ref) | |
| §7 vector unaligned raises + the alignment invariant | MB:24, 171; Vec:87 | Yes | |
| §7a `nsLsElem`/`psLsElem` naming sweep | Vec:18, 73, 83; MB:46, 67 | Yes | `numLsElem` clean in the 15; live in `CONTEXT:596/597` → VM-19 |
| §8 D-1=B (one ROB entry per instruction) → `uop_id` keying | Vec:28, 70, 101, 106, 113, 132; MB:12, 46, 64, 67, 82, 98 | Yes | architectural pair `(rob_idx, uop_idx)` never mislabelled `uop_id` in Vec; MB does mislabel `(rob_idx, entry_id)` → VM-11 |
| §8 R1 **as amended by §13 R5** (PSQ-resident ∧ raw-check-complete) | Vec:138 | **No** | cited pre-amendment, 0 occurrences of `PSQ-resident` in Vec → VM-14 |
| §8 R2 drain-then-trap / R3 post-vstart cancel + the load mirror | Vec:134, 144; MB:115, §3.5 (118–127) | Yes | park-only narrowing at MB:115 is correct (F-32) |
| §8 vstart three-case | Vec:134, 144; MB:115 | Yes | trap-time `vstart` owner correctly left to the VSQ walk (§17 `g-13`) |
| §8 STD routing (uop-granular `vstd[uop]` + per-cflow `write_data`) | Vec:25, 64, 114; Block §3.5(c) | Yes | |
| §9 CSR-gated vector LFST entries (per-uop) | Vec:154 | Yes | CSR identity is §18 `g-9` (StoreSetCL/Block) |
| §11 credit-metered sizing (`MB ≥ 8`, `LRQSize ≥ MaxFlowNum`) | MB:16; Vec:87 | Yes | |
| §11 exec-context call ratified (B-4) + one producer (M17) | Vec:6, 39, 56, 106; MB:20, 47, 96 | Yes | parent W2a:56 is the sole producer; no second fire anywhere |
| §11 Q40 per-uop `create_vec_load` | MB:19, 56, 97; Vec:25, 138, 143 | Yes | |
| §12 R2 (PSQ owns `free_credits`; the release reads it) | Vec:114 | Yes | |
| §13 R6 `SEGMENT ∧ nf = 0` hard raise + Spike rationale | Vec:91, 99, 176, 233 | Yes — verbatim-faithful | |
| §14 G-2 / E5 (`VLENB` beat + key set; D-Cache width `VLEN`) | MB:12, 48, 135, 186, 214 | Yes | one mis-citation survives → VM-15 |
| §14 G-5 (I16 match sites only) | Vec:148 | Yes (cross-ref) | |
| §14 G-11 (load record frees at `execute_vec_load` accept) | Vec:39, 47, 70, 109, 138, 171, 197, 226 | Yes | driver (the `VecUopEntries` wedge) stated |
| §14 G-12 (marks ride the parent's pending table) | Vec:47, 70, 107, 198, 230; parent W18a/W18b:74–75 | Yes | home cited resolves — verified |
| §15 R1 (`credit_return` PSQ-computed; no payload field) | — (no family site) | N/A-by-scope | correctly absent |
| §15 R2 zero-participation completes vacuously | MB:89, 95, 155, 203; Vec:85, 109, 138, 172 | Yes | mechanism home = MB, stake home = Vec, as ruled |
| §15 R4 UnalignQueue deleted | MB:10, 214, 226 | Yes | no UQ text in either file |
| §15 R5 (G-11 scoped to the `uops[]` record only) | Vec:70, 172; MB:22 | Yes | |
| §16 `g-1`/`g-P6` — `FlowIssueRate = 1` ratified | **Vec:22 says "pending a ruling"** | **No** | Block:212, LoadUnit:302, LRQ:252, LQSupport:154/156, parent:272, VSQ:259 all tombstone it → VM-3 |
| §16 `g-15` — the map builder is the StoreUnit STA | Vec:25, 48, 64, 114, 220 | Yes | |
| §16 `g-L15` — `mb_index` + `lq_idx` ride `execute_vec_load` | **absent** (Vec:47; parent:55; 0 `g-L15` occurrences in either family file) | **No** | Block:355/358 and LoadUnit:59 carry it → VM-6 |
| §17 `g-V3` — `VecUopEntries = uopNum_max = 8` | Vec:70, 218, 228 | Present, proof incomplete | "true ceiling" rests on a clamp; no `LMUL×(nf+1) ≤ 8` contract set-wide → VM-5 |
| §17 `g-V4` — `set_store_delivery_done(tid, uop_id)`, Vec is sole consumer | Vec:64, 115, 219, 229; parent W19b:77 | Yes | but the flag's set event is double-stated → VM-8 |
| §17 `g-V5` — operand tuple rides the parent's Q-5′ table | Vec:221, 230 | Yes (tombstoned) | tension with §0:23's execute-port home noted under VM-8's resolution |
| §17 `g-V6` — below-`vstart` re-issue SKIPS the value write | MB:19, 56, 65, 95, §3.5 (118–127), 159, 209, 220 | Yes | distinguished from the writing R2 completion, as the grill fixlog states |
| §17 `g-V7` — min-faulted-element derivation | MB:24, 108, 144, 160, 167 | Yes | |
| §17 `g-V8` — `seqnum` = dispatch pass-through on `alloc_slot` | MB:46, 66, 56; **producer leg absent at Vec:55** | **Partial** | MB §1.1/§8 #6 names the gap itself → VM-7 |
| §17 `g-V9` — only the truncating uop fires `vl_new` | MB:19, 56, 114, 161, 212 | Yes | ordering hazard stated |
| §17 `g-V10` — re-write mismatch is a HARD ERROR | MB:25, 48, 84, 116, 154 | Yes | premise unqualified vs §14 G-6 → VM-13 |
| §17 `g-P9` — `EEW = 64` domain on `UNIT_STRIDE_WHOLE` | Vec:78, 99, 123, 146 + Block:344 | Yes — both halves landed | VEC-1 (prior HIGH) is fixed |
| §17 `g-13` — the VSQ head walk owns R2/R3 + the `vstart` computation | Vec:134; MB:115 | Yes (correctly cross-ref'd, not invented) | |
| §18 `accept_vec_uop` naming pin = CONVENTION, renaming rejected both ways | Vec:60, 232 | **Half** | §8 #7 CLOSED; §1.1 still instructs a rename → VM-12; the cited precedent (LRQ `enqueue` / parent W6b:61) verified TRUE |
| §19 `g-7`, `g-10` | — | N/A | no family site needed |
| Block §2.1 `ElemIdxW` "reserved, no normative consumer" | Vec:128 repeats it | **No** | `Block:32` uses `elemIdxInsideVd` live → VM-18 |

## Findings

| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| `VM-1` | HIGH | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:19` | The parent — the wiring authority — still assigns cflow computation to this family's block: *"the parent never sees flows **or cflows** (cflow computation is VectorLSQ/STA-LDU territory; ADR 0043 §1)"*. ADR §1 + §16 `g-15` + Block §4 row 13 put the compute in the StoreUnit STA / LoadUnit coalesce stage and Vec disclaims it in six places. | ADR §1, §16 `g-15`; Block §4:414 | Re-word to "cflow formation is the **StoreUnit STA / LoadUnit coalesce stage** (Block §4 rows 11–12, §16 `g-15`)"; keep only the uop-record half for VectorLSQ. |
| `VM-2` | MEDIUM | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:249` | Same class, second file: the PSQ's out-of-scope list excludes *"vector flow/cflow address production (**VectorLSQ*)"* — a live mis-assignment of the superseded owner. | ADR §1, §16 `g-15`; Block §4 rows 12/13 | Point the exclusion at LoadUnit/StoreUnit §3.1a; Vec §0:24 is the correct disclaimer. |
| `VM-3` | HIGH | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:22` | Only file in the set that still calls the pacer unruled: "`FlowIssueRate` is retained as a cflow-generation pacing knob **pending a ruling (Block §2.3 gap g-1)**". ADR §16 `g-1`/`g-P6` ratified it and Block:212 says "RATIFIED"; LoadUnit:302, LRQ:252, LQSupport:154/156, parent:272, VSQ:259 all tombstone it. | ADR §16 `g-1`/`g-P6`; Block §2.3:212 | Replace with the ruled form ("`FlowIssueRate = 1` — the generation pacer, RULED by ADR §16"), and delete the "gap g-1" reference. |
| `VM-4` | HIGH | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md:82` (same claim at `:67`) | The stale-arrival filter's soundness is claimed as `entry_id` being "unique per uop **by construction**", and §2 `:67` adds "so it **never aliases**: a re-allocated slot carries a *different* VLQ id". `lq_idx` is a recycled ring index; ADR §14's R4 AMENDMENT ruled this exact free-then-reuse inference invalid for VSQ ids, and Block I19's surviving-reference list covers `sq_snap`/VSQ/LRQ/PSQ/ORB ids but **not** `lq_idx`. | ADR §14 R4 AMENDMENT; Block I19:81; VLQ §1.1/§3.1 | State the sufficient condition instead of "by construction": a wrap/ring-distance bound (a stale beat can only alias after ≥ `VLQSize` load-uop allocations, which the cflow lifetime cannot span), or carry a generation bit on the beat; and add `lq_idx` to Block I19's list. |
| `VM-5` | HIGH | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:70` (and §8 #3 `:228`) | The `g-V3` sizing is presented as proven: "the largest instruction a legal decode can emit is `uopNum_max = 8` uops (Block §2.1's `{1,2,4,8}` one-hot clamp, **which is what makes 8 a true ceiling**)". The clamp bounds the *encoded field*, not the number of uops an instruction needs; **no spec in the 15 states the instruction-space contract (`LMUL×(nf+1) ≤ 8`) or the behaviour when a legal RVV encoding exceeds it** (greps for `LMUL`+`nf`, `vlseg`, `LMUL=8`: no normative contract). If >8 in-flight records are reachable, the §2 table overflows — the same leak class G-11 exists to close. | ADR §17 `g-V3`/`g-4`; Block §2.1:147/148, §2.6:230 | State the contract normatively (Block §2.1/§3.5(a) + Vec §2): either "configurations support `LMUL×(nf+1) ≤ 8` and a larger product is rejected at decode", or re-derive `VecUopEntries`/`VStdEntries`/`MergeBufferSize` from the true maximum; then soften §8 #3's "answered, not waved away". |
| `VM-6` | MEDIUM | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:47`; `.../LSQv2_LSQParentCL_SubBlock_Spec.md:55` | `g-L15` never reached this family. Vec's payload is `(tid, rob_idx, **uop_idx**, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])` and the parent's W2 row is identical, while Block §3.5(a):355 declares the same port **with `mb_index, lq_idx`** and LoadUnit §1.1:59 carries both. `g-L15` has **0 occurrences in either family file**, yet Vec:47's own semantics text refers to "the `mb_index` join". | ADR §16 `g-L15`; Block §3.5(a):355–360 | Add `mb_index, lq_idx` to Vec §1.1's `execute_vec_load` payload and to parent W2, citing `g-L15`; state that both are the dispatch-latched echoes Vec's record already holds. |
| `VM-7` | MEDIUM | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:55` vs `.../LSQv2_MergeBuffer_SubBlock_Spec.md:46` | `g-V8`'s pass-through has no producer leg. MB's `alloc_slot` payload is `(tid, rob_idx, **seqnum**, dest_vec_reg, …)`; the sender's row is `(tid, rob_idx, dest_vec_reg, nsLsElem, …)`, and Vec's own incoming payload (line 46: `VecLSQUop` + `(tid, rob_idx, uopIdx, pc, is_load)`) carries no `seqnum` either — so the value's source is unstated end to end. MB §1.1/§8 #6 flag exactly this; the grill fixlog records it as the V-family's one-liner, and it did not land. | ADR §17 `g-V8`; Block §3.1 (`insert_load` carries `seqnum`) | Add `seqnum` to Vec §1.1's `accept_vec_uop` payload and §1.2's `alloc_slot` list (dispatch pass-through, functionally inert), or state that the parent's W1 route forwards it. |
| `VM-8` | MEDIUM | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:64` vs `:115` | One flag, two set events. §1.3: the single `set_store_delivery_done` call sets both, "**both are set-only flags on the record, set by that one call**" (fired at the VStd delivery completion, `write_data` loop issued). §3.3 #3: the same conjunct is "`std_trigger_delivered` = the VStd latch's `vstd[uop]` **accept**" — an earlier event. The free edge therefore differs by the whole `write_data` loop, which is exactly the `elem_to_cflow` survival §3.3 #3 says the conjunction exists to protect (prior VEC-7, still live). | ADR §17 `g-V4`, §8 (STD routing); Block §2.6:238 | Pick one: define `std_trigger_delivered` as set **by the `set_store_delivery_done` call** (delivery completion) and drop the "vstd accept" gloss, or state that the accept is a separate earlier flag and that the free waits for the call. |
| `VM-9` | MEDIUM | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md:98` vs `:95` | Two rules that cannot both hold for an arbitration loser. §3.2 #3 (the fire pass): "set `done`; free the slot". §3.2 #6: "`≤ VLoadPorts` `create_vec_load` per cycle; **losers re-fire next cycle (they are done** — no loss, no re-assembly)". If a loser is already `done` and its slot is freed, nothing is left to re-fire; if it survives to re-fire, `done`/free must be deferred — and §0:23 says the slot frees "only" at whole-uop completion, which for a loser has not happened (no `create_vec_load` fired). The state of a queued/losing slot is undefined, as is the `done` exactly-once guard. | MB §0:23 (V15-identity), Block §3.5(b); I5 | Split the flags: completion (`bitmap full`) vs fired (`done`). Set `done` and free the slot **only** on the winning fire; a loser keeps the slot and stays `valid ∧ ¬done`, re-entering arbitration next cycle. |
| `VM-10` | MEDIUM | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md:26` vs `:48`/`:49` | The MB's own I5 row — "**I5/I6:** ≤ 1 call per interface per cycle" — cannot both hold with the beat/fault rows' bound "≤ LoadPorts vector cflows" (`LoadPorts = 3`, Block §2.3:199, defined as the **scalar** load accept rate). LoadUnit §0:28 carries the reconciling qualifier ("per interface per cycle **per pipeline instance**"); MB's does not, and no Block §2 parameter bounds the vector beat-arrival rate (`FlowIssueRate` paces generation, not arrival). | Block §2.3:199/212; I5 (Block §0:67); LoadUnit:28 | Either add the "per pipeline instance" qualifier to MB §0 (matching LoadUnit/StoreUnit) and name the arrival bound, or restate the beat bound as 1/cycle per LoadUnit instance and say what an unaccepted beat does. |
| `VM-11` | MEDIUM | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md:98` | Shared-name-contract violation: the arbitration tuple `(rob_idx, entry_id)` is described as "Block §3.5(a) #3: the MB arbitration key **is the `uop_id` pair**". Block §0 fixes `uop_id := (entry_id, uop_idx)`; `(rob_idx, entry_id)` is a third key, and Block:346 actually specifies the MB arbitration as oldest-`rob_idx` "tie-broken by ascending `uopIdx`" — a fourth formulation. Under D-1=B the mislabel is exactly the collision the contract forbids. | Block §0 `uop_id`:41, §3.5(a) #3:346; ADR §8 | Drop the "`uop_id` pair" gloss (the file already refuses the `entry_id → uop_idx` inversion at §7:192) and record the arbitration key as its own named tuple, then ask Block §3.5(a) #3 to adopt it. |
| `VM-12` | MEDIUM | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:60` | §18's ruling is contradicted by live text in the same paragraph that declares it CLOSED: "**either the parent's W1 row should name `accept_vec_uop` for the vector variant, or this file's port should be renamed to the parent's name**; the choice is the parent's … Flagged as §8 #7." ADR §18 rules "**Renaming is rejected in both directions**", and §8 #7 (`:232`) already marks the rename framing superseded — the §1.1 tail is the residue an implementer reads first. | ADR §18 (the `accept_vec_uop` pin); Vec §8 #7:232 | Delete the either/rename sentence and the stale "Flagged as §8 #7" hook; leave the stated convention (local port name vs route name) only. |
| `VM-13` | MEDIUM | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md:84` (also `:25`, `:48`) | The `g-V10` HARD-ERROR invariant's premise is stated unqualified: "a replayed cflow re-translates and re-queries from its LRQ entry's stored resolved address; **nothing is re-read, so the bytes cannot differ**". ADR §14 G-6 splits the two replay kinds — a **nuke** is squash + refetch, a fresh dynamic instance that **re-reads** its operands; `MB` has **0** occurrences of "live-entry", "nuke", "fresh dynamic instance". An implementer can therefore route a nuked re-execution's beat through the value-equality raise (prior VEC-6, still live). | ADR §14 G-6; Block §3.5(a):366, §6.4 step 3 | Scope the premise: "…applies to **live-entry LRQ replays** only; a nuked load re-executes as a fresh instance whose slot is new (the old one died with the squash, §3.3), so it never re-writes this bitmap." |
| `VM-14` | LOW | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:138` | §3.6 cites "**R1's head-early per-uop drain** — Block §6.4a step 5" in its pre-§13-R5 form; the file has 0 occurrences of `PSQ-resident`. A reader takes an R1 the ADR amended, and §3.3 #3's `sta_acked` is a different fact from R1's `cflow-resident` (prior VEC-9, still live). | ADR §13 R5; Block §0 `canWB`:58, §6.4a step 5 | One clause: "(R1 **as amended by §13 R5** — retire needs cflows PSQ-resident ∧ raw-check-complete; not the same fact as §3.3 #3's `sta_acked`)". |
| `VM-15` | LOW | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md:48` | The beat-width citation still reads "riding the extended `StoreToDCacheReq`/`LoadToDCacheReq` shape (**Block §2.1 `ElemDataW`**/§3.4)" — Block §2.1's `ElemDataW` row is the **scalar** 64-bit width and says the cflow beat "is **NOT** this width". §3.4:306 now carries the width rule, so only the `ElemDataW` half is still mis-cited (prior VEC-5(a), partial). | ADR §14 G-2; Block §2.1:153, §3.4:306 | Cite "Block §3.4 / §3.1's `dcache_store_pa_req` E5 row"; keep §2.1 only as the scalar-shape row. |
| `VM-16` | LOW | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md:226` (repeated at `:214`) | The self-check over-claims its own grep: "the only `unalign` occurrences are ADR §7's *vector-unaligned raise* (**§0's invariant paragraph and §6's** `test_elem_alignment_invariant.py` row)". Measured at HEAD the file has 5 hits — `:10`, `:24`, `:171`, `:214`, `:226` — three of which are `UnalignQueue` **deletion** notes, i.e. exactly the token the sentence says does not occur. | ADR §15 R4 (UQ deleted); MB §8 #7 | Re-word to "no **live** reference to the deleted structure; the surviving hits are the ADR §7 alignment raise and the §15 R4 deletion notes". |
| `VM-17` | LOW | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:170` | The test obligation asserts "`sta_acked`/`std_trigger_delivered`/`elem_to_cflow`/**`delivered`** do not collide", but `delivered` is not a field of §2's `uops[]` record shape (`:70`); it is StoreUnit's `vstd[u]` field (StoreUnit §3.5 #3). A block test cannot assert non-collision of a field the DUT does not hold. | Block §3.5(a) #3:346; StoreUnit §3.5 #3 | Either add `delivered` to the record shape (if it is meant to be Vec's) or move the assert to StoreUnit's §6 and cross-ref. |
| `VM-18` | LOW | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md:128` | The claim "Block §2.1 now marks `ElemIdxW` reserved — '**no LSQv2 normative consumer**'" is contradicted by Block itself: §0's Flow row (`Block:32`) still uses the offset live — "Bytes land at byte offset `elemIdxInsideVd` inside the destination (loads) or source (stores)". | Block §0:32 vs §2.1:150 | Re-word Block §0's Flow row to the per-byte key set / `mb_index` (the cflow-era keying Vec describes), then the family claim holds; until then soften §3.4's parenthetical. |
| `VM-19` | LOW | `/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/superpowers/o3_execute/CONTEXT.md:596` (also `:597`) | The vocabulary authority still uses the retired name **as the reserved count**: "a vector store uop reserves its worst-case flow entries (**numLsElem**)" / "the reservation upper bound … it is **numLsElem**". CONTEXT's own §7a record (`:668/669`) renames it to `nsLsElem` and says "_Avoid_: using numLsElem for either new concept". | ADR §7a; CONTEXT:668/669 | Rename in the cflow/PSQ record (and update `:684`'s "three ordering frontiers", now five). The 15 specs are clean; the authority file is not. |

## Supersession grep audit

Retired terms grepped across **all 15** `LSQv2_*.md`; classification of every hit relevant to this family.

| Retired term | Hits in family | Classification | File:line |
|---|---|---|---|
| `numLsElem` as an allocated/reserved count | 0 / 0 | Clean in the 15 as a count; 4 Block hits are all supersession/"XS's repurposed name" notes — **but live in CONTEXT** | Block:11/19/37; `CONTEXT.md:596/597` → VM-19 |
| `flowNum` as a RUNTIME count | 4 (Vec) / 0 (MB) | **Different, still-valid referent** — the static formula `flowNum(vecMode, VLEN, EEW, nf)` (I15) | Vec:18, 75, 99, 166 |
| `vec_inactive` / born-`vec_inactive` | 3 (Vec) / 0 (MB) | Supersession notes only | Vec:16, 102, 182 |
| `reg_offset` | 2 (Vec) / 3 (MB) | All "retired by construction" statements | Vec:55, 182; MB:21, 56, 65 |
| `ByteMaskW` | 0 / 0 | Clean; set-wide only Block §2.1 strike row + LQSupport/RAR/RAW live-use guards | Block:154 |
| `UnalignQueue` / `uq` / `uq_pending` / `xhold` | 0 live / 3 notes (MB) | Supersession notes (ADR §15 R4 deletion) | MB:10, 214, 226 → VM-16 (the grep claim itself) |
| `paddr2` / `memory_type2` | 0 / 0 | Clean | PSQ:106 strike only |
| `st_data_ready_vec` | 0 / 0 | Clean (retired; `data_ready` is the distinct live fifth frontier) | Block:386 |
| `set_can_wb_range` / `mark_range_committed` / `range_echo` / `old_vd_write` / `has_old_vd` | 0 (Vec) / 2 (MB) | Supersession notes | MB:180, §7 table |
| `flow_map` / `vec_flow` / `flow_cursor` / `flow_done` / "flow loop" | Vec:70, 113, 153, 182 | Strike notes in the family — **but a live mis-assignment survives in two other files** | `parent:19`, `PSQ:249` → VM-1/VM-2 |
| `lsqIdxStart` / `lsqIdxEnd` / per-flow `lq_idx` ranges | 1 (Vec) / 0 | Strike note | Vec:182 |
| `reqNum` / `StoreQueueMultiple` | 0 / 0 | Clean (Block §0 struck row) | Block:60 |
| `sq_phys_idx` used for a PSQ/ORB entry | 1 (Vec), struck use | Supersession note (`sq_phys_idx = phys_start + flow_idx` retired with the flow_map) | Vec:113 |
| `promoted(` as a predicate / `rar_reg` / `sc_released` / `non_spec_release` / `is_fence_store` / `tlb_miss` / `possible_load_violation` / `st_data_ready_ptr` | 0 / 0 | Clean | — |
| `elem_idx_inside_vd` / `elemIdxInsideVd` | 1 (Vec) / 5 (MB) | Family uses are all "**never** from …" strikes — **but Block §0's Flow row uses `elemIdxInsideVd` live** while §2.1 declares "no LSQv2 normative consumer" | Vec:128; MB:12, 72, 83, 108, 186; Block:32 → VM-18 |
| "(nf+1)·(VLEN/EEW)" as a per-uop count | 2 (Vec) | Struck rows with replacement | Vec:81, 190 |
| "loop-end ∧ all-STA-acked" | 2 (Vec) + Block:238 | Struck, replacement stated both places | Vec:115, 194 |
| bare-`rob_idx` stale-arrival filter / `(tid, rob_idx)` W5 mark / "`uop_idx` implicitly via `entry_id`" | 0 live (MB) | Struck-table rows; every live site re-keyed | MB:188, 192, 193 |
| "parked uop holds its entry" (visibility case) | 1 (MB) | Live, **correctly narrowed to the park only** | MB:115 |
| Near-miss spellings (`VecUopEntry`, `UopEntry`, `unalign_queue`, `flowNum(` as a call site, `LqIdxW`) | 0 in family | Clean; `LqIdxW` residual is VLQ:188 (other family) | — |
| `W6` cited as a row | 1 (Vec:60, "W6b") | **Different, still-valid referent** — parent:61 defines W6b and LRQ:38 names it as `enqueue`'s caller, so §18's precedent claim is true | Vec:60; parent:61; LRQ:38 |

## Prior-review findings: fixed or not

Prior report = `reviews/lsqv2-comprehensive-review-2026-10-06/04_vector.md` (VEC-1…VEC-13). Claimed-fixers =
`fixlog_2026-10-06-fixpass-P-parent-support.md` (VEC-1/VEC-2/MC-5/R2/R5 rows), `fixlog_2026-10-06-textpass-V-vector.md`,
the two §16/§17 grill fixlogs.

| Prior finding ID | Claimed fixed by | Still live at HEAD? | Evidence |
|---|---|---|---|
| VEC-1 (HIGH, `UNIT_STRIDE_WHOLE` EEW) | P fixpass + §17 `g-P9` | **Fixed** | Vec:78/99/123/146 + Block:344 both carry `EEW = 64`; §2:87 states the invariant |
| VEC-2 (HIGH, two rates on one wire) | P fixpass §1.1 + Block §2.3:209 | **Partial** | The accept half is fixed (shared budget). The **MB beat bound still reads `≤ LoadPorts vector cflows`** (MB:48/49) with no Block §2 home and against MB's own I5 → VM-10 |
| VEC-3 (MED, `dest_vec_reg` no producer) | Block §3.5(a) VEC-3 row | **Fixed** | Block:332–338 lists `dest_vec_reg: int`; Vec:55 emits it; MB:46/66 latches it |
| VEC-4 (MED, fault-variant delivery) | — (no fix claimed) | **Still live (narrowed)** | MB:109/111 still say "Trap — complete with `create_vec_load(fault_info, vl_new=None)`; no data write" with no statement of the consumer or of `data`; MB §1.2:56's payload also drops the `squashed` parameter Block §3.5(b):368 still declares |
| VEC-5 (MED, G-2 mis-citations) | V grill pass (`g-5` tombstone) | **(b) fixed, (a) partial** | §8 #5's wrong "merged byte-key set keyed on `uop_id`" description is gone; the `ElemDataW`/§3.4 cite survives → VM-15 |
| VEC-6 (MED, replay kinds) | — | **Still live** | MB 0 hits for `live-entry`/`nuke`/`fresh dynamic instance` → VM-13 |
| VEC-7 (MED, free-edge vs `elem_to_cflow` survival) | §17 `g-V4` (names the surface) | **Partial** | The surface is named (Vec:64/115 + parent W19b:77) but the flag's set event is double-stated → VM-8 |
| VEC-8 (LOW, mutually-stale L10 hook) | §16/§17 passes | **Still live** (other family) | Block:215 still says "Residual flag: VectorLSQ's §8 #6 still labels this 'ruling pending'", but Vec:231 reads "[L10 — CLOSED … removed as stale]" |
| VEC-9 (LOW, R1 pre-amendment) | — | **Still live** | Vec:138 → VM-14 |
| VEC-10 (LOW, byte-key struct fields) | LoadUnit §3.1a #4 / §1.2 | **Still live in MB** | MB:83/108 use `element_of(key)` and `line + bankaddr → element byte`; no field-level key struct is stated in either file (LoadUnit:80/118 matches the shape but also names no struct) |
| VEC-11 (LOW, G-11 "nothing consults the record") | §14 G-11 / R5 | **Partial** | Vec:109 now names where tracking lives (VLQ entry + MB slot), but still no cite to the slot's `done` exactly-once guard |
| VEC-12 (EDITORIAL, fixlog row count) | `textpass-V-vector.md` M-11 | **Still live (claims record)** | The log claims "7 → **13** data rows"; MB §7's Gate-2 table (`:186–197`) has **12** |
| VEC-13 (EDITORIAL, three-way port description) | §16 `g-L15` | **Worsened → MEDIUM** | Block:355 + LoadUnit:59 gained the two echoes; Vec:47 and parent:55 did not → VM-6 |
| Prior "cross-family TRUE" rows re-verified | — | Confirmed | `field_idx`/`chunk_idx` (Block:320/323), `VecUopEntries = 8` + admission in the W1 echo (Block:171), the `entry_id` beat sender (LoadUnit:80/81), parent W2a as sole `vec_exec_context` producer (parent:56), W19b routing (parent:77), W18a/W18b at parent:74–75, VLQ `mark_committed(tid, marks: [(lq_idx, rob_idx)])` (VLQ:34) |

## Cross-family claims this family makes about another family's spec

| Claim (file:line) | About | True at HEAD? | Evidence |
|---|---|---|---|
| "the compute site is **StoreUnit/LoadUnit §3.1a** (Block §4 row 13)" (Vec:24, 114, 153, 195) | Block §4 rows 11–13 + StoreUnit §3.1a | **TRUE** | Block:412–414; StoreUnit:123 declares §3.1a "the NORMATIVE HOME", :125 names VectorLSQ as forbidden — which makes `parent:19`/`PSQ:249` the only contrary texts (VM-1/VM-2) |
| "the beat's bytes are pre-scattered … the byte-key set is produced by LoadUnit §3.1a #4 / §1.2, and the beat carries `entry_id`" (MB:12, 48, 82, 147) | LoadUnit §1.2/§3.1a | **TRUE** | LoadUnit:80 `(mb_index, rob_idx, entry_id, byte-key set from the reverse bank map, data)`, :81 the fault twin, :118 the scatter step |
| "`alloc_slot`'s `seqnum` is the dispatch pass-through … the parent's W1 route forwards it" (MB:46, §8 #6:225) | parent W1 + Block §3.1 + Vec §1.2 | **FALSE as wired** | parent W1:54 routes `enq_alloc(uop)` with no `seqnum` mention; Vec:46/55 carry none → VM-7 |
| "`execute_vec_load` … the Block §3.5(a) E4a operand set" (Vec:47/48; parent W2:55) | Block §3.5(a):355 | **FALSE (stale tuple)** | Block's signature adds `mb_index, lq_idx` (g-L15); LoadUnit:59 has them → VM-6 |
| "the notification is routed by **LSQParentCL W19b**" (Vec:64, 115, 219, 229) | parent §1.2 | **TRUE** | parent:77 defines W19b `set_store_delivery_done(tid, uop_id)`, StoreUnit sole producer |
| "the marks' home is the parent's pending table, **W18a/W18b at parent:74–75**" (Vec:230) | parent §1.2/§2/§3.7 | **TRUE** | parent:74/75 + §2 `state_pending_lq` + §3.7 exist as cited (line-numbered link resolves) |
| "`mb_free_count` … LSQParentCL §3.1 #2 'load uop: VLQ-free ∧ MergeBuffer-slot-free'" (MB:227) | parent §3.1/§3.4 | **TRUE** | parent:113 and the publication row parent:157 |
| "the LoadUnit's s3 completion row fires `create_vec_load`/`fu_real_complete`/`sb_setReg` for **scalar** cflows only (LoadUnit §3.4 row 6/§3.8)" (MB:56) | LoadUnit §3.4/§3.8 | **TRUE** | LoadUnit:159 row 6 "no other gate — the I18 visibility gate is STRUCK"; LOD-3 carve-out test :256/:288 |
| "a parked uop = the D-Cache row-5 park; a **failing** access completes" (MB:115) | LoadUnit row 5 | **TRUE** | LoadUnit:158 row 5 = park at s3; Block §6.1 step 6 F-32 narrowing |
| "`has_exec_context` is the precondition; the context arrives on the parent's W2a edge before any cflow completes" (MB:47, 96) | parent W2a | **TRUE** | parent:56 fires `vec_exec_context` on the `execute_vec_load` edge |
| "`entry_id` is unique because **the VLQ allocates one entry per uop**" (MB:82, 98) | VLQ §1.1/§3.1 | **TRUE but insufficient** | VLQ:33/76 give one entry per uop **in order from a ring** — which supports the *order equivalence*, not the "never aliases" claim → VM-4 |
| "the `mb_index` is 'the same handle `execute_vec_load` now carries explicitly'" (Vec:56 restates the Block §3.6 home) | Block §3.6:377 | **Contradicted by Vec's own §1.1** | Vec:47's payload does not carry it → VM-6 |
| "§18's precedent: LRQ declares `enqueue` while W6b describes the edge" (Vec:60) | LRQ §1.1 + parent W6b | **TRUE** | LRQ:38 caller "LoadUnit s3 (W6b)"; parent:61 = W6b |

## Items checked and found clean

- **`uop_id` contract**: both files use `(entry_id, uop_idx)` everywhere (`entry_id` = `lq_idx`/`vsq_id`); the
  architectural pair `(rob_idx, uop_idx)` appears only as the *execute-port selector* (M18) and never under the
  `uop_id` name; the one exception is MB:98's gloss (VM-11). No `(rob_idx, …)`-keyed record survives.
- **M17 one-producer rule for `vec_exec_context`**: Vec:6/39/56/106/155, MB:20/47/134/172/190 and parent W2a all
  agree; no second fire site anywhere in the set (grep for the call in all 15).
- **G-11 + §15 R5 de-conflation**: the load record frees at the accept and the LoadUnit's `state_coalesce`
  lifetime is explicitly preserved (Vec:70 scope note; LoadUnit:107/257) — prior conflation is gone.
- **§15 R2 zero-participation**: ruled on both sides, with MB as mechanism home and the `has_exec_context`
  precondition kept; the below-`vstart` re-issue is correctly separated from it by the value-write delta
  (`g-V6`), and the negative test is stated (MB:126/159; Vec:172; TB:102).
- **Beat shape**: the previous contiguous-`elem_idx_inside_vd`-range defect is fully retired; MB's accept tuple is
  character-for-character the LoadUnit's send tuple (incl. `entry_id`), and the reverse-bank-map geometry
  (`banks = VLENB`, `bankaddr = log2(64/VLENB)`, VLEN 128/256/512 → 2/1/0 bits) matches Block §2.1.
- **MB W5 mark**: `(tid, [(lq_idx, rob_idx)])` matches VLQ §1.1's `mark_committed` signature; the old
  "payload omits `lq_idx`" defect is fixed at every live site plus a dedicated test (MB:169).
- **`MB ≥ 8` / VLEN tiers**: `MergeBufferSize` 16 parity / 8 scaled, floor `≥ uopNum_max = 8`, non-scaling tier
  column — MB:16 matches Block §2.2/§2.4/§2.6.
- **§13 R6** (`SEGMENT ∧ nf = 0` hard raise), **`nf ∈ 0..7` = 1..8 fields**, the struck `(nf+1)·(VLEN/EEW)`
  per-uop row, the SEGMENT `field_idx`-per-uop addressing, `nsLsElem ≤ MaxFlowNum`, and the `test_nf_encoding.py`
  both-ways assertion are all faithful to ADR §13/§16.
- **`g-P9`** is genuinely symmetric now (Vec §2/§3.1/§3.4/§4 #5 + Block §3.5(a) #1) — prior VEC-1 closed.
- **§18's cited precedent** (LRQ `enqueue` / parent W6b) verified true, so the convention itself is well-founded;
  only Vec §1.1's stale rename tail is not (VM-12).
- **Hygiene**: both files are CR-free, §0–§8 heading structure intact, all tables pipe-consistent; Vec §8 #1–#10
  and MB §8 #1–#8 counts match their fixlogs.
- **Retired-term near-misses**: `VecUopEntries`/`VStdEntries` have no variant spellings; `flowNum` survives only
  as the static formula; the "flow loop" text survives only inside strike notes.
