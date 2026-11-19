# LSQv2 Spec Set — Independent Consolidated Review (2026-11-18)

**Scope.** The 15 LSQv2 spec files in `src/cpu/pyo3/docs/block_spec_cl/` (5,178 lines total),
at gem5 `pycpu` HEAD `a0f675c717` (2026-11-18):

| File | Lines |
|---|---|
| `LSQv2_Block_Spec.md` | 941 |
| `LSQv2_LSQParentCL_SubBlock_Spec.md` | 383 |
| `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | 227 |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | 386 |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | 484 |
| `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | 246 |
| `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | 218 |
| `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | 319 |
| `LSQv2_LQSupport_SubBlock_Spec.md` | 196 |
| `LSQv2_LoadUnit_SubBlock_Spec.md` | 348 |
| `LSQv2_StoreUnit_SubBlock_Spec.md` | 375 |
| `LSQv2_MergeBuffer_SubBlock_Spec.md` | 292 |
| `LSQv2_StoreSetCL_SubBlock_Spec.md` | 271 |
| `LSQv2_VectorLSQ_SubBlock_Spec.md` | 277 |
| `LSQv2_TestbenchInjection_Spec.md` | 215 |

**Questions asked.** Is the spec consistent, clear, self-contained, and logically
coherent? Is the architecture functionally correct and hardware-implementation
friendly? What would improve it in performance and hardware cost?

**Method — independent, spec-first.** Six slices worked in parallel, each reading
only its assigned spec files fresh from the text, plus a cross-cutting slice that
read all 15 for interface, census, ordering, and lifecycle invariants. No file
under `src/cpu/pyo3/docs/reviews/` was opened by any slice — no other reviewer's
report, no prior review, no consolidation, response, grill, or status file, and
no ADR or plan-set document. Cross-checks were limited to greps inside the 15
spec files and `ls` checks for CL/test paths the specs name. Findings are
spec-text findings: the `pymtl3/o3/lsq_v2/` CL directory the specs cite does not
exist in this tree (N-61), so no finding below could be checked against CL, and
none claims a CL match. The consolidation re-verified the HIGH findings against
the current spec text by direct grep/read (see §9 for what was verified how);
MEDIUM/LOW findings are reported as the slices verified them, deduplicated
where two or more slices found the same defect from different sides. Where two
slices disagreed in severity or framing, the consolidation kept the stronger
evidence and notes the disagreement. Finding IDs are new (`N-01` … `N-104`);
they do not reuse any earlier review's numbering.

**Severity.** HIGH = functional correctness failure (silent wrong data,
deadlock/livelock, unimplementable as written). MEDIUM = inconsistency or
ambiguity that can produce divergent implementations, a missing interface or
census, or a major hardware-cost/timing problem. LOW = clarity or documentation
defect, naming, minor redundancy.

## 0. Verdict

**Not sign-off-ready as a sole implementation source.**

The set is a serious, unusually self-aware piece of specification: the credit
accounting is audited in closed form, the wiring census is exhaustive and
self-checking, the visibility-key rework and the vacuity discipline are
carefully argued, and the spec honestly registers what it has not proven
(g-21 UNMET, post-ORB liveness owed, PT01/PT14 owed, I8 test gate PENDING).
None of that changes the verdict, because the HIGH findings below are defects
in the specified behaviour itself, not gaps in polish:

- **N-01** deadlocks dispatch-admitted stores under the spec's own definitions
  (the reservation pointer never advances past them).
- **N-03** makes a legal 4-store dispatch bundle unrecordable at the stated
  credit-draw rate, breaking the credit conservation invariant the set rests on.
- **N-05** lets a stale LRQ entry be selected as a normal re-issue and consume
  a possibly-invalid PA.
