# LSQv2 — Adjudication of the v1-Inherited Mechanisms (Analyzer A, Phase 1)

**Problem (one):** the LSQv2 spec set inherits ~27 functional mechanisms from v1 plus 2 recorded gaps. Which are suitable for v2, and which need adaptation/replacement/dropping?

**Inputs:** `reviews/review_2026-10-03-lsq-v2-v1-inherited-parts.md` (inventory A–I, Appendix 1/2, gaps); the 15 `block_spec_cl/LSQv2_*.md`; `reviews/response_2026-10-03-lsq-v2-spec-set-reviews.md` §1–§8 (Q-1…Q-13, F-57…F-62, the seqnum ruling, INV-RECOVER); the two review reports; v1 `LSQ_Block_Spec.md` / `LQCoreCL` / `SQStoreCL` / `LSQParentCL`; `top_spec/xiangshan-lsq-spec.md`; the cited ADRs (status checked: 0003/0005/0010/0013/0016/0020/0021/0024/0035/0041/0042 Accepted or Implemented; 0033 Draft-resolved). Prior rulings are cited, not re-litigated; where a v2 spec contradicts a ruling I flag a spec gap.

Authority order used: plan-set R9 > spec-set S3 > Block §2/§3/§5 > sub-block specs.

## 1. Verdict summary — **KEEP 20 / ADAPT 7 / REPLACE 0 / DROP 0** (27) + Gap 1 **DROP**, Gap 2 **ADAPT**

