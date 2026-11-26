# ADR 0057: Per-Class Writeback, the Decoupled Branch Report, and the Buffered Training Path

**Status: Accepted (drafted 2026-11-25 from the grill record; accepted by
the user 2026-11-25, Phase 2 implementation started the same day).** Plan:
[`2026-11-25-plan-set-act4-resolve-slot.md`](../../plans/2026-11-25-plan-set-act4-resolve-slot.md).
Supersedes or amends ADR-0010, ADR-0033, ADR-0048 §5/§7, and ADR-0050 D6 —
enumerated in the Supersessions section below.

## Context

Functional ACT4 M-mul-00 / I-add-00, run under pymtl3's default
nondeterministic block order, die early with `AssertionError: IEWCL: resolve
slot already occupied (tid=0)`. The resolve channel is contractually one
resolved branch per thread per cycle (ADR-0048; BAC v2 §1 — a full resolve
slot fails the run, never silently dropped), and IEW holds a single
`pending_resolve[tid]`. But WriteBack's `up_process` drains its 8-slot
completion buffer at a shared `WritebackWidth = 2` per cycle **in slot
order**, firing one resolve per branch it processes: two branches that
completed in different cycles are re-batched into one processing pass, and
the second resolve hits the occupied slot. ADR-0048 §7's premise — one
resolve per cycle because `IssueWidth_Branch = 1` — equated the *issue*
rate with the *processed-completion* rate; the buffered drain does not
preserve issue spacing, and no spec text obliged the producer to serialize.

The investigation the failure triggered found the defect is one instance of
a single disease — a shared channel whose width was derived from the wrong
rate, silently absorbing the difference:

- **The shared writeback budget can defer a branch report indefinitely.**
  Every processed bundle, squashed ones included, consumes the one global
  2/cycle budget, which all FU classes share. There is no bound and no
  aging; only the 8-slot buffer caps the backlog. A normal branch writes
  no register, yet its report to the frontend is throttled by a register
  writeback width.
- **The IEW transport bundles a resolve onto foreign squash messages.**
  IEW arbitrates its three message arms by fixed priority and attaches the
  first thread's pending resolve to whatever message goes out. A branch
  *older* than a memory-violating load, whose resolve rides the violation's
  message, is discarded by Commit's foreign-squash suppression — the
  message's squash slot names the load, never the branch — with **no census
  counter**: a correct-path branch loses its training silently. The
  arbitration state is itself unsafe: the deferred-mispredict buffer is
  overwritten unconditionally (no assertion, unlike the resolve slot), so
  a violation-deferred corrective can be silently replaced by a younger
  mispredict, and the buffers are global singletons rather than per-thread.
- **The scoreboard's pending set is sized from the processing rate while
  its callers fire at the production rate.** Since ADR-0033, `sb_setReg` is
  fired by FUPool/LSQ at completion, uncapped; the pending-writeback set
  holds `WritebackWidth × MaxDestRegs` = 4 requests for *all classes
  combined*. A cycle in which more than four register writes complete —
  an FP op alone calls twice — silently drops the excess: a wakeup that
  never registers, a dependent that waits forever. A lost wakeup is a hang
  with no error anywhere.

Two premise facts bound the redesign. The branch cluster has **2 BranchFUs**
plus 1 CsrSFU; the ≤1/cycle branch rate came from `IssueWidth_Branch = 1`,
so the second BranchFU is unreachable dead capacity. And a bundle carries
**at most one dest per register class** (≤2 dests in ≤2 classes overall,
the exact subset varying per instruction), which makes per-class port
arithmetic exact rather than approximate.

## Decision

### 1. Per-class writeback widths replace the global cap

The global `WritebackWidth` is deleted as a processing cap. WriteBack
processes under **per-class widths**, and every width is a **formula over
existing parameters — never a hardcoded literal**:

