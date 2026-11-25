# LSQv2 Specification — Comprehensive Independent Review

**Date:** 2026-11-24
**Scope:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2*` — all 15 files, 5,293 lines:
`LSQv2_Block_Spec.md`, `LSQv2_LSQParentCL_SubBlock_Spec.md`,
`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`, `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`,
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`, `LSQv2_LoadUnit_SubBlock_Spec.md`,
`LSQv2_StoreUnit_SubBlock_Spec.md`, `LSQv2_LQSupport_SubBlock_Spec.md`,
`LSQv2_LoadQueueRAR_SubBlock_Spec.md`, `LSQv2_LoadQueueRAW_SubBlock_Spec.md`,
`LSQv2_LoadQueueReplay_SubBlock_Spec.md`, `LSQv2_MergeBuffer_SubBlock_Spec.md`,
`LSQv2_VectorLSQ_SubBlock_Spec.md`, `LSQv2_StoreSetCL_SubBlock_Spec.md`,
`LSQv2_TestbenchInjection_Spec.md`.
**Tree state reviewed:** HEAD `357863a99e` (in sync with `origin/pycpu`), i.e. including the
2026-11-24 static-partition landing for ROB / VSQ / VLQ / storeList.
**Independence:** No other reviewer's report was read. Nothing under `docs/reviews/` was
opened for this review. All findings below are derived from the 15 spec files themselves;
neighbour specs (ROB, Commit, IQ, L1D, PL2) and ADR 0043/0058 were used only as cited
from inside the LSQv2 files, not as independent sources.
**Questions asked:** Is the set consistent, clear, self-contained and logically coherent?
Is the architecture functionally correct? Is it hardware-implementation friendly?
What would improve performance and hardware cost?

---

## 1. Executive verdict

**The architecture is sound in its core ideas and, in places, proof-grade — but the spec
set as written is not yet implementable without further rulings, is not self-contained,
and is not yet hardware-costed.**

The central design decisions are good ones and are argued, not merely asserted:
per-uop virtual queues (VSQ/VLQ) over a free-list physical store queue with credit
metering; the ORB's replacement by replay (ADR 0058) with a written post-ORB liveness
proof; the `sta_done` conjunct systematically closing the vacuous-truth hole in every
ordering frontier; uniform mark-and-drain squash (ADR §20 G-42); clear-at-admission
(I20); the serial-number age law defined exactly once; per-cflow partial writeback
replacing the MergeBuffer gather (ADR §20 G-35); and memory-dependence prediction whose
every failure mode is correctly quarantined as performance-only behind the RAW/RAR
backstop. A reviewer looking for a fundamentally wrong architecture will not find one.

What the reviewer does find is:

| Dimension | Verdict |
|---|---|
| Consistency | **Fail at the margins that matter.** 9 blocker-class contradictions/gaps (§3), most of them one file stating the opposite of another — or of its own test table. Almost all are residue of superseded rulings surviving next to their replacements. |
| Clarity | **Weak for a new implementer, strong for an insider.** Normative content is carried inside struck-text archaeology; the live rule is often a subordinate clause in a paragraph whose main clause is struck. |
| Self-containedness | **No.** Operative rules are distributed over ~20 ADR sections and ~11 sibling specs; external-section references run to 172–255 per file in the unit specs. Several chases are circular. |
| Logical coherence | **Mostly yes.** The invariant system (I1–I20, frontiers, credit conservation PT01, liveness L1–L5) is internally coherent where it is stated once. Incoherence appears where a rule is restated — restatements drift. |
| Functional correctness | **Conditionally yes.** No flaw was found in the headline mechanisms. Four blockers each describe a concrete lost-wake, missed-violation, phantom-completion or wrong-completion machine state reachable from the text as written (§3.2). Until those close, "correct" is a property of the intended design, not of the written spec. |
| HW friendliness | **Mixed.** The CL model is honest that its single-pass shapes are modelling conveniences, but the two most timing-critical structures (frontier folds, RAW/RAR CAM match+select) have no costed RTL form, one derivation is explicitly still owed, and several CL artefacts (age matrix, `storeList` CAM, Instruction-object holders, rank-LRU) would be actively harmful if carried into RTL literally. |
| Verification readiness | **Not ready.** By the set's own census (Block §7), 279 distinct test files are named and exactly 2 exist on disk; invariant I8 is PENDING. Every proof in the set is currently backed by prose only. |

**Bottom line / recommendation:** Do not start RTL from this text, and do not treat the
CL implementation as a transcription task yet. Do, in order: (1) fix the 9 blockers —
all are small, local edits, none requires a new mechanism; (2) do the clean-reading
editorial pass (§7, R2) — it is the root cause of most blockers; (3) land the first
tranche of conservation/liveness/frontier tests so the proofs gain a regression net;
(4) commission the two owed HW derivations (frontier fold, CAM match/select) before
any timing claim is made externally. The design deserves that work: the hard problems
have been solved on paper; what remains is making the paper say exactly one thing.

**Finding counts:** 9 Blockers, ~30 Majors, ~25 Minors, ~8 Nits, 6 verification gaps.
Severity: *Blocker* = cannot be implemented as written, or a reachable wrong-result /
wedge state; *Major* = correctness risk needing a ruling, or a large uncosted HW/perf
effect; *Minor* = localised ambiguity or cost; *Nit* = editorial.

---

## 2. What is strong (keep, and do not re-litigate)

1. **Credit conservation is proved, not asserted (PSQ §3.0, PT01).** Exactly five
   mutators of the single-owner `free_credits` counter, with a case-split proof that
   covers the subtle branches: partial-run cancel residuals in both forms
   (`psLsElem_latched − k` vs `nsLsElem_resv − k`, Q-34(A1)), the zero-participation
   coalesce-edge release, and the data-only park holding *no* credit (§14 G-9) — with
   the former over-return explicitly identified and deleted.
