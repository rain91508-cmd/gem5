# Plan-set — IEW resolve-slot assertion under unpinned schedule orders (ACT4)

Date: 2026-11-25. Workflow: pyo3-debug two-phase (Phase 1 analyzer on copy
`sa-act4-resolve-slot-pymtl3`; this doc is the grill record and the Phase 2
implementer's authoritative input once consensus is reached).

## Problem

Functional ACT4 M-mul-00 / I-add-00, run under pymtl3's default
nondeterministic block order (only `PYMTL3_SEED=0 PYTHONHASHSEED=0`, no
deterministic-schedule vars), die early with
`AssertionError: IEWCL: resolve slot already occupied (tid=0)`
(write_back_cl.py `up_process` → iew_cl.py `_wb_resolve_handler`).
Under the pinned schedule both PASS. Surfaced by the verification of the
dest-valid fix d84d918084; attribution check showed it is NOT reproduced
pre-fix (two 900 s nondet runs on pristine 1aea820da0 never asserted).

## Root cause (Phase 1 verdict, evidence-backed)

The resolve channel is contractually **one resolved branch per thread per
cycle** (ADR-0048; BAC_CL_v2_Block_Spec §1: a full resolve slot "fails the
run, it is never silently dropped"). IEW holds a single
`pending_resolve[tid]` slot, freed only by `_attach_pending_resolve` in
`up_mispredict`. But nothing on the producer side enforces the rate:
WriteBack's `up_process` drains its 8-slot completion buffer at
WritebackWidth=2 per cycle **in slot order**, firing one resolve per
non-squashed branch it processes. Two branches that completed in different
cycles can be re-batched into one processing pass; the second resolve hits
the still-occupied slot and the assertion fires.

Traced collision (failing run, pre-existing BGE_DEBUG gates; copy's
iew/write_back/fu_pool byte-identical to canonical): two dynamic instances
of the ACT4 harness's loop-back JAL `pc=0x8001d2fc` → 0x8001d2bc, seqnums
60450 / 60463 (rob_idx 74 / 87), both correctly predicted, processed in one
`up_process` pass. 1,758 resolves fired cleanly before the collision.
**The dest-less load is not a collider** — the dest-valid fix's role is
timing perturbation only; it created none of this machinery.

Violated invariant: ADR-0048 §7 / plan-set assumption A3 — "one
resolve/cycle (IssueWidth_Branch=1), so a single pending slot suffices" —
equates *issue* rate with *processed-completion* rate. WriteBack's buffered
drain does not preserve issue spacing. The assertion is NOT a false
positive (the contract is load-bearing downstream: Commit assembles a
single `req.ic_resolve`), but its precondition was an assumption, never a
mechanism-guaranteed invariant. Branch completions leave FUPool ≥1 cycle
apart (single BranchFU, IssueWidth_Branch=1), so co-processing is only
possible via the WriteBack buffer — deferral/re-batching is structural
(bulk `@update_ff` inserts into first-free slots, slot-order scan, 2/cycle
budget shared across clusters).

**Minor spec gap (flagged):** the ≤1-resolve-per-cycle obligation exists
only as an ADR assumption; neither WriteBack_Block_Spec (Phase C text
predates P2.2) nor IEW_Block_Spec states a producer-side rule. The fix
amends the WriteBack spec rather than patching around the gap.

## Proposed mechanism (analyzer's, pending grill)

Rate-limit resolves where the batching is created — **WriteBack's
processing scan**: per thread and per `up_process` pass, at most one
resolve-eligible completion (existing predicate: `is_branch and not
squashed and not fault_detect`) is processed; a further resolve-eligible
branch completion for that thread stays **unprocessed** in the completion
buffer (processed flag unset) and drains in a subsequent cycle through the
same deferral path budget-deferred completions already use. Deferral is
atomic per instruction (ROB update slot, mispredict handler, resolve move
together), so a mispredicting branch's resolve still rides its own
corrective (ADR-0048 §5 pairing preserved). Invariant restored: ≤1 resolve
per thread per cycle **by construction at the producer**, for every
schedule — per-pass state, no new ordering constraint (explicitly not a
Trap #13 missing-M<U case: constraints order blocks within a cycle and
cannot express a cross-cycle rate). Hardware-shaped: a 1-wide resolve
drain port, matching IssueWidth_Branch=1. Design detail: if the pass's
first branch is correct and a younger one mispredicts, the mispredict's
squash is delayed one cycle (timing only; the pre-scan has already marked
younger completions squashed; correctness unaffected). Spec amendment:
state the limiter in WriteBack_Block_Spec Phase C.

## Cross-fix conflicts

Single problem, single mechanism. Touch set: write_back_cl.py (scan),
WriteBack_Block_Spec Phase C (amendment), one new directed block test.
No overlap with the committed dest-valid fix's files except
write_back_cl.py is NOT among them (the dest-valid change touched
fu_complete_ifc/dispatch/lsq_parent/lq_core/sq_store) — no conflict.

## Decisions (grill)

1. **Where the ≤1/cycle rate is enforced:** (a) producer-side rate limit
   at WriteBack's scan [analyzer-recommended; only option consistent with
   ADR-0048 A3/§6 and the BAC one-per-cycle contract]; (b) widen
   `pending_resolve` / Commit / BAC to carry multiple resolves per cycle
   (contradicts A3 and the BAC spec's one-per-cycle law; large blast
   radius); (c) soften the assertion / silently drop the second resolve
   (contradicts ADR-0048 §6's failure law; a dropped resolve is lost
   branch training no correctness test can see).

## Follow-up investigation (2026-11-25, user-directed) — three gates + dedicated path

User's thesis: filtering (squashed/faulting) is fine, but the report
should travel a **dedicated path, width aligned to the branch units**, so
shared channels cannot block it. Investigation verdicts (code-proven,
structural):

- **Gate 1 (WriteBack budget): CONFIRMED.** A branch's report can be
  deferred by non-branch completions — the 2/cycle budget is consumed by
  every processed bundle, squashed ones included; no bound, no aging;
  the 8-slot buffer caps the backlog. The observed ACT4 case was a
  1-cycle deferral.
- **Gate 2 (IEW transport): REFINED.** Structurally shared (single slot,
  one attach per message across ALL threads, tid-ascending fixed
  priority), but in the shipped config (MaxThreads=1) the delay is
  exactly 0 cycles — every arm attaches, the slot is provably empty at
  cycle start. Cross-thread starvation is latent until MaxThreads > 1.
- **Gate 3 (Commit join): NO blocking** beyond the two by-design drops —
  same-tick consumption is structural, `up_commit` never skips the
  section, BAC's resolve leg is status-independent and raises on a
  non-ready slot. **One uncounted silent drop found:** a branch OLDER
  than a memory-violating load, whose resolve rides the violation's
  message, is discarded by the foreign-squash suppression (the message's
  squash slot is the load's, never matching) with NO census counter —
  a correct-path branch loses its training silently. ADR-0048 §5's drop
  rule does not discuss the mem-violation carrier. → Decision 3 below.

Dedicated-path evaluation (premise correction: the branch cluster has
**2 BranchFUs** + 1 CsrSFU; the ≤1/cycle rate comes from
IssueWidth_Branch=1, so the path width must be stated as the branch
completion rate = IssueWidth_Branch, not the FU count):

- **T1 — tap at FUPool output:** full bypass, rate structural at the tap,
  but the filter there misses WriteBack's pre-scan/window squash
  knowledge (load-bearing per the 2026-09-29 ADR amendment), and the
  resolve can reach Commit before its corrective — breaking ADR-0048
  §5's carrier ordering (wrong-path training against live rows, the I1
  hazard). Rejected on ordering.
- **T2 — dedicated in-order branch drain at WriteBack [the clean form of
  the user's direction]:** a separate per-thread scan of the same buffer,
  oldest unprocessed branch first, 1/thread/cycle, independent of the
  shared WritebackWidth budget, with its own channel to Commit. Full
  filter knowledge (same pre-scan, predicate unchanged). ≤1/cycle is
  structural (the drain's own width). Pairing requirement: a
  mispredicting branch's resolve and corrective must be emitted as ONE
  beat from the drain (the corrective's transport moves; its Commit-side
  handling doesn't) — that preserves §5's ordering substance while
  superseding its carrier decision. Delays only the report, never the
  completion itself. Subsumes Decision 1's rate limiter (withdrawn if
  T2 is ruled).
- **T3 — dedicated port at IEW only:** fixes gate 2, leaves gate 1; the
  assertion relocates unless the port is a FIFO or the scan is
  rate-limited anyway. Rejected as half a fix.

What stays regardless: Commit's P2.4 join (ROB peek, suppression,
stale-drop classification) — only Commit holds the ROB/SRE state — and
BAC's receiving law (≤1 resolve/thread/cycle, full slot fails the run,
never silently dropped). ADR impact of T2: supersedes ADR-0048 §5's
carrier decision only (a superseding note must carry the replacement
ordering argument); P2.2/P2.4/§3/§6/§7 survive. WriteBack_Block_Spec
gains the drain rule; IEW_Block_Spec loses the transport description;
ADR-0004's merged-bus note is touched if the channel is a separate edge.

2. **Report-path decision (supersedes Decision 1 if ruled):** (a) T2
   dedicated branch drain at WriteBack [user's direction, clean form];
   (b) Decision 1(a) rate limiter (smaller change; the branch still
   shares the completion budget and a deferred branch's whole completion
   — ROB update and corrective included — slips with its report);
   (c) T1 FUPool tap (breaks §5 ordering; needs a new wrong-path proof).
3. **Gate-3 silent drop (mem-violation carrier):** rule whether the
   uncounted drop of an older branch's resolve riding a mem-violation
   message is intended; if not, count it (census parity with stale-drop)
   and/or key suppression on the branch's position vs the violation
   boundary. Can ride this fix or stand alone.
4. **Width + MT form (consent items if T2 is ruled):** width stated as
   IssueWidth_Branch (completion rate), and the path specified per-thread
   from the start (the bus and BAC are already per-thread), even though
   MaxThreads=1 today.

## Complete-solution investigation (2026-11-25, user design direction)

User direction: (1) writeback width per register type, not one global;
(2) a normal branch writes no register, so its report path must not be
limited by writeback width. Investigation + full proposal (analyzer,
same copy) — headline findings:

- The global `WritebackWidth` has **5 consumers with 3 semantics**; two
  are mis-derived today. The scoreboard pending-writeback set is sized
  from the *processing* width, but since ADR-0033 `sb_setReg` is fired by
  FUPool/LSQ at *production* (uncapped) — its premise is false, and its
  overflow is a **silent drop = lost wakeup = hang**. SQStore borrows the
  global's name/value for its own drain width (name-only coupling).
- Per-class sustained production: Int 8, Float 5, Vec 2, VecElem/Pred/Mat
  1, FFlags 3, CC 0. Bundles carry ≤1 dest per class (spec §1.5), so
  **ports = width is exact — and mandatory**: the rf_write loop silently
  skips a dest whose class port is exhausted while marking the bundle
  processed (unreachable today; live data loss under any widening
  without ports).
- The squash pre-scan is budget-independent (survives any budget shape);
  per-bundle atomicity must be preserved by construction; ROB consumes
  the update batch order-free.
- Premise check: conditional branches write nothing ✓; **JAL/JALR are
  `is_branch` AND carry an Int link dest** — decoupling holds, with one
  new interleaving (a mispredicting JAL's corrective can precede its own
  ROB set_completed) to pin by directed test, or avoided entirely by the
  D2 variant (drain processes branch bundles atomically, +1 Int port).
- IssueWidth_Branch 2 costed: lands OUTSIDE writeback (BAC law 1→2,
  cPred dual-write same-index rule, ADR-0048 §7) — a predictor-port
  project; recommendation: stay 1 here, widths as formulas of it.

**Proposed solution (functional spec):** delete the global as a
processing cap; per-class widths with derived defaults (Int 8, Float 5,
Vec 2, Elem/Pred/Mat 1, FFlags 3, CC 0) + `WritebackWidth_Control = 2`
per thread for no-write/faulting completions + `ResolveDrainWidth =
IssueWidth_Branch`; `WritePorts[class] := WritebackWidth_<class>`.
One pass, three phases: Phase 0 pre-scan unchanged → Phase 1 branch
drain (per thread, oldest-first, predicate verbatim, resolve+corrective
one beat, marks report-emitted) → Phase 2 per-class budgeted scan
(squashed bundles process FREE; a resolve-eligible branch not yet
reported is held unprocessed so report order = completion order;
multi-class bundles defer whole unless every written class has width —
atomicity verbatim). Re-derivations: scoreboard set sized from
production (formula; ≈40) + overflow silent→raise; FFlags ports 3;
SQStore param renamed `SQCompletePopWidth = 2`; `wb_rob_update_size`
restated as valid-slot count. Spec/ADR: new ADR for per-class widths
(ADR-0010 cap superseded, mapping survives as producer-bound assert);
ADR-0048 §5 carrier superseded for the WB→IEW hop only; WriteBack spec
Phase C + interface widths RESTATED (they lag the code); BAC untouched.
Validation: standing set with cycle counts RE-BASELINED (bandwidth
increase is real) but `resolve_train` census pinned at 642 (a move =
lost/duplicated report = failure); new directed tests T-P1..T-P8
(per-class saturation, atomic deferral, JAL decoupling, no-write stream,
scoreboard burst, fault-pair pinning, squashed drain) + zero-count
insert-drop/overflow diagnostics over the ACT4 set.

5. **Per-class width defaults:** **RULED 2026-11-25 (user, own formulas,
   superseding the analyzer's (a)/(b)/(c)):** widths derive from FU counts
   + LSQ return paths, not issue rates —
   **Int = Int cluster FUs (6) + LSQ scalar-load return paths (3) + 1 =
   10**; **Vec = VecALU (2) + VecMult (1) + vector-load return path (1) =
   4** (the user's message labels this item 'float' but the formula is
   the vector one — read as Vec, flagged for confirmation);
   **FFlags = Float FUs = 4**; **Float = Float cluster (4) + LSQ FP
   return paths (3) = 7** (clarified 2026-11-25: no +1 — the +1 is Int
   only). Ruled set: **Int 10 / Float 7 / Vec 4 / FFlags 4**.
   VecElem/VecPred/Mat + Control width not addressed; proposal defaults
   (1 / 2 per thread) stand until ruled.
   **Derivation form (user, 2026-11-25): the numbers are FORMULAS over
   existing parameters, never hardcoded literals** —
   `WritebackWidth_Int = NumFUs_Int + DcacheReadPorts + 1`;
   `WritebackWidth_Float = NumFUs_Float + DcacheReadPorts`;
   `WritebackWidth_Vec = NumFUs_Vector + VLoadPorts`;
   `WritebackWidth_FFlags = NumFUs_Float`; (small classes =
   IssueWidth_Vector; Control = 2/thread as proposed).
6. **IssueWidth_Branch:** **RULED 2026-11-25 (user): default to 2** —
   `IssueWidth_Branch = 2`, matching the 2 BranchFUs. NOT (a) stay 1.
   Scope consequence (accepted with the ruling): branch completions can
   be 2/cycle, so the whole report path widens in THIS solution —
   `ResolveDrainWidth = IssueWidth_Branch = 2` per thread, IEW transport
   carries 2 resolves/thread/cycle, Commit's join assembles 2/cycle, and
   BAC's receiving law goes 1 → 2 per cycle (BAC_Block_Spec §1 amended;
   ADR-0048 §7 port declaration re-opened). The same-index dual-write
   rule for the predictor tables is posed as Decision 11.
7. **Gate-3 mem-violation silent drop:** **RULED 2026-11-25 (user):
   properly fix it in this solution** — NOT (a) separate, NOT (b)
   census-only. **Fix FORM under investigation (user direction
   2026-11-25): dedicated slots per source** — the branch gets its own
   slot per branch unit; non-branch squashes arrive from their own
   sources (FU / LSQ) in their own slots; Commit decides which squash
   is final and which training messages to send/use. If the
   investigation confirms the form, the suppression disappears
   structurally (no foreign carrier exists) and the classification
   below becomes Commit's per-slot rule against the CHOSEN squash.
   Investigation dispatched 2026-11-25 (squash-source inventory +
   current arbitration + proposal evaluation). **RESULT (same day):
   the per-source form is SOUND and strictly stronger than the
   suppression-removal form.** The interface only ever carried TWO
   external sources — branch corrective and LSQ violation; faults,
   traps, interrupts and squashAfter already bypass IEW and already
   sit in Commit's own selection chain. Slot form: the one registered
   message keeps its shape; its fields widen into per-thread slots —
   resolve[tid] × IssueWidth_Branch lanes, squash_branch[tid],
   squash_lsq[tid] (with a kind field so the LSQv2 breaker lands on
   the same slot later) — valid-until-consumed, producers hold.
   IEW's priority arbitration and first-tid-wins resolve attach are
   deleted; Commit selects the final squash and classifies each
   resolve lane against the CHOSEN squash (Decision 7's text survives
   verbatim with 'carrying' → 'chosen'). Bonus hazards the slot form
   deletes: `pending_mispredict` is overwritten UNCONDITIONALLY (no
   assert — a violation-deferred corrective can be silently replaced
   by a younger mispredict), and the arbitration buffers are global
   singletons (MT-hostile). One ruling remains — Decision 12. The fix
   as first recorded: Commit's blanket foreign-squash suppression of
   a carried resolve is removed; every resolve is classified on its own
   merits — slot live and position NOT younger than the carrying
   squash's boundary → assemble and train; position younger than that
   boundary (wrong-path, incl. the slot still peeking live because the
   squash walk has not run yet) → the counted stale-drop; slot dead
   with no covering boundary → the existing raise. The TrapPending
   suppression is a separate, by-design gate and stays. Acceptance: a
   directed test with a branch OLDER than a memory-violating load whose
   resolve rides the violation's message — the branch trains; and the
   resolve_train total on the standing set moves only by the
   previously-dropped count, accounted for explicitly against the 642
   pin in validation.
8. **Processing structure:** **RULED 2026-11-25 (user): (a)** — one
   pass, three phases (squash pre-scan → branch drain → per-class
   budgeted scan), NOT (b) per-class scans, NOT (c) age-ordered.
   **With a user directive: optimize the scan** — the scans should
   not walk every slot for every class, because each producer source
   (FU cluster / LSQ response path) writes only a limited class set;
   investigate the per-source class sets and design the scan to
   touch only candidate slots (investigation dispatched 2026-11-25).
   Sub-choice D2 (drain processes branch bundles atomically, +1 Int
   port, if zero new interleavings are required) remains open for
   the investigation to settle or pose.
   **OPTIMIZATION RESULT (same day): premise confirmed as a bound,
   refuted as a constant** — every producer writes ≤2 dests in ≤2
   classes, but the exact subset is per-instruction (Float cluster:
   {Float,FFlags} vs {Int,FFlags} per op; direct_complete unbounded
   by source), so source-partitioned queues are unsound and the
   mechanism is PER-BUNDLE classification: at `up_clear` placement,
   compute each slot's effective class mask (dest-valid AND fault
   derivations folded in — a faulting bundle's mask is ∅, it spends
   Control) + effect flags; `squashed` is never cached (it mutates
   post-insert; read live). Lists: ONE slot-ordered candidate list
   (per-class traversal lists PROVEN non-equivalent — they change
   the deferral set observably; class candidate COUNTS kept for
   early exit only), per-thread branch list (alloc order), per-thread
   list. Touch bounds: Phase 0 = resident branch bundles only (0
   typical); Phase 1 ≤ IssueWidth_Branch/thread; Phase 2 one walk,
   one mask-AND per non-processed visit, early exit when nothing
   remaining is processable. Order/spend equivalence to the ruled
   scan proven (same visit order, same per-bundle outcome). Honest
   cost note: at depth 8 in the CL model this is a wall-clock wash —
   the win is structural (touch bound ∝ candidates, not depth; HW:
   tag RAM + pointer traversal vs three associative walks) and
   insert bookkeeping is strictly cheaper than today's placement
   scan; the free-slot stack also makes the insert-drop an explicit
   countable point for the ruled zero-count diagnostic.
   **D2: investigation recommends SETTLE AS NO atomic drain
   processing** — the report-before-own-completion interleaving is
   safe on the code (Commit's squash guard and BAC's anchor read
   only dispatch-stamped state, never completion bits; dependents
   were woken at production and the value is covered by the bypass
   CAM; the registered IEW hop makes the JAL's ROB update land
   before Commit's squash processing in every schedule). D2 would
   cost +1 Int demand in the drain and a Phase-2 order deviation.
   Pin the interleaving with directed test T-P4. **CONFIRMED
   2026-11-25 (user): D2 settled as NO atomic drain processing;
   T-P4 pins the interleaving.**
9. **Scoreboard overflow:** (a) raise [recommended — failure-law
   consistent; rides with the forced re-derivation]; (b) keep silent,
   size re-derived only.
   **Scope addition (user direction 2026-11-25): the scoreboard's
   pending machinery becomes PER REGISTER CLASS.** Today it is one
   flat bit-vector with ONE shared pending_wb_set pool (4 slots, all
   classes) — classes exist only as flat-index ranges, so an int
   burst can starve a float setReg in the same cycle (the same
   cross-class sharing defect as the global WritebackWidth). Under
   the addition: per-class pending sets, each sized by that class's
   production formula (the Decision-5 derivation family — per-class
   FU counts + class return paths, × MaxDestRegs); the ready
   bit-vector itself may stay flat (per-reg bits are not the shared
   resource — the pending/request machinery is). The (a)/(b) overflow
   question then applies per class.
   **Interface form (user direction 2026-11-25, feasibility
   confirmed with one correction): present the scoreboard interface
   PER CLASS and have the scoreboard take ALL update requests — no
   overflow by construction.** The width each class's interface must
   accept is the class's PRODUCTION PEAK (all writers of the class
   completing in one cycle), not the Decision-5 processing width:
   the two coincide for Float (7 = 7) and Vec (4 = 4), but Int's
   peak is 12 (ALL int-writing FUs = Int cluster 6 + BranchFU 2 +
   CsrSFU 1, + DcacheReadPorts 3) vs processing width 10, and
   FFlags' peak is 5 (Float FUs 4 + CsrSFU 1) vs 4. Aligning to the
   processing widths would leave exactly the maximal-alignment cycle
   overflowing Int and FFlags. Per-class interface width :=
   per-class production-peak formula (small classes from the vector
   FU count). With acceptance ≥ peak by construction, Decision 9's
   (a)/(b) dissolves: overflow is impossible by derivation, and any
   residual overflow is an invariant raise (a derivation bug), not
   a policy choice — (a) by construction.
10. **Drain MT form:** **DISSOLVED 2026-11-25 by the Decision-7 slot
    form** — `_attach_pending_resolve` is deleted, not widened or
    deferred; the transport is per-thread by construction (slots,
    buffers, drains all per-thread; the only machine-wide element is
    Commit's round-robin arbitration of the FU-width training
    presentation, Decision 13 as amended). Neither (a) nor (b)
    survives as a choice.
11. **Predictor same-index dual-write (created by Decision 6):**
    **DISSOLVED 2026-11-25 (user ruling): not this solution's problem.**
    Bank/index conflicts are the BPU's own problem — BPU v2 already
    buffers resolves at its input (`_pending_resolve[tid]` behind
    `resolve_req` in bpred_unit_v2_cl) and its cPred tables are banked
    (ADR-0050 D2), so conflict absorption/serialization is BPU-internal.
    This solution's obligation ends at the boundary: present up to
    `IssueWidth_Branch` resolves per thread per cycle, never dropped at
    the boundary. Consequence in scope (from Decision 6, not a separate
    choice): the BPU input buffer depth becomes `IssueWidth_Branch` per
    thread (formula) and BAC §1's law is restated at that width; how the
    BPU drains conflicting updates internally is its own design and is
    NOT specified here. NOT (a) dual-write ports mandated from outside,
    NOT (b) commit/execute-side serialization, NOT (c) compose.
14. **TAGE fork (created by Decision 13):** under a TAGE predictor,
    a filter-passing verdict from the provider bit certifies nothing
    about TAGE's useful-bit/allocation work — a 'filtered' event
    still owes the TAGE leg, so at BAC it can never be dropped and
    the BAC-side filtered class may be near-empty. **RULED (a)
    2026-11-25, carried in the user's acceptance of the Decision-13
    form ('this is good and accepted change; continue next grill') —
    FLAGGED as rode-with-acceptance, flippable on the user's word:**
    accept the pass-through: under TAGE, BAC's filter drops nothing;
    the buffer + 1/cycle drain still deliver the full width
    decoupling, and no new mechanism is invented. NOT (b) a
    TAGE-aware filter verdict (second snapshot — new mechanism, no
    current spec support). **Decision 13 itself: ACCEPTED 2026-11-25
    (user) in the investigation's refined form, including ruling (B):
    ADR-0048 §5 is amended to name BAC as the second legitimate drop
    site for the two counted classes (filter verdict; buffer
    shed/flush) — the design's stated spec consequence.**
13. **Training-path form (user design direction 2026-11-25,
    investigation dispatched):** do NOT limit training width in
    Commit. Commit presents up to the branch-FU count of training
    requests per thread per cycle to BAC, on dedicated training slots
    (width = branch FU number, no sharing — no other instruction class
    may block training by sharing the channel). BAC is updated to:
    check the presented requests against the saturation filter
    (ADR-0050 D6) IN PARALLEL, buffer the ones that pass, and issue
    1 request per cycle to the predictor. If the BAC buffer fills,
    dropping the OLDEST buffered training request is allowed
    (counted). Open points for the investigation: where the filter
    check can physically live (the sat bit is stamped on the BPU's BB
    row — can it ride the resolve via the ROB slot, or must BAC query
    the BPU?); the exact width number (BranchFU count 2 vs
    NumFUs_Branch 3 incl. CsrSFU — only BranchFU ops train); buffer
    depth as a parameter formula; the ADR-0048 never-drop law's
    restatement (BAC becomes a legitimate bounded drop site for
    post-filter trainings only); interaction with Decision 6's BAC
    scope. Investigation dispatched 2026-11-25. **RESULT (same day):
    SOUND with refinements.** Width = `IssueWidth_Branch`
    (NOT NumFUs_Branch — the CsrSFU never trains). **AMENDED
    2026-11-25 (user correction): the presentation width is
    MACHINE-WIDE, not per thread** — the BranchFUs are a shared
    resource, so Commit→BAC presents one machine-wide list of ≤
    `IssueWidth_Branch` (= BranchFU count) trainings per cycle;
    sustained production can never exceed it (2 shared FUs), and any
    backlog beyond it is held in the IEW resolve slots / Commit
    assembly that already exist before the boundary — it never needs
    to cross the boundary in one cycle. Commit arbitrates the slots
    across threads round-robin (a fixed tid order would starve one
    thread's trainings — the old first-tid-wins defect in a new
    place). BAC's buffer and drain stay per-thread as designed.
    Commit's assembly width likewise becomes ≤ `IssueWidth_Branch`
    peeks/classifications per cycle machine-wide (the rest held at
    IEW), not per thread. The filter check
    cannot read a bit off the event (the D6 predicate lives on the
    BPU's row: residency + the sat bit; a ridden bit is plumbing-heavy
    and semantically incomplete) — instead BAC calls a new BPU filter
    QUERY per lane (the §3.8 predicate evaluated by its owner against
    the live row, returning {counter_write_owed, install_owed,
    tage_work_owed}); events owing nothing drop at BAC, counted; the
    rest enter a per-thread BAC buffer, depth =
    `IssueWidth_Branch × CPredTrainBufDepth` (= 4), draining
    1/thread/cycle into the BPU's UNCHANGED depth-1 skid (whose rdy
    must become per-tid — rides in this landing). Decision 6's BPU
    input-depth formula is SUPERSEDED by this form (the width lives
    in BAC's buffer). Drop-oldest guards: only unpinned,
    counter-write-only entries; mispredicts, install-owing and
    TAGE-owing entries are pinned; entry is post-query by
    construction. New stated coupling: before BAC issues a squash for
    a thread it drains-or-flushes that thread's buffer (older prefix
    drains in order — the squashing branch's own train first; younger
    tail drops, counted as the stale class one hop later), so no
    buffered train is ever delivered across a corrective that kills
    its row. The BPU's own D6 application at drain stays (row can
    change between query and drain). Two rulings remain: (A) the TAGE
    fork (Decision 14); (B) ADR-0048 §5 amended to name BAC as the
    second legitimate drop site for the two counted classes (filter
    verdict; buffer shed/flush) — posed after (A).