```
WritebackWidth_Int    = NumFUs_Int + DcacheReadPorts + 1     (= 10)
WritebackWidth_Float  = NumFUs_Float + DcacheReadPorts       (= 7)
WritebackWidth_Vec    = NumFUs_Vector + VLoadPorts           (= 4)
WritebackWidth_FFlags = NumFUs_Float                         (= 4)
WritebackWidth_<VecElem, VecPred, Mat> = IssueWidth_Vector    (= 1)
WritebackWidth_Control = 2 per thread   (no-write / faulting completions)
```

Per-class PRF write ports equal the class width: `WritePorts[class] :=
WritebackWidth_<class>`. Ports = width is exact because a bundle carries
≤1 dest per class. The old rf_write behaviour — silently skipping a dest
whose class port is exhausted while marking the bundle processed — is
replaced by **whole-bundle deferral** (§3): a bundle is processed only when
every class it writes has width left.

### 2. Branch issue width matches the branch FUs

`IssueWidth_Branch` defaults to **2**, matching the two BranchFUs. Branch
completions can therefore be 2 per cycle, and every branch-derived width in
this ADR is a formula of `IssueWidth_Branch`, so the path re-derives if the
number changes. The CsrSFU never produces a training event; the width is
the BranchFU count, not `NumFUs_Branch` = 3.

### 3. WriteBack processing: one pass, three phases

- **Phase 0 — squash pre-scan.** Budget-free, unchanged in substance: marks
  this cycle's squashes before any budget is spent.
- **Phase 1 — the branch drain.** A dedicated per-thread scan, oldest-first,
  of width `ResolveDrainWidth = IssueWidth_Branch`, **independent of the
  data budget**. A branch's resolve and its corrective are emitted as **one
  beat**; the drain marks the bundle report-emitted. Only older branches
  can delay a branch — no other class shares this path.
- **Phase 2 — the per-class budgeted scan.** One walk in slot order
  spending the §1 widths. Squashed bundles process **free**. A multi-class
  bundle defers **whole** unless every written class has width. A
  resolve-eligible branch whose report is not yet emitted is **held
  unprocessed**, so report order equals completion order.

The scan does not walk the whole buffer for every class. Each bundle is
**classified once, at insertion**: its effective class mask (with the fault
derivation folded in — a faulting bundle's mask is empty and it spends
Control — and the dest-valid derivation folded in), plus its effect flags.
The one field never cached is `squashed`, which mutates after insertion and
is read live. The phases walk candidate lists — one slot-ordered candidate
list (per-class traversal orders provably change the deferral set, so class
lists survive only as counts for early exit), a per-thread branch list in
allocation order, a per-thread list — and the processed/deferred partition
is identical, cycle by cycle, to the ruled scan's.

**The drain does not process branch bundles atomically.** A mispredicting
JAL/JALR's report may be emitted before its own link-write bundle is
Phase-2 processed. This interleaving is safe on the code: Commit's squash
guard and BAC's anchor read only dispatch-stamped state, never completion
bits; dependents of the link were woken at production and the value is
covered by the bypass CAM; and the registered IEW hop makes the bundle's
ROB update land before Commit's squash processing in every schedule. It is
pinned by directed test **T-P4**. The atomic alternative (+1 Int demand in
the drain beat, a Phase-2 order deviation) is rejected.

### 4. IEW→Commit transport: per-source dedicated slots

The single registered message keeps its shape; its fields widen into
**per-source slots, valid-until-consumed**, so producers hold rather than
being arbitrated:

- `resolve[tid]` — `IssueWidth_Branch` lanes per thread;
- `squash_branch[tid]` — the branch corrective, its `include = False`
  semantics implied by slot identity;
- `squash_lsq[tid]` — the LSQ violation, `include = True` implied, plus a
  `kind ∈ {violation, breaker}` field so the LSQv2 squash-breaker lands on
  the same slot when implemented, matching its own spec'd presentation.

The interface only ever carried these two external sources: faults, traps,
interrupts and squashAfter already bypass IEW and already sit in Commit's
own selection chain, and need no slot. IEW's three-arm priority arbitration
and its first-thread-wins resolve attach are **deleted**; IEW keeps the
ViolationSink FIFO and becomes a per-source register stage. With no foreign
carrier in existence, **Commit's foreign-squash suppression disappears
structurally** — there is nothing left to suppress.