### A. Ordering/allocation/positions
| ID | Mechanism | Verdict | Reason |
|---|---|---|---|
| 1 | Dispatch-time alloc + combinational index return (ADR 0024 D1) | **KEEP** | Same shape in VLQ/VSQ `enq_alloc`: allocation is state, the returned index is a read of committed head — CL-legal, RTL-cheap. |
| 2 | P7 positional discipline (`retire_pos` pops, `boundary_pos` squash, `None`=hard error, monotone counters) | **ADAPT** | One `retire_pos` now addresses **two queues in two spaces** (VLQ flow positions / VSQ virtual→physical); no translation and no VLQ-vs-VSQ walk ordering is defined. |
| 3 | Cyclic half-range age discipline (ADR 0042) | **KEEP** | Pure comparison algebra, used unchanged (RAW oldest-select, LRQ wakes, reservation clears). |
| 4 | `sq_snap` (dispatch SQ-frontier snapshot) | **ADAPT** | Key must be unambiguously **physical** (F-2/H3) and it is now the union of two frontiers: forwarding `min(sq_snap, phys_enq_ptr)` vs RAW `st_addr_ready_ptr`. |
| 5 | Per-thread partitioning | **KEEP** | Parent §5 states it; XS single-thread; all structures carry `tid`. |
| 6 | Multi-port insert pools + hard-raise + backward-bus free counts | **ADAPT** | The raise is now load-bearing backpressure (per-request-size admission vs one count/tid; F-41's `min(virt,phys)`), and RTL has no raise. |
| 7 | `youngest_seqnum` diagnostic mirror | **KEEP** | Already re-homed by the §8.2 seqnum ruling / Q-6 (sig frozen, semantically `rob_idx`, never a match key). |
### B. Store path
| ID | Mechanism | Verdict | Reason |
|---|---|---|---|
| 8 | ADR 0027 STA/STD, order-independent halves, `allValid` | **KEEP** | StoreUnit is now its normative home; the §8.2 marker-bundle refinement doesn't disturb it. |
| 9 | Two-stage commit writeback (ADR 0021 C6) | **KEEP** | `canWB`→`ctrl.committed`, VSQ retire walk + PSQ `set_can_wb_range`; F-8's SC carve-out only narrows I4's statement. |
| 10 | Post-commit in-order write engine → uniform drain | **KEEP** | Head issue, `storesInFlight ≤ DcacheWritePorts`, ack→pop, `rdy()` backpressure all carried; H1 classes are v2 bugs, not an inheritance verdict. |
| 11 | `has_stores_to_wb` + fence.i gate + both M<U constraints | **KEEP** | Parent §3.4 retains both constraints verbatim. |
| 12 | `cbo_type` store-as-CBO + line-granularity RAW match | **ADAPT** | A single `cbo_type`+`barrier` cannot express v1's dual-class `is_fence_store = (cbo_type==ZERO)`; the port split loses the encoding. |

### C/D. Forwarding, fragments
| ID | Mechanism | Verdict | Reason |
|---|---|---|---|
| 13 | PA-based exact forwarding, no VA-alias/`matchInvalid`, youngest-match, v1 rotation algebra | **KEEP** | v2 has no virtual stage to disagree with: query at s2 with the s1-latched PA, answered from PA-keyed slots — XS's s1-VA-vs-s2-PA hazard class cannot exist. |
| 14 | Entry-level fragment slots (load: pipeline `hold.frag0`; store: in-entry `paddr2`/`cross`) | **KEEP** | Store half is v1's model verbatim (F-59/F-60/F-62 landed); load half is the same shift-merge with a stage hold. |
| 15 | Per-fragment translation, `is_frag1` routing, one completion per `lq_idx`, frag0-priority fault | **KEEP** | ADR 0005/0022 carried; Q-10 re-scoped fragment count without touching this; F-59 closed the head×tail matrix. |
| 16 | v1 per-fragment violation scan → two RAW payload slots | **KEEP** | Both recorded deviations are v2 improvements; forwarding is PA-exact over both fragment ranges — no ordering hole. |

### E/F. LR-SC, ordering classes, barriers
| ID | Mechanism | Verdict | Reason |
|---|---|---|---|
| 17 | LR/SC skeleton (LQ+SQ pair, `non_spec`, `nonSpecInstReady` on `rob_idx`, `sc_released` sole setter, release≠commit, scan while `non_spec`) | **ADAPT** | Skeleton sound and the wait is genuinely removed by RAW registration, but "v1 rule kept" is a **false mechanism statement** (there is no SC-side scan) and it conceals an ownership gap (AMO LQ half). |
| 18 | Strictly-ordered / aq uop marks → LRQ `C_SO`/`C_ST` | **KEEP** | Same semantics, new home; marks stay uop-carried; the gate consumes only uop marks, never memoryType. |
| 19 | FENCE/aq/rl barrier placeholder (VSQ entry + PSQ slot, born frontier-holding, transparent on release, no-op pop) | **KEEP** | Exactly v1's ACTIVE-counts-as-unscanned watermark, re-expressed at PSQ §3.6. |

### G/I/J
| ID | Mechanism | Verdict | Reason |
|---|---|---|---|
| 20 | Full-flush `tlbi_inv`, eager re-translation, stale filter, `tlbi_sync_comp`, persisted vaddr | **ADAPT** | "Unchanged from v1, re-homed" is wrong: no entry to mark, nothing to scan each cycle, the owner list excludes parked passes, stale-clear is re-timed, responses can't be matched to re-issues, and v1's unscanned-store re-expression is vacuous. |
| 21 | ADR 0003 sticky+ack; "second violation before ack is dropped" | **ADAPT** | The **drop rule now covers a class v1 could not produce** (held RAR loser + newly-detected violations), collapsing a two-carrier bound into one register. |
| 22 | ADR-0042 anchor-law payload + `kind` | **KEEP** | Carried intact; `kind` is the only addition (required by I14). |
| 23 | StoreSet predictor (SSIT/LFST/clearCounter, combinational `check_inst`, direct training, squash invalidation) | **KEEP** | V2-F2/F3/F4 already landed; Q-5' XS cross-check confirms the shape is XS-isomorphic. F-11/F-34 are tracked findings. |
| 24 | ADR 0033 signal discipline + Q13 compensation | **KEEP** | Same fire sites at s1/s3/kill; Q13 narrowing verbatim (LoadUnit §3.8). One unstated early×park×probe-skip case flagged (§3, SG-6). |
| 25 | ADR 0039 `FaultInfo` end-to-end + faulting-store no-op pop | **KEEP** | Carried unchanged; F2 fix re-homed in PSQ §3.5. |
| 26 | DTLBProbeCL (VIPT probe, `l1_hit`, probe/response surface) | **KEEP** | Only surviving v1 sub-block; E2 addendum still unwritten (M13, tracked). |
| 27 | Squash rules (walk-all, no squashed store writes, reservation clear, compensating `fu_real_complete`) | **KEEP** | I4 carries v1's clear-`canWB`-and-`sc_released` as `squash ∩ canWB = ∅` + keep-window. |

### The two gaps
| ID | Gap | Verdict | Reason |
|---|---|---|---|
| G1 | `predicated` fast path orphaned | **DROP** | Obsolete in v2: with a position-only frozen port, `predicated` is indistinguishable from `predicated=True` ⇒ a fast path is unreachable; the real predicated-false case still works via x0-read + LRQ. Record `predicated` as vestigial. |
| G2 | Execute-time `squashed` bypass | **ADAPT** | The redirect kill filter covers 100% of *reachable* cases; only the stated disposition + a sweep of the v1-carrying paragraphs are missing. |

### Appendix-1 redefinitions
- `completed`→VLQ `committed` "executed, result valid": **KEEP-with-note** — port keeps v1's name while the flag is renamed; VLQ §0 trap is explicit, but Block §6.1 step 6 ("the entry leaves `committed`") is misleading under Q-6 and should be fixed.
- `possible_load_violation` retired → RAR release marking (supersedes ADR 0016): **KEEP**, coverage verified against RAR §3 — a collision after a real release is a benign spurious `flushAfter`; NC/device preset-`released` is interface-idealized but conservative for the TB-served single-hart model.
- `sq_head`/`sqIt` → `sq_snap`: **KEEP-with-note** — `sqIt` also carried the AMO self-skip capability that `sq_snap` does not (see item 17).
- `fsm`, `older_stores_scanned`, `pending_resp`/`resp_data`, `has_stale_translation`, `valid`: **KEEP** — each has a named v2 owner, no behavior lost.
- `predicted_producer_seqnum`/`pending_producers`/`stalled`/`stalling_store_seq` → `ss_dep` + `C_MA` + LRQ: **KEEP** — dependents model retired with the replacement named; residual exposure is the missing staleness epoch (SG-6).

## 2. ADAPT detail

### 2.1 Item 2 — one `retire_pos`, two queues, two spaces
**Current.** Block §3.1: `commit_loads`/`commit_stores` `(tid, youngest_seqnum, retire_pos)`. Parent §3.3: "`commit_loads` → VLQ `pop_by_retire_pos`… `commit_stores` → VSQ retire walk (virtual deq and **physical** retire pointer)". VLQ §3.5 #2: "…equivalently `retire_pos < deq_ptr_after_this_pass`". VSQ §3.2 #1: "Walk virtual positions… up to and including `retire_pos`".
**Breaks.** VLQ entries are per **flow**, VSQ per **uop**; the space is undefined (F-16) and Q-6's rob-keyed VSQ re-wording has **not landed**. The VLQ assertion is a hard raise on a normal path; nothing states VLQ-vs-VSQ walk ordering (matters for AMO/SC pairs).
**Mechanism.** Invariant: each port's `retire_pos` means "newest allocation position of **this queue's** space covered by the retiring instruction", supplied per receiver, compared only against that queue's extended counters, **advisory** in both. Owner: the parent (only component that sees both `insert_*` calls, hence the pair map). Timing: combinational in the commit pass, no new state. Add: the parent derives the pair's counterpart position via `rob_idx` equality, making the `d_sq == 0` AMO exclusion insert-order independent.
**Edits.** Block §3.1/§6.2/§6.3; Parent §3.3 (+W-row); VSQ §3.2 #1; VLQ §3.5 #2.

### 2.2 Item 4 — `sq_snap` producer split and the two frontier keys
**Current.** VSQ §7: `sq_snap` "is now `state_phys_enq_ptr`-derived"; RAW §3.1 #1: `is_before(st_addr_ready_ptr, req.sq_snap)`; PSQ §3.3: `in_window = slot ∈ [deq_ptr, min(Q.sq_snap, phys_enq_ptr))`.
**Breaks.** (a) `phys_enq_ptr` is the allocation *tail*; v1's `sq_alloc_count` was the *next-store index* — with `reqNum > 1` they differ by the uop size, so an off-by-`reqNum` snapshot silently drops one strict `is_before` registration ⇒ **missed RAW**. (b) Forwarding and RAW use different right edges — sound today (for surviving `L`: forwards from `pos < L.pos`; a registered `S` has `S.pos ≤ L.sq_snap`) but a two-carrier argument with no shared statement. (c) Three names, two spaces (H3/F-2).
**Mechanism.** Invariant: `sq_snap` = the physical position the **next** PSQ allocation would receive after this bundle's reservations are applied in payload order (a load's `sq_snap` = `phys_start` of the next store, else current `phys_enq_ptr`), written once at dispatch and never re-derived. Owner: VSQ `enq_alloc` (returns it read-back). Timing: combinational dispatch (ADR 0024 D1). Add to INV-RECOVER: every surviving load `L` and registered `S` satisfy `S.pos ≤ L.sq_snap ≤ min(L.sq_snap, phys_enq_ptr)` ⇒ the forwarding window is a subset of the registration window.
**Edits.** VSQ §1.1/§7; RAW §1.1/§3.1; PSQ §3.3; Block §0 INV-RECOVER.

