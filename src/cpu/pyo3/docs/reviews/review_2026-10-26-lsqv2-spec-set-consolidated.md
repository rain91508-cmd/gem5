# LSQv2 Spec Set — Consolidated Independent Review

- **Date:** 2026-10-26
- **Scope:** `docs/block_spec_cl/LSQv2_Block_Spec.md` + the 14 companion specs (Parent, LQSupport, VLQ, RAR, RAW, LRQ, VSQ, PSQ, LoadUnit, StoreUnit, VectorLSQ, MergeBuffer, StoreSetCL, TestbenchInjection). ADR-0043 (including §14–§20) was read only to check whether authority citations resolve and to check the set's self-containment claim.
- **Method:** full read of all 15 specs in the main agent, plus targeted cross-file greps for deleted concepts, width names, and duplicated rules. No sub-agents were used. No other reviewer's report was opened or read; the review is independent by construction.
- **Not done:** the CL model was not run and no tests were executed. Findings are text-level: contradictions, missing transports, undefined terms, duplicated/drifted rules, and unstated parameters.

**Verdict.** This is an unusually detailed and self-aware spec set. It has real strengths: explicit invariants, a disciplined attempt at single-home definitions, exhaustive edge-case treatment (pre-STA stores, zero-participation uops, ORB/NSQ, barrier placeholders, TLB/Nack retries, AMO/SC), and a traceable ruling history.

However, the set is **not yet a consistent, self-contained, logically coherent implementation contract**. The dominant failure mode is **split-brain specification**: a rule is declared to have one home, then restated in six to twelve places, and the copies drift. Several of those drifts are no longer editorial — they change behaviour (credit conservation, age-key comparison, pre-STA holds, VRF write ownership, AMO data flow). A second failure mode is **deleted-concept leakage**: `ls_insts[]`, `is_frag1` as a line index, enqueue-pointer rollback, `early_fired` on the LRQ entry, and the `VLen/EEW` vstart form survive in live text long after their deletion rulings.

A consolidated "fix the last mile" pass is needed before the set should be treated as an implementation baseline. The highest-value work is not adding more detail; it is deleting restatements, restoring missing carriers, and choosing one side of the remaining either/or contradictions.

---

## 1. Severity summary