- **N-06/N-07/N-08** are three VectorLSQ formula defects, two of which produce
  wrong data (swapped widening/narrowing labels; a missing chunk term that
  re-addresses chunk 0's bytes).
- **N-09/N-10** are two storage defects: a completed high side with no home,
  and a fault latch wiped by the next cflow.
- **N-02** is the set's own admission: the liveness proof for the post-ORB
  PSQ-full path is owed, not proved — so the architecture cannot be certified
  deadlock-free from this spec.
- **N-04** leaves the squash range itself undetermined (two predicates for the
  same boundary).

The MEDIUM findings are dominated by three themes: (i) payment/atomicity edges
named in one place and missing in another (credit draw, cancel return,
generation atomicity, commit-width scaling); (ii) wiring-census gaps where a
real call or scaling rule is missing from a table that claims exhaustiveness;
(iii) timing/area budgets owed for full-ring combinational work demanded every
cycle. The LOW findings are mostly wording, counts, and unvalued parameters —
except that several of them (EpochW, `fu_real_complete` width, PA width) are
unvalued parameters on frozen ports, which are MEDIUM-adjacent and are flagged
as such in the text.

**Counts: 104 findings — 10 HIGH, 51 MEDIUM, 43 LOW.**

| Slice | HIGH | MEDIUM | LOW |
|---|---|---|---|
| 1 Top-level + Parent | 2 | 7 | 6 |
| 2 VLQ + VSQ + PSQ | 3 | 9 | 9 |
| 3 RAW + RAR + Replay + LQSupport | 1 | 13 | 9 |
| 4 LoadUnit + StoreUnit + MergeBuffer | 2 | 8 | 10 |
| 5 StoreSet + VectorLSQ + TestbenchInjection | 3 | 10 | 5 |
| 6 Cross-cutting | 1 | 12 | 7 |
| **Consolidated (deduplicated)** | **10** | **51** | **43** |

Deduplication merged: the post-ORB liveness proof (slices 1, 2, 6); the
generation-atomicity contradiction (slices 3, 6); the match-function signature
mismatch (slices 3, 6); the retire-width/commit-width scaling gap (slices 2, 6);
the missing CL directory and the 1-of-251 test census (all six slices). One
slice-2 cross-reference mentions an "H-04" that was not in that slice's
delivered list; the verified residue is carried as N-76, and the phantom
reference is recorded in §9 rather than silently completed.

## 1. HIGH findings

### N-01 (HIGH) — The reservation pointer never advances past dispatch-admitted stores: deadlock in the common case
- **Location:** Block §0, "Reservation pointers" row; Block §3.1; Parent §3.1 #2,
  §3.6 rule 2; corroborated by PSQ §3.0.
- **Spec text (verified by grep).** Block §0: "`psq_resv_ptr[tid]` is the
  scheduling gate … it advances past exactly the granted head on each promotion
  grant (the grant is the advance event …), head-first in VSQ order per owner."
  Parent §3.6 rule 2: "the promotion head is the thread's oldest parked entry";
  "Promotion fires only when the running balance covers the selected promotion
  head's `nsLsElem`"; "One grant per cycle." Block §3.1 / Parent §3.1 #2: a
  store whose admission conjunction passes is admitted at dispatch with
  "credits taken at the insert edge" — no pointer advance is stated at the
  admission edge. Parent §3.1 #2 (verified): "an admitted store waits in the IQ
  and a parked store waits in the NSQ until the pointer reaches it (grant
  advance, head-first in VSQ order per owner…)".
- **Why it matters.** Under the spec's own definitions, a dispatch-admitted
  store is not a "parked" entry and therefore never becomes a promotion head,
  so no grant ever fires for it and `psq_resv_ptr` never advances past it. At
  reset `psq_resv_ptr = 0`, so the first admitted store (vsq_id 0) may schedule,
  but the second admitted store (vsq_id 1) is younger than the pointer and can
  never schedule. With no parked head, no grant ever fires, so the pointer is
  stuck at 0 forever. The stall occurs precisely in the plentiful-credit case;
  the scarce-credit case (parking → promotion) is the one that works. The
  un-STA'd store holds `psq_cmt_ptr`, its instruction can never commit, the ROB
  fills, dispatch stalls — a hard deadlock, not a slowdown. The only rescue
  reading (grants cover every ungranted head, admitted or parked) contradicts
  the firing condition: it would re-gate an already-paid head on
  `avail ≥ nsLsElem` (double-counting its credits) and, at one grant/cycle,
  would cap newly-eligible stores at 1/cycle — contradicting the provisioned
  `storeAddrPorts = 2` + `VStoreAddrPorts = 1` STA issue bandwidth. Either
  reading is broken; the spec states neither.
- **Fix owed.** State the advance rule for dispatch-admitted heads explicitly —
  e.g. admission itself advances the pointer past the admitted head in VSQ
  order, or promotion grants cover all ungranted heads with zero additional
  credit take for already-admitted heads — and reconcile the grant rate with
  the STA port census (either raise the grant rate or state a 1-store/cycle
  scheduling cap as the intended bound). The search-window invariant
  "in-window ⇒ holder exists" (Parent §3.6 rule 4) also rests on this advance
  rule plus `psq_cmt_ptr ≤ psq_resv_ptr`, so the ruling must cover both.

### N-02 (HIGH) — Central liveness proofs owed by the spec's own register: g-21 UNMET, post-ORB liveness owed
- **Location:** Block §0, "Self-contained (qualified)" banner; Block §8 open-items
  register (g-21 UNMET, post-ORB liveness owed, PT01, PT14); PSQ §0 (R5
  liveness bullet), §3.5, §3.6.
- **Spec text (verified by grep).** Block §8: "`g-21` / frontier monotonicity …
  STATUS: UNMET"; "Status: 4 live items in this register (`g-21` UNMET;
  post-ORB liveness owed; PT01 EORN/IORN invariant proof owed; PT14 timing
  budgets owed)". PSQ §0: "The liveness obligation itself — the former §20 G-25
  head-advance proof — is NOT discharged by this replacement: it transfers to
  the replay/search machinery undischarged, and no replacement proof is claimed
  here." PSQ §3.5: "Monotone; no deadlock is claimed here beyond the Q15 waiting
  composition — the former §20 G-25 head-advance proof does not transfer, and
  its replacement is undischarged." PSQ §3.6: "the replacement proof — with
  victim order, eligibility, and a monotone measure — is owed and undischarged.
  No claim in this file asserts that the replay/search machinery preserves the
  drain frontier's advance." Parent §3.4's replacement argument: "the gate
  satisfiable by waiting: a store at commit head implies older stores committed
  with canWB set, drain consults canWB and never commit, so older resident
  entries drain while gate holds; remainder covered by PSQ-owned search /
  self-replay. Replacement liveness proof owed in PSQ spec and not asserted here."
- **Why it matters.** This is declared, not hidden — but it means the spec
  cannot be signed off: every gate in the design depends on the six frontiers
  being monotone (g-21), and the retire/drain/commit path after the ORB deletion
  (ADR 0058) has no liveness proof. The deleted ORB exchange
  (promote-oldest/evict-youngest, with its circular-escape proof) was the
  correctness pillar that kept the R1-amended retire gate satisfiable at zero
  credits. The waiting argument as written has three unstated dependencies:
  (a) it assumes older entries keep draining while the commit gate holds, which
  requires their `canWB` to already be set — true only if commit advanced up to
  the head, which depends on the commit-gate predicate whose neighbor statement
  is PARKED (N-21); (b) it assumes the PSQ-full search finds a victim when the
  waiter is at the commit head — the argument that younger entries cannot be
  `canWB`-marked while an older waiter holds the head (retire is in-order at
  the ROB head, Q-17) is nowhere stated in these files; (c) the cross-thread
  bound is explicitly not claimed (N-20). A retreating frontier would re-open
  gates (re-issue, re-retire) with no stated recovery. Sub-point with no stated
  argument at all: the empty-search self-replay arm ("replay-free the partial
  run, wait until drain freed enough for the whole run, re-issue once") assumes
  drain makes progress in exactly the state where the search found nothing —
  drain progress in that state is asserted nowhere.
- **Fix owed.** Discharge g-21 and the post-ORB liveness proof, or keep the
  verdict at "not sign-off-ready"; at minimum, write the three arguments
  (a)–(c) into the spec as lemmas with their exact dependencies, plus a monotone
  measure over (waiter's position, victim age, `psq_resv_ptr`) that strictly
  improves on every replay/search/retreat step, so the proof obligation is
  checkable rather than a bare "owed".

### N-03 (HIGH) — `reserve_credits` draw rate (2 pairs/call, 1 call/cycle) cannot record a legal 4-store dispatch bundle
- **Location:** PSQ §1.1 (`reserve_credits` row), §3.0; VSQ §1.1 (`enq_alloc`
  row); Block §2.3/§2.6/§7; Parent §3.1.
- **Spec text (verified by grep).** PSQ §1.1: "`reserve_credits` … `(tid,
  [(vsq_id, nsLsElem)] ≤ 2)` … ONE VEC CALL per cycle, up to 2 (`vsq_id`,
  `nsLsElem`) pairs (bound = draw rate)". VSQ §1.1: payload "`(tid, [(vsq_id,
  nsLsElem)] ≤ 2)` — one vec call, up to 2 (`vsq_id`, `nsLsElem`) pairs".
  PSQ §3.0: "the ≤ `StoreInsertPorts` figure is the per-call payload bound —
  one vec call per cycle, up to 2 pairs — not a total across several calls".
  Dispatch width is `StoreInsertPorts` = 4 (Block §2.3), so a legal bundle is
  `{16, 2, 2, 2}` (Block §2.6/§7). The other accounts disagree with this slice:
  Parent §3.1 says "`(tid, [(vsq_id, nsLsElem)] ≤ 2)` per call … (≤
  `StoreInsertPorts` reservations per cycle across calls)" (i.e. two
  calls/cycle), while Block §7 says the bundle is "drawn over two cycles at the
  `reserve_credits` bound of ≤ 2 pairs per call: the first call carries
  `{MaxFlowNum, 2}`, the second `{2, 2}`" (i.e. takes lag admission by a cycle).
- **Why it matters.** Credit conservation — the set's core invariant, with a
  hard assert `0 ≤ free_credits ≤ PSQSize + ORBSize` (PSQ §2) — requires every
  take to be recorded exactly once. Under the PSQ/VSQ stated rate, 2 of a
  4-bundle's takes have no slot in the admission cycle, and no deferral rule is
  stated anywhere in the three queue files (who holds the pending takes, how
  the next cycle's `avail` seed is corrected for them, what a squash in the
  intervening cycle reads). Consequences if the takes are dropped: `free_credits`
  is under-decremented (over-admission next cycle) and `nsLsElem_resv[(tid,
  vsq_id)]` is unwritten for those uops, so §3.7's not-yet-STA'd cancel arm reads
  an unwritten record — over-return (tripping the `free_credits` max assert)
  or under-return (permanent credit leak → admission starvation). The
  same-edge claim makes it sharp: Parent §3.1 says "The credits are taken at
  the same edge as admission through the PSQ `reserve_credits` call", which the
  2-pair rate makes impossible for a 4-bundle.
- **Fix owed.** Rule one form and strike the others: (a) widen the vec to ≤ 4
  pairs/call (matching `StoreInsertPorts`); or (b) allow two `reserve_credits`
  calls/cycle; or (c) throttle dispatch to 2 stores/cycle; or (d) specify the
  deferred take (holder, seed correction, squash-in-window behaviour). The PSQ
  §3.0 parenthetical ("not a total across several calls") directly contradicts
  (d) and must be struck or corrected either way.

### N-04 (HIGH) — The cancel range predicate is stated both ways: "≥ in both arms" vs "≥/> per include"
- **Location:** VLQ §1.1 (`cancel_after`), §3.4 step 1, §6
  (`test_redirect_uop_cancel.py`); VSQ §1.1, §3.2 ordering note, §3.3 step 1,
  §6 (`test_redirect_cancel.py`); PSQ §3.7, §6 (`test_redirect_clean.py`).
- **Spec text.** VLQ §3.4 step 1: "position `≥ boundary_pos` in both arms (ADR
  §20 G-38 as amended by U-001 … `include_inst` selected the start at the
  emission)". VLQ §6 test row, with `boundary_pos` explicitly defined as "the
  boundary slot's emitted `lq_snap` frontier": "with `include_inst` the boundary
  instruction's own entries and everything younger cancel (`≥ boundary_pos`),
  without it they survive and only the strictly-younger range cancels
  (`> boundary_pos`)". VSQ §3.3 step 1 says "`≥ vsq_snap` in both arms", but VSQ
  §3.2's ordering note says "`≥ vsq_snap` / `> vsq_snap` per `include`", and VSQ
  §6 says "assert the `≥/>` predicate selects the boundary instruction's own
  entries accordingly". PSQ §3.7 says "`≥ vsq_snap` in both arms"; PSQ §6 says
  "the freed set is exactly the range `≥/> vsq_snap` per `include`". (The phrase
  "both arms" was confirmed present 4/5/3 times across the VLQ/VSQ/PSQ files.)
- **Why it matters.** The two readings give different canceled sets for the same
  `boundary_pos`. Under the "≥ both arms" rule, `boundary_pos` is the emitted
  start, already include-adjusted (¬include ⇒ anchor's own frontier = first
  younger position; include ⇒ boundary's pre-dispatch frontier). Under the test
  rows' ">" arm, with `boundary_pos` defined as the emitted start, the first
  younger entry escapes the squash — a dead store drains (wrong memory) or a
  dead load completes. Conversely, if `boundary_pos` were the boundary's own
  position, "≥ both arms" would kill the boundary instruction's own live entries
  (lost store). The spec therefore does not determine the canceled set; the name
  `boundary_pos`/`vsq_snap` denotes two different quantities (emitted start vs
  boundary's own frontier) in different sentences.
- **Fix owed.** Define `boundary_pos`/`vsq_snap` once (recommend: the emitted
  start, already include-adjusted, per U-001) and strike every "`>`" / "`≥/>`
  per include" formulation in §6 test rows and the VSQ §3.2 ordering note — or
  define it as the boundary's own position and make the predicate
  include-dependent in the normative sections. Either way the test rows and the
  normative sections must agree.

### N-05 (HIGH) — LRQ normal candidate predicate omits `¬stale`: a stale entry can be selected as a normal re-issue and consume an invalid PA
- **Location:** LRQ §3.3 (Candidates predicate) vs §3.6(i); also §3.3 stale
  bound, §2 `stale_last`, §6 `test_stale_bound.py`.
- **Spec text (verified by grep).** §3.3: "Candidates = `allocated ∧
  ¬scheduled ∧ ¬blocking ∧ ¬pass_in_flight ∧ ¬head_gated`". §3.6: the stale
  re-arm is "a **selection class of its own, admitted on the mark**"; §6
  `test_tlbi_stale.py`: "a stale entry is not selectable for a normal re-issue".
  The normal predicate contains no `¬stale` conjunct, and nothing else in §3.3
  excludes stale entries from the normal class.
- **Failure mode.** A stale entry can satisfy Candidates: `stale` does not set
  `blocking` (`tlbi_inv` only marks `stale` and latches `stale_epoch`), so a
  stale entry whose cause is `C_DM` (born unblocked, §3.2) or whose cause wait
  already cleared is an unblocked stale entry. The stale bound then creates the
  exact interleaving: "the stale class takes `reissue_out` unless the previous
  `reissue_out` winner was a stale-class entry and a normal candidate exists
  this cycle, in which case the normal class takes it." On such a cycle the
  normal class picks its oldest Candidate — which may be the stale entry itself
  (it is older than the genuine normal candidate). It re-issues with
  `retranslate=0` and consumes the possibly-invalid PA: wrong data if the PA was
  remapped, or a fault/access to a page no longer owned by this VA. In a TLBI
  storm (many entries marked stale at once) back-to-back stale winners are the
  norm, so the bound *forces* alternation into the normal class exactly when
  stale entries are plentiful. `test_stale_bound.py` does not pin this: its
  fixture uses a genuinely non-stale normal candidate, so the test passes while
  the hole (stale entry chosen as the normal winner) is untested.
- **Fix owed.** Add `¬stale` to the Candidates predicate in §3.3 and state that
  the stale class and the normal class are disjoint; extend
  `test_stale_bound.py` with the case "previous winner stale + oldest Candidate
  is itself stale → the stale entry is NOT selected as normal; the next
  genuinely-normal candidate is."

### N-06 (HIGH) — VectorLSQ §3.4, "SEW≠EEW composition" paragraph: the widening/narrowing formulas are labelled backwards, and as written both halves are ill-formed
- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md` §3.4, final paragraph (after
  the destination-byte-offsets paragraph).
- **Spec text (verified by grep).** *"Destination byte offset is `e × (EEW/8)`;
  i.e. SEW element `⌊e·EEW/SEW⌋` at intra-element byte `(e mod (SEW/EEW))·(EEW/8)`
  for widening, SEW elements `[e·(EEW/SEW), (e+1)·(EEW/SEW))` for narrowing;
  `vstart` stays SEW-unit (ADR §20 G-60), its EEW flow index `vstart·SEW/EEW`."*
  The second half was confirmed verbatim in the tree ("for widening, SEW
  elements `[e·(EEW/SEW), (e+1)·(EEW/SEW))` for narrowing; `vstart` stays
  SEW-unit …, its EEW flow index `vstart·SEW/EEW`").
- **Why it matters (functional correctness, logical coherence).** The two clauses
  are swapped. Take narrowing, EEW=8, SEW=32 (`vle8.v` into 32-bit elements):
  the "for narrowing" interval is `[e/4, (e+1)/4)` — fractional, containing no
  integer SEW element. The correct narrowing form is the *other* clause: SEW
  element `⌊e/4⌋` at intra-element byte `(e mod 4)·1`. Conversely for widening,
  EEW=32, SEW=8: the "for widening" clause gives SEW element `⌊4e⌋` at
  intra-element byte `(e mod 1/4)·4` — `e mod 0.25` is meaningless — while the
  correct widening form is the interval `[4e, 4e+4)`. An implementer following
  the labels gets *both* EEW≠SEW cases wrong: wrong destination byte offsets,
  i.e. wrong data, not just a stall. The `vstart` mapping has the same defect:
  `vstart·SEW/EEW` is fractional for widening whenever `vstart` is not a
  multiple of `EEW/SEW`, and no alignment rule on `vstart` is stated anywhere
  in the three files of this slice.
- **Fix owed.** Swap the two labels, and add the missing precondition — either
  state that `vstart` must be a multiple of `EEW/SEW` for widening (with the
  decode/illegal-instruction consequence if it is not), or define the flow
  index as `⌊vstart·SEW/EEW⌋` plus an explicit intra-flow byte offset. Add a
  worked numeric case for each direction to the §6 test table (currently no test
  asserts the composition paragraph).

### N-07 (HIGH) — VectorLSQ §3.1 #2 restates the admission conjunction in a form that contradicts its declared home (Parent §3.1 #2)
- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md` §3.1 #2. Parent home:
  `LSQv2_LSQParentCL_SubBlock_Spec.md` §3.1 #2.
- **Spec text (verified by grep).** VectorLSQ (paraphrased exactly): stores —
  `VSQ-free ∧ (NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem) ∧ (avail ≥
  nsLsElem ∨ NSQ-slot-free)`. Confirmed verbatim in the tree: "`NSQ-empty ∨
  avail − its_takes ≥ head.nsLsElem) ∧ (avail ≥ nsLsElem ∨ NSQ-slot-free)`".
  Parent (confirmed verbatim): "`own-head-empty ∨ avail − its_takes ≥
  own-head.nsLsElem) ∧ NSQ-slot-free` — the slot-free term is UNCONDITIONAL
  (2026-11-04 Q2 ruling): every dispatch creates an NSQ holder entry (§3.6),
  so dispatch requires a free NSQ slot in both branches; `avail ≥ nsLsElem`
  decides admitted (credits taken) versus parked, not whether a holder exists."
- **Why it matters (internal consistency, functional correctness).** The two
  forms decide differently. Under VectorLSQ's form, a store dispatch with
  credits available (`avail ≥ nsLsElem`) admits even when the NSQ is full,
  because the third conjunct is satisfied by its left disjunct — but the parent
  requires a free NSQ slot unconditionally, since every dispatch creates an NSQ
  holder entry. Following VectorLSQ admits a uop with nowhere to put its holder:
  NSQ holder overflow, a lost park entry, or a downstream assert. The head term
  also differs (`NSQ-empty` = whole NSQ empty, vs parent's `own-head-empty` =
  the admitting thread's own head) — different in a multi-threaded shared NSQ.
  Note TestbenchInjection §3 states the parent rule correctly ("NSQ-full
  backpressure (stalls dispatch in both branches — the slot-free term is
  unconditional, parent §3.1 #2)"), so VectorLSQ is the outlier 2-against-1.
- **Fix owed.** Delete the local restatement in VectorLSQ §3.1 #2 and cite Parent
  §3.1 #2 only (the file itself calls the parent "the conjunction's set-wide
  home"). Do not keep a "local form" of a formula whose home is elsewhere.

### N-08 (HIGH) — VectorLSQ §3.4, `UNIT_STRIDE_WHOLE` address row: missing chunk term; chunk>0 uops re-address chunk 0's bytes
- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md` §3.4 table,
  `UNIT_STRIDE_WHOLE` row, plus the "Chunk offset" paragraph above it.
- **Spec text (verified by grep).** Chunk paragraph: *"The memory-address rows
  therefore read the GLOBAL flow index `chunk_idx·(VLEN/EEW) + e`"*; UNIT_STRIDE
  row — `base + (chunk_idx·(VLEN/EEW) + e) × (EEW/8)`; WHOLE row — *"`base + 8 ×
  slice` for `slice ∈ [0, VLENB/8)`"* with no `chunk_idx` term, justified only
  by *"slices are within this uop's chunk by construction."* Also verified: the
  chunk-offset paragraph states "`e` in every row below is the element/flow
  index WITHIN this uop's own chunk."
- **Why it matters (functional correctness, self-containment).** The other rows
  establish that `base_vaddr` is the *instruction* base — otherwise adding
  `chunk_idx·(VLEN/EEW)` to it would double-count. On that reading, a
  whole-register load split into `chunk_idx > 0` uops (e.g. `vl1re64.v` with
  LMUL=2: `uopNum = max(1, LMUL×EEW/SEW, LMUL) = 2` per Block §2.1) has its
  second uop address exactly the first uop's bytes — duplicated loads, missing
  bytes, wrong data. The only escape is if `chunk_idx ≡ 0` for this mode, but no
  such rule is stated: Block §3.5(a) defines `chunk_idx` as "INDEXED-with-chunking
  / decode-supplied chunk ordinal where applicable (0 when the mode does not
  chunk)" and never says whether WHOLE chunks. `base_vaddr` itself (instruction
  base vs per-uop base) is never defined in any of the three files of this
  slice — and the two readings cannot both hold: if `base` is per-uop, the
  UNIT_STRIDE row double-counts the chunk term; if it is the instruction base,
  the WHOLE row is missing it.
- **Fix owed (one of).** (a) Add the chunk term, `base + chunk_idx·VLENB +
  8·slice`; or (b) rule that `UNIT_STRIDE_WHOLE` never chunks (`chunk_idx ≡ 0`,
  LMUL split for whole-register loads handled another way) *and* state how the
  second uop's base differs. Either way, define `base_vaddr` once (instruction
  base) — the INDEXED row's "index slice is the uop's own" justification shows
  the per-uop-slice convention is available, but it is stated only for INDEXED.

### N-09 (HIGH) — LoadUnit: the completed high side of a line-crossing load has no storage home while the head parks or replays
- **Location:** LoadUnit §3.6 #3/#8, §2 `hold.done`.
- **Spec text (verified by grep).** §3.6 #3: *"if the head parks, the high side
  continues and holds in this instance's single s3 stage register behind it —
  the wait case is the head parked at s3 while the high side arrives, and the
  high side waits there (deterministic stall; no second hold slot)"*. §2
  `hold.done` repeats it: the high side's data waits *"in the instance's single
  s3 stage register"*, while §3.5 states the parked head *"holds its pipeline
  instance's s3 stage register for the park's lifetime"*. §3.6 #8 adds the replay
  case: the completed high side's data *"waits in this instance's single s3
  stage register (its own latch…), NEVER in `hold.frag0`"*, with
  `hold.done.high_done` set, *"the bit survives the high side's LRQ entry
  freeing"*. §2 `hold.frag0`: *"the HEAD's data only (Q-07…): the high side's
  arrived data never waits here"*.
- **Why it matters (functional correctness / unimplementable as written).** The
  instance has exactly one s3 latch (`state_pipe[inst] = {s0_l, s1_l, s2_l,
  s3_l, hold}`, §2). The parked head occupies it, and the arriving high side is
  also assigned to it, with *"no second hold slot"* stated explicitly. Both
  cannot hold. The two candidate homes are both denied by the text: `hold.frag0`
  holds *"only the head's data"* (Q-07), and the s3 register is already
  occupied. A literal implementation either drops the high-side bytes (silent
  wrong load data — the pair's single completion would merge the head's data
  with stale/absent high bytes) or must invent storage the spec forbids. The
  same hole bites the replay case in #8: while the head replays (s0→s3, several
  cycles), the completed high side's data must live somewhere, and the only
  named place is the s3 latch the replayed head will itself need.
- **Fix owed.** Pick one home and state it — either (a) a second hold slot for
  the completed high side's data (name it, size it at one `VLENB` beat +
  byte-key set, define its clear at the pair's single completion), or (b) the
  high side waits in s2 (never enters s3 while the head parks), with the
  park-loop interaction stated: the head's park re-executes s2 each cycle
  (§3.5), so a high side stalled in s2 blocks the head's own park-exit re-query,
  and the exit condition must be re-derived (D-Cache response consumption at s3,
  not a fresh forward hit). Do not leave "single s3 register" and "no second
  hold slot" standing together.

### N-10 (HIGH) — StoreUnit: the per-uop fault latch is cleared on *every* STA s0 arrival, so a vector store's fault element is wiped by the next cflow
- **Location:** StoreUnit §3.1 vs §2 `fault_latch`.
- **Spec text (verified by grep).** §3.1, headed "**First-arrival clear (Q-18(b),
  2026-11-14 — pipeline-style):** *"on each arrival at STA s0, this block
  clears `sc_rec[(tid, vsq_id)]` and `fault_latch[(tid, vsq_id)]` for the
  arriving uop's (tid, vsq_id) before any cflow reads them."* But §2's
  `fault_latch` row says: *"Set once, at the first in-order fault of the uop's
  cflows"* (latching `{elem}` at "the faulting cflow's s1", §3.2 #4). And
  §1.0/§3.1a: vector cflows arrive at STA s0 one per cycle (streaming s0a,
  *"one cflow per cycle"*), while the fault latches at the faulting cflow's s1
  (§3.2 #4) — i.e. in the same cycle the *next* cflow arrives at s0.
- **Why it matters (functional correctness / liveness).** The heading says
  first-arrival; the operative sentence says *each* arrival. For a vector store
  whose fault is on any non-last cflow, the next cflow's s0 arrival clears the
  latch before the trap's `vstart` is ever read (§2: the latch's *"only remaining
  role is the trap's `vstart`*", read by the VSQ head walk). The §4 intra-pass
  order does not list the s0 clear at all, so even same-cycle ordering is
  undefined. A cleared latch leaves the trap `vstart` undefined/wrong: resume
  re-executes from the wrong element and deterministically re-faults the same
  element — a re-trap loop. (`sc_rec` is safe in practice only because SC is
  scalar, one arrival per uop; the fault latch is not.) The "every first arrival
  clears — a `vsq_id` is always recycled, so no recycle-detection is needed"
  justification assumes one arrival per uop, which is false for streaming vector
  stores.
- **Fix owed.** Rule the clear as once-per-uop (first cflow only), carried
  explicitly — e.g. the s0a→STA handoff marks the uop's first cflow (the
  `is_last` mark at §1.0 already exists; add an `is_first` or gate the clear on
  "no cflow of this uop has arrived yet"), place the clear in the §4 intra-pass
  order relative to s1 effects, and add the §6 test: fault on cflow 0 of a
  3-cflow vector store, assert `fault_latch.elem` survives cflows 1–2 and the
  trap `vstart` is the faulting element.

## 2. MEDIUM findings

### N-11 (MEDIUM) — `link_head` is defined both as the first-allocated and the last-allocated cflow
- **Location:** VSQ §2 (`entries[i].link_head` row); PSQ §2 (link-head paragraph),
  §3.1 (`write_addr`), §3.5 (drain), §6 (`test_drain.py`); Block §2.
- **Spec text (verified by grep).** VSQ §2: "The head of this VSQ entry's cflow
  link list — the first `ps_idx` entry allocated for this uop", in the same row
  as "set by the PSQ's `write_addr`, on EVERY such call … Q-11 prepend — each
  new entry becomes the head". PSQ §3.1: "the new entry becomes the HEAD (Q-11
  prepend … each new entry becomes the head, so the high line is the head)".
  PSQ §3.5 (cross-line scalar): "the low-line cflow is the link head, the
  high-line cflow follows". Block §2: "the low side's cflow is the link head,
  the high side's follows". PSQ §6 `test_drain.py`: "drained in VSQ link-list
  order (high line first — reverse arrival order under the Q-11 prepend
  amendment …)".
- **Why it matters.** The drain cursor starts at `link_head`, head-advance on
  pop (Q-11(a)), F19 `link_next` validation, and replay-free head-clear all
  depend on which node is head. An implementer following VSQ §2 / PSQ §3.5 /
  Block builds low-first; one following PSQ §3.1 / the test builds high-first.
  Memory correctness is saved by the "within-uop order is free (disjoint byte
  ranges)" rule, so this is not a wrong-data bug — but the list traversal,
  head-advance logic, and tests cannot all be satisfied at once.
- **Fix owed.** Rule one head identity (recommend prepend = last-allocated,
  since Q-11's no-tail-walk benefit depends on it) and strike "first allocated"
  (VSQ §2) and "low line is the head" (PSQ §3.5, Block §2).

### N-12 (MEDIUM) — VLQ has no `marked` bit: logical death is encoded by clearing `allocated`, unlike the VSQ — and the invariant that makes it work is unstated
- **Location:** VLQ §2 (`entries[i].allocated` row), §3.3 (three-class walk), §3.4
  step 1; VSQ §2 (`entries[i].marked` row) for contrast.
- **Spec text.** VLQ §2: "`cancel_after` clear makes the entry logically dead
  immediately (§20 G-42) but does NOT make it recyclable: `lq_idx` is not
  re-allocatable, and `free_count` does not return the slot, until the entry's
  physical free lands at the dequeue scan under §20 G-48's hold". VSQ §2:
  "`cancel_after` MARKS, it does not clear" — the VSQ keeps `allocated` set and
  carries a separate `marked` bit. VLQ §2's Meaning for `allocated` is "Entry
  occupied **and not yet marked dead**", so `allocated == False` means two things
  (free vs marked-dead).
- **Why it matters.** In the VLQ the dequeue scan's class-2 identification
  ("`allocated` cleared at the §3.4 step 1 mark but the entry still sitting in
  the window") works only if every position in `[state_deq_ptr, state_enq_ptr)`
  is either allocated-live or a marked hole — an invariant never stated. A
  reader/implementer that treats `allocated == False` as recyclable (the field's
  plain meaning, and the VLQ's own mutation discipline "readers must check
  `allocated` first") would recycle a marked slot early and re-allocate its
  `lq_idx` while D-cache echoes for the killed uop are still in flight — exactly
  the aliasing the §20 G-48 hold exists to prevent. The only thing stopping that
  is the `free_count` gate, not the bit.
- **Fix owed.** Add a `marked` bit to the VLQ (parity with the VSQ), or state
  the window-membership invariant normatively and forbid `allocated`-based
  recycling.

### N-13 (MEDIUM) — VLQ marking-pass free timing contradicts itself, and the VLQ and VSQ give opposite answers
- **Location:** VLQ §3.4 step 1 (zero-entry case), §4.1 step 2, §6
  (`test_mark_drain.py`); VSQ §3.2 #1a (c), §4.1 step 2a.
- **Spec text.** VLQ §6: "the cancel-MARKED entry's dequeue (its physical free)
  lands only after its §20 G-48 hold clears … never in the marking pass (§20
  G-42: never at the mark)". VLQ §3.4 step 1 (zero-entry case, Q-10(a)): a uop
  with no LRQ entry "has its hold satisfied by the vacuous `lq_free_edge` the
  squash path delivers in the marking pass … so its physical free proceeds on
  the ordinary scan path". VLQ §4.1 step 2 runs the dequeue scan in the same pass
  as the mark (step 1) and "passes" hold-cleared holes. VSQ §4.1 step 2a: "a
  cancel-MARKED entry is never also physically freed in its marking pass"; VSQ
  §3.2 #1a (c): "if no response is in flight, the free fires the cycle after
  the mark".
- **Why it matters.** On the VLQ's own text, a vacuous-hold entry can free in
  the same pass's scan, which the VLQ test row forbids; and the two queues answer
  the identical question ("can a no-echo marked entry free in its marking pass?")
  in opposite ways. Observable effect is one cycle of `deq_ptr`/`ld_wb_ptr`
  timing and a test that cannot pass under the §3.4/§4.1 reading.
- **Fix owed.** Rule one timing for both queues (recommend the VSQ's: never in
  the marking pass; free fires the cycle after the mark when no echo is in
  flight) and align VLQ §3.4/§4.1 and the test row to it.

### N-14 (MEDIUM) — VLQ §3.5 retire-assert: the cancel-hole justification is backwards, and the case has no exemption clause (unlike fault/AMO)
- **Location:** VLQ §3.5 item 2.
- **Spec text.** "§20 G-48 adjudication (close-out): a cancel-MARKED hole holds
  `state_deq_ptr` — and in-order retire cannot pass it either (in-order retire
  is the ROB's property …), so the assert holds trivially". The assert is "every
  position in `(old watermark, retire_pos]` must be dequeued by the end of this
  cycle — equivalently `retire_pos < deq_ptr_after_this_pass`". Immediately
  after, the spec adds explicit exemptions for the fault path ("the raise above
  does **not** fire when a position … is a fault-completed entry whose dequeue
  advance is held") and for `amo_hold` (Q-05) — but no exemption or stated
  invariant for a cancel-marked hole.
- **Why it matters.** As written the reasoning is backwards: if `retire_pos`
  covered a marked hole, the assert would fail, not "hold trivially". The
  assert's soundness for this case rests on an unstated cross-structure
  invariant — that `retire_pos` can never cover a cancel-marked position
  (squashed instructions never retire; the boundary instruction never retires
  when `include_inst` selects its own entries) — which is never stated in this
  file, while the parallel cases got explicit exemptions.
- **Fix owed.** State the invariant with its home (ROB/Commit: which boundary
  cases retire and which trap/re-execute) or add a cancel-hole exemption clause
  matching the fault/AMO ones.

### N-15 (MEDIUM) — `set_executed` ≤ 5/cycle bound rests on an unproven AMO/SC non-coincidence claim
- **Location:** VSQ §1.1 (`set_executed` row, Q-38(A)).
- **Spec text.** "The worst case is 2 scalar STA Hits (two scalar STA lanes) + 1
  vector delivery completion (`VStoreDataPorts=1`) + 1 AMO RMW completion
  (`amo_old_value` 1 call) + 1 SC resolution (`sc_eval` 1 call) + 1
  zero-participation coalesce fire … — the five fire paths coincide in one pass
  …, and the AMO and the SC never coincide (C_ST drain gate + ROB-head
  ordering), so five caps the total." The same row states the consequence of a
  dropped fire: "before it, a dropped fire left the entry un-executed forever
  and the retire walk (§3.2 #1b) wedged at it."
- **Why it matters.** Six fire paths are enumerated; the bound of 5 depends
  entirely on the parenthetical "the AMO and the SC never coincide", which is
  asserted without a proof or a home citation for the exclusion. If they can
  coincide, the sixth fire is dropped, the entry is never marked `executed`,
  and the retire walk wedges forever at it — the exact failure the widening was
  meant to close.
- **Fix owed.** Prove the exclusion from a stated rule (cite the C_ST/ROB-head
  home and the argument) or widen the bound to 6 / add a dropped-fire hard
  assert so a coincidence is loud instead of a silent wedge.

### N-16 (MEDIUM) — Retire walk assumes one instruction per `commit_stores` call, never reconciled with ROB retire width; `commitWidth` scaling has no rule
- **Location:** VSQ §1.1 (`retire_walk` row: "1 call"), §3.2 #1b; VLQ §1.1
  (`pop_by_retire_pos` row); Block §2.1 width-table note; Parent §1.2b W12;
  VSQ §1.2 (`set_can_wb` row).
- **Spec text.** VSQ §3.2 #1b: "The walk is bounded by the head instruction's
  uop count: ≤ `uopNum_max` entries per call (Block §2.1 … `uopNum_max` = 8); …
  one `commit_stores` serves ONE ROB-head instruction, and all uops of one
  instruction share one ROB entry under D-1=B, so no call can legitimately retire
  more". W12: "`commit_stores` → VSQ retire walk … → PSQ `set_can_wb(tid,
  vec[vsq_id])` — ONE VEC CALL per cycle, vec of `vsq_id`s, ≥ store retire number
  per cycle". VSQ §1.2: "`set_can_wb` … ONE VEC CALL per cycle, vec of `vsq_id`s,
  ≥ store retire number per cycle (the commit store-retire number,
  configurable)". Block §2.1: "`commitWidth` is configurable (ADR §20 G-57). …
  the current CL model's 1 is one instantiation, not the architecture's bound."
- **Why it matters.** The vec *width* scales ("≥ store retire number"), but the
  *call count* is fixed at one per cycle while the number of `commit_stores`
  calls needed scales with the number of retiring store-head instructions (≤
  `commitWidth`). At `commitWidth`=2 with two store heads retiring in one cycle,
  either two `commit_stores` calls fire (→ two `set_can_wb` vec calls, breaking
  "ONE VEC CALL per cycle") or one call serves both heads (breaking "one
  `commit_stores` serves ONE ROB-head instruction" unless the call's key is
  redefined to the youngest head). No text states which. The pair (1 call/cycle
  × 1 instruction/call) silently caps store retire at one instruction per cycle,
  but no statement gives the ROB's retire width or says `retire_pos` cannot span
  multiple instructions in one call. If the ROB retires > 1 instruction/cycle,
  either the 1-call bound or the ≤ 8-entry bound breaks; if the walk instead
  lags ROB retire, `state_retire_ptr` falls behind, `canWB` marks lag, drain
  lags, and the VSQ fills with retired-but-unwalked entries. The VLQ's
  `pop_by_retire_pos` has the same unreconciled shape (a watermark jump of
  unbounded size in one call).
- **Fix owed.** State the scaling rule: either `set_can_wb` vec calls ≤
  `commitWidth`/cycle (one per retiring store head), or one coalesced vec call
  per cycle carrying all retiring heads' `vsq_id`s with the coalescing rule
  stated (and the VSQ walk's per-head keying revised accordingly); same for
  `commit_loads`/`pop_by_retire_pos`. Alternatively, bound the LSQ commit path
  at 1 and reconcile with Block §2.1.

### N-17 (MEDIUM) — `eorn` over-reserve counter: the counted quantity is undefined, the threshold equivalence is underived, and the proof is owed
- **Location:** PSQ §2 (reservation pointers / `eorn`), §3.0 (over-reserve counter
  paragraph); Block §8 PT01.
- **Spec text.** "Definitions (proof owed — no proof is claimed here):
  `outstanding reservations` is the counted admission quantity of this
  paragraph; the identity `IORN = ORBSize` is stated as such; the debit is
  global and cross-thread … and the accept-pop's `+1` to `free_credits` and `+1`
  to the cap are the same event read in two books. The proof of these readings
  is owed (PT01 — it rides the conservation/liveness proof)." "Retreat debits
  the counter by the outstanding claims of every uop it cancels … saturating at
  zero". "The debit fires per empty-search event (derivation — no once-per-uop
  guard is invented; saturation and accept-pop recovery bound repeated debits)."
- **Why it matters.** The admission gate reads "outstanding reservations under
  `PSQSize + eorn` (equivalently, `free_credits > IORN − eorn`)", but
  `outstanding reservations` has no definition in the file — no rule says which
  records sum to it — and the equivalence is asserted right after the text
  admits "The proposed identity stating the credit counter as physical entries
  plus the counter does not hold under the cap form". The debit saturates at
  zero, which is lossy accounting (excess debit is forgotten, so the cap no
  longer tracks the true outstanding count), and empty-search debits have no
  once-per-uop guard, so a repeatedly Nacked/empty-searching uop can pin `eorn`
  at 0 and throttle admission until accept-pops recover it.
- **Fix owed.** Define `outstanding reservations` exactly (which per-uop records
  sum to it), derive the threshold equivalence, and bound repeated debits
  (once-per-uop guard or a debit that cannot exceed the uop's outstanding claim).

### N-18 (MEDIUM) — Full-ring combinational work is demanded several times per cycle; "bounded" is stated as if it settled realizability
- **Location:** VLQ §3.3, §5 (PT14); VSQ §3.2 #1a (landing (c)), §3.3 step 1;
  PSQ §3.1 (replay search), §3.3 (forwarding), §3.8 (frontier walk); Block §0
  ("VSQ-id frontiers" row), §9 ("Prefix walk" row); Parent §1.2a, §3.4.
- **Spec text.** VLQ §3.3: "the scan examines at most the valid window
  `state_enq_ptr − state_deq_ptr ≤ VLQSize` entries in one pass … bounded at
  `VLQSize` entries/cycle". VLQ §5: "(PT14 — the timing budget for this 120-wide
  single-pass scan is OWED; the bound above is stated, the cost derivation is
  not claimed here.)" VSQ §3.2 #1a landing (c): marked frees "at most the closed
  cancel window of ≤ `VSQSize` marks" per cycle — up to 128 frees evaluated in
  one pass, on top of trigger (a) ≤ `MaxThreads` and trigger (b) ≤ `uopNum_max`.
  PSQ §3.8: "one fact-vector evaluation per entry per cycle plus seven prefix
  reductions over the mask" (six frontiers + commit fold, ≤ `VSQSize` entries
  each); §3.1: victim-eligibility bits "computed once per entry per cycle into a
  precomputed victim bitmask"; §3.3: `forward_query` matches up to `LoadPorts`
  queries against all 64 PSQ entries on `{line PA, 64-bit bitmap}` plus age per
  query. Block §0: "each frontier is a combinational prefix fold over the PSQ
  entry set (PSQ §3.8), recomputed in one cycle, so it advances by at most
  PSQSize entries per cycle… the timing/area budget of the combinational fold
  is a separate owed derivation." PT14 as registered covers only "the PSQ
  single-cycle replay-search selection" and "the VLQ 120-wide single-pass
  dequeue scan" — the six frontier folds are not in PT14 or anywhere else in the
  §8 register. Block §9's prefix-walk bound (≤ PSQSize/cycle) also contradicts
  VLQ §3.3's dequeue-scan bound (≤ VLQSize/cycle): at parity PSQSize=64 vs
  VLQSize=120, the VLQ scan exceeds §9's stated cap by ~2×, and §9 explicitly
  names VLQ §3.3 as a consumer of its row.
- **Why it matters.** Each of these is a full-ring (120/128-entry) or full-array
  (64-entry CAM) combinational evaluation per cycle, and several run in the same
  cycle — six 256-wide folds plus the admission chain plus the replay search at
  VLEN=512, plus the commit gate reading the `psq_cmt_ptr` fold combinationally
  into ROB commit-valid. Only the VLQ admits the budget is owed; the VSQ and
  PSQ present their bounds as closing the question. A real implementation must
  either pipeline these walks (the specs already name the pointer as resume
  state — but never state a per-cycle slice width) or pay a very wide, slow
  combinational path in the retire/drain/forwarding critical loops.
- **Fix owed.** Add the six frontier folds (and the admission chain, and the
  fold→ROB-commit path) to PT14 with a per-tier budget, or change the spec to a
  staged/registered frontier with a stated staleness bound; scope §9's bound to
  PSQ-entry-set frontier folds and list per-consumer bounds (VSQ retire walk ≤
  `uopNum_max`, VLQ dequeue scan ≤ `VLQSize`, PSQ §3.8 ≤ `PSQSize`); state the
  pipelining discipline (prefix advance over N entries/cycle with the pointer as
  resume state) for the VSQ dealloc landing (c), the PSQ frontier folds, the
  replay-search bitmask, and the forward CAM.

### N-19 (MEDIUM) — Park-Nack and failed `write_addr` have no defined failure-signalling channel
- **Location:** PSQ §1.1 (`write_addr`, `write_data` rows), §3.1 (PSQ-full
  trigger), §3.2 (early-form Nack).
- **Spec text.** §3.2: "when the PSQ free list is empty at the park's arrival,
  the early-form `write_data` call returns nack, pops nothing, and changes no
  state". §3.1: a `write_addr` call at PSQ-full "allocates nothing and returns
  no entry id". But §1.1 defines no return at all for `write_data` (its
  signature is a void per-cflow call), and `write_addr`'s defined return is just
  "the allocated entry id (`ps_idx`)" with no valid bit. Contrast
  `alloc_tlb_txn`, whose row explicitly returns "the allocated `tlb_txn` slot
  id …, or **no id**" on a full table.
- **Why it matters.** The StoreUnit must observe the park-Nack to trigger the
  replay search (§3.2: "the Nack triggers the PSQ-owned replay search … the
  caller retries the park after the search"), but no wire, bit, or cycle is
  named for it. Likewise a `write_addr` caller cannot distinguish "no entry id"
  from a valid `ps_idx` without a stated valid bit.
- **Fix owed.** Name the signals (e.g. a `valid` bit on the `ps_idx` return; a
  `nack` bit on `write_data`'s response) and the cycle each is observed.

### N-20 (MEDIUM) — Unbounded cross-thread starvation at MaxThreads > 1; inter-thread pass order unspecified
- **Location:** Block §0 (credits: "one global counter for both threads"); Block
  §3.1 / Parent §3.1 #2 (admission "first-come between threads"); Parent §3.6
  rule 6.
- **Spec text.** Parent §3.6 rule 6: "the cross-thread conclusion is STRUCK…
  Q-23(a) says other thread's arrivals can delay head's promotion past
  drain-rate bound; the case is latent at MaxThreads = 1." Promotion "arbitrated
  across owners by work-conserving round-robin"; admission serialises "both
  threads' bundles… in the parent's pass order, first-come between threads."
- **Why it matters.** Credits are a single global first-come pool with no
  per-thread reserve, so a thread with sustained arrivals can consume all
  `free_credits` indefinitely and the other thread's parked NSQ head never gets
  credits — unbounded starvation of that thread's stores (its ROB head stalls
  behind them). The spec explicitly declines to claim the bound, and parity is
  MaxThreads = 1, so this is latent at parity — but the spec still presents
  multi-thread form (`NSQSize = MaxThreads × VSQSize`, per-tid pointers,
  per-tid frontiers) without any fairness bound. Two further gaps: the
  inter-thread "pass order" for admission is never defined (round-robin? fixed
  priority? arrival order?), so two implementations admit different threads'
  stores under contention; and the promotion arbiter's skip rule is unstated —
  if the selected head's `nsLsElem` exceeds the running balance while another
  owner's head fits, it is unclear whether the arbiter skips (work-conserving)
  or holds (strict round-robin).
- **Fix owed.** Before any multi-thread claim, either add a per-thread minimum
  reserve (see P-01) or a bounded-fairness rule for admission, define the
  inter-thread pass order, and state the arbiter skip rule. Until then, the
  multi-thread form should be labelled unsupported, not merely "re-check the
  bounds".

### N-21 (MEDIUM) — Commit gate's normative statement is PARKED in a neighbor file; its exact predicate has no home in the set
- **Location:** Parent §3.4 (status publication table, commit-gate paragraph);
  Block §0, `psq_cmt_ptr` row.
- **Spec text.** "ROB commit is gated past the commit pointer psq_cmt_ptr: the
  gate is literal and all-commit — ROB-head advance is blocked at that pointer
  regardless of the head instruction's type, per thread." "Commit-gate neighbor
  statement PARKED." The liveness argument for the gate ("older resident entries
  drain while the gate holds") sits in the same paragraph as the PARKED note.
- **Why it matters.** A liveness-critical gate — it freezes ROB commit for the
  whole thread — is asserted in these files but its normative definition (which
  ROB signal it drives, whether the fold is read combinationally or registered,
  boundary behaviour when `psq_cmt_ptr` moves mid-cycle) lives in a neighbor
  file whose statement is PARKED. Two implementers can build different gates:
  one freezing the ROB head pointer, another suppressing commit-valid, with
  different timing (the fold→ROB path is combinational, see N-18) and different
  behaviour at the boundary cycle. The N-02 waiting argument also depends on
  this gate letting older entries drain while holding, which is only provable
  from the neighbor's statement.
- **Fix owed.** Either un-park and write the Commit-side statement (exact
  predicate, signal, timing) or move a normative one-paragraph definition of
  the gate into the Parent spec and mark the neighbor as informative only.

### N-22 (MEDIUM) — DTLBPorts = 7 census is asserted, not derived: vector-load translate sharing and LRQ re-issue edge unstated
- **Location:** Block §2.3, `DTLBPorts` row; Parent §1.3 (requester census) and
  W4a.
- **Spec text.** Block §2.3: "Load-side accept bound (U-PF09): load-side
  translate_req/cycle ≤ LoadPorts including vector s0b (s0b is a phase of a load
  pass on a LoadPorts instance, not an additional requester; the census's
  LoadPorts term already covers it)." Parent §1.3: "requester census is LoadPorts
  3 + storeAddrPorts 2 + VStoreAddrPorts 1 + this 1" (the +1 being the PSQ's
  entry-driven re-translation, W4a).
- **Why it matters.** The census's load-side term rests on a single parenthetical
  asserting that the Vector-LDU cflow translate path consumes one of the 3 scalar
  load ports — but neither file states the arbitration when 3 scalar loads and a
  vector cflow present `translate_req` in the same cycle: who waits, and does the
  wait feed back to `FlowIssueRate`, to IQ issue, or is a request dropped?
  Likewise neither file states which edge carries the LRQ's stale-entry
  re-translation `translate_req`, so a reader cannot verify it is inside the
  `LoadPorts = 3` term rather than an 8th concurrent requester. If the
  Vector-LDU is a 4th concurrent requester, the census is 8, not 7, and either a
  request is dropped or the DTLB is over-subscribed.
- **Fix owed.** State the translate arbitration (which stage arbitrates, the
  priority, and the backpressure path for the loser) and name the edge carrying
  LRQ re-issue translates, in Block §2.3 or the LoadUnit home, with the census
  re-derived from the arbitration rule rather than asserted.

### N-23 (MEDIUM) — Pending-table reverse lookup is a 120-entry CAM on the replay path, flagged for overrule in-spec
- **Location:** Parent §3.7, point 8(i) (pending table, replay_free path).
- **Spec text.** "reverse lookup — find the live record whose `amo_sq_phys_idx`
  equals `vsq_id` (associative match over `state_pending_lq[tid]` — the record
  is load-index keyed, the lookup is by the store id it names; derivation,
  flagged for overrule)."
- **Why it matters.** The replay_free path needs an associative match over up to
  VLQSize = 120 records (9-bit key each) — a CAM on a path that fires on every
  PSQ-full victim replay, with no stated rate bound in these two files.
  Correctness of the lookup also depends on an unstated uniqueness invariant: at
  most one live record may name a given `vsq_id` (true only because VSQ ids are
  unique among live VSQ entries, which is not stated at the use site). The spec
  itself flags the derivation for overrule, i.e. the author doubts it.
- **Fix owed.** Replace with an indexed reverse map (keyed by `vsq_id`, see P-04)
  or rule the CAM with a rate bound and state the uniqueness invariant at the
  use site.

### N-24 (MEDIUM) — RAR `last_release` is a sticky register with no expiry and no `None` arm: stale born-released fold
- **Location:** RAR §2 `last_release` row; §3.1 #3 (fold); §4 intra-pass order
  steps (3)/(5); §6 `test_born_released_fold.py`.
- **Spec text.** §2: "`last_release` | None | `release` port (each call
  overwrites) | The previous cycle's release (fold input, §3.1)". §3.1 #3:
  "`released₀ = release_match(gen_partial_paddr_rar(pending_release),
  gen_partial_paddr_rar(req.paddr)) ∨ release_match(gen_partial_paddr_rar(state_last_release),
  gen_partial_paddr_rar(req.paddr))`". Step (5) commits `last_release` but no
  value is stated for a cycle with no release.
- **Failure mode.** The fold's contract is releases at N−1/N only (§4 visibility
  matrix: "if C ∈ {N−1, N} E's coverage is the fold"). Under the stated
  overwrite-only update, a release at N−2 stays in `last_release` through N−1
  and N (and indefinitely, until the next release), so every later allocation to
  that hash bucket is born released — spurious `flushAfter` storms on one 16-bit
  hash bucket, unbounded in time rather than bounded to 2 cycles. Separately, at
  reset `last_release=None`, and `gen_partial_paddr_rar(None)` is unformable —
  the fold has no defined `None` arm. The spec's own test contradicts the sticky
  reading: "no same-line release at alloc/alloc−1 → not born released" would
  FAIL if a same-line release at alloc−2 were still sitting in `last_release`.
- **Fix owed.** State `last_release` as a 1-cycle hold (written with this cycle's
  release, else `None`), and define the fold's `None` arm as no-match.

### N-25 (MEDIUM) — RAR "admitted whole or Nacked whole" (§3.5) vs per-request Nack (§3.1 #4): no whole-call gate exists
- **Spec text.** §3.5: "a cycle carrying a maximal multi-cflow allocation …
  **must be admitted whole or Nacked whole**; with fewer than `LoadPorts` slots
  free, a first cflow would allocate and the rest Nack, spinning." §3.1 #4: "if
  `need_enqueue ∧ ¬free_list.can_allocate(offset)` → **the request Nacks**
  (`alloc_id = None`)" — per request, with an intra-call offset. §1.3
  (C-C10(iv)): "the Nack owner is §3.1 #4's `¬free_list.can_allocate` alone —
  the LoadUnit **never reads `rar_full`** for the Nack decision … `rar_full` is
  a margin/wake input only."
- **Why it matters.** `rar_full` is a status/wake signal, not an admission gate,
  so the "spinning" partial allocation §3.5 says the margin prevents *does*
  happen: with 2 free slots a 3-cflow call allocates 2 and Nacks 1. Correctness
  survives (the Nacked cflow replays with `C_RAR` and wakes on `¬rar_full ∨
  become-oldest`), but the spec's load-bearing rationale for the `2 × LoadPorts`
  margin is false as a mechanism, and an implementer cannot tell whether to
  build a whole-call gate (extra logic, different Nack behaviour) or the
  per-request Nack. Divergent implementations of the same call.
- **Fix owed.** Either delete "admitted whole or Nacked whole" and restate the
  margin as a wake-threshold/hysteresis rule, or add an actual whole-call
  admission gate (LoadUnit checks `rar_full`/free-count before presenting) and
  reconcile it with C-C10(iv).

### N-26 (MEDIUM) — LQSupport match-method signatures disagree with every consumer call site; kinds 2 and 3 are the same operation
- **Location:** LQSupport §1.2/§1.3; RAW §3.3 P1; RAR §3.2, §3.4, §3.1 #3.
- **Spec text.** §1.2 table: "`violation_match` … `(query_key,
  whole_line=False) → one-hot mask`", "`release_violation_match` …
  `(query_key) → one-hot mask`", "`release_match` … `(line_key) → one-hot
  mask`", and §1.3 "`overlap_match` … `(query_mask) → one-hot mask`".
  Consumers use all four as **two-argument per-entry predicates**: RAW §3.3 P1
  "`violation_match(S.key, cam[i]) ∧ overlap_match(S.byte_present,
  mask_cam[i])`"; RAR §3.4 "`release_violation_match(cam[i], hash(Q.paddr))`";
  RAR §3.2 "`release_match(gen_partial_paddr_rar(pa), cam[i])`"; RAR §3.1 #3
  "`release_match(a, b)`" as a boolean. The 1-argument mask form matches **none**
  of the call sites. RAR and RAW also disagree on operand order (entry-first vs
  query-first). Also §3.3 kind 2 ("exact equality `entry_key == query_key`") and
  kind 3 ("exact equality against the hashed release line address") are the same
  16-bit equality; two kinds for one operation invites a spurious semantic
  distinction. And `whole_line` survives in the §1.2 signature although RAW §3.3
  records Q-06: "`whole_line` is no longer latched — `violation_match` no longer
  consumes it" — a dead parameter in the defining table.
- **Why it matters.** The normative interface table and the consumers cannot both
  be implemented literally; an implementer must guess whether the method is a
  vectorised mask or a per-entry predicate (and, for `violation_match`, what the
  second argument is — a key, not `whole_line`). Semantically the per-entry
  predicate matches the mask's element in each case, so this is a spec-text
  defect, not a logic error — but an implementer coding from §1.2 builds unary
  functions the consumers cannot call.
- **Fix owed.** Restate §1.2/§1.3 methods as per-entry predicates (with the mask
  form defined as their vectorised application, one operand order used by both
  RAR and RAW), delete `whole_line=False` from the `violation_match` row, and
  either merge kinds 2/3 or state explicitly that they are one operation at two
  call sites.

### N-27 (MEDIUM) — RAR same-cycle query/registration window: the stated closure (park re-query) does not cover the non-parked case
- **Spec text.** §4 visibility matrix: "a load registered at N is invisible to a
  query scanned at N — the intended scenario **CAN hit this** when two instances
  reach s2 in one cycle, and the window is closed by the park re-query (U-F12,
  §3.4)". §3.4 park re-query: "A **parked** (row-5) load re-presents its query
  every park-loop cycle … a younger registration or release landing mid-park is
  seen by the next park cycle's re-query."
- **Why it matters.** Park re-query runs only for parked loads. A non-parked
  older load queries exactly once at s2; if a younger load registers in that same
  cycle, the query misses it and the older load completes. The spec offers no
  other closure in these four files. The window is *plausibly* benign — both
  loads' D-cache reads are in the same cycle so they observe identical line
  state, and a refill (the only way the older load reads newer data) implies a
  miss, which parks the older load and re-queries — but that argument appears
  nowhere in the four files, while the spec itself asserts the scenario "CAN
  hit". If that argument fails (e.g. a younger load's data read can precede its
  s2 registration via an early-complete/forwarding path), this is a silent
  stale-data miss (HIGH).
- **Fix owed.** Rule one way or the other in §4: either state the same-cycle-read
  atomicity + refill⇒miss⇒park argument as the closure, or add a same-cycle
  bypass for RAR analogous to RAW's §20 G-36 bypass.

### N-28 (MEDIUM) — RAW pre-registration window (writeback at N−1 → no detection) is asserted without its covering argument; §5's stated residual is circular
- **Spec text.** §6 `test_detection_pipeline.py`: "writeback at N−1 against a
  registration at N → **no** detection (the bypass is same-pass only — the
  pre-registration window is §5's residual, not this bypass)." §5: "the residual
  in-flight cases beyond the same-pass payload are covered by the cflow's own s2
  registration on its **re-execution after the nuke flushes it** (the nuke kills
  the younger in-flight cflow anyway … it never completes with stale data …)."
- **Why it matters.** The §5 residual invokes a nuke — but the N−1 case produces
  no nuke by definition, so §5 cannot cover it. The assertion is in fact correct
  only via machinery outside this file: the store's address was PSQ-resident
  since N−1, so the load's s2 forward query sees it (forward hit if data valid;
  `C_FF` replay if data invalid — either way no stale completion). Neither the
  forward query nor `C_FF` is cited for this case anywhere in the file. A reader
  implementing from §5 alone concludes the window is unprotected.
- **Fix owed.** In §5/§6, state the actual cover (s2 forwarding + `C_FF` replay)
  for the N−1 window and delete the circular "re-execution after the nuke"
  sentence as applied to this case.

### N-29 (MEDIUM) — RAW `deferred[tid]` candidate is never invalidated by a squash: a stale deferred nuke can fire after its load was squashed
- **Spec text.** §3.3 #5: the register "is freed when the deferred candidate
  fires (at N+4 …) or when superseded." §3.2 #2 (squash) marks *entries*; nothing
  in §3.2, §3.3 #5, or §4 says a squash invalidates a pending `deferred[tid]`
  payload. §6 `test_deferred_candidate.py` covers back-to-back losers,
  same-thread merge, and cross-thread registers — no squash-before-fire case.
- **Why it matters.** Winner fires at N+3; the cross-thread loser waits in
  `deferred[tid]` to N+4. In between, another redirect (older violation, branch
  mispredict) can squash the deferred load's instruction. The deferred nuke then
  fires at N+4 squashing from a dead `rob_idx` — which, after a stream-changing
  redirect, may have been reallocated to an unrelated instruction. Squash+refetch
  is always architecturally safe, so this is a spurious squash (wasted
  re-execution, possible squash of already-refetched instructions), not wrong
  data — but the spec presents `deferred[tid]` as holding "that thread's OLDEST
  deferred violating load" with no liveness condition, and the parent is handed a
  possibly-stale boundary with no validity check specified.
- **Fix owed.** State that a squash of the deferred load's instruction clears
  `deferred[tid].valid` (or that the deferred fire re-checks the entry is still
  live), and add the squash-before-fire case to `test_deferred_candidate.py`.

### N-30 (MEDIUM) — RAW same-thread merge losers are dropped without MDP training: a systematic training hole
- **Spec text.** §3.3 #5: "the loser is **dropped, not held** — coverage follows
  from oldest-wins … its nuke squashes from the winner's instruction inclusive,
  so every younger load — including the loser's — dies in that same squash."
  §3.4: "calls StoreSet `violation(store_vsq_id, load_pc)` — **once per PRESENTED
  payload** (a covered-and-dropped same-class retry does not double-train …)."
- **Why it matters.** "Coverage" in #5 is repair coverage; training coverage is
  different. The dropped loser's (store, load) pair is never presented, so
  StoreSet never learns it. If pair B systematically loses to an older pair A
  (e.g. two violations in a loop, A's load always older), B is never trained and
  violates + nukes every iteration — a permanent per-iteration squash that
  training exists to eliminate. Cross-thread losers do not have this problem
  (they are deferred and fire at N+4, hence presented and trained).
- **Fix owed.** Either present dropped same-thread losers to StoreSet training
  without firing a second nuke (training-only presentation), or state explicitly
  that the training loss is accepted and bound it (e.g. note that the pair trains
  on the first iteration where it wins the merge).

### N-31 (MEDIUM) — LRQ §3.8 attributes a become-oldest escape to `C_RAW` that its wake row does not have (and should not have)
- **Spec text.** §3.8: "`C_RAR`/`C_RAW` by frontier advances **plus the
  become-oldest disjunct** (even at permanent fullness, the oldest waiter
  unblocks)." §3.2 `C_RAW` row: wake = "`¬raw_full ∨
  is_not_before(visibility, uop.sq_snap)`" — no become-oldest disjunct. `C_RAR`
  does have one (`¬is_after(uop.lq_idx, ld_wb_ptr)`); `C_RAW` does not.
- **Why it matters.** The liveness argument overclaims. Worse, adding the
  disjunct would be *wrong*: a load that is the oldest unfinished load can still
  have an invisible older store (the store may not have STA'd yet), and skipping
  RAW registration for it would miss the violation. So `C_RAW` liveness rests
  entirely on visibility progress + RAW drain — which leans on the unstated
  frontier property in N-32. A reader relying on §3.8 believes an escape exists
  that must not exist.
- **Fix owed.** Correct §3.8 to rest `C_RAW` liveness on visibility progress and
  RAW drain alone (and state the visibility settled-escape it depends on — N-32).

### N-32 (MEDIUM) — The visibility frontier's progress past dead/squashed stores is unstated in-slice; RAW release and `C_RAW` liveness depend on it
- **Spec text.** RAW §3.2 #1 releases when "`is_not_before(visibility_frontier,
  entries[i].sq_snap)` — every older store satisfies the visibility condition …
  or the store has left the PSQ." RAW §1.4: the frontier is "the oldest VSQ entry
  satisfying the visibility condition (Block I18; definition at PSQ §3.8)". The
  definition is cited, never restated; no in-slice statement says a
  squashed/deallocated store's VSQ id does not pin the frontier.
- **Why it matters.** If a dead store pinned the frontier, every RAW registration
  behind it would leak (never released except by squash/revoke), RAW would fill,
  and `C_RAW` waiters — whose only escapes are `¬raw_full` and visibility
  advance (N-31) — would wedge. Contrast `data_ready`, whose settled escape
  *is* stated in-slice (LRQ §3.8 note (i): "a drained/freed/deallocated entry
  leaves the set, so a store whose bytes never arrive … cannot pin it"). The
  visibility frontier needs the same sentence; without it the liveness argument
  is cross-file trust, not a verified property.
- **Fix owed.** State in RAW §1.4/§3.2 (or cite the exact PSQ §3.8 sentence) that
  freed/deallocated VSQ entries leave the frontier's candidate set.

### N-33 (MEDIUM) — Generation atomicity: "whole set" vs per-cycle `k` vs "nothing half-housed"
- **Location:** LQSupport §1.1; LRQ §3.1, §3.8.
- **Spec text.** LQSupport §1.1: "the generation site issues one **atomic
  combined** `do_allocate(k)` gated by `free_count ≥ k`, **k = the cflows
  generated this cycle**"; and "the LRQ FreeList's `alloc_width = MaxFlowNum`, so
  the one atomic combined `do_allocate(k)` **can take a maximal uop's whole cflow
  set** (the coalesce stage emits one uop's set per pass — worst case = the flow
  count ≤ `MaxFlowNum` = 16 at parity)" — yet in the same bullet: "a cycle's
  generation union is ≤ `LoadPorts + 1` … and **a maximal vector set is born over
  MaxFlowNum cycles, not in one**." LRQ §1.1 agrees: "a cycle's combined call
  carries at most LoadPorts + 1 = **4 cflows** … and a maximal set is born over
  MaxFlowNum cycles." LRQ §3.1: "allocating the **whole set in one atomic combined
  step**." LRQ §3.8: generation holds "when `free_count < k` (**k = the cflows it
  would generate this cycle**), **allocating the whole set in one atomic combined
  step**; … **The held generator holds NO LRQ entry (nothing half-housed)**".
- **Why it matters.** (A) `k` = this cycle's cflows plus (B) a maximal set born
  over 16 cycles at ≤4/cycle jointly imply per-cycle partial admission: a 16-flow
  uop can have 3 cflows admitted and then be held on the 4th — i.e. it *is*
  half-housed, contradicting (C) "holds NO LRQ entry". Conversely (D) "one atomic
  call can take a maximal uop's whole cflow set" contradicts (A)+(B), since the
  coalesce stage presents 1 cflow/cycle and can never present a 16-wide call. An
  implementer building per-cycle admission violates "nothing half-housed"; one
  building whole-set reservation has no call site that can carry it. The fate of
  a half-born uop (first cflows born, generation then stalls on `free_count < k`)
  is never stated: the born cflows proceed while the rest wait, which the
  atomicity language suggests should not happen.
- **Fix owed.** Rule one of (i) reserve-whole-set-upfront — `generation_hold`
  evaluates `k` = the whole remaining uop set before its first cflow, reserves
  that many slots (a reservation distinct from `do_allocate`), per-cycle
  `do_allocate` then draws down the reservation (then (C) and (D) hold, and
  `alloc_width = MaxFlowNum` is the reservation width); or (ii) admit per-cycle
  and restate (C) — a held generator *may* hold a half-housed prefix, with
  liveness resting on admitted cflows completing independently — and restate the
  `alloc_width = MaxFlowNum` justification, since no per-cycle call ever exceeds
  4. Either way, "the whole set" in §3.8 must be disambiguated (whole cycle's
  set vs whole uop's set), and it must be stated explicitly that a half-born uop
  is legal (its born cflows proceed independently) if (ii) is chosen.

### N-34 (MEDIUM) — FreeList drain-suppression sentence contradicts the per-cycle drain formula
- **Spec text.** LQSupport §3.5 (U-F10 formulas): "**Each cycle** the drain step
  pops P, the ≤ `free_width` lowest set bits of `state_free_mask` … A popped slot
  joins the allocatable window … from the following edge (FL-2)". Same section:
  "**the drain never advances the tail in the same cycle a `free` call lands** —
  `free` only sets mask bits."
- **Why it matters.** Read literally, the second sentence suppresses the drain on
  every cycle with a `free` call — and in steady state s3 complete-frees land
  *every* cycle, so the drain would never run, `free_slot_cnt` would never
  recover, and generation would stall permanently (deadlock by specification).
  The intended reading is per-bit (newly-freed bits wait one cycle; already-masked
  bits still drain), supported by §2's Layer-1 buffering ("`write`/`free`/
  `do_allocate` buffer into pending lists; queries read committed state"), but
  the sentence as written states the blanket suppression.
- **Fix owed.** Reword to "the drain never pops a bit **in the same cycle its
  `free` call lands**; bits already in the mask drain normally."

### N-35 (MEDIUM) — LRQ breaker test names the struck VLQ-head key; §3.9 rules ROB head
- **Spec text.** §3.9 (iii): "the stalled thread's oldest IO/device load is NOT at
  the **ROB head** (read via the parent-published ROB head … **the VLQ-head read
  is struck as the key** for this clause)." §6 `test_lrq_full_breaker.py`:
  "negatives: no request when the LRQ is not full, when no IO/device cflow is
  resident, or when the oldest IO/device load **IS at the VLQ head**."
- **Why it matters.** ROB head (oldest uncommitted instruction) and VLQ head
  (oldest uncompleted load) are different frontiers. A test built from §6 asserts
  the struck key: it would fire the breaker when the oldest IO/device load is at
  the VLQ head but not the ROB head (spurious squash of a load that the head-gate
  would have released), or miss the case §3.9 intends.
- **Fix owed.** Correct the test row to ROB head.

### N-36 (MEDIUM) — ADR §20 G-16 echo hold: scope across free producers is unstated; `replay_kill`'s "same guard" is ambiguous
- **Spec text.** §3.5 free rule: "free = **marked ∧ no-in-flight-echo** (§20
  G-16)" — stated for the squash path, with `echo_pending`/`tlb_echo_pending` as
  the two halves. Same section, `replay_kill`: "a second free producer **under
  the same guard** … It acts only on an entry still allocated, so a kill reaching
  an entry already freed by completion finds nothing to free, and the
  **exactly-one-free guard** above holds unchanged."
- **Why it matters.** "The same guard" most plausibly refers to the exactly-one-free
  guard (the preceding paragraph's subject), not the echo hold — but the echo hold
  is the guard that prevents the exact hazard G-16 exists for: a slot recycled
  while a `translate_req`/`LoadDCacheResp` is outstanding, with the late response
  aliasing onto the new occupant via the recycled `lrq_idx` (which doubles as
  `tlb_hint_id` and `cflow_hint`). If `replay_kill` frees immediately without
  waiting for outstanding echoes, that aliasing is reachable for an AMO load half
  killed mid-walk. The s3 complete-free has the same unanswered question for the
  D-cache half (whether a forward-hit pass can complete with a PA read outstanding
  is a LoadUnit property, unstated here).
- **Fix owed.** State explicitly whether the G-16 hold applies to every free
  producer (squash, `replay_kill`, complete) or only to marked entries, and name
  the hold in the `replay_kill` paragraph.

### N-37 (MEDIUM) — LoadUnit: the ordering gate is stated both as a generation hold (no pass exists) and as an s2 latch that replays from s3
- **Location:** LoadUnit §3.1a #3, §3.3 #1, §3.4 row 3, §1.0 s2.
- **Spec text.** §3.1a #3 — *"the per-uop MDP/ordering gate (§3.3) — the whole
  uop's cflow generation is held until the gate passes"*; §3.3 #1 — *"the gate is
  evaluated once per uop (the coalesce stage holds the whole uop's cflow
  generation on a gate hit; a scalar uop's single cflow is the same rule at cflow
  granularity)"*; §3.3 #1 (D1) — *"while a generation is held by this gate AND
  early-fired (scalar `state_early_fired[lrq_idx]`; vector `uop_early_fired`…),
  this block LEVELS `fu_nack`… since no pass exists at s3 to fire it"*; but §3.4
  row 3 lists `C_SO`/`C_ST`/`C_MA` as *"latched replay cause[s]… (s2…)"* that
  replay via LRQ `enqueue` at s3, and §1.0 s2 says *"gate-passed passes issue the
  query bundle"*.
- **Why it matters.** D1's scalar case presupposes a held generation that already
  has an `lrq_idx` and an early-fired record — but a first-pass scalar load has no
  `lrq_idx` until generation allocates its entry, so that case can only describe
  a *re-issued* scalar cflow held at the s0 source, while row 3 presupposes first
  passes *do* reach s2 with the gate unpassed and replay from s3. No rule says
  which passes are gate-checked at generation vs at s2, or whether re-issues are
  re-gated at all. An implementer choosing generation-hold for scalar first
  passes makes row 3's `C_SO`/`C_ST`/`C_MA` causes unreachable; choosing s2-latch
  makes D1's scalar case vacuous and leaves the `fu_nack`-while-held behavior
  undefined for first passes.
- **Fix owed.** State the gate's staging per pass kind (e.g. vector generation
  held at s0a; scalar first pass evaluated at s2 → row-3 replay; re-issue
  re-gated at the s0 source with D1's leveled `fu_nack`), and say explicitly
  whether a re-issue that was already early-fired re-checks the gate.

### N-38 (MEDIUM) — StoreUnit: the cross-line scalar pass both "holds its s0 latch two cycles" and handles line 1 at s1 in the same cycle line 2 issues at s0
- **Location:** StoreUnit §3.6 settled note, §4, §1.0.
- **Spec text.** §3.6 settled note — *"no holding register beyond the pass's own
  s0 latch, which holds two cycles (first request in cycle 1, second in cycle
  2…)"*; §4 cross-line row — *"line 1's s1 result handling and line 2's s0
  request share cycle 2 — pipelined stages of the one pass, no resource
  conflict"*; §4 latency — *"STA s0 accept → s1 | 1 cycle"*.
- **Why it matters.** A single pass cannot be in s0 in cycle 2 (still holding the
  s0 latch) and simultaneously have its line-1 half handled at s1 in cycle 2,
  under the two-stage contract where a pass moves s0→s1. The two statements are
  compatible only under an unstated split-latch reading (s0_l holds the line-2
  half while s1_l holds the line-1 half) — i.e. the "one pass" is really two
  half-passes occupying two stages at once. That reading is implementable but is
  never stated, so two implementations will diverge on latch occupancy, on
  whether a second uop's s0 can start in cycle 2, and on `DTLBPorts` accounting
  in the shared cycle.
- **Fix owed.** State the split-latch form explicitly (which latch holds which
  line in cycle 2, and whether s0 is free for another pass in cycle 2), or
  serialize (line 2 issues only after line 1's s1 handling) and correct the §4
  row and the "no extra DTLB port" census accordingly.

### N-39 (MEDIUM) — MergeBuffer: `instr_fault_state` has no defined storage, bound, or last-uop free mechanism
- **Location:** MergeBuffer §2.
- **Spec text.** *"The per-instruction fault record (Q-14 (a)) — ONE per `(tid,
  rob_idx)`, shared by all sibling uops… Fields: `e_first`… `vl_new`… freed when
  the instruction's last uop completes (or on squash)"*; *"created on the first
  sibling's `alloc_slot`"*. 
- **Why it matters.** No array, size, or allocation-failure behavior is declared
  for this record (unlike `state_completion_q`, which gets an explicit `≤
  VLQSize` bound, or `MergeBufferSize` for slots). Nothing tracks *which* uop is
  the last — there is no per-instruction completion counter, so "freed when the
  last uop completes" has no mechanism. And the key `(tid, rob_idx)` can alias:
  `rob_idx` is a recycled ring, so if one sibling parks (never completes) while
  its instruction's ROB slot is eventually recycled, a new instruction reusing
  that slot inherits the stale `e_first`/`vl_new` — a wrong trap/truncate
  decision for an unrelated instruction.
- **Fix owed.** Declare the record's storage and bound (e.g. one per in-flight
  vector-load instruction, bounded by the in-flight ROB window), a last-uop
  detector (completion count vs `uopNum`, or free at instruction retire/squash),
  and the alias guard (age-key the record or free it at squash/retire rather
  than at "last uop completes").

### N-40 (MEDIUM) — MergeBuffer: the completion-time tail restore has no write path
- **Location:** MergeBuffer §3.2 #3.
- **Spec text.** *"before the completion fires, if the per-instruction record
  (§2) holds a `vl_new`, the MB RESTORES the tail-policy value (`vta` ones / the
  slot's latched `old_vd`) to every element of this slot's range at or after
  `vl_new`, overwriting any live data a beat wrote before the truncation was
  known"*. But the same item says the bitmap-filling arrival *"issues the final
  merge write and the slot FREES that same cycle"*, and §1.2's `vrf_partial_write`
  row allows *"one masked write per merged arrival edge"*.
- **Why it matters.** The restore is a second VRF write in the same pass as the
  final merge write, for the same slot, in the cycle the slot is freed — but no
  port, cycle, or bound is named for it, and after the slot frees the record's
  `vl_new` is the only carrier left (the fire itself is signal-only, `data`
  don't-care). An implementation that issues the restore as a second
  `vrf_partial_write` in that cycle exceeds the stated one-write-per-edge bound;
  one that skips it leaves pre-truncation live data visible past `vl_new` to a
  dependent that issues on the per-uop scoreboard set.
- **Fix owed.** State that the restore is merged into the final arrival edge's
  single masked `vrf_partial_write` (one call carrying both the beat's lanes and
  the tail-policy lanes), or give it its own cycle/port and adjust the slot-free
  timing; and state whether the restore sets `elem_valid` for the restored
  elements.

### N-41 (MEDIUM) — StoreUnit: scalar STD routing is told to use the entry's element set, which the spec says is empty for scalar cflows
- **Location:** StoreUnit §3.3 #1 vs §1.2.
- **Spec text.** §3.3 #1 — *"Shaping the data onto each entry's byte lanes by that
  entry's own element set — the byte split between a cross-line pair is the first
  entry's element-set boundary"* (repeated in §6 `test_std_chain_iteration.py`).
  §1.2 `write_addr` row — *"The slot carries the cflow's element set as
  `elem_set`…; a scalar cflow carries the empty set."*
- **Why it matters.** For a scalar cross-line store the routing rule names a field
  that is empty by definition, so the byte split has no source as written — and
  the scalar `execute_store_data` payload `(tid, vsq_id, data, squashed=False)`
  carries neither `vaddr` nor `size`, so the STD accept cannot derive the split
  itself. The data that *does* define the split exists on the entry (`vaddr` +
  `bank_map`, both in the `write_addr` slot), but the routing sentence points at
  the wrong one.
- **Fix owed.** Rewrite §3.3 #1 (and the §6 test) to route scalar bytes by the
  entry's `bank_map`/`vaddr` line boundary — first entry takes bytes below the
  line boundary, second entry the rest — and keep `elem_set` routing for the
  vector loop (§3.5 #2) only.

### N-42 (MEDIUM) — LoadUnit: the ROB-head orphan release's third conjunct may never hold
- **Location:** LoadUnit §3.3 #1, §3.3 #3, §3.4 row 6.
- **Spec text.** §3.3 #1 orphan release — the held pass is admitted when *"the
  held pass's instruction is at the ROB head… and the flag record's read response
  has landed… and the drain frontier has passed the held pass's dispatch snapshot
  (`is_not_before(drain, uop.sq_snap)`…)"*. §3.9's AMO-DRAIN proof defines the
  drain frontier as *"the oldest not-fully-drained entry"*. A squashed SC never
  drains — its entry is cancelled, not drained — and no rule in these three files
  states that the drain frontier advances past a cancelled/freed entry (it is
  stated to advance on the drain pop, PSQ §3.5). PSQ's own text concedes the gap:
  *"No claim in this file asserts that the replay/search machinery preserves the
  drain frontier's advance."*
- **Why it matters.** The orphan case exists precisely for an SC-only squash
  (correct-path LR, wrong-path SC), where no SC Comp will ever clear
  `excl_in_flight[tid]`. If the frontier does not advance past the cancelled SC,
  the third conjunct never holds, the flag never clears, and every later NC LR
  from that hart is held at the s2 gate forever — a livelock of the NC LR/SC
  sequence, not just a delay.
- **Fix owed.** Rule whether cancel/free advances the drain frontier past the
  entry (and, if so, where — VSQ cancel / PSQ `redirect_clean`), or replace the
  third conjunct with a condition that is provable for a cancelled SC (e.g. the
  SC's VSQ entry is no longer allocated).

### N-43 (MEDIUM) — StoreUnit: `mark_store_addr_ready` has no owner on the PSQ-retry path
- **Location:** StoreUnit §3.2 #1c, §3.2 #5.
- **Spec text.** §3.2 #1c — *"the §3.9 retry-success edge carries the duty when no
  STA landing completes the set"*; §3.2 #5 — the mark *"fires only when the uop's
  translated set is complete, via this pass or the §3.9 retry-success edge"*.
  But StoreUnit §3.9 is the kill/redirect discipline — it defines no
  retry-success edge — and PSQ §3.9 (the fresh epoch-stamped result) fires only
  the deferred RAW slot (site 3). No inbound port in StoreUnit §1.1 notifies this
  block when a Nacked cflow's PSQ-driven re-translation lands, and for that path
  there is no re-STA landing to carry the duty (the entry is re-translated in
  place by the PSQ, §3.2 #3).
- **Why it matters.** For a vector uop (or cross-line pair) whose last unsettled
  cflow is a Nacked one that completes via PSQ retry, nobody is assigned to fire
  the per-uop mark. Consequence is bounded — C_MA waiters still have the
  `st_addr_ready` frontier poll as backstop — but the StoreSet LFST row is never
  cleaned by the mark path (cleanup falls back to the squash-time clear) and no
  `mdp_wakeup` event fires, so dependent loads wait on polling instead of waking.
- **Fix owed.** Name the edge and its owner — either a PSQ→StoreUnit retry-success
  notification port that re-evaluates the translated-set test and fires the mark,
  or a rule that the mark duty rides the PSQ §3.9 landing with the PSQ as the
  notifier — and fix the dangling "§3.9" cite to say which file's §3.9 is meant.

### N-44 (MEDIUM) — StoreSet: no application order is defined among the buffered same-pass calls, so same-cycle combinations have divergent outcomes
- **Location:** `LSQv2_StoreSetCL_SubBlock_Spec.md` §1 preamble ("All CalleeIfcCL
  inputs except `check_inst` buffer into `pending_*` (Layer 1) and apply in this
  block's `@update_once`") and §4.
- **Spec text.** §3.1 #5 orders only `check_inst` vs `alloc_store` ("reads
  FF-committed state only … visible from the next cycle"). Nothing orders
  `alloc_store` vs `squash`, `violation` vs `squash`, `mark_store_addr_ready` vs
  `free_store`, or `replay_free` vs `squash` when they name the same `vsq_id` in
  one pass.
- **Why it matters.** Each pair decides differently by order. `alloc_store` +
  `squash` in one pass: alloc-first leaves a live LFST entry naming a flushed
  store (younger loads wait on a dead producer until `free_store` clears it);
  squash-first leaves nothing. `violation` + `squash`: violation-first trains the
  SSIT (and can set `strict` under §3.2 rule 3) on a store being flushed;
  squash-first drops the call. `replay_free` (resurrect) + `squash`:
  resurrect-first then clear, or clear-first then resurrect — opposite LFST end
  states. The predictor is performance-only with a RAW/RAR backstop, so this is
  stale-prediction/extra-stall rather than wrong data — which is why it is
  MEDIUM, not HIGH — but two CL builds can legitimately differ, and the §6 tests
  cannot pin the behaviour.
- **Fix owed.** State a total application order for the buffered ports within
  `@update_once` (e.g. squash/free_store removals before inserts/training/
  resurrect, or the reverse, with the reason), and add a same-cycle combination
  test.

### N-45 (MEDIUM) — StoreSet §1.1 `alloc_store`: the vector/scalar discriminator for the CSR gate is written with a question mark
- **Location:** `LSQv2_StoreSetCL_SubBlock_Spec.md` §1.1, `alloc_store` row: args
  `(tid, pc, vsq_id, rob_idx, is_vector_uop?)`.
- **Spec text.** §3.1 #4 / §5 — "the LFST/`storeList` effect fires only when the
  vector-LFST enable is 1" for *vector* stores; §6 `test_vector_lfst_csr.py` —
  "CSR off ⇒ zero LFST/`storeList` effect for vector stores (scalar unaffected)".
- **Why it matters.** Nothing in the file states how `alloc_store` knows the store
  is a vector uop — whether `is_vector_uop` is a real argument (the `?` says the
  author is unsure), is derived from the `pc`, or comes from elsewhere. The wrong
  reading is load-bearing: if an implementer gates *all* stores on
  `VEC_LFST_ENABLE`, scalar prediction dies at the default (reset 0) — the exact
  "correct but inert" failure §3.6 documents for v1.
- **Fix owed.** Remove the `?` — either make `is_vector_uop` a required argument
  or name the derivation — and assert the scalar-unaffected case explicitly in §6
  (it is currently only a parenthetical).

### N-46 (MEDIUM) — VectorLSQ §2/§3.2 #4/§3.3 #3: the per-instruction outstanding-sibling count has no state home, and its interaction with re-latch is undefined
- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md` §2 (iq-idx latch row) and
  §3.2 #4 / §3.3 #3.
- **Spec text.** §2 — the residence ends when the count, "seeded from the accept
  payload's shape … and decremented by each sibling's free edge, reaching zero
  at the last edge"; §2's state table lists only the per-uop iq-idx latch
  `{cluster_id, iq_local_id, rob_idx, tid}` plus `pending_*` — no counter
  variable, no row for the count. §3.3 #3 / W2-PF12(a): "a replayed uop's re-issue
  … re-latches the iq-idx tracking entry … so its second delivery-done resolves
  via §3.1 #3."
- **Why it matters.** The count can only be *derived* as "live latches sharing one
  iq idx" — but the spec never says that, so a separate seeded counter and a
  latch-count are both licensed and can disagree. The disagreement bites on
  replay: a store uop's first delivery-done drops its latch (count decrements,
  possibly to zero, ending the residence); its re-issue re-latches it,
  resurrecting the count after the residence ended. Whether the residence
  un-ends, and whether the second delivery-done resolves against a
  possibly-recycled IQ slot, is unstated. No `rob_idx`/generation check on the
  free-edge resolution is specified anywhere (§3.3 #3 resolves "via the iq idx
  latched at accept" only).
- **Fix owed.** Name the count's home (either a per-instruction counter row, or
  "the count IS the number of live latches for that iq idx"), and rule the replay
  case: either a replayed uop's re-latch does not resurrect an ended residence
  (and the second delivery-done is a no-op for residence purposes), or the free
  edge validates `rob_idx` (and/or a generation) against the IQ entry before
  ending it.

