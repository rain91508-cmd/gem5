# LSQv2 STE100 Spec — Independent Comprehensive Review

- **Date:** 2026-12-19
- **Baseline:** gem5 `50da23895e4d`, branch `pycpu`
- **Scope read:** the 15 files matching `src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2*`
  (4,232 lines): Block, LSQParentCL, TestbenchInjection, VLQ, VSQ, PSQ, StoreUnit,
  LRQ (LoadQueueReplay), LoadUnit, LoadQueueRAR, LoadQueueRAW, LQSupport,
  VectorLSQ, MergeBuffer, StoreSetCL. `REQUIREMENTS.md` and
  `PROJECT_DICTIONARY.md` in the same folder were read for framing only.
- **Independence:** no file under `src/cpu/pyo3/docs/block_spec_cl/` (the original
  copy) was read, and no other reviewer's report under `docs/reviews/` was read.
  Every finding below derives from the STE100 text at the baseline above.
  Headline (Blocker) citations were re-verified by the consolidating reviewer
  against the spec text, with file:line evidence.
- **Method:** four independent passes (structure/Parent/testbench; store side;
  load side; vector/merge/prediction), then deduplication and first-hand
  re-verification of every Blocker. Raw passes produced 134 findings;
  6 duplicates merged, giving **128 consolidated findings:
  19 Blockers, 54 Majors, 32 Minors, 23 Suggestions.**

---

## 1. Verdict

**The architecture's skeleton is sound; the spec as written is not
implementation-ready.**

The core design decisions are good and several of the hardest mechanisms are
argued correctly (see §2). But the current text contains **direct internal
contradictions on data-visible behaviour** — most seriously the cross-line
store drain order (X1), a sizing floor the set's own tables violate (X10),
and a fault-cover rule in MergeBuffer that assumes a hold non-segment
siblings do not have (X19). It also leaves **credit accounting
double-specified** (X5), a **cancel-payment edge unnamed** (X7), an
**AMO hold with no release on one exit path** (X6), and the **RAR
mechanism's only cache input lossy by contract** (X9). Any one of these
lets two conforming implementations diverge, or one conforming
implementation corrupt data or stall.

On the four questions posed:

- **Consistent?** No — at least six direct contradictions between (or
  within) files are catalogued as Blockers, plus a layer of numeric and
  terminological drift in the Minors.
- **Clear?** Mostly, at the sentence level; STE100 discipline is high.
  Clarity fails where normative rules live only inside very long table
  cells (M-store-1), where one identifier carries two meanings (X17), and
  where tables' own numbering cannot be cited unambiguously (M-A18).
- **Self-contained?** No. The set is one spec by design, but load-bearing
  rules — admission, promotion, commit boundary semantics, D-Cache/PL2
  progress premises, the RAR producer contract — live outside the 15 files
  (in Commit, L1DCache, PL2, DTLBProbeCL specs, or in no spec at all).
  §7 collects the imported premises. An implementer of any one path
  cannot sign off liveness or correctness from these files alone.
- **Logically coherent?** The mechanism-level logic is largely coherent
  and often excellent; the incoherence is at the seams (cross-file
  restatements that disagree) and in liveness arguments that assert
  their key step (park escape, TLBI starvation, breaker progress).
- **Functionally correct?** Not as written — see the Blockers. The
  unsafe-direction failures are X1 (byte routing on cross-line stores),
  X9 (missed RAR violation on a dropped release), X11 (echo lifecycle at
  forward-hit free), X19 (live data beyond a truncated `vl`).
- **Hardware-implementation friendly?** This is the weakest axis. The
  spec repeatedly specifies CL-convenient behaviour as the implementation
  contract: six-to-seven combinational prefix folds over 128 entries
  recomputed every cycle (X2), one-cycle whole-array squash clears in
  three blocks (X3, M-D28/D33 class), a 64-entry youngest-match forwarding
  CAM (M-B8), 4-port full-table RAR/RAW CAM scans (M-C9), a full LRU
  permutation for SSIDs (M-D29), and a 1-beat/cycle drain as the sink for
  the whole credit economy (M-A12). Several of these carry an explicit
  "budget is a separate derivation, not stated here" — i.e. feasibility
  at any clock target is undemonstrated for the design's central paths.

**Recommendation:** do not freeze this set for implementation until the
19 Blockers are resolved in the text. Most are local fixes (one wrong
paragraph, one unnamed edge, one missing case in an enumeration); only
X2/X3-class items need design-level decisions.

---

## 2. Verified strengths (checked in the text, no defect found)

1. **`sta_done` anti-vacuity discipline** (Block §0 I18, PSQ §1.2/§3.4):
   residency and check-complete are vacuously true for a pre-STA uop;
   gating both on `sta_done`, with the zero-participation carve-out placed
   at/after STA, is the subtlest store-path correctness point and it is
   handled cleanly.
2. **Credit arithmetic worked, not asserted, for scalar cases**
   (PSQ §3.0): −2/+1/+1 aligned and −2/+0/+1/+1 cross-line lifetimes both
   net to zero against the named mutators; TestbenchInjection §4 #4 states
   a five-term per-uop conservation identity sampled on one counter.
3. **AMO-DRAIN deadlock argument** (Block §6.3): taking `sq_snap`
   pre-own-reserve makes `drain ≥ sq_snap` a strictly-older-stores
   condition and genuinely breaks the drain⇐RMW⇐completion⇐drain cycle
   with no new mechanism.
4. **No-epoch TLBI freshness by construction** (Block §3.3/§6.7, LRQ):
   serialising re-issue behind the in-flight response's landing makes
   stale-response consumption structural, and TLBI condemnation,
   annulment-with-revoke, and stale-class anti-starvation are specified
   with timing.
