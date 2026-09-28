# ADR 0021: Multi-Cycle BPU — L1/L2 BTB, Deferred Allocation, Finalize/Retry

**Status: SUPERSEDED by [ADR-0049](0049-l1-l2-multicycle-bpu-design.md) (2026-09-28),
which merges this ADR and its amendment below into one complete design record.
Read this document as history: the amendment block below lists what ADR-0048 and
the 2026-09-27/28 grill made false, and ADR-0049 §4 additionally deletes the
`issue_seqnum` field this ADR's §5 used (seqnum is diagnostic-only).
Originally: Proposed (2026-09-06); amended 2026-09-28. Never implemented.**

> **Re-anchor (2026-09-19):** ADR-0019/0020 were superseded by **ADR-0047**
> (merged, written against the landed 0023/0042/0043/0044/0046 stack). Every
> "ADR-0020 substrate" / "ADR-0019 §N" reference below resolves to ADR-0047
> (interfaces §3, formation §2, rows/training §4, FTQ §5). Where this ADR says
> members predict/vet "against the shared **pre-FT** image", read it per
> ADR-0047 §4: the row stores the **advanced** (next-FT-start) image and the
> one-pass-delayed train convention of ADR-0023/0042 extends unchanged.

> **Amendment (2026-09-27/28 grill).** Rulings S1–S21 and ground rules GK-1/GK-2
> are recorded in
> [`2026-09-26-plan-set-l1-l2-tage.md`](../../plans/2026-09-26-plan-set-l1-l2-tage.md)
> — the derivations live there; this ADR stays the decision record. ADR-0048
> (resolve-time training) invalidated several sentences below, and the grill
> superseded several more:
>
> 1. **§1 "Training and installs" names events that no longer train.** Both the
>    commit walk and the corrective squash ceased to be training events under
>    ADR-0048; the antecedent of "always allocates in L2" is the **resolve event**
>    (`resolve_req`, BPU v2 §3.8). Not cosmetic — `L1 ⊆ L2` is maintained by
>    whichever event allocates.
> 2. **§4's "one stored image serves both predictors' training" is false for a
>    path-history TAGE** (ADR-0048's two-history correction). Direction GHR and TAGE
>    path history are two registers with two advance rules; only the direction image
>    is shared. §2's "against the **lookahead GHR** pre-FT image" now names the
>    *direction* view; TAGE indexes on the **lookahead path history** (S2).
> 3. **§6's BPU→BAC path list omits the provisional response**, which S1 makes
>    unavoidable: stage 1 returns `{in_flight_id, window_base, terminal_idx, end_pc,
>    pred_target}` so BAC's lookahead advances before finalize. BAC keeps a separate
>    lookahead state set and its `bacPC`/FTQ react **only** to finalized results, so
>    `shadow ← front` on retry is exact by construction rather than by argument.
> 4. **§5's in-flight record lacks the path-history image** (S3): it is
>    `{aligned_base, saved_tos, issue_seqnum, tag_image}`, and finalize allocates the
>    row checkpoint **from that copy** — `front@finalize ≠ image@issue` whenever more
>    than one window is in flight, which is the steady state.
> 5. **§2/§4 never said the obvious negative:** today's `_next_ghr` is *not* usable
>    as the lookahead view (it is re-initialised from `_state_ghr` every pass), so
>    the lookahead registers are new state, ~`numTables × log2(tableSize)` for a TAGE
>    path history.
> 6. **§9's configuration surface is stale.** There is **no single-cycle TAGE**
>    (GK-2 — TAGE and the multi-cycle configuration land together); cPred-L2 is
>    **selectable {gshare, TAGE}**, gshare first (S20: phase 2A builds the transport
>    with a gshare L2, phase 2B adds TAGE); cPred-L1 is gshare **or** bimodal
>    (composed and tested both ways); and **L1 answers in the cycle it is asked** —
>    `predict_latency` is L2's and stays latency-generic (S9).
> 7. **§5's bound carries a factor**: in-flight windows ≤ `predict_latency ×
>    maxFTPerCycle`, with `maxFTPerCycle = 1` (S18, the value the frontend asserts),
>    so the product is `predict_latency` as written.
> 8. **Deferred allocation is a ruling, re-confirmed against a contrary ground-rule
>    draft** (GK-1 as amended): the BB row **and** its checkpoints allocate at
>    finalize from the carried image; in-flight windows own no row, so nothing needs
>    a speculative-row release path, I2/I4's 1:1 accounting is unchanged, and
>    `hist_full` becomes a **finalize stall** rather than a predict reject (S7a). The
>    **anchor law moves stage** with it: every squash/resteer anchor names a row that
>    finalize created, and the lookahead domain holds **no row concept at all** (S7).
> 9. **Two rules below depend on and did not state**: the L2 stage **vets every
>    BTB-resident member** (S15), with the conflict-free partition — **bank bit from
>    the PC's 2-byte slot field, folded history only in index bits above it** — and
>    the same 2-byte resolution on the L1 counter side via the slot fold (S21, BPU v2
>    §1.6.2, landed). Interior members recompute provider/alternate; only the
>    terminal's are stored (S16). TAGE update policy is classic uroom-gated
>    allocation with no global useful-bit reset (S17).
> 10. **Installs are two triggers, one priority** (S5/S19, gated by §7's
>    visibility law): *outcome-driven* at the **resolve** — allocate-if-absent in L2,
>    update-if-**disagreeing** in L1 (this is BPU v2 §3.5 condition 5b as amended by
>    S6) — and *capacity-driven* at the **finalize**, an L2-hit/L1-miss fill that
>    fires **independently of the retry decision**. On a port collision the fill wins
>    and the update is dropped, because L2 is the authoritative copy and L1 can
>    refill on the next mismatch (S19).

## Context

The one-cycle configuration (ADR-0019 phase 2 on the ADR-0020 substrate)
sustains one FT per cycle but is capacity-bound: a small L1 BTB misses, and in
the taken-only scheme a miss predicts fall-through. This ADR adds the
**multi-cycle configuration**: a large **L2 BTB** accessed in parallel with L1
(giving L2 the full `predict_latency` cycles), a **lookahead FT PC** that
keeps issuing one FT per cycle through L1 misses, and **deferred allocation**
— provisional predictions touch no state, so an L2 hit or a direction
disagreement is repaired by a **retry** (restore the lookahead views and
re-predict) instead of a squash.

The design was reviewed question-by-question (Q1–Q10, 2026-09); every
mechanism below is grounded in that review. Substrate: ADR-0020 (window
storage, FT requests, whole-FT prediction); formation semantics: ADR-0019;
history policy: ADR-0013 as revised. Excluded: L2-related changes were kept
out of ADR-0020 by scope; they are specified here.

## Decision

### 1. L1/L2 structure and roles

- **L1** — the ADR-0020 window-organized BTB, unchanged: aligned-key window
  entries, per-set shared target slots, evict-to-admit, 1-cycle access,
  sustains 1 FT/cycle.
- **L2** — the **same** window-structured storage with more capacity:
  `L2Entries = 16 × L1Entries`, `L2Ways = 8` (both configurable). Fully
  pipelined: accepts one request per cycle, returns **in-order** responses,
  latency = `predict_latency` cycles (default 2; the design is
  latency-generic).
- **Parallel access**: the L1 and L2 BTBs are probed in the same cycle with
  the same window key — L2 simply uses its full latency. An L1 hit does not
  cancel the L2 probe (the response is discarded — see §5).
- **Training and installs**: every training event (commit walk, corrective
  squash) **always allocates in L2** (evict-to-admit); **L1 is
  update-if-present only** — training does not allocate in L1. L1 fills via
  the lookup path: an L2 hit installs the window into L1. **Alignment
  invariant**: a window resident in both is updated by every training event,
  so L1 ⊆ L2 and L1 eviction never loses a branch.
- **Flush**: `flush_req` clears both arrays (conservative; a flush that
  cleared L1 only would let stale L2 entries re-install into L1 on the next
  probe).

### 2. The lookahead pipeline — per-FT lifecycle

- **Cycle N (L1 stage).** One FT window request to L1 + L2 in parallel;
  cPred-L1 batch-predicts the window's records against the **lookahead GHR
  pre-FT image**; the provisional combined FT is formed (ADR-0019 §1).
  **Provisional state touched: the lookahead FT PC, the lookahead GHR
  (multi-bit provisional insert), the shadow RAS (terminal push/pop).
  Nothing allocates** — no FTQ entry, no `bb_idx`, no hist row, no
  checkpoint, no front mutation.
- **Cycle N+1 .. N+`predict_latency`−1 (L2 stage).** The L2 BTB response and
  cPred-L2 batch vetting (all members, shared pre-FT history — ADR-0019 §5/§6)
  land. Three outcomes:
  (i) **L2 miss + all members agree** → finalize;
  (ii) **L2 hit** (a branch L1 missed) → retry;
  (iii) **any member's direction disagrees** → retry.
- **Finalize (strictly in order):** ONE hist row + checkpoints (front pre-FT
  images); the **front GHR takes the multi-bit shift with final directions**
  (TAGE path history likewise); front RAS absorbs the terminal ops; ONE
  **FTQInsertReq-shaped finalized record** is emitted to BAC (§6); the
  window's in-flight record is dropped.
- **Retry.** Restore lookahead FT PC, lookahead GHR ← front, shadow RAS ←
  front (tos-bounded copy); discard all younger in-flight windows and their
  outstanding probes; **re-form the FT from the L2 record** using the
  cPred-L2 directions already computed — no second predictor lookup. The
  re-formed FT may have a **different shape**: a leading member re-graded
  taken becomes the terminal, shrinking the FT to `[start, that branch)`.
- **In-order invariant (load-bearing):** L2 responses arrive in order;
  finalizations happen in order; retries always target the **oldest
  in-flight** window. This is what makes `shadow ← front` an exact restore —
  the shadow is always front + the in-flight windows' deltas in order.
- **Throughput:** 1 FT/cycle through direct-branch and fall-through windows;
  taken-return and indirect windows advance the lookahead at N+2 (RAS/iPred
  access starts on the 2nd cycle) — 1 FT/2c for those classes, accepted.

### 3. Deferred allocation

- Provisional predictions **allocate nothing** and mutate **no front state**.
- **All allocation relocates to finalization**: hist row, per-predictor
  checkpoints, `bb_idx`, FTQ insert. The checkpoint/hist_buf/`squash_to`/
  commit-walk machinery is otherwise unchanged (ADR-0019 §4–§5) — it simply
  fires for finalized predictions, which are exactly the ones that survive.
- Consequently **no retry rollback machinery exists for allocation**: there is
  never a wrong-path checkpoint to free. Decode resteers and commit squashes
  restore front state via today's `squash_to`, then **reset shadow ← front**
  and kill all in-flight windows (everything provisional is younger than any
  decode/commit event by construction).
- Decode placeholders anchor on finalized rows (`condBbIdx` = shared
  `bb_idx`) — unchanged from ADR-0019 §7.

### 4. Two-view GHR and shadow RAS

| View | Advanced by | Consumed by | Restored |
|---|---|---|---|
| **Front GHR** (record of record) | finalization — final direction bits, program order, multi-bit | commit walk, `squash_to`, checkpoint capture | — |
| **Lookahead GHR** | L1 lookup — provisional bits, multi-bit | cPred-L1 index | ← front on retry |
| **Front RAS** | finalization — terminal push/pop | checkpoints, `squash_to` | — |
| **Shadow RAS** | L1/L2-stage terminal push/pop | provisional return targets | ← front on retry (tos-bounded copy) |

- **Exactness invariant**: `lookahead GHR ≡ front GHR (low W_L1 bits) ⊕
  in-flight windows' provisional bits, in order`; the RAS analog holds
  (shadow = front + in-flight deltas). Retries target the oldest in-flight
  window, so `shadow ← front` discards exactly the in-flight deltas.
- **cPred-L1 checkpoint image**: the narrow (`W_L1`-bit) pre-FT history. It is
  derivable as the low `W_L1` bits of the front image (both views record the
  same all-branch-over-BTB-visible bit sequence, per ADR-0013 revised) — one
  stored image serves both predictors' training. (Implementation may instead
  store the narrow image explicitly; both are conformant.)