### 2.3 Item 6 — insert admission vs the backward-bus count
**Current.** Parent §3.1 #3: "…over-capacity insert that slipped past the broadcast is a hard raise inside the method"; §3.4: `bc_free_sq_entries = min(VSQ virtual-free, PSQ physical-free)`; F-41 accepted: "the min is not a usable admission bound".
**Breaks.** In v1 entries were 1:1 with instructions; in v2 admission is request-size dependent (`Σ num_ls_elem`; `|reqs|` virtual + `Σ req_num` physical) while the broadcast is one per-tid count refreshed once per cycle. A legal multi-uop bundle can pass the broadcast and still over-allocate. No CL-legal or RTL-legal pilot exists.
**Mechanism.** Invariant: admission for request `k` uses `free_count − Σ_{j<k} size_j` (running subtraction within the bundle), and the same-cycle reservation is visible to the child's check. Owner: parent status aggregator (publishes the count and the within-bundle decrement); the child keeps its all-or-nothing check as a tripwire. Timing: combinational. RTL: one subtractor per insert port. Alternative recorded (per F-41): export both counters + "largest allocatable `req_num`" — fixes the store half only, so not preferred.
**Edits.** Parent §3.1 #3/§3.4; VLQ §1.1/§3.1 #1; VSQ §3.1 #1/§1.3; Block §2.6 rationale.
**Flag:** HW-unfriendly as written.