12. **Final-squash selection rule (created by the Decision-7 slot
    form):** **RULED 2026-11-25 (user): oldest wins, one final result
    per thread.** When a thread's slots present more than one squash
    in a cycle, Commit enacts exactly ONE — the oldest (smallest
    boundary position); a same-cycle younger squash is IGNORED
    (subsumed: no redirect, no re-presentation — its kill range is
    contained in the winner's). Source side-effects are not part of
    the squash and are preserved (a subsumed violation still gets
    its `violation_ack`, or the LSQ's sticky source never clears).
    **Training squash-filtering is KEPT (user, same ruling):** a
    branch the chosen squash kills is never trained — Decision 7's
    classification stands, judged against the CHOSEN (oldest) squash:
    resolve position younger than the chosen boundary → counted
    stale-drop, no training. This is option (b) below, NOT (a)
    spec-priority + deferral. The posed text was: when a thread's branch slot and LSQ slot are both
    presented in one cycle, which squash does Commit enact?
    (a) Spec-priority + deferral [investigation's recommendation]:
    the LSQ slot wins (today's spec'd priority, relocated to Commit);
    the branch slot HOLDS at IEW and presents next cycle, where the
    existing cancel test decides it (younger than the violation's
    boundary → subsumed; older → fires its own squash). Lossless by
    construction; no squash timing changes anywhere. (b) Oldest-
    boundary subsumption: Commit compares both slots' positions, the
    older boundary is the final squash, the younger slot is consumed
    as subsumed (side-effects preserved: a subsumed violation still
    acks; a subsumed mispredict emits no corrective). One redirect
    cycle faster in the coincidence case; rewrites the spec'd source
    priority and changes which redirect the frontend sees first.
15. **§6 drain-or-flush gate — SUPERSEDED (Phase 2 plan gap, user
    mechanism RULED 2026-11-25):** the gate as ruled in Decision 13
    (hold the squash while the older buffer prefix drains) was
    implemented in Phase 2 and EXPERIMENTALLY FALSIFIED: cosim
    desync at commit 478 / functional exit=3 @ 10,952, and a control
    experiment (a fixed 2-cycle hold on every commit squash, no gate
    logic, no buffer) reproduced the identical desync — a systematic
    delay between a squash's FTQ redirect and its BPU `squash_req`
    is intolerable to the current front-end/BPU design (pre-ADR
    holds were rare, BPU-initiated rdy refusals, and hold BOTH legs
    together). Gate telemetry: 164 holds, all benign shape
    (singleton buffer; blocker = the squashing branch's own entry;
    ~2-cycle drains), 0 tail-drops. **RULED (user mechanism,
    2026-11-25): squash/mispredict handling is DECOUPLED from
    training and handled IN PRIORITY — the squash is issued the
    cycle it arrives, never waiting on the train buffer. On issuing
    a squash for a thread, BAC clears from that thread's train
    buffer exactly the entries YOUNGER than the squash boundary
    (counted in the stale class — the standing squash-filtering
    rule, applied at the buffer); entries older than or at the
    boundary REMAIN and drain normally afterward (their rows are
    not truncated by the squash; the BPU's drain-time D6
    re-application is authoritative for anything whose row state
    changed). The squashing branch's own buffered train sits AT the
    boundary, survives the clear, and drains after its corrective —
    safe because the corrective itself performs that branch's train
    (the `_do_squash` step-1 train); the late drain is re-judged by
    the drain-time filter (worst case a redundant counter step —
    quality, never correctness). This supersedes Decision 13's
    drain-or-flush bullet and ADR-0057 §6's gate paragraph + its
    'a squash can now wait for trainings' accepted-trade-off line.
    Everything else in Decision 13 / §6 stands (machine-wide
    presentation, filter query, buffer, fenced drop-oldest, census).

## Repro + validation

- Repro (nondet, as observed): `PYO3_PYMTL3_COPY=<copy> PYMTL3_SEED=0
  PYTHONHASHSEED=0 python3 _run_one_test_worker.py
  riscv-arch-test/work/pyo3-o3cl-rv64/elfs/rv64i/M/M-mul-00.elf
  --max-cycles 300000` → assertion at seqnum 60463. Path-dependent per
  Trap #19: loop attempts (reproduced on attempt 3 of 3 on the copy;
  observed on canonical for both tests). Deterministic perm-seed
  conversion attempted and NOT found (SCHED_PERM seeds 0–31 under
  DETERMINISTIC_SCHED do not reproduce) — reported honestly.
- Control: pinned seed 424242 PASS exit=1 @26029 (M-mul-00) / @26019
  (I-add-00).
- Fix must pass: nondet env ×10 attempts each on M-mul-00 + I-add-00
  (zero assertions, all PASS); perm seeds 0–15 + 424242 PASS with
  unchanged cycle counts and unchanged `resolve_train` census (642 on
  M-mul-00 — no resolve dropped, only deferred); functional ACT4 via
  run_all_arch_tests.sh; cosim M-mul-00/I-add-00 (commit-178 stays gone;
  first divergence remains the separate ~4925 store-fault finding); D22
  seed set 5/5; WriteBack + IEW block suites; new directed block test
  (two branch completions in one buffer batch → one resolve per cycle,
  zero lost resolves).

## Spec/ADR refs

ADR-0048 (Accepted) §5/§6/§7 + 2026-09-26 plan-set A3/P2.2/P2.3;
BAC_CL_v2_Block_Spec §1; params.py (IssueWidth_Branch=1,
WritebackWidth=2, MaxWidth=8). Flags: hard decision (Decision 1);
minor spec gap (WriteBack spec amendment included in the fix);
not HW-unfriendly; not a missing-constraint case.