| ID | Severity | Area | Finding |
|---|---|---|---|
| A1 | Critical | Age keys / widths | The set disagrees on whether the allocation return is the full `+2` age key or the `n`-bit slot index; the age compares need the former, and no carrier for the high bits is declared. |
| A2 | Critical | Credits | The pre-STA cancel credit return is said to pay on the VSQ FREE/DEALLOC edge, but that edge is not routed to the PSQ. |
| A3 | High | Deleted concept | `ls_insts[]` is declared eliminated by SQ-Q19 but remains live in at least seven files, including an admission term. |
| A4 | High | Vector completion | `create_vec_load.data` has no defined producer after the gather was removed; the completion queue record does not carry it. |
| A5 | High | Ordering / liveness gate | The liveness gate is applied to `sq_snap`, which is a frontier snapshot, not an entry id; this can release `C_ST`/RAW waits early. |
| A6 | High | PSQ state | `has_exception` and `sc_state` have no admission-edge clear, violating the set's own I20 and allowing stale state on a recycled slot. |
| A7 | High | AMO | PSQ §0 still states the superseded C-3 "STD accept writes no slot" rule, contradicting C-C21 and the rest of the AMO path. |
| A8 | High | Retire frontier | PSQ §3.8 defines "with store bytes" as "has a link list", which would exclude a pre-STA store and re-open the M1 hole. |
| A9 | High | VRF write ownership | LoadUnit says it performs no VRF write (MB is sole writer); LoadUnit §3.4/§3.7 say the vector cflow performs the partial write. |
| A10 | High | Cross-line store pipeline | "One STA pass, two translates across cycles, no second pass, no holding register" has no defined mechanism. |
| A11 | High/Medium | Frontier definition | `data_ready` is repeatedly cited to PSQ §3.8, but PSQ §3.8 contains no `data_ready` definition. |
| A12 | Medium/High | Credits | `reserve_credits` is `≤ 2` pairs in PSQ §1.1 and `≤ StoreInsertPorts` in PSQ §3.0. |
| B1 | Medium/High | D-Cache routing | Parent W11 routes D-Cache load responses by `idx`/`is_frag1`, omitting `cflow_hint` and contradicting G-41. |
| B2 | Medium | Translate routing | PSQ §3.7 says in-flight translate responses are discarded "by `idx`"; translate responses match by `tlb_hint`. |
| B3 | Medium | Parent state | The two field lists for `state_pending_lq` disagree (`force_virt` present in §2, absent in §3.7 #1). |
| B4 | Medium | Naming / formula | VSQ uses deprecated `VsIdxW` normatively and still has `VLEN/EEW` vstart sites after the SEW correction. |
| B5 | Medium | Predicate form | VLQ §3.5 and VSQ §3.3b still describe the old half-range/`2·Size` predicate, which Block §0 forbids. |
| B6 | Medium | Stale text | Residual live text: LRQ `early_fired`, VLQ "cycle 3 report", Block §4 "gather stage", Block §8 `LsInstEntries`. |
| B7 | Medium | Testbench | `test_scalar_stub.py` still asserts two distinguishable `(idx, is_frag1)` translations, superseded by G-31/C-C23. |
| B8 | Medium | Partitioning | StoreSetCL's per-thread `storeList` cites a Parent §5 sentence that no longer exists and is not in the SQ partitioning table. |
| B9 | Medium | Barrier clauses | `drain`/`retire_ready` barrier clauses exist at Parent §3.4 but not in their claimed definition home, PSQ §3.8. |
| B10 | Medium | `rob_idx` age | Several squash/order tests use `is_not_before` on `rob_idx`, but no ROB index width/modulus/space is defined. |
| B11 | Medium | Ambiguity | The `visibility` sentence in PSQ §3.8 has an ambiguous `(a) ∨ (b) ∧ ¬drained` precedence. |
| B12 | Low/Medium | Dead state | RAR/RAW store `uop_idx`/`lrq_idx`/`rob_idx` payload/state fields have no functional reader; RAR's `data_valid` fold never fires. |
| B13 | Low | Formatting | PSQ §6 test table has a malformed row split at "never fo" / "\|rwards". |
| C1 | Medium | Redundancy | VectorLSQ is effectively vestigial; it computes no cflows, holds no record, and only latches an iq idx. |
| C2 | Medium | Redundancy | The VLQ `dst_initialised` copy duplicates MergeBuffer state with no VLQ functional reader. |
| C3 | Medium | Redundancy | Four per-uop dispatch records overlap (IQ entry, parent pending table, VectorLSQ latch, LoadUnit `state_coalesce`). |
| C4 | Medium | Redundancy | PSQ has four parallel per-uop credit/arrival ledgers that could be one record. |
| C5 | Medium | Redundancy | Block §7 duplicates sub-block §6 test obligations; Block §8 duplicates the ADR ruling tables. |
| C6 | Medium | Duplication | R1-amended, `is_frag1`, cross-line stores, zero-participation, ORB sizing, and credit arithmetic are each restated in 5–15 places and have already drifted. |
| C7 | Low | Redundancy | RAR `rar_p0[]` and RAW `nuke_pipe.p0[]` re-implement the same "staged, never dropped" primitive. |
| D1 | Medium | Clarity | Heavy inline amendment archaeology (148–166 struck-text markers in the two largest files) makes normative text hard to read. |
| D2 | Medium | Self-containment | The "self-contained" claim excludes ADR-0043/§20 and six neighbour block specs that the set depends on. |
| D3 | Medium | Authority | The precedence chain is ambiguous between plan-set, spec-set, Block/sub-block, and ADR §14–§20. |
| D4 | Medium | Naming | Acknowledged aliases (`sq_idx`/`sq_phys_idx`/`vsq_id`, `sq_snap`/`vsq_snap`, `VsIdxW`/`SQIdxW`/`VSQIdW`, `LQIdxW`/`LQIdW`, `cflow_hint`/`tlb_hint`, etc.) remain in normative text. |
| D5 | Low | Status | Every "Open Items" section is fully closed; the set has no visible open-issue register. |
| D6 | Medium | Parameters | `P0Slots`, `state_completion_q`, `cflow_return_beat/fault` bounds, and `iq_completion_port_width` are local/unsized/"assumed", despite Block §2's single-source rule. |
| D7 | Medium | Single-home claim | The set repeatedly claims one home but restates the rule; several "single homes" are missing or contradicted. |
| D8 | Low | Terminology | "Scaled-down configuration" vs "scaled tiers" (VLEN 256/512) is ambiguous. |
| D9 | Low | Capacity proof | The early-STD data-only park's "allocation cannot fail" claim does not state the peak-slot argument. |

---

## 2. Blocking findings (consistency, correctness, implementability)

### A1 — The age-key extension bits have no carrier

**Evidence.**
- Block §2 defines `LQIdxW = IdxW(VLQSize)` as the VLQ slot index, and `LQIdW = IdxW(VLQSize) + 2` as the load age key (`Block:146–147`). It defines `SQIdxW = IdxW(VSQSize)` as the "VSQ entry id" with `n` bits, and `VSQIdW = n + 2` as the store age key (`Block:148–150`).
- Block §0's `VSQ id` row, by contrast, calls the VSQ id the age key with width `VSQIdW` and says `VsIdxW`/`SQIdxW` are only its low `n` slot-index bits (`Block:48`). So the store side already contains two definitions: the full-id definition in §0 and the `n`-bit "entry id" definition in §2.
- VLQ §1 then says the opposite of a full-width return: "`LQIdxW` (the slot index — the width every returned `lq_idx` carries)" (`VLQ:31`). `enq_alloc` returns those ids (`VLQ:37`). This is a direct contradiction with RAR's claim that the same value is the `LQIdW` age key.
- RAR stores `entries[i].lq_idx` and declares it "the violation AGE key … at width `LQIdW`" (`RAR:78`), then compares it against `ld_wb_ptr` (`RAR:92`, `RAR:118`) and against the store age in RAW (`RAW:116`).
- MergeBuffer stores `entry_id` at `LQIdW` (`MB:75`) but receives it from `alloc_slot`/`execute_vec_load` as `lq_idx` (`MB:51–52`).
- Store side: `enq_alloc` returns "the VSQ id … and the age key for `sq_snap`" (`VSQ:40`), while `SQIdxW` is only `n` bits (`Block:148`). StoreSetCL stores `vsq_id` at `VSQIdW` (`StoreSetCL:71`), and PSQ keys all per-uop records on `vsq_id`.
- No file states that the returned `lq_idx` is the full age key, and no file says where the high `e = 2` bits would ride. For the store side, `Block:48` says the full id is `VSQIdW`-wide but `Block:148` says `SQIdxW` (n bits) is the "VSQ entry id" that `enq_alloc` returns; the two cannot both be the same returned value.

**Why it matters.**
Every ordering test in the set is a sign-of-subtraction compare over a wrapped key (`Block:73–74`). If the compared value is only the low `n` bits, the sign test aliases every ring wrap. The liveness gate cannot rescue it: a recycled slot is *allocated*, so the `allocated` bit does not distinguish a live old target from a new occupant. This affects RAR release, RAW registration/release, `C_RAR`, `C_RAW`, `C_ST`, `C_MA`, LRQ age selection, MergeBuffer sibling arbitration, and the `sq_snap` frontier. It is the single most load-bearing definition in the set.

**Recommendation.**
Choose one of two explicit forms and enforce it everywhere:
1. The allocation return is the **full age key** (`LQIdW`/`VSQIdW`), and `LQIdxW`/`SQIdxW` are used only to index the array (`ptr mod size`). Then `VLQ:31`, `VSQ:40`, and every "slot index" description must be corrected.
2. The return is the **slot index**, and a separate high-bits field travels on every payload that stores a comparable id. That requires new fields on `insert_*`, `execute_*`, `generation_alloc`, `forward_query`, `register`, LRQ entries, PSQ entries, and MergeBuffer slots — a much larger change.

Option 1 is clearly the intended reading; make it explicit at Block §2, VLQ §1/§1.1, VSQ §1/§1.1, and every consumer, and add a wrap-crossing test that compares two live ids at the full width.

---

### A2 — The pre-STA cancel credit return has no PSQ-side edge

**Evidence.**
- PSQ §3.7: for a not-yet-STA'd uop, the whole `nsLsElem` "PAYS on the VSQ's FREE/DEALLOC edge (the existing `free_store(tid, vsq_id)` row, W-8b), which under §20 G-42 fires at the VSQ entry's ASYNCHRONOUS physical free; the `nsLsElem_resv[(tid, vsq_id)]` record is read at that edge" (`PSQ:273`).
- Parent §3.2 order 8b declares the listener of that row as **StoreSetCL's `free_store(tid, vsq_id)`** (`Parent:181`). PSQ §1.1 describes 8b as a StoreSet listener and declares only W19 as a PSQ listener (`PSQ:55–57`).
- A pre-STA canceled uop has no PSQ entry and no drain pop, so `uop_drained` never fires for it (`VSQ:116`); its VSQ FREE/DEALLOC is the cancel's async free (`VSQ:117`).
- The PSQ's `redirect_clean` is a mark, not a free (`PSQ:53`, `PSQ:273`); the physical free is asynchronous.

**Why it matters.**
The pre-STA reservation is exactly the class `nsLsElem_resv` was introduced to make recoverable (PSQ §2/§3.0; ADR §20 M2). If no PSQ input observes the VSQ's free edge, the reservation is never returned and the conservation invariant is false for every squashed pre-STA store. This is a real leak, not a documentation issue.

**Recommendation.**
Add an explicit PSQ listener for the VSQ FREE/DEALLOC event (e.g., the parent's 8b fan-out to PSQ, or a PSQ-owned trigger on the cancel's async free) and state the exact event and amount in PSQ §3.7. Update Parent §3.2 order 8b's listener list, PSQ §1.1, and the testbench conservation counter. Alternatively, pay the pre-STA return at the `redirect_clean` mark and state that the mark is the return edge; either choice is implementable, but the current "pay on 8b" has no wire.

---

### A3 — `ls_insts[]` is eliminated but remains live in at least seven files

**Evidence of the elimination.**
- Block §2.2: "`ls_insts` is ELIMINATED, aligned with the IQ entry … the `ls_insts_free` admission conjunct is deleted with it" (`Block:219`).
- Block §0 `uop_id`: "the VectorLSQ per-uop state … rides the IQ entry instead" (`Block:49`).
- VectorLSQ header: "this block produces no record of its own" (`VectorLSQ:6`).

**Evidence of surviving live use.**
- Block §8: "the per-instruction `ls_insts[]`, §2.2, whose depth is the `LsInstEntries` row = `ceil((VectorLsIqSize + NSQSize)/2)`" (`Block:772`).
- VLQ §3.1 #1: "the load admission conjunction … additionally includes … the `ls_insts_free` term — Block §0 I1/§2.2, the per-INSTRUCTION record gate" (`VLQ:90`). This is an admission condition that no longer has a structure.
- VLQ §7: a zero-participation load leaks "the VectorLSQ instruction record (`ls_insts[]`, ADR §20)" (`VLQ:210`).
- LRQ §6 `test_enqueue_kinds.py`: "nothing here frees the VectorLSQ `ls_insts[]` instruction record (ADR §20), whose release … is VectorLSQ §3.2 #4's" (`LRQ:231`).
- LoadUnit §0: the `ls_insts[]` record "frees only at its last sibling's accept" (`LoadUnit:20`); §3.1a #4 repeats it (`LoadUnit:129`); §2 says its free edge is VectorLSQ §3.2 #4's (`LoadUnit:118`).
- StoreUnit §0: the `ls_insts[]` record "frees at the instruction's LAST uop's accept" (`StoreUnit:20`); §1.1 acknowledges SQ-Q19 but the same paragraph still uses the record as the lifetime argument (`StoreUnit:58`); §7 repeats it (`StoreUnit:288`).
- TestbenchInjection §0: "the `ls_insts[]` record slot is released there" (`TB:24`); §3 says the record "deliberately omits" the per-uop nsLsElem and is "freed only at the last sibling's accept" (`TB:84`, `TB:86`); §6 `test_empty_participation_uop.py` asserts the `ls_insts[]` record frees (`TB:189`).
- VectorLSQ itself still carries `ls_insts` in its history and in the "record" discussion (`VectorLSQ:6`, `12`, `51`, `82`, `113`, `154`).

**Why it matters.**
Two incompatible lifetimes are live: a record that must be freed at the last accept, and no record at all. The admission term `ls_insts_free` cannot be evaluated. Implementers will either add the deleted table (and a record-depth parameter that was deliberately deleted) or delete a free edge that other text says is needed.

**Recommendation.**
One sweep, one model: **no LSQ-side instruction record; the IQ entry holds `uopNum` and the per-uop dispatch→issue state, accessed via `cluster_id`/`iq_local_id`.** Replace "the instruction record" with "the IQ entry" at every site; delete `ls_insts_free`, `LsInstEntries`, and the "free at last accept" language (the IQ entry's lifetime is dispatch→last issue/accept, not an LSQ free). Fix Block §8's stale sizing row (`Block:772`) and the Testbench free assertions. Add a set-wide grep guard for `ls_insts`.

---

### A4 — `create_vec_load.data` is undefined after the gather removal

**Evidence.**
- MergeBuffer §1.2: "what its `data` member carries is Block §3.5(b)'s payload question — flagged for Block §3.5(a)/§3.5(b), not changed here" (`MB:62`).
- MergeBuffer §3.2 #3 (clean completion): the pending queue record is `{tid, rob_idx, uop_idx, entry_id, dest_vec_reg, fault_info, vl_new}` — no `data` (`MB:105`). The slot is released before the fire. Yet `create_vec_load(..., data, ...)` is the call that fires (`MB:62`).
- MergeBuffer §3.1 #2 and §3.2 #2: the destination is partially written on the arrival path; the completion is a "signal, not the data path" (`MB:94`, `MB:104`).
- Block §3.5(b) defines `data` as `VLEN` bits (`Block:445`), but the only detailed producer statement is for the arrival/initialisation path, not for the normal completion. For the below-`vstart` case it explicitly says `data` is not meaningful (`Block:445`).

**Why it matters.**
A completion bundle whose `data` field has no producer is not an interface contract. If WriteBack still performs an N+1 `rf_write` from `create_vec_load.data`, it can overwrite the partial writes the MergeBuffer already made; if it does not, then `data` is dead and should be removed. Either way, tests cannot assert a value.

**Recommendation.**
Decide and state at Block §3.5(b) and MergeBuffer §3.2 #3:
- **(a) Signal-only completion:** `data` is formally don't-care/zero, WriteBack does not write the vector destination, and the destination's value is the partial/initialisation writes. Remove `data` from the payload or mark it reserved.
- **(b) Assembled completion:** the completion queue record carries `data`, assembled before slot release or read from the VRF at fire. Then add the field and the read path, and state the write ordering.

Given the C-F03 "MergeBuffer is the sole writer" ruling, (a) is the more consistent choice.

---

### A5 — The liveness gate is applied to `sq_snap`, a frontier, not an entry id

**Evidence.**
- Block §0 defines `sq_snap` as "the VSQ allocation frontier at the instruction's dispatch position, taken BEFORE the instruction's own SQ/LQ halves reserve" (`Block:56`). It is a boundary value, not an allocated entry id.
- Block §0's Space row defines the liveness gate for *stored ids*: `block_ref`, `ss_dep.sq_idx`, and a registration (`Block:74`). It does not list `sq_snap`.
- RAW §3.2 #4: "`entries[i].sq_snap`'s target VSQ entry is no longer `allocated` — the registration releases instead of being compared" (`RAW:110`). RAW §3.3 P0 repeats the gate at the store query (`RAW:116`).
- LRQ §3.2 applies the gate to `C_ST`'s `block_ref`, "where it carries `uop.sq_snap`" (`LRQ:152`).
- LoadUnit §3.3 #1 applies the gate to the strict form `block_ref = sq_snap` and says "`sq_snap` names a VSQ entry too" (`LoadUnit:158`).

**Why it matters.**
Under the plain reading of "allocation frontier" (the next id to allocate), an ordinary load's `sq_snap` can equal the current VSQ tail, which has no allocated entry; for an `aq` load the own anchor/placeholder is at or after the snapshot. Reading `allocated` at that id and treating "not allocated" as a stale target would **release** the `C_ST`/RAW wait immediately. That is a correctness hole: a strictly-ordered load could issue before older stores drain, and a RAW registration could release before an older store is visible. If the intended snapshot is instead the *last-allocated* id, the spec must say so and prove that entry's liveness (including the no-store case).

**Recommendation.**
Restrict the liveness gate to *stored entry ids* (`block_ref` when it names a predicted/blocking entry, `ss_dep.sq_idx`, RAR's `lq_idx`). For `sq_snap`, either:
- exempt it (it is a frontier bound; the ring-distance bound is the protection), or
- define it as the last allocated id and prove that entry is live, and state the proof at Block §0.

Update RAW §3.2 #4/§3.3, LRQ §3.2, LoadUnit §3.3 #1, and Block §0's Space/I19 text. Add a test with an ordinary load whose `sq_snap` is the tail and an older invisible store: the wait must hold.

---

### A6 — PSQ `has_exception` and `sc_state` have no admission-edge clear

**Evidence.**
- Block §0 I20: every per-occupancy field is written or cleared at its admission/alloc edge; FREE/DEALLOC-clear is rejected (`Block:107`).
- PSQ §2: `addrValid` (`PSQ:140`), `dataValid` (`PSQ:142`), `no_valid_translation` (`PSQ:141`), `canWB` (`PSQ:147`), `in_flight` (`PSQ:149`), and `amo_state` (`PSQ:146`) each explicitly say "cleared at §3.1 `write_addr`'s allocation".
- `has_exception` (`PSQ:143`) has setters from `write_addr` and §3.9 only; no admission clear.
- `is_sc`/`sc_state` (`PSQ:144`) is set by `write_addr`/`write_data`; `is_sc` is written, but `sc_state` has no admission clear.

**Why it matters.**
A recycled PSQ slot can inherit `has_exception = 1`, so a perfectly valid new store drains as a no-op pop (silent store loss). A recycled slot can inherit `sc_state = success`, so a new SC entry may forward or resolve before its own `write_data`. This directly contradicts the spec's own clear-at-admission doctrine and its two-occupant tests elsewhere.

**Recommendation.**
Add "cleared at §3.1 `write_addr`'s allocation" to both rows, add two-occupant tests in `test_write_paths.py` and `test_sc.py`, and extend the I20 census. If either field is intentionally "set on every occupancy" (e.g., `has_exception` always written by `write_addr`), say so explicitly and prove it for the Nack/fault arms too.

---

### A7 — PSQ §0 still carries the superseded C-3 AMO rule

**Evidence.**
- PSQ §0: "STD accept for an `is_atomic` slot writes NO slot (C-3 — the RMW result is the only `write_data`)" (`PSQ:30`).
- PSQ §3.2 and §3.3 #3: the AMO has the **C-C21 two-write** form — STD accept writes `rs2` with `dataValid` held, and the resolution writes `f(old, rs2)` (`PSQ:178`, `PSQ:168–172`).
- Block §6.3 and LoadUnit §3.9 also state C-C21 (`Block:600`, `LoadUnit:226`).

**Why it matters.**
The RMW compute reads `rs2` from the PSQ entry's buffer; if the STD accept does not write it, the compute has no operand. This is a direct contradiction in the same file.

**Recommendation.**
Replace PSQ §0's C-3 sentence with the C-C21 two-write summary and a cross-reference to §3.2. Keep one AMO narrative.

---

### A8 — `retire_ready`'s "with store bytes" test is defined as a link list, re-opening M1

**Evidence.**
- PSQ §3.8 `retire_ready`: "the oldest VSQ entry that **carries store bytes (has a cflow link list — a zero-cflow placeholder is NOT a candidate)**" (`PSQ:285`).
- PSQ §3.8 later says the `data_ready`/`st_addr_ready`/`retire_ready` candidate sets use the **settled `psLsElem > 0`** reading (`PSQ:288`).
- Block §0 and Parent §3.4 use "(with store bytes)" and the settled `psLsElem > 0` reading (`Block:63–64`, `Parent:205`, `Parent:213`).

**Why it matters.**
A **pre-STA** store has no cflow link list. If the parenthetical is read literally, it is excluded from the candidate set, and the published `retire_ready` pointer "covers" it — exactly the M1 hole (a pre-STA store retires and a younger load completes on stale memory). The correctly stated rule is: a pre-STA entry is **not settled**, so it is a candidate and **holds**; a settled zero-participation entry is excluded. The link-list wording conflates "no cflows yet" with "no cflows ever".

**Recommendation.**
Define the candidate test as `live ∧ (¬settled ⇒ candidate, holds) ∧ (settled ∧ psLsElem > 0 ⇒ candidate) ∧ (settled ∧ psLsElem = 0 ⇒ excluded)`. Remove the "has a cflow link list" gloss from PSQ §3.8 and Parent §3.4; use the settled count. Add a pre-STA `retire_ready` hold test with a TLB-missing store.

---

### A9 — Vector VRF write ownership is contradictory

**Evidence.**
- LoadUnit §3.1a #4: "**This block performs no VRF write itself** — the architect's C-F03 option-(a) ruling … names the MergeBuffer the single writer of the VRF partial beats; this block routes, the MergeBuffer writes" (`LoadUnit:129`).
- LoadUnit §3.4 row 6: "vector → the **direct partial write** into the renamed destination via the reverse bank map / `mb_link`" (`LoadUnit:176`); §3.7 repeats "A completing cflow's return beat is a direct partial write into the renamed destination … **not** to `lsq_execute_resp`" (`LoadUnit:209`).
- MergeBuffer §3.1 #2 and the C-F03 note: "this block is the SOLE writer of the VRF partial beats — every completing cflow's beat lands its destination-register write through this §3.1 #2 path; no other block writes the VRF partial beats (the LoadUnit routes the beat to the MergeBuffer … it performs no VRF write itself)" (`MB:94`, `MB:96`).

**Why it matters.**
The two blocks disagree about who issues the write. If both write, the destination is written twice (possibly with different byte sets); if neither, the destination never receives the value. It also determines whether `dest_vec_reg` and the beat's byte keys terminate in LoadUnit or in the MergeBuffer.

**Recommendation.**
Keep the C-F03 ruling: **LoadUnit sends the beat; MergeBuffer writes the VRF.** Rewrite LoadUnit §3.4 row 6 and §3.7 as "the beat is sent to the MergeBuffer, which performs the partial write"; keep MergeBuffer §3.1 #2 as the sole writer. Add a single-writer assertion to the block tests.

---

### A10 — Cross-line scalar store: "one STA pass, two translates across cycles" has no mechanism

**Evidence.**
- StoreUnit §1.0 STA s0: "`translate_req` issue …" — one request per pass implied (`StoreUnit:39`).
- StoreUnit §3.1 #3: "a line-crossing scalar pass issues **both requests and collects both results ACROSS CYCLES** — not 'both at s1' … the pass issues one request per line, across cycles … no second pass and no holding register" (`StoreUnit:126`).
- StoreUnit §3.6 #2: "both line addresses are known at s0 … the two requests are two ordinary tags … `write_addr` calls at each line's result" (`StoreUnit:198`).
- StoreUnit §3.6's "settled" note: "the one STA pass issues both requests across cycles and collects their results as they return — no second pass, no holding state, nothing to re-inject" (`StoreUnit:204`).
- StoreUnit §4: "the pair's allocation completes when the later result lands" (`StoreUnit:235`).
- StoreUnit §3.7: "a uop OCCUPIES its STA pipeline for `psLsElem` cycles" (`StoreUnit:209`) — this is after s1, for `write_addr`, not for a second s0 translate.

**Why it matters.**
An STA pass is a two-stage pipeline (s0 request, s1 result). A second `translate_req` issued "across cycles" needs either (a) the pass to remain in s0 for two cycles (a holding register, which the text explicitly denies), (b) a second pass (which the text denies), or (c) a separate translate-request queue with a request identity carried to s1. None is specified. The claim also affects the `DTLBPorts = 7` census: two same-pass requesters vs two cross-cycle requesters.

**Recommendation.**
Specify one mechanism explicitly in StoreUnit §1.0/§3.6:
- a two-entry per-pass translate-request queue with a "pending line" bit and a second s0 iteration; or
- two STA passes with an explicit "high-line continuation" tag; or
- a sideband `translate_req` queue owned by the STA that survives the pass.

Then update the stage contract, timing row, and `DTLBPorts` census. If the intended mechanism is "the pass re-enters s0", say so and add the state and bound.

---

### A11 — `data_ready`'s claimed definition home is empty

**Evidence.**
- Block §0 `data_ready`: "defined … per PSQ §3.8" (`Block:64`).
- Parent §3.4 `data_ready_frontier`: "The frontier condition is PSQ §3.8's (cited, not restated here …)" (`Parent:205`).
- PSQ §3.8's normative bullets are `st_addr_ready`, `drain`, `retire_ready`, `visibility` only (`PSQ:283–286`). The section mentions `data_ready` in its preamble (`PSQ:277`) and in the frontier-walk paragraph (`PSQ:281`), but gives no definition row. The only definitional sentence is PSQ §1.2's summary: "the oldest VSQ entry with store bytes not yet fully `dataValid`" (`PSQ:64`).

**Why it matters.**
The fifth frontier is the wake key for `C_FF`; its exact terms (`sta_done`, settled escape, no barrier clause, object-level "with store bytes") are load-bearing. Citing a section that does not contain them is a self-containment failure.

**Recommendation.**
Add a full `data_ready` bullet at PSQ §3.8 (oldest VSQ entry with store bytes, `sta_done` ∧ not fully `dataValid`; PSQ produces the per-entry `dataValid`; settled escape; no barrier clause; the parent publishes it), or change all citations to PSQ §1.2/Block §3.6. Add a cross-check that every "Definition: PSQ §3.8" site has a matching bullet.

---

### A12 — `reserve_credits`'s payload width is contradictory

**Evidence.**
- PSQ §1.1: `(tid, [(vsq_id, nsLsElem)] ≤ 2)` — "ONE VEC CALL per cycle, up to 2 pairs" (`PSQ:47`).
- PSQ §3.0: `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` (`PSQ:160`).
- Parent W1f: `≤ 2` pairs (`Parent:71`); Block §7 G-27's test uses two calls across cycles, each ≤2 pairs (`Block:659`).

**Why it matters.**
A `≤ StoreInsertPorts` (4) reading allows a 4-pair call, violating the one-call/draw-rate discipline and the G-27 reset-edge test. It also changes the bundle accounting.

**Recommendation.**
Use the `≤ 2` form everywhere, or raise the bound in one place and update I5/G-27/the tests. Add a hard-raise test for an over-width call.

---

## 3. Consistency findings (medium and lower)

### B1 — Parent W11's D-Cache load routing is stale
Parent W11 says `LoadDCacheResp` is "routed by `idx`/`is_frag1` per ADR 0022" (`Parent:84`). Block §3.1 adds `cflow_hint := lrq_idx` and says attribution is by `cflow_hint`, never the tag (`Block:337`); Block §7 `test_bank_split_attribution.py` asserts it (`Block:672`); LoadUnit §3.4 row 6 states the same (`LoadUnit:166`). W11 also omits `cflow_hint` from the payload. **Fix:** route load responses by `cflow_hint`; keep `idx`/`is_frag1` as transport only.

### B2 — PSQ §3.7 discards translate responses "by `idx`"
PSQ §3.7 says "In-flight **translate** requests of cancel-marked entries: their responses are discarded by `idx`" (`PSQ:273`). Translate responses are matched by `tlb_hint`, not `tag`/`idx` (`PSQ:102–106`, `PSQ:294`; Block §3.1; ADR §20 G-11/G-29). **Fix:** discard by `tlb_hint`; reserve `idx` for D-Cache responses.

### B3 — Parent `state_pending_lq` field lists disagree
Parent §2 lists `{valid, lq_idx, rob_idx, uop_idx, sq_snap, ss_dep, aq_class, strictly_ordered, pc, is_vector_uop, amo_sq_phys_idx, sc_rec_ref, mb_index, amo_std_done, force_virt}` (`Parent:129`). Parent §3.7 #1's list omits `force_virt`, while claiming "the same field list as §2's row and W18a's latch record (C1-3: all three end at `mb_index`)" — but the list then appends `amo_std_done` (`Parent:246`). **Fix:** one canonical field list (include `force_virt` and `amo_std_done`), cited by §3.7 and W18a.

### B4 — VSQ naming and `vstart` units
- VSQ §1 uses `VsIdxW` as the normative entry-id width and defines the age key as `VsIdxW + 2` (`VSQ:34`). Block §2 says `VsIdxW` is a **deprecated alias of `SQIdxW`**, and the age key is `VSQIdW` (`Block:148–150`). **Fix:** use `VSQIdW` for the key and `SQIdxW` for the slot; keep the deprecated spelling only in a glossary.
- VSQ §3.2 #3 uses `VLEN/SEW` (`VSQ:148` — the corrected C-D08 sentence), but §3.5 (`VSQ:210`), §6's `test_r2_r3.py` (`VSQ:273`), and §8's `g-13` row (`VSQ:342`) still use `VLEN/EEW`. The C-D08 amendment explicitly corrected EEW→SEW. **Fix:** replace all with SEW.

### B5 — Stale predicate forms in VLQ/VSQ
- VLQ §3.5: "`is_not_before` is Block §0's predicate … wrap-aware cyclic half-range over VSQ ids (`2·VSQSize`)" (`VLQ:135`). Block §0 defines a sign-of-subtraction test over an `m`-bit key, safe distance `2^(m−1)`, and explicitly says the `2·VLQSize` form is not a modulus.
- VSQ §3.3b: "the RAR registration … in the VLQ space (`2·VLQSize`, RAR §2/§3.3)" (`VSQ:191`). At `VLQSize = 120`, `2^(m−1) = 256`, not 240.
**Fix:** delete the half-range/modulus descriptions; cite Block §0. This is exactly the kind of stale restatement the "single home" rule was meant to prevent.

### B6 — Residual live text from deleted concepts
- LRQ §7: "the TLBI stale mark and `early_fired` dedupe bit on the entry" (`LRQ:261`). `early_fired` is struck and moved to LoadUnit (`LRQ:107`, `LRQ:186`).
- VLQ §4.3: "Cycle 1: cancel-MARK → cycle 3 report + FSM exit" (`VLQ:176`), while §4.2 says one cycle and Parent §4.2 says `recovering` clears the cycle the marks are written.
- Block §4 row 14 calls MergeBuffer "the gather stage" (`Block:497`); ADR §20 G-35 abolished the gather.
- Block §8's `LsInstEntries` row (`Block:772`) is part of A3.
**Fix:** a "deleted-concept census" sweep over live normative text, not only over flag ids.

### B7 — Testbench scalar stub asserts a deleted tag distinction
`test_scalar_stub.py` says "the DUT emits two cflows with two distinguishable `(idx, is_frag1)` translations under one VSQ entry" (`TB:191`). ADR §20 G-31/C-C23 says both requests share `idx` and present `is_frag1 = 0`; the same file's responder row states the correct rule (`TB:158`). **Fix:** assert same tag + `tlb_hint` attribution.

### B8 — StoreSetCL's partitioning claims contradict Parent §5
StoreSetCL §2 says `state_storeList` is per-thread, with "no `tid` dimension, and that is deliberate", quoting "Parent §5 — 'Per-thread partitioning of all structures follows the v1 model'" (`StoreSetCL:72`). Parent §5 (`Parent:290`) no longer says that; it says VLQ/VSQ/pending/per-thread control stay per-thread, while PSQ/ORB/LRQ/RAR/RAW/NSQ/MergeBuffer are shared. StoreSet is not in either list. **Fix:** add StoreSet to the Block/Parent partitioning table and state its residency model explicitly; remove the false quote.

### B9 — Barrier clauses have inconsistent homes
Parent §3.4 gives a barrier clause for `drain` (`Parent:202`) and `retire_ready` (`Parent:204`). PSQ §3.8's `drain` and `retire_ready` bullets do not (`PSQ:284–285`), even though PSQ §3.8 is repeatedly cited as their definition home; Block §0 only states the `st_addr_ready` barrier (`Block:58`). **Fix:** add the `barrier ∧ ¬barrier_processed` hold to PSQ §3.8 (drain and retire_ready), or state that the parent publication adds the clause and cross-cite it.

### B10 — `rob_idx` is used as an age key without a defined space
StoreUnit §6 `test_redirect_key.py` says the range test is `is_not_before(pass.rob_idx, boundary_rob_idx)` / `is_after(...)` (`StoreUnit:275`); MergeBuffer §3.3 uses the same (`MB:119`). Block §2 declares `ROBIdxW` as **not LSQv2-owned** (`Block:155`), and Block §0's Space clause defines `m` only for VSQ/VLQ age keys (`Block:74`). A sign-of-subtraction compare on `rob_idx` has no declared width or safe distance. **Fix:** define the ROB index's width/modulus and wrap rule (or state it is a non-wrapping monotone value), or use an explicit `≥`/`>` with a separate wrap guard. Add the value to Block §2 as a configuration input.

### B11 — Ambiguous precedence in `visibility`
PSQ §3.8: "the frontier never passes a VSQ entry that (a) … or (b) … **and is not drained**" (`PSQ:286`). This parses as `(a) ∨ ((b) ∧ ¬drained)` as written; the intended condition is `((a) ∨ (b)) ∧ ¬drained`. **Fix:** parenthesize.

### B12 — Dead fields and dead formulas
- RAR §2 stores `uop_idx` (`RAR:76`) and `lrq_idx` (`RAR:77`, "nothing here dereferences it — it is a provenance name"). Both are payload-supplied and have no functional reader.
- RAW §2 stores `uop_idx` (`RAW:81`) and `rob_idx` (used for oldest-select/anchor, so not fully dead), but the `uop_idx` is explicitly no longer a squash key.
- RAR §3.1 #3's `data_valid` fold never fires in the v2 pipeline; the spec admits the caller always presents `data_valid = False` (`RAR:94`).
**Fix:** delete the dead fields or label them debug-only, and remove the dead fold/test or mark it parity-only. This is small but it makes the "one writer/one reader" tables truthful.

### B13 — Malformed PSQ test-table row
PSQ §6 rows `test_data_only_placement.py` and `test_squash_releases_data_only_park.py` are physically split: the first ends "a PSQ-resident park never fo" (`PSQ:351`), the second begins "|rwards, drains, or joins the exchange…" (`PSQ:353`). **Fix:** restore the row boundaries.

---

## 4. Duplication, redundancy, and merge candidates

### C1 — VectorLSQ is now a vestigial sub-block and should be merged or deleted
The block's own text says: it computes no cflows (`VectorLSQ:29`), builds/carries no map (`VectorLSQ:30`, `VectorLSQ:126`), holds no instruction record (`VectorLSQ:6`, `VectorLSQ:12`), never completes uops (`VectorLSQ:154`), and fires no `vec_exec_context` (`VectorLSQ:118`). What remains is a validation check of the hand-off assertions and a per-uop "iq idx latch" (`VectorLSQ:82`, `VectorLSQ:113`) — but the same `cluster_id`/`iq_local_id` pair already rides both execute ports and is stored in the IQ entry, and the parent already routes W1e. The 270-line spec is mostly tombstone history.

**Recommendation.** Either (a) move the assertion/echo validation into the parent dispatch router (or the VLQ/VSQ accept path) and delete `LSQv2_VectorLSQ_SubBlock_Spec.md`, or (b) keep it only as a thin adapter and delete the duplicate iq-idx latch by using the IQ entry as the only home. A 270-line spec for a pass-through is the clearest redundancy in the set.

### C2 — VLQ `dst_initialised` duplicates MergeBuffer state with no VLQ reader
VLQ §2 defines `entries[i].dst_initialised` (`VLQ:74`–`75`), the `dst_initialised_set` port (`VLQ:39`), and a Parent W-row (`Parent:100`). MergeBuffer §2 keeps its own `dst_initialised` and says it is the consumer that selects initialise-vs-merge (`MB:83`); VLQ's copy explicitly has "no VLQ-side functional reader" (`VLQ:74`). **Recommendation:** delete the VLQ field and port (or label it record/debug-only and remove it from Block §3.6's free-interface list). If the record is architecturally required, state the requirement; currently it is redundant state with a transport.

### C3 — Four overlapping per-uop dispatch records
The set carries the same per-uop identity/state in four places:
- the parent's `state_pending_lq` (ordering marks, `mb_index`, AMO pair, `force_virt`, `sc_rec_ref` — `Parent:129`);
- the IQ entry (`entry_id`, `mb_index`, `dest_vec_reg`, `uopNum` — `Block:435`, `VectorLSQ:51`);
- VectorLSQ's iq-idx latch (`cluster_id`, `iq_local_id`, `rob_idx`, `tid` — `VectorLSQ:82`);
- LoadUnit's `state_coalesce[(tid, entry_id, uop_idx)]` (`LoadUnit:106`).

`mb_index` appears in at least three. The set says "one datum, two consumers, one source" (`Block:454`), but it does not define which record is the source for each field or what happens if they disagree. **Recommendation:** publish a small "per-uop dispatch state — single owner per field" matrix and delete duplicated fields; the IQ entry should hold only what the IQ needs, the parent table only the ordering marks, etc.

### C4 — Four PSQ per-uop ledgers
`nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, and `addr_arrived_cnt` are four parallel `(tid, vsq_id)`-keyed records with overlapping lifetimes and separate clear/latch rules (`PSQ:81`, `PSQ:87`, `PSQ:89`, `PSQ:91`). The pre-STA cancel branch is selected by "which record is written" (`PSQ:273`), which is fragile. **Recommendation:** consolidate into one per-uop store record with fields `{nsLsElem_resv, sta_nsLsElem, psLsElem_latched, addr_arrived_cnt, sta_done, ...}` and one admission clear; or, if they stay separate, add a single lifecycle table that names every latch/clear edge (the current prose scatters them across §2/§3.0/§3.1/§3.7).

### C5 — Block §7 duplicates sub-block §6; Block §8 duplicates the ADR
Block §7 contains a large per-test census (259 rows) that repeats the test names and obligations already in each sub-block §6. Examples: `test_free_burst_drain.py` (`LQSupport:173`, `Block:647`), `test_nsq_park_promote.py` (`Parent:306`, `Block:659`), `test_zero_participation_store.py` (`StoreUnit:263`, `PSQ:359`, `Block:698`), `test_frontier_monotone.py` (`Block:693` and repeated), `test_r4_retire_vs_free.py` (`VSQ:272`, `Block:688`). Block §8's ruling tables likewise restate ADR §12–§20. This is intentional traceability, but it doubles the maintenance surface and has already drifted (A3, B7).

**Recommendation:** make the sub-block §6 the single test registry; Block §7 should carry only cross-cutting obligations and cite test IDs/files by reference. Replace Block §8's long mapping tables with a short ruling-to-section index (the ADR remains the history).

### C6 — Repeated normative blocks have drifted
The following rules are restated in 5–15 places, and the copies are not identical:
- **R1-amended store-retire gate:** Block §0/I4/I17/I18/§2.6/§3.6/§6.2/§6.4a/§7/§8, VSQ §0/§3.2/§3.4, PSQ §0/§3.4/§3.8, Parent §3.3/§3.4. Drift examples: A8's link-list wording, B9's missing barrier clauses.
- **`is_frag1`:** Block §2.1 and its notes, Block §3.1, Block §6.2, Block §7, PSQ §0/§1.3/§2/§3.1/§3.5/§3.9/§5/§6, StoreUnit §0/§1.1/§1.2/§3.1/§3.6/§5/§6/§8, RAR §7, RAW §7, LoadUnit §0, Testbench §0/§4/§6. Drift: B7's stale test.
- **Cross-line scalar store:** Block §0/§1/§2.1/§3.1/§3.4/§6.2/§7/§8, PSQ §0/§2/§3.1/§3.5/§5/§6, StoreUnit §0/§1.0/§3.1/§3.6/§4/§5/§6/§7, RAR §0/§5, RAW §5/§7, VSQ, Testbench. Drift: A10's undefined pass structure; B7.
- **Zero-participation uop:** Block I4/§2.2/§3.6/§6.4a/§7, VectorLSQ §2, VLQ §3.2/§3.5/§7, VSQ §3.2, PSQ §3.0/§3.8, StoreUnit §3.1a/§3.3, MergeBuffer §3.2, Testbench. Drift risk: the terms "empty set" vs "psLsElem = 0" vs "has store bytes" are used inconsistently.
- **ORB sizing:** Block §2.2 (row), §2.2 (tier table), §2.2 (note), §2.4, §2.6 (twice), §8; PSQ §0/§1/§2/§8; VSQ. Drift: "`ORBSize = PSQSize/4`" is not true at the minimal tier, requiring repeated exceptions.
- **Credit arithmetic:** Block §0/§2.2/§2.6/§6.2/§7, PSQ §1.1/§2/§3.0/§3.7/§6, Parent §3.1/§3.2/§3.6, Testbench §4 #4. Drift: A2 and A12.

**Recommendation:** for each rule, choose one normative table (with a stable ID) and make every other site a one-line citation. Do not copy formulas. Add a semantic check (not just a token grep) that the cited home contains the named field/term and that no other site restates the formula.

### C7 — RAR and RAW re-implement the same query-staging primitive
RAR has `rar_p0[]` (`RAR:84`) and RAW has `nuke_pipe.p0[]` (`RAW:88`), both with `p0_occupied`, `p0_age`, "staged, never dropped", and a derived capacity. This is the same staging primitive in two specs. **Recommendation:** add a `StagedQueryQueue` primitive to LQSupport (the existing shared-parts home) and have both specs instantiate it, or at least state that the two are the same mechanism with a single sizing rule.

### C8 — LQSupport is a library, not a block, and its boundary is over-specified
LQSupport is a useful shared library, but the Block map lists it as a sub-block, and its 189 lines spend substantial space on struck-out invariants and boundary statements (§1.1a). If the implementation is `lq_support_cl.py`, it is fine to keep, but consider moving it to an appendix ("shared primitives") and reducing the Block §4 map to 12 functional blocks + 1 library. This is a presentation/merge question, not a functional one.

### C9 — VLQ and VSQ are near-duplicate ledgers
Both define: one entry per uop in program order; `allocated`, `rob_idx`/`uop_idx`, `committed`/`executed`, a dequeue/retire pointer, a dealloc pointer, cancel semantics, per-uop free, and an age-key width. Their differences (completion-driven VLQ dequeue vs VSQ retire+free, store link list, barrier placeholder) are real, but the common 60–70% could be a shared "per-uop virtual ledger" primitive, as LQSupport already does for free lists/CAMs. This would remove duplicate rules and make the squash/pointer conventions identical. **Recommendation:** consider a shared primitive or, at minimum, a side-by-side table that states which rules are common and which differ.

---

## 5. Clarity and self-containment

### D1 — Amendment archaeology dominates the normative text
The two largest files contain 148 and 166 `~~` strike pairs; the PSQ 144, MergeBuffer 106, VSQ 76, LoadUnit 72, StoreUnit 88. The Block spec has 744 references to ADR sections and 46 `CLOSED/RULED` tokens. Many sentences are a chain of "X (ruling) → struck by Y (ruling) → superseded by Z" rather than a rule.

**Impact:** A reader cannot tell at a glance what is normative without parsing the history. The set compensates with "single home" notes, but those notes are themselves embedded in the history, so new drift is easy.

**Recommendation:** split each spec into (a) a normative body, one voice, present tense, with stable rule IDs; (b) a "Ruling history / supersession" appendix (or a single changelog) that records what was struck and why. Keep the ADR/§20 as the authoritative history; the spec should state the current rule and cite the ruling once. The existing status tables can move to a generated register.

### D2 — "Self-contained" is false as stated
Block §13 says: "**Self-contained:** every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs it maps (§4); a reader needs no v1 spec and no XiangShan source" (`Block:13`). But:
- The authority order puts ADR-0043 above the block spec (`Block:17`), and the ADR itself is not one of the 14 files. Many definitions are only in the ADR/§20 (e.g., the R1/R5 rulings, the §20 M/G rulings, `PSQCredits`, `sq_snap`, the cflow geometry).
- The set depends on neighbour block specs: `Commit §1.6/§3.7` for the squash sideband and `ic_include_squash_inst`; `IQ §4.6` for the IQ entry contract; `WriteBack §3.3/§3.4/§3.7` for `isSquashed`/`rf_write`; `DTLBProbeCL §1.1/§1.6/§3.1` for the translate/miss contract; `ROB §3.2` for in-order retire; `ReadOperand` for Phase A. These are cited, not contained.
- Several "definition: PSQ §3.8" citations are phantom (A11, B9).

**Recommendation:** either (a) redefine the claim as "LSQ-internal completeness: this set + ADR-0043/§20 + the named neighbour block contracts", add a one-page dependency index with exact sections, or (b) inline the external field definitions into Block §0/§3. A strict "no external document" claim is not achievable without duplicating Commit/IQ/WriteBack/DTLBProbe/ROB contracts.

### D3 — Authority order is ambiguous
`Block:17` and §3.7 (`Block:475`) say: plan-set R9 > spec-set S3 > Block > sub-block; ADR-0043 supersedes the plan-set's vector sections and wins over lower text. But the ADR's own §14–§20 rulings are cited as overriding everything, and some ruling homes are **review-response documents**, not ADRs (e.g., §14 G-1's home is `response_2026-10-06-lsqv2-closure-reviews.md §5b` — `Block:829`). There is no single precedence chain that covers ADR §20, the plan-set, the spec-set, the Block/sub-block, and review responses.

**Recommendation:** state one chain, e.g.:
`ADR-0043 §1–§20 (normative rulings) > spec-set S3 (plan-set decisions not superseded) > Block spec > sub-block specs`; review-response documents are **records**, not authority (their rulings are landed in the ADR). Then update the header and §3.7. If a review response really is authoritative, say so explicitly and include it in the set index.

### D4 — Naming aliases survive in normative text
The set acknowledges aliases, but uses them in normative sentences:
- `sq_idx` / `sq_phys_idx` / `vsq_id` (Block §0 tries to canonicalize; PSQ/RAW/StoreUnit still mix).
- `sq_snap` / `vsq_snap` (Block §0 declares equivalence, but both are used in different contexts).
- `VsIdxW` / `SQIdxW` / `VSQIdW` (VSQ §1 uses `VsIdxW`; Block §2 calls it deprecated).
- `LQIdxW` / `LQIdW` (VLQ §1 and RAR use both; Block says `LQIdxW` is the slot index).
- `raw-check-complete` / `raw_check_complete` / `check_complete`.
- `cflow_hint` / `tlb_hint` (on the load side they are the same value; the names are used interchangeably).
- `st_addr_ready_ptr` / `*_frontier`.
- `dataValid` (PSQ entry field) / `data_ready` (frontier).

**Recommendation:** add a one-page glossary with "canonical symbol / meaning / deprecated aliases", and make all normative text use only the canonical symbol. The current statement "normative text uses X" is not true in several files.

### D5 — "Open Items" sections are all closed
Parent §8, VSQ §8, PSQ §8, RAR §8, RAW §8, LRQ §8, StoreSetCL §8, VectorLSQ §8, TestbenchInjection §8 all contain only closed items. This makes the board look like an open-issue list when it is a closure register. **Recommendation:** rename to "Ruling / closure register" and move to the history appendix; keep a separate live "Open issues" section (currently none, or I8/test-plan deferral).

### D6 — Local, unsized, or "assumed" parameters
Block §2 is declared "the single source of every constant" (`Block:140`), but:
- `P0Slots` is defined only in RAW §2 (`RAW:88`), not in Block §2.3/§2.2.
- `state_completion_q` (MergeBuffer) has no stated capacity or bound (`MB:85`): "no new parameter value is stated".
- `cflow_return_beat`/`cflow_return_fault` bounds are "assumed — no in-set derivation located" (`MB:53–54`).
- `iq_completion_port_width` is "parameter, value TBD" (`Block:344`).
- `RarP0Slots` is in Block §2.3 (`Block:244`), which is good, but its RAW sibling `P0Slots` is not.

**Recommendation:** add a derived-parameter row for `P0Slots` (the three-site census sum, as RAW §2 states), a capacity row for the completion queue (e.g., `MergeBufferSize + VLoadPorts`), and derived bounds for the cflow beat/fault channels. Replace "assumed" with a derivation or a named configuration parameter and put it in Block §2. `iq_completion_port_width` must have a value or be marked explicitly configurable with a safe default.

### D7 — "Single home" is a slogan, not a property
The set uses "single home", "cited, not restated", and "definition: X" extensively, yet:
- The same rule is restated in 5–15 places (C6).
- At least one claimed home is empty (A11).
- Several "cited, not restated" sites restate a stale form (B4, B5).
- Some definitions are in a sibling spec but the citing text includes a different formula (B5).

**Recommendation:** add a machine-checkable "single-home map" (rule ID → one home → list of consumers) and assert that no consumer contains a formula or a field list. The current text-based sweeps (Block §7 (a)–(g)) check token absences; they do not check semantic restatement. This is the single most effective structural fix for the drift class.

### D8 — "Scaled-down" vs "scaled tiers"
Block §2.4 calls `MinimalLsqV2Config` the "scaled-down parity configuration" (`Block:266`), while §2.2's tier table uses "scaled columns" for VLEN=256/512 (`Block:221`) and §2.6 says "parity and scaled tiers" while `MinimalLsqV2Config` takes a different ORB formula (`Block:285`). **Recommendation:** use "minimal configuration" for `MinimalLsqV2Config` and "VLEN-scaled tiers" for x=2/x=4.

### D9 — Early-STD park: "allocation cannot fail" is not proven
PSQ §3.2 says the early-STD park "cannot fail — the uop's own unspent reservation is the guarantee" (`PSQ:178`). A park occupies a slot but takes no credit decrement (`PSQ:166`); the cflow run later allocates `psLsElem` entries. The peak occupancy is `max(park, psLsElem)` only if the park is reused or released before the cflow run; the text says it is reused or released "in that same STA path" but does not state the ordering. **Recommendation:** add the peak argument explicitly (the park is consumed before the first `write_addr` allocation or is reused as one of the cflows), or add a free-list capacity assert/test.

---

## 6. Low-severity / editorial observations

| ID | Observation | Evidence / recommendation |
|---|---|---|
| E1 | PSQ §6 table is malformed; two test rows are concatenated at "never fo" / "\|rwards". | `PSQ:351–353`; restore row boundaries. |
| E2 | Block §4 row 14 still calls MergeBuffer "the gather stage" although G-35 abolished the gather. | `Block:497`; rename to "cflow-return / completion stage". |
| E3 | Block §8 still describes `LsInstEntries` as a live row. | `Block:772`; delete or mark deleted. |
| E4 | VLQ §4.3 still describes "cycle 3 report + FSM exit". | `VLQ:176`; align with the one-cycle mark. |
| E5 | LRQ §7 still says the `early_fired` bit is on the entry. | `LRQ:261`; remove. |
| E6 | Block §2.2's `VectorLsIqSize` is "IQ-configured" while `ls_insts` is deleted; the row is a pointer to the IQ, which is fine, but it sits beside the deleted-record note. | `Block:213`; clarify that the IQ depth is the only bound. |
| E7 | The testbench spec's "Probe convention" says "these three values" while listing free_credits, five frontiers, epoch, sq_empty, bc_free_sq. | `TB:155`; say "these values" or list them. |
| E8 | The testbench `cflow_return_beat` bound is "assumed"; no derivation. | `TB`/`MB:53–54`; see D6. |
| E9 | `data_ready` is called a "wake datum, never a hold" in Block/Parent, but the PSQ's `dataValid` gating of forwarding/drain is a hold on the PSQ side; the distinction is fine but not stated at PSQ §3.8. | `Block:64`, `Parent:205`; add one sentence at PSQ §3.8. |
| E10 | The `PSQ §1.2` `entry_ctrl` surface is declared "NOT the LRQ" and "not the C_FF wake" (`PSQ:65`), which is correct, but the LRQ's `C_FF` row also mentions `data_ready` as a pointer; cross-check both. | `PSQ:65`, `LRQ:141`; fine, but a reader may confuse the two. |
| E11 | The `PSQ §3.0` "four mutators" and `PSQ §3.2` "data-only park adds no fifth mutator" are correct, but the pre-STA cancel payment (A2) is not in the list as a PSQ mutator; it is described as a "VSQ free edge" payment. | `PSQ:160–166`, `PSQ:273`; clarify the mutator classification. |
| E12 | The `RAR` `data_valid` fold is parity-only and never fires; keeping it in normative text invites a reader to use it. | `RAR:94`; mark reserved/parity. |
| E13 | The `Block §7` census says "259 test rows, 230 carry an explicit home, 29 resolve by mechanism name"; this is a status claim that will be stale on the next edit. | `Block:638`; generate it or remove the count. |
| E14 | `Block §2.2`'s `VectorLsIqSize` and `StoreSet` rows are "IQ-configured"/"not owned" declarations; they are useful, but they sit in a table described as "every constant". | `Block:213–217`; label the "foreign parameters" rows. |
| E15 | `LQSupport` §1.1a contains a long struck invariant and a separate live capacity bound; the live rule is correct but buried. | `LQSupport:50–56`; move the strike to the history appendix. |

---

## 7. What is strong and should be preserved

- **Explicit invariants with checks.** I1–I20 are a good backbone; the "check" clauses make many of them testable. Keep them, but move their prose restatements to citations.
- **Edge-case coverage.** The set handles pre-STA stores, zero-participation uops, ORB eviction/promotion, NSQ parking, barrier placeholders, TLB stale/Nack, AMO/SC, and split-line accesses with unusual thoroughness.
- **Ruling traceability.** Every supersession names a ruling; this is valuable history, but it belongs in a changelog rather than in the middle of normative sentences.
- **Determinism discipline.** det=1, no `id()`-keyed ordering, and explicit walk bounds are stated consistently.
- **Test obligation culture.** The sub-blocks name red tests and edge cases; the issues are in the duplicated Block-level census, not in the intent.

---

## 8. Recommended remediation order

1. **Decide the five semantic either/ors** (A1, A2, A4/A9, A5, A8). These are design decisions, not edits; they need one owner and a short ADR addendum if they are not already ruled.
2. **Restore missing transports/carriers:** age-key high bits, pre-STA credit payment, `create_vec_load.data` (or remove it), `data_ready` definition, cross-line STA pass state.
3. **Sweep deleted concepts:** `ls_insts`/`ls_insts_free`/`LsInstEntries`, `is_frag1` line index, enqueue rollback, `early_fired` on LRQ, `VLEN/EEW` vstart, `2·Size` predicates. Add a mechanical guard for each token and, more importantly, for the semantic phrase it names.
4. **Fix the local contradictions:** A6, A7, A12, B1–B13.
5. **Reduce duplication:** choose one table per rule (C6), collapse Block §7/§8 (C5), merge/delete VectorLSQ (C1), delete the VLQ dst-initialised duplicate (C2), consolidate per-uop records (C3/C4).
6. **Split normative text from history:** move amendment archaeology and closed registers to an appendix/changelog (D1/D5), then re-read each spec linearly to catch incoherence that the history masks.
7. **Fix self-containment:** add the dependency index and reword the claim (D2), state the authority chain (D3), and add the glossary (D4).
8. **Add the missing configuration rows** (D6), then run the config-sweep and the block tests. Note that the LSQv2 test directories do not exist yet (Block I8 says "STATUS: PENDING F-56"); the spec's own acceptance condition is therefore not met today.

---

## 9. Per-file quick reference

| File | Main strengths | Main issues |
|---|---|---|
| `LSQv2_Block_Spec.md` | Invariants, scope, cross-references, test census, ruling index | Self-containment claim, `ls_insts`/`LsInstEntries` residue, `data_ready` home, "gather stage", duplication, history density |
| `LSQv2_LSQParentCL_SubBlock_Spec.md` | W-row census, publication table, NSQ rules, admission running balance | W11 D-Cache routing, pending-table field list, barrier clauses, `ls_insts` in tests, recovery narrative |
| `LSQv2_LQSupport_SubBlock_Spec.md` | Clear free-list/CAM semantics, match kinds | Library-as-block, struck-invariant density, potentially mergeable |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | Clear per-uop ledger, hold rules | Slot/age width statement, stale predicate, cycle-3 text, `ls_insts` leaks, dst-initialised duplicate |
| `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | Lifetime law, per-cflow registration, staged query | Dead `uop_idx`/`lrq_idx`, dead `data_valid` fold, `RarP0` vs `P0Slots` asymmetry |
| `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | Three fire sites, liveness gate, P0 bypass | Liveness gate on `sq_snap`, `P0Slots` not in Block, unused entry fields |
| `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | Cause set, selection, TLBI/KILLED, no-double-inflight | `enqueue` bound vs 4 fates, `early_fired` residue, stale `ls_insts` test |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | Retire/free split, R2/R3, barrier placeholders | `VsIdxW` vs `VSQIdW`, EEW/SEW, rollback text, `2·VLQSize`, `ls_insts` |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | Credit/orb/drain detail, ORB liveness, AMO two-write | A2, A6, A7, A8, A12, B2, B9, malformed table, density |
| `LSQv2_LoadUnit_SubBlock_Spec.md` | Pipeline, coalesce, early/nack, TLBI | A5, A9, `ls_insts` residue, VRF wording, `sq_snap` gate |
| `LSQv2_StoreUnit_SubBlock_Spec.md` | STA/STD/AMO/SC, cflow map, fault clip | A10, `ls_insts` residue, `rob_idx` age, `VLEN/EEW`? (check SEW) |
| `LSQv2_VectorLSQ_SubBlock_Spec.md` | Mode formulas, contract assertions | Vestigial; no record/cflow/map/completion; duplicate iq-idx latch |
| `LSQv2_MergeBuffer_SubBlock_Spec.md` | Arrival/bitmap/first-fault/vstart; completion arbitration | A4, A9, A11, assumed bounds, unsized queue, stale `ls_insts` |
| `LSQv2_StoreSetCL_SubBlock_Spec.md` | Prediction/training/strict, `storeList` removal | Partitioning claim, duplicated closure register, `data_valid`? no |
| `LSQv2_TestbenchInjection_Spec.md` | Constructability, injectors, responders | `ls_insts` live, stale scalar stub assertion, "three values" wording |

---

## 10. Closing assessment

The set is **rich enough to implement from** only after the blocking findings are resolved. The detail is not the problem; the problem is that the set has been amended many times without a final consistency sweep. The highest-leverage action is to convert the "single home" doctrine into a mechanically checkable rule-to-home map, then delete every restatement. That will remove most of the current contradictions and make the remaining genuine design choices visible.

In its current state, a reader can find a plausible rule for almost every case, but cannot be sure that the rule they find is the one the rest of the set implements. That is the definition of "not yet coherent", and it is the right thing to fix next.