### 2.4 Item 12 — CBO type vs fence placeholder cannot share one field
**Current.** Block §3.1 keeps both `is_fence_store` and `cbo_type`; VSQ §1.1 `enq_alloc` payload `[(rob_idx, uop_idx, req_num, barrier)]` drops both; StoreUnit §1.1 flags `{is_sc, is_atomic, is_release, barrier, is_cbo, cbo_type}` has no `is_fence_store`. v1 (`LSQ_Block_Spec` §3.5): "`if se.is_fence_store: next_sq_issued=1; advance storeWBIt; dec storesToWB; continue`" — no send, `issued` set, no counter occupancy.
**Breaks.** A `cbo.zero` that is *also* the fence placeholder must be a **no-op pop** in v2; with the port split the two are indistinguishable in the v2 chain, so one must be dropped (a real CMO silently skipped, or a placeholder issued to the responder). H1's no-op-pop list covers `has_exception`/`sc_failed`/`vec_inactive`/`barrier`, not a CBO-typed placeholder.
**Mechanism.** Resolve **once** at StoreUnit STA s1 by ANDing the instruction's CMO class with ADR-0041's marking table; carry one `fence_store` bit in `write_addr`; PSQ no-op-pops a processed placeholder (v1-faithful). Owner: StoreUnit; cost one payload bit; timing = existing STA s1.
**Edits.** StoreUnit §3.1 #4/§3.2 #1a/§1.2; PSQ §1.1/§2/§3.5/§3.6; VSQ §1.1/§2; Block §3.4/§6.2.
**Flags:** spec-gap SG-7, hard-decision HD-3.