### N-47 (MEDIUM) — VectorLSQ §3.3 #3: the store-side residence-end has no signal to the IQ — VectorLSQ lists no such output
- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md` §3.3 #3 and §1.2 (CallerIfcCL
  outputs).
- **Spec text.** §3.3 #3 — "the IQ entry's residence ends when the instruction's
  LAST sibling edge lands in time … that sibling's `sta_acked ∧
  std_trigger_delivered`". §1.2 lists exactly one output, MergeBuffer
  `alloc_slot` (plus the struck `vec_exec_context`).
- **Why it matters.** The residence is the IQ entry's, but no port, event, or
  signal is assigned to tell the IQ it ended — for stores the IQ cannot observe
  the event itself (it did not issue the VStd delivery; `set_store_delivery_done`
  is routed W19b StoreUnit→VectorLSQ only). Loads are different (the IQ issued
  `execute_vec_load` and can count accepts itself); stores have no such path. As
  written, either IQ entries leak for vector stores or the IQ must independently
  track a delivery it cannot see.
- **Fix owed.** Name the carrier — a VectorLSQ→IQ notification, an IQ-side
  observation of `set_store_delivery_done`, or a parent-routed W-row — or state
  that the IQ derives it from a named signal.

### N-48 (MEDIUM) — StoreSet §3.1 #2 / §2: cross-thread SSIT independence is overclaimed — a direct-mapped fold hash collides
- **Location:** `LSQv2_StoreSetCL_SubBlock_Spec.md` §3.1 #2 and §6
  `test_cross_tid_ssit.py`.
- **Spec text.** §3.1 #2 — "the `ssid` so returned is the caller's own SSIT row's
  value (hash of the caller's own PC and `tid`)"; §6 — "the same PC trained under
  two different tids occupies independent SSIT rows (hash(PC, tid) over one
  shared table)".
- **Why it matters.** The SSIT is direct-mapped with `xor_fold_hash(pc, tid)`
  (§2). A fold hash is not injective: two different `(pc, tid)` pairs can fold to
  the same index, so one tid's training can evict another's row — "independent
  rows" holds only absent collision. The SSIT row's `tid` field (§2) is written
  at training but "read only by the threshold-clear sweep", so `check_inst`
  performs no SSIT-owner check; a collision hands the caller the other tid's
  `ssid` and `strict` (the LFST owner check in §3.1 #2 catches the producer, and
  strict only causes a frontier wait, so impact is performance-only with the
  RAW/RAR backstop — hence MEDIUM, not HIGH). The test as written can only pass
  on non-colliding PCs, which the spec never requires the test to choose.
- **Fix owed.** Weaken the claim to "independent rows absent a hash collision"
  (eviction on collision is performance-only), and require
  `test_cross_tid_ssit.py` to use a verified non-colliding PC pair — or add an
  SSIT-owner check to `check_inst` if the independence is meant to be exact.

### N-49 (MEDIUM) — VectorLSQ §3.2 #3: the AMO replay exception asserts an IQ dependency after the residence ended, with no retention mechanism
- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md` §3.2 #3 (W4-PF05 joint case).
- **Spec text.** *"The AMO load half is the one exception: when the AMO store is
  replayed to the NSQ, the load half is re-issued from the NSQ and that DOES
  depend on IQ info (the NSQ is the IQ's replay queue — the IQ must still hold
  the AMO to re-issue it …); the dependency is satisfied by construction, since
  the NSQ holds the store for replay and the load half goes with it."*