2. **The vacuous-truth class is hunted systematically.** A pre-STA store has zero
   cflows, so every "all cflows …" universal reads true; the `sta_done` conjunct
   (ADR §20 M1) closes this in both retire facts and all five cflow-universe frontiers,
   and PSQ §3.4/§3.8 keep PRE-STA HOLDS / DRAINED LEAVES / EXCEPTING-AT-STA PASSES
   explicitly distinct, with the settled escape (§14 G-3 amendment) preventing the
   opposite wedge. The same discipline covers zero-participation stores and loads on
   both sides (PSQ §3.8; MergeBuffer §3.2 #1; StoreSet §3.3).
3. **Post-ORB liveness is proved with the hard case mechanised (PSQ §3.6, L1–L5).**
   Induction on program order, a lexicographic measure, an exhaustive five-case holder
   enumeration, exactly one named environment premise (finite D-Cache accept/response).
   The same-instruction fill case that waiting alone cannot dissolve got a real
   mechanism — the head grant (VSQ §3.2 #1b) — with eligibility stated once.
   `g-21 data_ready` carries the full-arrival conjunct and is discharged.
4. **Squash is uniform (G-42).** One-cycle parallel mark = logical death; asynchronous
   physical free; credits move with slots, never with the mark; forward-only allocation,
   no pointer rollback — applied identically across VSQ, PSQ, VLQ, MergeBuffer,
   StoreSet (non-conserved predictor effects fire at the mark) and the parent fan-out.
5. **Age-key discipline is rigorous.** One definition of `is_before/is_not_before/
   is_after` (Block §0), the incorrect quadrant form struck with its measured failure
   rate, slot-index vs age-key widths split (`SQIdxW`/`VSQIdW`, `LQIdxW`/`LQIdW`) with
   the +2 extension justified, and the liveness gate — never compare a stale target,
   resolve instead — stated at the definition and at each consumer.
6. **Load-pipeline decision discipline (LoadUnit §3.4).** Priority-ordered decision
   table, exactly one fate per pass, a total cause-arbitration order, and exceptions
   *derived* (the RAR-response `C_TM` exception, Q-08) rather than asserted.
7. **Identity-outlives-kill is mechanised (G-16/G-48).** LRQ echo bits with set/clear
   ports placed so a same-cycle set is visible to the free evaluation; the StoreUnit's
   `tlb_txn` table with the same hold; a negative-control test whose control case
   "must alias and fail". Split-load partial writeback's data path (LoadUnit §3.6 #4)
   and the AMO empty-window proof (§3.9) are worked to the same standard.
8. **First-fault vector semantics are unusually complete** — min-across-beats
   derivation, `e_first` vs per-uop-first distinction, truncating-uop-only `vl_new`,
   and the already-completed-sibling hole (U-012) found and closed in intent.
9. **StoreSet is the best-argued file.** Invariant §2 #1 with three named clear edges
   plus resurrect, identity guards (not execution-state gates) on every clear, the
   `storeList` uniqueness invariant stated *together with* the proof it is false
   without `free_store`, and the strict set rule (D4+D5) reading OLD slot contents
   before the merge rewrite — a subtle bug avoided and documented. The static-partition
   `storeList` capacity proof (live records ≤ live VSQ entries ≤ slice depth) is clean.
10. **Honesty about its own gaps.** Block §7's census recounts itself and admits the
    test gap (§6, G-3); open-item registers are tombstones with ruling, date and
    replacement site. The gaps in this report were largely *measurable* because the
    spec measures itself.

---

## 3. Blockers — must fix before implementation

### 3.1 Cross-file contradictions (implementer builds the wrong machine)

**B-1. Cross-line scalar store: link-head order is stated oppositely in two files.**
PSQ §3.5/§4/§6 (Q-11 prepend: every `write_addr` call makes its entry the new head, so
the *high-line* cflow is the link head and drains first) vs Parent §5 ("linked so the
low line is the head"). Head identity is load-bearing: PSQ §3.2's partial-chain park
splits at the head entry's boundary, and drain order interacts with ordered-uop
deferral. *Fix:* correct Parent §5 to the Q-11 form; add a census check term for
"link head" statements.

**B-2. PSQ §6 test obligation contradicts the normative §3.9 retry-fault rule.**
§3.9 strikes the element clip (Q-17): no cflow of a faulting uop ever drains; the uop
never retires and is freed by the trap squash. §6 `test_stale_nack.py` still obliges
exactly the struck behaviour (clip `bank_map`/`byte_present` to elements `< elem`,
"then the uop retires and no-op-pops"). A TDD implementer writing this test red-first
reintroduces the abolished mechanism. Block §7 was updated to the Q-17 form; PSQ §6
was not. *Fix:* rewrite the test row to the §3.9 form.

**B-3. TestbenchInjection §0/§3 states the superseded "last sibling" IQ-entry lifetime.**
TB §0 and §3 assert the vector IQ entry's lifetime ends "on the instruction's last
sibling's accept"; VectorLSQ §3.2 #4 / §2 (2026-11-22) dissolved that rule — each
uop's residence ends at *its own* accept. A test written from the harness spec asserts
the wrong edge. *Fix:* strike both "last sibling" phrases; cite the per-uop form.

**B-4. RAW §6's negative bypass test contradicts §4's matched-delay proof.**
§4's arithmetic (register at N, store writeback at N+1, CAM visible exactly at the
P1 read, N+2) shifted by one cycle — register at N−1, store at N — detects, and is a
real violation shape; §6 `test_same_cycle_bypass.py` asserts that same configuration
*misses*. Either the test encodes a genuine 1-cycle detection hole or §4's keystone
case is broken. *Fix:* decide which is normative, fix the other, and put
register-at-N−1 / store-at-N in `test_detection_pipeline.py`.

### 3.2 Reachable wrong-result / wedge states

**B-5. Split-load completion bookkeeping is per-instance, uncleared on kill, unkeyed
(LoadUnit §2/§3.6).** `hold.done[2]` lives on the pipeline *instance*, its only clear
edge is the pair's completion, and it is not keyed to the uop — while its two sibling
structures (`state_split_dest`, the early-fired record) were both re-based to per-uop
`(tid, lq_idx)` keys. Consequences, all reachable under U-005(d)'s independent-cflow
halves: halves re-issued onto different instances never observe `done == 11` in one
place (uop never completes); kill-after-first-half leaves a stale bit that a later
pair on that instance inherits (single completion fires with one half's bytes in the
RF); two pairs time-sharing an instance cross-set each other's bits. *Fix:* move
`hold.done` into the per-uop record beside `state_split_dest`, with clear edges at
pair completion *and* uop kill; add the two §6 tests (kill-then-new-pair on the same
instance; halves on different instances).

**B-6. LRQ `C_TM` wake is a pulse with no latch (LRQ §3.2/§2).** Every other replay
cause wakes on a pollable level; `C_TM` wakes on a one-cycle pulse matched against a
hint that is `None` until the very s3 enqueue that creates the wait. A TLB walk
answering in the s1→s3 window pulses while no entry carries the hint; the entry is
then born `blocking` waiting for a pulse that already fired. No pending-result latch
or poll backstop is declared. The entry is never selectable; at the ROB head this
wedges. *Fix:* a per-entry `tlb_answered` level latch (settable from birth, since the
hint is the entry's own `lrq_idx`), `blocking` initialised to `¬tlb_answered`; add
the walk-answers-before-s3 test.

**B-7. RAW same-pass bypass has no state to carry its hit from P0 to P1 (RAW §3.3/§2).**
The bypass hit "latches into `nuke_pipe.p0` exactly like a committed-CAM
`need_check`", but `need_check[i]` is indexed by a committed entry index the bypass
request does not yet have (allocation is a later step in the same pass), and §2
defines no bypass-hit vector or captured identity. §3.3 #2's P1 formula re-evaluates
the CAM match — invisible for a bypass entry until N+2, one cycle *after* P1 — so P1
as written re-misses the hit the bypass created; the intra-uop guard and §3.4 payload
sources for a bypass hit are likewise unnamed. *Fix:* explicit P0 state (bypass vector
indexed by the to-be-allocated entry id, P0-computed match bit bypassing only the CAM
term at P1, guard/payload read from the by-then-allocated entry) plus a payload test.

**B-8. MergeBuffer `elem_valid` cannot implement its own AND-over-constituents rule
(MergeBuffer §2/§3.1 #2).** §2 provides only a 1-bit-per-element bitmap; the §2 tail
note requires the bit to set only when *every byte-key of a SEW element has arrived*
(widening: one SEW element spans several EEW beats), while §3.1 #2 sets bits per
arriving key. No per-byte valid mask or constituent counter exists in the state table.
An implementer must invent the missing state, whose width interacts with the fault
guard and the completion test. *Fix:* add per-byte valid over the chunk's bytes with
`elem_valid[e]` *derived* as the AND — exactly the construction §0 already reserves
for a future unaligned relaxation — and restate §3.1 #2 to set byte-valid.

**B-9. Ring-distance bound is stated in pre-partition numerics; its assert no longer
implies safety (VSQ §3.3b vs Block §2).** §3.3b argues from `VSQSize = 128`, safe
distance 256, "2× margin", and a hard assert bounding reference span by the *total*
`VSQSize`. Block §2 now derives the age-key width from the *per-thread partition
depth* (`VSQIdW = IdxW(VSQSize / NumEnabledThreads) + 2`), so the safe distance is
`2 × depth`. At `NumEnabledThreads = 1` the two coincide; at N ≥ 2 a span satisfying
the assert can meet or exceed the safe distance (N=2: boundary failure of the strict
`<` property; N=4: outright failure) and the sign-of-subtraction compare silently
inverts. The same total-vs-depth drift appears in VLQ §3.3's slot-bit form.
This is a fresh defect introduced by the (otherwise clean) 2026-11-24 partition
landing, invisible because no stated configuration instantiates N ≥ 2 (§4, M-9).
*Fix:* restate §3.3b's window, margin and assert in per-thread depth, or scope the
section to N = 1 and record the partitioned re-derivation as an open obligation;
conform VLQ §3.3.

---

## 4. Major findings

### 4.1 Consistency and single-homing

- **M-1. `reserve_credits` payload bound: `≤ 2` in VSQ §2 vs `≤ StoreInsertPorts` (= 4)
  everywhere else — including elsewhere in VSQ (§5/§7), Block §2.6, Parent W1f and
  PSQ §1.1/§3.0.** With bound 2 the ruled worst-case bundle `{16, 2, 2, 2}` cannot be
  carried in one call, breaking the running-`avail` single-balance argument (G-27)
  its own bundle test asserts. The stale form sits in the state table an implementer
  reads first. *Fix:* correct §2; add payload bounds to the W-row census.
- **M-2. VLQ width formulas drift from the "one width home".** Block §2:
  `LQIdW = IdxW(VLQSize / NumEnabledThreads) + 2`; VLQ §0/§1/§2 repeatedly state
  `IdxW(VLQSize) + 2` while claiming single-home discipline. VLQ §1.2's `free_count`
  and VSQ's `vsq_free` export likewise use totals where §2/§3.1 use partition depths.
  Identical only at N = 1; will silently diverge at the first multi-thread config.
  *Fix:* replace local spellings with citations; make the exports per-partition.
- **M-3. CAM port census contradicts itself (LQSupport §1.2/§5 vs RAW §3.3, RAR §8).**
  A blanket `num_read/num_write = 3` cannot supply RAR's per-lane dedicated query
  ports plus RAW's `P0Slots = 4` parallel `violation_match` *and* `overlap_match`
  evaluations at P1, and §5 forbids the arbitration that would serialise them. One
  number is wrong; whichever it is changes RAW nuke latency or RAR throughput.
  *Fix:* state query-port counts per match kind per instance; re-scope "3" to the
  write side if that is what it is.
- **M-4. "NC/IO" is used as a gating trigger where the ruled discriminator is the
  `side_effect` fold (LoadUnit §3.2 #6, §3.3; LRQ §1.1/§2).** §3.2 #6 diverts "NC/IO"
  passes at s1 to the head-gated LRQ path, contradicting §0/§3.3 (plain NC issues
  immediately, one shot, `C_DM` on non-accept — §20 G-44 gates only side-effecting
  accesses). An implementer following §3.2 #6 head-gates every NC load and silently
  deletes the `C_DM` path — a large silent performance regression, and the same
  wording in LRQ invites diverting plain NC to the ROB head. *Fix:* key every such
  site on `side_effect` only, with an explicit "plain NC is not diverted" note.
- **M-5. Assorted live-text contradictions of the same class** (each small, collectively
  the pattern): RAR admission stated whole-call in §0/§3.4 and per-request in §3.5
  (different machines; half-registered-vector semantics unstated); RAR `requery`'s
  `alloc_id` is not in the §1.1 payload it must ride on; LoadUnit §3.4 claims the RAR
  violation fire is orthogonal to disposition while row 3 silently drops it, with no
  proof re-detection is equivalent; LRQ §4 step (4)'s selection predicate drops the
  `¬stale` conjunct §3.3 requires (a literal §4 implementation issues a stale entry
  through the normal class with `retranslate=0`); LoadUnit §7 still places the struck
  `early_fired` bit on the LRQ entry in present tense; MergeBuffer §2's `mask[VLEN]`
  indexing base (global vs chunk-local) is contradictory — see M-12; Parent §7 carries
  the superseded scalar spelling of `uop_drained`. *Fix:* one conformance pass driven
  by a term census, as the set has done before — not five separate edits.

### 4.2 Functional correctness risks needing a ruling

- **M-6. LRQ-full squash-breaker can cascade (LRQ §3.9).** Victim selection has no
  `allocated` / not-already-killed filter, and there is no breaker-pending state:
  after a breaker squash, `free_count` stays 0 for up to ~30 cycles at parity (freed
  slots return only via the FreeList drain), so detection re-holds the next cycle and
  can squash the next-oldest load, repeatedly — a queue-wide squash cascade from one
  fullness event. Both selection sentences also use plain "smallest `lq_idx`" where
  §3.3's age rule is wrap-aware against `ld_wb_ptr`; after wrap the breaker would
  squash a young load while the true oldest waiter survives. *Fix:* add the filters,
  a `breaker_pending` bit (set on presentation, cleared on ack / `free_count > 0`),
  wrap-aware selection, and a no-second-presentation test.
- **M-7. Stale-class re-issue bypasses `blocking` and `head_gated`, and its terminal
  fate is unstated (LRQ §3.3).** A stale entry may simultaneously be a cause waiter or
  a head-gated IO/device entry. If its retranslation pass flows to s2/s3, a device
  entry can reach the PA read before ROB head + drain — through the one class that
  exempts itself from the gate — and a cause-blocked entry's preservation of
  `cause`/`block_ref` across the pass is nowhere stated. *Fix:* state the fate
  (recommended: s1 refresh is the whole pass; prior cause state retained, `stale`
  cleared), or re-apply `head_gated` at s2 for `side_effect` entries.
- **M-8. Three load-side accounting holes.** (a) LRQ's per-cycle generation bound
  "at most `LoadPorts + 1 = 4` cflows" is contradicted by the cross-line rule in the
  same file (3 cross-line accepts + 1 coalesce emit = 7); the safety conclusion
  survives via `alloc_width`, but any logic asserted against `k ≤ 4` hard-raises on a
  legal stream, and the §6 test premise is false. (b) `lq_free_edge` ("last of a
  uop's entries to free") requires a per-`lq_idx` live-entry count that exists in no
  state table. (c) FreeList exposes three different "how many free" quantities
  (pointer difference, `state_fl_count`, true unallocated) used interchangeably,
  while LRQ's `free_count` — polled by generation hold, liveness and breaker
  detection — is never pinned to one of them. *Fix:* restate the bound as
  `2·LoadPorts + 1`; declare the count mechanism (or the explicit reduction) and
  cost it; pin `free_count` to one definition.
- **M-9. SMT is fully specified and nowhere exercised.** Every stated configuration
  is `MaxThreads = 1` (`TidW = 0`, degenerate); all shared-vs-partitioned machinery —
  owner conjuncts, owner-filtered frontier folds, global park, per-tid NSQ heads,
  round-robin arbitration, partitioned `storeList` — is specified for the general
  case and evaluated at none. B-9 and M-2 survived precisely because nothing
  instantiates N ≥ 2. *Fix:* add one stated 2-thread scaled configuration to Block §2
  (CL-only is fine) so width formulas, partition division and the §3.3b assert are
  evaluated somewhere at N = 2.
- **M-10. Mid-run PSQ-full during a vector `write_addr` run is unspecified
  (StoreUnit §3.2 #1a).** If cflow 3 of 5 finds the free list empty, cflows 1–2 are
  allocated, RAW site-1 has fired for them, and the credit release already fired on
  call 1. The text does not say whether allocated cflows stay (contradicting "whole
  run"), are replay-freed (release/RAW unwinding then owed), or how often the search
  triggers. *Fix:* state the mid-run rule and reconcile the first-call release with it.
- **M-11. Undeclared / unarbitrated interfaces.** (a) StoreUnit §3.4 #5's `snoop_inv`/
  `snoop_addr` — a same-cycle-critical input that must beat the SC poll — appears in
  no §1.1 table (no payload, bound or producer). (b) `write_data` lane budgeting
  contradicts I5: one cross-line STD accept consumes two lanes, the pooled bound is
  3, and the contended cycle (2 + 1 + ≥1 = 4 > 3) has no stated arbiter nor a
  both-lanes-or-defer rule. (c) RAW's `(cflow, epoch)` is load-bearing prose but
  `epoch` is not on the §1.1 port, so the block cannot distinguish a duplicate
  presentation from a legitimate second-epoch re-fire — while §6 tests exactly that
  property. (d) Deferred-candidate vs fresh-winner arbitration in RAW §3.3 #5 is
  undefined, so the flat N+4 latency bound is not guaranteed under either priority.
  *Fix:* declare/arbitrate each; these are one-paragraph fixes.
- **M-12. MergeBuffer fault machinery has two input gaps.** (a) `mask` indexing
  (B-8's sibling): §2 calls `mask[e]` a *global* element index, but the per-uop
  `vec_exec_context` payload is VLEN-wide and can carry only one chunk's slice; no
  producer pre-shift or local-index contract is stated (contrast `elem_valid`, where
  Q-15(a) explicitly localised the index). (b) `e_first` — the trap-vs-truncate key —
  is claimed computable from "any sibling's context", but each sibling's context
  carries only its own chunk's mask; the first sibling *to arrive* may be chunk 1+,
  and a fault compared against an `e_first` derived from that chunk alone can take
  the trap instead of the truncation (or vice-versa). No "all earlier chunks seen"
  qualifier exists. *Fix:* state the local-index producer contract; either gate the
  §3.4 #2 decision on the needed contexts or carry the instruction-global
  first-active element as a scalar from the first sibling's issue.
- **M-13. The U-012 truncation squash has no port (MergeBuffer §1.2/§3.3/§3.4 #3).**
  The MergeBuffer "emits the squash for ALL younger instructions… rides the existing
  fan-out (W13)" — but W13 is elsewhere the *inbound* fan-out, and §1.2 declares no
  outbound squash-request port, bound or arbitration; the same-pass drop-naming to
  LoadUnit (U-043) is a second undeclared output. Two normative behaviours are
  invisible to a port census of this block. *Fix:* declare both in §1.2, or re-home
  emission to the Parent via a `truncation_squash_req`.
- **M-14. Vector segment addressing is incomplete (VectorLSQ §3.4).** The table has
  exactly one segment row — the unit-stride layout. Strided-segment (`vlsseg`) and
  indexed-segment (`vlxseg`/`vsxseg`) forms, where the `(nf+1)` field stride applies
  per element group at the strided/indexed address, have no formula, while §0 V8
  declares all addressing modes normative. Either decode maps them to a mode whose
  formula is wrong, or they are silently out of scope. *Fix:* add the two composite
  formulas with segment-ness carried orthogonally in `vecMode`, or add an explicit
  §5 exclusion with the decode behaviour stated. Related minor: no assertion anywhere
  restricts `fof` to unit-stride, so a decode bug would silently engage truncation
  semantics the ISA does not define for other modes.
- **M-15. `fs_idx` dispatch latch is single-entry and order-fragile (VectorLSQ §2).**
  One held entry per thread carries every MergeBuffer fault consult. Its soundness
  rests on unstated assumptions: dispatch never interleaves two vector-load
  instructions of one thread (a neighbour-owned property, cited to no home), and a
  recycled `rob_idx` cannot alias the stale latch while a different instruction's
  spread is live — the squash-mid-spread + ROB-wrap case can present the *wrong fault
  record* to a live instruction (wrong `vl_new` gating: correctness, not
  performance). No test exercises the alias. *Fix:* carry `fs_idx` on the IQ entry
  the W1 echo already writes (removing the latch and both assumptions), or widen to
  a small `rob_idx`-keyed table; add the TB scenario (§6, G-4).
- **M-16. StoreSet training is dropped if the store has already left `storeList`,
  with the loss window unbounded in the text (StoreSet §3.2 #0/#4, §3.4 #5).** All
  training depends on the violating store still being in-flight at nuke time; the
  deferred RAW fire is precisely a late fire. The spec asserts the drop is
  "predictor-quality only" without arguing the window (if a RAW nuke provably always
  precedes the store's dealloc, that proof belongs here) — in a predictor whose
  documented v1 history is trainings that never took effect. *Fix:* state and prove
  the liveness window, or carry `pc` in the nuke payload / a small dead-store PC
  FIFO; at minimum add a resolver-drop counter so the loss is observable in the §3.6
  A/B. Related: false-positive RAW nukes also falsely *train* StoreSet on pairs that
  never violated (RAW §3.4/§5 prices only the squash) — gate training, not the nuke,
  on an exact-PA confirmation, or accept the pollution explicitly in §5.
- **M-17. LoadUnit state with no capacity bound.** (a) `state_coalesce` holds
  ~3·VLEN bits per record, accepts are bounded only per-cycle, and discharge is at
  settlement — live-record count is unbounded as stated, hence unimplementable; the
  store side solved exactly this with `VStdEntries` + a ReadOperand stall. (b) The
  s2 `excl_in_flight` LR hold is "a gate hold, not a replay cause" with no pipeline
  residence: an in-flight pass at s2 has nowhere defined to sit. (c) The s3 park's
  head-of-line cost is justified by a *testbench* property ("TB D-Cache latency is
  short"); a real D-Cache can withhold accept unboundedly, and with all instances
  parked, load throughput collapses while the LRQ-replay escape already exists.
  *Fix:* a Block §2 capacity + accept stall mirroring `VStdEntries`; a declared hold
  residence (or conversion to a replay cause); a park-cycle bound converting to
  replay, or the accept-latency bound stated as a platform requirement.
- **M-18. RAR same-cycle release window (Q = C) is unclosed, and NC handling is
  asymmetric (RAR §4, §3.1/§3.4).** §4 closes the same-cycle *allocation* window in
  two arms but not the same-cycle *release* window (query and PA read issuing in the
  eviction cycle); the closure presumably exists (miss parks → re-query at C+1; hit
  returns the pre-release view) but is not stated. Separately, NC entries are exempt
  entry-side but not query-side or allocation-side: an NC load as Q can fire
  `flushAfter` off a colliding cacheable entry, and NC cflows consume `RARSize` and
  can be Nacked into `C_RAR` despite never being markable or matchable. Also: the
  single `release(pa)` per cycle carries no losslessness requirement on its future
  real producer — a dropped release is a missed violation, not a performance event.
  *Fix:* add the third closure arm + test case; state the LoadUnit never presents NC
  requests (naming that site) or add the `¬is_nc_or_device` conjuncts; add the
  producer losslessness sentence.
- **M-19. `echo_pending` exactness is left "flagged" (LRQ §2).** One bit per entry is
  exact iff at most one D-Cache response per entry can be outstanding — the load-
  bearing premise of the G-16 anti-aliasing hold — while the identical question for
  `tlb_echo_pending` is "verified". The TLB proof's skeleton mostly transfers, but a
  parked/re-probed pass is the gap: if it issues a second PA request while the first
  response is outstanding, the first landing clears the bit and the slot can recycle
  under the second response. *Fix:* complete the proof as a normative premise, or
  widen to a 2-bit saturating counter with a hard assert. Do not leave it as a
  parenthetical flag.
- **M-20. Cross-thread re-issue arbitration has no state home (LRQ §3.3/§2).**
  Round-robin across tids is stateful; §2 has registers for breaker and stale turns
  but none for re-issue, and toggle-on-skip / stale-class-consumption are unspecified
  — so §6's alternation assertion is untestable as written and two implementers will
  build different arbiters. *Fix:* add the turn register with `stale_last`'s discipline.

### 4.3 Self-containedness and clarity (systemic)

- **M-21. The set is an amendment layer, not a specification.** External-section
  references per file: LoadUnit 172, StoreUnit 255, LQSupport 45, RAR 44, RAW 87,
  LRQ 101; ADR mentions reach 349 in one file. Operative rules exist only as deltas
  to ADR text; ruling IDs (`SQ-Q24`, `W2-F16(b)`, `Q-43(A)`, `U-049`, `g-V7`…) are
  cited with no glossary in any file. No block can be implemented from its own file
  plus its siblings. Several chases are circular (MergeBuffer §2 ↔ VectorLSQ §2 ↔
  LoadUnit §3.1a on participation). *Fix:* per-file "normative dependencies" tables
  (mechanism → owning section) at §0, a set-level ruling-ID glossary, and — for the
  unit specs — a live-rules summary with ADR citations demoted to provenance.
- **M-22. Struck-text archaeology is the single largest clarity defect.** PSQ §3.6 is
  an entire deleted section kept as a record; MergeBuffer §3.5 is majority
  strikethrough; StoreSet §8 and VectorLSQ §7/§8 are ~45 tombstone rows between them;
  in several places the live rule is a subordinate clause inside a struck main clause.
  B-2, B-3 and M-5 are plausibly *caused* by superseded text surviving beside its
  replacement. Tombstones are an excellent audit trail and a poor normative surface.
  *Fix:* see R2 (§7) — move struck text to §7/§8 delta tables / an appendix; normative
  sections carry live rules only, each with a one-line "ruled: ⟨id⟩" tag.
- **M-23. Barrier/CBO drain-ordering correctness has moved out of the set
  (PSQ §3.5, ADR 0045 amendment).** Under absorb-completion the in-set
  `resp_frontier` gate "is no longer the correctness argument"; correctness now rests
  on L1D Sbuffer mechanisms, and `has_stores_to_wb` gains an L1D-sourced term. Within
  the LSQv2 files this property is asserted by reference only, while the retained
  gate still costs drain latency on every CBO/barrier beat. *Fix:* mark the
  dependency explicitly in PSQ §5; re-evaluate relaxing the gate to the accept
  frontier now that it is not load-bearing.
- **M-24. `EpochW` is deliberately unvalued (Block §2).** "Never wraps" over an
  unbounded CL `int`, with the RTL width left as "large enough for its own TLBI
  rate" and no formula tying width to TLBI rate × in-flight lifetime. Every other
  width in §2 is derived; this one is an unfalsifiable configuration rule. *Fix:*
  derive a minimum, or state that aliasing is excluded by the G-16 hold (slots free
  only on response landing) rather than by width — if that is the real argument, say
  so at the row.
- **M-25. Testbench oracles and coverage discipline are uneven (TestbenchInjection).**
  (a) Flow-count and addressing tests use the DUT's own §2 formula as the stub's
  oracle — the Q-9 hand-written-oracle discipline is enforced for PMA classification
  but not for the far more intricate flow-count/addressing tables, so a wrong formula
  is encoded identically in stub and DUT and no test can catch it. (b) The stub
  short-circuits the two wirings most likely to be broken: it fires `alloc_slot` and
  `vec_exec_context` directly, bypassing the Parent W1/W2a routing that is their
  sole real producer — a parent that never fired W2a passes every stub-based
  functional test and wedges only in integration. (c) The constructability census
  (§0: 11/7/14 of 32) is admitted-stale (2026-10-07) while the file claims "sole
  external producer" status; several newer obligations have no visible constructor
  (notably a W46 `fault_state_free` driver). *Fix:* extend Q-9 to flow counts and
  addresses (literal golden tables from Spike semantics); require one integration
  configuration where the Parent performs W1/W2a; re-run the census and add the
  missing drivers or downgrade the claim.

### 4.4 Hardware cost — uncosted or mis-costed structures

- **H-1. Frontier folds: the owed derivation is still owed (Block §0; PSQ §3.8).**
  Seven prefix reductions (six frontiers + commit fold) over a 128-entry shared
  array with per-entry fact vectors, recomputed every cycle on the retire/commit
  path. W3-F07's shared ready-mask collapses fact *evaluation*; the reductions
  themselves are uncosted, no pipelined or incremental variant is stated, and XS's
  ≤4-step advance is dismissed as "a hardware artifact" — for RTL it *is* the
  implementation shape. *Fix:* commission the derivation: incremental maintenance on
  fact-changing events, or a stated pipelining contract with per-frontier lag.
- **H-2. CAM match+select is specified as if comparators were free (RAW §3.3, RAR
  §3.4/§5; LQSupport §5).** RAW P1 evaluates 4 × 56 × (24-bit folded-key compare +
  64-bit mask overlap) plus four cyclic oldest-select trees in one cycle; RAR runs
  ~4 concurrent full scans of 96 entries. XS's grouping (`RollbackGroupSize = 8`)
  exists precisely because this does not close timing in one cycle, and is dismissed
  as an artifact. *Fix:* per-structure model-vs-hardware notes (hash-banking,
  grouped/pipelined select spending the cycle XS spends) or a plain statement that
  the single-cycle form is a CL simplification not claimed to close timing.
- **H-3. CL artefacts that must not reach RTL literally.** (a) The pre-computed VSQ-id
  `age_matrix` export (Block §0; VSQ §1.3; PSQ §3.3) is O(depth²) state on the
  forwarding critical path for a predicate that is a subtract-and-sign test needing
  no matrix. (b) `storeList` is specified as a 128-entry CAM (§3.2 #0, §3.3) where
  its key's low bits *are* the slot index — a direct-indexed RAM + full-key tag check
  gives identical outcomes; the CAM framing also inflates the §3.4 squash walk into a
  one-cycle 256-compare claim. (c) NSQ holders carry a "full Instruction object
  reference" (Parent §2/§3.6) with no stated HW encoding (ids + ROB/IQ re-read).
  (d) StoreSet's SSID LRU is a 64-entry total-order rank array shifted on *every*
  tracked store dispatch at bundle rate — a wide multi-ported shifter on the dispatch
  path serving a predictor; timestamp LRU with epoch flush behind the existing
  periodic clears gives identical victim choice except at (performance-only) wrap
  instants. *Fix:* state the RTL form at each site.
- **H-4. MergeBuffer storage accounting understates the block (MergeBuffer §0/§2).**
  The "~2·VLEN + MaxFlowNum" figure (units unstated) excludes the fault-record table
  (depth ≤ `ROBSize` — at parity, 256 records dwarfing 16 slots) and the completion
  queue (≤ `VLQSize` wide records — SQ-Q24's early slot release is partly a
  *relocation* of state, not a reduction), and `state_vrf_write_q`'s depth is "no new
  parameter — bounded by…" with no number an implementer can size a FIFO from.
  *Fix:* one storage table (bits/entry × depth) for slots + fault table + both
  queues; a derived numeric write-queue depth or a credit rule; shrink the fault
  table toward `MergeBufferSize`-order depth (records are only consulted via a live
  slot's `fs_idx`) or justify `ROBSize`.
- **H-5. LRQ selection reads another structure's array every cycle (LRQ §3.2).** The
  liveness gate gathers `allocated`/`marked` bits for up to 120 entries from the VSQ
  array inside the same combinational poll that evaluates six frontier compares and
  two age scans feeding same-cycle `reissue_out` — in HW, the block's critical path
  (frontier fold → poll → age pick → s0 arbitration) and a standing energy cost.
  *Fix:* shadow the two gate bits into the LRQ entry (refreshed on VSQ mark events),
  or accept a pipelined 2-cycle selection and adjust §4. The age pick itself (full
  cyclic scan per thread per cycle) deserves the same one-sentence HW-form note.
- **H-6. Global park is a set-wide convoy adopted for liveness (Parent §3.6 rule 6;
  PSQ §3.6 L4(iv)).** While *any* thread's NSQ head is credit-blocked, *all* store
  dispatches set-wide park. Correctness-wise it closes the starvation hole and the
  proof needs it; performance-wise it couples the threads' dispatch rates completely
  — one credit-hungry vector-store stream throttles the other thread's scalar stores
  to the promotion round-robin rate. The cost is recorded nowhere. *Fix:* record the
  accepted cost in Parent §5 / Block §7; note the identified relaxation (bounded
  bypass when a younger dispatch cannot reduce the parked head's post-take `avail`
  below its need — the G-28 form already computes this quantity per thread).

---

## 5. Minor findings (grouped; each is a one-to-five-line fix)

- **Credit/EORN fragility (PSQ §3.0).** Conservation is proved for `free_credits`,
  but `eorn` is a second coupled system (per-event debits with no once-per-uop guard,
  recovery only via accept-pops, reset only at a derived-conjunction `sq_empty` whose
  drain-gate term is easy to get wrong). Add a joint invariant over
  (`free_credits`, `eorn`, `outstanding`) and a directed `sq_empty` edge-case test.
- **Reservation ignores dispatch-known `vl` (VectorLSQ §0 I15/§2).** `vl`/`vstart` are
  a decode-time CSR snapshot the design itself treats as static everywhere else, yet
  a `vl = 1`, EEW=8 uop reserves 16 credits to use 1 — over-reservation being exactly
  what parks uops under the shared pool. Cap the reservation at the uop's window size
  (function of decode-time fields only, so I15's static law survives), or record the
  measured park cost as the reason for not doing so.
- **Drain throughput (Block §2.3; PSQ §3.5).** `DcacheWritePorts = 1` serialises a
  maximal 16-cflow uop over 16 cycles and sets the credit-turnover rate the whole
  admission economy runs on, shared across threads. Cost a `= 2` variant (the
  outstanding-beat tag pool already decouples issue width from in-flight count).
- **Deferred RAW fire rate (PSQ §3.9).** `DeferredFirePorts = 1` + 3-cycle settle
  serialises post-TLBI retire recovery; state the bound (stale entries per uop ×
  1/cycle + 3) where the mechanism is defined.
- **Squash mark passes are uncosted (Parent §4).** Every child pays a one-cycle
  parallel range compare per redirect (the pending table's `rob_idx`-range compare
  is the widest); §4's timing table costs none of them. Add one row.
- **VLQ dequeue scan (VLQ §3.3/§5)** is a single pass over up to `VLQSize` entries —
  fine as a CL shape, but at the VLEN=512 tier it is several hundred entries wide;
  state the RTL form (watermark + bounded advance, pointer as resume state) as PSQ
  §3.8 does for its walks.
- **RAR hash width (LQSupport §5).** 16 bits over 96 entries gives ~0.15% spurious
  marking per entry per release, each a full `flushAfter`. Widening to 20 bits costs
  4 bits × 96 CAM entries for ~16× fewer spurious flushes — the cheapest squash-rate
  reduction in the set; price it either way in one sentence.
- **StoreSet counter units (StoreSet §2/§3.5/§6).** "+1 per `alloc_store`" is
  ambiguous between per-call and per-effect (up to 4×, ×threads) for both
  `StoreSetClearThreshold` and `strictResetPeriod`. Pin it (per effect matches the
  cited gem5 semantics).
- **Cross-thread `strict` interference (StoreSet §3.1).** A colliding foreign SSIT
  row's `strict` enters `ss_dep.valid` with no owner arm: one thread's strict-training
  loop can impose full store-address waits on another thread's unrelated loads for up
  to `strictResetPeriod` stores. Correct, but record it as an accepted SMT
  interference bound or add the one-comparator owner check (the `tid` field exists).
- **Default-off vector LFST (StoreSet §5).** `VEC_LFST_ENABLE` resets to 0 and no
  mainstream toolchain/OS sets the XS-inherited CSR bit, so vector store→load
  dependences ship unpredicted (RAW nuke + replay per PC pair) in the default
  configuration of the feature this spec set adds. Default it to 1 in the parameter
  view, or state enabling it as a platform/firmware obligation.
- **Vector STA head-of-line (StoreUnit §3.7).** One uop holds the single vector STA
  for up to `MaxFlowNum` cycles, delaying younger vector stores' ordering visibility,
  not just their data. Interleaving two uops' cflow runs (per-uop credit/link state
  already exists) removes most of it; if the single-uop hold is load-bearing, say why.
- **Park re-query energy (LoadUnit §3.5).** A parked pass re-runs both the RAR query
  and the forward query every cycle; the freshness argument requires the forward
  re-query, not the RAR re-scan. Make RAR re-scan exit-only, with the release window
  analysed.
- **Faulted MergeBuffer slots (MergeBuffer §3.4 #5).** Sound but unbounded as a perf
  matter: with 16 slots and a 1/cycle shared fire port, a fault burst serialises slot
  recycling into dispatch stalls via `mb_free_count`. Add the worst-case recycle
  latency as a stated budget in §5.
- **Assorted local items:** LoadUnit §3.9's AMO exactly-once rationale is false as
  stated (post-gate replays exist; the real invariant is the final-completion fire —
  strike the parenthetical before someone moves the fire to gate-pass and double-fires
  the RMW); LoadUnit early-fire latency inequalities contradict within one item
  (`>` vs `≥`, with a range admitting negative depth) and the vector shift-register
  depth can go ≤ 0 with no clamp rule; RAW §1.1/§0 cite a §3.6 that does not exist;
  RAW §1.4 keeps a dead `st_addr_ready_frontier` input inviting re-keying; LQSupport's
  RAW key `[1:0]` bits are produced by no match, its XOR-fold collisions are called
  "rare" though every collision is constructible, `release_match`'s `line_key`
  parameter invites passing a raw address against hashed keys, and `read` latency is
  stated two ways; StoreUnit §1.1's arbitration row numbers are off by one against
  §1.0, its `fault_latch` first-arrival clear has no `is_first` discriminator, its
  cross-line latch state for line 2 is unmodelled in §2, and its `vstd` record has no
  fault/squash free edge (a leak is a cross-thread throughput fault under the shared
  pool); `translate_result`'s tuple shape drifts between LoadUnit and StoreUnit
  (an unconsumed `l1_data` member on the store side); the 16-slot store TLB
  transaction table is an unanalysed global throughput ceiling shared by all threads
  and both cross-line cflows. None needs a ruling beyond a sentence or two; all will
  cost an implementer a question each.

## 6. Performance and hardware-cost suggestions (prioritised)

Ordered by expected benefit per unit of design disturbance. Items 1–4 are pure
savings (no semantics change); 5–8 trade a stated cost for a stated gain; 9–10 are
measurements to take before deciding.

1. **MergeBuffer: initialise only never-arriving elements (MergeBuffer §3.1 #2).**
   The first-arrival whole-register policy fill is currently the *common-case* VRF
   write: every vector load pays a full-VLEN masked write that later beats mostly
   overwrite, on a shared ≤ `LoadPorts`/cycle grant that also gates completion.
   The never-arriving set (below-`vstart`, masked-off, tail) is known at first
   arrival from `mask`/window and is *empty* for the common unmasked full-`vl` load,
   where the fill is provably pure waste. Restricting the fill to that set removes a
   standing VRF write-port and energy tax from the highest-frequency vector path and
   most fault re-initialisation with it.
2. **Respecify `storeList` as direct-indexed RAM + tag check (StoreSet §2/§3.3)** —
   removes the most expensive structure in that block (a 128-entry CAM on every
   `mark_store_addr_ready`, ≤ 4/cycle) for identical outcomes (H-3b).
3. **Timestamp LRU for SSIDs (StoreSet §2)** — removes a bundle-rate rank shifter
   from the dispatch path (H-3d).
4. **Declare the age matrix a CL artefact (Block §0/PSQ §3.3)** — the RTL form is the
   on-the-fly sign-of-subtraction compare; do not let O(depth²) state be transcribed.
5. **Widen the RAR hash 16 → 20 bits** — ~16× fewer spurious `flushAfter` squashes
   for 384 bits of CAM (§5).
6. **Cost `DcacheWritePorts = 2`** — drain bandwidth is the credit economy's turnover
   rate; the change is localised to the arbiter and the D-Cache port (§5).
7. **Cost a 2-wide LRQ `reissue_out`.** Generation admits up to 7 cflows/cycle and s3
   fates 3 passes/cycle, but every replay cause, stale re-translation and head-fired
   device access shares one re-issue port; a mass-stale or mass-`C_RAR` event drains
   a full 120-entry queue in ~240 cycles at best while new passes keep arriving.
   LRQ §3.6 dismisses the stale case as rare; the arithmetic applies to any mass
   replay event. Decide the width from that number, not from the single-cause case.
8. **Bound the global park's convoy (H-6)** — record the cost now; the bounded-bypass
   relaxation is identified and can be taken later without re-opening liveness (the
   proof's L4(iv) names exactly the conjunct it would replace).
9. **Measure StoreSet training loss (M-16)** — a resolver-drop counter turns an
   asserted "quality only" into a number, in a predictor whose acceptance target
   (violations 1007/963 → near 0; ON beats OFF byte-exact) is otherwise stated
   against an external suite with no in-set §6 obligation asserting it.
10. **Measure the fault-burst slot-recycle latency** (§5) and the post-TLBI retire
    tail (M, §5) as stated budgets, so both become regression-testable numbers
    rather than surprises.

## 7. Verification gaps

- **G-1. The test corpus does not exist yet.** 279 named `test_*.py` files, 2 on disk
  (`test_w0_frozen_ports.py`, `test_wrow_census.py`); I8 is PENDING (F-56). First
  tranche should be the proof-bearing ones: PSQ `test_credit_owner.py`,
  `test_frontiers.py`, `test_liveness_watchdog.py` (U-107), `test_frontier_monotone.py`
  (U-106), `test_eorn_invariant.py` (U-108) — the last three are recorded in the set
  itself as still owed, i.e. the liveness proof's regression net does not yet exist.
- **G-2. No test exercises B-8** (partial-byte arrival under widening across ≥ 2 beats
  completing one SEW element, interleaved with a fault-guard drop) **or M-12(b)**
  (fault in a later chunk before an earlier chunk's `vec_exec_context` arrives).
- **G-3. Deterministic-schedule only.** No randomised/fuzzed interleaving obligation
  exists anywhere (mode × LMUL × mask × fault position × squash timing × replay
  cause, with response reordering beyond scripted delays). The design's riskiest
  behaviours are interleavings; hand-scripted cases cover the foreseen ones. Add one
  seeded random vector-stream test checked against a hand-written element-level
  golden model at ≥ 2 VLEN tiers.
- **G-4. No constructor for the `fs_idx` alias scenario** (squash mid-spread →
  re-dispatch with a recycled `rob_idx` → siblings presenting against the stale
  latch) — see M-15.
- **G-5. No performance verification surface.** Counters exist, but no §6 obligation
  asserts cflow counts, VRF write counts, or StoreSet A/B deltas.
- **G-6. Multi-thread behaviour has almost no test surface.** Only StoreSet §6 has
  cross-tid tests; MergeBuffer/VectorLSQ have no two-thread interleaving test for the
  completion arbiter's round-robin or the `fs_idx` latch — consistent with M-9.

## 8. Recommendations (in order)

- **R1. Fix the 9 blockers (§3).** All are local text/state fixes; none needs a new
  mechanism or a new ruling beyond choosing which of two stated forms is normative
  (B-1, B-4). B-9 additionally needs the N = 2 configuration of M-9 to be *checkable*.
- **R2. One editorial pass: clean normative text.** Move all struck text and
  tombstones to §7/§8 appendices; normative sections state live rules only, each with
  a "ruled: ⟨id⟩" tag; add per-file normative-dependency tables and a set-level
  ruling-ID glossary (M-21, M-22). This is the highest-leverage single action in this
  report: the blocker pattern is restatement drift, and this removes the substrate.
- **R3. Land the proof-bearing tests first (G-1)**, then extend the Q-9 oracle
  discipline and the Parent-routed integration configuration (M-25), then the random
  interleaving test (G-3).
- **R4. Commission the two HW derivations** (frontier fold, H-1; CAM match/select,
  H-2) and write the RTL-form notes for the four CL artefacts (H-3) and the LRQ
  selection path (H-5), before any timing/area claim is made from this set.
- **R5. Take the free performance wins** (§6 items 1–4) as spec edits — they change
  no semantics — and record the accepted costs for items 5–8 where they are incurred.
- **R6. Rename `ORBSize` → `OverReserveDepth`** at the next coordinated rename window:
  the name now denotes a pure number for a structure ADR 0058 deleted, and invites a
  reader to hunt for a buffer that does not exist. (Nit, but a recurring one.)

## 9. Closing assessment

Asked whether this architecture is functionally correct and hardware friendly, the
honest answer is: **the intended architecture is correct in every mechanism this
review could test by reading, and several of its proofs are better than what most
shipping LSQ specs carry; the written specification does not yet reliably transmit
that architecture to an implementer.** The distance between the two is not design
work — it is nine local contradictions, one editorial pass, a first tranche of tests,
and two cost derivations. That is a good place for a spec set of this ambition to be,
provided the gap is closed before, not after, implementation starts transcribing the
drifted restatements into code.

*— End of review. Findings cite the spec files by section as of HEAD `357863a99e`,
2026-11-24. No other reviewer's report was consulted.*
