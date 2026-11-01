# Commit / ROB — Spec + CL Implementation Consolidated Review (2026-10-28, **updated 2026-10-30**)

**Scope:** `block_spec_cl/Commit_Block_Spec.md`, `block_spec_cl/ROB_Block_Spec.md`,
`pymtl3/o3/commit_cl.py`, `pymtl3/o3/rob_cl.py`, adjudicated against
`superpowers/o3_control/adr/0001–0010`, `superpowers/o3_control/CONTEXT.md`, and the
cross-area ADRs/plans the specs cite (0034/0040/0042/0043/0046, ADR-0048, and the plan-sets
2026-08-24/25, 2026-09-05, 2026-09-25/26/28/29).

**Method:** one independent reviewer (main agent), full read of both specs and both CL files
(rob_cl.py 3181 lines, commit_cl.py 3926 lines). No other review report in `docs/reviews/`
was read. Four axes: (1) spec consistency/clarity/self-containment/coherence, (2) hardware
friendliness, (3) functional correctness, (4) spec↔CL match and missing function statements.

**Update 2026-10-30:** the two block specs were revised with the existing ADRs/plans as the
ruling record (multi-commit plan-set 2026-09-26 Rev 3 HD-1…HD-8; P6/P7/P8 rulings D1–D7;
P1/P2 rob_idx identity; plan-set 2026-08-24/25 interrupt/MCE + head-time trap generator;
ADR 0040 §4; ADR 0043 §20 G-38/G-49; m3 trap-latency convention; ADR 0002/0008). Review
findings that a ruling settles are marked **RESOLVED (spec updated)**; everything a ruling
does not settle is **OPEN** below and re-assessed against the four questions.

**Verdict after the update:** the spec set is now internally consistent and describes the live
mechanisms (batch commit, position keys, SRE cancel, fault slot, head-time trap generator,
core-owned interrupts). The remaining truth gaps are all on the CL side of the ledger — the
largest being the spec'd-but-unimplemented G-38 `vsq_snap`/`lq_snap` emission — plus one
unruled design question (trap/interrupt head register accounting) and the known unruled
SMT/hygiene items.

Severity: **H** = correctness or spec-truth hazard, **M** = real gap, **L** = hygiene.

---

## 0. Disposition of the 2026-10-28 findings

### RESOLVED by ruling + spec update (2026-10-30)