- **Policy**: all-branch over BTB-visible branches in both views (ADR-0013
  revised); invisible branches shift nothing in either view.
- **iPred — finalize-lagged (decided)**: iPred's speculative history shift
  (`ipred_spec_update_req`) fires at **finalization**, not at prediction. Its
  provisional phase is fully read-only (lookup only; the checkpoint allocates
  at finalization; `target_cache` is only touched by `correct_req`). iPred
  needs **no retry restore**. Accepted cost: in-flight indirect lookups use
  history missing the last `predict_latency` cycles' branches.
- **bimodal**: no history at all — batch lookups only, nothing to restore.

### 5. Retry validation, outstanding tracking, backpressure

- **In-flight window record** (per outstanding probe): `{aligned_base, saved
  tos, issue_seqnum}` — the lookahead GHR delta is implicit in the front+in-
  flight ordering.
- **Outstanding bound**: in-flight count ≤ `predict_latency`. By Little's law
  at 1 FT/cycle the in-flight count *equals* the latency in steady state, so
  the bound, the latency, and the skid depth are **one unified configuration**:
  `predict_latency`.
- **`bpu_predict_req_ready`** deasserts when the in-flight count reaches
  `predict_latency`, or transitively when finalization stalls on `ftq_is_full`
  (FTQ full → finalize stalls → L1 stage stalls).