- **Why it matters.** §3.2 #4 ends the IQ entry's residence at the last load
  sibling's `execute_vec_load` accept — which for an AMO can precede the store
  half's NSQ replay. "Satisfied by construction" is not a mechanism: the NSQ
  holding the *store* does not entail the IQ holding the *AMO*, and no hold,
  refcount, or NSQ-carried operand copy is specified. If the IQ slot is recycled
  between accept and replay, the re-issue reads the wrong instruction's operands.
- **Fix owed.** Either rule that an AMO's IQ entry is retained until its store
  half leaves the NSQ (with the retention signal named), or state that the NSQ
  carries the full re-issue operand set so no IQ read is needed. Do not leave "by
  construction" as the only support.

### N-50 (MEDIUM) — TestbenchInjection §3, redirect/ROB stub: the TB-side reconstruction of `vsq_snap`/`lq_snap` is asserted, not defined
- **Location:** `LSQv2_TestbenchInjection_Spec.md` §3, "Redirect / squash
  injection", ROB stub paragraph.
- **Spec text.** The injector "keeps a TB-side ROB stub — one entry per emitted
  `rob_idx`, recording the exclusive post-dispatch frontiers (`vsq_snap`,
  `lq_snap`) for that entry … populated from the scenario's own insert history
  (the injector drove every insert, so it knows each boundary entry's exclusive
  frontiers)".