Commit classifies each resolve lane on its own merits, against the squash
it chose (§5):

- slot live **and** position not younger than the chosen boundary →
  assemble and train (a resolve *at* the boundary is the mispredicting
  branch itself and trains, as today);
- position younger than the chosen boundary → the **counted stale-drop** —
  including the case where the slot still peeks live because the chosen
  walk has not run yet, so the position test precedes trust in the peek;
- slot dead with no covering boundary → the existing **raise** (ADR-0048
  §6's failure law, preserved).

The `TrapPending` resolve gate is a separate, by-design suppression and
stays.

### 5. Final-squash selection: one per thread, oldest wins

Commit publishes **exactly one final squash per thread per cycle: the
oldest** (smallest boundary position). A same-cycle younger squash is
**ignored — subsumed, never deferred and never re-presented**; its kill
range is contained in the winner's. Ignoring the squash does not ignore
its source side-effects: a subsumed violation is still acknowledged to the
LSQ (`violation_ack`), or the LSQ's sticky violation source never clears.

**Training squash-filtering is kept as a standing rule:** a branch killed
by the chosen squash is never trained. §4's classification is judged
against the chosen (oldest) squash, and §6's buffer flush applies the same
rule one hop later.

### 6. The training path: Commit presents, BAC filters and buffers, the BPU drains

Commit does **not** limit training width.

- **Presentation.** Commit publishes a **machine-wide** list of at most
  `IssueWidth_Branch` trainings per cycle on dedicated slots no other
  instruction class shares. The width is machine-wide, not per-thread,
  because the BranchFUs are shared: sustained production can never exceed
  it, and any backlog is held in the §4 slots and Commit's assembly before
  the boundary — it never needs to cross in one cycle. Commit arbitrates
  the slots across threads **round-robin**; a fixed thread order would
  starve one thread's trainings, the deleted first-thread-wins defect in a
  new place. Commit's assembly work is bounded by the same width.
- **Filter by query.** BAC checks each presented training **in parallel**
  through a **filter query to the BPU**: the ADR-0050 D6 predicate
  evaluated by its owner against the live row — the bit cannot ride the
  event, because the predicate is residency *and* the saturation bit, both
  row state. The query returns what the event owes:
  `{counter_write_owed, install_owed, tage_work_owed}`. An event owing
  **nothing** is dropped at BAC, **counted**. The droppable unit is the
  counter write, never the whole event blind: an install-owing event is
  delivered even when its counter write is filtered.
- **Buffer and drain.** Passing events enter a **per-thread BAC buffer** of
  depth

  ```
  BAC train buffer depth[tid] = IssueWidth_Branch × CPredTrainBufDepth   (= 4)
  ```

  draining **1 per thread per cycle** into the BPU's depth-1 per-thread
  arrival skid — which survives at depth 1 precisely because BAC now
  meters arrivals; its `rdy` becomes **per-thread** (today's all-threads
  reduction would let one thread's skid block another's drain). The BPU
  re-applies its own D6 filter at drain time; the row can change between
  query and drain, so the query is admission control, not a second
  definition of the predicate.
- **Drop-oldest, fenced (AMENDED 2026-11-26 — the victim rule and the
  arrival-drop class below are the landed form).** When the buffer fills,
  the **oldest** entry may be dropped, **counted** — but only among
  entries whose sole owed work is a counter write. The victim is the
  **oldest by allocation-position snapshot** among those
  counter-write-only residents: Commit stamps each resolve at assembly
  with `bc_resolve_alloc_pos`, its absolute allocation position (the raw
  rob_idx is a recycled slot and cannot order entries). **Mispredict
  entries are pinned** (a mispredict's train is welded to its
  corrective), as are **install-owing** and **TAGE-owing** entries; entry
  is post-query by construction, so the rule can never reach an
  unfiltered request. An arrival that can displace nothing — buffer full,
  all residents pinned — is dropped in a new census class,
  **drop_arrival**; this covers pinned-class arrivals at an all-pinned
  buffer (install/TAGE-owing arrivals, and non-winning mispredict lane
  arrivals, which remain ordinary arrivals). The winning squash's own
  training no longer reaches this code at all (the ride-along bullet
  below). A dropped counter write changes only predictor state — a
  bounded performance loss of the same kind as wrong-path training
  pollution, which ADR-0048 already accepts and counts rather than gates.
- **Squash in priority; selective buffer clear (AMENDED 2026-11-25 —
  the drain-or-flush hold form originally written here was implemented
  in Phase 2 and experimentally falsified: a systematic delay between
  a squash's FTQ redirect and its BPU `squash_req` desyncs the commit
  stream, proven by a control experiment holding every squash a fixed
  2 cycles with no gate logic at all; plan-set Decision 15).**
  Squash/mispredict handling is decoupled from training and handled
  in priority: BAC issues a squash the cycle it arrives, never
  waiting on the train buffer. On issuing a squash for a thread, BAC
  clears from that thread's buffer exactly the entries younger than
  the squash boundary, counted as the stale class (the standing
  squash-filtering rule, applied at the buffer). Entries older than
  or at the boundary remain and drain normally afterward — the
  squash's truncation is boundary-relative and does not touch their
  rows, and the BPU's drain-time D6 re-application is authoritative
  for any entry whose row state changed. **(AMENDED 2026-11-26 — the
  closing claim originally written here, that the squashing branch's own
  buffered train sits at the boundary, survives, and drains after its
  corrective and that the corrective itself performs that branch's train,
  is FALSE and superseded: ADR-0048 moved all training into
  `_do_resolve`, which is the model's only training site; the corrective
  writes no counter and installs nothing, so a mispredict's train is its
  ONLY train and dropping or evicting it loses it permanently. As amended
  2026-11-26, the squashing branch's training rides along in the squash
  slot (the ride-along bullet below) and never enters the buffer.)**
- **Ride-along (2026-11-26).** IEW embeds the winning branch's resolve
  in the branch-squash slot (`IEWCommitBranchSquash.companion`), joined
  at IEW by rob_idx to the matching resolve lane; no matching lane (e.g.
  a faulting mispredict emits a corrective with no resolve) → no
  companion, and nothing is synthesized; the lane copy is still sent
  (copy, not move). Commit extracts the companion at final-squash
  selection through the same assembly/classification as a lane
  (TrapPending gate + ROB join) and suppresses the matching lane/backlog
  copies by (tid, rob_idx); a guard-rejected winner's resolve falls back
  to the ordinary lane path in the same pass; an absorbed
  (SquashAfterPending) winner's companion rides the fence's emitted bulk
  squash beat. At BAC the companion is held on the squash side — one slot
  per thread, keyed to the pending squash — counted `presented` at
  receipt with the filter query applied there (owing-nothing → counted
  filtered, no hold entry); it is checked against the shared
  released-rows pull (the release-invalidation bullet below), and
  delivered ahead of the buffer drain at the first drain point after its
  squash's successful issue (its wait is ≤1 tick past issue). It NEVER
  enters the train buffer: it cannot be arrival-dropped or evicted. The
  squash never waits on the companion — keying is BAC's own successful
  `_issue_squash` of the carrying beat, whatever its type, including
  success via the retry leg.
- **Release invalidation (2026-11-26).** The BPU holds a per-thread
  record of released history-row indices, written at both release sites:
  commit catch-up release (the freed head index) and squash truncation
  (exactly the strictly-younger set; the squash's anchor row is never
  recorded — it is not freed by its squash). BAC pulls the record
  (consume-on-read; held state, not a one-cycle pulse) at the head of its
  intake, BEFORE the drain, and removes every buffered entry — and any
  held companion — anchored to a freed row, counted once into the stale
  class. Because the entry dies by the release EVENT rather than by
  re-testing the row's state at drain, a freed-and-reallocated row cannot
  resurrect it (the failure this fix closes). The drain-time reachability
  check remains as backstop.
- **TAGE is a pass-through.** Under a TAGE configuration, the provider
  saturation bit certifies nothing about TAGE's useful-bit and allocation
  work, so BAC's filter drops nothing; the buffer and the 1-per-cycle
  drain still deliver the full width decoupling. A TAGE-aware filter
  verdict (a second snapshot) is new mechanism and is not commissioned.
- **Out of scope.** Predictor bank/index conflicts are the BPU's internal
  affair — it buffers resolves at its input and its cPred tables are
  banked (ADR-0050 D2) — and are not specified here.

### 7. The scoreboard: per-class interface, production-peak acceptance

The scoreboard's pending machinery becomes **per register class**, its
interface presented per class, and each class's acceptance width equals
its **production peak** — all writers of the class completing in one
cycle — by formula:

```
Int    = 9 int-writing FUs (Int cluster 6 + BranchFU 2 + CsrSFU 1)
         + DcacheReadPorts                                    (= 12)
Float  = NumFUs_Float + DcacheReadPorts                       (= 7)
Vec    = NumFUs_Vector + VLoadPorts                           (= 4)
FFlags = NumFUs_Float + 1 (the CsrSFU)                        (= 5)
```

The small classes take their peaks from the vector FU count. These are
deliberately **not** the §1 processing widths: the two coincide for Float
and Vec, but Int's peak (12) exceeds its processing width (10) and FFlags'
peak (5) exceeds its (4) — aligning acceptance to the processing widths
would leave exactly the maximal-alignment cycle overflowing. The
scoreboard **takes all update requests**: with acceptance ≥ peak by
construction, overflow is impossible by derivation, and a residual
overflow is an **invariant failure and raises** — not a policy choice. The
ready bit-vector itself stays flat; per-register bits are not the shared
resource, the pending/request machinery is.

## Supersessions and amendments

- **ADR-0010** — its global writeback cap premise is **superseded** by §1's
  per-class widths. Its per-class write-port *mapping* survives, restated
  as the producer-bound assertion `WritePorts[class] :=
  WritebackWidth_<class>`.
- **ADR-0048 §5** — the shared-carrier decision is **superseded on both
  hops**. On the WriteBack→IEW hop, carrier co-travel is replaced by the
  drain beat (§3: resolve + corrective emitted together, from the drain).
  On the IEW→Commit hop, it is replaced by slot co-presentation (§4) plus
  Commit's assembly order (resolves classified and assembled before squash
  initiation within the pass) plus BAC's resolve-first leg order (§6) —
  the ordering §5 bought by construction is re-founded on those three
  in-order mechanisms, and the §4 classification covers the I1 hazard
  directly. The claim **"Commit is the only legitimate drop site" is
  amended**: BAC is the second legitimate drop site, for exactly two
  counted classes — the filter verdict (§6) and the buffer shed/flush
  (§6). Commit remains the only wrong-path authority at assembly time.
  (2026-11-26) For the winning mispredict only, carrier co-travel is
  partially restored on the IEW→Commit hop — its training rides in the
  squash slot (§6 ride-along); all non-winning resolves remain
  lane-carried.