### 2.5 Item 17 — "SC violation scan while `non_spec` holds execution"
**Current.** Block §6.3 and StoreUnit §3.2 #1c: "translation and the RAW query run **speculatively** even while `non_spec` holds execution (Block §6.3, **v1 rule kept**)". v1's rule (`LSQ_Block_Spec` §1.13): translation + `set_phys_addr` + "its **store-on-load violation scan** at translate-time… squashes any younger load that read stale D-Cache".
**Replacement verified (no hole).** The v1 property (*no stale-reading younger load survives the instant the SC's PA becomes known*) is delivered by: (1) the RAW query at STA s1 — unconditionally, independent of `non_spec` and of STD (ADR 0027); (2) RAW **registration** at the younger load's s2 (`is_before(st_addr_ready_ptr, sq_snap)` holds while the SC slot is un-translated); (3) the nuke at +3 cycles. Coverage is a **registration-set invariant**, not scan timing — which is why RAW §3.2 #1/§4's release-vs-detection alignment is load-bearing (`test_release_and_race.py` pins it). For the AMO's LQ half, registration depends on its own **dispatch** `sq_snap`, so the "LQ half parked / not yet executed" concern is answered: the RAW side needs registration, not execution.
**Breaks / risk.** (a) The "v1 rule kept" sentence is false — v2 has no SC-side scan. (b) **Ownership gap (SG-4):** nothing in the set names what makes a parked AMO-half load pass progress; PSQ §3.3 can return `C_SMF`/`C_FF` naming precisely the slot whose data is the *unresolved* SC value, and the pass can stall/replay indefinitely. Today it appears to work only because the RAW/forward window arithmetic (`min(Q.sq_snap, phys_enq_ptr)` and the s3-park `forward_resp` timing) happens to suppress the pair, which is an accident of two independent rules and not a stated mechanism. **Self-skip verdict:** v1's self-skip rule is sound but **not expressible as written** in v2 — v1 carried `is_atomic` on the LQ entry and skipped its own SQ slot in the CAM; v2 has `is_amo_half` on the uop and `is_atomic` on STA flags but nothing carries the pairing into PSQ, and RAW's `d_sq == 0` exclusion works only for `LQ→SQ` insert order and only when the slot is already addr-ready.
**Mechanism.** Restate normatively: "translation and the RAW query run at the SC's STA s1, independent of `non_spec` and of STD (ADR 0027). The v1 translate-time scan has no v2 counterpart; the repair is RAW registration + nuke, which is strictly stronger (invariant to scan timing)." Add the invariant: a load may complete only if it registered whenever `st_addr_ready_ptr < its sq_snap`. State the self-skip as *"a load never forwards from, and a RAW query never matches, its own paired SQ slot"*, decided by `rob_idx` equality + an `is_amo_half` flag (insert-order independent). Name the parked AMO-half's progress owner.
**Edits.** Block §6.3; StoreUnit §3.2 #1c; LoadUnit §3.9; PSQ §3.3; RAW §3.3 P0. Fix the parent §3.3 cross-ref typo (it cites "StoreUnit §2 / PSQ §3.2" for `sc_eval`; `sc_eval` is StoreUnit **§3.4**).
**Cross-ref:** **Analyzer C owns the AMO pair** — the parked-LQ-half progress, the insert-order dependence of `d_sq == 0`, and any AMO↔SC interaction must be adjudicated there; this section states the mechanism and defers the fix.

### 2.6 Item 20 — eager TLBI re-translation in a stateless-per-pass pipeline
**Current.** Block §6.7: "…**Unchanged from v1, re-homed into the LoadUnit/StoreUnit pipelines**". LoadUnit §3.10: "every in-flight pass… that already consumed a translate result (s1-latched and beyond) is marked `stale`; a stale pass re-issues `translate_req` **from its current stage**… a stale pass may not complete, enqueue, fire violations, or register. **The fresh result clears the mark.**" v1: filter `eff_addr_valid && !completed`, mark on the entry, scan each cycle, `has_stale` reads the entry array, flag cleared only after the D-Cache response.
**Six verified risks.** (1) "Unchanged from v1" is false — the stale set is pipeline latches, not a queue; legal, but a different mechanism. (2) **Parked passes:** a row-5 pass "re-executes **s2 only**" (§3.5) yet has latched s1, so it is stale-markable and cannot obtain a fresh translation ("from its current stage" = s3 is not a translate point) ⇒ `tlbi_sync_comp` can hang. (3) **Response routing:** ADR 0022's tag has no epoch/queue bit, so a stale re-issue re-uses the same tag and can accept the **untrusted** original result. (4) **Stale-clear re-timed** from v1's post-D-Cache clear to "the fresh result clears it" — correct under v2 (all effects re-derive) but `tlbi_sync_comp` asserts one pass earlier, unrecorded. (5) **Store addresses:** PSQ has **zero** occurrences of "stale"/"tlbi" (VSQ likewise); §3.6's frontier-hold is only equivalent for a slot that is *un-translated*, and RAW's release `is_not_before(st_addr_ready_ptr, sq_snap)` plus the `C_MA`-strict wait will act on a stale store address — the Q-13/F-58 hazard through a second door. (6) v1's `TranslationStarted`-only filter does not carry: under ADR 0027 the "translated but not addr-ready" share of the store lifecycle is only observable at the `write_addr` edge. Small: the parent aggregates `has_stale` as "combinational **AND** over children" although children export a boolean (`tlbi_sync_comp` needs the OR of `¬has_stale`); and a stale parked pass can hold the sync barrier for the whole park (correct, unstated).
**Mechanism (ADAPT).** Restate the invariant: *the stale set = in-flight passes of that `tid` that latched a translate result before the invalidation; a stale pass may take no external effect (complete/enqueue/register/violation/PSQ/RAW/LFST write) until it consumes a post-invalidation result, and **no structure may treat a stale pass's PA as address-ready***. Owner: the stage latches (LoadUnit s1/s2/s3+`hold.park`; StoreUnit `sta`/`xhold`); the parent aggregates only. Detection: a per-pass `xlate_epoch` compared against a per-`tid` `tlbi_epoch` (a level comparison, not a one-shot scan), so each pass just re-issues its own `translate_req` while stale — no cross-component writes, no "current stage" contract, and the park case degenerates to the existing park re-issue loop (one clause in §3.5). Routing: the pass keeps a per-tag `issued_epoch` and ignores a result stamped with an older epoch (DTLBProbeCL addendum returns the stamp). PSQ: **HD-4** — Option A freeze-on-stale (a `ctrl.translate_stale` bit gates the §3.8 frontier walk) or Option B defer-the-write (a pass that knows it is stale discards `write_addr`/RAW/LFST and re-translates first; no new state, timing-sensitive). Stale-clear: keep "the fresh result clears the mark", record the `tlbi_sync_comp` timing delta from v1.
**Edits.** Block §6.7; LoadUnit §2/§3.5/§3.10; StoreUnit §2/§3.8; Parent W16; PSQ §3.6/§3.8; RAW §3.2 #1; DTLBProbeCL E2 addendum.
**Flags:** spec-gap SG-1/SG-2/SG-3; HW-unfriendly if read as an active scan over passes.

### 2.7 Item 21 — one sticky slot vs two carriers
**Current.** Parent §3.5: "RAW… and RAR… share the sticky `violation_signal` port: one payload register… same-cycle arbitration RAW > RAR (loser held, re-asserted — never dropped); **a second violation before `violation_ack` is dropped (v1 rule)**". W9: "the loser re-asserts next cycle (sticky state, not dropped)". RAW §3.3 #5: the two-port loser is "**dropped, not held**". v1 §3.4: the drop was **detection-side** (`if violator is not None and not state_violation_valid[tid]`).
**Verified.** The RAW anchor law (`rob_idx`+`sre_id`, inclusive squash) makes a merged pair *observationally* one squash, so one presented payload per cycle is sound — but a *held* RAR loser must be output when the sticky register frees, which the v1 single-scan world could not produce (a second scan never ran while `violation_valid` was set). The two rules therefore act on the same register from opposite ends, and the text does not say which side owns which; M7's accepted fix says only that the held loser re-asserts. A literal one-register implementation (drop push at the register) **loses a RAR `flushAfter`** — the only protection against the older-load-reads-new-data hazard.
**Mechanism.** Invariant: at most one payload presented per cycle; every detected-but-unpresented **class** is retained (one bit each); a same-class retry while that class is pending is dropped only if its window is covered (RAW: always, oldest-wins; RAR: only against an older-or-equal pending anchor). Owner: parent arbiter (`state_violation_hold` + `pending_raw`/`pending_rar`); detectors are not the drop site. Timing: assert in Layer 4, `violation_ack` clears at `@update_ff`; re-word StoreSetCL §3.2's "exactly once per nuke" as "once per **presented** payload".
**Edits.** Parent §3.5/W9; RAW §3.3 #5; RAR §3.4; StoreSetCL §3.2.
**Flag:** hard-decision HD-1; correctness-relevant for the RAR origin.

### 2.8 Gap 2 — execute-time `squashed`
**Current.** Block §3.1 freezes `squashed` on all three execute ports; StoreUnit §3.9: "`squashed=True` STD calls are dropped"; LoadUnit §1.1 omits it and §3.4 row 1 replaces the bypass with the commit-redirect kill filter. v1 §3.11: skip all memory access, still send `execute_resp(squashed=True)` (so `wakeDependents` runs) and `fu_or_lsq_done_idx`.
**Verified coverage.** A `squashed=True` call can only arrive if the issuing IQ entry survived the squash that set the flag; for a redirect-committed flush that is impossible, and the kill filter reads committed redirect state — so no payload field is needed and **no reachable behavior is lost**. What is missing is only the disposition + the sweep of v1-carrying paragraphs. Consequence to record: the "squashed instructions still wake dependents" obligation is discharged by the redirect (Commit), not by the LSQ — the gate's `wakeDependents` always fires.
**Mechanism.** Invariant: `squashed` is never a pass/fail input; a matching call is dropped with zero effect (kill filter, s3 row 1 / StoreUnit §3.9), an unmatched call executes normally; the redirect supplies completion/wakeup.
**Edits.** LoadUnit §7 + §1.1 note; Block §3.1/§8 delta line; StoreUnit §7.

## 3. Spec-gap flags (route to grill; do not patch around)

| # | Gap | Where silent/conflicting | Why it blocks |
|---|---|---|---|
| SG-1 | Stale stores and address-readiness | PSQ/VSQ have no `stale` notion; RAW releases on `st_addr_ready_ptr`; StoreUnit §3.8 never says whether an already-written `write_addr` is revoked or re-written | A stale store address can release a RAW registration / wake a strict `C_MA` waiter ⇒ Q-13/F-58 class missed detection. Needs HD-4. |
| SG-2 | Parked pass under TLBI | LoadUnit §3.5 (park = s2-only) vs §3.10 ("re-issues from its current stage") | A parked stale pass cannot re-translate ⇒ `tlbi_sync_comp` blocked. |
| SG-3 | DTLB response routing under re-translation | ADR 0022 tag has no epoch/queue bit; nothing distinguishes the re-issue's result from the in-flight original | The stale pass may accept the untrusted PA. |
| SG-4 | AMO LQ-half completion | No owner named; PSQ §3.3 can return `C_SMF`/`C_FF` on the pair | An AMO LQ half whose SC half is parked has no progress path. **Analyzer C owns the AMO pair** — cross-referenced. |
| SG-5 | `non_spec_release` precondition | Block §6.5 states "ROB head + stores drained"; parent §3.3 has no such gate and no spec says Commit computes it (v1's gate was `rob_retire_count == 0 ∧ ¬iew_has_stores_to_wb`) | Structurally safe (in-order drain puts older stores first) but the obligation is unowned. |
| SG-6 | Early-complete × park × probe-skip (item 24's edge) | LoadUnit §3.8 fires `fu_nack` "iff `early_fired`" at s3 park/replay; §5 says probe-skipped passes never early ⇒ never nack. Unstated: `early_fired` persists across the park, nothing excludes a nack per park cycle, and the fire is same-cycle as the pass's re-entry for the next consumer at the same `(cluster_id, iq_local_id)` | Needs a dedupe-vs-per-pass decision (recommend one nack per early). |
| SG-7 | ADR 0041 barrier-marking table | Inherited by citation only; a dual-class CBO/placeholder is uncheckable | Item 12 cannot close without the table's owner pinned. |
| SG-8 | VLEN vs `numLsElem == flowNum(uop)` as a capacity identity | Block §2.1/§2.4/§3.5(a) #1 claim an identity, but a segment uop's element count is unrelated to `MaxFlowNum` | A legal VLEN/EEW/EMUL combination NACKs dispatch; F-10's re-list (Gate 4) is the tracked fix. |
| SG-9 | Probe-skip predicate vs XS `mmio` | Skip is `¬isCacheable(memory_type)` (a physical-attribute classification) where XS's `mmio` is a cacheability hint | Test-visible only (hand-written truth table, Q-9); a v2 boundary, not a v1-inheritance defect. |
| SG-10 | Load-side vs store-side `memoryType` paths are independent | F-62 fixed the store's second-fragment type; the load side is per-pass | Recorded for completeness; no action. |

## 4. Hard decisions for the grill (options + recommendation)

- **HD-0 — batch shape.** (a) all seven ADAPTs in one Gate-1 batch; (b) items 2/4/6 + item 20's statement-only half first (no new state, no port change), then 12/17/20-detail/21. **Recommend (b).**
- **HD-1 — item 21.** (a) literal one-register (drops the held RAR loser — correctness hole); (b) **recommended**: detection-side drop, output-side priority, one class-pending bit, one payload per cycle, StoreSetCL trains per presented payload; (c) two payload registers (removes the latch but re-opens ADR 0003's frozen port). **Recommend (b).**
- **HD-2 — item 17 self-skip.** (a) keep `d_sq == 0` (insert-order dependent); (b) **recommended**: explicit `is_amo_half` + paired-`rob_idx` equality in the query; (c) exclude AMO LQ halves from RAW (rejected — their physical write is still an older store for other loads). **Recommend (b).**
- **HD-3 — item 12.** (a) **recommended**: StoreUnit resolves the placeholder at STA s1, one `fence_store` bit in `write_addr`; (b) fold it into `cbo_type` (breaks ADR 0018's encoding and the `whole_line` RAW match); (c) drop the dual-class instruction (rejected). **Recommend (a)**, contingent on SG-7.
- **HD-4 — item 20 stale store address.** (a) freeze-on-stale (`ctrl.translate_stale` gates the frontier walk; new PSQ state); (b) **recommended if the epoch form lands**: defer-the-write (a stale pass discards its effects and re-translates first; no new state). **Recommend (b)**, else (a).
- **HD-5 — item 20 `tlbi_sync_comp` timing.** (a) **recommended**: v2's "the fresh result clears the mark" + a recorded delta; (b) v1's post-D-Cache clear (safer semantics, expensive without entries). **Recommend (a) + delta.**

## 5. Report format per the skill

**Root cause framing.** v2 removed the two things v1's mechanisms were built on: the per-entry load/store FSM (→ stateless-per-pass pipelines, LRQ causes, park) and entry-materialized state. A surviving mechanism becomes either a *frontier/registration rule* (RAW registration, PSQ ready frontiers, `sq_snap`) or a *cause+owner* pair (LRQ causes, `has_stale`). The failures cluster into three classes: (1) a genuinely stronger replacement still *described* as a carry-over, hiding where the new invariant lives (items 17, 20; Gap 2); (2) a replacement right for the property but with an **unowned edge** the v1 text used to cover (items 2, 6, 21; the SG list); (3) a port/space split making a v1 semantic **unrepresentable** (item 12; item 4's two frontier keys). Class 1 = documentation risk, class 2 = correctness risk, class 3 = encoding risk.
**Evidence.** Quotes ≤5 lines, cited inline. Load-bearing: LoadUnit §3.10, §3.5, §3.8; PSQ §3.6, §3.3; Parent §3.5, §3.1 #3; StoreUnit §3.2 #1c; plus zero-occurrence checks (`stale`/`tlbi` absent from PSQ and VSQ; `is_fence_store` absent from the v2 chain).
**Affected specs/functions (by owner).** LoadUnit `up_s1`/`up_s2`, §3.4 row 1, §3.5, §3.7; StoreUnit `up_sta_s0/s1`, §3.9; PSQ `write_addr` handler, frontier walk, drain no-op classification; VSQ `enq_alloc`, §3.2; Parent `up_violation_arb`, `up_bc_contribute`, dispatch router; VLQ §3.5; RAW P0 `d_sq` + release guard; StoreSetCL training count; DTLBProbeCL E2 addendum.
**Validation-test implications.** New red tests: `test_tlbi_park_reissue.py`, `test_stale_store_frontier.py`, `test_amo_pair_order.py`, `test_admission_bundle_size.py`, `test_dual_class_cbo.py`, `test_violation_second_carrier.py`, `test_squashed_arg_ignored.py`. Regression floor: Block §7 parity suite in **both** §2.2 and §2.4 configs; `rv64ua-p/v/vv-lrsc` violation counts; the Q-8 ±10% window gate re-baselined after Batch-1 (no absolute cycle claim here).
**Spec/ADR refs + flags.** ADR 0003 (HD-1); ADR 0010/P7 (SG, item 2); ADR 0022 (SG-3); ADR 0013/0020 (SG-1/2, HW-unfriendly); ADR 0015/0021 (none; M13 tracked); ADR 0016 (none — coverage verified vs RAR §3); ADR 0024 D1/D3 (SG-4 → Analyzer C); ADR 0027 (none); ADR 0033 §10/§12+Q13 (SG-6); ADR 0039 (none); ADR 0041 (SG-7); ADR 0042/Q-13/INV-RECOVER (HD-2); Q-1/Q-3/Q-5/Q-6/Q-9/Q-10 cited only.
**Out of scope / deferred.** AMO-pair mechanics beyond §2.5's statement (Analyzer C); H1 drain-deadlock classes; F-1/F-2/F-3/F-4/F-7/F-11/F-16/F-22 and the Gate-1/2 lists (already adjudicated); vector capacity re-list (F-10/SG-8, Gate 4); anything needing a frozen-port signature change.

---

## Summary (≤30 lines)

**Verdicts:** 27 items → **KEEP 20, ADAPT 7, REPLACE 0, DROP 0**; 2 gaps → Gap 1 `predicated` **DROP**, Gap 2 `squashed` **ADAPT**; Appendix-1 redefinitions all KEEP (2 with notes: `completed`→`committed` naming; `sqIt`→`sq_snap` losing the AMO self-skip capability).

**KEEP (20):** items 1, 3, 5, 7, 8, 9, 10, 11, 13, 14, 15, 16, 18, 19, 22, 23, 24, 25, 26, 27 — verified compatible, incl. item 13's PA-exact forwarding (no virtual stage exists to disagree with) and item 19's frontier hold = v1's ACTIVE-counts-as-unscanned.

**ADAPT (7):**
- **2** — one `retire_pos`, two queues/two spaces; make the parent the per-receiver translator and the comparison advisory.
- **4** — pin `sq_snap` = post-reservation `phys_enq_ptr` (physical); add the forwarding⊆registration coexistence invariant to INV-RECOVER.
- **6** — admission must subtract within-bundle reservations (the hard raise is a legal path in v2 and impossible in RTL).
- **12** — resolve the dual-class CBO/fence placeholder at StoreUnit STA s1 into one `fence_store` bit.
- **17** — restate (no SC-side scan in v2; RAW registration + nuke is the stronger replacement); make the paired-slot self-skip explicit and insert-order independent (Analyzer C owns the AMO pair).
- **20** — stale set = pipeline passes via an epoch comparison, not an entry array; fixes parked-pass re-translation, response routing, and the stale-store address-readiness hole.
- **21** — split the drop rule (detection side) from the hold (output side); one class-pending bit.

**DROP:** Gap 1 (`predicated` is unreachable given the position-only frozen port and is obsolete with x0-read + LRQ).

**Grill list:** HD-0 batch shape; HD-1 item-21 register shape; HD-2 item-17 self-skip; HD-3 item-12 fence bit; HD-4 item-20 stale-store address (freeze vs defer); HD-5 item-20 `tlbi_sync_comp` timing; plus spec gaps SG-1…SG-10 (highest: SG-1 stale store addresses, SG-2 parked TLBI, SG-3 response routing, SG-4 AMO LQ half → Analyzer C, SG-7 ADR-0041 marking table).
