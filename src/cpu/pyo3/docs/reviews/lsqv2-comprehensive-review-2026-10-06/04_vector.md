# Vector (V) family review — LSQv2 spec set (2026-10-06)

**Files reviewed:**
`src/cpu/pyo3/docs/block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md` (208 lines) ·
`src/cpu/pyo3/docs/block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md` (191 lines)

**Authority read:** `superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
(§1–§14) · `superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md` (§1, §3.1a, §3.1b, §5/§6) ·
`superpowers/o3_execute/CONTEXT.md` (LSQv2 gather/scatter section) · `reviews/audit_2026-10-04-gate2-consolidated.md`
(incl. the GAP REGISTER) · `reviews/response_2026-10-05-gate2-cflow-spec-reviews.md` ·
`reviews/response_2026-10-06-lsqv2-closure-reviews.md` · both V-family fixlogs ·
`reviews/lsqv2-closure-2026-10-06/{closure,replayvec,loadexec,storeexec}.md` (prior closure findings on these two
files, to avoid duplicating) · for cross-checking only: Block, LoadUnit, StoreUnit, PSQ, VSQ, VLQ, LRQ, parent,
TestbenchInjection specs (read-only).

## Verdict

**1. FAITHFULNESS.** ADR 0043 is translated into this pair with unusual fidelity: all of §1 (cflow coalescing +
the bank geometry numbers, the B-6 operand set, the "VectorLSQ never reads a register / replay re-translates from
its LRQ entry" rule), §2 (per-uop reservation + masked-off-allocates-nothing + the born-`vec_inactive` and
marker-bundle retirements), §6a (load symmetry, reverse bank map, idempotent re-write), §7 (unaligned raises),
§8 (D-1=B, R1/R2/R3, the vstart three-case, STD routing, STD-before-STA UR), §13 R6 (the hard raise) and §14
G-2/G-11/G-12 has a located home with the ruled content. Two ruled items are *present but thin* (VEC-1's EEW
adjudication; VEC-4's fault-variant delivery), and one is **absent from this pair** (R1's §13 R5 amendment, VEC-9).

**2. SUPERSESSION.** Clean. Every retired term I could build from the authorities (`vec_inactive`,
`born-vec_inactive`, marker-bundle, `paddr2`/`memory_type2`, `st_data_ready_vec`, `set_can_wb_range`,
`numLsElem`-as-count, `reg_offset`, `ByteMaskW`, `flow_map`, `lsqIdxStart/End`, `vec_flow`,
`flow_cursor`/`flow_done`, `elem_idx_inside_vd`, `is_fence_store`, `tlb_miss`, the `LQ==VLQ`/`LRQ==VLQ` ties,
"keep-window", "capped by `vl`-derived participation", "dies with it", the whole-`rob_idx` stale filter, the
W5 `(tid, rob_idx)` mark, `(nf+1)·(VLEN/EEW)`, `LOOP-end ∧ all-STA-acked`) is either absent or a marked
supersession/strike row — **0 live stale uses** (see the grep table). The two M-1/M-7 re-keys (the beat's
stale-arrival filter to `entry_id`, the arbitration key to `(rob_idx, entry_id)`) are the strongest fixes in the pair.

**3. CONSISTENCY.** Intra-file: clean (one `uop_id` definition, one free condition per side, one beat shape).
Cross-file: **two real divergences** (VEC-2 the two receive-rate names for one wire; VEC-3's
`dest_vec_reg` with no producer into VectorLSQ) and one **mutually-stale flag hook** (VEC-8).

**4. SELF-CONTAINMENT.** An RTL implementer can build *VectorLSQ* from this pair + Block: every port has a
declared caller/consumer, every field has a producer, the record key, the free conditions and the raise list are
executable. *MergeBuffer* is buildable except for the fault-variant delivery (VEC-4) and the byte-key struct's
internal fields (already-flagged STX-16). The residual ADR-silent items (`g-V3` sizing, `g-V4` the store-side
free-notification surface, `g-V6`…`g-V10`, `g-L15`, the `accept_vec_uop` name pin) are honestly flagged — **but
all 16 of them live only in MergeBuffer §8 or VectorLSQ §8 and none blocks scalar Batch-1**; the one that blocks
a *ruled* mechanism is VEC-1.

**5. COHERENCE / IMPLEMENTABILITY.** The cflow coalesce/scatter is coherent and *is* wireable as written: this
pair correctly owns **no** coalescing logic (M2 boundary honoured in six places), so no same-cycle
constraint-ordering hazard is created here — the ADR §4 "bank map expands combinationally" question lands in
LoadUnit/StoreUnit, and the one place this pair does thread a combinational chain (`alloc_slot` → `(ok, mb_index)`
→ the record latch → the same-cycle reservation echo) is stated as a Layer-1-buffered callee plus a combinational
return, i.e. a legal same-cycle callee→caller path, not a rule violation. Two implementability holes remain: the
whole-chunk slice flow's alignment/line-straddle (VEC-1) and the fault path's delivery (VEC-4).

## Ruling → spec coverage table

| Authority ruling | Home in spec (file:line) | Applied as ruled? | Note |
|---|---|---|---|
| §1 split hierarchy instruction→uop→flow→cflow | Vec §0 (16, 17, 21, 24), §2 (73–83), §3.4 (114–124); MB §0 (19, 22) | Yes | cflow compute correctly *disclaimed* here (M2: Vec:24, 149; Block §4 row 13) |
| §1 bank geometry (`banks = VLENB`, byte *n* ↔ bank *n*, `bankaddr = log2(64/VLENB)`, `line offset = n + VLENB·bankaddr[n]`) | **Vec: 0 hits for `bank`/`VLENB`-geometry outside 19/78/119 (widths only); MB: 47** | **Partial** | MB §1.1:47 restates it; VectorLSQ states no geometry — correct (it computes no cflows) but its §2/§3.4 whole-chunk rows depend on it (VEC-1) |
| §1 "one dcache beat per cflow", bank-conflict split, worst case = the flow count | Vec §0:17, §3.3 #2:110, §4 #6:143; MB §1.1:47 | Yes | Vec §0:17 also carries "the dispatch reservation stays a true upper bound" — the invariant VEC-1 falsifies |
| §1 B-6/Q39 operand set on the execute ports | Vec §0:23, §1.1:47/48, §3.4:120/121, §5:151 | Yes | `stride` signed, `idx_operand` one slice, "never a dispatch-time value" in three places |
| §1 "VectorLSQ never reads a register"; replay re-translates from the LRQ entry | Vec §5:151, §3.2 #3:104; MB §3.1 #3:82 | Yes | MB's cross-ref omits the two-kind qualifier the ADR gained at §14 G-6 (VEC-6) |
| §2 per-uop VSQ/VLQ entry + `nsLsElem` credit reservation + STA-time release | Vec §0:16, §3.1 #2/#3/#4 (96–98), §2:73 | Yes | release `free += nsLsElem − psLsElem` from the PSQ's `free_credits` (Vec:110) — R2-correct |
| §2 masked-off flows allocate nothing (Q-2(b)/born-`vec_inactive` retired) | Vec §0:16, §2:83, §3.1 #4:98, §4 #1:138, §7:177; MB §2:74, §3.1 #2:81, §7:180 | Yes | MB:74 adds "born not-pending and allocate **nothing** — no cflow, no LRQ entry" — direction correct |
| §6a load side: one translation + one beat per cflow, reverse bank map, idempotent re-write | Vec §3.2 #2:103, §3.4:124; MB §0:24, §3.1 #2/#3 (81, 82), §3.2 #6 | Yes | MB §3.1 #3 states the idempotence *and* its premise (nothing re-read) |
| §6a "MergeBuffer unchanged in shape" | MB §0:24, §3.1 #2, intro:12 | Yes | the per-element bitmap survives the H13 key change as ruled |
| §7 vector unaligned raises | **Vec: 0 hits** (no `raise`/`alignment` occurrence outside I15/B-16/R6); MB §0:23 (invariant), §6:157 | Partial → **VEC-1** | the raise's *home* is correctly LoadUnit §3.1 #5 / StoreUnit §3.1 #2c; the *consequence* for the whole-chunk flow is unadjudicated set-wide |
| §7 F-61 / F-62 struck | Vec §5 (no fragment path); LoadUnit §3.1 #5, §3.7; StoreUnit §3.1 #2c; Block §3.4:276 | Yes | VectorLSQ is silent on F-61, not wrong; the strike lives where the split did |
| §8 D-1=B (one ROB entry per instruction) | Vec §0:28, §2:70, §3.1 #3:97, §3.5 #1:128 | Yes | the false `uops[rob_idx]` claim is struck *with its collision consequence* |
| §8 R1 head-early per-uop drain | Vec §3.6:134 ("R1's head-early per-uop drain — Block §6.4a step 5") | **Partial — VEC-9** | cited **without §13 R5's amendment** (PSQ-resident ∧ RAW-check-complete) |
| §8 R2 drain-then-trap / R3 post-vstart cancel / vstart three-case | Vec §3.5 #3:130, §4 #3:140; MB §3.4 #7:112, §3.5:117 | Yes | trap-time `vstart` deferred to Block §6.4a step 5 (g-13 still open — correctly not invented) |
| §8 STD uop-granular + per-cflow `write_data` loop + element→cflow map | Vec §0:25, §3.3 #2:110, §1.3:64; Block §3.5(c) | Yes | map home (record vs VSQ link head) is dual-stated → prior RVV-07 (M), unchanged |
| §8 STD-before-STA ORB temp-store | **Vec: MRU §0:25 only; MB: 0** | Yes (cross-ref) | correctly owned by StoreUnit §3.5 #2 / PSQ §3.2:122 and Block §6.4a step 3:472 |
| §11 `vec_exec_context` ratified; one producer | Vec §0:10, §1.0:39, §1.2:56, §3.2 #1:102, §5:151, §7; MB §0:20, §1.1:46, §3.2 #4:94, §7:175 | Yes | parent W2a:54 is the sole producer in all four voices (M17 closed) |
| §11 "as at Gate 2, VectorLSQ's `accept_vec_uop` bound has no `+1`" | Vec §1.1:46, §7:191, §8 #6:205; Block §2.3:182/188 | Yes on the V side | **VEC-2** (the store half of the bound) + **VEC-8** (Block §2.3:188's hook is stale) |
| §11 entry-driven Nack retry (no IQ re-issue; frees the record) | Vec §3.3 #4:112, §5:148, §7 | Yes | Nacked cflows never re-enter this block |
| §12 R2 PSQ owns `free_credits` | Vec §3.3 #2:110 | Yes | "from the PSQ's `free_credits` — the single counter" |
| §13 R5 visibility hold | MB §3.4 #7:112 (park-only narrowing), Vec §0:10 | Yes | the visibility *gate* is correctly not in this pair |
| §13 R6 `SEGMENT ∧ nf = 0` hard raise + Spike rationale | Vec §2:85–89, §3.1 #1:95, §6:171, §7:196, §8 #8:207 | **Yes — exemplary** | the rationale (field `0` ⇒ 1 field) is recorded verbatim, not paraphrased away |
| §14 G-2 (5th frozen port; `VLENB` beat; D-Cache width `VLEN`) | Vec §1.0:39, §1.1:47 (beat mention); MB §0:12/23, §0:23, §1.1:47, §4:125, §7:171, §8 #5:190 | Yes | see VEC-5 for the width/geometry-precision defects |
| §14 G-11 (load record frees at `execute_vec_load` accept) | Vec §1.0:39, §1.1:47, §2:70, §3.2 #4:105, §3.6:134, §6:167, §7:192, §8 #1:200 | Yes | the driver (the `VecUopEntries` wedge) is stated; load and store frees are **not** confused |
| §14 G-12 (ordering marks on the parent's pending table) | Vec §1.1:47, §2:70, §3.2 #2:103, §7:193; Block §3.6:337; LoadUnit §1.1:58 | Yes | the record is "shape-only" in four places |
| §14 G-1/G-3/G-6/G-7 (the other 2026-10-06 rulings) | **Vec: 0 hits; MB: 0 hits** | N/A-by-scope | G-1/G-3 are the PSQ/VSQ/parent's; **G-6**'s two-kind replay distinction reaches MB (VEC-6) |
| Block §2/§3.5(a)/§4 row 13/§2.6 (the vocabulary + bounds this pair cites) | Vec §1.1:46/#3:97, §3.4:122, §6; MB §1.1:45, §6 | Yes | verified against Block:143/164/290/293/307/318–321/366/471 |

## Findings

| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| VEC-1 | HIGH | `LSQv2_VectorLSQ_SubBlock_Spec.md:78` (the §2 row) and `:119` (§3.4 row); also `:95`, `:142`, `:159` | `UNIT_STRIDE_WHOLE`'s slice flow is defined as **8 B regardless of the uop's `eew`**, with no EEW restriction and no natural-alignment term: `\| `UNIT_STRIDE_WHOLE` \| `VLENB / 8` \| … **`VLENB/8` flows of 8 B each at `base + 8·slice`** …` (also §3.4:119). ADR §7's raise is keyed to *its EEW*, so a `vl1re8.v`-class uop (legal; `vecMode`'s enum at Block §3.5(a):295 does not restrict the mode to EEW=64) is fully EEW-aligned ⇒ **no raise fires**, yet an 8 B flow at an EEW-aligned `base` (e.g. `0x103C`) straddles the 64 B line ⇒ LoadUnit's line-membership coalescing yields **2 cflows from 1 flow**, falsifying ADR §1's *ruled* upper bound that this file restates at §0:17 ("the dispatch reservation stays a **true upper bound**") and on which Block §2.6's `PSQCredits ≥ MaxFlowNum` / `LRQSize ≥ MaxFlowNum` and `psLsElem ≤ nsLsElem` rest. The `VLENB/8 ≠ VLEN/EEW` split is **exactly** the counterexample B-16 names — B-16 guards only the *mode-selection* route, not this one. | ADR §1 (line 19), §7 (line 63); plan-set §3.1a **B-16**; Block §2.6:200/201 | Pick one and state it in §2's row, §3.4's row, §4 #5, §3.1 #1's assertion list **and** MB §5:134/§6:153: (a) restrict the mode to EEW=64 (decode emits `UNIT_STRIDE` with `eew=8` for `vl*re8.v`); or (b) `VLENB/(eew/8)` flows of `eew/8` B (a flow then always naturally aligned, never straddling). Add the invariant "every modelled flow is naturally aligned to its own byte extent ⇒ no flow straddles a 64 B line — this is what makes `cflow_count ≤ issued flows`" to §2's preamble. |
| VEC-2 | HIGH | `LSQv2_VectorLSQ_SubBlock_Spec.md:46` vs `LSQv2_MergeBuffer_SubBlock_Spec.md:48` / `LSQv2_LoadUnit_SubBlock_Spec.md:79` | One wire, two declared rates: `accept_vec_uop` is bounded `≤ `VLoadPorts` / cycle` although its payload carries `is_load` and §3.1 #2 admits loads and stores on it, while the beat that must ride the *same* admission chain is bounded `≤ LoadPorts vector cflows` (MB:48) — i.e. the scalar `LoadPorts = 3` (Block §2.3:172), a different parameter by name. Block §2.3:182 defines `VLoadPorts` as "vector **load** uops accepted/cycle", so a vector store uop's dispatch rate has **no parameter** (`VStoreAddrPorts` is the issue/STA rate; `StoreInsertPorts` is the scalar insert rate), and Block §2.3:188 pre-supposes the L10 note's resolution. | ADR §2 (line 25); plan-set §3.1b Gate-1; Block §2.3:172/178/182/188 | State the shared vector-dispatch budget explicitly (`≤ VLoadPorts + <store term>` **[a new Block §2.3 row — flagged, not invented]**), or fix the beat/fault bound to `VLoadPorts` (one uop's cflows arrive from one instance). Route Block §2.3:188's stale "VectorLSQ §8 #6 still labels this 'ruling pending'" hook (see VEC-8). |
| VEC-3 | MED | `LSQv2_MergeBuffer_SubBlock_Spec.md:22`, `:45`, `:47`, `:96` vs `LSQv2_Block_Spec.md:321` | `alloc_slot`'s payload carries `dest_vec_reg` and MB states it "**rides the `alloc_slot` payload**" (MB:21/45/64) — but nothing feeds it *into* VectorLSQ: Block §3.5(a)'s `VecLSQUop` listing (Block:283–299) has no `dest_vec_reg` (it has the scalar-path `dest_phys_reg` on the frozen `insert_*` ports only, and `sb_setReg`), and VectorLSQ §1.1:46 declares "the full `VecLSQUop` (Block §3.5(a)) + `(tid, rob_idx, uopIdx, pc, is_load)`" — so the value has no producer on this path, while VectorLSQ §1.2:55 emits it as its own output. | ADR §2 line 29 (B-5); Block §3.5(a) payload listing | Add `dest_vec_reg` to the `VecLSQUop` (Block §3.5(a)) or to the `accept_vec_uop` payload (VectorLSQ §1.1), or record that it rides the W1 echo. One line closes it on both sides. (Prior: replayvec **RVV-09**, M — log it so it is not re-opened by a later pass.) |
| VEC-4 | MED | `LSQv2_MergeBuffer_SubBlock_Spec.md:107` (and `:93`, `:19`) | The fof fault-completion variant has **no stated delivery**: "**Trap** — complete with `create_vec_load(fault_info, vl_new=None)`; no data write; gathered bytes discarded" — but MB is the only producer on `lsq_execute_resp`, and neither MB nor VectorLSQ states who performs the ROB trap, what `data` carries on the fault variant, or why `squashed` is a parameter of the frozen bundle (`create_vec_load(seqnum, tid, dest_vec_reg, data, squashed=False, …)`, Block §3.5(b):325) — no VectorLSQ/MB payload or slot state carries a `squashed` value. §4 #4 (non-`fof`) has the same shape. | ADR §6a/§8; Block §3.5(b):325 | One sentence in §3.2 #3/§3.4 #2: which component consumes the fault variant, and the `data`/`squashed` values (or add `squashed` to the slot state). |
| VEC-5 | MED | `LSQv2_MergeBuffer_SubBlock_Spec.md:47`, `:190` vs `LSQv2_Block_Spec.md:146`, `:249` | Two G-2 precision defects. (a) The beat citation "riding the extended `StoreToDCacheReq`/`LoadToDCacheReq` shape (Block §2.1 `ElemDataW`/§3.4)" is **mis-cited on both counts**: Block §2.1:146's `ElemDataW` row says the beat "is **NOT** this width" (it is the *scalar* 64-bit shape), and Block §3.4 (E3) is the `memoryType` slice, not the width rule — the width rule is §3.1:249/§2.1's G-2 sentence. (b) §8 #5:190 says the gap G-2 settles "**was flagged at a merged byte-key set keyed on `uop_id`**" — no text in the gap register (audit_2026-10-04 §g-5: "the dcache beat carries ≤VLEN bytes + bankaddr vs the frozen 64-bit `StoreToDCacheReq.data`") matches that description; the record is now wrong about what was open. | ADR §14 G-2 (line 140); Block §2.1:146, §3.1:249 | (a) Re-cite as "`StoreToDCacheReq`'s 5th extension (Block §2.1 `ElemDataW` row / §3.1:249)". (b) Replace §8 #5's closing clause with the register's actual g-5 wording. |
| VEC-6 | MED | `LSQv2_MergeBuffer_SubBlock_Spec.md:82`, `:113` | The replay sentence omits the kind the ADR now splits: MB says a replayed cflow "re-translates and re-queries from its LRQ entry's stored resolved address; **nothing is re-read**, so the bytes cannot differ" — which is exactly what the ADR amended: "stored-VA replay applies **only to live-entry LRQ replays**", and a **nuke** (RAW violation, RAR `flushAfter`) is "squash + refetch … and **re-reads its operands**", producing a fresh LRQ entry. Under MB's unqualified wording, a nuked re-execution appears to violate §3.1 #3's value-equality assert. §3.4 #7 correctly preserves the `[g-V10]` mismatch gap, but does not name the resolved half. | ADR §14 G-6 (line 144); Block §3.5(a):322 (two kinds); LoadUnit §0:16, §3.4 #6 | Add "(live-entry kind only — a nuke re-executes as a fresh instance; Block §3.5(a)/§14 G-6)" to §3.1 #3 and to the §0 replay sentence. |
| VEC-7 | MED | `LSQv2_VectorLSQ_SubBlock_Spec.md:105`, `:134` (with MB:19, `:95`, §3.4 #1) | The record's free edge is defined against a "std_trigger_delivered = the VStd latch's `vstd[uop]` **accept**" (`std_trigger`), and §3.3 #3's rationale is that the record holds "the `elem_to_cflow` map that the per-cflow `write_data` loop consumes" — but the loop runs for up to `psLsElem` cycles **after** the accept (StoreUnit §3.5 #2/#3), so the chosen conjunct precedes its own stated reason. The text offers an escape ("**or** the VSQ link head reachable from it") that no ruling selects (StoreUnit §3.1a: `[g-15]` "the element→cflow map builder's formal owner is still not separately ruled"). | ADR §2 line 29; §8 line 77; plan-set §5 D-5 | Take the (a)/(b) decision: free at **delivery completion** (StoreUnit's `set_executed` edge — per-uop, already exists) with Block §2.6 re-worded; or rule the map's home as the VSQ link head and delete `elem_to_cflow?` from §2:70's record. Do not leave both readings live. (Prior: replayvec **RVV-07**, M.) |
| VEC-8 | LOW | `LSQv2_Block_Spec.md:188` (about `LSQv2_VectorLSQ_SubBlock_Spec.md:205`) | A mutually-stale flag hook: Block §2.3's L10 note says "**Residual flag:** VectorLSQ's §8 #6 still labels this 'ruling pending'; that label is stale" — but VectorLSQ:205 reads "**[L10 — CLOSED: the `+1` is struck.]** … the former 'ruling pending' label is **removed as stale**", and §7:191 says the same. Each file correctly claims only its own side; the pair's combined state is that both sides point at the other. | ADR §11; Block §2.3 L10 note; both V-family fixlogs | Delete Block §2.3:188's "Residual flag" sentence (VectorLSQ is already CLOSED), or re-word both to name the one remaining stale hook. |
| VEC-9 | LOW | `LSQv2_VectorLSQ_SubBlock_Spec.md:134` | §3.6 cites "Store uops complete drain-side (PSQ; **R1's head-early per-uop drain** — Block §6.4a step 5)" with the **pre-amendment** R1. ADR §13 R5 strengthened the store retire precondition exactly here (PSQ-resident ∧ RAW-check-complete), so a reader of VectorLSQ alone takes an R1 the ADR has superseded — and the correct reading is load-bearing: §3.3 #3's `sta_acked` (cflows computed) is *not* R1's new `cflow-resident` (cflows in the PSQ, not the ORB). | ADR §13 R5 (line 127); Block §0 `canWB`, §6.4a step 4 | One clause at Vec:134: "(R1 **as amended by §13 R5** — a store retires only when its cflows are PSQ-resident ∧ its RAW check complete; distinct from §3.3 #3's `sta_acked`)". |
| VEC-10 | LOW | `LSQv2_MergeBuffer_SubBlock_Spec.md:80` | The byte-key struct's fields are still never defined where the write rule uses them: "for each key in the beat's **byte-key set** (`line + bankaddr → element byte`, the reverse bank map …) … The key names the element (`e = element_of(key)`)" — read as the key's *fields*, MB holds no base address/mode and cannot compute `element_of(key)`; read as the mapping the LDU already applied, the tuple is a *pre-scattered element-byte* key. Prior STX-16 (L) raised this; the fix pass did not land it. | ADR §1; LoadUnit §3.1a #4; MB §5:137 | State the key struct once in MB §1.1 (e.g. `key = (elem_byte_offset within the uop's VLEN slice [, bank, bankaddr for validation])`) and mirror it in LoadUnit §1.2. |
| VEC-11 | LOW | `LSQv2_VectorLSQ_SubBlock_Spec.md:105` | G-11's rationale states "hello **nothing consults the record afterwards**", but the divergent double-fire cases that *would* — a whole-chunk `fof` (MB §5:134 truncates at the first faulting slice's first element) and the multi-uop `vl_new` question (`[g-V9]`, MB §8:189) — are guarded only by MB's `done`/"losers re-fire next cycle" machinery (MB:72, 96), which the sentence does not cite. The conclusion is almost certainly right; the proof is not offered. | ADR §14 G-11 (line 149) | Append "(a second completion fire for the same uop is structurally impossible: the slot's `done` bit + whole-slot free, MB §2:72/§3.2 #3)". |
| VEC-12 | EDITORIAL | `reviews/fixlog_2026-10-06-textpass-V-vector.md:44` | The claimed row count is wrong: "MergeBuffer §7 struck table = 7 → **13** data rows" — the table at `LSQv2_MergeBuffer_SubBlock_Spec.md:169–183` has **12** data rows (the fix pass added six to a six-row table, not seven to six). VectorLSQ's twin table (`:179–196`) has 14 and is not claimed. | fixlog M-11 (claim) | Correct the fixlog row (or drop the count — the table contents are correct). |
| VEC-13 | EDITORIAL | `LSQv2_VectorLSQ_SubBlock_Spec.md:47` | `execute_vec_load`'s payload in this spec is `(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])`, while its own consumer LoadUnit:59 carries two more fields (`mb_index, entry_id`, flagged as `[g-L15]`) — and MB §1.1:47's beat requires `mb_index`/`entry_id` to reach s3. VectorLSQ owns both values (its `alloc_slot` echo and the record's `entry_id`) but its output table (§1.2:55) names neither, so the same interface is three-way described. | ADR §6a; LoadUnit §1.1/§8 `[g-L15]` | Add the two fields to §1.1:47's payload (or state that they ride the parent W2 route) and cross-ref `[g-L15]` in §8. |

## Supersession grep audit

| Retired term | Hits in family | Classification | File:line |
|---|---|---|---|
| `vec_inactive` | 3 (Vec) / 0 (MB) | Supersession notes (strike tables + the §0/§3.1 restatements) | Vec:16, 98, 177 |
| `born-vec_inactive` (exact) | 0 | — (the phrase survives only inside the two supersession sentences) | Vec:16, 98 |
| marker-bundle / `Q-2(b)` marker bundle | 3 (Vec) / 0 (MB) | Supersession notes | Vec:16, 177 |
| `paddr2` / `memory_type2` | 0 / 0 | — (gone from this pair; live strike is PSQ:102) | — |
| `st_data_ready_vec` | 0 / 0 | — | — |
| `set_can_wb_range` | 0 / 0 | — | — |
| `numLsElem` | 0 / 0 | — (this pair uses `nsLsElem` only) | — |
| `reg_offset` | 2 (Vec) / 3 (MB) | All "retired by construction" notes | Vec:55, 177; MB:21, 55, 64 |
| `ByteMaskW` | 0 / 0 | — | — |
| `flowNum` | 4 (Vec) / 0 (MB) | **Live but a different, valid referent** — the static *formula* `flowNum(vecMode, VLEN, EEW, nf)` (the retired use was `numLsElem` as an allocated count) | Vec:18, 75, 95, 162 |
| `is_fence_store` | 0 / 0 | — | — |
| `tlb_miss` (as RAW payload) | 0 / 0 | — | — |
| `LQ==VLQ` / `LRQ==VLQ` | 0 / 0 | — | — |
| "keep-window" | 0 / 0 | — | — |
| "capped by `vl`-derived participation" | 3 (Vec) | All recorded *deletions* (B-14) | Vec:18, 83, 95 |
| "dies with it" | 0 / 0 | — | — |
| "parked uop holds its VLQ entry" | 1 (MB) | **Live, correctly narrowed** to the park-only referent (fault ≠ park) | MB:112 |
| `elem_idx_inside_vd` | 1 (Vec) / 5 (MB) | All "**never** from `elem_idx_inside_vd/(EEW/8)`" strikes or struck-table rows | Vec:124; MB:12, 70, 81, 106, 171 |
| `flow_map` / `vec_flow` / `flow_cursor` / `flow_done` / `lsqIdxStart` / `lsqIdxEnd` | Vec:70, 109, 177 | Supersession notes ("retired", "superseded") | as listed |
| `promoted(` (phantom predicate) | 0 / 0 | — | — |
| `old_vd_write` / `has_old_vd` / `mark_range_committed` / `range_echo` | MB:165 | Supersession notes | MB:165 |
| whole-`rob_idx` stale filter / `(tid, rob_idx)` W5 mark / "`uop_idx` implicitly via `entry_id`" | MB:171, 173, 176–179 | Struck-table rows **with the fix applied at every live site** (`entry_id` filter at §1.1:47, §3.1 #1:80, §3.3:100, §4 #5:110) | MB:47, 80, 100, 110, 173, 178, 179 |
| `(nf+1)·(VLEN/EEW)` / "loop-end ∧ all-STA-acked" | Vec:81, 189 | Struck rows with replacement (and the overflow arithmetic recorded) | Vec:81, 189; Block §3.5(a) #1:307 |

## Cross-family claims this family makes about another family's spec

| Claim (file:line) | About | True at HEAD? | Evidence |
|---|---|---|---|
| The beat/fault payloads carry the slot's `entry_id` "supplied by **Vector-LDU s3 / LoadUnit's return-beat sender** … the payload **gains the field there**" (MB:47/48, §3.1 #1:80, §5:137) | LoadUnit §1.2 / §3.1a #4 | **TRUE** | LoadUnit:79/80 carry `entry_id` verbatim; §3.1a #4 + `test_return_payload_entry_id.py` (:252) pin it. The V fixlog's #1 pin is closed. |
| "`dest_vec_reg` rides the `alloc_slot` payload" (MB:21/45/64; Vec §1.2:55 emits it) | Block §3.5(a) `VecLSQUop` / the W1 route | **NO** | Block:283–299 (`VecLSQUop`) has no `dest_vec_reg`; VectorLSQ §1.1:46's incoming payload has none → **VEC-3** |
| The beat is a `VLENB`-wide payload "riding the extended `StoreToDCacheReq`/`LoadToDCacheReq` shape (Block §2.1 `ElemDataW`/§3.4)" (MB:47) | Block §2.1 `ElemDataW` + §3.4 | **NO (mis-cited)** | Block:146's `ElemDataW` row says the beat "is **NOT** this width"; Block §3.4:274 is the E3 `memoryType` section. The width rule is §3.1:249 + §2.1's G-2 sentence → **VEC-5(a)** |
| The beat's receive bound is "≤ `LoadPorts` vector cflows" (MB:48) | Block §2.3 port table | **Divergent** | Block:172 `LoadPorts = 3` (scalar); the vector accept parameter is `VLoadPorts` (Block:182) → **VEC-2** |
| "Block §3.5(a) **now** carries `field_idx: int` (and `chunk_idx: int`)" (Vec §3.4:122, §8 #9:208, §7:194) | Block §3.5(a) payload listing | **TRUE** | Block:290 `field_idx: int`, Block:293 `chunk_idx: int` — the stale flag is correctly struck |
| "Block §2.2 — B-10" bounds the record table and "admission is folded into the W1 reservation echo" (Vec §2:70, §3.1 #3:97) | Block §2.2 `VecUopEntries` | **TRUE** | Block:164 `VecUopEntries = 8` with "the record frees when **STA completion ∧ STD trigger delivered** (§2.6, C1-2)" |
| "Vector-STA computes the uop's cflows … allocates the actual PSQ entries from the free list … releases the over-reservation (`free += nsLsElem − psLsElem` **from the PSQ's `free_credits`**)" (Vec §3.3 #2:110) | StoreUnit §3.1a / PSQ §2/§3.0 | **TRUE** | StoreUnit §3.1a (one `write_addr` carrying the whole cflow set, `psLsElem ≤ MaxFlowNum`); PSQ:74 owns `free_credits`; R2-correct |
| "StoreUnit §3.1a" is the cflow compute and Block §4 row 13 is this file (Vec §0:24, §5:149) | Block §4 rows 11–13 | **TRUE** | Block:366 (row 13) states the same boundary; StoreUnit §3.1a owns the compute ("The compute's owner `[g-15]`, unchanged") |
| The `vec_exec_context` call is "fired by the **parent's W2a row** on the same `execute_vec_load` edge … ONE producer" (Vec §1.2:56, §3.2 #1:102; MB §0:20, §1.1:46) | parent §1.2 W2a / LoadUnit §1.1 | **TRUE** | parent:54 = W2a; LoadUnit:59 attributes the fire to the parent. M17 is genuinely closed set-wide. |
| The uop's ordering marks "are latched by the **parent's Q-5′-class dispatch-latched pending table** (keyed `lq_idx`)" (Vec §1.1:47, §2:70, §3.2 #2:103) | Block §3.6:337 / LoadUnit §1.1/§3.3 | **TRUE** | Block:337 names the table; LoadUnit:58/§3.3 #1 read it for both paths; LoadUnit's former `VecLSQUop` attribution is struck |
| "Block §2.1 now marks `ElemIdxW` reserved — 'no LSQv2 normative consumer'" (Vec §3.4:124) | Block §2.1 `ElemIdxW` row | **TRUE** | Block:143 "**Reserved**: no LSQv2 normative consumer … the cflow era keys elements by the per-byte key set / `mb_index`" |
| `SEGMENT ∧ nf = 0` is a hard raise, with ADR §13 R6's Spike rationale (Vec §2:85–89, §3.1 #1:95, §8 #8:207) | ADR §13 R6 | **TRUE** | ADR:130 says verbatim "a hard-raise (VectorLSQ §3.1 #1 contract assertion)" and cites `vle32_v.h`/`nf = v_nf()+1` — the spec's rationale matches the ruling clause-for-clause |
| "A **Nacked** store cflow retries entry-driven from its PSQ/ORB entry (ADR 0043 §11 — no IQ re-issue)" (Vec:112, 148) | ADR §11 / PSQ §3.9 | **TRUE** | PSQ:206/§3.9 sets the mark and re-translates; `[g-16]` records only that the parent W-row is missing (not the mechanism) |
| The load's trap-time `vstart` computation "is the parent/commit rules' (Block §6.4a step 5 shape)" (MB §3.4 #7:112) | Block §6.4a step 5 | **TRUE (as a shape claim)** | Block:444 carries R1's three-conjunct retire and R2/R3; `g-13` (the R2/R3 trap-fire *owner*) is still open and correctly not invented |
| The vector uop record's key is `uop_id := (entry_id, uop_idx)` while the MB arbitration builds `(rob_idx, entry_id)` (Vec §0:28/§2:70 vs MB §3.2 #6:96) | Block §0 `uop_id`, §3.5(a) #3 | **Partial, deliberately** | Block:321 confirms the architectural pair is resolved once via `*_id_of()`; MB:96 correctly refuses the `entry_id → uop_idx` inversion and relies on the order agreement (VLQ:10 "allocated in program order"). **No defect** — but the four spellings (`uop_id` / `(entry_id, uop_idx)` / `(rob_idx, uop_idx)` / `(rob_idx, entry_id)`) remain a Block-level reconciliation item (CL-06/CL-07 class). |
| "the **load** uop record is freed at `execute_vec_load` accept" is the load analogue of the store's STA-ack ∧ STD-trigger (Vec §3.2 #4:105, §1.0:39, Vec §7:192; LoadUnit §3.1a #4) | ADR §14 G-11 | **TRUE and mutually consistent** | Block:210 + LoadUnit:117 + Vec:105 agree; LoadUnit:117 also states the `mb_index`/`entry_id` are reread from the latched payload, "never from a re-read of the freed record" — which is what makes the free legal for the beat's `entry_id` |
| "Block §2.3 states the parameter as exactly this bound" (Vec §1.1:46, §8 #6:205) | Block §2.3:182/188 | **TRUE, but Block's own hook is stale** | Block:182 does say "the `accept_vec_uop` bound is exactly this parameter"; Block:188 nevertheless instructs the reader that VectorLSQ still holds a "ruling pending" label → **VEC-8** |

## Items I checked and found clean

- **VectorLSQ never reads a register / never uses a dispatch-time value** — three independent statements
  (§0:23, §3.4's STRIDED and INDEXED rows, §5:151) with the operands on the execute ports; no live
  dispatch-time addressing value anywhere in the pair.
- **The G-11 load/store free split is not confused** — §1.0:39, §2:70, §3.2 #4, §3.6:134, §6:167, §7:192, §8 #1
  all give loads the accept edge and stores STA-ack ∧ STD-trigger; §3.1 #4 correctly says masked-off flows
  allocate **nothing** (no PSQ, no LRQ, no cflow) with the reservation released at STA.
- **`nf` domain and R6** — `nf ∈ 0..7` ⇒ 1..8 fields, payload = count − 1, the `SEGMENT ∧ nf = 0` hard raise
  with the Spike-grounded rationale, `test_nf_encoding.py` asserting both the raise and the non-segment
  acceptance. The former "neutral pending ruling" text is gone.
- **The `VecLSQUop` `field_idx`/`chunk_idx` flags are genuinely stale-struck** (Block:290/:293 carry both);
  `test_mode_segment.py` asserts the struck `(nf+1)·(VLEN/EEW)` form absent and `nsLsElem ≤ MaxFlowNum` across
  (VLEN, EEW, nf).
- **Section numbering preserved** as the textpass fixlog claims: VectorLSQ §3.2 = #1–#4, §3.3 = #1–#4,
  §8 = #1–#9; MergeBuffer §3.4 = #1–#8; §0–§8 headings intact in both files. (Verified by direct line reads.)
- **The MB reverse bank map and idempotent re-write** are stated with their premise (nothing is re-read),
  keyed to the byte-key set with the bank-conflict-split case named, and the per-element `elem_valid`
  derivation is stated **four times** consistently (§1.1:47, §2:70, §3.1 #2:81, §3.4 #1:106).
- **The batch-key geometry numbers themselves** (`banks = VLENB`; byte *n* ↔ bank *n*; `bankaddr = log2(64/VLENB)`;
  `line offset = n + VLENB·bankaddr[n]`; one beat per cflow) are present and internally consistent in MB §1.1:47,
  and `VLENB`/`MaxFlowNum`/`NsLsElemW`/`BankAddrW`/`ElemDataW` all match Block §2.1's values.
- **The `accept_vec_uop` name pin (Vec §8 #7)** is still genuinely open on both sides (parent:52 routes via the
  generic `enq_alloc(uop)`); flagged, not papered over — no finding, registered.
- **`VecUopEntries` admission folded into the W1 echo (B-10)** — Block §3.5(a) `entry_id` comment
  ("admission is folded into this echo") + Vec §3.1 #3 + Block §2.2:164 agree; `[g-V3]` (its *value*) is on the
  register as open and is not stated as settled.
- **Vector unaligned: no fragment machinery survives in this pair** — 0 occurrences of `F-61`/`F-62`, 0 of
  `paddr2`/`memory_type2`; the raise's home (LoadUnit §3.1 #5 / StoreUnit §3.1 #2c) is correctly not duplicated
  here, and MB §0:23 records the invariant the byte-key→`elem_valid` rule depends on, with the relaxation
  consequence spelled out.
- **§8.4 capacity-formula granularity (B-12)**: no live per-*instruction* flow-count arithmetic exists anywhere in
  this pair or in Block §2.6 — the per-uop bound (`PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum`,
  `LRQSize ≥ MaxFlowNum`) is stated with the rationale that the instruction-level product is never resident, and
  the `[g-4]` VLEN-tier values are flagged, not stated as settled.
- **The `st_addr_ready`/`visibility`/`retire_ready` frontier set** is correctly *not* owned here (Block §3.6:335 +
  parent §3.4 own it); VectorLSQ's §3.3 #4 mention is a consumer cross-ref only.
- **Prior closure findings re-checked and confirmed applied**: the `entry_id` re-key (M-1/M-2/M-3), the
  `(rob_idx, entry_id)` arbitration with the order equivalence (M-7), the `parked`/**`failing`** narrowing (M-6),
  the vacuous masked-off-beat clause deletion (M-5), the `e0` de-ambiguation (M-8 in the fixlog's list), the
  G-11 load branch in `test_uop_record_free.py`, and the G-12 mark-carrier statements.
- **`seqnum`** (`[g-V8]`) and the `mb_index`/`entry_id` carrier (`[g-L15]`) are on the register and flagged in
  MergeBuffer §8 #3 and LoadUnit §8 respectively — open gaps, not defects, except for VEC-13's
  three-way interface description.