- **Skid buffer**: depth = `predict_latency`. L2 responses keep arriving
  during stalls (a pipelined array cannot pause); a **hit** landing mid-stall
  fires its retry bookkeeping immediately (register-only restore) and holds
  the re-predict until the L1 stage resumes; responses are never dropped for
  lack of buffering.
- **Response validation**: a response is processed only if its window is still
  in-flight and still the oldest; responses for windows discarded by an older
  retry or a global squash are dropped. A global squash clears the skid and
  all in-flight records.

### 6. Finalization ownership (Q9, option a)

- **BPU owns the finalize stage**: L2/cPred-L2 response consumption, the
  agree/retry comparison, the in-flight counter + skid buffer, retry
  bookkeeping (predictor-side restores), **all allocation**, front commits.
- **New BPU → BAC paths**:
  1. **Finalized-record stream** — records are **FTQInsertReq-shaped**. The
     shapes carry identical information (the FTQ shape is the raw components
     plus BPU-derived assembly: terminal selection, `end_pc`, `pred_target`,
     the allocated `bb_idx`); BAC inserts verbatim.
  2. **Retry signal** — carries the retry window identity; BAC restores its
     lookahead FT PC and discards younger in-flight window records.
  3. **`bpu_predict_req_ready`** — from the in-flight counter (§5).