5. **RAW/RAR window closure:** the RAW P0 same-pass bypass plus the
   matched `num_w_delay = 2` / 3-stage argument (RAW §3.3/§4), and the
   RAR two-cycle born-released fold (RAR §3.1 #3), both check out
   internally; the visibility frontier (not addr-ready) as the single
   RAW registration/release key correctly covers the TLB-miss and
   replay-freed store cases with one condition.
6. **Cross-line accesses as two ordinary cflows** — no UnalignQueue, no
   second-PA field, per-cflow PA/type/forwarding — is the right
   simplification. Its only defect is the ordering contradiction X1/X8,
   not the mechanism.
7. **TLB-response attribution by `tlb_hint`** (PSQ §2, StoreUnit §3.1),
   with per-slot `invalidated` flags and held-until-landing slots,
   correctly solves two-cflows-one-`vsq_id` attribution.
8. **RAW settle identity** (`settle_record` + 3-bit `alloc_gen`, PSQ §2):
   the recycled-slot settle race is closed with an explicit live-span
   argument.
9. **StoreSetCL mechanics:** the LFST allocPtr repair is correct in all
   three clear cases; the same-cycle composition rules (§4) are
   unusually complete; the consumer liveness gate (read `allocated`
   before any age compare) is the right rule stated where the hazard
   lives.
10. **Fail-safe direction discipline:** hash collisions, spurious wakes
    and fold false positives can only cost performance, never miss a
    violation — with the single exception of X9, which is why it is a
    Blocker.
11. **Admission against a running `avail` in program order** (Block I1,
    Parent §3.1 #2), with the bundle-overdraft failure named and the
    `PSQCredits` bound derived and checked at both tiers.
12. **MergeBuffer stale-arrival filtering** by full-width `entry_id`,
    and the faulted-completion recycle bound with named parameters
    (MergeBuffer §3.4 #5), are both sound as stated.

---

## 3. Blockers (19)

### X1 — Cross-line scalar chain order is stated in two incompatible ways
PSQ §3.1 (line 190): "The low line lands first, and the high line lands
second as `link_head`. Drain walks the VSQ chain from `link_head`
(high line, then low line)." PSQ §0 (line 29), StoreUnit §3.6 (line 219)
and VSQ §2 (line 101) state the opposite composition: high issued first,
low prepends as `link_head`, **drain low line first**.
Arrival order also decides which line the first-call credit release
attaches to and which entry STD's byte split ("`vaddr` to line end, then
remainder") meets first. Two conforming implementations route STD bytes
to opposite lines and drain a page-crossing NC/device store in opposite,
externally visible orders. **Fix:** keep the majority form, correct
PSQ:190, and add one worked two-cycle example (issue order, landing
order, `link_head` after each landing, credit release, byte split,
drain order).

### X2 — Frontier folds: six combinational prefix folds over the whole PSQ, recomputed every cycle, budget explicitly deferred
Block:36: "Each frontier is a combinational prefix fold over the PSQ
entry set (PSQ §3.8). The fold recomputes in one cycle. … The timing
and area budget of the combinational fold is a separate derivation,
not stated here." Six frontiers plus `psq_cmt_ptr`/`psq_resv_ptr`,
each a prefix scan over up to 128 VSQ positions whose per-entry
predicate is itself a fold over a PSQ link list, feed dispatch
admission, LRQ wakes, commit gating and the retire walk — every cycle.
Parent §3.4 already lists each frontier's advance events, i.e. most of
an incremental-pointer spec exists. **Fix:** maintain frontiers
incrementally (advance on event, re-scan only on squash/replay-free),
or publish a per-fold gate-depth/fan-in budget and a pipelined
publication rule with latency accounted at every consumer. This also
resolves the Minor that `psq_cmt_ptr` "needs no squash re-base" while
its sibling folds re-base by the I19 min-rule (the two maintenance
models currently coexist unreconciled).

### X3 — `psq_cmt_ptr` is a literal all-commit gate
Parent §3.4: "ROB commit is gated past `psq_cmt_ptr`. The gate is
literal. The gate is all-commit." One pre-STA, Nacked or
check-pending store stalls commit of **every** younger instruction in
the thread, including independent non-memory instructions, for a
duration bounded by TLB walks and replay — not by the bounded RAW-check
latency the text cites. The bounded and unbounded hold classes are
conflated in one pointer. **Fix:** gate only the store's own retire
and younger *memory* retire on residency/check; let non-memory commit
proceed; or bound and separately account each hold class.

### X4 — `boundary_pos = None`: hard error in Parent, the always-legal value in Block/TestbenchInjection
Parent:208: "A `boundary_pos` of None is a hard error." Block §3.1:
`ic_squash`'s `boundary_pos` is "always `None` in v2. The argument
denotes nothing." TestbenchInjection §3 agrees with Block. Read
literally, every legal v2 squash is a hard error; the Parent sentence
presumably means the VLQ `cancel_after` range bound, but the two
quantities share one name. **Fix:** rename the VLQ range bound and
scope the hard-error sentence to that call.

### X5 — Credit accounting is double-specified: five "exhaustive" mutators plus an `eorn`/IORN threshold test with no mutators
Block:25: `free_credits` has "five mutators, exhaustive". Block:206 and
Parent §3.1 #2: admission "also reads the over-reserve threshold form:
outstanding reservations at or below `PSQSize + eorn`, equivalently
`free_credits ≥ IORN − eorn`". PSQ §3.0 gives `eorn` debit/recovery
rules in different vocabulary ("remainder" vs StoreUnit §3.5's
"claim", neither given a formula), credits only accept-pops (not
cancel-free/replay-free/park-release), so `eorn` ratchets toward zero
under squash/replay-heavy workloads and admission tightens
monotonically with no diagnostic. The five-term conservation counter
(TestbenchInjection §4 #4) cannot observe an `eorn` leak, and which
test wins when the two disagree is unstated. **Fix:** pick one
mechanism — delete `eorn`/IORN, or specify its storage, mutators,
precedence, a formula for the debit, and a six-term conservation
counter.

### X6 — AMO `amo_hold` release (W38) is defined only for the drain exit; the replay-free exit names no release
VLQ:50/133: the Parent fires `release_amo_hold` "when the store half's
VSQ entry is freed by drain" — "1 call for each drained AMO store".
PSQ §3.1: "An AMO victim replays its whole uop from the IQ" — a
replay-free, not a drain. VSQ §3.2 #1a's free triggers are drain,
retire edge and cancel-marked async free; replay-free is none of them,
and no statement in VLQ/VSQ/PSQ/StoreUnit fires W38 on that path (or
states that it defers to the re-issued drain, or covers repeated
replay-free / load-half trap). A held AMO load half pins `ld_wb_ptr`,
which pins RAR release and LRQ progress for the thread.
**Fix:** enumerate every VSQ-entry exit and state the W38 obligation
for each.

### X7 — Cancel-return residual payment has no named paying edge
PSQ §3.7 (line 299): a cancelled uop pays per entry "plus
`nsLsElem_resv − k`" (or the `psLsElem_latched` form), "computed once
per uop"; `cancel_return` fires on every VSQ FREE/DEALLOC keyed only
by `(tid, vsq_id)` and "carries no amount". A uop's entries free
asynchronously; the text never says whether the residual rides the
first free, the last free, or a split. Early payment over-credits the
pool while slots are still held (over-admission follows); double
payment corrupts it, surfacing later as a spurious
`free_credits < 0` hard raise far from the cause. **Fix:** name the
edge (recommended: the last entry's free, detected by a per-key
freed-count reaching k), state the per-key state retained until then,
and add the invariant `paid(uop) ≤ held(uop)` at every intermediate
edge.

### X8 — "Order within a uop is free" contradicts the ordered-uop and cross-line drain rules in the same section
PSQ:263: "**Order within a uop is free.** The entry's beats issue in
any order across its cflows." The qualifications that follow cover
only `ordered` uops; a cross-line scalar is not an "ordered uop", so
the literal text permits high-before-low drain for exactly the case
X1's other statements forbid. No single enumerated drain-order
predicate exists. **Fix:** one rule: (a) scalar cross-line — link
order, low first; (b) ordered vector — link order, ≤1 beat/cycle;
(c) all other uops — any order; plus a statement of which classes the
hierarchy can observe reordered.

### X9 — RAR release port is lossy by contract, undetectably
RAR:45: "The port has no queue and no ack. … A dropped release is a
missed marking and a producer contract violation. RAR cannot detect
a dropped release. This contract is the permanent form." A dropped
eviction/snoop release means a true load–load ordering violation is
silently missed — the only unsafe-direction failure in the set — and
the real producer's serialisation is deferred to an unwritten spec.
The testbench injector that stands in for it is itself limited to
one release per cycle and never generates `is_resp=True`
(TestbenchInjection §1), so the general E1 contract is never
exercised either. **Fix:** give `release` a small queue with
back-pressure or a per-cycle vector of line addresses; state the
producer contract as a checkable valid/ready interface in Block §3.2.

### X10 — `RAWSize` violates its own floor in the set's own tables
RAW:37: "The VLEN-tier floor is `RAWSize ≥ MaxFlowNum`." RAW:38:
"`RAWSize = 56` at the parity tier, `MaxFlowNum` = 64 at the
VLEN = 512 tier". Block §2.2 (line 200) repeats both numbers in one
row while asserting "`RAWSize ≥ MaxFlowNum` holds at every VLEN
tier", and Block:237/313 restate the floor. Either the parity tier
is VLEN=512 and 56 < 64 breaks the floor, or no legal RAWSize is
stated for that tier. (The minimal config's exemption does not cover
the parity tier.) **Fix:** one per-tier sizing table, asserted
consistent wherever the floor is restated.

### X11 — D-Cache echo lifecycle self-contradicts at forward-hit completion
LRQ:106: "A forward-hit completion frees the entry with this bit
set. The read stands cancelled. The slot rebirth waits two cycles
after the free." LRQ:185: a marked entry enters the FreeList mask
only when "marked ∧ ¬echo_pending ∧ ¬tlb_echo_pending". LoadUnit:214:
a cancelled read produces **no** response — so `dcache_echo_landed`,
the only named clearing event, can never fire for this case; §2 also
says the bit is "cleared … at free", which would make the hold
vacuous; and the two-cycle rebirth rule appears in no §3 rule and no
§4 timing row. Response-aliasing safety for a recycled `lrq_idx`
rests on an unimplemented rule and a contradiction. **Fix:** pick
one model (cancelled reads still land a dropped echo, or
completion-with-echo enters a named rebirth-delay state with its
counter and timing) and state it in LRQ §3.5 + §4.

### X12 — Cross-thread LRQ hog is unreclaimable; no per-thread floor on the load path
LRQ:84: aggregate depth with "no per-thread admission floor".
LRQ:228: the squash-breaker must "never choose another thread's
load", and its victims come only from the *stalled* thread. A thread
that fills all 120 LRQ entries starves the other thread, which owns
no victim to free; §3.8's claim that §3.9 discharges full-queue
stalls is therefore structurally false for the hog case. The same
pooled-with-no-floor pattern repeats in RAR, RAW, the PSQ credit
pool and the single global FreeList drain. **Fix:** a small
per-thread guaranteed floor, or breaker victimisation of the
*occupying* thread's youngest blocking entry when the stalled thread
owns none.

### X13 — Data-only parks hold free-list slots outside the credit invariant; the all-slots-parked escape is ambiguous
PSQ §2: "Invariant: `free_credits + outstanding = PSQCredits`" and,
in the next rows, "A park holds a slot and moves no credit" (also
§3.0/§3.2). If `outstanding` counts reserved credits, admission
(which reads `free_credits` combinationally) admits stores whose
STA can never allocate once slots are parked; if it counts held
slots, the invariant is false whenever a park exists. Whether a
waiting STA uop's **own** park is an eligible victim for its own
replay search — the all-slots-parked escape — is not stated, and
the §3.6 liveness proof never closes that case. **Fix:** define
`outstanding`; bound parks per uop/thread (charged against
`ORBSize`); state the own-park victim rule; extend the §3.6 proof.

### X14 — `canWB`-in-squash-range is a hard raise, but trap/head grants create `canWB` on uncommitted uops
PSQ:299: "A `canWB` entry inside the range is a hard raise. A
committed uop is never in a squash range." VSQ §3.2 #3/#4: the trap
grant and head grant set `canWB` on uops of an instruction that has
**not** committed (the head grant explicitly drops only `commits`).
Disjointness of grant and cancel sets is argued in prose across two
files and depends on Commit §3.7's `include_inst` boundary semantics,
which are not in this set; a redirect whose boundary is the granted
instruction itself (the `include` arm) is not shown impossible. A
spec-boundary question is thereby converted into a machine check on
a legal-looking event. **Fix:** prove disjointness inside VSQ §3.3
for both `include` arms, or make `redirect_clean` skip (not raise
on) `canWB` entries and state where their drain/free completes.

### X15 — Single-slot owed-training carrier cannot honour "no owed call drops"
Parent:154: `state_train_hold[tid]` "holds one `store_vsq_id` and
one `load_pc`, plus an owed bit." Parent:257: one shared training
call per cycle, alternating between threads, "No owed call drops."
A second owed presentation in the same thread while the slot is
occupied has nowhere to live and no merge/overwrite rule (the
oldest-wins merge is stated for violation presentations, not for
training debt). **Fix:** prove at most one outstanding debt per
thread from the class-pending rules, make the carrier a small FIFO,
or give training its own per-thread call (see Suggestion S-A29,
which deletes the carrier, the alternation state and the coupling
for one extra port).

### X16 — I8 admits the set's own authoring gate cannot be met today
Block:64 (I8): every sub-block spec §6 names real test files and
"every named test file exists at its exact path", but "the only test
files on disk are `test_w0_frozen_ports.py` and `test_wrow_census.py`.
So the pass condition cannot be satisfied today and must not be read
as satisfied." TestbenchInjection's implementation home is a
directory that census contradicts. This is honest, and it means no
mechanism in the set currently carries the red-test evidence the set
itself requires. **Fix:** downgrade the status claim in the Block
header until the named files land; do not let other specs cite these
mechanisms as settled meanwhile.

### X17 — `nsLsElem` is simultaneously the flow count and a different credit count
VectorLSQ:92: a UNIT_STRIDE store "reserves the cflow bound
`ceil(VLENB/64) + 1` credits instead of the flow count" (9 at
VLEN=512/EEW=8, vs a flow count of 64). VectorLSQ:100: "In all modes
`nsLsElem` counts all flows of the uop" and §3.1 #1 asserts
`nsLsElem == flowNum(uop)`; §2 calls `nsLsElem` "the credit count".
The release arithmetic `free += nsLsElem − psLsElem` and the premise
`psLsElem ≤ nsLsElem` (line 108) read differently under the two
meanings; admission can over-reserve ~7× or under-reserve and break
credit conservation. **Fix:** split the identifiers (`nsLsElem` =
flow count; a separate credit count), restate the release arithmetic
and §3.1 #1 as two asserts.

### X18 — Widening destination mapping contradicts the destination-offset rule and overflows the register
VectorLSQ:159: an element-mode flow `e` targets byte offset
`e × (EEW/8)`. VectorLSQ:161: "Under widening, flow `e` maps to
register element `e` at byte offset `e·(SEW/8)`" with
`e ∈ [0, VLEN/EEW)`. At EEW=8/SEW=16/VLEN=128, `e` runs to 15 and
the offset to byte 30 of a 16-byte register. Either the widening
flow count is VLEN/SEW (and `flowNum = VLEN/EEW` over-counts,
breaking participation/`vstart` arithmetic) or line 161 is wrong.
**Fix:** one rule — widening flows = destination (SEW) elements;
flow `e` reads EEW bytes and writes SEW bytes at `e·(SEW/8)` — made
consistent across `flowNum`, MergeBuffer §2 and line 159.

### X19 — MergeBuffer fault cover assumes a hold that non-segment siblings do not have
MergeBuffer §3.2 #5 (line 142): "Each non-segment uop completes and
fires independently when its bitmap fills." §3.4 #1 (line 160): "A
sibling that already completed is covered the same way. Its slot is
still resident under the §3.2 segment hold." The segment hold
(§3.2 #3) is the **only** hold stated. A 2-chunk non-segment
fault-only-first load whose chunk 1 faults after chunk 0 completed,
fired, woke consumers and released its slot leaves live loaded data
beyond the truncated `vl` in an already-committed destination, and
consumers may already have read it. **Fix:** extend the hold (or a
visibility/scoreboard gate) to all siblings until the instruction's
fault state is final, or restrict `fof` to single-chunk instructions
and say so.

---

## 4. Majors (54)

### Structure / Parent / testbench

- **M-A7 (merged with M-B15, M-D7) — Global park + global credit pool =
  cross-thread convoy by construction.** Parent §3.6 rule 6: under a
  global park "all following store dispatches park too, in all
  threads"; rule 0: "Priority becomes a convoy while the head waits";
  PSQ §2: `free_credits` and the free list are single global pools;
  VectorLSQ:124 makes a parked head block every later store dispatch.
  One thread's wide vector head (reserving the mask-independent
  worst case, X17) parks the other thread's 2-credit scalar stores;
  promotion is one grant/cycle shared round-robin; no fairness or
  starvation bound is stated. Fix: a small per-thread guaranteed
  reserve exempt from the park, or a scalar bypass lane (S-A31), plus
  a stated cross-thread starvation bound.
- **M-A8 — NSQ holds a "full Instruction object reference" ×128, with
  no field list.** Parent §2/§3.6 rule 5. The largest Parent structure
  is the least specified; a hardware holder needs an enumerated field
  set ({rob_idx, vsq_id, pc, operand ids, flags, nsLsElem, tid}).
- **M-A9 — Parent's "no CAMs" claim vs its own range searches.**
  Parent:158 ("The parent holds no CAMs") against §3.2 order 7c's
  one-cycle invalidation of every pending-table record with a
  `rob_idx` in a range (≤120 records, no resume point) and the
  rob-keyed ROB-head walks of §3.3. Cost the comparators honestly or
  make the clear mark/epoch-based.
- **M-A10 — One-cycle squash mark to every child + same-cycle frontier
  skip is not a credible timing story.** Parent §3.2 + §4.2:325. The
  fan-out touches 13+ children, several with full-table range walks,
  and §4.2's "one event read at three points" papers over a real
  1-vs-2-cycle ambiguity for `rdy()`/re-admission. Fix: a per-row
  latency column (cycle N vs N+1) in the §3.2 table.
- **M-A11 — `bc_free_sq_entries` knowingly publishes a loose
  (over-stating) count.** Parent:148 admits the tight count is
  `min(VSQ_free[tid], ⌊free_credits_global/2⌋)` and publishes the
  looser minimum; TestbenchInjection §4 #10 concedes a scalar store
  still refuses at the published value 1. Rename/dispatch allocates
  against a ready signal the authoritative gate then refuses.
  Publishing the tight count costs one shift.
- **M-A12 — Drain width 1 beat/cycle is the sink for the whole credit
  economy, with no bandwidth derivation.** Block §2.3: one uop's drain
  takes 16 cycles at VLEN=128 (64 at VLEN=512); credits, VSQ entries,
  NSQ promotion and the commit gate all return through this single
  port shared by all threads and store kinds. "That cost is accepted"
  is asserted with no dispatch-rate vs drain-rate analysis. Fix:
  publish the sustainable-throughput derivation, widen to 2, or
  revisit the no-store-buffer rule (I10) explicitly.
- **M-A13 — Reset: in-flight responses "land under the ordinary landing
  rules against post-reset state" (Block:15).** With no epoch on
  translate/D-Cache responses, a pre-reset response whose hint
  collides with a post-reset allocation of the same slot is
  indistinguishable from a genuine one; "can match only live
  post-reset state" names the failure case, not a guard. Fix:
  quiesce/drain outstanding requests before reset release, stated as
  a platform contract.
- **M-A14 — Reserved `memoryType` codes and unmatched PMA addresses
  have no DUT behaviour, only test assertions** (Block:580, Block:306).
  Hardware has no asserts: a reserved code takes the bit-form class
  predicates into undefined territory on exactly the accesses where
  ordering matters most. Fix: a fail-safe default (device-IO
  semantics + access fault) and total predicates over all 8 codes.
- **M-A15 — `async_fault_record` is fire-and-forget into an unspecified
  recorder, with fabricated attribution.** Block §3.8: "Recording
  capacity and overflow policy are the recorder's business"; two
  fault types carry an all-ones `tid` sentinel (unrelated to `TidW`)
  and a fabricated `priv = M`. Exactly-one-record is claimed but
  unguaranteeable at an unbackpressured sink. Fix: minimum recorder
  depth + in-record overflow flag; a dedicated `attributed` bit.
- **M-A17 — Testbench oracles are partially circular.** TestbenchInjection
  §2/§4 #3: the E2 responder imports `classify` from the model package
  (isolated truth-table tests aside); §3: the stub computes `nsLsElem`
  with the same VectorLSQ §2 formula the DUT asserts against. Outside
  a fixed literal set, formula is checked against itself — systematic
  errors in classification and credit counts are the least likely to
  be caught. Fix: an independently written oracle for randomised
  cross-checking.
- **M-A18 — Parent's wiring/read-mesh tables cannot be cited
  unambiguously.** §1.2a rows run 1,2,4,…,19 then a second 15,16,17;
  no row 3. §1.2b claims "60 rows" while containing W1a–W48 with gaps
  and out-of-order rows. In a set whose correctness mechanism is
  identifier-exact cross-referencing, census-based tests cannot be
  written against a self-contradictory census. Fix: renumber uniquely
  and generate the count mechanically.
- **M-A19 — `excl_in_flight`: a per-hart serialising flag with a "dead"
  squash clear, an orphan clear, and no test for its negative
  invariant.** Parent §2/§3.2 order 7d/W41. All NC LR/SC traffic per
  hart serialises on one flag whose release depends (among others) on
  the drain frontier passing the LR's `sq_snap` — if that frontier is
  itself held (X3, M-A7), the flag sticks and all later NC atomics
  stall. The negative invariant ("no squash may clear a live flag")
  has no testbench driver.
- **M-A20 — Multi-thread behaviour is specified everywhere and
  parameterised/tested nowhere.** Block §2: `MaxThreads = 1` is "the
  only configuration this set is parameterized for"; §2.4a's N-form
  configuration is formula-evaluated but no suite runs it. Global
  park, round-robin alternation, owner-filtered folds — the most
  intricate Parent machinery — degenerates at N=1 (TidW=0). Fix:
  scope the claims to N=1, or require one N=2 suite before the SMT
  rules are cited as settled.

### Store side

- **M-B7 — Replay search: "single searcher, no arbiter" contradicts
  multi-lane serialisation; window cancel is unbounded in effect.**
  PSQ §1.1 vs PSQ:194 ("they serialize in pass order so later
  searches see earlier frees" — that is arbitration, and a chain of
  up to 3 searches × 64-entry scans in one cycle). A vacuous retreat
  still cancels the whole `(target, old psq_resv_ptr]` window, so the
  cheapest trigger causes the most collateral replays and can thrash.
  Fix: a real multi-cycle/busy protocol or one lane/cycle with
  round-robin; bound window cancel; require replay-rate counters.
- **M-B8 — Forwarding is a full 64-entry CAM with youngest-match
  priority encode over 64-bit bitmaps, priced nowhere** (PSQ §3.3/§4).
  Per query, per entry: line-PA compare, tid, age-interval test,
  byte-overlap, type gate, class classification, then a youngest-wins
  reduction over wrap-aware keys — × LoadPorts queries, in one cycle,
  plus VLEN-wide hit-data muxing. This path, not drain, will likely
  set the LSQ clock or force a pipeline re-cut that invalidates the
  s2→s3 latency LRQ/RAW assume. Fix: price it; consider banking by
  line-address low bits (S-B26).
- **M-B10 — `resp_pending` is one bit per VSQ entry for up to
  MaxFlowNum outstanding beats; the "last response" counter's owner
  is unnamed** (VSQ:47/48, PSQ §2). An early clear frees the entry
  while an NC beat is outstanding; a missed clear wedges FREE/DEALLOC
  and `resp_frontier`. Fix: state the per-uop outstanding-beat
  counter, its owner, width and behaviour on cancel/replay-free/
  discarded responses.
- **M-B11 — NC SC held-destination protocol spans three files, and its
  same-cycle race is decided by a rule quoted from an unread file.**
  StoreUnit:188, VSQ:92/97 (`dest_release_pending`: "No exit-path
  clear"), with mark-first semantics defined in Commit §3.4. A lost
  or mis-ordered verdict either leaks a physical register or releases
  it while the SC result is still owed. Fix: restate mark-first
  locally; guarantee exactly one `nc_sc_verdict` per drained NC SC
  beat, including the squash cases.
- **M-B12 — Cross-line pair: the non-faulting half can forward and
  RAW-check before the faulting half traps** (StoreUnit:219, PSQ
  §3.3). Drain is safe (no commit ⇒ no drain); forwarding is not
  addressed. The trap-squash argument that would make it safe is
  never stated. Fix: fault-mark both halves, or state and prove the
  invariant that every consumer of the hit half is younger than the
  faulting store and inside its trap squash range.
- **M-B13 — TLB transaction table: entry-driven re-issue priority can
  starve fresh STA under repeated TLBI** (PSQ §2/§3.9). The
  non-starvation argument ignores the recurring demand source
  (re-marking by repeated shootdowns/Nacks); 64 pending re-issues
  against 16 slots with strict re-issue priority makes fresh-store
  latency unbounded. Fix: aging or a reserved fresh-class slot
  partition; size the table from DTLB latency × issue rate.
- **M-B14 — Drain cursor chases a mutating prepend list; the
  deferred-node revisit has no fairness bound** (PSQ:263). "Mismatch
  ⇒ end-of-list ⇒ restart" is safe only if restart eventually visits
  every deferred node; with continuous prepends the bound (chain
  length ≤ MaxFlowNum) is never invoked. Fix: state the bound, or
  replace the chase with a per-uop next-to-drain counter.
- **M-B17 — VSQ retire walk's stated bound (≤ `uopNum_max` per call)
  is violated by its own marked-entry skip term** (≤ VSQSize). A walk
  that must skip up to 128 marked entries to retire 8 visits up to
  136 entries in one cycle — precisely in post-squash cycles. Fix:
  one honest bound (visited vs retired), or a multi-cycle skip with
  resume state.
- **M-B18 — StoreUnit STA is occupancy-serial per uop** (PSQ:190,
  StoreUnit:216): a vector STA holds its pipeline for `psLsElem`
  cycles (16 at VLEN=128; 64 at VLEN=512 by the same formula);
  a cross-line scalar holds s0 for two cycles; arbitration is
  fixed-priority with vector above scalar. Mixed-stream store-address
  throughput is set by the widest uop, and scalar RAW-check latency
  becomes vector-length-dependent. Fix: pipeline cflows of different
  uops through STA, or state the accepted throughput model.

### Load side

- **M-C5 — RAW revoke does not annul in-flight nukes, contradicting
  its own soundness claim.** RAW:125: "The revoke annuls no pending
  detection. … The selection fires as latched" (even when
  re-execution already completed correctly). RAW:115: "A load that
  never produced data never fires a nuke." The willRevoke mask covers
  only the same-cycle P0 case. Fix: annul P1/P2 selections whose
  victim is revoked (the `alloc_id` is already latched in the pipe),
  or delete the equivalence sentence and bound the spurious-nuke rate.
- **M-C6 — NC LR `excl_in_flight` orphan release can hold a pipeline
  stage indefinitely** (LoadUnit:190/193). No arm covers the prior LR
  squashed after issue, the clearing SC squashed, or `drain` never
  reaching `sq_snap`; the held pass occupies `s2_l` and back-pressures
  s1 with no timeout, Nack or LRQ cause. Fix: a squash/kill clear arm;
  state the drain-progress argument or drop the drain conjunct.
- **M-C7 — Cacheable park holds an s3 stage and re-scans three CAMs
  every cycle, with liveness imported from PSQ** (LoadUnit:225/232).
  NC was given `C_DM` + LRQ retry precisely to avoid holding a stage;
  cacheable park has no bound, and each park cycle burns a PSQ
  forward scan, a RAR scan and a PL2 attempt per parked instance.
  Fix: convert long parks to LRQ replay after a bounded count, or
  state a bound and back off the re-query.
- **M-C8 — Commit-gated IO/device loads retire before they execute;
  the architectural contract is under-flagged** (LRQ §3.3,
  LoadUnit:214 row 6). The instruction retires, destination-release
  machinery arms, and only then is the device read issued; a fault
  becomes data 0 + an async record. That is a legitimate choice for
  side-effecting reads, but no file states plainly what a program
  observes, the ordering vs younger committed instructions, or
  interruptibility between retire and read. Fix: one normative
  paragraph in LRQ §3.3.
- **M-C9 — RAR/RAW CAM port and energy cost is server-class hostile
  as specified** (RAR:101/§3.4: 4 full-table passes/cycle over 96
  entries; RAW:141: 4 contributors × 56 entries × key+mask CAMs;
  LQSupport §5 declines banking as "a hardware floorplanning
  concern"). The spec mandates the observable behaviour of the scans
  while disclaiming any structure that makes them buildable. Fix:
  specify a banked/filtered reference structure with identical
  semantics and latencies.
- **M-C10 — RAW folded key has deterministic aliasing, not "rare"
  collisions.** LQSupport:111: an address pair differing in both bit
  `j` and bit `j+22` cancels in the XOR — "deterministic, not
  rare-random". RAW §0 calls Kind-1 false positives "rare". A strided
  pattern at a 4 MiB-related stride nukes (and MDP-trains) on every
  store, permanently. Fix: correct the wording; consider a non-linear
  fold so no fixed stride aliases identically.
- **M-C11 — NC/device loads allocate RAR registrations that can never
  match** (RAR:81/94/130): slot, CAM write and occupancy until the
  `ld_wb_ptr` frontier passes, with every consumer conjunctively
  disabled. Fix: skip allocation when `is_nc_or_device`.
- **M-C12 — Squash-breaker has no rate limit and no progress argument
  for its own victim classes** (LRQ:226/230, §5). For `C_TM`/`C_RAR`/
  `C_RAW` victims, refetch can re-block on the same cause and the
  breaker can fire again without bound — a stall converted into
  unbounded flush traffic. Fix: restrict Class 2 to causes whose
  wake producer is the ungenerated head, or suppress re-victimisation
  until the blocker frontier moves.
- **M-C13 — LRQ wake evaluation is a full-table poll every cycle**
  (LRQ §1.2/§3.2/§4): 120 entries × frontier compare + target-valid
  read + cause decode, plus banked age selection. The spec's own
  "spurious wakes are benign" principle is exactly what makes a
  cheaper approximate/set-only wake legal, but none is specified.
  Fix: per-cause wake vectors computed once per frontier movement,
  with the poll kept as the formal semantics.
- **M-C14 — FreeList drain (`free_width = 4`) makes squash recovery a
  first-order latency and couples the threads** (LQSupport:131). A
  full-width squash frees ~60 LRQ slots over ~15 cycles, during
  which generation keeps refusing tails — exactly when the machine
  is refetching. Fix: raise `free_width` for the LRQ instance or
  allow a free-to-alloc bypass up to the accepted mask count.
- **M-C15 — Split-load partial RF writes: the safety chain is one
  sentence per link, in three different sections** (LoadUnit:214 rows
  5c/5d, §3.6 #5, §3.8). Partial writes are safe because early
  completion fires only at the second pop, and consumers read only
  after completion, and a faulting pair's register is dead — but the
  first-half L2-pop × second-half-fault interaction is never walked
  through. Fix: one worked state table in §3.6 covering
  {head first, high first} × {complete, replay, fault, kill} ×
  {L1 pop, L2 pop}.
- **M-C16 — Page-crossing NC split contradicts the "NC stays one
  cflow" headline, and the tail-type fault is found only after the
  head has executed** (LoadUnit §0 vs §3.2 #7 vs §3.1 #1(c)/#3). The
  §0 bullet reads as a blanket rule; the exception is three sections
  away, and §3.2 #7's "the tail proceeds as an ordinary frag1 cflow"
  contradicts §3.1 #3 for a class that never injects frag1. Fix:
  amend §0 to "within one page"; add a split-pair population table
  in §3.6.

### Vector / merge / prediction

- **M-D2 — see X18** (widening mapping; counted there as a Blocker).
- **M-D3 — Trap `vstart` is chunk-granular, contradicting precise
  first-fault `vstart`/`vl_new`** (VectorLSQ:171 vs MergeBuffer
  §3.4). Re-executing a chunk prefix is unargued for loads (harmless
  if values identical — not stated) and for non-cacheable stores
  (not harmless); `vstart` vs `vl_new` precedence when both fire is
  unstated. Fix: carry the precise faulting element, or state the
  simplification with a per-memory-type safety proof and a
  precedence rule.
- **M-D4 — The natural-alignment invariant makes every misaligned
  vector element trap, with no statement that this is the
  architectural intent** (VectorLSQ:108). Stride=1 and arbitrary-index
  streams are the common case for strided/indexed modes; either this
  is a large unstated restriction (belonging in §0/§5 with fault
  priority), or the invariant is over-strong and the
  `psLsElem ≤ nsLsElem` premise fails for straddling flows. Fix:
  state the misaligned policy architecturally and re-derive the
  cflow bound for the split case.
- **M-D5 — `UNIT_STRIDE_WHOLE`'s no-line-crossing argument assumes an
  8-aligned base that nothing guarantees** (VectorLSQ:92/108). A
  `vl1re64`-class uop with a non-8-aligned base straddles a line and
  breaks the one-slice-one-cflow premise; no admission or s0 check
  is stated. Fix: name the base-alignment condition or split the
  partial slices.
- **M-D6 — Indexed-operand beat arithmetic is self-contradictory**
  (VectorLSQ:154). One beat carrying `VLEN/idx_eew` elements of
  `idx_eew` bits is exactly VLEN bits — the whole index register —
  so "successive beats" never occur and the pacing rule is vacuous
  or wrong. Fix: define beat width in bits and derive
  elements-per-beat from it.
- **M-D8 — `fs_idx` single-entry-per-thread dispatch latch rests on
  an unstated dispatch invariant, and the no-match case is a
  "protocol error"** (VectorLSQ:85). A recycled `rob_idx` can bind a
  new instruction to a killed spread's delayed sibling accept,
  merging fault state across instructions; hardware gets no
  recovery from the error case. Fix: a generation bit or
  squash-cleared `valid`; define no-match as allocate-fresh or NACK.
- **M-D9 — Ordered indexed loads are declared unordered, which is
  wrong for non-cacheable/device memory and for fault precedence**
  (VectorLSQ:198). Read order and count are observable for device
  regions; `vluxei` ordered forms exist to serialise them; and the
  min-fault recovery is stated only for `fof` loads. Fix: gate the
  unordered freedom on cacheability; state the min-fault rule for
  non-`fof` traps.
- **M-D10 — Ordered stores drain at ≤1 beat/cycle with no cost
  discussion** (VectorLSQ:198): up to 64 cycles/uop at VLEN=512 even
  when all addresses are disjoint. Element order constrains
  overlapping cflows and whole-store visibility, not every beat.
  Fix: issue in link order at up to `DcacheWritePorts`/cycle and
  complete in order via a completion pointer (see §8).
- **M-D17 — `ctx_arrived` has one bit per chunk, but segment
  instructions have more uops than chunks** (MergeBuffer:80). An
  `(nf+1)=8`, 2-chunk segment instruction has 16 uops and 8 chunk
  bits; `e_first` finality can trigger when only one field's context
  landed. The "fields share chunk masks" claim does not address each
  uop's own `vl`/`vstart` window. Fix: size `ctx_arrived` per uop,
  or prove the sharing claim including the window argument.
- **M-D18 — Non-cacheable replay is "last-write-wins", contradicting
  the idempotence claim and hiding a duplicate device access**
  (MergeBuffer:28 vs §3.1 #3 (iii)). A replayed NC load re-reads the
  device — a second side effect and a possibly different value
  (FIFO, clear-on-read). Fix: pin the first returned value, or
  document the re-read semantics per memory type and drop the
  "idempotent" claim for that class.
- **M-D19 — Vacuous-completion deferral "bound" does not bound**
  (MergeBuffer:133). "First slack cycle, bounded by the finite
  LRQSize cflow pool" — the pool refills continuously, so arrivals
  can fill every write grant indefinitely; the same pattern infects
  the §3.2 #6 bounded-wait claim. Fix: aging (reserve one grant per
  N cycles for pending fills).
- **M-D20 — Fault-cover writes are unpriced against the VRF write
  pool** (MergeBuffer §1.2/§3.4 #1): up to `uopNum` whole-register
  fills for one fault, charged against the same `LoadPorts` grants
  as live arrivals; at LoadPorts=3, uopNum=8 a single fault consumes
  ≥3 cycles of the entire VRF write bandwidth, and §3.4 #5's recycle
  bound counts fires, not cover writes. Fix: price cover writes in
  the bound, or narrow the cover to the affected byte range.
- **M-D21 — Arrival before exec context is a hard raise, resting on
  an unstated pipeline-latency guarantee** (MergeBuffer §3.1 #2:
  context arrives "cycles before s3"). A fast hit or a future
  pipeline change turns a latency expectation into a fatal assert.
  Fix: a 1–2 entry skid buffer per slot, or a held arrival.
- **M-D29 — SSID recency is a full total-order permutation updated on
  every store dispatch and training** (StoreSetCL:81): a 64-entry
  shift network at dispatch rate, with same-cycle multi-update
  ordering already only loosely defined. True LRU is far more state
  than the predictor's value justifies. Fix: pseudo-LRU or a FIFO
  victim pointer (the cost of a suboptimal victim is performance-only
  by the spec's own backstop argument).
- **M-D30 — Training is silently dropped when the store has already
  left `storeList`, biasing the predictor against exactly the fast
  stores that train best** (StoreSetCL §3.2 #0, §3.4 #5). A store
  that drains quickly — the common L1-hit case — can be gone before
  the violation presentation arrives; the SSIT link for its next
  dynamic instance is what is lost. Fix: a stated training grace
  window on `free_store`, or carry `store_pc` in the violation
  payload.
- **M-D31 — Per-cflow vector violations train on the instruction PC
  and can clear a `strict` bit a scalar sibling pattern set**
  (StoreSetCL §3.2 rule 3). Multiple payloads from one vector
  instruction rewrite both SSIT slots in presentation order; the
  outcome is an artefact of that order. Fix: make rule 3 monotonic
  within an instruction, or train vector loads once per instruction.
- **M-D32 — `free_store` is "explicitly unordered" against squash,
  yet `storeList` uniqueness across `vsq_id` recycling depends on
  their composition** (StoreSetCL §4 vs §2 invariant 2). A
  `free_store` for incarnation N applied after a same-cycle
  `alloc_store` of incarnation N+1 with the recycled id deletes the
  new record. Fix: order `free_store` before `alloc_store` writes
  in §4's composition list, like the squash clears.
- **M-D33 — `storeList`'s CL-CAM vs RTL direct-indexed equivalence is
  asserted for hits only** (StoreSetCL:77) — not for the squash walk
  (a VSQSize-step read-modify-write in RAM form, contradicting the
  one-cycle claim), nor for the same-cycle port mix (≤4
  `mark_store_addr_ready` + `violation` + `replay_free` +
  `free_store` + bundle inserts against one RAM). Fix: state the RTL
  port/banking budget per operation, or specify the walks as
  multi-cycle with bounds.

---

## 5. Minors (32)

- **m-A21** — Both `C_KILLED`=8 and `C_DM`=9 are called "the ninth"
  (Block:131), on different counting bases in consecutive sentences.
  State the totals once: 9 replay causes (values 0–7, 9) plus one
  kill mark (8).
- **m-A22** — At least five dead quantities ride the "frozen" surface
  (`VsIdxW` deprecated alias; unread `squashed`/`predicated`;
  `l1_data` — a full line of data on every translate response, read
  by no consumer; store-side `is_frag1` presented as 0). Mark them
  reserved-must-be-zero / receiver-must-ignore at the type level, or
  drop them.
- **m-A23** — Block's contents jump §6 → §9; Parent §3.7 points jump
  5 → 7. A reader of these files alone cannot distinguish "retired"
  from "lost in editing". One line per file naming the retired
  numbers closes it.
- **m-A24** — `bc_contribution` ordering uses undefined `M(·)`/`U(·)`
  notation (Parent §3.4). Define it or spell the constraint in words.
- **m-A26** — Testbench `prefill_psq(n)` contradicts its own "no state
  written behind a port" guarantee (TestbenchInjection:132); prefill
  states may be unreachable in the real machine, invalidating
  conservation assertions made from them. Define prefill as an
  emit-sequence macro with reachable-state constraints.
- **m-A27** — `sbuf_empty` is an external L1D status, a tied-off
  testbench constant, and a future live term in a fence-adjacent
  aggregate — and no test obligation ever drives it to 0. Add a
  responder obligation to toggle it.
- **m-B19** — The longest normative content sits in table cells of
  several hundred words (PSQ:47–66), against the set's own 25-word
  sentence discipline for table-cell prose (REQUIREMENTS.md). Two of
  this review's Blockers are statements that exist only inside §1.1
  cells. Move any rule with a behavioural consequence into a numbered
  §3 item.
- **m-B21** — `set_executed`'s ≤5/cycle fan-in bound has no stated
  overflow behaviour, and its enumeration does not obviously exclude
  a constructible 6-arrival cycle on a fire-and-forget port. Prove
  the bound per producer, or name the hard assert and which producer
  must stall.
- **m-B22** — NC SC drain eligibility uses `data_arrived` ("set by
  first cflow-form `write_data`") where the safe predicate is the
  SC-specific operand capture (PSQ §2/§3.5/§3.2). Define
  `nc_sc_ready = is_sc ∧ ¬cacheable ∧ operand-captured`.
- **m-B23** — The no-alias assert (VSQ §3.3b) quantifies only over
  `sq_snap`, while its carrier list includes `mdp_wakeup` payloads
  and `block_ref`, for which aliasing-after-recycle is handled only
  by a liveness gate that passes against a *wrong, re-allocated*
  store. State per carrier whether aliasing is impossible,
  performance-only, or excluded by the assert.
- **m-B24** — The outstanding-beat table is sized by `PSQSize` with
  no relation to drain latency; NC/device beats (unstated, long
  latency) share it with cacheable beats, so an NC burst can stall
  all drain and amplify through the in-order `resp_frontier`. Split
  the accounting by response class or size the NC share explicitly.
- **m-C18** — `generation_alloc`'s ordering key `(lq_idx, tid)` does
  not order a frag1 against its own head (same `lq_idx`); prefix
  acceptance can accept either half first across implementations.
  Extend the key to `(lq_idx, is_frag1, tid)`.
- **m-C19** — `C_DM` is last in cause arbitration and has no ageing;
  NC retry storms are unbounded (each retry consumes the full
  s0–s3 query bundle). Add a small per-entry attempt counter with
  backoff.
- **m-C20** — RAR's non-parked same-cycle window closure rests on an
  L1 invariant cited only as "L1DCache I9/P4" (RAR §4) — a cache that
  does not exist yet in the set. Promote it to a named external
  assumption with a stated fallback.
- **m-C21** — The RAW matched-delay pair (`num_w_delay = 2` ∧
  3-stage pipeline, RAW §4) is exact-timing coupled with no checker
  obligation if a derivative design changes one side. State it as a
  single named invariant with a required cross-check.
- **m-C22** — StoreSet training loss in the RAW merge is bounded only
  "except under predictor thrash" (RAW §3.3 #5) — the exception
  swallows the bound in exactly the regime where training matters.
  Queue one deferred training presentation for the oldest dropped
  loser, or state an accepted-loss rationale with a measured bound.
- **m-C23** — Dead stored bits: the RAW key's `[1:0]` has no match
  consumer yet is stored and written through a 2-cycle-delayed CAM
  (LQSupport:111); RAR's `data_valid` is carried on every request
  "reserved and inert (always False)". Drop both or give them a
  function.
- **m-C24** — Response matching uses two different identities in
  adjacent paragraphs (LoadUnit §1.2/§4, LRQ §2): routing tag from
  `lq_idx`, attribution by `cflow_hint = lrq_idx`, TLB attribution
  by `tlb_hint = lrq_idx`, with the joint uniqueness domain across
  the LoadPorts instances sharing PL2 never stated, and the
  dependence on the LRQ echo hold (X11) never named at the matching
  sites. One paragraph per response kind: routing key, attribution
  key, uniqueness domain, precondition.
- **m-C25** — Load-critical constants and semantics are all external
  (LRQ:24 "This file states no local constants"; LoadUnit:61/252
  give bounds and latency inequalities only). Acceptable layering
  for a twin set, but each file's header should state that the
  dependency is normative, and LoadUnit §4 should give numeric
  defaults for `L1_HIT_LAT`/`L2_HIT_LAT`.
- **m-D11** — Zero-participation store free is stated as two
  different events (VectorLSQ §1.3 vs §3.3 #3). One sentence: at the
  coalesce edge both conjuncts are deemed true and the single call
  fires.
- **m-D12** — A replayed store re-latching the iq-idx latch has no
  collision rule with a still-live original latch (VectorLSQ §1.1/§2).
  State that re-issue is only possible after the first free edge, or
  that re-latch overwrites and the first notification is a no-op.
- **m-D13** — Squash drop of the iq-idx latch is a full CAM range scan
  (≤ VLQSize+VSQSize entries, wrap-aware compare) with no stated
  drain rate (VectorLSQ:85/165). State the rate/bound, or index
  latches by IQ cluster.
- **m-D22** — MergeBuffer storage arithmetic is internally
  inconsistent: the completion record is 21 bits by its own field
  list (3+9+7+1+1) but 20 in the §2 table and total; the fault-record
  row excludes its `(tid, rob_idx)` key (~1.5–2 kb at parity) from a
  table titled "Total (sized bits)". Recompute (total 11,381/4,181)
  and include the key or retitle.
- **m-D23** — The fault-record table's depth is `VLQSize` (per load
  *uop* slot) but records are per *instruction* and live from
  dispatch to retire; the NACK-on-full admission gate therefore
  couples dispatch to ROB retire progress, and that forward-progress
  argument is never stated. State it; consider freeing the record
  when the last sibling completes and no fault is latched.
- **m-D24** — MergeBuffer squash physical free is "asynchronous" with
  no rate, bound, or re-allocation rule (MergeBuffer:56, §3.3/§4).
  Give the drain rate and the worst-case cycles to full
  re-allocation after a full squash.
- **m-D25** — `fof` + `UNIT_STRIDE_WHOLE` is excluded in VectorLSQ
  only by a generous reading of its raise list, and in MergeBuffer
  only by a §5 remark with no `alloc_slot`-time check. Name WHOLE
  explicitly in both.
- **m-D34** — `storeList` carries two dead fields (`addr_ready`:
  "definitional-only (no operational reader)"; `rob_idx`:
  CL/assertion-only), one of them toggled by the block's highest-rate
  call, and headline invariant 1 is phrased over the dead bit.
  Drop both from hardware state; restate the invariant over
  LFST/`clear_lfst` events.
- **m-D35** — SSIT has no PC tag, so every valid row is a "hit" for
  every PC that hashes there; the text alternates between treating
  index equality as a hit and as a collision, and never states
  tag-less indexing as a §0 decision. An implementer may "fix" it by
  adding a tag and silently change training dynamics. State the
  decision and that the false-positive rate is controlled only by
  table size and the threshold clear.
- **m-D36** — The threshold-clear exemption can pin SSIT rows
  indefinitely (a long-latency address keeps its LFST slot), and
  neither decay counter advances for CSR-off vector stores, so decay
  stops in vector-store-heavy phases (StoreSetCL §3.2 #5, §3.1 #4,
  §3.5). Cap exemptions at one; advance counters on all store
  dispatches.
- **m-D37** — `mdp_wakeup` is "one bundled call per cycle" in §1.0
  and emitted per-handler (up to 4/cycle) in §3.3 step 2; the merge
  point is never named. Name it (e.g. the `@update_once` pass-end
  collection).
- **m-D42** — Terminology drift: bare "sibling" is used for both
  chunk siblings and segment field siblings in the fault/merge
  discussion (MergeBuffer §3.2/§3.4, VectorLSQ §3.5) — the ambiguity
  is part of what hides X19/M-D17. Qualify every use.
- **m-B20 / m-C17 / m-D41 (merged)** — see §7: the store, load and
  vector paths each have liveness-critical gates and progress
  premises that live one or more hops outside their files, in chains
  up to four files deep (VectorLSQ → LoadUnit/StoreUnit → PSQ/LRQ →
  MergeBuffer).

---

## 6. Hardware-cost summary (the recurring pattern)

The Majors and Blockers above share one root: the spec states the CL
model's convenient form as the implementation form, and defers the
budget. The concentrated costs, all at parity sizing:

| Structure | As specified | Concern |
|---|---|---|
| Six VSQ-id frontiers + commit/reserve pointers | Combinational prefix folds over ≤128 entries, recomputed every cycle (X2) | Cycle-time limiter on dispatch/commit/wake paths; budget explicitly unstated |
| PSQ forwarding | 64-entry youngest-match CAM, ≤ LoadPorts queries/cycle, VLEN-wide data mux (M-B8) | Classic SQ CAM critical path |
| RAR + RAW | 4 full-table CAM passes/cycle (96 entries) + 4 parallel key+mask scans (56) (M-C9) | Area/power; no sanctioned banked form |
| LRQ wakes | Full 120-entry poll every cycle (M-C13) | Power scales with size even when one frontier moves |
| Squash clears | One-cycle whole-array/range operations in Parent (M-A9/A10), StoreSetCL (128 LFST writes + slice scan), MergeBuffer/VSQ analogues | Multi-write FF arrays or full clear networks; the standard fix (epoch/generation tags) is not used |
| StoreSet recency | Exact 64-entry LRU permutation, shift on every dispatch/training (M-D29) | Disproportionate to predictor value |
| Drain | 1 beat/cycle total (M-A12) | Every upstream width feeds a 1-wide sink; 64-cycle vector drain at VLEN=512 |
| STA | Occupancy-serial per uop, ≤ MaxFlowNum cycles (M-B18) | Mixed-stream throughput set by widest uop |

None of these is necessarily fatal — prefix folds, CAMs and serial
drains are all buildable at *some* frequency and area — but the spec
never names the frequency/area envelope it is designing to, so
"hardware friendly" cannot currently be answered yes for any of them.

## 7. Self-containedness: imported premises that need one home

The set's own policy (REQUIREMENTS.md) is that a statement lives at
its mechanism home and is reached by reference. That is defensible.
What is not defensible is that several *correctness and liveness*
premises live outside the 15 files entirely, or nowhere:

1. **RAR producer serialisation** — deferred to a future producer's
   own spec (X9). This is a correctness premise, not a detail.
2. **Commit boundary semantics** (`include_inst`, mark-first) —
   load-bearing for X14 and M-B11, owned by Commit §3.4/§3.7.
3. **D-Cache finite-accept premise** for cacheable park liveness —
   stated in PSQ §3.6, consumed in LoadUnit:232 (M-C7).
4. **L1 line-view invariant** closing RAR's same-cycle window —
   cited as L1DCache I9/P4, a block with no spec in this set (m-C20).
5. **The E1 snoop contract** generally (rate, `is_resp` semantics) —
   exercised only in its weakest form by the testbench (M-A16 class;
   folded into X9's fix).
6. **Reset quiescence** for in-flight responses (M-A13) — a platform
   contract stated nowhere.
7. **Participation set, cflow formation, bank-conflict split** for
   the vector path — LoadUnit/StoreUnit §3.1a, reached through chains
   up to four files deep (m-D41).

**Recommendation:** one "External premises" section in the Block spec
listing each imported premise, its owner, and the in-set mechanism
that depends on it. That single page converts self-containedness from
false to honestly-bounded, and gives premise drift a place to be
caught.

## 8. Performance and hardware-cost suggestions (23)

Priority-ordered by expected benefit per unit of design churn:

1. **Incremental frontiers** (from X2): maintain each frontier as a
   pointer advanced by its already-listed events; re-scan only on
   squash/replay-free. Removes the largest timing risk and makes the
   squash re-base rule uniform.
2. **Epoch/generation tags for whole-array clears** (StoreSetCL LFST
   and SSIT, Parent pending table, MergeBuffer slots): squash clear
   becomes O(1); stale rows fail the tag check. Replaces three
   one-cycle whole-array operations.
3. **Bank the forwarding CAM and the frontier folds** by low
   line-address bits or per-thread halves: owner filtering already
   discards half of every scan at parity; bank-local youngest
   reduction halves CAM energy per query and shortens the reduction
   tree. Price the free-list fragmentation (bounded by the per-thread
   floor in X12/M-A7).
4. **Per-thread credit floor + scalar bypass lane** (X12/M-A7):
   scalar stores (2 credits, the common case) admitted when their
   thread's floor allows, even under another thread's parked vector
   head.
5. **Widen drain to 2 beats/cycle, or publish the throughput
   derivation that justifies 1** (M-A12). At minimum, split the
   outstanding-beat accounting by response class so NC latency cannot
   head-of-line block cacheable drain (m-B24).
6. **Ordered-store completion pointer** (M-D10): issue in link order
   at up to `DcacheWritePorts`/cycle, complete in order; only
   overlapping successors wait.
7. **`vl`-aware vector reservation** (VectorLSQ §0/§4.1): `vl` is
   dispatch-known for most instructions (the preceding `vsetvl`'s
   result); a two-tier reservation (static bound as fallback,
   `vl`-clamped bound when known) releases PSQ credits in the common
   case. Reserve the static form for unknown-`vl` dispatches.
8. **Unit-stride fast path** (StoreUnit §3.1a): contiguous,
   mask-hole-free unit-stride stores formed directly as one or two
   cflows with an implicit identity element set, bypassing the
   general coalesce pipeline and per-entry `elem_set` routing.
9. **Separate `elem_set` storage** (from M-B25 class): the PSQ `data`
   buffer's two-tenant overloading (element set, then store data)
   costs three same-cycle ordering rules; the set is small
   (≤ MaxFlowNum × ElemIdxW bits) next to a VLEN-wide buffer.
10. **Skip unproductive registrations**: NC/device loads skip RAR
    allocation (M-C11); passes already known at s2 to be
    non-productive skip RAR/RAW registration (extends the existing
    s3 revoke population backwards).
11. **Cause-aware LRQ selection boost** for `C_TM` and `C_SO` (one OR
    level in the arbiter): both sit on critical wake chains; age-only
    selection leaves that latency on the table.
12. **Fold the two echo mechanisms into one** parameterised tracker
    (kind ∈ {dcache, tlb}): halves the four-port echo surface
    (W39/W40/W43/W44) and removes the class of drift that produced
    X11.
13. **Born-fault completion from the LRQ**: a fault latched on the
    entry is fully known at selection time; completing it directly
    frees an s0–s3 pass per TLB-walk fault. If pipeline traversal is
    required, state why.
14. **Non-linear RAW/RAR key folds** (M-C10): an XOR-with-rotated-copy
    or CRC-style fold removes fixed-stride deterministic aliasing at
    trivial gate cost.
15. **Pseudo-LRU / FIFO victim for SSIDs** (M-D29), **confidence bits
    in SSIT** (train on second violation, decay instead of clear),
    **3–4 LFST slots per SSID** (the 3rd in-flight producer is
    currently invisible and the wrap case silently drops the
    oldest), and an **issue-time LFST re-check** for loads dispatched
    in the same cycle as their producer store (currently missed by
    construction, StoreSetCL §3.1 #5).
16. **Derive, don't store, `elem_valid`** in the EEW=SEW case (it is
    a pure reduction of `byte_arrived` groups), and **skip physical
    VRF writes for agnostic-policy bytes** (mark arrived-without-write),
    saving write-port bandwidth in the pool that M-D20 shows is
    contended by fault-cover writes.
17. **Per-thread training call** (from X15): one extra port deletes
    the owed-training carrier, the alternation state, and a
    cross-thread coupling, and halves training latency under
    contention.
18. **Publish the tight `bc_free_sq_entries`** (M-A11): one shift.
19. **Segment field-pair packing** for EEW ≤ 32: an nf=7, LMUL=8
    segment load is up to 64 uops against 16 MergeBuffer slots; the
    residency limit should at minimum be named as a dispatch stall
    rule with its forward-progress argument.
20. **Suppress vector early completion for streaming/indexed modes**
    unless the predicted fill is near: the NACK/re-push bookkeeping
    for a usually-wrong speculation is priced nowhere.
21. **Dispatch throttling hints**: expose coarse `rar_full`/`raw_full`
    watermarks to dispatch/IQ so loads throttle before burning an
    s0–s3 pass purely to discover a full table.
22. **Shared RAR+RAW registration file**: one allocation and one CAM
    write per cflow, two valid bits with the two existing free laws
    and match networks — registration storage and s2 write ports
    roughly halve. Worth a priced comparison before the two-table
    structure freezes.
23. **Observability as a requirement, not an afterthought**: counters
    for replay searches, victim frees by class, window-cancel sizes,
    park allocations/Nacks, `eorn` saturation cycles, per-thread
    credit-starvation cycles, breaker firings by victim class, and
    drain-cursor restarts. Every thrash mode found in this review is
    currently invisible in the specified observability.

## 9. What to fix first

If only five things are done before any implementation starts:

1. **X1 + X8** — one drain-order rule for cross-line stores, stated
   once, with a worked example. (Data corruption class.)
2. **X19** — the MergeBuffer fault cover for already-completed
   non-segment siblings. (Data corruption class.)
3. **X9** — a non-lossy RAR release contract. (Missed-violation class.)
4. **X5 + X7 + X13** — one credit mechanism, one named residual
   paying edge, one park accounting that satisfies its own invariant.
   (Accounting/liveness class; these three interact and should be
   fixed together.)
5. **X2** — a decision, in the text, on folds vs incremental
   frontiers, with a budget. (Feasibility class; every other block's
   timing assumptions depend on it.)

The remaining Blockers (X3, X4, X6, X10, X11, X12, X14, X15, X16,
X17, X18) are each local text fixes — a renamed argument, an added
case in an enumeration, a corrected number, a scoped claim — and
should be landed as such, with the corrected text re-checked against
every restatement of the same rule elsewhere in the set (several of
these findings exist precisely because a rule is restated in two
places and only one was updated).

---

*End of review. Scope and independence as stated in the header: the
15 STE100 files at `50da23895e4d` only; the original
`block_spec_cl/` set and all other reviewers' reports were not read.*