| # | Finding | Ruling applied | Spec change |
|---|---------|----------------|-------------|
| A1 | ROB §3.6.1 pseudocode contradicted its P7 amendment (head-start vs `ckpt_slot_index`) | ADR 0010 (defect B2) | §3.6.1 rewritten: start = `head_ptr`, stop = `alloc_no > SQ_pos`, B2 warning, skip-already-squashed |
| A2 | ROB §3.6.2 Phase-3 pseudocode (`seqnum <= SQ` stop) contradicted the narrative/CL | Revisions 6i/6j + ADR 0046 | Old pseudocode retired; the free-on-complete algorithm (`in_range ∧ can_commit ∧ ¬reclaimed`, `reclaimed` bit, scan-based `free_done`) is now normative |
| A3 | Commit §3.10 FIP `MaxDestRegs` reservation contradicted ADR 0002 | ADR 0002 (strict priority, no reservation) | §3.10 rewritten |
| A4 | Commit §2.4 "commitWidth is structurally 1" stale | plan-set 2026-09-26 Rev 3 HD-1…HD-8 | §2.4 "Commit bandwidth" paragraph; §3.2 batch-mode note; §3.3 batch stop conditions; §3.4 batch actions (bulk rmap, batch-tail aggregates, HD-8 LSQ pops); §4.2 latency row |
| A5 | Commit §3.5 `clear canCommit` stale (deadlock if applied) | Fix 11 (release path) | §3.5 pseudocode corrected + rationale |
| A6 | Interrupt guard/head-retire diverged with no ruling | plan-set 2026-08-25 P-A + 2026-08-14 Decision 2 (take at ROB head; head retire is part of the ruled flow) | §3.11 rewritten to the ruled capture→take flow; gem5 empty-guard superseded. **Dest accounting stays OPEN** (see O-1) |
| A7 | Commit §1.9 `int_controller_*` interface dead | plan-set 2026-08-25 G-A | §1.9 rewritten: `interrupt_in` + core-owned `csr_read`/`trap_write`; old rows struck |
| A8 | Commit §3.4 step 2 commit-time MiscReg update vs impl | HD-6 / WB-G4 / ADR 0050 | §3.4 step 2 states the no-commit-time-CSR-write convention |
| A9 | Trap-latency counting off vs §4.2 | m3 ruling (`trapCount = trapLatency`; bus at N+trapLatency+1) | §3.6 step 4 states the convention; §4.2 marks the CL cycle-accounting deviation **OPEN (O-5)** |
| D-1 | Multi-commit batch algorithm absent from spec | HD-1…HD-8 | Now specified across §2.4/§3.2/§3.3/§3.4 (stop conditions, bulk RenameMap call, batch-tail aggregation, HD-8 LSQ call) |
| D-3 | SRE-exhaustion `ack=False` un-spec'd | ADR 0034 §2 / ADR 0046 §3 | ROB §1.1 (3-condition ack) + §3.1 insert pseudocode |
| D-4 | Interface/transport fields missing | P1/P7/P8, ADR 0034, HD-1 | ROB §1.2/§1.3/§1.5/§1.6/§1.7 (sre_id, rob_idx, alloc_no, `(slot, prev)` boundary transport, head-batch export, P7/P8 window exports) |
| D-5 | Shared per-thread fault slot un-spec'd | ADR 0040 §4 M2 | ROB §2.2 note + §3.5 walk release + §3.2 retire release |
| D-6 | Head-time trap dict generator, csr_read/trap_write, trap_pc etc. un-spec'd | plan-set 2026-08-24/25 (G-B…G-E), ADR 0040 | Commit §3.6 generator note; §1.9 ports; §2.1 state rows |
| D-7 | Resolve-join / P7/P8 bc-bus extensions missing from §1.6 | ADR-0048 §5/§6 + 2026-09-29 amendment; P2/P7/P8 | Commit §1.6 rows added (`bc_bb_idx`, `bc_commit_bb_idx`, `bc_trap_squash`, `bc_resolve`, `(slot, prev)` pair, pos/tail_pos, window exports); ROB `rob_peek` port |
| D-8 | `reclaimed` gate (6j), skip-squashed, `(slot, prev)` on ROBSquashReq, `bc_thread_exiting` transport | 6i/6j, ADR 0010 | ROB §1.6/§3.2/§3.5/§3.6.1 |
| D-13 | rob_idx re-key of find/WB/nonSpecInstReady un-reflected | P1/P2 | ROB §3.3/§3.7, Commit §1.2/§1.6/§3.5 |
| D-14 | `bc_squash_inst` payload shape | bpred arc / I6 | Commit §3.7 pseudocode (thin payload + `bb_idx` recovery) |
| B4 | Spec said CAM where HW is direct-index | P1 identity property | ROB §3.3/§3.7 now state the direct-index contract |

### OPEN (no ruling settles these — 2026-10-30)