- **ADR-0048 §7** — the one-resolve-per-cycle port premise is
  **superseded at the BAC boundary**: presentation is now
  `IssueWidth_Branch` per cycle, machine-wide (§6). The BPU's internal
  consumption of one resolve per thread per pass **survives**, metered by
  BAC's buffer; §7's 1R1W read-first cPred declaration is untouched.
- **ADR-0033** — its pending-set sizing premise is **corrected**: `sb_setReg`
  fires at *production*, not at processing, so any set sized from a
  processing width is mis-derived. §7 sizes from the production peak.
- **ADR-0050 D6** — the training-write filter gains a **second caller**:
  BAC's query at presentation (§6). Its definition site (`_train_both_tables`,
  called from `_do_resolve`) and its drain-time application are **unchanged**;
  the predicate is not moved and not duplicated as a second definition.
  (2026-11-26) The filter query is now also called from BAC's squash leg
  at companion receipt (same predicate, same definition site; the query
  remains admission control, drain-time application unchanged).
- **Renames and restatements riding this ADR:** SQStore's borrowed width is
  renamed `SQCompletePopWidth` (its value is its own, no longer the
  global's); the completion buffer stays **8 slots**, with the insert-drop
  made an explicit, counted point (a free-slot stack) instead of a silent
  fall-through; `wb_rob_update_size` is restated as a valid-slot count;
  WriteBack_Block_Spec Phase C and its interface widths are restated (they
  lag the code); IEW_Block_Spec loses the arbitration/transport
  description; Commit_Block_Spec §3.7 gains the two slot arms and §3.7.1
  the per-lane classification against the chosen squash;
  BAC_CL_v2_Block_Spec §1/§3.2 are restated at the §6 widths and drop
  classes.

## Consequences

**Validation obligations (the acceptance gate for the landing):**

- **The `resolve_train` census must be accounted explicitly.** The standing
  set's pin (642 on M-mul-00) was taken under the defect: §4's fix
  legitimately trains resolves that the foreign-squash suppression used to
  drop, so the census moves by exactly the previously-dropped count — any
  other move is a lost or duplicated report and fails. The identity
  (conformed 2026-11-26 to the landed six-term form) *presented =
  filtered-at-BAC + drop_oldest + drop_arrival + stale + delivered +
  buffered_now* (buffered_now includes the companion hold) is asserted
  in tests on the BAC side, as the BPU's own training identity is asserted
  internally.
- **Cycle counts re-baseline.** The bandwidth increase is real (per-class
  widths ≫ the shared 2/cycle), so standing-set cycle counts move and are
  re-baselined, not gated at the old numbers.
- **Directed tests T-P1..T-P8** from the plan-set (per-class saturation,
  atomic deferral, JAL decoupling — T-P4 specifically pins §3's
  report-before-own-processing interleaving — the no-write stream, the
  scoreboard burst, fault-pair pinning, the squashed drain), plus a
  directed test with a branch older than a memory-violating load whose
  resolve shares the violation's cycle: the branch trains. Nondeterministic
  ACT4 runs ×10 with zero assertions; cosim's commit-178 fix stays gone.
- **The ADR-0048 §8 sever-it proof is re-run** against the new path:
  cutting the training path drives the census to 0 with every other suite
  green.

**Accepted, not overlooked:**

- **Wrong-path training is unchanged in kind.** §4 classifies at Commit,
  §6 flushes at BAC; a squashed branch is never trained at either site,
  and both drop populations are counted.
- **A squash never waits for trainings (as amended 2026-11-25).**
  The original drain-or-flush form deferred a corrective by up to
  the buffer depth; Phase 2 falsified that deferral experimentally
  (Decision 15). In the amended form the squash issues immediately
  and clears only the buffer entries younger than its boundary;
  older entries drain after it, protected by the drain-time filter
  re-application.
- **Commit's ROB-peek cost is real and bounded.** Assembling up to
  `IssueWidth_Branch` trainings per cycle costs that many peek ports on
  the ROB read path; the width is stated as the formula so the cost is
  visible in the parameter, not discovered in the structure.
- **The scan optimization is structural at this depth.** At 8 buffer slots
  in the CL model the classified scan is a wall-clock wash; its value is
  that each phase's cost is proportional to its candidate population, not
  to buffer depth — the property that survives a deeper completion queue.

**Related:** ADR-0048 (resolve-time training; §5/§6/§7 as amended above),
ADR-0010 (write ports), ADR-0033 (production-time wakeup), ADR-0050
D2/D3/D6 (banking, train buffering, the filter), ADR-0043 §20 (the LSQv2
breaker that lands on §4's LSQ slot), `plan-set
2026-11-25-plan-set-act4-resolve-slot.md` (the grill record: Decisions
5–14, both investigations, and the complete-solution proposal this ADR
enacts).
