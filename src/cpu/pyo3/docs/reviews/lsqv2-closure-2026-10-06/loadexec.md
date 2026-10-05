# LoadUnit + VLQ — LSQv2 review vs ADR 0043 (HEAD 343ccf84b6+)

Reviewer: load-exec family (LSQv2_LoadUnit, LSQv2_VirtualLoadQueue). Docs-only; no repo file edited, no test run.
Authority: ADR 0043 (`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`), read in full
(§1–§11 rulings Q1–Q40, §12 R1–R4, §13 R5–R6 + the R1 amendment + the ORB-no-drain liveness invariant),
plus `.qoder/skills/pyo3-debug/IMPORTANT.md` (spec-first iron rule, ADR supersession).

---

## 0. Coverage & method

**Files reviewed in full (both ends of every claim quoted from them):**

| File | Lines read | Path |
|---|---|---|
| LSQv2_LoadUnit_SubBlock_Spec.md | 1–281 (all) | `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/` |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | 1–191 (all) | same |
| ADR 0043 | 1–161 (all) | `docs/superpowers/o3_execute/adr/0043-…-nsq.md` (copied to `/tmp/lsqv2/ADR0043.md`) |

**Siblings read in full or with verbatim line-numbered quotes taken during this review** (used as the second end
of every cross-spec claim): `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (217 lines, full), `LSQv2_Block_Spec.md`
§3.5(a)/(b)/(c) (l.305–320), §3.6 (l.321–333), §6.4/§6.4a (l.446–465), §6.5, §6.6, §6.7 heading, plus greps of
§2/§0; `LSQv2_MergeBuffer_SubBlock_Spec.md` §0/§1.1/§1.2/§3/§4/§6/§8 (l.5,20,21,34,35,44,45,62–64,92,122,123,132,156,157,181,184);
`LSQv2_VectorLSQ_SubBlock_Spec.md` (l.5,39,47,56,100–102,151,165,166,187,188); `LSQv2_LoadQueueRAW_SubBlock_Spec.md`
(l.20,40,59,99,116,122,154,165); `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (l.116,181,238,277);
`LSQv2_StoreUnit_SubBlock_Spec.md` (l.5,36,67,76,127,190); `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (l.51,109);
`LSQv2_LSQParentCL_SubBlock_Spec.md` W2/W2a/W4 rows (l.52,53,55); `LSQv2_TestbenchInjection_Spec.md` (l.59,99);
`docs/superpowers/o3_execute/CONTEXT.md` l.732 (the `vec_exec_context` term record).

**Tooling / method.** All 15 specs + the ADR were copied to `/tmp/lsqv2/` inside WSL and grepped there
(`MSYS_NO_PATHCONV=1` + `wsl.exe -d Ubuntu-22.04 -- grep -rn …`), per the mount caveat. Positive controls were
run for every null result (`grep -c mb_index` on the LoadUnit returned 5 hits, confirming the copy was readable
before any "term absent" claim was made).

**Environment limitation to weigh when reading §4/§5:** part-way through the review the `\\wsl.localhost` mount
began returning `EIO` for *every* access (Bash working-directory check, `Read`, `wsl.exe`). Four checks therefore
could not be closed and are marked **[unverified]** rather than asserted: (1) the LSQParentCL §1.2 **W5/W6/W16**
rows (do they aggregate multi-producer calls / route `generation_alloc` / fan `tlbi_inv` to the LRQ?);
(2) **Block §2** parameter spellings (`LoadInsertPorts`, `MbFreeCount`) and Block §2.6's per-uop bounds;
(3) **MergeBuffer §1.2's** `mark_committed` producer tuple (whether the "residual" note carried by both of my
files is already stale because the MB edit landed); (4) **Block §6.7**'s ownership of the translate-epoch check.
Each of these is flagged in place.

**Not covered:** the other 13 specs are reported on by sibling reviewers — items found here that live in another
file go to §4 only. `pymtl3/o3/lsq_v2/*.py` was not read (spec-first rule; the specs are pre-implementation).
No test file was run or opened.

---

## 1. Fidelity matrix (ruling → my files)

| Ruling (ADR 0043) | Spec location(s) in my files | Verdict | Note |
|---|---|---|---|
| §1 split hierarchy; cflow = runtime access unit; "one translation + one dcache beat per cflow; a 64 B line never crosses a 4 K page" | LU l.11, §3.1a #2 l.115, §3.1 #4 l.124, §6 `test_coalesce.py` l.250 | **Faithful** | bank geometry (VLENB banks, `bankaddr`, max bank multiplicity) transcribed exactly; `FlowIssueRate` correctly left as Block [g-1] (l.188, §8 l.280). |
| §1 operand delivery (B-6): `base_vaddr`/`stride`(signed)/`idx_operand[≤VLEN]`/`vma_mask[VLEN]` beside `old_vd`, read by ReadOperand Phase A; LSQ never reads a register; **replay never re-reads the operand group** | LU §0 l.16, §1.1 `execute_vec_load` l.59, §3.1a #1 l.114, §1.1 `lrq_reissue` l.60, §3.4 row 3 l.155, §6 `test_replay_causes.py` l.253 | **Faithful** (mechanism) / **Contradicts** (signature) | the four operands + Phase A + the never-re-read rule are all present and correctly placed; the payload omits `uop_idx`, which Block §3.5(a) l.307 mandates → **LD-06**. The *rest* of the uop-control state (vl/vstart/vl_eff/mode/EEW/nf/marks) has no carrier at all → **LD-03**. |
| §11 exec-context call `vec_exec_context(tid, mb_index, vma_mask, old_vd)` fired with `execute_vec_load`; MB slot gains mask/has_mask | LU §1.1 l.59 ("rides it"), §1.1 `execute_load` row l.58 | **Partial** | ownership of the fire is stated ambiguously: MB §0 l.20 rules ONE producer = the **parent W2a** row and says LoadUnit's reference is not a second fire — LoadUnit never says so itself (VectorLSQ §1.1 l.47 does). And `mb_index` is never delivered *to* LoadUnit → **LD-04**. |
| §2 masked-off flows: no cflow, no LRQ entry | LU §3.1a #1 l.114 | **Faithful** | |
| §4 intra-uop guard (I16) at all match sites | LU §0 l.26, §3.3 #2 l.143 | **Faithful** | correctly noted as a *store-side* match rule that the query bundle must not bypass. |
| §6a VLQ = per-UOP ledger (1 entry/uop at dispatch, freed at uop completion; scalar = 1 uop = 1 entry); per-uop mark replaces range reservation + whole-range marking; A-2/B-13 close | VLQ l.10, §0 l.14, §1.1 `enq_alloc`/`mark_committed` l.33–34, §3.1–§3.4, §5 l.162, §7 l.187 | **Faithful** | every per-flow/range artefact is struck *in place* with a supersession note: `mark_range_committed` (l.35), `entries[i].vec_head`/`head_num` (l.65), `VLQSize ≥ MaxFlowNum` (l.17), old-I12 (l.20). No per-flow range text survives as normative anywhere in the file (checked `range`, `num_ls_elem`, `vec_head`, `head_num`, `mark_range`). |
| §6a LRQ = the load's PSQ+ORB analog: EVERY cflow allocates at **generation**, frees at completion out of order; replay reuses with a cause; RAR rides the entry | LU §0 I12 l.25, §1.0 rows 3–4 l.49–50, §1.2 `enqueue` l.75, §3.1a #3 l.116, §3.6 #4/#7 l.180/183, §3.7 l.188, §7 l.269 | **Faithful** | both-sides-allocate (vector + scalar-uniform) stated in three places, matching LRQ §3.1. |
| §6a **LRQ-full stalls generation at the source** ⇒ no load-side NSQ/ORB; `free_count ≥ k`; **atomic combined prealloc**; "FreeList empty at s3 ⇒ hard raise" moves to generation; s3 `enqueue` = **replay re-enqueue only** (§12 R3) | LU §0 l.25, §1.0 l.49–50, §1.2 l.75 (incl. the struck prior wording), §3.1a #3 l.116, §3.5 l.169, §6 `test_generation_gates.py` l.251 | **Partial** | all four R3 statements are present and none is weaker/stronger; what is missing is the *wiring*: no §1.2 output row for `generation_alloc` (**LD-07**), no owner/site for the cross-instance combined set (**LD-08**), and a self-inconsistent "exactly once" assert (**LD-11**). Is `free_count ≥ k` checkable where stated? Yes for the vector source (the coalesce stage has the whole computed cflow set, §3.1a #2, and §1.3 reads `free_count`); only partially for the scalar source — see **LD-08**. |
| §6a `LRQSize` independent of `VLQSize` (I12's tie superseded) | VLQ §0 l.20 | **Faithful** | LoadUnit never re-asserts the tie. |
| §6a load commit mirrors R1–R3 (per-uop MB writeback at the head; parked/failing uops hold the entry open; own fault / `vl_eff` truncation plays R2/R3) | VLQ §1.1 l.34, §3.2 #2 l.86, §3.5 l.119 | **Partial** | the entry-hold and the `mark_committed`-only-at-completion rule are faithful; the two citations anchoring "the load's R2 analog" point at **Block §6.4 step 3**, which is the LRQ/visibility step (**LD-21**); "parked" is also undefined in this file and collides with LoadUnit's technical park (**LD-19**). |
| §6a MDP/ordering gates per-uop (`ss_dep`/`C_MA` with `block_ref` = predicted VSQ entry, `C_SO`, `C_ST`), the uop's WHOLE cflow generation held | LU §0 l.25, §3.3 #1 l.136–142, §3.1a #3(ii) l.116, §6 `test_ordering_gate.py` l.261 | **Contradicts itself** | the hold-at-generation (ADR/§3.1a) and the s2 verdict + row-3 replay (§1.0/§3.3/§3.4) are both live and unreconciled, and the file claims they are "the same rule" → **LD-13**. |
| §6a MergeBuffer unchanged in shape; cflow return beats via the reverse bank map; re-issued cflows idempotent | LU §1.2 l.79, §3.1a #4 l.117, §3.7 l.188 | **Partial** | rule correct, but the slot handle (`mb_index`) is unhoused → **LD-04**. |
| §7 vector unaligned **raises** (s0 check gains a vector term); scalar in-line misalignment = one bank-mapped entry; cross-line = UnalignQueue/splice at line granularity | LU §0 l.17, §1.0 s0 l.38, §3.1 #5/#6 l.125/126, §3.6 #1–#2, §3.7, §5 l.232–233 | **Faithful** | F-61/F-62 fragment machinery deleted at four sites; the raise reaches the MB fault channel (V16). Check-site placement ambiguity → **LD-14**. |
| §7/§11 `paddr2`/`cross` in-entry fields struck (PSQ-side) | n-a for my files (LU only references the store-side supersession at l.17) | n-a | |
| §9 StoreSet under cflows: per-uop LFST, vector-load SSIT at instruction PC, LFST performance-only | LU line 5 ("StoreSet (dependency mark, dispatch-time)"), §3.3 #1 `ss_dep` l.141 | **Faithful/n-a** | LoadUnit consumes only the dispatch mark; the PC rule belongs to StoreSet/VectorLSQ. `execute_vec_load` carries no `pc` and needs none here. |
| §10 `C_ST`/`C_SMF`/`C_MA` arithmetic = `is_not_before(frontier, sq_snap)` over **VSQ ids**, never PSQ positions | LU §0 l.25, §1.3 l.88, §3.3 #1 l.140–141, §3.9 l.200, §6 l.261–262 | **Faithful** | every frontier comparison in the file is explicitly VSQ-id; `ss_dep.sq_idx` is annotated "(a VSQ id)". |
| §10 AMO-DRAIN: load half marked `aq_class` at dispatch from frozen `is_atomic` ⇒ `C_ST` until `drain_frontier ≥ sq_snap`; provably empty forward window, **no self-skip field**; RMW hook fires exactly once | LU §0 l.23, §1.1 l.58, §3.3 #1 l.140, §3.9 l.197–205, §6 `test_amo_drain.py` l.262 | **Faithful** | the proof is transcribed as a proof (preconditions (a)/(b), l.201–202), the `pair_vsq_ref`/I16 carve-out is correctly labelled *general* rule (l.203). **Replay-after-hook:** within one entry residency a second fire is impossible (the hook is tied to *final completion*, and monotone frontiers mean the gate cannot re-block), and the ADR's `amo_rec[…fired]` bit covers the cross-pair case; LoadUnit need not say more → checked clean (§5). **Exception:** NC atomics are *not* exempted from the gate at the stated site → **LD-12**. |
| §10 C-2 RMW hook `amo_old_value(sq_phys_idx, data, size)` at the completing `is_amo_half` cflow's FINAL completion, once-per-completion; pair `sq_phys_idx` via the Q-5′ table keyed by `lq_idx` | LU §1.1 `amo_pending` l.61, §1.2 l.83, §3.9 l.205, §6 l.262 | **Faithful** | `sq_phys_idx` = VSQ id per Block §3.6 l.321. |
| §10 C-8 NC/MMIO atomics **fault instead of draining** | LU §0 l.20, §3.4 row 2 l.154, §3.9 l.206, §5 l.236 | **Contradicts** | §3.3's `aq_class` clause has no `¬isCacheable` exemption and no stage produces the fault → **LD-12**. |
| §10 C-9 misaligned AMO/SC raises `addr_misaligned` (no fragment split, no second translate) | LU §3.9 l.206, §6 l.262 | **Partial** | rule stated; the check site is not (and §3.1 #6's "in-line misalignment is ONE cflow natively" would otherwise swallow it) → **LD-15**. |
| §10 C-10 3-valued `translate_req` command (`ld`/`st`/`atom_w`) | LU §1.2 l.69, §3.1 #2 l.122, §3.9 l.200, §6 l.262 | **Faithful** | `st` correctly excluded from this block. `is_amo_half`'s domain (LR/SC?) never defined → **LD-22**. |
| §11 TLBI stale-on-entry + epoch; both frontiers hold; per-entry re-translation; `tlb_walk_done` re-arms (Q30); **"the parked-pass problem dissolves — no unhoused pipeline passes"** | LU §0 l.21, §1.1 `tlbi_inv` l.62, §1.2 `has_stale` l.84, §2 l.99/105, §3.10 l.209–211, §5 l.274, §6 `test_tlbi.py` l.264 | **Faithful, with one housing exception** | Pass-housing audit: s0 accept (row 4) = generation ⇒ housed; s1/s2/s3 of rows 2/3/4 ⇒ housed by the same entry (re-issue row 2 reuses it); the **misaligned high side** (row 1) shares the pair's single entry (§3.6 #4) and staleness is *tid*-granular so no address aliasing arises; the parked pass holds its entry (§3.5 l.169). So **no unhoused pass** ⇒ the ADR claim verifies. What is missing is the port that *writes* the durable entry marks (**LD-10**). |
| §11 `fu_early_complete` entry-deduped compensation (SG-6): one compensating real-complete per early, deduped by the entry's `early_fired` bit, fired at final completion **or kill**; replays don't re-early; **NC cflows never probe** | LU §0 l.22, §2 l.104, §3.2 #2 l.131, §3.4 rows 1/3/5/6, §3.8 l.190–195, §6 l.259 | **Faithful** | all five sub-rules present, including the kill-path compensation and the "replay keeps the bit SET" nuance. |
| §12 R1 + §13 R1-AMENDED: `sq_snap` = the VSQ frontier at the instruction's dispatch position **before its own SQ/LQ halves reserve**; `aq`-load anchor excludes its own placeholder; ordinary loads unchanged. ADR names the apply sites as "LoadUnit §1.1/§3.9" | LU §0 l.23, §3.9 l.200–203 | **Partial** | §3.9 is complete (and adds the two-precondition proof); **§1.1's `execute_load` row defines `sq_snap` only as "a VSQ id (I17)"** → **LD-09**. The anchor/ordinary-load clauses are at §3.9 l.203 ✓. |
| §12 R1-amended store-retire gate (the replacement for the struck row 6b) | LU §0 l.9, §1.3 l.88, §3.4 row 6/6b + row-6 note l.158–161, §3.5 scope l.171, §5 l.237, §6 l.263, §7 l.276 | **Faithful** | credited in §5 — the strike is complete and, per a full-text scan, nothing references row 6b or the visibility completion gate live. |
| §13 R5 (headline): RAW registration AND release key on the **visibility condition**, subsuming addr-ready; row 6b struck; park retained for the D-Cache wait (row 5); violation ⇒ nuke + replay from the entry's stored VA; completed-ahead load repaired by the nuke | LU (all seven sites above) | **LU: Faithful** / **VLQ: Contradicts** | LoadUnit is the best-translated file in the set for R5. VLQ §3.5 l.117 and §7 l.184 still state the **struck addr-ready release** ("until all older store addresses are ready") and cite "RAW §3" for it → **LD-33**. |
| §12 R4 retire-vs-free; §2a drain order; §5 ORB reader-guard/visibility frontier; §6 NSQ; §8 R2/R3; §13 R6 | VLQ §3.5, §7; LU §3.3/§3.5 | **n-a / consistent** | store-side rulings reach my files only as consumed facts; each consumption matches the store-side spec quoted above. |
| CONTEXT/Block M18 (`uop_idx` per-uop selector), M17 (one exec-context producer), Q40 (per-uop `create_vec_load`), C1-5 (one RAR entry per pair), C1-6 (mark tuple), M5/M6 (sq_empty, has_stale scope) | LU §3.6 #7 l.183 ✓; LU §1.2 l.76 ✓; LU §0 l.27 ✓; VLQ §1.1/§8 ✓ | **Mixed** | M18 violated (**LD-06**); M17 not restated at the LoadUnit (L, **LD-17**); the rest clean. |

---

## 2. Findings

### H

**LD-01 — H — LSQv2_LoadUnit §0/§3.1/§1.2 (l.21, l.122, l.69, l.71) — ADR §0/§11 (ADR 0022 tag) + §1 cflow model**
> l.21 "**ADR 0022:** request tag `[is_sq:1][is_frag1:1][idx:N]`; D-Cache responses route by tag (W11)."
> l.122 "Issue `translate_req(tag, vaddr, cmd)` with the ADR 0022 tag (`is_sq=0`, `is_frag1` per side, **`idx=lq_idx`**)"
> l.71 "`LoadToDCacheReq(paddr, size, idx, is_frag1, memory_type)` (E3) — **one beat per cflow**"

`lq_idx` is the **uop's single VLQ entry** (VLQ §1.1 l.33; ADR §6a), while one vector uop generates up to
`nsLsElem` concurrent cflovs that run independently and, as the file itself requires
(`test_vector_cflow.py` l.258: "**a uop's cflows complete out of order**"), may hold outstanding translate
requests and D-Cache reads at the same time. Every one of them carries `idx = lq_idx`, so neither the s1
`translate_result` nor the s3 `LoadDCacheResp` (W11 tag-match) can be routed to the pass that asked; the model
has no field (`is_frag1`) that separates two *different lines* of the same uop. Result: a cflow can consume
another cflow's PA (page/line aliasing → data written into the wrong bank-map byte keys) or latch a
translation/fault for the wrong line. **The ADR is silent here** (0043 never revisits the 0022 tag), so this is a
set-level gap that surfaces as a correctness hole in this file — it needs a grill ruling, not a wording fix.
*Fix:* re-key the tag's `idx` to the cflow's LRQ slot (`sched_index`) — or add a cflow discriminator (line
offset/bankaddr) to the tag and to `LoadToDCacheReq` — and state it at §0, §1.2 and §3.1 #2.

**LD-02 — H — LSQv2_LoadUnit §3.4 row 6 (l.158), with §3.5 l.169/§7 l.276 — ADR §13 R5 vs §1/§6a/§12**
> l.158 "**`is_amo_half` ⇒ …** … the LRQ entry frees at this final completion … **If an older store turns out to
> have been invisible after all** … the repair is the **RAW nuke** — square from this load inclusive — followed by
> a replay from the LRQ entry's stored VA."

Both halves of the ADR's rule are transcribed into the *same table cell*, and they are mutually unsatisfiable:
the entry that is to supply the replay address was freed by the completion one clause earlier
(LRQ §1.1 l.36 "complete → free the existing entry"; LRQ §3.5 squash "free entries whose `uop.rob_idx` is flushed"
— and the repair path passes through exactly that squash). LRQ §3.2a l.113 repeats it ("Its repair is the nuke
(a redirect → §3.5's squash → the cflow re-issues from its entry's stored `resolved_addr`)"). After the nuke the
load is re-dispatched (redirect ⇒ `insert_load` ⇒ new `lq_idx` ⇒ new generation ⇒ new LRQ entry), so there is no
entry to replay *from* and the operands legitimately come off the execute port again — but as written an
implementer will try to keep a completed cflow's entry alive, which breaks LRQ §3.1's free-on-complete, the
`LRQSize ≥ MaxFlowNum` occupancy bound and the RAR "registration dies with the entry" rule (LU §3.5, LRQ §3.1).
*Fix:* rule which text is the design — either the repair is a **fresh generation from the re-dispatched uop**
(then delete "from the LRQ entry's stored VA" at the 5 sites: LU §0/§3.4 row 6/§3.5/§7, LRQ §3.2a/§1.2, and the
two `test_visibility_gate.py` rows) or completion-time freeing is deferred for an AMO/registered-load window
(then LRQ §3.1/§3.8 sizing must be re-ruled). Route to the grill gate; do not patch the wording alone.

**LD-03 — H — LSQv2_LoadUnit §3.1a #1 (l.114), §3.3 #1 (l.138), §1.1 (l.59), line 5 — ADR §1/§6a/§11 (transport unrouted)**
> l.114 "**Compute the uop's active flows from the operand set**: … Participation = `[vstart, min(vl, vl_eff)) ∩ mask`"
> l.138 "`strictly_ordered`, `aq_class` and `ss_dep` reach this pass on the `execute_load` / **`VecLSQUop`** payload …
> (The vector twin's ordering marks ride the `VecLSQUop` payload, Block §3.5(a).)"

The coalesce stage's first two steps require per-uop *control* state that no declared input carries:
`vstart`, `vl`, `vl_eff` (the vleff truncation), the **addressing mode** (nothing in the payload says whether
`stride` or `idx_operand` is live — both are present), `EEW`/`SEW`, `nsLsElem`/flow count, `nf`/field layout,
`sext`, and the vector uop's ordering marks. `execute_vec_load`'s payload (§1.1 l.59, identical in Block §3.5(a)
l.307) is `(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand, vma_mask, old_vd)`; the `VecLSQUop` is a
**dispatch** payload to VectorLSQ, which forwards only "the address-operand half" to "the Vector-LDU cflow
formation" (VectorLSQ §3.2 l.102) — and LoadUnit's own consumer list (line 5) and §1.3 read set never name
VectorLSQ. §2's `state_coalesce[tid]` l.106 stores "the active uop's **operand set** + the coalesce cursor" —
not the participation/mode/gate state. So the mechanism is named and never stored or carried: a vector uop
neither gates (per-uop MDP/C_SO/C_ST, ADR §6a) nor bounds participation can be evaluated here at all.
*Fix:* name the carrier and add it to §1.1/§1.3/line 5 — either extend the vector execute payload (or the
VectorLSQ→Vector-LDU handoff) with the uop-control bundle `{vecMode, eew, sew, nsLsElem, vl, vl_eff, vstart, nf,
sext, strictly_ordered, aq_class, ss_dep}`, or declare a combinational read of the VectorLSQ uop record keyed by
`uop_id = (entry_id, uop_idx)`; flag as an ADR gap if the grill prefers a new ruling.

**LD-04 — H — LSQv2_LoadUnit §1.2 (l.79, l.80), §3.1a #4 (l.117), §3.4 row 2 (l.154) — ADR §1/§6a/§11 (MB §3/Q40 side)**
> l.79 "| vector return-beat scatter | MergeBuffer (MergeBuffer §1.1) | **`(mb_index, rob_idx, byte-key set from the
> reverse bank map, data)`** |"
> l.117 "byte *n* of the cflow's data → the bank/bankaddr position → **the uop's `mb_index` slot** byte key"

`mb_index` is an input to three of this block's outputs *and* to the generation-time entry write the LRQ
demands — LRQ §1.1 l.37 lists `mb_link` in the `generation_alloc` payload (caller: "LoadUnit/Vector-LDU coalesce
stage (LoadUnit §3.1a #3)") and LRQ §2 l.81 defines it as `{mb_index, bank_map}`. But the slot id is created by
VectorLSQ's dispatch-time `alloc_slot` return (MB §1.1 l.34/44) and lives on VectorLSQ's record and the MB slot;
the `vec_exec_context(tid, mb_index, …)` call that could carry it is fired by the **parent's W2a row**, not into
this block (MB §0 l.20 "not by LoadUnit"; VectorLSQ §1.2 l.56). No port, §1.3 read, or §2 field in this file
gets `mb_index` to the coalesce stage — yet the stage must write it at birth, *before* any scatter happens.
Circular and unhoused: the producer of the value is the consumer of it.
*Fix:* carry `mb_index` on the same vector-uop handoff as LD-03 (or on the Block `VecLSQUop` read) and cite it at
§3.1a #3 (the `generation_alloc` payload) and §2's `state_coalesce` row.

**LD-05 — H — LSQv2_LoadUnit §2 (l.100, l.108), §1.2 (l.75), §3.5 (l.169), §3.6 (l.183) vs LRQ §3.1 (l.97) — ADR §11/§12 R3**
> l.108 "the cflow's durable state (**resolved address, replay, RAR registration, `stale`, `early_fired`**) lives
> on its **LRQ entry**."
> LRQ l.97 "The entry's birth writes `uop`, **`resolved_addr` (from the s1 translation** — VA + line PA + bank_map,
> §2), `rar_reg`, `mb_link` (vector), and the per-cause initial `blocking`"

The birth edge fires at **generation**, i.e. before this block's s1 translate result, before its s2 RAR
registration (`s2_l` l.100 keeps `{rar_alloc_id, raw_alloc_id, lrq_entry_id}` in the *pass*), and before the s2
probe hit that sets `early_fired` (l.104 "mirrored on the LRQ entry"). No output row in §1.2 writes any of those
three fields into the entry, and the s3 `enqueue` payload (l.75 `(cflow, cause, block_ref, tlb_hint_id)`) carries
none of them. So (a) LRQ §2/§3.1 assert a birth write that is causally impossible, and (b) the whole replay
design — which *departs* from `resolved_addr` (§1.1 l.60, §3.4 row 3 l.155) and from the entry's `rar_reg`
(persistence asserted in §3.5 "Registrations persist", §3.6 #7 "one RAR entry per pair") — has no edge that
could ever have put those values there. Ordering + unwireable interface on the ADR's headline load-side mechanism.
*Fix:* add the entry-update edge(s) to §1.2 and LRQ §1.1 — either one `record_pass(lrq_entry_id, {resolved_addr?,
rar_reg?, early_fired?, stale?})` call per pass at s1/s2, or fold the fields into the s3 `enqueue` payload — and
re-word LRQ §3.1's birth list to "the fields known at generation".

**LD-06 — H — LSQv2_LoadUnit §0 (l.16) and §1.1 (l.59) vs Block §3.5(a) l.307/l.310, LSQParentCL W2 l.52, VectorLSQ §1.1 l.47, Testbench l.59 — ADR §1 + M18 (Gate-2)**
> l.59 "| `execute_vec_load` | Issue router (W2) | **`(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN],
> vma_mask[VLEN], old_vd[VLEN])`** — Block §3.5(a) |"
> Block l.307 "`(tid, rob_idx, **uop_idx**, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])`"

The file quotes a Block signature it does not match: `uop_idx` (the M18 per-uop selector) is absent at *both*
sites, while the producer row (parent W2) adds it and states why — "D-1=B shares `rob_idx`, so without it neither
the `sta_issued` marking nor the `mb_index` join can name a uop mid-instruction" — and Block l.310 rules "any
`(tid, rob_idx)`-only payload in a sub-block spec is a defect to align". VectorLSQ, the Testbench driver and
VectorLSQ §6 `test_uop_record_key.py` all carry it. Consequence for this block specifically: `state_coalesce[tid]`
(l.106) holds "the active uop's operand set" with no per-uop key, so two sibling uops of one instruction sharing
`rob_idx` cannot be distinguished when both are issued in the same cycle (`VLoadPorts` > 1), and the
`mb_index`/`entry_id` join (LD-03/LD-04) has no selector. Note the ADR itself never lists `uop_idx` (§1's operand
set is the *address*-operand half), so the authority for the field is Block §3.5(a)/M18, not the ADR text.
*Fix:* add `uop_idx` at l.16 and l.59 and key `state_coalesce[tid]` by `uop_id`.

### M

**LD-07 — M — §1.2 (l.67–84, no row) vs §3.1a #3 (l.116), §1.3 (l.88) — ADR §12 R3**
> l.116 "**Each generated cflow allocates its LRQ entry AT GENERATION** (ADR 0043 §12 R3 …)"
> LRQ l.27 "the parent's **W6 row names the s2/s3 edge and must add the generation edge in its own pass**"

The birth call appears in prose (§0/§1.0/§1.3/§3.1a/§3.7) but **not** in the §1.2 CallerIfcCL output table, which
is the wire list; it also has no bound and no payload there, and the routing row (parent W6) does not name it
(LRQ admits this). An implementer building §1.2 + the parent verbatim produces a block that never allocates.
*Fix:* add `generation_alloc` to §1.2 (callee LRQ/W6, payload per LRQ §1.1 l.37, bound "1 aggregated call /
cycle, k ≤ LoadPorts") and flag the parent W6 row (→ §4).

**LD-08 — M — §1.0 rows 3–4 (l.49–50), §3.1a #3 (l.116), §2 (l.94/106) — ADR §12 R3 (`free_count ≥ k`, atomic combined prealloc)**
> l.49 "row 3 … **generation-gated by LRQ `free_count ≥ k`, I12 — and so is row 4's scalar source: … both sources
> hold together when the free list cannot cover this cycle's generation set**"

`k` is defined as "the cflows generating this cycle (≤ `LoadPorts`)", i.e. a *block-wide* quantity — but
arbitration is stated **per pipeline instance** ("Source arbitration (fixed priority … one pipeline instance, one
pass)", l.36), instances decide independently in the same cycle, and §2 declares no cross-instance generation
register and no owner of the single combined `generation_alloc` call. So the very race R3 was written to close
(two generators passing one poll, C1-4) is only *asserted* closed, not *structurally* closed: the spec does not
say who counts the cycle's set or which entity fires the one-call prealloc. Checkable at the stated site for the
vector source (the coalesce stage has the whole cflow set, §3.1a #2) but **not** for the mixed case (vector row 3
+ scalar row 4 in the same cycle, on different instances), and with `I5` glossed per-instance (LD-11) the
combined call is arguably illegal.
*Fix:* state a per-tid generation step that assembles the cycle's set from every instance + the coalesce stage,
holds all of it when `free_count < k`, and issues exactly one `generation_alloc` per cycle.

**LD-09 — M — §1.1 `execute_load` row (l.58) — ADR §12 R1 (apply sites "LoadUnit §1.1/§3.9")**
> l.58 "`lq_idx` = the uop's ONE VLQ entry (per-uop ledger); **`sq_snap` = a VSQ id (I17)**."

The ADR rules the definition of `sq_snap` to be applied at **two** LoadUnit sites; §3.9 carries the full form
(l.200 "sampled **BEFORE the instruction's own SQ/LQ halves reserve**") but §1.1 — the row where the field is
*received*, and the only place an implementer wires the payload — states only its type. The R1 amendment's whole
point (the pre-own-reserve boundary, and the anchor clause) is therefore one-hop-from-the-definition on the
input side. *Fix:* one clause at l.58: "`sq_snap` = the VSQ allocation frontier at the instruction's dispatch
position **before its own SQ/LQ halves reserve** (ADR §12 R1; §3.9) — an `aq`-load anchor excludes its own
placeholder."

**LD-10 — M — §3.10 (l.211) + §1.2 `has_stale` (l.84) vs §1.2's row set and §1.3 (l.88) — ADR §11/Q30**
> l.211 "On `tlbi_inv(tid)`: (i) every **in-flight pass** … (ii) **every LRQ entry of `tid`** that already carries a
> translation is marked stale — the durable mark"
> l.84 "the OR is over this block's **in-flight pass marks** AND the `tid`'s **LRQ entry marks**"

§3.10 makes this block the agent that marks the LRQ entries, and §1.2 makes this block's `has_stale` depend on
reading them, but §1.2 declares no LoadUnit→LRQ stale call and §1.3's read list carries only `free_count` from
the LRQ. The sibling has no receiving end either (LRQ §1.1's callee table has no `tlbi_inv` row, while LRQ §2/§3.6
assert the write). So ADR §11's durable-stale mechanism is port-less on both ends, and the actor is
mis-attributed here. (`[unverified: parent §1.2 W16 may fan `tlbi_inv` straight to the LRQ — see §4.]`)
*Fix:* if the parent fans W16 to both, re-word §3.10 (ii) to "the LRQ marks its own entries (parent W16)" and
list the LRQ stale-vector read in §1.3; otherwise add the call to §1.2. Route the missing LRQ callee row.

**LD-11 — M — §1.2 `enqueue` row (l.75) vs §3.4 rows 1/5 + cause-arbitration (l.153, l.157, l.163) vs LRQ §3.1 (l.104) — ADR §12 R3**
> l.75 "s3 — **exactly once per pass that reaches s3** (§3.4, hard assert)"
> l.163 "**Exactly one enqueue per replaying pass** is a hard assert"
> LRQ l.104 "**Every pass terminates here exactly once** (free or reuse)"

Three different scopes for the same hard assert, and the widest one is false on the file's own rows: row 1
("Drop silently: no marks, no signals, **no enqueues**") and row 5 (park, "Not an LRQ cause") both reach s3
without calling the port. The disagreement also leaves the killed pass's entry unassigned — the LoadUnit claims
"the LRQ entry frees with cause=killed" (l.153) while making no call, LRQ §3.1 expects the flushed return to
arrive and free, and LRQ §3.5 frees it from the W13 fan-out. Double-free/leak ambiguity on the birth/fate edge.
*Fix:* re-scope the assert to "exactly once per pass that **terminates** at s3 (row 2/3/6)", and state that a
row-1 kill frees via W13 `squash_cancel` with no `enqueue` call; mirror the wording at LRQ §3.1.

**LD-12 — M — §3.3 #1 (l.140) vs §0 (l.20) and §3.9 (l.206) — ADR §10 C-8 (NC/MMIO atomics fault, never drain-gate)**
> l.140 "else `aq_class ∧ ¬is_not_before(drain_frontier, sq_snap)` → verdict `C_ST`"
> l.20 "**NC/MMIO atomics FAULT (C-8, §3.9), never drain-gate.**"

An NC/MMIO atomic's load half is `aq_class` by construction (dispatch-marked from the frozen `is_atomic`,
§3.9), so the stated s2 rule drain-gates it — exactly what C-8 forbids. The gate is evaluated *after* s1, so
`memory_type` is available and the exemption is trivially expressible, but it is specced nowhere. Second half of
the same defect: C-8's `FaultInfo` has no producer — row 2's **condition** is "latched fault (s1; incl. the
fault-OR of §3.6 and the vector-unaligned raise)", and the C-8 fault (a self-generated predicate
`¬isCacheable(memory_type)`) appears only inside row 2's *fate* text, so the row can never be entered for it.
*Fix:* qualify the aq_class clause with `isCacheable(memory_type)` and add "the C-8 predicate latched at s1" to
row 2's condition (and to §3.2 as the latch site).

**LD-13 — M — §0 (l.25) + §3.1a #3(ii) (l.116) + §3.3 #1 (l.138) + §3.4 row 3 (l.155) — ADR §6a (per-uop gates)**
> l.116 "(ii) **the per-uop MDP/ordering gate (§3.3)** — the whole uop's cflow generation is held until the gate passes"
> l.138 "the gate is evaluated once per uop … **a scalar uop's single cflow is the same rule at cflow granularity**"

The gate has two irreconcilable homes. ADR §6a rules the hold at generation; this file also evaluates it at s2
(§1.0 s2 row; §3.3 title) and keeps `C_SO`/`C_ST`/`C_MA` in row 3's replay-cause set with LRQ wake rules — which
is only reachable if cflovs were already generated, i.e. only for scalars, whose generation *is* the s0 accept,
so "the same rule at cflow granularity" cannot hold for them. As written an implementer must choose: hold the
scalar at s0 (then three of the eight LRQ causes are dead) or let the vector replay (then the ADR's whole-uop
hold is violated). The two test rows encode the split silently (`test_generation_gates.py` l.251 vs
`test_ordering_gate.py` l.261).
*Fix:* state the asymmetry explicitly (vector = generation hold, and the s2 verdict is a defensive re-check that
can only fire for a regressed frontier — argue monotonicity; scalar = s2 verdict + LRQ cause) and re-word l.138.

**LD-14 — M — §3.1 #5 (l.125) + §1.0 s0 row (l.38) vs §3.1a #1–#2 (l.114–115) — ADR §7 ("the s0 alignment check gains a vector term")**
> l.125 "**Vector unaligned raises (the s0 alignment three-way's vector term — ADR 0043 §7):** a vector
> element/flow whose address is not naturally aligned to its EEW raises address-misaligned."

The raise is placed at s0, but by s0 a vector pass carries only the **cflow's byte set** (§3.1 #4), not per-flow
element addresses; the per-element/per-flow addresses (and hence the EEW-alignment predicate, and the `EEW`
itself, cf. LD-03) exist only inside the coalesce stage (§3.1a #1/#2), which never mentions the check.
"When does it fire / at what granularity does a partially-misaligned cflow fail" is therefore unanswerable from
this file (and the whole-uop vs whole-cflow blast radius is unstated).
*Fix:* put the predicate in §3.1a #1 (per flow, at address-computation time) and have §3.1 #5 report the latched
raise, or state that s0 re-computes the flow addresses of the cflow's byte set.

**LD-15 — M — §3.9 (l.206) vs §3.1 #1/#6 (l.121/126) — ADR §7/§10 C-9**
> l.206 "A **misaligned AMO/SC raises** `addr_misaligned` (C-9 — no fragment split, no second translate; the scalar
> §3.6 line-crossing path does not serve atomics)."

C-9's raise has no check site and is contradicted in the same breath by the in-line rule it must override: §3.1
#6 makes an in-line misaligned scalar access (including a 16 B-crossing 8 B atomic at a 4 B offset) "ONE cflow
natively … no second translate", and the s0 alignment three-way has only two scalar arms (aligned / misaligned
head) plus the vector term. Where the atomic case diverts to `FaultInfo(addr_misaligned)` — s0, and on what
operand (`size`? `is_amo_half`?) — is unstated.
*Fix:* add the atomic term to the §1.0 s0 three-way (`is_amo_half/is_sc ∧ ¬aligned_to_size ⇒ fault`) and cross-note it at §3.1 #6.

**LD-16 — M — §1.2 `dcache_load_pa_req` row (l.71) vs §3.1 #4 (l.124), §3.1a #2/#4 — ADR §1 ("one dcache beat per cflow")**
> l.71 "`LoadToDCacheReq(paddr, size, idx, is_frag1, memory_type)` (E3) — **one beat per cflow**"
> l.124 "the pass mechanics are the ordinary §3.1–§3.5 with the cflow's **byte set (not a per-flow `size`)**"

The request shape this block emits is the scalar E3 bundle: a contiguous `size` and an `is_frag1` flag that
means "the high side of a line-crossing scalar pair". A vector cflow's access is a **non-contiguous per-bank
byte set** (§3.1a #2, and the Testbench's own responder is specced as "cflow beats (VLEN-bank-parallel; [g-5]
beat-width flag carried)", l.99) — so the payload cannot express the read the cflow must perform, and the
returning beat's width is unrepresented. Missing parameter on a frozen-surface row.
*Fix:* extend the row (or cite an E3 addendum) with the cflow's byte-present/bank-map field + the [g-5] beat-width
flag, and say what `is_frag1` means for a cflow.

**LD-17 — M — §1.1 `execute_vec_load` row (l.59) — ADR §11 exec-context (M17)**
> l.59 "The `vec_exec_context(tid, mb_index, vma_mask, old_vd)` call **rides it** (B-4, Block §3.6)."

"Rides it" does not say *who* fires it, and this block is the one place in the family that omits the single-owner
disclaimer (VectorLSQ §1.1 l.47 and §3.2 l.102 both state it; MB §0 l.20 had to add LoadUnit by name to clear the
ambiguity). MB §6 `test_exec_context_producer.py` throws on a second producer, so this row is one careless
implementation away from a test failure.
*Fix:* append "— fired by the **parent's W2a** row, not by this block (M17)".

**LD-33 — M, borderline H — LSQv2_VirtualLoadQueue §3.5 (l.117) and §7 (l.184) — ADR §13 R5 (headline)**
> l.117 "the at-risk window is carried by LoadQueueRAW registration — an at-risk load stays registered in
> LoadQueueRAW until **all older store addresses are ready** (RAW §3 release condition)"
> l.184 "the at-risk window is carried by LoadQueueRAW registration (**RAW release = all older store addresses ready**)"

This is the *struck* release condition, stated live, unmarked, twice, and attributed to "RAW §3". ADR §13 R5
re-keyed RAW's registration AND release to the **visibility** condition precisely because "the addr-ready form
released registrations while an ORB-resident … older store was still invisible", and RAW §7 l.154 records exactly
that re-key. Graded M, not H, only because the section's conclusion (no VLQ-side commit-hold) survives the
stronger key; but the file teaches the pre-R5 mechanism to anyone wiring the VLQ↔RAW interaction.
*Fix:* re-word both to "until every older store is **visible** — (PSQ-resident ∧ RAW-check-complete) or drained
(ADR §13 R5; RAW §3.1 #1/§3.2 #1)".

**LD-18 — M — VLQ §1.1 `mark_committed` row (l.34) + §0 I5 (l.18) + LoadUnit §1.2 (l.76) — ADR §6a (per-uop mark), Block I5**
> l.34 "| `mark_committed` | **LoadUnit s3 (scalar, W5) / MergeBuffer (vector per-uop, W5)** | `(tid, marks: [(lq_idx, rob_idx)] ≤ LoadPorts + VLoadPorts)` | **1 call** |"

Two independent producers, one CalleeIfcCL interface, a "1 call"-per-cycle bound, and a list payload sized for
*both* sources' maxima — but no aggregation is stated anywhere in my files: the LoadUnit's row emits a
single-entry mark per completing instance (up to `LoadPorts` per cycle) and MergeBuffer §3 l.92 emits its own
list, both "W5". A scalar completing in the same cycle as a vector uop's bitmap-fill is a 2-call (or
1+LoadPorts-call) collision on a port that admits one. `[unverified: LSQParentCL §1.2 W5 may name the parent as
the merger — I could not re-read it after the mount failed.]`
*Fix:* state "the parent's W5 row merges both producers into ONE multi-entry call per cycle" at VLQ §1.1 and
mirror it on the LoadUnit row (or relax I5 for this port with a reason).

**LD-19 — M (clarity/consistency, flagged by the commit under test) — VLQ §1.1 l.34, §3.2 #2 l.86, §3.5 l.119 vs LoadUnit §3.5 l.167–173 — ADR §6a/§8 (load mirror of R1–R3)**
> VLQ l.86 "A **failing or parked uop** holds the entry open (the load's R2 analog — Block §6.4 step 3)."

"Park" is this set's technical name for the **LoadUnit s3 D-Cache wait** (LU §3.5, "row 5 park"), while the VLQ
uses "parked uop" for the R2/R3 **fault/vstart** park — a different mechanism with a different owner (the
MergeBuffer/commit path) and a different recovery (`vstart`-resume). The VLQ never defines the term and never
distinguishes it; the commit's claim that "the surviving 'parked uop holds its entry' referents are the R2/R3
fault-park, clearly distinguishable" does **not** hold for a reader of these two files: the same phrase appears
three times in the VLQ, once right next to a LoadUnit cross-reference, and LU §3.5's parked pass *also* holds
its VLQ entry open (it is not marked), so both readings are true and the reader cannot separate them.
*Fix:* rename the VLQ's to "fault-parked / `vstart`-held uop" with a one-clause gloss "(the R2/R3 park — not the
LoadUnit §3.5 D-Cache park)" and use it consistently at all three sites.

**LD-20 — M — LU §1.3 (l.88) — ADR §13 R5 (dead read left behind by the strike)**
> l.88 "**the `visibility` VSQ-id frontier — now the RAW registration/release key only (RAW §3.1 #1/§3.2 #1), NOT a
> load-completion gate**"

Correct as a note, but the strike left this block with a *declared read of a frontier it no longer compares*:
after R5 the comparison lives in RAW (fed by the entry's `sq_snap` on the `register` payload), and no section of
this spec consumes `visibility`. Either the read is unnecessary (delete, keeping only the note) or a consumer is
unwritten — and the difference matters for the parent's publication table.
*Fix:* drop `visibility` from §1.3's read list (keep the note), or name the site that uses it.

### L

**LD-21 — L — VLQ §1.1 (l.34) and §3.2 #2 (l.86) — wrong-section citation.** Both anchor "A failing or parked uop
holds its entry open (the load's R2 analog)" to "**Block §6.4 step 3**"; Block §6.4 step 3 is the
LRQ-at-generation / no-visibility-gate step (l.452), and VLQ §3.5 l.119 correctly cites the same fact to
"Block §6.1 step 6". Two citations, one of them wrong, for one ruling. *Fix:* point both at §6.1 step 6 (and
§6.4 step 4 for the completion mark).

**LD-22 — L — LU §3.9 (l.199–206) + §3.1 #2 (l.122) — undefined field domain.** `is_amo_half` is the key for both
the `atom_w` translate command and the `amo_old_value` hook, but the file never says whether LR (and SC) load
halves set it. C-10 rules `atom_w` "for **non-LR** atomics" and §3.9's own bullets treat `is_lr` and
`is_amo_half` as disjoint, yet the AMO-DRAIN scope is "AMO+LR+SC", so the boundary is load-bearing and
unstated (an LR with `is_amo_half` would translate with the wrong class *and* fire the RMW hook).
*Fix:* one clause defining `is_amo_half` = AMO/SC load half, explicitly not LR.

**LD-23 — L — LU §3.4 row 6 (l.158) — typo/undefined term.** "the repair is the **RAW nuke** — **square** from this
load inclusive" where the set's term is *squash* (ADR §11 "inclusive-squash anchor law"). `[the CONTEXT glossary
could not be re-grepped after the mount failure — if "square" is a recorded term, this degrades to no-op.]`
*Fix:* "squash from this load inclusive".

**LD-24 — L — LU §3.10 (l.211) — garbled self-reference.** "StoreUnit §1.2's `has_stale` is pipeline-passes-only,
with the entry marks aggregating at the PSQ — **the load side's analog of the load-side LRQ**." The doubling
makes the sentence unparseable exactly where the two-sided aggregation is being pinned.
*Fix:* "— this block's `has_stale` is the load-side analog, with the entry marks aggregating at the load-side LRQ."

**LD-25 — L — LU §0 header (l.9) — carried-ADR list incomplete.** It names "§1/§6a/§10/§11 … §13 R5" but omits
**§12**, although §12 R1 (`sq_snap`, l.23) and §12 R3 (generation allocation, l.25) are the two rulings that
drive the spec's interface table. *Fix:* add §12 R1/R3 to the list.

**LD-26 — L — LU naming drift on the replay address.** §0 l.16 and §1.1 l.60 say the stored resolved address is
"(line + bank map)", §1.2 l.69 says "the LRQ entry's stored **vaddr**", §3.4 row 6 l.158 says "stored **VA**",
while LRQ §0 l.28/§2 l.80 rule the field to be the composite **VA + line PA + bank_map** and make the VA half
load-bearing for re-translation (M3). No contradiction, but the composite is never stated here, so the row-6/§3.10
"stored VA" reads as a second field. *Fix:* one gloss at §0/§1.1 ("`resolved_addr` = VA + line PA + bank_map — the
re-translate departs from the VA half") and reuse the term.

**LD-27 — L — VLQ §7 (l.184) — misleading retirement note.** "The bit, **`sq_snap`**, and `state_sq_oldest_unscanned`
LQ-side consumers are retired with LQCoreCL." `sq_snap` is emphatically live (LoadUnit §1.1 payload, LRQ §2
`entries[].uop`, and the C_ST/C_MA/AMO-DRAIN/RAW keys); the intended subject is only its *LQ-side consumers*.
*Fix:* "the LQ-side consumers of the bit, of `sq_snap`, and of `state_sq_oldest_unscanned` are retired (`sq_snap`
itself survives — LoadUnit §1.1/§3.9)."

**LD-28 — L — VLQ §0 (l.14) — naming-sweep residue.** The struck text says "the per-flow range reservation
(`num_ls_elem` consecutive entries)" while ADR §7a's sweep renames the field family to `nsLsElem`/`psLsElem`
(correctly used one line later at l.16). *Fix:* write `nsLsElem` (or "(v1 `numLsElem`/`num_ls_elem`)").

**LD-29 — L — VLQ §1.1 (l.35) — live prose inside a struck row.** The `~~mark_range_committed~~` cell carries the
whole cross-family status note ("**LANDED** … the residual is only MB §1.2's payload tuple …"), which survives
the strike and duplicates §8 l.191. Struck cells should hold only the strike + supersession note.
*Fix:* move the status to §8 and leave the row struck.

**LD-30 — L — VLQ §1.1/§8 — possibly stale "residual" claim [unverified].** Both sites assert MergeBuffer §1.2's
mark tuple "must gain the `lq_idx`" and that the edit "is being fixed in the V family's pass", while MB §1.1
l.44 already carries `entry_id` = the VLQ entry on `alloc_slot` and MB §3 l.92 already fires
`(tid, [(lq_idx, rob_idx)])`. If MB §1.2's producer row now shows the pair, this note is stale and should be
struck (the mount failed before I could read that row). *Fix:* verify against MB §1.2 and either strike the
residual or name the exact field still missing.

**LD-31 — L — LU §1.1 (l.61) — table-category slip.** `amo_pending` is listed under **CalleeIfcCL** whose §1
preamble declares that every input "buffer[s] into `pending_*` (Layer 1)", yet its Bound column says
"combinational read"; the redirect row below it (l.63) handles the same case with an explicit "Not a call".
*Fix:* add "(combinational read of Block §3.6's table — not a call)" as on l.63, or move it to §1.3.

**LD-32 — L — LU §3.10/§2 (l.99, l.105, l.211) — epoch carried, consumer unstated.** The s1 outcome tuple stores
`epoch` and §0 l.21 promises "a re-issue can never consume the pre-invalidation result", but no section says
what this block compares the stamp against (the request's latched epoch? the probe's own guarantee per
Block §3.3?). `[unverified: Block §6.7 / the DTLBProbeCL E2 addendum may own the check, in which case this file
should say so in one clause.]` *Fix:* name the checker, or state "the probe guarantees post-invalidation results;
the epoch is carried for assertion only".

---

## 3. Self-containment & clarity

**LoadUnit.** Structurally the strongest file in the set for the cflow era: the §1.0 stage contract is a table an
implementer can code against, the §3.4 decision table is exhaustive with a stated priority and a stated cause
arbitration order, and the struck/superseded material is always *in place* with the reason. It is **not**
buildable as written, for one reason that recurs: everything the *vector* path needs beyond the four address
operands is missing a home — the uop-control bundle (LD-03), the merge-buffer handle (LD-04), the per-uop
selector to index either (LD-06), the entry-write edge that makes replay work (LD-05), and the request/tag
fields that make a multi-cflow uop unambiguous (LD-01, LD-16). The scalar path is buildable. Terminology is
otherwise tight; the two soft spots are "park" (two mechanisms, one word — LD-19 from the VLQ side) and the
replay-address naming (LD-26). Length is not the problem: the repeated restatements of the R5 strike (7 sites)
are defensive but each adds a fact, and one of them (§1.3) outlived its consumer (LD-20).

**VLQ.** Highly self-contained and honest about its own simplicity ("stores no data and judges no violations"):
every port has caller, payload, bound, and semantics; §4.1's intra-pass order discharges each same-cycle hazard
by name; §3.5 item 2 states its own assumption (mark-vs-retire visibility) rather than hiding it, and correctly
routes the ROB-side half of that assumption to the Commit block instead of claiming it. Two real gaps for a
builder: the `mark_committed` call-count (LD-18) and the "parked uop" term it leans on without definition
(LD-19). Its supersession hygiene is exemplary (four in-place strikes, each with the ADR section).

**Where an implementer would stop and ask:** LD-01/03/04/05 (vector wiring), LD-02 (the nuke-replay source),
LD-11 (who frees a killed entry), LD-18 (two producers, one call).

---

## 4. Cross-spec issues to route

1. **→ LRQ (LoadQueueReplay) §2/§3.1 vs §12 R3 (H, sibling-owned).** LRQ §3.1 l.97 has `generation_alloc`'s birth
   write `resolved_addr` "(**from the s1 translation**)", which is causally impossible at generation, and LRQ
   §2 l.91 asserts the same fields are "written at `generation_alloc`". Pairs with my **LD-05**; one ruling fixes
   both ends.
2. **→ LRQ §1.1: no `tlb_inv` callee row** although §2 l.87 and §3.6 l.147 assign the durable stale write to it
   (my **LD-10**). Confirm the parent W16 fan-out; if the parent routes it, LRQ needs the row and LoadUnit needs
   the actor fixed.
3. **→ LSQParentCL §1.2 W6 / W5 / W16.** W6 does not yet name the generation edge (LRQ §0 l.27 concedes it
   "must add the generation edge in its own pass") — my **LD-07**; W5 must say whether it merges the scalar +
   MergeBuffer `mark_committed` producers into one call — **LD-18**; W16 must name every `tlbi_inv` receiver —
   **LD-10**.
4. **→ ADR/grill gate: response tag under cflows (LD-01).** ADR 0043 never revisited ADR 0022's
   `[is_sq][is_frag1][idx=lq_idx]`; per §6a's own uop-granular `lq_idx` the tag cannot route per-cflow
   responses. Needs a ruling (tag→LRQ slot, or a cflow discriminator), and a Block §3.3/E3 amendment if the
   `LoadToDCacheReq` shape also carries byte-set/beat-width (**LD-16**, and the TB's [g-5] flag).
5. **→ ADR §13 R5 internal inconsistency (LD-02).** "replays from its LRQ entry's stored VA" vs "frees at
   completion"; 6 sites across LoadUnit + LRQ + their test tables. This is the R5 headline, so it should be
   patched in the ADR (or its ruling re-worded) before either spec edits it away.
6. **→ MergeBuffer / Block §3.5(a) / VectorLSQ: the vector uop's control handoff (LD-03, LD-04, LD-06).**
   Whoever owns the VectorLSQ→Vector-LDU edge must state the payload; `mb_index` + `uop_idx` + the
   participation set (`vl/vstart/vl_eff/mode/EEW/nf`) + the ordering marks all arrive from there. MB §0 l.20's
   "not by LoadUnit" (M17) currently papers over the fact that LoadUnit has no input for the same values.
7. **→ RAW §3.2 (my LD-33, VLQ side).** The two VLQ sentences cite "RAW §3" for a release condition that RAW §7
   l.154 records as *re-keyed*. Fix in VLQ; no change needed in RAW.
8. **→ Block §6.1/§6.4 citation drift (LD-21).** The "failing/parked uop holds the VLQ entry open" fact should
   have one canonical Block home; §6.4 step 3 is the wrong one.
9. **→ StoreSet/parent: `ss_dep` for vector uops.** LoadUnit §3.3 asserts the vector marks ride the `VecLSQUop`
   (LD-03); if StoreSet's dispatch prediction is instruction-PC-keyed for vectors (ADR §9), the per-uop mark's
   producer must be named somewhere in the family — currently nowhere is.
10. **→ MergeBuffer §1.2 [unverified].** Resolve whether the C1-6/M16 tuple edit landed (LD-30); if it did, the
    "residual" notes in VLQ §1.1/§8 and LoadUnit §1.2 l.76 all become stale and should be struck together.

---

## 5. Checked and clean (no finding)

**ADR §13 R5 in LoadUnit — fully faithful, and the best-translated ruling in my two files.** Verified by
exhaustive scan of `6b`, `visibility`, `I18`, `park`: the row-6b strike exists **in place** with the reason and
the replacement (l.159), a normative row-6 note repeats it (l.161), §0's header carries it (l.9), §1.3 re-scopes
the frontier (l.88), §3.5 states the park's *retained* scope in its own "Scope" paragraph (l.171), §5 records it
as a divergence (l.237), §6's `test_visibility_gate.py` is explicitly RE-SCOPED to pin the replacement (l.263),
and §7 lists it as a do-not-re-introduce strike (l.276). **No live reference to the visibility completion gate
survives anywhere in either file.** (The only residue is the dead read, LD-20.)

**Row 5 / §3.5 (the D-Cache park) intact** and unchanged in mechanism, including the RAW-registration-persists
rule, the `data_invalid`/`incomplete`/`cbo_blocked` exit into row 3, the one-instance structural cost, and the
`C_DM` fallback (l.167–173) — matching ADR §13's "the park stays for the D-Cache wait".

**The "completed-ahead load repaired by the nuke" path is stated on the load side** (row 6 l.158, §3.5 l.171) and
matches RAW §0 l.20/PSQ §3.4's promotion-time fire — the *address source* is the defect (LD-02), not the path.

**§12 R3, all four statements, at the mandated sites** (s3-enqueue-is-replay-only, hard-raise-moves-to-generation,
`free_count ≥ k`, atomic combined prealloc) — see the matrix; the misses are wiring, not the ruling.

**§6a load-side redesign, item by item**: per-UOP ledger (LU §1.1 l.58 "the uop's ONE VLQ entry"; VLQ throughout),
per-uop mark replacing range marking (LU §1.2 l.76; VLQ §1.1/§3.2), every-cflow-allocates-at-generation +
out-of-order free + replay-reuse-with-cause + RAR-rides-the-entry (LU §0 l.25, §3.6 #7, §3.7), scalar uniformity
("1 flow = 1 cflow = 1 entry") asserted at four consistent sites (l.50, 75, 116, LRQ §3.1), LRQ-full stalls
generation with the no-cycle argument reproduced verbatim (l.25), no load-side NSQ/ORB, `LRQSize` independence
(VLQ l.20), masked-off flows generate neither cflow nor entry (l.114). **No per-flow range text survives as
normative in either file.**

**§10/§12 R1's AMO-DRAIN proof** (l.200–203): the two preconditions are stated as preconditions (drained ⇒ not a
forwarding candidate; own SQ half outside the window by the boundary, "not by a self-skip field"), I16/`pair_vsq_ref`
correctly demoted to the general same-instruction rule, the anchor and ordinary-load clauses present. Verified
against Block §6.3's parallel statement — no drift.

**Replay after the RMW hook fired** (explicitly asked): within one entry residency a double fire is impossible —
the hook is tied to *final completion* (row 6, §1.2 l.83), row 3's replay path fires no hook, and the gate
frontier (`drain`) is monotone so a passed gate cannot re-block; a *post-completion* squash destroys the pair and
re-dispatch yields a fresh `sq_phys_idx`, with ADR §10's `amo_rec[…, fired]` bit as the store-side guard. LoadUnit
states the discipline once per pair; nothing further is required here. No finding.

**§11 TLBI pass-housing (the "no unhoused pipeline passes" claim) — verified true** for every s0–s3 pass,
including the misaligned high side (row 1, which shares the pair's single entry, §3.6 #4) and the parked pass
(§3.5 l.169); marking is tid-granular, so one stale bit per entry cannot alias the pair's two translations.
Epoch stamping is present at §0/§1.0/§2/§3.2/§3.10 (the *check* site is the open question, LD-32).

**§11 `fu_early_complete` compensation (SG-6/Q36)** — all five sub-rules present and mutually consistent
(l.22, 104, 131, 153, 155, 157, 192–195), including "NC cflows never probe" (l.131/195) and "replay keeps the bit
SET" — matching LRQ §3.7 verbatim.

**C-10 / C-8 scope, C-9's "no second translate" claim, and the ADR §7 "vector unaligned raises" posture** —
present at every claimed site (placement only: LD-14/LD-15). **I11 / no Uncache queue / no MMIO ordering** (l.20,
236) consistent with LRQ §0's "no `C_UNCACHE`".

**§6a "MergeBuffer unchanged in shape"; per-uop `create_vec_load` (Q40)** — correctly disowned by this block
("LoadUnit just feeds bytes", l.27/117/241) and consistent with MB §3; the vector cflow's s3 calls no
`mark_committed` (l.76/188) which matches VLQ §1.1's producer split.

**VLQ internals**: extended-counter pointer discipline and the mod-size slot mapping (§1); the all-or-nothing
admission against a *registered* `free_count_reg` and the FL-2 next-edge free (§3.1/§3.3/§4.1 order 5);
cancel-before-scan and the same-cycle mark drop (§3.2 #1/§3.3/§4.1) — each hazard is closed by an explicitly
ordered pass, and §3.5's retire-watermark assert states its own assumption (mark visible one edge after the
call) and correctly routes the ROB half of it to Commit rather than claiming it; `ld_wb_ptr`'s semantics are
stated once and consumed identically by RAR and LRQ (§1.2, LRQ §1.2 l.51, LRQ §3.2 `C_RAR` row); the
`pop_by_retire_pos` compatibility sink's "frees nothing" is confirmed against Block §6.1 step 6 and re-asserted in
§6's test row; `commit_loads`/seqnum ban respected (§3.5 item 3). No double-alloc or double-free reachable in
the §4.1 order.

**Interface agreement (verified on both ends, no finding)**: `enqueue` payload (LU l.75 ↔ LRQ §1.1 l.36); the
`C_ST`/`C_MA` VSQ-id keys and `block_ref` for `C_ST` = `uop.sq_snap` (LU l.140 ↔ LRQ §2 l.84/§3.2 l.125);
`st_data_ready_vec` retirement (LU l.88/141 ↔ LRQ §0 l.25/§1.2 l.49 ↔ Block §3.6 l.325); `sq_empty` ownership
(LU l.88's explicit non-read ↔ LRQ §1.2 l.54, M5); the 8-cause set and its priority (LU l.163 ↔ LRQ §0 l.23);
`set_reservation`/`amo_old_value` producers (LU §1.2 ↔ StoreUnit §1.2 consume side); one-RAR-entry-per-pair
(LU §3.6 #7 ↔ RAR §0 as quoted); the `mark_committed` key form `(lq_idx, rob_idx)` on the VLQ/LoadUnit/MB side
(C1-6); `execute_vec_load`'s fan-out to *both* VectorLSQ and LoadUnit accept (parent W2 l.52) — the arity is the
only disagreement (LD-06).

**Explicitly not claimed** (see §0's limitation list): parent W5/W6/W16 routing, Block §2 parameter spellings
(`LoadInsertPorts`, `VLoadPorts`, `MbFreeCount`) and §2.6's bounds, MB §1.2's mark tuple, Block §6.7's epoch
ownership, and `store_addr_writeback`'s bound (a RAW/PSQ-side item: PSQ §1 l.116 still calls RAW's row "the RAW
spec's bound to fix" while RAW §1.1 l.40 now reads "≤ `MaxFlowNum` per call … H10/C1-9 aligned" — that looks like
a stale claim in the *PSQ* file, and it is outside my two).