| # | Severity | Issue | Status |
|---|----------|-------|--------|
| **O-1** | **H** | **Trap/interrupt head destination-register accounting (old C1/C2).** The faulting/MCE/interrupted head retires with no RenameMap/FreeList effect; the trap boundary (`head − 1`) excludes the head, so its `newPhysReg` is neither committed nor reclaimed → one leaked phys reg per taken trap with a dest-bearing head; an un-executed store retired at interrupt-take orphans its SQ entry. G-49 rules the fault variant's fix (dest commits its partial via §3.4 step 1) but the CL does not implement it (O-2); the **interrupt** variant is unruled (reclaim-squash-like vs commit-per-G-49). Annotated OPEN in Commit §3.6/§3.11 | Needs grill ruling + CL fix |
| **O-2** | **H** | **G-38 squash emission not implemented (old D-2/D-9).** `vsq_snap`/`lq_snap` entry fields + `rob_read_entry_*` + the emission are ruled LIVE (ADR 0043 §20 G-38, kept in both specs) but **absent from the entire CL** (zero matches in `pymtl3/o3/`) — the LSQ fan-out range contract cannot be satisfied through the current interfaces | CL implementation gap |
| **O-3** | **H/M** | **G-49 trap-entry destination commit not implemented** — the faulting head retires without the ruled RenameMap partial-commit (Commit §3.6 marks it OPEN) | CL implementation gap |
| **O-4** | **M** | **SMT>1 squash serialization (old C3):** only one `rob_squash` request dispatched per cycle; a second same-cycle thread squash is dropped → permanent `ROBSquashing`. Masked by `MaxThreads=1`. No ruling | Unruled; masked |
| **O-5** | **M** | **Trap-latency cycle accounting (old A9):** the CL countdown boundary deviates from the ruled N+trapLatency / N+trapLatency+1 table (`trapLatency > 1` path is 1–2 cycles late; the shipped `trapLatency=1` fast path fires at N+1). Spec convention now fixed; CL needs alignment or a ratified amendment | CL alignment |
| **O-6** | **M** | **Dead/unpopulated Commit signals (old D-10/11/12):** `bc_serialize_after_active` never asserted (live carrier: `bc_serialize_after_squash`); `bc_strictly_ordered_load` unpopulated; `canHandleInterrupts` hardcoded True; `avoidQuiesceLiveLock` logic absent; `syscallRetryLatency` unused; drain interface unwired; startup broadcast absent. Now annotated in the spec (§1.6/§3.4/§3.11/§3.12) | CL gaps (known) |
| **O-7** | **M** | **HW cost of `free_done` (old B1):** the walk-completion test is a full live-window scan with per-entry `_alloc_no_of` + up-to-4 SRE compares every walk cycle (ROBSize×SREs comparators in one cycle). Spec defines the semantics but offers no cost-reduced alternative (counter / incremental watermark / multi-cycle scan) | Design guidance open |
| **O-8** | **M** | **Bulk RenameMap forwarding chain (old B2):** one cycle carries up to `N_commit = 16` entries with intra-call forwarding `0..i-1` (a 16-deep ripple into the FreeList frees). Ruled as-is (HD-5), but no staging/level-balancing guidance for RTL | Design guidance open |
| **O-9** | **L/M** | **Throughput caps undocumented as trade-offs (old B3):** one fetch-BB per batch (HD-4), head-time actions 1/cycle, trap entry ≥2 cycles. Spec now states the batch rules; an explicit throughput model is still absent | Doc open |
| **O-10** | **L** | **Code hygiene (old C4–C7):** `up_rob` mirror-loop indentation leak (rob_cl.py:1882-1908, masked by MaxThreads=1); `_pending_free_walk` tuple-shape drift; per-iteration `_rmap_seq` reset (debug-only); duplicate retire preview/ff loops | CL cleanup |
| **O-11** | **L** | **CONTEXT.md staleness (old A13):** "Commit throughput 1/cycle", Known Gaps #2/#5/#8, `OldestReady` in the policy list, `tcSquash` in the priority list | Doc cleanup (out of the two block specs) |
| **O-12** | **L** | **Historical tombstones in live specs (old A11):** superseded ledger record (ROB §3.6.3) and struck §1.6 rows remain inline. Deliberately kept for traceability but they are reading hazards | Optional compaction |

---

## 1. Spec quality — consistency, clarity, self-containment, coherence (re-assessed)

- **Internal consistency: FIXED.** The two self-contradicting pseudocode blocks (A1/A2) are gone; §3.6.1/§3.6.2 now describe exactly the mechanism the CL implements (head-start replay; SRE-union + R5 + free-on-complete + `reclaimed` + scan `free_done`). The FIP reservation contradiction (A3) and the `clear canCommit`/`commitWidth=1` staleness (A4/A5) are gone. Remaining contradictions: none known.
- **Clarity: improved.** Batch semantics have one authoritative home (§3.2 batch note + §3.3 stop table + §3.4 actions); the interrupt flow is a single ruled sequence (§3.11); the trap path gains the head-time generator note (§3.6). The `rob_retire_ack` vs `count_actual` and the `(slot, prev)` boundary transport are now stated at the interfaces.
- **Self-containment: improved, not complete.** Ruling digests are now inline (HD-1…HD-8, P-A/G-A…G-E, G-38/G-49 effects, m3 convention), so the block specs no longer *require* the plan-sets to follow the logic. They still *cite* ADR 0042/0043/0048 for soundness proofs — acceptable practice, but a reader cannot verify §3.7's zero-margin argument without ADR 0042 (unchanged, low).
- **Coherence:** OPEN-O-12 (tombstones) is the only readability complaint left.

## 2. Hardware friendliness (re-assessed)