- **Why it matters.** The frontiers are DUT-internal VSQ/LQ-id values. Deriving
  them from insert history requires replicating DUT allocation exactly —
  per-thread id assignment, wrap/recycling, parked-in-NSQ uops that took no VSQ
  entry yet, scalar+vector interleaving — and no formula, counting rule, or
  worked example is given. A wrong sideband makes the DUT squash the wrong
  range, so a test failure is indistinguishable from a DUT bug.
- **Fix owed.** Give the computation (e.g. frontier = count of prior VSQ/LQ
  allocations for that tid, with the wrap and park rules), or replace the TB-side
  stub with a read of the DUT-published frontiers through the §4 #4 probe
  convention the file already uses for the six frontier samplers.

### N-51 (MEDIUM) — TestbenchInjection §2: `pbmt_map` match predicate is undefined
- **Location:** `LSQv2_TestbenchInjection_Spec.md` §2, PBMT override row:
  "`pbmt_map(list_of_{vaddr_or_pte_tag, pbmt})` — the TB MMU walker returns the
  given PBMT value in `translate_result` for matching translations".
- **Spec text.** The key is written `vaddr_or_pte_tag` and overlap is "last match
  wins" — but nothing says whether a match is by virtual address (exact? range?),
  by PTE tag, or either; nor what happens when one entry carries a vaddr and
  another a pte tag covering the same translation.
- **Why it matters.** A test writer constructing "PBMT ≠ 0 overrides PMA" cases
  cannot know what key to supply, and two harness builds can classify the same
  access differently.
- **Fix owed.** Define the match predicate (key space, exact vs range, and
  precedence between vaddr-keyed and pte-tagged entries).

### N-52 (MEDIUM) — TestbenchInjection §3 / VectorLSQ §2: the `uopIdx` order over (`field_idx`, `chunk_idx`) for multi-dimensional splits is undefined
- **Location:** `LSQv2_TestbenchInjection_Spec.md` §3 ("LMUL/nf/EEW slicing into
  up-to-`uopNum` VLEN-sized uops"); `LSQv2_VectorLSQ_SubBlock_Spec.md` §2/§3.4;
  Block §3.5(a) (checked): "Uops of one instruction carry consecutive `uopIdx`
  in program order."
- **Why it matters.** For a segment instruction with LMUL>1, uops vary in two
  dimensions — field and chunk — and neither file states the enumeration order
  (field-major vs chunk-major). This is load-bearing, not cosmetic: Block §2.6
  notes MergeBuffer completion arbitration is "ordered by ascending `uopIdx`",
  so the stub's order determines completion order. A stub that enumerates
  field-major and a real decode (VEC-D) that enumerates chunk-major produce
  different uop streams for the same instruction.
- **Fix owed.** State the enumeration order (one sentence + one example, e.g.
  `uopIdx = field_idx·num_chunks + chunk_idx` or the reverse) in VectorLSQ §2,
  and have the stub follow it.

### N-53 (MEDIUM) — PSQ cancel-return: residual payment edge, `cancel_return` firing multiplicity, and replay-free interaction unstated
- **Location:** PSQ §1.1 (lines ~54, 56, 59); §3.0 mutator 4; §3.7; §4.
- **Spec text.** PSQ §3.7: three-branch formula (arithmetic closes: not-yet-STA'd
  contributes whole `nsLsElem`; mid-run contributes `k` per-entry frees **PLUS
  the residual `nsLsElem_resv − k`**; release-fired contributes `k` per-entry
  frees **PLUS the latched residual `psLsElem_latched − k`**). The payment edge
  is named **only for the pre-STA arm**: "this arm **PAYS on the VSQ's
  FREE/DEALLOC edge via Parent order 8c `cancel_return(tid, vsq_id)`**
  (W2-PF09(a))". For the two STA'd arms no payment edge for the residual is
  named. PSQ §1.1: `cancel_return` "**Fires on every VSQ FREE/DEALLOC**. Key only
  — no amount", including "the retire-edge trigger (b) for zero-cflow entries".
  PSQ §4: "the physical free and its credit return are **ASYNC per entry** —
  §3.7's free-without-drain arm … **triggered per entry by Parent order 8c's
  `cancel_return(tid, vsq_id)`**" — a per-uop-keyed `(tid, vsq_id)` call described
  as firing *per entry*.
- **Why it matters.** Three readings coexist and pay differently: (a)
  `cancel_return` fires once per uop at FREE/DEALLOC — but a canceled uop's
  entries free *without drain*, and no arming of its FREE/DEALLOC edge other than
  the drain pop (`uop_drained`, §3.5) is stated, so the residual's trigger is
  ownerless for canceled uops; (b) it fires once per entry free — then the
  per-uop residual would be paid once per entry (multi-payment) unless a
  last-entry guard exists, and none is stated; (c) for a normally drained
  (non-canceled) uop it also fires, and the spec never states it is a no-op there
  (the arithmetic happens to give `psLsElem_latched − k = 0` when `k` = entries
  allocated, but that reading of `k` vs entries-already-drain-freed is never
  pinned). Separately, replay-free (§3.0 mutator 5) pays the whole latched run
  immediately and clears the reservation records that §3.7 says are "read at that
  payment" — a cancel after replay-free has no stated reading (cleared/zero vs
  stale).
- **Fix owed.** State, for each of the three §3.7 arms, the exact edge that pays
  the residual (FREE/DEALLOC via `cancel_return` vs last entry's async free), the
  firing multiplicity of `cancel_return` (once per uop vs once per entry free),
  the zero-guard for the non-canceled FREE/DEALLOC firing, what arms the
  FREE/DEALLOC edge for a cancel-marked uop that never drain-pops, and the
  cancel-after-replay-free reading of the cleared records.

### N-54 (MEDIUM) — W20 drain-pop vs FREE/DEALLOC conflation: order 8b's transport contradicts W20's consumer list, and 8b contradicts itself
- **Location:** Parent §1.2b W20; Parent §3.2 order 8b; order 8c.
- **Spec text.** W20 row: "The three consumers of this ONE event (keep the names
  consistent): the VSQ's FREE/DEALLOC step (this row), the parent §3.2 order 8b
  StoreSet `free_store(tid, vsq_id)` (g-P7 RULED), and the drain frontier's
  VSQ-side input." Also: "without it the VSQ's dealloc step (and with it the
  `retire_ready` frontier's settled escape and the StoreSet `free_store` edge,
  row 8b) has no producer for the drained fact." Order 8b: "8b reads the
  FREE/DEALLOC event directly — all three triggers: (a) drain-path, (b)
  RETIRE-edge, (c) cancel-landing — and does NOT reuse W20 (W20 carries trigger
  (a) into the VSQ, not 8b out of it)". Order 8c confirms the same discipline:
  "(b) StoreSet-forward and (c) W20-extension NOT adopted." 8b's own closing,
  internally tense with its Transport paragraph: "ADR §16 `g-P5` supplies the
  driving event — the PSQ drain pop's `uop_drained` edge, W20 in §1.2b" and "A
  reader who sees rows 8b and W20 describe 'the same event' is correct — they are
  its two routing halves."