- **BAC**: issues L1-stage window requests, consumes `ready`, inserts
  finalized records into the FTQ, restores the lookahead PC on retry.

### 7. Install-visibility acceptance gate

The install→lookup visibility defect (an update issued in cycle N is invisible
to a cycle-N+1 lookup; candidate root causes: the CallerIfcCL→CalleeIfcCL
forwarder breaking the `M < U` constraint chain — see
`plans/2026-08-06-plan-set-sd-frontend-deadlock.md:127` — and missing
cross-component `U(up_ff) < U(consumer)` ordering) is being fixed by a
parallel effort. Because ADR-0020/0021 refactor the same code, the fix is a
**standing acceptance gate re-verified after every refactor**:

- Unit: BTBCL update at tick N → lookup at tick N+1 **hits** (the inverse of
  the N+2 behavior observed 2026-09-05).
- Composed: `rv64ui-p-bne` trace — freshly installed PCs re-probed at N+1 hit.
- The restart path depends on it: the post-retry re-predict must read the
  freshly installed L1 entry.

### 8. Parameters

| Parameter | Default | Meaning |
|---|---|---|
| `predict_latency` | 2 | L2 response latency; **also** the in-flight bound K and the skid depth (unified — Little's law) |
| `L2Entries` | 16 × `L1Entries` | L2 capacity |
| `L2Ways` | 8 | L2 associativity |
| `W_L1` | 10 | lookahead GHR width (cPred-L1) |
| `cPred-L1 counters` | 1024 | small gshare table |
| L2 slots per set | `FT_SIZE/min_inst_size` | Same shared-slot scheme as L1 |

### 9. Configuration applicability

- The multi-cycle configuration is a new BPU mode: `L2Enable`,
  `predict_latency`, cPred-L1 selection (**gshare** default — the lookahead
  GHR applies; **bimodal** trivially supported — no history, nothing to
  restore), cPred-L2 = TAGE (batch vetting).
- The one-cycle configuration is unchanged (ADR-0019 phase 2 / ADR-0020); the
  configurations share the ADR-0020 interfaces and the ADR-0019 formation
  semantics.

### 10. Test plan

- **Unit**: L2 pipelined in-order responses (latency generic); evict-to-admit
  on L2; L1 update-if-present (training does not grow L1); retry restore
  exactness (lookahead GHR and shadow RAS vs front, multi-bit deltas);
  finalize allocation (SM occupancy — zero provisional allocations); stale-
  response discard; backpressure at `predict_latency`; flush clears both.
- **Acceptance gate (§7)**: install-visibility test re-run after every
  refactor.
- **Block**: end-to-end multi-cycle BPU in the composed core; FTQInsertReq-
  shaped stream → FTQ round-trip; retry re-forms an FT of different shape;
  riscv-tests regression; branch-dense and loop microbenchmarks (restart rate,
  effective FT/cycle); `PYMTL3_SCHED_PERM_SEED` sweep over the new
  cross-component constraint pairs (finalized-record stream, retry signal).

**Related:** ADR-0020 (substrate — window storage, FT requests, whole-FT
prediction), ADR-0019 (combined-FT formation semantics), ADR-0013 (revised
2026-09-05), ADR-0014, ADR-0015, ADR-0016. Precedents: Alpha EV8 (Seznec et
al., ISCA 2002 — 2-cycle pipelined batch predictor), Reinman/Calder fetch-
directed prediction, Zen 5 2-ahead predictor (Chips and Cheese, 2025).