- **CAM minimization: GOOD now.** The specs state the direct-index property (`rob_idx` = slot ⇒ WB/find/peek/reclaim are decodes, not CAMs) (B4 resolved). The genuinely wide structures remain O-7 (`free_done` reduction) and, at the commit stage, O-8 (16-deep rmap forwarding).
- **Logic-level balance: OPEN (O-7/O-8).** `up_commit`'s head-read → batch-stop → bulk-rmap → FL-free chain and the ROB's window-scan `free_done` are the two deepest cones; both are documented semantics without staging contracts. CommitWidth is configurable (G-57) which is the natural throttle.
- **Throughput/latency: ruled and documented.** Full-width batch (HD-1), one LSQ call per cycle (HD-8), single bulk rmap call (user ruling 2026-09-28), 1-cycle WB→commit (ADR 0004), small FIP + back-pressure (ADR 0002). The remaining caps (one BB/batch; head-time actions 1/cycle; trap ≥ 2 cycles) are inherent to the ruled design — O-9 only asks for an explicit throughput statement.

## 3. Functional correctness (re-assessed)

- **GOOD (unchanged):** SRE cancel test + raising checker (matches §3.7 exactly); squashed-only drain guards (incl. 6j); FIP conservation asserts at the true discard sites; RR+inline backfill; P7/P8 position keys with F1/F2 asserts; batch truncation at a same-cycle IEW-squash boundary (double-alloc hazard correctly handled); fault-slot oldest-fault immunity (now spec'd, ROB §2.2).
- **OPEN — register accounting at trap/interrupt head retire (O-1, was C1/C2):** the one real resource-leak class left. Fault variant: implement G-49 (O-3). Interrupt variant: needs a ruling (recommended: treat the retired interrupted head as squash-like — free its `newPhysReg` via FIP; committing it per G-49 would publish a never-executed dest to the handler).
- **OPEN — SMT>1 (O-4, was C3)** and **trap-latency cycle accounting (O-5)**.
- **OPEN — hygiene (O-10, was C4–C7):** latent, all masked at `MaxThreads=1` / env-gated.

## 4. Spec ↔ CL match (re-assessed)

- **Spec-side gaps: CLOSED.** Everything the CL implements is now spec'd: the batch algorithm, SRE assignment/exhaustion, P1/P7/P8 transports and window exports, the shared fault slot, the head-time trap dict generator + delegation, the core-owned interrupt flow, `rob_peek`/resolve-join carriers, `reclaimed`/6j, `(slot, prev)` boundaries, perf fields, `trap_pc`/`cmt_simple_bb_idx` state. The find/WB/nonSpec keys are re-keyed to `rob_idx` in text as in code.
- **CL-side gaps (spec'd, not implemented):** O-2 (G-38 emission — the biggest), O-3 (G-49 dest commit), O-6 (dead/unpopulated signals), plus O-5's cycle accounting. Each is now marked OPEN at the exact spec site, so the specs are truthful about the divergence instead of silently disagreeing.
- **Verdict:** the spec set is now a safe source of truth *about the design*; the residual mismatches are one-sided (CL lags the ruled spec) and enumerated.

---

## 5. Recommended next actions (priority order)

1. **Grill O-1** (interrupt-head dest accounting) — the only unruled design question; recommended mechanism: squash-like reclaim of the retired head's `newPhysReg` (interrupt), G-49 commit (fault).
2. **Implement O-2 (G-38 emission)** — `vsq_snap`/`lq_snap` entry fields, `rob_read_entry_*`, Commit emission alongside `ic_squash_rob_idx`; then re-verify the LSQ fan-out contract.
3. **Implement O-3 (G-49)** together with O-1's fault side; add a trap-with-dest regression (free-list conservation assert should catch recurrence).
4. **Align O-5** (trap-latency cycle accounting) with a cycle-exact test at `trapLatency` ∈ {1, 2, 4}.
5. **O-4/O-6:** either implement (SMT squash dispatch; `bc_strictly_ordered_load`; `canHandleInterrupts`) or strike the signals from the spec — do not leave them silently dead.
6. **O-7/O-8/O-9:** record RTL-derivation guidance (incremental `free_done` or a reclaimed counter; staged old_phys return; throughput statement) as a short "RTL notes" subsection.
7. **O-10/O-11/O-12:** code hygiene pass + CONTEXT.md refresh + optional tombstone compaction.

*End of review (updated 2026-10-30).*