- **Why it matters.** W20 says 8b consumes the W20 edge; 8b says it does NOT
  reuse W20 and reads the FREE/DEALLOC event (all three triggers). The observable
  difference is real: a retire-edge free (trigger (b), zero-cflow placeholder) or
  a cancel-landing free (trigger (c)) fires `free_store` under 8b's reading but
  not under W20's. In practice the difference may be nil (placeholders carry no
  StoreSet record; 8b itself says the (c) fire "is a confirmation, not the
  cleanup"), but the spec contradicts itself on the trigger, and 8b's row
  contradicts itself ("does NOT reuse W20" vs "W20 is the driving event / two
  routing halves"). An implementer wiring 8b's trigger must guess which sentence
  governs.
- **Fix owed.** Correct W20's consumer list to match 8b's Transport paragraph (8b
  consumes the FREE/DEALLOC event, not the W20 edge), or correct 8b's Transport
  to match W20; delete one of 8b's two self-contradictory sentences.

### N-55 (MEDIUM) — W38's AMO-hold release instant is ambiguous (drain pop vs last-response free)
- **Location:** Parent §1.2b W38; VSQ §3.2 #1a; VLQ §2, §3.3, §3.5.
- **Spec text.** W38 row: "`release_amo_hold(tid, lq_idx)` — … when an AMO store
  half's VSQ entry is freed by drain (the W20 drain-pop event), the Parent clears
  the load half's `amo_hold` bit… freeing the held entry to the dequeue scan."
  VLQ §2, §3.3, §3.5 repeat the same form ("W38 releases the hold at the
  drain"). VSQ §3.2 #1a: "For this class the edge ARMS the free: it fires on the
  last pop (accept); the free condition is the whole cflow link list drained ∧
  freed ∧ all its resps arrived (`resp_pending` clear) — which lands when the
  last resp arrives (accept-release ruling, 2026-11-04)."
- **Why it matters.** W38 equates "freed by drain" with "the W20 drain-pop
  event", but VSQ §3.2 says the W20 pop only *arms* the free; the free itself
  lands when the last response arrives — a different cycle whenever responses are
  still outstanding at the last pop. The parent directly observes W20; no text
  states a parent observation path for the last-resp free. So W38's firing
  instant (pop vs last-resp free) is unspecified, which decides how long the held
  VLQ entry / `lq_idx` survives. No correctness failure was demonstrated within
  the files read for this item (a drained entry has no PSQ entries left for a
  replay-free to target, and the hold's stall is accepted as bounded by drain per
  VLQ §3.3 Q-30(c)) — this is a timing/attribution ambiguity, not a proven break.
- **Fix owed.** State in the W38 row whether W38 fires on the W20 pop or on the
  last-resp free, and state the parent's observation path for the chosen event.

### N-56 (MEDIUM) — `set_barrier_processed` has a declared callee port and a named producer but no W-row in the "exhaustive" wiring census
- **Location:** VSQ §1.1; Parent §3.3; Parent §8 `[g-10]`; Parent §1.2b preamble;
  Parent §1.2b W12.
- **Spec text.** VSQ §1.1 — "`set_barrier_processed` | parent — the rob-keyed
  ROB-head walk (RULED, ADR §19 `g-10`) | `(tid, vsq_id)` | ≤ 1/cycle | Sets
  `barrier_processed` on a placeholder entry (§3.6). The producer form is ruled:
  the parent's existing walk (which drives `commit_stores` + `set_can_wb`)
  resolves the incoming `rob_idx` (`nonSpecInstReady`) to the placeholder … and
  fires this call." Parent §3.3 — "the parent's rob-keyed ROB-head walk fires
  `set_barrier_processed(tid, vsq_id)` on the placeholder whose anchor `rob_idx`
  matches (ADR §19 `g-10` — CLOSED…)". Parent §8 `[g-10]` states the same form.
  Parent §1.2b preamble — "The census is EXHAUSTIVE — the table holds 57 rows,
  and every one of them is named here…" guarded by `test_wrow_census.py`. `grep
  set_barrier_processed` over the whole Parent file returns only lines 204 and
  356 — no W-row. W12 describes the same walk's delivery (`commit_stores` → VSQ
  retire walk → PSQ `set_can_wb`) without mentioning `set_barrier_processed`.
- **Why it matters.** A real parent→VSQ call with a declared callee port, payload,
  per-cycle bound, and ruled producer is missing from the wiring table that
  claims exhaustiveness. An implementer wiring from §1.2b alone has no row for
  it. The stated guard (`test_wrow_census.py`) checks table-vs-index agreement
  only, not callee-port coverage, so the gap is invisible to it — and Block §7's
  "Gate 2 GREEN at HEAD `e015981e40` (`rows=57 ok=57 mismatch=0 unresolved=0`)"
  claim coexists with the gap for the same reason. Note the W20 row's own
  precedent for explicit exemptions — trigger (b) "needs no parent W-row" is
  stated there; no such exemption is stated for `set_barrier_processed`.
- **Fix owed.** Add a W-row for `set_barrier_processed` (parent → VSQ, `(tid,
  vsq_id)`, ≤ 1/cycle), or extend W12 to state that the `set_barrier_processed`
  fire rides the same `commit_stores` delivery (same walk, same cycle, same head),
  with payload and bound. Either way, extend the census guard to cross-check
  child-spec callee tables against §1.2b.

### N-57 (MEDIUM) — Testbench's stated `write_addr` probe shape drops three fields and uses the struck list spelling
- **Location:** TestbenchInjection §4 #4 vs StoreUnit §1.2, `write_addr` row.
- **Spec text.** Testbench §4 #4: "If a probe on it is ever added, its shape is
  the per-cflow §20 M6 form — `(tid, vsq_id, nsLsElem, slot: [(vaddr, line_paddr,
  bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, is_sc)])`,
  one slot per call, bound `≤ storeAddrPorts + VStoreAddrPorts` calls/cycle (PSQ
  §1.1/§3.1, StoreUnit §3.1a)". StoreUnit §1.2, adopted "verbatim from the callee
  (PSQ §1.1, which is authoritative)": `(tid, vsq_id, nsLsElem, slot: (vaddr,
  line_paddr, bank_map, elem_set, size, memory_type, xlate_epoch, has_exception,
  nack, cbo_class, is_sc, force_virt))` → one PSQ entry id. "The slot carries the
  cflow's element set as `elem_set` (Q-37 (a))… The slot tuple carries `nack:1`
  beside `has_exception:1`… The `tid` prefix is part of the signature and the slot
  is ONE tuple, not a list — one slot per call… the former spellings here (no
  `tid`, `slot: [(…)]`) are struck."
- **Mismatch, four parts.** Testbench omits `elem_set` (the Q-37 element-set leg
  StoreUnit §6 `test_sta_hit_effects.py` asserts rides every `write_addr` call);
  omits `nack` (the §20 G-31(iii) third outcome arm distinguishing a TLB-miss
  retry-producer slot from an addressed or fault slot); omits `force_virt` (a live
  field per StoreUnit §1.2's `translate_req` row and §3.1); and writes `slot:
  [(…)]`, the list spelling StoreUnit §1.2 explicitly records as struck.
- **Why it matters.** A probe built to Testbench's shape cannot observe the
  element set (so the Q-37 leg is unassertable through it), cannot distinguish a
  Nacked retry-producer slot from an addressed one, and would fail a shape check
  against the DUT's actual call. The failure is latent because the probe is
  hypothetical ("if a probe on it is ever added"), but the shape is stated
  normatively and cites StoreUnit §3.1a as its source while contradicting
  StoreUnit §1.2.
- **Fix owed.** Reconcile against PSQ §1.1 (the authority both files cite): either
  correct Testbench §4 #4 to the 12-field single-tuple shape, or, if PSQ §1.1
  genuinely carries the shorter shape, correct StoreUnit §1.2's "adopted verbatim"
  claim. Do not leave two shapes citing the same authority.

### N-58 (MEDIUM) — MergeBuffer arbitration: `rob_idx` is "extended form" (§2/§3.2 #6) but the §6 wrap test's premise needs bare bits
- **Location:** MergeBuffer §2 `state_completion_q` row; §3.2 #6; §6
  `test_completion_arbitration.py` row.
- **Spec text.** §2: "The record's `rob_idx` carries the ROB-published extended
  form (Block §0's predicate row), copied from the slot at the release — the form
  the wrap-aware age test of §3.2 #6 evaluates over (Q-56 (a))." §3.2 #6: records
  order "by the wrap-aware age test `is_before(a.rob_idx, b.rob_idx)` (Block §0's
  predicate row, over the ROB-published extended form — Q-56 (a))". §6 wrap case:
  "two records straddling a ROB wrap — the older record's bare `rob_idx` is
  numerically larger than the younger's — assert the older fires first (a raw
  numeric compare on the bare bits would invert them)".
- **Why it matters.** If the stored `rob_idx` is the extended (epoch-prefixed,
  monotone) form, the older record's value is numerically *smaller*, not larger
  — the test's setup ("older numerically larger") cannot arise, and `is_before`
  over extended values collapses to a plain numeric compare, making the
  wrap-aware predicate vacuous. If instead the record carries bare bits, §2's
  "extended form" claim is wrong. One of the two statements misdescribes the
  stored field. This decides whether the arbiter must implement a wrap-aware
  compare at all, and whether the §6 wrap test is constructible. An implementer
  following §2 writes a plain compare and the test as written fails (or is
  untestable); an implementer following §6 stores bare bits and contradicts §2's
  state declaration. The arbitration key `(rob_idx, entry_id)` is itself the
  cross-file contract (Block §3.5(a) #3, cited at §3.2 #6).
- **Fix owed.** Rule one form: either §2/§3.2 #6 state the record carries bare
  `rob_idx` and `is_before` does the wrap work, or §6's wrap case is rewritten
  for the extended form (older numerically smaller; assert the ordering still
  holds and state what, if anything, `is_before` adds over numeric compare).
  Check Block §0's predicate row for what "ROB-published extended form" means
  before choosing.

### N-59 (MEDIUM) — `fu_real_complete`'s vector width `W` is unvalued ("value TBD") on a frozen port
- **Location:** Block §3.1 `fu_real_complete` row.
- **Spec text.** "`fu_real_complete` | out | CallerIfcCL | **`(tid, vec[W]:
  [{valid, cluster_id, iq_local_id}])`** — one call/cycle (F6-4 CONSOLIDATE)" …
  "**`fu_real_complete`'s kill-compensation rate** (ADR §20 G-34, overturned
  2026-10-17 — LoadUnit-owned kill): one per killed LRQ entry, at the IQ
  completion-port width per cycle; the remainder is QUEUED, never dropped" — one
  `kill_cflow(tid, kills ≤ LRQSize)` notification may name up to `LRQSize`
  entries. "**W is the iq_completion_port_width parameter, value TBD.**"
- **Why it matters.** The completion port is frozen (ADR 0033) and its per-cycle
  rate, the kill-compensation queue depth, and the "remainder is QUEUED" bound all
  depend on `W`. With `W` TBD, an implementer cannot size the queue or verify
  the rate, and a `kill_cflow` naming up to 120 entries against an unknown width
  has an unbounded drain time. No other file in the set states a value (only the
  Parent/LoadUnit/LRQ mechanism rows restate the rate in terms of the same
  unvalued width).
- **Fix owed.** State `W` (or state that `iq_completion_port_width` is owned by
  the IQ spec with a cited value), and derive the worst-case kill-compensation
  drain time (`⌈LRQSize / W⌉` cycles) as a stated bound.

### N-60 (MEDIUM) — `VSQSize`/`VLQSize` ≥ "their share of `ROBSize`" is a validation constraint with no stated share
- **Location:** Block §2.6.
- **Spec text.** "`VSQSize` / `VLQSize` ≥ their share of the neighbor parameter
  `ROBSize` (the ROB's per-thread entry count, owned by the ROB/Commit specs —
  not owned here, Block §2's `ROBIdxW` row) — the share value is owed to the
  neighbor parameter, not stated here (unchanged as a rule)."
- **Why it matters.** A machine-checkable constraint (§2.6's own framing) whose
  threshold is unstated cannot be checked by the config sweep — a configuration
  could silently violate the ROB-share requirement, and no reader can tell whether
  120/128 satisfy it. It is declared-owed, not hidden, but it is a hole in the
  "single source of every constant" claim (§2) all the same: the bound's value
  lives in a neighbor spec that states no LSQ share.
- **Fix owed.** State the share (e.g. `VSQSize ≥ ROBSize`, or a fraction with the
  ROB-side derivation cited), or delete the bullet and record the ROB-share
  requirement as owned by the ROB/Commit spec.

### N-61 (MEDIUM) — Named CL implementation files and per-sub-block test directories do not exist; 1 of ~251 named test files exists
- **Location:** §6/§1.1 rows of all 15 specs (implementation-file and test-dir
  citations); Block §0/§4; Block §7 (test census); Parent §6.
- **Evidence (verified by `ls` at HEAD `a0f675c717`).** The directory
  `pymtl3/o3/lsq_v2/` **does not exist**, so none of `lq_support_cl.py`,
  `load_queue_rar_cl.py`, `load_queue_raw_cl.py`, `load_queue_replay_cl.py`,
  `physical_store_queue_cl.py`, `load_unit_cl.py`, `store_unit_cl.py`,
  `merge_buffer_cl.py`, `vector_lsq_cl.py`, `lsq_parent_cl.py`,
  `virtual_store_queue_cl.py`, `virtual_load_queue_cl.py` exists at its cited
  path. `store_set_cl.py` **exists but at a different path**:
  `pymtl3/o3/store_set_cl.py` (not under `lsq_v2/`); its tests exist at
  `pymtl3/o3-block-tests/StoreSet/test_store_set_cl.py`, not under the
  spec-named `LSQv2_StoreSetCL/` directory. A same-named
  `pymtl3/o3/lsq_parent_cl.py` exists one level up (v1) with a compiled `.pyc`
  alongside. None of the per-block test dirs (`LSQv2_LQSupport/`,
  `LSQv2_LoadQueueRAR/`, `LSQv2_LoadQueueRAW/`, `LSQv2_LoadQueueReplay/`,
  `LSQv2_PhysicalStoreQueue/`, `LSQv2_LoadUnit/`, `LSQv2_StoreUnit/`,
  `LSQv2_MergeBuffer/`, `LSQv2_VectorLSQ/`, `LSQv2_StoreSetCL/`,
  `LSQv2_LSQParent/`, `LSQv2_VirtualLoadQueue/`, `LSQv2_VirtualStoreQueue/`,
  `LSQv2_TestbenchInjection/`) exists. The only LSQv2 test file on disk is
  `pymtl3/o3-block-tests/LSQv2/test_w0_frozen_ports.py` (plus `conftest.py`,
  `pytest.ini`). Sampled §6 test files (`test_wrow_census.py`,
  `test_r4_retire_vs_free.py`, `test_alloc.py`,
  `test_completion_driven_dequeue.py`, `test_retire_watermark.py`,
  `test_placeholder_routing.py`, `test_status_aggregation.py`,
  `test_w6_generation_edge.py`) are all missing anywhere under
  `pymtl3/o3-block-tests/`. Block §7: "1 of 251 files exists on disk
  (`test_w0_frozen_ports.py`)" — STATUS PENDING F-56; "0 of 15" test plans exist.
  Parent §6 names five census tests for the parent's own structures (including
  `test_wrow_census`, the self-check for the 57-row wiring table) — no files on
  disk.
- **Why it matters.** The specs name these CL files as the implementation target
  and the §6 test files as the verification vehicle; an implementer cannot check
  behaviour against the CL, and the §6 tests cannot run. Block §0 I8 honestly
  declares the test side, and Block §7 records `g-21` as UNMET for the same
  reason — but the CL-directory non-existence goes beyond I8's test-file
  statement: Block §0/§4 present `pymtl3/o3/lsq_v2/` as the implementation home
  as if it existed. The census guards the specs cite (`test_wrow_census.py` for
  the 57-row census, `test_r4_retire_vs_free.py` for the retire/free split) are
  among the missing files, so the guards themselves cannot be executed in this
  tree. Every finding in this review is therefore a spec-text finding, and the
  spec set is essentially untested as a set.
- **Fix owed.** Either land the CL files and test dirs as cited, or re-scope the
  citations to the artifacts that exist (`pymtl3/o3/lsq_parent_cl.py` is v1, not
  v2; `pymtl3/o3/store_set_cl.py`;
  `pymtl3/o3-block-tests/LSQv2/test_w0_frozen_ports.py`) and mark the §6 test
  files as to-be-written rather than as existing guards. Land the parent's five
  tests first — they are the cheapest check on the highest-risk claims (census,
  frontiers, pending table) — or downgrade the §7 census from a verification
  claim to an explicit plan with owners and dates.

## 3. LOW findings

### N-62 (LOW) — The "accept-completion pop" is used but never defined
Parent §3.5, `commit_stores` rule 6 (retire walk vs drain pop): "this walk never
pops PSQ entries (that is the accept-completion pop)". The accept-completion pop
is named nowhere else in the Parent or PSQ files — no definition, no owner, no
cycle. PSQ §3.5's drain engine "issues for PSQ-resident entries only" and its
§3.1 replay-search section implies drain = issue + pop, but the term is never
pinned. State which edge performs the pop (accept edge, issue edge, or last-resp
edge) and reconcile with the "free lands at last resp" rule (N-55).

### N-63 (LOW) — "Settled" is used as a technical term but never defined
Parent §3.4 (retire_ready frontier): "an entry is settled (committed) once its
retire condition is determined" — but "determined" is the word being defined, so
the definition is circular. No §2.1 row for `settled` exists, yet the term carries
weight in four frontiers' settled-escape rules (see also N-74). Define it once in
Parent §2.1 (e.g. "a settled fact is one whose value no later event can change")
and list which facts are settled by which events.

### N-64 (LOW) — `state_pending_lq` indexing is never defined
Parent §3.7: the table is "keyed by `lrq_idx`", but the file never states whether
`state_pending_lq` is indexed by the load's own `lq_idx` or by the store's
`vsq_id` that a load is waiting on, and the replay_free point 8(i) does a
"reverse lookup — find the live record whose `amo_sq_phys_idx` equals `vsq_id`"
(N-23) — which only makes sense if the table is load-indexed. State the index
explicitly at §3.7's definition and at each use site.

### N-65 (LOW) — The `rdy` / `insert` handshake on `enq_alloc` is stated twice and the two statements disagree
VLQ §3.1 #2 says the caller "fires `rdy` only when the entry is accepted", while
§4.1/§4.2 describe the port as "the caller waits for `insert` to accept the
entry" — and §1.3's row says the parent fires `rdy` at the *dispatch* admission
edge, i.e. before the VLQ's own `free_count` check in §4.1. One interface cannot
be both an admission-edge signal and an insert-accept signal. State which edge
`rdy`/`insert` belongs to, and what happens when the VLQ's check fails after the
parent has already signalled admission.

### N-66 (LOW) — The two zero-cflow carve-outs are stated in different places and never reconciled
Block §0's `sq_empty` row and the VSQ §3.2 #1b retire-walk row describe the
zero-cflow placeholder exemption (vacuum — no store bytes, `retire_ready` does
not block on it) in different terms: Block says the placeholder "passes vacuously
at `sta_done`"; VSQ says it "is skipped by the walk and contributes nothing to
`retire_ready`". Both are probably the same rule, but a reader implementing the
walk from either file alone will build a different `canWB`/`retire_ready` for a
uop that has a placeholder *and* a real store in the same instruction. State the
rule once, in one place, and cite it from the other.

### N-67 (LOW) — The W-table is presented as 57 rows but the count is only verifiable by the missing census test
Parent §1.2b preamble: "the table holds 57 rows". The count is right only if the
reader counts the table themselves — and the guard that would check it
(`test_wrow_census.py`) does not exist (N-61), and one real call is missing from
the table anyway (N-56). Add a per-row id to the table (W1a…W38 with explicit
sub-row ids) so the count is checkable by eye, and number the rows in the text.

### N-68 (LOW) — VLQ §3.5 age modulus is written `2·VLQSize`, contradicting §1/§7
VLQ §3.5: "`is_not_before` is … instantiated here over **VLQ ids** (`2·VLQSize`):
wrap-aware cyclic half-range". §1/§7 define the id space as `2^(m-1)` with `m`
such that the modulus is 256 at VLQSize=120 — not 240. §3.5 is a superseded
pre-G-33 formula. Correct to 256 (and state `m`).

### N-69 (LOW) — VSQ §3.2 #1b retire gate counted as both three and four conjuncts
The retire gate is listed as three conjuncts in the §3.2 #1b walk ("`retired` bit
set ∧ `executed` ∧ `canWB`") and four in the §1.3 `retire_ready` row (adding
"`commit_stores` firing this cycle"). The fourth is the commit firing event, not
a per-entry test. State which list is normative and move the firing event out of
the per-entry conjuncts.

### N-70 (LOW) — PSQ uses "drained" in two senses
"Fully drained" in §3.5's free condition = `drained ∧ freed ∧ all resps arrived`,
but §3.8's frontier bullet uses "drained" for the frontier fact `sta_done ∧
(link list empty at accept-completion)`. Rename one (recommend `fully_drained`
for the §3.5 sense) — a reader implementing the `C_ST` wake from the §3.8 sense
would wake a load whose store's responses have not yet arrived.

### N-71 (LOW) — Extended positions are used as `entries[]` indices with no `mod` at use sites
VLQ §3.3/§3.5 and VSQ §3.2 walks use extended (wrap-aware, unbounded) positions
as array indices; the `mod` is stated once (§1: "positions are reduced mod
`VLQSize`/`VSQSize` at use") but no walk states which index it reads. State the
reduction at each walk's first use, or define the index type as already-reduced.

### N-72 (LOW) — Drain arbiter: a data-waiting thread may burn the shared issue slot
PSQ §3.5: the selected entry whose data has not arrived waits at the cursor and
does not move to a younger same-thread entry; the arbiter "skips only a thread
with nothing to drain" — a data-waiting thread arguably *has* something to drain,
so the single shared beat/cycle (`DcacheWritePorts` = 1) idles while a younger
entry's data is ready. State whether the arbiter skips data-waiting entries (and
loses the cursor) or holds the slot (and wastes the beat).

### N-73 (LOW) — `tlb_txn` table has two allocation sources with no stated arbitration
PSQ §1.1/§2/§3.9: the 16-slot table is allocated both by an initial STA translate
and by PSQ entry-driven re-issue. No priority, no starvation bound, no statement
of which source wins when both present in one cycle. State the arbitration (and
whether the re-issue path can be starved by STA bursts).

### N-74 (LOW) — The `retire_ready` settle update rule is asserted as a carrier, not specified as a fold rule
VSQ §3.2 #1a; PSQ §3.4/§3.8; Parent W20 names `uop_drained` as the missing
carrier. The spec says the settle update "rides" the drain pop / FREE/DEALLOC
edge, but never states the fold rule (which per-entry facts AND together, in what
order, with what latching). Specify it as a fold rule, not a carrier assertion —
see also N-63 on "settled".

### N-75 (LOW) — `vsq_free`'s `valid_entries` is undefined
VSQ §1.3: `vsq_free = VSQSize − valid_entries`; §3.3 step 2 says marked entries'
`allocated` bits still count against `vsq_free`, so `valid_entries` must include
marked-not-yet-freed entries — but no definition says so. Define `valid_entries`
(allocated ∧ ¬freed, including marked) at §1.3.

### N-76 (LOW) — VLQ `retired`-bit write covers dequeued positions, and the bit persists on freed slots until re-allocation
VLQ §3.5 item 1: on a successful watermark advance the pass "sets
`entries[i].retired` for every position in `(old watermark, retire_pos]`" — a
record-only write on entries that the same pass's item-2 assertion requires to be
dequeued by end of cycle. §2 row 77: cleared by `enq_alloc` at the admission
edge. So a freed slot carries `retired = True` until it is re-allocated, and the
spec never states which readers may consult `retired` or that they must check
`allocated` first (contrast the VSQ, where the walk reads the bit only on live
frontier entries). **Consolidation note:** slice 2's report cross-references an
"H-04" (VLQ retired-bit aliasing) in its L-04 discussion and open question Q6,
but no H-04 finding was in that slice's delivered list; this LOW is the verified
residue from the spec text — the write itself is ordered safely by §4.1 (scan
step 2, retire step 3, alloc step 5), so the stronger aliasing claim is *not*
asserted here. If a `retired` reader exists that does not check `allocated`, the
finding is HIGH; the spec should name the reader or delete the bit.

### N-77 (LOW) — RAW `store_addr_writeback` still carries `whole_line`, which nothing consumes
RAW §1.1 payload: "`(stores: [(tid, rob_idx, vsq_id, paddr(line), byte_present,
whole_line)] …)`". §3.3: "`whole_line` is no longer latched — `violation_match`
no longer consumes it" (Q-06). The CBO case is carried by the all-ones bitmap
(§3.3 P1). Same dead-field class the spec already struck elsewhere (`sq_alloc`,
`tlb_miss`, load-side `is_cbo_line?`). Delete the field or name a consumer.

### N-78 (LOW) — Deferred-fire timing overstated as exact N+4
§4: "A deferred cross-thread loser fires at **N+4**." §3.3 #5: the loser "is
presented to the output merge on its **next round-robin turn** … **when the
output is free on that cycle**" — if a new winner fires at N+4, the deferred
candidate waits. N+4 is the earliest, not the exact, fire time. Reword §4 to
"N+4 at the earliest."

### N-79 (LOW) — Multiple same-cycle RAR violations: presentation order unstated
RAR §3.4 gives each query its own `resp[slot].violation` with no oldest-select
among simultaneous violations (contrast RAW §3.3 #5, which merges to one nuke).
If two lanes' queries violate in one cycle, the LoadUnit/parent must pick an
order (oldest anchor's `flushAfter` covers the younger's window); no in-slice
statement says which fires first or that both are presented. State the rule or
cite the parent arbiter's same-class handling.

### N-80 (LOW) — PA width (50 bits) is implied, never declared
LQSupport §3.2: "the implied PA width is 50 bits (the RAR hash §3.1 already
covers bit 49), and **no Block parameter row is invented for it**." Both hashes
drop PA bits ≥ 50. Consequence is false positives only (deterministic keys never
miss), and realistic physical memory is far below 2⁵⁰, so this is documentation,
not a hazard — but the "rare hash collision" claim for kind 1 is only true if the
width holds. Declare the PA width in Block §2 (or state the 50-bit cap as an
architectural constraint).

### N-81 (LOW) — "Occupancy ≤ LRQSize by construction" contradicts the outliving-lifetime rule
RAR §0: "`RARSize` is a throughput knob (**occupancy ≤ `LRQSize` by construction**
…)". Same file, §14 G-4 bullet: "the registration **outlives its registrant's
completion** by construction … and is **not** freed by the LRQ entry's free." A
registration that outlives its LRQ entry cannot have its occupancy bounded *by
LRQ residency*; the true bound is in-flight loads (`VLQSize`). Numerically safe
at the stated tiers (VLQSize = LRQSize = 120 parity / 24 minimal; VLQSize <
LRQSize at the wider tiers per Block §2), so this is a justification defect, not
a sizing failure. Fix the justification to `VLQSize`.

### N-82 (LOW) — Per-request prealloc judgment formula unstated (RAW Nack; RAR `offset`)
RAW §3.1 #4 Nacks on the "FreeList prealloc judgment" and RAR §3.1 #4 on
"`¬free_list.can_allocate(offset)`", but neither states the per-request form: for
the registered prealloc window, req *j* needs window > `alloc_width` + *j*; for
RAR, `offset` is the req's intra-call index (derivable from the §1.1 table, not
stated at the call site). Derivable from the headroom principle, but an
implementer must derive it. State both forms.

### N-83 (LOW) — `size % freeWidth == 0` required without a reason
LQSupport §0/§1.1/§3.5 reproduce XS's `require(size % freeWidth == 0)`, but the
specified drain (lowest set bits, ascending index) does not need divisibility —
it is an XS banking artifact. An implementer changing a size (e.g. RARSize 96 →
100) trips a hard require for no stated reason. Either justify it (banked drain)
or drop it. (See also N-103 for the scope mismatch of the same invariant.)

### N-84 (LOW) — LRQ intra-pass free combining unstated
§4 orders squash frees at step (1) and s3 fate frees at step (2), but LQSupport
`free` is "1 call/cycle carrying a `size`-bit mask". The two steps' bits must be
OR'd into one call; the combine point is never stated. A literal implementation
could emit two `free` calls in one cycle. State the single combined mask.

### N-85 (LOW) — LoadUnit: the "shift-merge" for line-crossing loads is named but not specified
LoadUnit §3.6 #3 says the completed pair is merged by "shift-merge", but no
formula is given (which side's bytes are shifted by what, and where the
line-offset comes from — the head's `hold.frag0` carries only `{data}`, no
offset). The merge is the single completion of the pair, so a wrong shift is
silent wrong data. State the merge formula (head bytes at offset 0, high-side
bytes shifted by `64 − line_offset` bytes, or the equivalent) and the offset's
carrier.

### N-86 (LOW) — MergeBuffer: the faulted-preemption bound is stated for the wrong quantity
MergeBuffer §3.2 #6 says a faulted slot's preemption is bounded by "the number
of in-flight vector loads", but the queue that matters is `state_completion_q`
(whose bound is VLQSize, N-100-adjacent) — and a faulted slot holds its slot
until its fire, so the bound should be on slots, not on loads. Restate the bound
in slot terms and reconcile with the queue depth.

### N-87 (LOW) — LoadUnit: the epoch comparator is specified for the store side only
LoadUnit §3.10 defines the `xlate_epoch` comparator (load-side `stale` detection)
by reference to the StoreUnit's §3.1a comparator, but the store-side comparator
compares `translate_result.epoch` against a latched `xlate_epoch` per VSQ entry,
while the load side has no per-entry epoch latch named — the LRQ entry carries
`stale_epoch` (latched at `tlbi_inv`), which is a *level*, not an epoch. State
the load-side comparison explicitly (which two values, which direction) or name
the per-LRQ-entry epoch latch.

### N-88 (LOW) — StoreUnit: `n = 4` for the `tlb_txn` table is asserted, and a table-full retry holds STA s0 indefinitely with no fairness bound
StoreUnit §3.9 / PSQ §3.9: `TLBTxnN = 4` (Block §2.3) is asserted as the
sizing, with no derivation from the worst-case in-flight translate count (vector
store burst: up to 16 cflows, each potentially needing a re-translation). When
the table is full, the retry "holds STA s0" — no bound, no fairness rule, no
statement of what happens to a younger scalar STA behind it. State the derivation
(or raise the table), and bound the hold (e.g. retry is re-arbitrated each cycle
with the normal s0 arbitration, not a sticky hold).

### N-89 (LOW) — MergeBuffer: the return-beat bound is assumed, not derived
MergeBuffer §3.4 #2 assumes "one return beat per cycle per slot" as the arrival
rate, but the LoadUnit's D-cache response rate is 1 beat/cycle *shared* across
all slots (DcacheReadPorts = 3, one per LDU instance, not per slot). State the
shared rate and the per-slot worst case (a slot's beats can be delayed by other
slots' beats), or derive the per-slot bound from the LDU count.

### N-90 (LOW) — StoreUnit: the mid-run rollback pointer is never defined
StoreUnit §3.2 #3 (PSQ retry) says a Nacked cflow's retry "rolls back to the
mid-run pointer" — but no §2 row defines a mid-run pointer, no value is given
for it at the Nack, and the §4 intra-pass order does not list the rollback.
Define the pointer (which cflow index, set when, cleared when) or delete the
sentence.

### N-91 (LOW) — `elem_valid` naming collides with the per-element validity bit
MergeBuffer §2 uses `elem_valid` for the per-element byte-valid bitmap *and* for
the per-slot "element set is valid" flag in the same table. Rename one (recommend
`slot_elem_set_valid` for the flag) — a reader wiring the `vrf_partial_write`
mask from the wrong field writes the wrong lanes.

### N-92 (LOW) — Scalar park: the parked data is described as `VLEN`-wide in one place and `data`-only in another
StoreUnit §3.4 (park) says the parked entry holds "the full `VLEN`-wide data
beat", while §3.2 #1 (early-form `write_data`) says the park carries only "the
cflow's byte lanes". A scalar park holds at most 8 bytes (one line's worth); a
`VLEN`-wide hold is 16× the storage. State the parked width (one cflow's byte
lanes) and the sizing that follows.

### N-93 (LOW) — `exok = 0` effects are listed for the wrong stage
StoreUnit §3.2 #4 (SC resolution) lists the `exok = 0` effects (clear
`excl_in_flight`, drop the reservation) as s1 effects, but the resolution is
decided at s0 by `sc_eval` (§3.1a) and the s1 stage only *carries* the verdict.
Move the effects to the stage that decides them, or state that s1 re-derives
them from the latched verdict.

### N-94 (LOW) — Dead `data` field on the scalar load's `translate_req`
LoadUnit §1.2 `translate_req` row carries a `data` field on the scalar-load
request; no consumer is named, and the store-side `translate_req` (which does
need `data` for AMO old-value) is the only one that uses it. Either name the
load-side consumer or delete the field from the load form.

### N-95 (LOW) — StoreSet §3.1 #1 restates numbers the file itself says are owned elsewhere
StoreSet §3.1 #1 restates `MaxThreads`, `LoadInsertPorts`, and
`StoreInsertPorts` as if they were StoreSet parameters; Block §2 is their home.
Delete the restatement and cite Block §2 — the same class of drift that produced
N-07.

### N-96 (LOW) — StoreSet §1.1: the `ordered` bit on the load port is unexplained
StoreSet §1.1 `check_inst` args include `ordered` (from the load port), but no
§3 rule reads it and no §6 test asserts it. Either name the rule that consumes
it (e.g. an ordered-load bypass of the predictor) or delete it from the args.

### N-97 (LOW) — StoreSet §3.1 #5: `is_resp = True` on a check with no response is asserted without a consumer
"When `check_inst` finds no SSIT row, `is_resp` is True and `ssid` is 0" — but no
consumer of `is_resp` is named in the file, and the LoadUnit's §3.3 gate reads
`ssid`/`strict` only. Name the consumer or delete the field from the response.

### N-98 (LOW) — StoreSet §3.2 rule 3: the store's `vsq_id` sourcing is ambiguous
"`violation` resolves `store_pc` from `state_storeList[vsq_id].pc`" — but the
`violation` args are `(tid, store_vsq_id, load_pc)`, and §3.1 #3's `alloc_store`
row keys `storeList` by `vsq_id` while the §2 state table keys it by
`(tid, vsq_id)`. State the key explicitly at the call site (`(tid,
store_vsq_id)`), and what happens when the entry is gone (the file says "dropped"
in one place and "hard raise" in another — pick one).

### N-99 (LOW) — TestbenchInjection §4: the harness census is stale
§4's "harness census" counts 14 injection points; the file actually defines 15
(one was added in the 2026-11-08 re-audit conformance and the count was not
updated). Recount and re-date the census, or drop the literal count (same class
as N-104).

### N-100 (LOW) — `data_ready`: headline says `dataValid`-only, §3.8 gloss says `allValid`
PSQ §3.8 bullet: "`data_ready` = the oldest VSQ entry **(with store bytes)** that
is not yet (**`sta_done` ∧ fully `dataValid`**)" — then its own gloss: "i.e. some
PSQ-resident cflow of it is still missing data (**`allValid := addrValid ∧
dataValid`**)." §1.2: "`g-L11` — the FIFTH parent frontier `data_ready` folds this
structure's per-entry **`dataValid`** fact". Block §0's row agrees with the
`dataValid`-only reading. Live case: an early-STD data-only park entry
(`dataValid` true, `addrValid` false before STA). Under the headline, it passes
`data_ready` and a `C_FF` waiter wakes; under the gloss (`allValid`), it holds.
Correctness likely survives either way (forward query misses on `addrValid`; RAW
nuke catches the violation), but wake/spin timing and replay rate differ, and the
two readings are in the same bullet. Pick one: either the fold is `dataValid`-only
(delete the `allValid` gloss) or it is `allValid` (restate the headline and the
§1.2/`g-L11` rows). State the intended behaviour for the data-valid/
address-invalid park entry.

### N-101 (LOW) — VSQ §1.1 `enq_alloc` element tuple omits the SQ-Q18(a) per-element `tid`, and cites bare "W1", which does not exist
VSQ §1.1 — "`enq_alloc` | Dispatch router (W1) | `(tid, reqs: [(rob_idx,
uop_idx, nsLsElem, barrier, amo_op, force_virt, chunk_idx, dest_phys_reg)] ≤
StoreInsertPorts)`". The element tuple lacks the per-element `tid`. Parent
preamble SQ-Q18(a) — "every merged vec call in this table carries the owner
`tid` as the first field of each element tuple (outer `tid` retained as the
call's primary thread); each consumer asserts `element.tid == entry.tid`."
W1a — "`enq_alloc(tid, reqs: [(tid, rob_idx, uop_idx, nsLsElem, barrier, amo_op,
force_virt, chunk_idx, dest_phys_reg)] ≤ StoreInsertPorts)`". VLQ §1.1's
`enq_alloc` has it — "`(tid, reqs: [(tid, rob_idx, isvec, is_amo)] ≤
LoadInsertPorts)`" — matching W1b, so the VSQ row is the outlier. The VSQ row
also cites caller "Dispatch router (W1)" (and "(PSQ §1.1/§2/§3.0/§3.7; parent
W1)" in its notes), but Parent preamble states "there is NO bare `W1`; the W1
set is W1a–W1g" — the row is W1a (and `reserve_credits` is W1f). Fix: add `tid`
as the first field of each element tuple in VSQ §1.1's `enq_alloc` row; correct
the caller citations to W1a (and W1f for the `reserve_credits` cross-reference).

### N-102 (LOW) — `EpochW` has no numeric value anywhere in the set
Block §2 width table, `EpochW` row: "`EpochW` | config (`n`); **the numeric is
fixed by the configuration, not by ADR §20 G-20** | the field width of **`epoch`**,
carried by **both** `translate_req` and `translate_result` … The constraint the
chosen width must preserve: the counter is **monotone and never wraps**, so a
latched epoch can never alias a later one… — the CL model's counter is an
unbounded `int`, and an RTL instantiation picks `n` large enough for its own
TLBI rate". `epoch` rides a frozen external port pair and the TLBI stale-re-arm
logic depends on the counter never wrapping; a "configuration picks `n`" with no
value, no minimum, and no derivation (contrast `TLBTxnN = 4`, which the same
table does value) leaves the wire width unimplementable and the never-wrap
property unverifiable. It is declared, not hidden — but unlike §9's assumptions
register (which lists `L1_HIT_LAT`/`L2_HIT_LAT` as unvalued parameters), `EpochW`
is not carried in that register. Fix: state a value or a minimum derivation (e.g.
from the maximum TLBI rate × maximum in-flight lifetime), or add `EpochW` to the
§9 assumptions register as an owed derivation.

### N-103 (LOW) — `free_width` row states the `size % free_width == 0` constraint as LRQ-only; §2.6 states it as general
Block §2.3 `free_width` row: "`free_width` | 4 | **LRQ FreeList free DRAIN RATE**
… **Constrained by `LRQSize % free_width == 0`** (§2.6 — the reference's
`require(size % freeWidth == 0)` binds this structure's size). Declared **here**
because §2 is the one width home…; no sub-block spec re-states it." Block §2.6:
"`size % free_width == 0` — the GENERAL FreeList invariant … reproduced for
every FreeList instance: each FreeList's drain divides its pending-free mask
exactly, applying to all four consumers — RAR, RAW, LRQ and PSQ". Verified
arithmetic: 96/56/120/64 and minimal 24/12/24/16 are all ≡ 0 (mod 4). A reader of
§2.3 alone concludes the divisibility constraint binds only the LRQ instance; a
future retune of RAR/RAW/PSQ sizes could break the invariant while satisfying
the only constraint the width-home row states. Fix: reword the §2.3 row to
"constrained by `size % free_width == 0` for every FreeList instance (§2.6)".

### N-104 (LOW) — `ORBSize` occurrence count has drifted past the §8 note's "86"
Block §8 (W4-T16 note, 2026-11-08): "the 86 `ORBSize` occurrences across the set
are legitimate live-parameter uses (this over-reserve depth parameter, valued 16
= `PSQSize/4` at parity); no array references remain". A recount at HEAD gives
**87** occurrences. Trivial on its own — but the note is presented as a measured
census, and a drifted count means either a new live use landed after the note
(fine, but then the note is stale) or an array reference crept back (which the
note exists to exclude). One occurrence is unaccounted for either way. Fix:
recount and re-date the note, or drop the literal count and state the property
("every occurrence names the over-reserve depth parameter") instead.

## 4. Strongest points in the set

1. **Credit conservation is genuinely audited, not asserted.** PSQ §3.0's
   five-mutator exhaustive list, the M2 `vsq_id`-keyed pre-STA record, the G-1
   third branch quantified (`psLsElem_latched − k` / `nsLsElem_resv − k`: 1
   cross-line scalar / up to 15 maximal vector), zero-participation latches
   routed to the STA'd arm returning 0, admission-edge clears. The arithmetic
   closes — which is precisely why N-03 and N-53 are worth flagging: they are
   the two places the closed system has an unstated edge.
2. **The vacuity discipline (M1) is a real correctness achievement, stated
   consistently.** PRE-STA HOLDS, DRAINED LEAVES, EXCEPTING-AT-STA PASSES (PSQ
   §3.4, §3.8 five `sta_done` frontiers, settled escape §14 G-3 in the opposite
   direction). The five frontiers all carry `sta_done` with the zero-cflow
   placeholder carve-out (ADR §20 G-2) and the `has_exception`/NC
   vacuous-complete carve-out, agreed across PSQ §3.4/§3.8 and Block §0.
3. **The visibility-key rework (RAW §0/§3.1/§3.2, LRQ §3.2a) is the most
   carefully argued part of the set.** The R5 re-key closes a real
   missed-violation case (replay-freed stores), the subsumption argument
   (addr-unknown ⇒ no PSQ entry ⇒ same class as replay-freed) is stated in four
   places and applied uniformly to registration, release, and the `C_RAW` wake,
   and the release-vs-detection race is closed by an explicit mechanism
   (committed-frontier read) rather than asserted. The matched-delay argument
   (§4) plus the same-pass bypass (§20 G-36) together close the N/N+1/N windows
   with a test for each boundary.
4. **The age-key discipline is applied consistently and the hard cases are
   named.** RAR's `lq_idx` age key (H18) with the D-1=B sibling reasoning, RAW's
   `vsq_id` re-key (MC-13) forced by the PSQ's missing `rob_idx`/`pc`, and the
   unified instruction-granular squash boundary (G-38) are carried through
   registration, release, match, oldest-select, squash, and payloads without
   exception — including the explicit demotion of `rob_idx` to tie-break/anchor
   wherever it survives.
5. **The LRQ cause taxonomy and liveness case analysis.** Every one of the 9
   replay causes has an explicit wake with a poll-based backstop, the liveness
   argument in §3.8 is structured per-cause with the producer named, and the
   slot-recycling aliasing hazard is closed by named, testable echo bits
   (`echo_pending`, `tlb_echo_pending`, G-16) with the first-pass window
   explicitly covered (U-063). The stale re-arm (§3.6, G-10) correctly uses
   durable marks instead of level compares.
6. **The wiring census and the retire-vs-free split.** The 57-row W-table with
   its census guard, the `P0Slots` = 4 census agreeing across RAW/Block/PSQ, the
   `retire_ready` candidate set (live entries with store bytes only, zero-cflow
   placeholder excluded, settled escape on FREE/DEALLOC, walk reads pointer and
   ANDs its own `executed`), and the R4 retire-vs-free split stated identically
   in Block §0, Parent §3.3, VSQ §1.2/§3.2. The numeric census (sizes, ports,
   widths, credit bounds 80 ≥ 22 / 24 ≥ 22) verified consistent across the set.
7. **Mark-not-free (G-42) + echo-paced async free, applied uniformly and
   honestly.** The discipline is carried the same way in VLQ, VSQ, PSQ, and LRQ,
   and the residuals are candidly flagged rather than hidden (liveness owed,
   scan budget owed, derivations flagged for overrule).

## 5. Performance and hardware-cost suggestions

These are improvements, not findings — the spec does not claim them, and none is
required for correctness. Ordered by expected value.

### P-01 — Per-thread credit reserve (closes N-20)
Split `free_credits` into a per-thread floor (e.g. reserve `PSQSize/MaxThreads`
credits per thread, shared pool above it) or add a per-thread minimum grant
rate. Cost: one counter per thread and a two-term admission test. This is the
only way the multi-thread form becomes a claim rather than a latent starvation
case.

### P-02 — Share one frontier fold, don't run seven
PSQ §3.8's six frontiers (+ `resp_frontier`) are each a combinational prefix
fold over the PSQ entry set, recomputed every cycle, plus per-entry fact-vector
evaluation. Since all five data/addr frontiers fold the same per-entry ctrl bits
(`addrValid`, `dataValid`, `sta_done`, check-complete) with only the
candidate-set predicate differing, compute one ready bitmask per entry per cycle
and derive all frontiers from it with priority encoders, rather than seven
independent reductions. This is the single largest recurring-cost item in the
set and currently has no timing/area budget (N-18).

### P-03 — Widen drain to 2 beats/cycle (vector-store bottleneck)
`DcacheWritePorts` = 1 means a maximal vector store uop (16 cflows) takes 16
cycles to drain. Widen to 2 beats/cycle (second D-cache write port + wider
outstanding-beat table). The PSQ drain cursor, `uop_drained` vec form (≤
MaxThreads), and the tag pool (`DcacheWrTagW`) already speak in per-entry terms,
so the change is local to the drain engine — but it changes the §2.3
accepted-cost ruling, so it needs a ruling, not a silent retune.

### P-04 — Replace the pending-table reverse CAM with an indexed reverse map
Key a reverse map by `vsq_id` (one entry per live VSQ id, pointing at the pending
record) instead of the 120-entry associative reverse lookup in Parent §3.7
(N-23). Cost: one small table; saves a CAM on the replay path and makes the
uniqueness invariant structural.

### P-05 — Cap the VLQ dequeue scan at CommitWidth 8/cycle instead of 120-wide
Keep the pointer as resume state and scan ≤ 8 entries/cycle (XS's `CommitWidth`).
Cost: `ld_wb_ptr` lags up to ~15 cycles, delaying RAR release / LRQ `C_RAR`
unblock. Saves the 120-wide single-pass scan (PT14) — the largest single
combinational block in the load path.

### P-06 — `C_SMF` should wake on `data_ready`, not `visibility`
The blocking store's data is what the re-issue needs to forward; `data_ready`
passing `block_ref` implies the store is address-known (`sta_done`) *and*
data-valid, so the visibility half of the `drain ∨ visibility` wake only produces
a wasted round-trip (re-issue → forward miss → `C_FF` → wait → re-issue). Waiting
on `data_ready ∨ drain` saves one round-trip in the common data-lags-address
case. Tradeoff: none for correctness (the settled escape covers faulted stores,
and the drain disjunct is retained); the cost is a slightly later first wake when
data lags.

### P-07 — StoreSet: replace the direct-mapped SSIT with a small set-associative table, or add the owner check
The direct-mapped fold hash (N-48) makes cross-thread "independence" false under
collision. A 2-way set-associative SSIT (same entry count, one extra way bit)
removes the eviction class at ~1.5× the table area; alternatively the SSIT-owner
check on `check_inst` (the row's `tid` field already exists) makes collisions
safe at the cost of one compare per check.

### P-08 — Per-entry element set as a dedicated side field instead of VLEN-buffer tenancy
Per-entry element set as a dedicated side field (MaxFlowNum×ElemIdxW: 8 B at
VLEN=128, 48 B at VLEN=512 per entry; ~0.5–3 KB across 64 entries) removes the
tenancy inversion and its special cases (N-41's empty-set routing, the
zero-participation latches). Cost is storage, not logic.

### P-09 — Per-instance FreeList drain rates
`free_width` = 4 is one global drain rate, so a full LRQ squash burst (120
entries) takes 30 cycles to become reusable (LQSupport §3.5/§6, Block §7 §20
G-14). The `size % free_width == 0` invariant is per-instance, so the rate could
be set per instance (e.g. LRQ 8, RAR/RAW 4) to cut squash-recovery latency where
the structure is large, without touching the accept path. Needs a ruling (it
changes Block §2.3's single `free_width` row).

### P-10 — Give the vector load path its own translate slot
Block §2.3's `DTLBPorts` = 7 census counts the load side as `LoadPorts` = 3 with
the note that "one of [the 3 scalar instances] also serves the vector cflow
path" — i.e. a vector cflow steals a scalar load's translate slot in any cycle
both are active (see N-22). A dedicated vector-LDU translate edge (census 8)
would remove the interference; the cost is one DTLB port and the re-derivation
of `DTLBPorts`. Worth measuring before ruling — the current sharing is stated,
not accidental.

### P-11 — Share the RAR release port with an idle query lane; fold the LRQ wake poll into the selection scan
RAR pays `LoadPorts` + 1 full-table passes per cycle (4 × 96 hash compares at
parity). Release marking is registered and latency-tolerant (visible N+1 anyway),
so it can time-share an idle query lane instead of owning a dedicated 5th… 4th
read port — saving one 96-entry CAM read port. Same idea for RAW: the
deferred-fire site (site 3, ≤ 1/cycle, rare TLB-miss re-fires) could share P1
bandwidth with site 1 by staging one cycle, cutting the parallel P1 from 4-wide
to 3-wide at the cost of +1 cycle on an already-deferred path. And §3.2 evaluates
`blocking` per entry per cycle while §3.3 separately scans all 120 entries for
selection (plus the stale scan and squash scan): a single pass maintaining
per-cause ready bitmasks would cut the per-cycle table walks roughly in half in
hardware. Tradeoff: the ready masks are extra state (9 bits × 120 entries if
per-cause, or one ready bit + cause-derived class on selection), but strictly less
logic than repeated full scans.

### P-12 — Tighten the `rar_full` margin once N-25 is fixed
If whole-call admission is abandoned (per-request Nack + `C_RAR` wake), the `2 ×
LoadPorts` threshold is pure hysteresis; `LoadPorts + 1` (a maximal call plus one
slot headroom) admits the same calls with fewer spurious `C_RAR` replays.
Tradeoff: less hysteresis means a Nacked cflow may retry into a table that
refills immediately — bounded by the wake condition, which already requires
`¬rar_full`.

### P-13 — Eliminate the data-only park class
Hold STD data in the StoreUnit until STA computes cflows, deliver per-cflow.
Loses STD-before-STA flexibility, deletes an entry class + Nack path +
park-reuse routing + the four-event free rule. The data-only park is the source
of N-19's signalling gap and part of N-100's ambiguity; removing the class
removes both.

### P-14 — Forwarding CAM: compare line PA before the 64-bit bitmap
Gate the bitmap/age compare on a line-PA hit (power/area, not latency). Same
principle as P-11: the full 64-bit compare is the expensive half of every
forwarding query.

### P-15 — Reconsider `state_completion_q` depth
Block §2.2 sizes the MergeBuffer completion queue "one record per in-flight
vector load uop (VLQ-sized)" — 120 records at parity. Its population is bounded
by the number of in-flight vector load uops, each of which holds a MergeBuffer
slot until last writeback, i.e. by `MergeBufferSize` = 16. Sizing the queue at 16
instead of 120 removes ~7.5× of queue storage. (Verify against MergeBuffer §2:
the queue holds only records whose slot already freed at last writeback; if a
record can outlive its slot's successor occupying that slot, the bound is still
the in-flight-uop count, not VLQSize.)

## 6. Open questions (not resolvable from the spec text alone)

1. Does a squashed/deallocated store leave the visibility frontier's candidate
   set (PSQ §3.8)? Decides N-32 and the `C_RAW` liveness argument.
2. Can a load's data read precede its s2 registration — e.g. via an
   early-complete or s1 forwarding path in the LoadUnit? Decides whether N-27 is
   a documentation gap or a silent stale-data miss.
3. Is the 50-bit PA width architectural, or can the core emit PA bits ≥ 50?
   Decides whether N-80's hash aliasing is theoretical.
4. What is the StoreSet's maximum `mdp_wakeup` firings per cycle against
   `DependentBroadcastWidth`? The bundled-call claim ("every firing in one call,
   no waiter's hit lost") is unproven in-slice; the frontier poll backstops
   correctness, so this is a delayed-wake question only.
5. How does LoadUnit s0 arbitrate between `reissue_out` and fresh issues — can a
   replay storm starve fresh loads, or vice versa?
6. Does a forward-hit load still issue a D-cache PA read? Decides whether a
   completing pass can recycle an LRQ slot with an outstanding D-cache echo
   (N-36's complete-free half).
7. What counts as "PSQ-full" for the `psq_resv_ptr` retreat trigger
   (free-credits level? PSQ entry count? over-reserve threshold)? The retreat's
   *consequence* is stated; its trigger is delegated to PSQ §3.0/§3.1 without a
   definition.
8. `C_KILLED` (=8) wake/exit behaviour: the cause exists in the LRQ §0 cause
   set, but no wake row for it was isolated in this review; its exit behaviour
   (does a killed entry wake anything, or only free?) is unstated in the files
   compared.
9. ROB retire width (N-16): how many instructions can retire per cycle, and can
   one `commit_stores`/`commit_loads` call span multiple instructions?
10. AMO/SC non-coincidence proof home (N-15).
11. `tlb_txn` sizing: 16 slots shared by both threads/paths; expected in-flight
    translate count under a vector-store burst (N-88)?
12. `eorn` definition (N-17): what is summed into "outstanding reservations"?
13. Retire watermark jump bound: how many VLQ positions can one
    `pop_by_retire_pos` call cover (N-16, N-76)?
14. What exactly is Block §0's "ROB-published extended form" for `rob_idx`, and
    does `is_before` over it add anything beyond numeric compare (N-58)?
15. `write_data` per-cycle bound arithmetic: §3.1 bounds `write_data` at ≤
    `storeDataPorts + VStoreDataPorts` = 3 calls/cycle, and §2.3's Q-20(a)
    cross-line cap ("at most ONE cross-line scalar STD accept per cycle") is
    justified as "what keeps the ≤3 `write_data` calls/cycle bound reachable".
    But a cross-line scalar STD delivers 2 cflows = 2 per-cflow `write_data`
    calls from one accept, so the scalar ports alone can reach 3 (2+1) under the
    cap — leaving no room for the `VStoreDataPorts` = 1 vector call within the
    ≤3 bound. Does the cap arithmetic already include the vector call, or is the
    §3.1 bound 4 in the worst case?
16. `state_completion_q` depth bound (P-15): confirm from MergeBuffer §2 whether
    a completion record can exist without a live slot in a way that lets the
    queue exceed `MergeBufferSize` records.
17. Block §6.5's six barrier companions: §6.5 cites VSQ §3.6 without restating
    them; whether VSQ §3.6 carries all six companions (and only those six) was
    not verified as a closed join in this review.
18. `resp_frontier` definition details: beyond the barrier term (PSQ §3.8), no
    other file in the set restates it, so its full definition was not
    cross-checked.

## 7. Checked and found consistent (or suspected and dropped)

- **C_* wakes:** `C_MA` = `is_not_before(st_addr_ready, block_ref) ∨
  mdp_wakeup-hit ∨ sq_empty`; `C_ST` = `is_not_before(drain, sq_snap) ∨
  sq_empty`; `C_SMF` = `drain ∨ visibility`; `C_RAW` = `¬raw_full ∨
  is_not_before(visibility, sq_snap)`; `C_RAR` = `¬rar_full ∨ ¬is_after(lq_idx,
  ld_wb_ptr)` over `LQIdW`; `C_FF` = `is_not_before(data_ready, block_ref) ∨
  sq_empty`, drain disjunct dropped; `C_SO` = `rob_idx == rob_head`; `C_TM` =
  per-request `translate_result` pulse clearing `blocking`; `C_DM` born
  `blocking=False`, no wait. Agree across Block §0 I17, LRQ §3.2, RAW §3.1 #4,
  RAR §3.5.
- **Violation kinds:** `{raw_nuke, rar_flush_after, breaker}` consistent across
  RAR §0/§3.4 (older load preserved), RAW §1.3/§3.4 (squash from violating load
  inclusive), LRQ §3.9 (`breaker`, no StoreSet training), Block §0 I14.
- **Six frontiers + consumers:** names identical in Block §0, §3.6, Parent §3.4,
  VSQ §0/§1.3/§7. Split (I17/BLK-01) identical: `C_MA`→`st_addr_ready`;
  `C_ST`/AMO-DRAIN→`drain`; `C_SMF`→`drain ∨ visibility`; `C_RAW`/RAW
  registration→`visibility`; VSQ retire walk→`retire_ready`; `C_FF`→`data_ready
  ∨ sq_empty`; `resp_frontier`→CBO/barrier issue gates. `retire_ready` vs
  `visibility` deliberately NOT deduplicated, stated identically (Block §3.6;
  Parent §3.4).
- **`sta_done` conjuncts + carve-outs:** all five frontiers carry M1 `sta_done`
  (PSQ §3.8 home); zero-cflow placeholder carve-out (ADR §20 G-2) and
  `has_exception`/NC vacuous-complete carve-out agree across PSQ §3.4/§3.8 and
  Block §0. `sta_done` set at `write_addr` edge (PSQ-owned), cleared at admission
  edge; FREE/DEALLOC-clear rejected — Block §0, §2.6, VSQ §7.
- **`sq_empty`:** Block §3.6 and Parent §3.4 agree — two conjuncts: no live VSQ
  entry carrying store bytes AND no held barrier (`barrier ∧ ¬barrier_processed`
  at/after `drain`); PAR-5 barrier conjunct; U-F09 reading pinned (pre-STA store
  counts, zero-participation store reads `drained` and does not block).
- **Frontier barrier clause:** PSQ §3.8 `drain` bullet (FENCE-kind waits for
  `barrier_processed` AND `resp_frontier` past it; aq-anchor waits for
  `barrier_processed` alone) matches Block §0 `visibility` row's kind-gated term;
  Block §0 designates PSQ §3.8 as definition home. No contradiction.
- **RAR lifetime ownership:** registration born at s2 `alloc_and_query`, freed
  only by RAR's own law (`deq_not_block` / squash / revoke), never by LRQ free;
  association carried by RAR `entries[i].lrq_idx` — agreed across RAR §0/§2/§3.3
  and LRQ §0/§2/§3.1.
- **RAW registration key:** keyed on `visibility_frontier` (ADR §13 R5),
  subsuming addr-ready; `st_addr_ready_frontier` retained as diagnostic read only
  (RAW §1.4). P0 age operand re-keyed `rob_idx → vsq_id`; `nuke_out` store
  operand is `store_vsq_id` (RAW §3.3).
- **P0Slots census = 4:** `(storeAddrPorts + VStoreAddrPorts) +
  DeferredFirePorts`, agreeing across RAW §1.1/§2/§3.3, Block §2.3, PSQ §3.9;
  site 1 (incl. replay re-fire, sharing STA budget) + site 3 deferred; site 2
  promotion struck with the ORB. `DependentBroadcastWidth` = same formula = 4 =
  `P0Slots` (Block §2.3).
- **FreeList widths:** RAR/RAW `alloc_width=LoadPorts`; LRQ
  `alloc_width=MaxFlowNum`; PSQ declared `MaxFlowNum` as over-wide safe bound
  with actual aggregated `do_allocate` count ≤3/cycle (LQSupport §1.1/§3.5, PSQ
  §3.1 U-F04); `free` accepts full `size`-bit mask in one call, drain ≤
  `free_width=4`/cycle (FL-2 per drained slot); `size % free_width == 0` holds
  for 96/56/120/64.
- **Match keys:** RAR 16-bit hash (low 6 bits dropped, XOR folds) vs RAW 24-bit
  folded key (`[23:2]=paddr[27:6] XOR paddr[49:28]`, `[1:0]=paddr[5:4]`) vs mask
  CAM `BytePresentW=64`; `num_w_delay` RAR 1, RAW 2 (Block §2.3). No site
  compares a RAR hash against a RAW key.
- **No live ORB dependence:** only the surviving `ORBSize` over-reserve depth
  parameter (16 parity / 8 minimal), `PSQCredits` init `PSQSize + ORBSize`, and
  struck-history mentions — all marked deleted per ADR 0058 (LQSupport
  §1.1a/§5, RAR §0, RAW §0/§3.3/§6, LRQ §3.2/§3.2a, PSQ §3.6).
- **Numeric census:** `VLQSize` 120/24, `VSQSize` 128/32, `PSQSize` 64/16,
  `LRQSize` 120/24, `RARSize` 96/24, `RAWSize` 56/12, `MergeBufferSize` 16/8,
  `VStdEntries` 8/8, `ORBSize` 16 (`PSQSize/4`) / 8 (`PSQSize/2`, §20 G-46
  minimal override), `NSQSize = MaxThreads × VSQSize` = 128/32, `MaxFlowNum =
  VLEN/8` = 16, `uopNum_max` 8 — agree with Block §2 everywhere; no second
  definition found. `PSQCredits` init 80 parity / 24 minimal; per-uop bound `≥
  MaxFlowNum`; dispatch-bundle bound `≥ MaxFlowNum + 2·(StoreInsertPorts−1)` =
  22, holds at both tiers (80 ≥ 22, 24 ≥ 22). `DTLBPorts` = 3+2+1+1 = 7;
  `LoadInsertPorts`/`StoreInsertPorts` 4/4 global totals; `LoadPorts` 3,
  `storeAddrPorts` 2, `storeDataPorts` 2, `VLoadPorts` 1, `VStoreAddrPorts` 1,
  `VStoreDataPorts` 1, `DcacheReadPorts` 3, `DcacheWritePorts` 1,
  `DeferredFirePorts` 1, `free_width` 4. Widths: `VSQIdW` = 9, `LQIdW` = 9,
  `PsIdxW` = 6, `RarIdxW` = 7, `RawIdxW` = 6, `ReqTagW` = 9, `NsLsElemW` = 5 at
  parity. Safe distance 2^8 = 256 vs live windows 128 (VSQ) / 120 (VLQ).
- **Vector ports:** `execute_vec_load`/`execute_vec_store` payloads incl.
  `uop_idx`, shape `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx,
  ordered, idx_eew)`, `cluster_id`/`iq_local_id`; load adds `old_vd`/`mb_index`/
  `lq_idx`. Bounds: load `VLoadPorts`/cycle, store `VStoreAddrPorts`/cycle,
  accept ≤ `VLoadPorts` shared, no `+1` (Block §2.3 L10; VectorLSQ §4/§8 #6).
- **Cflow counts:** scalar load 1 (2 line-crossing); scalar store `nsLsElem` = 2 /
  `psLsElem` 1-or-2; vector cflows ≤ `nsLsElem` ≤ `MaxFlowNum`; `FlowIssueRate` =
  1/cycle/pipeline; bank-conflict split + line-membership coalescing on both
  STA/LDU. Scalar-store credit split closes on the five-term counter for aligned
  (−2/+1/+1) and crossing (−2/0/+1/+1).
- **`write_addr` / `write_data`:** per-cflow, one slot per call, bound
  `storeAddrPorts + VStoreAddrPorts`, release `nsLsElem − psLsElem` once on first
  (batched) / marked (streaming) call (Block §2.1/§2.3; StoreUnit §1.2/§3.2 #1a).
  `write_data(tid, form, entry_id, byte_lanes, data)`, extras trailing.
- **`create_vec_load`:** `(seqnum, tid, dest_vec_reg, data, squashed=False,
  fault_info=None, vl_new=None)`, ONE per uop, signal-only (`data` don't-care),
  fired by MergeBuffer only — never by LoadUnit on the vector path.
- **StoreSet calls:** `mark_store_addr_ready(tid, vsq_id)` per-uop (never
  per-cflow), `mdp_wakeup(tid, vsq_ids)` bundled, total ≤
  `DependentBroadcastWidth` = 4. `violation(tid, store_vsq_id, load_pc)`, once
  per presented payload, `store_pc` resolved from
  `state_storeList[vsq_id].pc`, dropped if entry gone. Strict set rule D4+D5. SC
  three-term verdict, `sc_eval` polled on local `sc_rec.valid ∧
  sc_rec.addr_valid`.
- **`translate_req` / `translate_result`:** 8-field response `(tag, paddr, fault,
  l1_hit, l1_data, memory_type, epoch, tlb_hint)`; `cmd ∈ {ld, st, atom_w}`;
  `tlb_hint` load-side = `lrq_idx`, store-side = `tlb_txn` slot id from
  `alloc_tlb_txn`; `cflow_hint := lrq_idx`, echoed on `LoadDCacheResp`, s3
  attribution by `cflow_hint` match, never `(idx, is_frag1)` alone.
- **`is_frag1`:** load-only fragment selector, sole setter the scalar
  line-crossing high-side cflow; store side always `0`, no line index anywhere.
- **Terminology:** `uop_id` load `(lq_idx, uop_idx)` vs store `(vsq_id,
  uop_idx)`; `rob_idx` never uop-unique. `vl_eff` slot-local (MB §2).
  `has_exec_context` single flag, `has_mask` DELETED. `sq_snap` (pre-own-reserve)
  vs `vsq_snap` (post-dispatch, U-001). `bank_map` vs `BytePresentW`: `bank_map`
  is the per-byte bank-address key set carried on beats/`write_addr`.
- **Lifecycle ownership:** VSQ `enq_alloc`: parent dispatch router (W1a), single
  caller; per-occupancy fields written/cleared at admission carve, never at free
  (§20 G-23). VSQ FREE/DEALLOC: VSQ-internal, triggers (a) `uop_drained`, (b)
  retire edge for no-link-list placeholders, (c) cancel-marked async physical
  free paced by echo-drop; `state_dealloc_ptr ≤ state_retire_ptr` for every
  class. Retire (`set_can_wb`, entry stays `allocated`) vs free are two events
  (R4), stated identically in Block §0, Parent §3.3, VSQ §1.2/§3.2. VLQ `pop`:
  §3.3 dequeue scan owns the physical free; `pop_by_retire_pos` owns only the
  retire watermark. VLQ `mark_committed`: parent via W5, single caller. NSQ
  promotion: parent only (W2, Parent §3.6 rules 0–6); one grant/cycle;
  `psq_resv_ptr` advances past exactly the granted head; entries release when
  `psq_cmt_ptr` passes them. `PSQCredits`: exactly one storage site — PSQ
  `free_credits` FF; parent holds no credit FF; five mutators named (PSQ §3.0).
  Cancel return computed by PSQ; `redirect_clean` carries no `credit_return`.
  `set_can_wb`: sole setter is the VSQ retire walk. `executed`: set only by
  `set_executed` (StoreUnit sole producer, W19, ≤ 5/cycle). VectorLSQ record
  table eliminated → IQ entry is the record; LRQ entry born at
  `generation_alloc`, s3 `enqueue` fate-only. MB slot allocated at dispatch with
  VLQ entry; clean completion releases slot at last writeback into
  `state_completion_q`, faulted slot held until its fire. VStd keyed
  `(tid, vsq_id, uop_idx)`; element→cflow map built by StoreUnit STA, housed per
  PSQ entry.
- **Liveness (stated, no circular wait found):** admission conjunction evaluated
  in program order against running `avail` (Block §0 I1; Parent §3.1 #2); STA
  consumes the dispatch-time reservation, not fresh credits, so
  admission→credits→drain→`canWB`→`retire_ready`→STA is not a cycle. Credits
  return via drain frees, squash increment, STA release, replay-free. NSQ
  promotion: head-priority post-take term, one grant/cycle, round-robin across
  per-tid heads with work-conserving skip-empty. Commit-gate release stated
  (resident older entries drain while the gate holds; PSQ-owned search/self-replay
  covers the remainder). §20 G-48 hold release via `lq_free_edge` (LRQ §3.5).
  LRQ-full stall: `generation_hold` polls one global `free_count`; held
  generator blocks no wake producer; in-flight cflows complete independently.
  Cross-thread starvation explicitly NOT claimed (global first-come pool, no
  per-thread reserve; latent at MaxThreads=1).
- **`memoryType`:** 5 values (`b000` cacheable, `b001` memoryPbmtNc, `b010`
  memoryPbmtIo, `b101` devicePbmtNc, `b111` deviceIo; `b011`/`b100`/`b110`
  RESERVED), `classify(paddr, pbmt)` PMA+PBMT, probe fires regardless, per-line
  types on cross-line pairs.
- **Block §4 map vs wiring:** all 15 §4 children appear as wiring callees except
  TestbenchInjection (harness, not wired, as expected) and LQSupport (shared
  parts used directly by children, not parent-routed). No child in the wiring
  table is missing from §4.
- **Suspected, resolved in-slice (dropped):** RAR release at N−2 vs allocation at
  N is benign (line left before the load read it; refilled data or miss-park).
  RAW release-vs-P1 race is closed (committed-frontier read; P1 `allocated[i]`
  re-check Q-32(a) ordered after the release evaluation). `tlb_hint_id` aliasing
  across replays is closed for the squash path (G-16 hold, at-most-one-outstanding-
  walk); only the `replay_kill` scope remains open (N-36). `C_SMF` waking on
  visibility before data is ready is coherent as a two-phase wait (moved to P-06
  rather than a finding). `uop_drained` ≤ MaxThreads vs drain completion rate is
  resolved (DcacheWritePorts=1, Parent W20 ≤1 per per-thread cursor). PSQ census
  "16 vs 22" is resolved (per-uop vs bundle bound). Two senses of "drained" are
  resolved in-text (kept as N-70 for the shared name). VSQ retired-bit aliasing
  is not present (VSQ walk sets the bit only on live frontier entries) — contrast
  N-76 for the VLQ. Forwarding word-term precision: no issue — byte-granular
  64-bit bitmap, single-entry youngest match, no merging; partial cover yields
  incomplete/`C_SMF`. Five-fire `set_executed` vs 4-fire `mdp_wakeup` maximum:
  different callees (only the two scalar STA hits are `mark_store_addr_ready`
  firings). `vl_eff` is defined (MergeBuffer §2). MergeBuffer §8 #10 "no
  pending-fire queue" vs SQ-Q24 queue: the tombstone records the supersession.
  `has_stale` scope asymmetry (LoadUnit OR of pass + LRQ marks vs StoreUnit
  passes-only) is stated as designed. `execute_vec_store ≤ VStoreAddrPorts` vs
  `accept_vec_uop ≤ VLoadPorts`: different stages, both stated. `seqnum`
  upstream leg: MergeBuffer §8 #6 records it as a residual; VectorLSQ §1.2 now
  carries `seqnum` on the `alloc_slot` row. DTLBPorts load-side sharing is stated
  (see P-10 for the perf question, not a correctness one). `ORBSize` occurrences
  are legitimate parameter uses (87 at HEAD; see N-104 for the count drift). No
  circular wait through the visibility/drain chain: visibility's resident-and-
  check-complete arm does not need drain (drain is an alternative arm); `C_ST`/
  head-gate drain waits terminate at STA + RAW-check completion, not on LRQ
  progress.

## 8. Consolidation notes

- **Verification.** The consolidation re-verified the HIGH findings against the
  current spec text by direct grep/read at HEAD `a0f675c717`: N-01 (pointer
  advance rule, admission text), N-02 (Block §8 register, PSQ §3.5/§3.6 "owed"
  statements), N-03 (`reserve_credits` ≤ 2 pairs/call), N-04 ("both arms" phrase
  counts 4/5/3 across VLQ/VSQ/PSQ), N-05 (Candidates predicate, §3.6
  "selection class of its own", §6 test row), N-06 (widening/narrowing second
  half verbatim + `vstart·SEW/EEW` mapping), N-07 (both admission forms
  verbatim), N-08 (WHOLE row, chunk-offset paragraph), N-09 ("no second hold
  slot", `hold.frag0` head-only), N-10 ("First-arrival clear" heading vs "on
  each arrival" body). MEDIUM/LOW findings carry the slices' own verification;
  where a slice's quote could not be re-checked in the consolidation pass, the
  finding is reported with its location so it can be checked directly. One
  slice-2 cross-reference could not be recovered: its report mentions an "H-04"
  (VLQ retired-bit aliasing) in its L-04 discussion and open question Q6, but no
  H-04 finding was in its delivered list. The consolidation did **not** invent
  it; the verified residue is N-76. If the H-04 claim exists in a slice working
  file, it should be re-delivered as a separate finding rather than folded in
  here.
- **What was not verified.** No CL exists to check against (`pymtl3/o3/lsq_v2/`
  does not exist, N-61), so no finding asserts a spec/CL mismatch; the one
  CL-checked claim from the prior review cycle (L-05, StoreSet violation
  transport vs `store_set_cl.py:268`) is not re-asserted here. No tests were run
  (1 of ~251 named test files exists). The two rulings still awaiting the user
  from the L2 TAGE thread (S16/S17, corrected T-02 law + R-1 checkpoint) are
  unrelated to this review and were not touched.
- **Relation to the 2026-11-08 review.** This review is against the post-grill
  spec text at `a0f675c717` (grill rulings Q-01..Q-61 landed in `e015981e40`).
  Several 2026-11-08 HIGHs are superseded by the grill (e.g. L-01 RAW word-term
  false negative is closed by the byte-granular bitmap; L-12 W-row census is now
  57, verified; L-13 `link_head` never advanced by drain pop is now the N-11
  first-vs-last contradiction rather than a missing advance). Findings that
  survive the grill in recognisable form: the g-21/post-ORB liveness proof owed
  (L-02 → N-02), the cancel-return double payment (L-04 → N-53), the
  misaligned-merge replay breakage (L-10 → N-09), the W-row census (L-12 →
  N-56/N-61), the VectorLSQ uopNum/addressing errors (L-15/L-16 → N-06/N-08).
  The prior review's remaining soft spot (verdict line grouping L-01, L-06, and
  the L-04 wedge's data path) does not carry over; this review's verdict line
  groups only the findings in §1.
- **File state.** This report is written to the review folder as the deliverable
  the user asked for. It is untracked and uncommitted; no commit or push is to
  happen without the user's explicit go-ahead.
