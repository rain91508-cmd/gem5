# LSQv2 Spec Set — Independent Consolidated Review (2026-11-08)

**Scope.** All 15 files matching `src/cpu/pyo3/docs/block_spec_cl/LSQv2*` (5,091 lines):
`LSQv2_Block_Spec.md` (parent, 915 lines), `LSQv2_LSQParentCL_SubBlock_Spec.md`,
`LSQv2_LQSupport_SubBlock_Spec.md`, `LSQv2_StoreSetCL_SubBlock_Spec.md`,
`LSQv2_LoadQueueRAR_SubBlock_Spec.md`, `LSQv2_LoadQueueRAW_SubBlock_Spec.md`,
`LSQv2_LoadQueueReplay_SubBlock_Spec.md`, `LSQv2_LoadUnit_SubBlock_Spec.md`,
`LSQv2_StoreUnit_SubBlock_Spec.md`, `LSQv2_MergeBuffer_SubBlock_Spec.md`,
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`, `LSQv2_VectorLSQ_SubBlock_Spec.md`,
`LSQv2_VirtualLoadQueue_SubBlock_Spec.md`, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`,
`LSQv2_TestbenchInjection_Spec.md`.

**Tree state.** gem5 `pycpu` at `a93ffd7bae` (pulled 2026-11-08).

**Independence.** This review was produced spec-first by six slices, each working only
from its assigned spec files. **No file under `src/cpu/pyo3/docs/reviews/` was opened
by any slice or by the consolidation**, `docs/status.md` was not opened, and no prior
LSQv2 review was consulted. Cross-references were checked only against other LSQv2 spec
files under `block_spec_cl/` and, for two findings, against CL source named in the specs.
ADR documents were not opened; ADR cites are treated as ruling labels, checked for
consistency between spec files, not verified against the ADR text.

**CL verification limits (important).** The CL files the specs name as their implementation
do not exist in this tree: there is no `pymtl3/o3/lsq_v2/` directory and no
`load_queue_rar_cl.py` / `load_queue_raw_cl.py` / `load_queue_replay_cl.py` /
`vector_lsq_cl.py` / `virtual_load_queue_cl.py` / `virtual_store_queue_cl.py` /
`physical_store_queue_cl.py` / `lq_support_cl.py`. The real files are
`pymtl3/o3/lsq_parent_cl.py`, `pymtl3/o3/free_list_cl.py`, `pymtl3/o3/store_set_cl.py`,
etc. (L-73). Only one spec claim could be checked against CL at all (L-05, against
`store_set_cl.py`), and it mismatches. **Every other finding below is therefore a
spec-text finding: the spec set must stand on its own text, which makes the internal
contradictions in §1 more consequential than they would be beside a working model.**
No test suite was run; §6 test obligations are cited as text, not executed.

**Severity.** HIGH = functional defect, liveness hole, or self-contradiction on a
correctness-relevant rule as written; an implementer following the text builds wrong
hardware or a wedge. MEDIUM = contradiction, missing rule, or undefined term an
implementer cannot resolve without guessing, or a significant performance/cost problem.
LOW = clarity, traceability, or census defect fixable by one sentence.

## Verdict

**Not sign-off-ready as a sole implementation source.**

The architecture's core is sound and often carefully argued: per-cflow line-granular
registration, the visibility-keyed RAW design, the six-frontier decomposition with the
`sta_done` vacuity fix (M1) and the settled escape, mark-then-async-free squash, the
credit design with a single PSQ-owned counter, and the R5 load-completes-then-nuked
discipline are all the right shapes, and the spec is unusually honest about its open
obligations. But the set as written contains **16 HIGH findings**, including three
silent-stale-data / wrong-value holes (L-01, L-06, and the L-04 wedge's data path),
two unwritten proofs that the whole age-key and liveness edifice rests on (L-02 in
the numbering below — g-21 frontier monotonicity and the post-ORB liveness proof),
a credit-conservation statement that contradicts itself (L-04), a commit gate with no
delivery mechanism (L-03), and a StoreSet training rule that cannot execute (L-05).
On top of that, **59 MEDIUM** and **43 LOW** findings mean an implementer cannot build
from this set without guessing on dozens of points, and roughly a third of several
files is struck-through ruling archaeology that actively misleads (live text
contradicting live text, e.g. L-08, L-25, L-12).

The single-thread core is coherent; the multithread claims are not (L-15, L-41, and
the `MaxThreads = 1` parity caveat recur). The spec is closest to sign-off on the
load side's single-cflow paths and weakest exactly where the design is most
interesting: two-cflow / multi-cflow paths (line-crossing pairs, vector uops,
streaming generation), the store-side free/dealloc event chain, and the frontier
pointer discipline under replay and stale marks.

**Counts: 118 findings — 16 HIGH, 59 MEDIUM, 43 LOW.**

| Slice | Files | HIGH | MEDIUM | LOW |
|---|---|---|---|---|
| A | Parent Block spec | 1* | 9 | 15 |
| B | LSQParentCL / LQSupport / StoreSetCL | 5 | 15 | 8 |
| C | LoadQueue RAR / RAW / Replay | 3 | 8 | 7 |
| D | LoadUnit / StoreUnit | 2 | 10 | 9 |
| E | MergeBuffer / PhysicalStoreQueue | 4* | 7 | 3 |
| F | VectorLSQ / VLQ / VSQ / TestbenchInjection | 2 | 12 | 4 |
| Consolidation merges (6 duplicates folded) | | −1 | −2 | −3 |
| **Total** | | **16** | **59** | **43** |

\* A-01 and E-10 are the same owed proof (g-21 + post-ORB liveness) seen from the
parent and from the PSQ; merged into L-02. Merges: eorn (B-07/D-14/E-13 → two
findings, L-27 definition gap and L-31 invariant/drift), seqnum (A-16/F-18 → L-118),
scalar head-priority (A-07/B-14 → L-22), link_head (E-08/F-09 → L-13),
implementation paths (B-20/F-13 → L-74).
Slice-local IDs are preserved in each finding's header for traceability.

**Consolidation verification.** The consolidation independently re-verified the
highest-stakes findings by grep against the spec text: L-01 (word term present in
LQSupport §3.3; PSQ forward `key-match` has **no** word term, so the hole is
RAW-detection only), L-07 (RAR one-vs-two registrations, both readings live),
L-09 (C_TM gate), L-12 (census 48 vs 51), L-05 (CL `store_set_cl.py:268`
`_violation_method(store_pc, load_pc)`; storeList carries `(valid, ssid)` only),
L-14 (PSQ §3.7 corroborates the free-edge payment), L-02 (Block §8 status),
L-15 (Block §2.1 kind-split formulas vs VectorLSQ §2). Where a slice's open
question was answered by another slice's check, it is recorded as closed in §4
(PSQ forward CAM; PSQ re-STA link_head rewrite).

---

## 1. HIGH findings

### L-01 — [C-01] RAW `violation_match` word-equality term misses real partial overlaps: a younger load can keep stale data with no nuke (HIGH)

- **Where:** RAW §3.3 P1; LQSupport §3.3 kind 1 (match home).
- **Evidence:** LQSupport §3.3 kind 1: "entry matches iff `entry_key[23:2] == query[23:2]`
  (line number) **and** (`whole_line` **or** `entry_key[1:0] == query[1:0]`)".
  RAW §3.3 P1: "`match[i] = need_check[i] ∧ violation_match(S.key, cam[i], S.whole_line)
  ∧ overlap_match(S.byte_present, mask_cam[i])`". The byte mask is exact
  ("`overlap_match` is `(query_mask & entry_mask) != 0`", LQSupport §1.3), so the
  `[1:0]` term can only *remove* true positives, never a false positive.
- **What is wrong:** a single cflow can span two 16 B words, and the key's `[1:0]` is
  the access's start word. Counterexample, all within one 64 B line: older store S is
  a 4 B store at line offset 16 (bytes 16–19, start word 1); younger load Q is an 8 B
  load at line offset 12 (bytes 12–19, start word 0) that executes before S's address
  lands. Q registers with key word 0 and mask bytes 12–19; S's writeback arrives with
  key word 1 and mask bytes 16–19. P0 admits it, P1: line equal, byte masks overlap,
  but `entry_key[1:0]=0 ≠ query[1:0]=1` and `whole_line` is false → **no nuke**. Q
  retires with bytes 16–19 read before S wrote them. No other mechanism repairs it:
  RAR matches load registrations only and has no store operand, and the store has
  already retired by the time the staleness is observable. The hole is symmetric and
  reachable for any misaligned access crossing a 16 B boundary while the counterpart
  starts in a different word. The spec's §5 contemplates only false *positives*.
- **Consolidation note (verified):** the PSQ forward CAM does **not** share this hole:
  PSQ §3.3 `key-match = L == entry.line ∧ B ∩ entry.byte_present ≠ ∅` — no word
  term. The defect is confined to RAW detection (and hence to the nuke path).
- **Impact:** silent stale data, wrong execution, no repair.
- **Fix:** delete the `[1:0]` term from `violation_match` in LQSupport §3.3 and update
  RAW §0/§3.3: match = line equality ∧ byte-mask overlap. That is exact, and removes
  a 2-bit comparator per CAM entry. Do not "fix" it by splitting cflows at 16 B
  boundaries; that contradicts the one-cflow-per-line law.

### L-02 — [A-01 + E-10] The g-21 frontier-monotonicity proof is UNMET and the post-ORB liveness proof is owed, not asserted (HIGH)

- **Where:** Block §0 I18/I19, §7, §8; PSQ §0, §3.6.
- **Evidence:** Block §8 status: "2 live items in this register (`g-21` UNMET; post-ORB
  liveness owed)". PSQ §0: "**The liveness obligation itself — the former §20 G-25
  head-advance proof — is NOT discharged by this replacement: it transfers to the
  replay/search machinery undischarged, and no replacement proof is claimed here.**"
  PSQ §3.6: "the replacement proof — with victim order, eligibility, and a monotone
  measure — is owed and undischarged." The §7-named `test_frontier_monotone.py` does
  not exist.
- **What is wrong:** the entire age-key edifice (240 `is_before` uses set-wide) rests on
  two pillars — the span bound (live window ≤ VSQSize = 128 < safe distance 256) and
  the liveness gate (never compare a reference whose target is not live). The
  composition *should* hold (alloc frontier advances at most VSQSize past any live
  entry; consumers stop comparing once a frontier passes; wake-once semantics prevent
  re-comparison of a released waiter) but is never written down in one place. For the
  PSQ-full path, the most suspicious shape is the empty search: the window contains
  no eligible victim, the waiter self-replays and "waits until drain freed enough for
  the whole run" — but drain needs `canWB`, `canWB` needs the retire walk, and the
  retire walk is held by the commit gate at stores that are themselves waiting on PSQ
  slots. The "drain of already-retired entries while the commit gate holds" escape
  only helps if such entries exist; the file never shows the wait terminates when
  none do.
- **Impact:** if the liveness gate has a hole (e.g. a frontier value compared against a
  stale `sq_snap` after the entry freed and the VSQ wrapped), the sign test silently
  inverts past 2^(m−1) and a frontier can pass a live entry or fail to pass a dead
  one — corrupting retire, drain, visibility, and wake decisions. The PSQ-full path —
  the replacement for the entire deleted ORB — has no progress argument.
- **Fix:** write `test_frontier_monotone.py` (frontier-vs-`sq_snap` comparison at the
  wrap boundary with a freed-and-reallocated entry); write the composed I19 argument
  (capacity bound + gate + wake-once) as a single paragraph in Block §0 I19; supply
  the PSQ-full proof (victim order + monotone measure, e.g. slots freed per search)
  or a bounded-wait argument for the empty-search arm, and add the two-waiter /
  empty-window case to `test_replay_search.py`.

### L-03 — [B-05] The commit gate is asserted but has no delivery mechanism; its predicate is undefined for non-store heads (HIGH)

- **Where:** LSQParentCL §3.4, "Commit-gate interaction" and "Gate read path".
- **Evidence:** "ROB commit is gated past the commit pointer `psq_cmt_ptr`: the gate is
  literal and all-commit — ROB-head advance is blocked at that pointer regardless of
  the head instruction's type, per thread". "The Commit/ROB-side statement of the gate
  is a PARKED neighbor item — the Commit/ROB specs are out of scope for this landing."
  "No dedicated commit-gate port is claimed (delivery PARKED)."
- **What is wrong:** the parent asserts a gate that nothing enforces: no port carries
  `psq_cmt_ptr` to Commit/ROB (the publication table lists `psq_cmt_ptr` consumers as
  "the ROB commit gate (; Commit/ROB neighbor specs) and NSQ-holder release" — the
  first consumer is a pointer to a parked item). "Regardless of the head instruction's
  type" is unimplementable as stated: `psq_cmt_ptr` is a VSQ id, and a non-store head
  has no VSQ id to compare against it — the gate predicate for a non-store head is
  never defined. The "dissolves by waiting" argument assumes older stores drain while
  the gate holds, which needs `canWB`, which needs commit of those older stores — the
  case where the gated head *is* the oldest uncommitted store is the intended one,
  but the spec never distinguishes it from the all-commit reading.
- **Impact:** a load-bearing ordering gate (it is what makes the NSQ/PSQ-full search
  sound and what releases NSQ holders) exists only as prose. An implementer has no
  port, no predicate, and no owner.
- **Fix:** define the gate predicate per head type (or restrict it to store heads with
  an explicit statement for non-store heads), name the delivery port and its owner,
  and un-park the Commit/ROB-side statement or record it as an open item with an
  owner instead of a parked note.

### L-04 — [B-03] The cancel-return payment is owed at the mark (order 3) and at the free (order 8c): both cannot be true (HIGH)

- **Where:** LSQParentCL §3.2 order 3 vs order 8c; PSQ §3.7.
- **Evidence:** Order 3: "`redirect_clean` … does `free_credits += credit_return` —
  the cancel return the PSQ computes itself", with composition "a not-yet-STA'd uop
  returns its full `nsLsElem`". Order 8c: "The mark-time order-3 `redirect_clean`
  cannot fire this payment: the record is cleared at the free itself, and the
  payment is owed at the free, not the mark." And 8c: "The PSQ applies the R1
  cancel-return computation via `cancel_return(tid, vsq_id)`, reading `sta_nsLsElem`
  before clearing it, and returns the reserve to `free_credits`."
- **What is wrong:** the two rows give opposite answers for the same payment. If both
  fire, the reserve is returned twice (credit leak upward, `free_credits` over-counts,
  and the PSQ §3.7 `free_credits ≥ 0` assert is not the one that catches an
  over-return). 8c additionally says only "returns the reserve" without restating
  order 3's residual-only form for the STA'd arm (`+1`/entry on drain free *plus*
  `psLsElem_latched − k`), so a reader implementing 8c as whole-reserve would
  double-count the drain frees as well.
- **Consolidation note (verified):** PSQ §3.7 corroborates the 8c/free reading: "every
  component of it (the per-entry `+1`s and the mutator-4 increment alike) FIRES at
  the entry's asynchronous physical free, per entry/per uop as that free lands, NEVER
  at the mark". Order 3's struck `credit_return` payload field does not resolve the
  contradiction, because the composition paragraph still reads as a mark-time payment.
- **Impact:** credit conservation — the single most load-bearing invariant of the PSQ
  metering — is stated two incompatible ways.
- **Fix:** state the payment once, in one home (PSQ §3.7, cited from here): the payment
  event (free, per 8c/PSQ §3.7) and the exact amount per arm (not-yet-STA'd: whole
  `nsLsElem`; STA'd: residual only, `psLsElem_latched − k`, with the `+1`/entry drain
  frees separate). Delete the payment language from the other row, leaving only a
  pointer.

### L-05 — [B-02] StoreSet §3.2 rule 4 (train an untracked store) cannot execute under rule #0; the re-keyed violation transport has no implementation counterpart (HIGH)

- **Where:** StoreSetCL §3.2 #0 and #4; §1.1 `violation` row.
- **Evidence:** #0: "if the entry is gone the call is dropped, never mis-trained". #4:
  "If the violating store is not in `storeList` (untracked at dispatch), its slot is
  now trained via rule 2 for future instances; no retroactive `storeList` insert (the
  store already executed)." Rule 2 trains by hashing "both PCs" (§3.2 #1–#2). The
  only source of the store PC in the re-keyed design is the `storeList` record
  (§3.2 #0: "`store_pc = state_storeList[vsq_id].pc`"). The spec's own defence
  concedes the mechanism is absent: "there is nothing to resolve from, and #0 inserts
  nothing, so the resolution is not retroactively repaired either."
- **What is wrong:** a store untracked at dispatch has no `storeList` entry, so #0
  drops the call — rule 4's training can never run. Rule 4 is dead text: first-violation
  learning for SSIT-miss stores never happens, and the predictor only ever learns
  pairs that were already tracked.
- **Consolidation note (verified against CL):** the CL does not implement the re-keyed
  transport at all. `pymtl3/o3/store_set_cl.py:268` is
  `def _violation_method(store_pc, load_pc):` (store PC taken directly as an
  argument), and its `storeList` "carries (valid, ssid) only" (lines 29, 139–140) —
  there is no `pc` field for the §3.2 #0 resolver to read. One of the two artifacts
  is wrong about the violation interface.
- **Impact:** in the spec's world, the predictor systematically fails to learn the most
  important violations (those on previously-unpredicted pairs); in the CL's world, the
  transport the spec claims is "RULED" does not exist.
- **Fix:** decide which artifact is authoritative and align the other. Either (a) carry
  `store_pc` on the W7 payload (revert the re-key for the training operand) so rule 4
  is implementable, or (b) delete rule 4 and state explicitly that SSIT-miss stores
  are untrainable until a later dispatch tracks them, with the measured consequence
  for the lrsc acceptance target (§3.6).

### L-06 — [B-04] Cross-thread credit starvation contradicts the spec's own per-owner liveness claim (HIGH)

- **Where:** LSQParentCL §3.1 #2, §3.6 rules 0/2/6.
- **Evidence:** §3.6 rule 6: "neither thread's arrival stream can starve the other's
  head." §3.1 #2: "that counter is the ONE global `free_credits` counter of the
  single shared PSQ — first-come, with NO per-thread floor or reserve". Rule 0
  protects only the admitting thread's *own* head: "its own thread has no parked entry
  OR what its own take would LEAVE still covers its own head's promotion".
- **What is wrong:** rule 0 is per-owner, but the credit pool is global and first-come.
  Thread A streaming stores can consume every credit the drain frees — in pass order
  before thread B's promotion edge, or simply by volume — so B's parked head never
  sees `avail ≥ nsLsElem` and never promotes. Promotion round-robin (rule 2)
  arbitrates *heads*, but the promotion gate is credit availability, which A's arrivals
  control. The liveness sentence in rule 6 is therefore false as written for the
  shared pool. The same shared-pool hazard is acknowledged for the FreeList drain
  (LQSupport §3.5: "one thread's burst can delay the other thread's slot reuse by the
  burst's full drain time") but never carried into the credit argument.
- **Impact:** under SMT, one thread can indefinitely stall the other's stores (and, via
  the commit gate, its commit stream). Latent at parity — Block §2.1 states
  `MaxThreads = 1` — but the spec set claims multithread scope and the liveness
  sentence is unconditional.
- **Fix:** either bound it (a per-thread credit floor/reserve, or promotion-before-dispatch
  pass order with a per-cycle promotion reservation), or weaken rule 6's claim to
  single-thread / per-owner-given-a-fair-arrival-stream and record cross-thread credit
  starvation as a known limitation with a named owner.

### L-07 — [C-02] RAR contradicts itself on how many registrations a line-crossing scalar load makes: one or two (HIGH)

- **Where:** RAR §0 (two bullets), §3.1 #1, §3.5, §5, §6, §7; parent Block §0.
- **Evidence:** §0 C1-5: "a **line-crossing scalar load makes TWO RAR registrations** —
  one per cflow (low + high, W4-F03(a))". §0, ADR §15 R4 bullet, same section: "a
  scalar load crossing a line is still **one cflow** … so it still registers
  **once**." §7, Gate-A/B/C bullet: "so no reader can derive a two-entry
  line-crossing pair from this file — a line-crossing scalar load = **ONE
  registration**". Against those: §3.1 #1 ("a line-crossing scalar load, which is 2
  cflows = 2 registrations"), §3.5 ("the two-registration-per-line-crossing-load
  case"), §5 ("A line-crossing scalar load = **two** RAR registrations"), §6
  `test_per_cflow_registration.py` ("assert the FreeList delta is 2"). Parent
  Block §0: "Loads are now split too (a scalar load is one cflow — **two for a
  line-crossing load, W4-F03(a); the high side is a real cflow, not a pipeline
  splice**)".
- **Consolidation note (verified):** both readings are live text, not struck history —
  the §0 R4 tail and the §7 clause are live, and §3.1's line 153 even contains the
  confusing aside "the count is 1, not 2" inside a paragraph stating two registrations.
- **What is wrong:** two live normative statements in the same file give opposite
  registration counts, and §7 explicitly forbids the reader from deriving the count
  that §3.1/§3.5/§5/§6 and the parent all state.
- **Impact:** an implementer following §0-R4/§7 registers only the low line: the
  high-line younger load is unregistered, so an older load's query on the high line
  never matches and the `flushAfter` is missed — a silent stale read on the high line.
  The two-registration reading is clearly the intended one.
- **Fix:** delete the tail sentence of the §0 R4 bullet ("a scalar load crossing a line
  is still one cflow … so it still registers once") and the "= ONE registration"
  clause in §7; restate both as two registrations, one per cflow, keyed on each
  cflow's own line.

### L-08 — [C-03] RAR born-released fold: its formula, its stated inputs, and its stated purpose contradict each other (HIGH)

- **Where:** RAR §3.1 #3, §2 (`last_release` row), §4 (intra-pass order, visibility
  matrix), §6; LQSupport §3.4.
- **Evidence:** §3.1 #3: "`released₀ = is_nc_or_device`." and "The fold compensates the
  CAM write hole: an entry allocated at N is release-markable only from N+1, so
  **releases at N−1/N must be folded into the initial value**." and, in the same
  item, "The fold's last-cycle input is the single global `last_release` (§2)".
  §2 `last_release` row: "The previous cycle's release (**fold input**, §3.1)". §4,
  step 3: allocation "reads **fold inputs (`pending_release`, `state_last_release`)**".
  §4, visibility matrix: "if C ∈ {N−1, N} E's coverage is the fold (§3.1 #3 — the
  `data_valid` arm struck; **the fold is the NC/device arm only**)". §6
  `test_born_released_fold.py`: "Release at alloc-cycle and alloc-cycle−1 with
  `is_nc_or_device=True` → born released …; `is_nc_or_device=False` → **not born
  released**". LQSupport §3.4: "**RAR folds the release window into the entry's
  initial `released` value precisely because a just-written key is not yet matchable**".
- **What is wrong:** three places say the fold consumes `last_release`/`pending_release`;
  the formula, the visibility matrix, and the test say the fold is NC-only. Both
  readings cannot be implemented. If the fold is NC-only, then a cacheable line
  released in exactly cycle N (the younger load's registration cycle) is never captured
  — the entry is not markable at N (§3.2) and the release event is gone by N+1 — a
  one-cycle hole in `flushAfter` coverage; and `last_release` plus the
  `pending_release` fold input are dead state carried in §2/§4. If the fold includes
  `last_release`, the formula, the visibility matrix, and the test are all wrong. (The
  N−1 half of the purpose sentence is arguably harmless — the s2 read is issued at N,
  after an N−1 release, so it fetches refilled data — but the spec never says that,
  and the N half is the live case: the s2-issued read can capture pre-eviction data
  while the eviction lands the same cycle.)
- **Impact:** either a missed-violation window for cacheable lines or a wrong
  formula/test, plus dead state. The underlying intra-cycle ordering (does the
  s2-issued read capture pre-eviction data when the release lands the same cycle?)
  is never stated anywhere.
- **Fix:** decide once and write one formula. Either (a)
  `released₀ = is_nc_or_device ∨ release_match(last_release, key) ∨
  release_match(pending_release, key)`, updating the formula, the visibility matrix,
  and the test; or (b) keep NC-only, delete `last_release` and the `pending_release`
  fold input, delete/replace the purpose sentence, and state the intra-cycle ordering
  that makes a same-cycle release unable to precede the s2 read's data capture.

### L-09 — [D-01] A TLB-miss (C_TM) replay can never satisfy the s3 RAR-response gate: the pass wedges its LoadPorts instance (HIGH)

- **Where:** LoadUnit §3.2 #4 vs §3.4 row 3.
- **Evidence:** §3.2 #4: "The pass skips s2 work and enqueues at s3." §3.4 row 3
  (RAR-response gate): "this fate executes only when this pass's RAR `resp[slot]` is
  valid. While a replay cause is latched and the response is not yet valid, the pass
  HOLDS at s3." RAR §1.2: "`resp[slot]` = (alloc_id …) — one slot per
  `alloc_and_query` request, valid the cycle after that request's query is scanned."
- **What is wrong:** a C_TM pass issues no `alloc_and_query` at s2 (it has no PA to
  query with), so it has no RAR response slot at all. No request ⇒ no valid slot,
  ever. The gate is therefore unsatisfiable for exactly the cause §3.2 #4 says
  "enqueues at s3". The pass holds at s3 indefinitely — the only exits are rows 1
  (kill) and 2 (fault), which the gate explicitly exempts. Meanwhile the LRQ cannot
  re-select the cflow either: its candidate predicate needs `¬scheduled`, and
  `scheduled` clears only at the s3 fate (Replay §2).
- **Consolidation note (verified):** all three quotes confirmed verbatim by grep.
- **Impact:** every TLB-miss load wedges one `LoadPorts` instance and its LRQ entry
  until a squash kills it. TLB misses are common (first touch, page walk), so this
  is not a corner case.
- **Fix:** scope the gate to passes that issued a query: "this fate executes only when
  this pass's RAR `resp[slot]` is valid, **if the pass issued `alloc_and_query` at
  s2**; a pass that skipped s2 (C_TM, and any future no-query cause) enqueues
  immediately." Add a test: C_TM pass with no RAR query reaches s3 and enqueues on
  the first s3 cycle.

### L-10 — [D-02] The misaligned-load merge breaks when either half replays (HIGH)

- **Where:** LoadUnit §3.6 #2/#6/#8, §3.4, §2.
- **Evidence:** §3.6 #6: "the whole pair re-executes on re-issue." §3.6 #8: "the head
  cflow replays on its own cause; the high-side cflow is independent — it is NOT
  dropped … it replays on its own cause, and its data (if already arrived) waits in
  `hold.frag0`." §2: `state_pipe[inst] = { s0_l, s1_l, s2_l, s3_l, hold }` —
  `hold.frag0` lives per pipeline instance. §3.4 row 6: "merge if line-crossing
  (two-cflow merge, §3.6)".
- **What is wrong, in four parts:** (a) #6 and #8 contradict each other: the pair
  cannot both "re-execute whole" and replay "on its own cause" independently. #8's
  last sentence re-scopes #6 to the head only, but #6's sentence is left uncorrected.
  (b) #8's "its data … waits in `hold.frag0`" is backwards. §2 defines `hold.frag0`
  as "{data} waiting for the high side's cflow to complete" — i.e. it holds the
  **head's** data. The high side's data waits in its own s3 latch, not in
  `hold.frag0`. Under either reading of "its", the sentence is wrong: a replayed
  head's data is discarded (row 3 beats row 5c), so it does not wait anywhere.
  (c) The decision table has no row for the reachable state "high side at s3, data
  arrived, `hold.frag0` invalid" (head replayed under row 3). Rows 1–5b do not match;
  row 5c names the **head** cflow only; row 6 matches ("data available") and would
  complete the high side alone — writeback + `mark_committed` + LRQ free on half the
  data — violating §3.6 #4's "single `mark_committed` + writeback fire only when BOTH
  cflows have completed". The re-executed head later latches `hold.frag0`, which is
  then never consumed. (d) The merge is instance-local (`hold.frag0` is per-instance)
  but nothing pins a re-issue to the originating instance. Replay §1.3:
  `reissue_out` goes "DIRECTLY to LoadUnit s0" at 1/cycle, with no instance field;
  LoadUnit §1.0 arbitrates re-issues per instance with no affinity rule. A re-executed
  head (or high side) can land on a different instance from its partner, and the two
  halves can then never merge.
- **Impact:** a head replay after high-side injection — a case §3.6 #8 explicitly
  contemplates, reachable on any C_SO/C_ST/C_MA/C_FF/C_SMF — can produce a double
  completion (high side completes alone, head later latches an orphaned `hold.frag0`),
  a stranded `hold.frag0` that is never cleared and may corrupt a later misaligned
  load's merge on that instance, or a high side waiting at s3 for a head that can never
  arrive on its instance.
- **Fix:** (1) rewrite #6 to state per-cflow independent replay and delete "the whole
  pair re-executes"; (2) correct #8's "waits in `hold.frag0`" to state where each
  half's data actually waits; (3) add a decision-table row for "high side at s3 with
  `hold.frag0` invalid" (hold at s3 without completing, until the re-executed head's
  data lands — or define that the high side is dropped and re-issued with the head);
  (4) either pin re-issues to the originating instance (state it at §1.0 row 2 and
  Replay §1.3) or move `hold.frag0` out of per-instance state and key it by
  `lq_idx`/LRQ entry so the merge is instance-independent. The second option is
  cleaner; the first is smaller.

### L-11 — [E-01] MergeBuffer fault-first arrival leaves the initialisation flag — and the masked-off lanes — undefined (HIGH)

- **Where:** MergeBuffer §3.4 #1 / §2 `dst_initialised`.
- **Evidence:** §2 `dst_initialised` row: "Set by the first-arrival write (§3.1 #2) and
  the vacuous / below-`vstart` degenerate initialising write (§3.2 #1 / §3.5)". §3.4
  #1: "the faulting arrival ALSO initialises — it writes the tail-policy value …
  to every element of the uop's range at or after `fault_elem`, RESTORING any lane an
  earlier out-of-order beat already wrote." §3.4 #6: "A faulting cflow does not set
  its `elem_valid` bit and does not write the destination's elements."
- **What is wrong:** a faulting arrival is not a "first-arrival write" (§3.1 #2 is
  defined for live cflow writebacks), and the fault-time re-initialisation is not
  listed as a setter of `dst_initialised`, nor as a firer of `dst_initialised_set`
  (§1.2 lists only the §3.1 #2 edge and the vacuous/below-`vstart` edge). On the
  reachable out-of-order path where the faulting cflow arrives **before** any live
  beat for the prefix, the spec supports two readings and both corrupt the committed
  register: (a) if the faulting arrival does **not** set `dst_initialised`, the next
  live beat (elements below `fault_elem`) treats itself as first arrival and
  re-initialises — per §2, "a re-initialising write re-fills every element from the
  policy value, overwriting lanes earlier arrivals have already merged" — so prefix
  lanes gathered before the fault are overwritten with policy values; (b) if it
  **does** set the flag, every later beat merges only its own lanes, and the
  masked-off / `< vstart` elements **below** `fault_elem` are never initialised at
  all — the fault re-init covers only elements "at or after `fault_elem`", and
  masked-off elements have no beats. They keep stale destination bytes in a register
  that commits. Separately, #1 and #6 contradict each other on whether a faulting
  arrival writes the destination at all ("writes the tail-policy value to every
  element … at or after `fault_elem`" vs "does not write the destination's elements").
- **Impact:** architecturally wrong vector-register contents on a first-fault
  partial-success completion — wrong masked-off/tail lanes, or a corrupted gathered
  prefix. The fault-first ordering is ordinary (cflows arrive out of order by
  construction, §3.1).
- **Fix:** define the faulting arrival as a first-arrival-class event: it sets
  `dst_initialised`, fires `dst_initialised_set`, and its initialisation covers
  **all** non-participating elements of the uop (including those below `fault_elem`),
  plus the ≥ `fault_elem` tail-policy re-init. And reword #6 to "does not write its
  faulting data bytes" so it no longer contradicts #1.

### L-12 — [B-01] W-row census: the guard test asserts 48 rows; the table has 51 (HIGH)

- **Where:** LSQParentCL §6 `test_wrow_census.py` row; §7 v1 Delta; §1.2b.
- **Evidence:** §6: "the census and the table list the SAME 48 rows (W1a–W1g, W2–W25
  as named in the W# column … plus W26–W35, plus W2a, W18a, W18b, W19b, W4a, W4b)".
  §7: "the W1a–W1g, W2–W38 wiring table (the SAME 51 rows §1.2b/§6 list…)". §1.2b
  index: "the table holds 51 rows", with the amendment history "48 → 49 with W36;
  49 → 50 with W37; 50 → 51 with W38" (W36/W37 `resp_pending` set/clear, W38
  `amo_hold` release, all dated 2026-11-08).
- **Consolidation note (verified):** §6's test text is stale by exactly W36, W37, W38 —
  it enumerates only through W35 and asserts 48 — while §1.2b and §7 state 51. §7's
  claim that "§1.2b/§6 list" the same 51 rows is therefore false for §6.
- **What is wrong:** the census test that is supposed to mechanically guard the wiring
  table would fail against the current table (or, if it is not run, is silently wrong).
- **Impact:** the one mechanical guard on the parent's 51-edge wiring surface is out of
  date; a future row addition can again drift without detection.
- **Fix:** update §6 to 51 rows (W26–W38) with the same amendment-history accounting
  used for W33–W35, and correct §7 to state that §6 now lists 51.

### L-13 — [E-08 + F-09] `link_head`: the drain pop never advances it, and its reader / re-write rule are unstated (HIGH)

- **Where:** PSQ §2 (`link_head` row), §3.5 (drain cursor); VSQ §2
  (`entries[i].link_head` row).
- **Evidence:** PSQ §2: "This structure is its **sole writer**, and the writer edge is
  `write_addr` on the call that allocates the uop's **first** cflow." PSQ §3.5: "the
  cursor holds its current link node in its own state and reads the node's `link_next`
  before popping the node; it never re-reads a popped node's `link_next`" and
  "Deferred-node revisit rule: the cursor walks to the end of the list, then restarts
  from `link_head` (a new walk), re-encountering deferred nodes — the validation
  makes that restart safe." W4-F19(a): "on mismatch (the node was popped and recycled
  to a different uop), the cursor treats it as end-of-list and stops the walk." VSQ
  §2: "**Written by the PSQ and read by nothing in this structure:** the walk that
  follows the list is the PSQ's drain cursor (PSQ §3.5, `vsq_id` + link position)";
  "`link_head`, whose writer is the PSQ's first `write_addr` (one write per occupancy,
  on the first cflow's allocation — §2's row, PSQ §3.1)".
- **What is wrong (two halves):** (a) No rule in the PSQ file advances `link_head` (or
  unlinks a node) when its entry pops; §2 names `write_addr` as *the* writer edge,
  and the pop paragraph says only "pop the cursor past it, clear the ctrl entry". So
  after the first walk pops the head node, a restart from `link_head` follows a freed
  (possibly recycled) slot, the W4-F19(a) validation fails, the walk "treats it as
  end-of-list and stops" — and every deferred node later in the list (stale/Nacked,
  or replay-limbo) is never revisited. The entry then never fully drains, its
  FREE/DEALLOC never fires, and `vsq_free` never returns for it. The same gap leaves
  "link list empty" (the `drained` test, §1.2/§3.8) without an evaluation rule, since
  a popped node is never unlinked. (b) A replay-free + re-STA is the *same* occupancy
  (same VSQ entry, not re-allocated), so the first `write_addr` of the re-issue would
  be a second write in the occupancy, which the VSQ file's "one write per occupancy"
  rule forbids — leaving `link_head` pointing at the freed first-run entries. The
  VSQ file never states whether the PSQ drain cursor reads `link_head` at all (it
  says the cursor follows "`vsq_id` + link position", not the head).
- **Consolidation note (partially answered):** PSQ §2 line 125 does state "A replay-free
  clears the allocation facts the head names (Q1 reset list, §3.0/§3.1), and the
  re-STA allocation writes the head afresh; no head value survives a replay-free."
  That answers the re-write half from the PSQ side — but it contradicts the VSQ
  side's "one write per occupancy" rule unless "occupancy" is redefined per run, and
  it does not answer the pop-advance half (a) or the reader question.
- **Impact:** drain wedge: a uop with one deferred node followed by popped nodes can
  strand its tail permanently; and if any consumer follows `link_head`, the drain
  cursor walks a freed list after a replay (loss/duplication of cflow entries).
- **Fix:** state that a drain pop advances the VSQ entry's `link_head` to the next node
  (and reconcile §2's sole-writer sentence), or change the restart to resume from the
  cursor's saved first-deferred node instead of `link_head`; and either name the
  PSQ-side reader and state that re-STA re-writes `link_head` to the new run's first
  entry (reconciling "one write per occupancy" to mean per run), or delete the field
  and restate ADR §3's sentence as satisfied by the PSQ's own per-entry link state.

### L-14 — [E-07] `uop_drained` fires at the last pop, but the FREE condition requires the last response — two firing points for one event (HIGH)

- **Where:** PSQ §3.5; §1.2; §6 `test_accept_release.py`.
- **Evidence:** §3.5 pop paragraph: "A VSQ entry with several cflows fires once per
  entry, on the pop of the last of its link list (the 'fully drained' condition
  above), never per cflow." Same section, fully-drained sentence: "A VSQ entry is
  **fully drained** when its whole link list is drained AND freed AND all its resps
  have arrived (`resp_pending` clear — F05(d))." §6 `test_accept_release.py`: "the
  `resp_pending` clear releases the VSQ entry's resp-wait, so the entry frees when
  its last resp arrives (F05(d))."
- **What is wrong:** the pop happens at D-Cache **accept**; the last response arrives
  ≥1 cycle later (ADR 0045: "the response now arrives at Sbuffer absorb (accept + 1
  FIFO transit)"). The pop paragraph mislabels the last pop as "the 'fully drained'
  condition above", but the three-conjunct condition cannot hold at the pop.
  §1.2/§3.5 simultaneously call `uop_drained` "the FREE/DEALLOC source the VSQ's
  §3.2 #1a consumes". If the VSQ frees at the pop, the entry can be recycled while
  responses are still outstanding — and the outstanding-beat table attributes a late
  response by tag to `(tid, vsq_id)` and clears `resp_pending` "for that entry",
  which by then may be a **different** uop on the recycled id, corrupting the new
  occupant's resp-wait. If instead the VSQ free waits for the last resp, then
  `uop_drained` is only an arming event and is not the free event as §1.2/§3.5 state
  — and the `retire_ready` settled escape follows whichever one is real, which the
  spec never says.
- **Impact:** VSQ-id recycle alias on the response path, or a permanently ambiguous
  free/settling point for the `retire_ready` frontier.
- **Fix:** pick one: fire `uop_drained` at the last **response** (not the last pop), or
  make the VSQ free explicitly two-stage (pop arms it, `resp_pending` clear releases
  it) and state that a `vsq_id` is not recycled until its resps land.

### L-15 — [F-01] VectorLSQ §2 states a segment `uopNum` formula that contradicts Block §2.1, and its own formula violates the `≤ 8` bound it asserts (HIGH)

- **Where:** VectorLSQ §2, `uopNum` row; Block §2.1.
- **Evidence:** VectorLSQ §2: "Block §2.1's `uopNum` = `max(1, LMUL×EEW/SEW, LMUL) ×
  (nf+1)` for segments (widening forms: `LMUL×2`), **`≤ 8`**". Block §2.1 (line 190)
  is kind-split: "`max(1, LMUL×EEW/SEW, LMUL)` for non-segment instructions,
  `(nf+1) × max(1, LMUL×EEW/SEW)` for unit-stride segment instructions,
  `(nf+1) × max(1, LMUL)` for indexed segment instructions".
- **What is wrong:** VectorLSQ takes the *non-segment* max (which includes the `LMUL`
  term) and multiplies it by `(nf+1)` for *all* segments. Counterexample
  (unit-stride segment, LMUL=4, EEW=8, SEW=32, nf=3): Block gives
  `(3+1) × max(1, 1) = 4` uops; VectorLSQ gives `max(1, 1, 4) × 4 = 16` — exceeding
  its own `≤ 8` for a combination Block §2.1 regards as legal. The parenthetical
  "(widening forms: `LMUL×2`)" is also undefined (it does not appear in Block §2.1's
  formula).
- **Consolidation note (verified):** both formulas confirmed verbatim by grep.
- **Impact:** any reader, test, or decoder-contract check deriving uop counts or the
  kind-split legality bound from this file gets the wrong count. Mitigation: the free
  edges use time-last and never consult `uopNum` (U-F19), and the legality bound lives
  in Block §2.1, so the blast radius is this file's statement plus anything that
  trusts it — not the free-edge logic itself.
- **Fix:** replace the row with Block §2.1's kind-split formulas verbatim (cite, do not
  restate), and delete or define the "widening forms" parenthetical.

### L-16 — [F-02] VectorLSQ §3.4 addressing formulas omit the per-uop chunk offset; `e` is used for both a per-uop-local destination offset and a memory address (HIGH)

- **Where:** VectorLSQ §3.4 (addressing-mode table + destination byte offsets).
- **Evidence:** "`UNIT_STRIDE` | `base + e × (EEW/8)`"; "for `SEGMENT`, `e = k` **within
  this uop's own `field_idx`**"; "`SEGMENT(nf)` |
  `base + (e × (nf+1) + field_idx) × (EEW/8)`"; "an element-mode flow `e` targets byte
  offset `e × (EEW/8)` inside the destination register (loads) / source (stores)".
  LoadUnit §3.1a #1 defines participation with the term "`[chunk_idx·(VLEN/SEW),
  (chunk_idx+1)·(VLEN/SEW))` — the third term is the uop's element range, the term
  §20 G-13 makes obligatory once `vl`/`vstart` are instruction-level".
- **What is wrong:** `e` is defined per-uop ("ranges over the uop's `VLEN/EEW`
  elements"), and no row contains a term for the uop's own element offset. But the
  uop's element range is a function of `chunk_idx`. Concrete aliasing: VLEN=128,
  EEW=32, unit-stride, LMUL=2 — uop 0 (`chunk_idx`=0) and uop 1 (`chunk_idx`=1) both
  compute `base + e×4` for `e ∈ [0,4)`, so elements 4–7 are never accessed and
  elements 0–3 are accessed twice. For segments the same alias needs same `field_idx`
  with different `chunk_idx` (a field split across chunks at LMUL>1). The
  destination-offset use of `e` is correct (one uop writes exactly one VLEN register),
  so one symbol is doing two jobs — local for the destination, global for the address
  — without the conversion being stated.
- **Impact:** a cflow former built from §3.4 alone (this file claims "the formulas live
  here; the loop packaging does not") produces wrong addresses: duplicated accesses
  and missing elements. The consuming specs may be right (LoadUnit §3.1a #1 has the
  range term), but the normative home of the formulas is wrong.
- **Fix:** define `e_global = chunk_idx·(VLEN/EEW) + e_local` in EEW flow space
  (equivalently the SEW range LoadUnit states, converted by `EEW/SEW`), and use it in
  every address row — e.g. unit-stride `base + e_global × (EEW/8)`; segment
  `base + (e_global × (nf+1) + field_idx) × (EEW/8)` — and state that destination
  byte offsets stay per-uop-local while addresses are global. State the
  `(field_idx, chunk_idx) → uop` mapping in one place.

---

## 2. MEDIUM findings

### L-17 — [A-02] NC carve-out's stated rationale is false; its real soundness argument is unstated (MEDIUM)

- **Where:** Block §0 `cflow-resident`/`raw-check-complete` row; §6.4a step 2; RAW §0, §6.
- **Evidence:** "The `has_exception`/NC carve-out therefore applies AT or AFTER STA, not
  before — post-STA it is sound ("this store never needs an address"), pre-STA it is
  not)"; "A `has_exception`/NC store fires none and its check is **vacuously
  complete** (no address to check — §14 G-1's carve-out)."
- **What is wrong:** an NC store **does** have an address — it translated, holds a PA,
  and writes memory at it. "No address to check" / "never needs an address" is true
  only for `has_exception` (faulted, never writes). The carve-out lumps the two
  together under a false rationale. The spec correctly guards the *retire-gate* half
  (the `sta_done` conjunct, M1, so the gate cannot open pre-STA), but the *nuke* half
  is unguarded by anything stated: a younger load can complete ahead of a pre-STA NC
  store (the R5 design explicitly permits loads to complete ahead of invisible stores,
  with the nuke as the repair), and when the NC store reaches STA it fires no RAW
  query, so the load's registration releases silently with no nuke.
- **Why it is not (yet) a verified functional hole:** the carve-out is sound **if**
  memoryType is PA-keyed — `memoryType` is "produced by the DTLB response (PMA table
  + PTE PBMT)" (§0 `memoryType` row), i.e. a function of the physical address/page,
  so any load to the same PA is itself NC and therefore head-held (G-44: NC/device
  loads issue only at the ROB head, after the older store retired), and once the store
  is PSQ-resident the forward/C_FF path covers the retire-but-not-yet-drained window.
  But that argument appears **nowhere** in the parent spec or in RAW §0, and it
  depends on the further assumption that no PA is ever accessed with two different
  memory types (no PBMT aliasing with different PTEs for the same PA), which is also
  unstated.
- **Impact:** an implementer or future reviewer following the stated rationale could
  mis-extend the carve-out (e.g. to any store "with no address to check"), which would
  introduce a real same-address RAW violation; conversely, the missing aliasing
  assumption is a latent correctness dependency.
- **Fix:** replace "no address to check" with the true argument in Block §0 I18, §6.4a
  step 2, and RAW §0: (i) memoryType is PA-keyed, so a same-PA load is NC; (ii) NC
  loads are head-held (G-44), so no load can complete ahead of a pre-STA NC store;
  (iii) post-STA the forward/C_FF path covers the retire-not-yet-drained window. State
  the no-PBMT-aliasing assumption explicitly as an architectural assumption, and say
  where it is owned (ISA/PMA level, not this block). See also L-61 (NC forwarding).

### L-18 — [A-03] Self-containment overclaim in the header (MEDIUM)

- **Where:** Block header; §9.
- **Evidence:** "Self-contained: every rule needed to implement this block is stated here
  or in one of the 14 sub-block / injection specs it maps (§4); a reader needs no v1
  spec and no XiangShan source".
- **What is wrong:** operative definitions are cited, not restated — the six frontiers
  (→ PSQ §3.8), the participation formula (→ LoadUnit §3.1a #1), the retire gate (→
  VSQ §3.2 #1b), the credit mutators (→ PSQ §3.0). That is fine as a mapping claim,
  but the header claims more than the file delivers, and §9 lists six further
  dependencies outside the mapped set as parked/owed (plan-set R9 authority, ADR
  0043/0057/0058, DTLBProbeCL v1 addendum, MMU, Commit/ROB, IQ, WriteBack, ReadOperand,
  Dispatch). A reader *does* need those to implement the block.
- **Impact:** a reader takes the header at face value and misses load-bearing rules that
  live elsewhere.
- **Fix:** soften the header to "self-contained within the mapped set plus the §9
  dependencies" and list the cited-not-restated homes explicitly in the header.

### L-19 — [A-04] MergeBuffer arbitration: the `rob_idx` half has no wrap discipline (same bug class as the already-fixed `entry_id` half, C-F01) (MEDIUM)

- **Where:** Block §6.4 step 4; §3.5(a) #3; MB §3.2 #6.
- **Evidence:** parent §6.4 step 4 — "oldest (rob_idx, entry_id) first, ascending entry_id
  for siblings"; §3.5(a) #3 — "oldest-rob_idx-first, tie-broken by ascending uopIdx".
  MB §3.2 #6: "Within one tid, records order oldest-first by (rob_idx, entry_id) —
  the sibling tiebreak is the wrap-aware VLQ-age test `is_before(a.entry_id,
  b.entry_id)` (Block §0's predicate row, over the `LQIdW` age key …), not raw numeric
  ascending".
- **What is wrong:** only the `entry_id` half is made wrap-aware (`is_before` over
  `LQIdW`). The `rob_idx` half's comparison is never named anywhere in the parent spec
  or in MB §3.2 #6. A raw numeric `rob_idx` comparison inverts across a ROB wrap, so
  the "oldest-first" order is wrong for exactly the entries straddling the wrap — the
  same defect class as C-F01, which was fixed for `entry_id` only.
- **Impact:** vector load records admitted in the wrong age order across a ROB wrap; a
  younger record can overtake an older one in the MergeBuffer, corrupting the per-uop
  participation accounting and the fault-resume `vstart` computation.
- **Fix:** state the `rob_idx` comparison as `is_before` over the extended ROB age key
  (`ROBIdxW+2`, published by the ROB per §0's predicate row, W2-PF04(a)) in §6.4 step
  4, §3.5(a) #3, and MB §3.2 #6 — i.e. the full order is `is_before` on `rob_idx`,
  tie-broken by `is_before` on `entry_id`.

### L-20 — [A-05] `e0` in `vl_eff` is undefined (MEDIUM)

- **Where:** Block §0 `vl_eff` row; MB §3.4 #3 (same use).
- **Evidence:** "`vl_eff:= fault_elem` when `fault_elem ∈ (e0, vl)`". MB §3.4 #3 also uses
  `fault_elem > e0`.
- **What is wrong:** `e0` is defined nowhere in the parent spec (nor, as checked, in the
  MergeBuffer spec). Trap-vs-truncate on a resume with `vstart > 0` depends on whether
  `e0` is the first attempted element (`vstart`) or element 0.
- **Impact:** a vector fault resume with nonzero `vstart` can truncate where it should
  trap (or vice versa) — wrong `vl`/`vstart` on resume, i.e. wrong architectural state
  after a fault.
- **Fix:** define `e0` in §0 (presumably `e0 := vstart`, the first attempted element of
  this uop) and state the trap-vs-truncate rule for `fault_elem ≤ e0` vs
  `fault_elem > e0`.

### L-21 — [A-06] `vstart` resume formula: the unit of `elem` is unstated (breaks for EEW ≠ SEW) (MEDIUM)

- **Where:** Block §6.4a step 5.
- **Evidence:** "`vstart = chunk_idx·(VLEN/SEW) + elem`, where `elem` is the faulting
  element's index within the uop".
- **What is wrong:** no unit is stated. For widening/narrowing modes (EEW ≠ SEW) the
  faulting *memory-element* index and the SEW-unit `vstart` differ by the EEW/SEW
  ratio; the conversion is not given.
- **Impact:** wrong `vstart` on a faulting widening/narrowing vector load/store — the
  resume restarts at the wrong element, skipping or re-executing elements.
- **Fix:** state the unit of `elem` (SEW units, with the EEW→SEW conversion for
  widening/narrowing) or define the formula directly in memory-element units with the
  conversion spelled out.

### L-22 — [A-07 + B-14] Scalar admission vs head-priority: the spec contradicts itself (MEDIUM)

- **Where:** Block §0 NSQ row; §0 I1; LSQParentCL §3.1 #2; §3.6 rule 0.
- **Evidence:** §0 NSQ row — "a newly-dispatched store is admitted only when its own
  thread's promotion head is empty OR that head's promotion fits this cycle" (stated
  generally, for a store). I1 Check — "this conjunction is the VECTOR-STORE admission"
  (scalar admission is "Parent §3.1 #2's scalar item"). Parent §3.1 #2's scalar item —
  "a free_credits reading below nsLsElem parks the store in the NSQ" (no head-priority
  term shown). Parent §3.6 rule 0 scope note: "under the all-store FIFO every head
  reference in this closure reads over store uops of both kinds, and rule 1's scalar
  inclusion extends the priority claim to scalar arrivals." Rule 0's own text says
  "vector store" while the admission conjunction applies the term per request.
- **What is wrong:** the architecture (per Parent §3.6's scope note) does apply the G-28
  head-priority term to scalar arrivals — that question is closed. But the *Block spec*
  contradicts itself: §0 states the rule for any store, I1 qualifies the conjunction
  as vector-only, and the scalar item it points to does not show the term. A reader
  implementing from I1 + Parent §3.1 #2 alone would admit scalar stores ahead of a
  parked vector head.
- **Impact:** if built per I1, scalar arrivals starve a parked vector promotion head —
  the exact liveness hazard G-28 exists to prevent.
- **Fix:** state once, in §0's NSQ row and I1, that the head-priority conjunct applies
  to **all** store admissions (scalar and vector); make Parent §3.1 #2's scalar item
  carry the term explicitly instead of relying on a scope note in §3.6; reword the
  [g-P11] closure's "vector store" to match.

### L-23 — [A-08] "The first five frontiers share the same barrier clause" is false (MEDIUM)

- **Where:** Block §0 VSQ-id frontiers row; §0 `data_ready` row; §0 `retire_ready` row.
- **Evidence:** frontiers row — "the first five share the same sta_done conjunct, same
  settled escape, same barrier clause — resp_frontier, the sixth, is accept/resp-based".
  `data_ready` row — "carries no barrier clause: a placeholder has no store bytes to
  be data-ready for, and sq_empty's own barrier conjunct (PAR-5, §3.6) guards the empty
  case." `retire_ready` row — "A zero-cflow placeholder never enters the set either
  (BLK-1)... its retire gate is exactly barrier_processed".
- **What is wrong:** the `sta_done` conjunct is indeed shared by all five, but the barrier
  treatment is not: `st_addr_ready` and `visibility` carry a barrier clause in the
  fold; `data_ready` carries **no** barrier clause (guarded instead by `sq_empty`'s
  PAR-5 conjunct); `retire_ready` excludes placeholders from the candidate set and
  gates separately on `barrier_processed` — an exclusion plus a separate gate, not a
  fold clause.
- **Impact:** a reader implementing "the same barrier clause" on all five frontiers would
  be wrong for `data_ready` (spurious barrier stall of the C_FF wake) and for
  `retire_ready` (double-gating or misplaced gating of the retire walk).
- **Fix:** rewrite the frontiers row to list the barrier treatment per frontier (fold
  clause for `st_addr_ready`/`visibility`; no clause for `data_ready` with the PAR-5
  guard named; exclusion + separate gate for `retire_ready`).

### L-24 — [A-09] Effective vector concurrency caps are never composed (MEDIUM)

- **Where:** Block §3.5(a) #2; §3.5(c); §2.6.
- **Evidence:** load admission includes `mb_free_count` (§3.5(a) #2, §6.4 step 1);
  "VStdEntries 8 caps vector stores in STD delivery" (§3.5(c)); MergeBufferSize 16
  parity / 8 minimal; VLQ 120 / VSQ 128.
- **What is wrong:** the headline queue depths (VLQ 120, VSQ 128) suggest ~120 vector
  uops in flight, but the binding constraints are far smaller — ≤16 vector load uops
  (MergeBuffer) and ≤8 vector stores in STD delivery — and no composed effective bound
  is stated anywhere.
- **Impact:** performance expectations and bottleneck analysis based on VLQ/VSQ depths
  will be wrong by an order of magnitude; a reader cannot tell whether vector
  throughput is MB-bound, STD-bound, or queue-bound without composing it themselves.
- **Fix:** state the composed effective bounds in §2.6 (e.g. "effective vector-load
  concurrency = min(VLQSize, MergeBufferSize) = 16; effective vector-store STD
  concurrency = VStdEntries = 8") and say which is binding.

### L-25 — [A-10] PSQ-full search: the effect of `psq_resv_ptr` retreat on already-granted entries is unstated (MEDIUM)

- **Where:** Block §6.4a step 4; §0 `psq_resv_ptr` row; PSQ §3.2.
- **Evidence:** §6.4a step 4 — search window "(W, psq_resv_ptr]", youngest-first,
  `¬canWB` required; "with no in-range victim the waiting store self-replays (STA-side
  wait for whole-run fit)". PSQ §3.2: "an empty result on a park-triggered search
  cancels the parking uop and retreats psq_resv_ptr to pre-W (§3.2) — the retreat
  frees the parking uop's data-only park in the same pass"; "an empty search debits
  eorn and retreats psq_resv_ptr to pre-W for a cancel + fresh re-promotion replay".
- **What is wrong:** the parent spec states the pointer "retreats only on the PSQ-full
  search" but never says what the retreat does to entries granted in
  `(W, psq_resv_ptr]` — whether their scheduling grants are revoked (and they must
  re-promote) or whether the retreat only moves the gate over ungranted positions.
  The PSQ text ties retreat to cancel + fresh re-promotion of the waiting uop, but the
  effect on the in-window entries is not stated in either file as checked.
- **Impact:** if grants are silently revoked, the re-promotion traffic and the STA-side
  wait interaction (younger-store STA gating via `psq_resv_ptr`) are unspecified; if
  they are not revoked, the "retreat to pre-W" wording is misleading about what the
  pointer means.
- **Fix:** state in §6.4a step 4 (and PSQ §3.2) whether retreat revokes in-window grants
  and how the STA-side wait for whole-run fit interacts with the retreated gate.

### L-26 — [B-06] Re-promotion record: "new load-index key" (W18a, §3.7 #2) vs "SAME `lq_idx`" (§3.7 #8, W1b) (MEDIUM)

- **Where:** LSQParentCL §1.2b W18a; §3.7 #2 and #8; §1.2b W1b.
- **Evidence:** W18a: "the NSQ re-promotion latches a fresh record for a deallocated AMO
  load half — same record shape, new load-index key". §3.7 #8: "the re-issue always
  keeps the SAME `lq_idx` — no fresh index is ever taken and the second caller (W1b)
  is eliminated". W1b: "the NSQ re-promotion no longer allocates a fresh load index —
  the AMO load half's entry is held past completion, so there is no completed corner
  and the re-issue always reuses the held index".
- **What is wrong:** direct contradiction about the re-promotion record's key. Either
  the fresh record is keyed by a new `lq_idx` (W18a/#2) or it reuses the held one
  (#8/W1b); both are stated as ruled.
- **Fix:** align W18a and §3.7 #2 to the held-index ruling ("fresh record, same key")
  and delete "new load-index key".

### L-27 — [B-07] `IORN` / `eorn` are used but never defined (MEDIUM)

- **Where:** LSQParentCL §3.1 #2, "Scheduling gate and over-reserve threshold" paragraph.
- **Evidence:** "outstanding reservations must stay below `PSQSize + eorn`, equivalently
  the `free_credits` counter must stay above `IORN − eorn`, where `eorn` is a separate
  counter initialised to `IORN` (the initial over-reserve allowance) and `ORBSize` is
  the over-reserve depth parameter."
- **What is wrong:** neither `IORN` nor `eorn` is defined anywhere in this file — no value,
  width, reset value, or owner — and the only pointer is "the retreat debit and
  drain-pop-only recovery rules for that counter live in PSQ §3.0". The relation to
  `ORBSize` (credit init is `PSQSize + ORBSize`) is unstated: is `IORN == ORBSize`? Is
  `eorn` the remaining over-reserve allowance? A reader cannot implement the threshold
  form.
- **Fix:** define `IORN`/`eorn` here (value, owner, update rules) or delete the paragraph
  and cite PSQ §3.0 as the sole home of the threshold.

### L-28 — [B-08] PSQ `do_allocate` sees `count = 1` (§1.1) vs an aggregated `count ≤ 3` (§3.5) (MEDIUM)

- **Where:** LQSupport §1.1 PSQ clause vs §3.5 "Consumer stages".
- **Evidence:** §1.1: "so the PSQ instance's `do_allocate` sees `count = 1` on every call
  and `psLsElem` is the number of calls, not a payload length." §3.5: "aggregates each
  cycle's `write_addr` allocations into ONE `do_allocate(count)` per FreeList instance
  per cycle (C-D11 … — `count` = that cycle's allocations from that list, ≤ 3 ≤
  `alloc_width`)".
- **What is wrong:** the same interface is given two different counts. The two sentences
  can be reconciled (per-call previews of 1, one aggregated confirm per cycle), but as
  written §1.1 asserts the confirm itself sees 1.
- **Fix:** state one form everywhere: per-`write_addr`-call `allocate_slot` previews of
  one slot, plus a single aggregated `do_allocate(count ≤ 3)` confirm per instance per
  cycle; correct §1.1's sentence.

### L-29 — [B-09] Prealloc "headroom" and `prior_confirmed_this_cycle` are undefined (MEDIUM)

- **Where:** LQSupport §1.1 `can_allocate` row and pre-alloc mode paragraph.
- **Evidence:** "`can_allocate` is the registered form — it reflects last cycle's
  occupancy, so a prealloc consumer must leave headroom rather than judge fullness
  exactly". Signature: "`(offset) → bool` — `headPtr + prior_confirmed_this_cycle +
  offset < tailPtr`".
- **What is wrong:** no headroom quantity is given (how much? one cycle's allocation
  width? the maximum in-flight `do_allocate`?), and `prior_confirmed_this_cycle` is
  never defined — who tracks it, and how do two concurrent previewers share it without
  both being handed the same slot? RAW is the only prealloc consumer, so the gap is
  narrow, but the primitive's contract is unimplementable as written.
- **Fix:** define the headroom (e.g. one cycle's `alloc_width`) and the
  `prior_confirmed_this_cycle` accounting, or delete the registered form and use exact
  judgments everywhere.

### L-30 — [B-10] Hashed/partial-PA keys truncate the address with no stated width and no fail-safe argument per match kind (MEDIUM)

- **Where:** LQSupport §3.1, §3.2, §3.3.
- **Evidence:** §3.1: "`low[i] = paddr[6+i] ^ paddr[49−i]`",
  "`high[i] = paddr[6+i] ^ paddr[17+i] ^ paddr[28+i] ^ paddr[39+i]`". §3.2: "Key =
  `paddr[27:4]`". No physical-address width (`PAddrW`/`PAddrBits`) is stated anywhere
  in this file, and a search of the parent Block spec's §0/§2 rows found no `PAddrW`,
  `PAddrBits`, or Sv39/48/57 statement either.
- **What is wrong:** any address bit above 49 (RAR) or above 27 (RAW) is dropped, so
  distinct lines alias. The spec asserts "bit-identical match semantics to XS is the
  hard requirement" but never states the soundness direction per kind. Kind-1
  (`violation_match`) false positives are fail-safe (spurious nuke/replay, performance
  only). Kinds 2 and 3 (`release_violation_match`, `release_match`) are release-direction
  matches: a false positive acts to release/mark an entry early, and the spec never
  shows why that cannot cause a missed ordering violation. A 16-bit hash over a 44-bit
  line space collides routinely at 96 RAR entries.
- **Impact:** if the release direction is not fail-safe, the RAR mechanism can miss a
  real violation — a memory-ordering hole, not a performance loss.
- **Fix:** state `PAddrW`, state the fail-safe direction per match kind (and the argument
  for kinds 2/3), or widen the keys to cover the full line address. See also L-39
  (RAW ≥28-bit aliasing) and L-90 (parent's missing over-match-only statement).

### L-31 — [B-07 + D-14 + E-13] `eorn`: undefined in three files, and its invariant vs `free_credits` is unproven and drifting (MEDIUM)

- **Where:** LSQParentCL §3.1 #2; StoreUnit §3.5 #4, §3.7; PSQ §3.0.
- **Evidence:** Parent: see L-27. StoreUnit (twice, identical sentence): "The search
  debits eorn by the parking uop's claim like STA's (RULED 2026-11-01)." A grep over
  the StoreUnit file returns only these two occurrences; no definition, no field, no
  §2 row. PSQ §3.0: "Definitions (proof owed — no proof is claimed here): …
  the identity `IORN = ORBSize` is stated as such; the debit is global and
  cross-thread … The proof of these readings is owed (it rides the
  conservation/liveness proof)." Also: "The debit fires per empty-search event
  (derivation — no once-per-uop guard is invented; saturation and accept-pop recovery
  bound repeated debits)" and "replay-free and cancel-free do **not** credit the
  counter."
- **What is wrong:** `eorn` is debited on retreat/empty-search and recovered only by
  accept-pop, while `free_credits` is recovered by cancel and replay-free too — so the
  two counters drift apart after any cancel/replay storm, and the admission threshold
  (`PSQSize + eorn`) can sit below the credit balance for an unbounded stretch with no
  stated recovery except future accept-pops. Repeated empty searches for one uop debit
  repeatedly (bounded only by saturation at zero). The replay-search accounting in
  StoreUnit has an undefined debit term; an implementer cannot tell what is debited.
- **Impact:** admission throttling with no proven bound; no deadlock (the threshold
  floors at `PSQSize`), but the adaptive mechanism's behavior is unproven by the file's
  own admission.
- **Fix:** define `eorn`/`IORN` once (value, owner, update rules — the PSQ §3.0
  `IORN = ORBSize` identity is the candidate home), prove the `eorn`/`free_credits`
  invariant, or fold the adaptive throttle into the credit counter's threshold and
  delete the second counter. Replace StoreUnit's "eorn" with the actual counter/pool
  name if it is not this counter.

### L-32 — [B-11] StoreSet `xor_fold_hash` has no formula (MEDIUM)

- **Where:** StoreSetCL §2 `state_ssit` row; §3.1 #1.
- **Evidence:** "`idx = xor_fold_hash(pc, tid) & (SSITEntries-1)` (XS §11.1…)". The
  function is never defined — no fold formula, no width, no bit positions. Contrast
  LQSupport §3.1/§3.2, which give exact bit-level hash formulas.
- **Fix:** give the fold formula or cite the exact XS/gem5 definition by file and line.

### L-33 — [B-12] SSID exhaustion is unspecified (MEDIUM)

- **Where:** StoreSetCL §3.2 #2.
- **Evidence:** "both SSIT slots ← one shared SSID — the store's if it already had one,
  else the load's, else a freshly allocated one (allocation policy is
  implementation-defined — lowest-free/round-robin; the only contract is linkage)."
- **What is wrong:** there are only `LFSTEntries` (64) SSIDs. No behavior is specified
  when all are live and a new violating pair needs one: is training dropped, is the
  oldest SSID stolen (with what LFST invalidation), or is an SSID shared? The training
  path has an unhandled full case.
- **Fix:** state the full case (e.g. drop training and count it, or steal-with-invalidate)
  and add it to §6's test obligations.

### L-34 — [B-13] StoreSet partitioning is told three different ways (MEDIUM)

- **Where:** StoreSetCL §2 `state_storeList` row; §3.1 #1; §5.
- **Evidence:** §2: "all four of this block's per-tid structures are indexed by the
  caller's `tid` first". §3.1 #1 (U-PF05): "SSIT is ONE shared table …; LFST is ONE
  shared table …; `storeList` is per-thread". §5: "No per-thread SSIT partitioning —
  `tid` is carried but not used for indexing", amended in the same bullet ("tid is now
  folded into the PC index hash … the v1 'not used for indexing' clause … is
  superseded").
- **What is wrong:** "four per-tid structures" names nothing — SSIT and LFST are shared
  tables by §3.1 #1, so they are not per-tid structures, and no enumeration of four is
  given anywhere. §5 retains the superseded claim alongside its supersession.
- **Fix:** one partitioning table (SSIT shared + hash-fold; LFST shared + owner-tid
  field; `storeList` per-thread; counters per-thread or shared, stated once) and delete
  the "four" claim and the superseded §5 sentence.

### L-35 — [B-15] `reserve_credits` multiplicity vs I5 (MEDIUM)

- **Where:** LSQParentCL §1.2b W1f; §3.1 #2.
- **Evidence:** W1f: "`reserve_credits(tid, [(tid, vsq_id, nsLsElem)] ≤ 2)` — two at the
  ruled draw-rate width". §3.1 #2: "`(tid, [(vsq_id, nsLsElem)] ≤ 2)` per call …
  (≤ `StoreInsertPorts` reservations per cycle across calls)".
- **What is wrong:** "≤ 2 per call" but "≤ `StoreInsertPorts` reservations per cycle
  across calls" implies multiple calls per cycle to the same interface, which
  contradicts I5 (≤ 1 call per interface per cycle) unless the calls ride distinct
  per-port interfaces — which the spec never says.
- **Fix:** state the call multiplicity explicitly (one call carrying ≤ 2 reservations, or
  one call per insert port).

### L-36 — [B-16] `bc_free_sq_entries` overstates admissible scalar stores 2×; Rename's contract on refusal is unstated (MEDIUM)

- **Where:** LSQParentCL §3.4 status table; §8 [g-7]; §3.1 #3.
- **Evidence:** §3.4: "`bc_free_sq_entries[tid] = min(VSQ_free[tid],
  free_credits_global)`", with "each scalar store reserves `nsLsElem` = 2 credits, so
  the tight count is `min(VSQ_free[tid], ⌊free_credits_global/2⌋)`; this published
  figure is the looser min and is an early-indication gate only".
- **What is wrong:** the published figure is the one Rename consumes, and it is optimistic
  by up to 2×. The spec never states what Rename does when the loose figure admits a
  dispatch bundle the LSQ then refuses (IQ stall? dispatch retry? dropped?). §3.1 #3
  adds that "an over-capacity insert that slipped past the broadcast is a hard raise
  inside the method", so the boundary between normal `rdy()` refusal and a hard raise
  for Rename-driven over-admission is unstated.
- **Fix:** publish the tight figure, or state Rename's contract on refusal and the exact
  condition that distinguishes refusal from the hard raise.

### L-37 — [B-17] StoreSet `addr_ready` is write-only state (MEDIUM)

- **Where:** StoreSetCL §3.3 zero-participation paragraph; §2 invariant #1.
- **Evidence:** "`addr_ready` has no operational reader anywhere in the set — invariant
  §2 #1(b)'s `addr_ready == False` read is definitional (the untranslated conjunct),
  not a runtime consumer".
- **What is wrong:** a per-entry FF bit, set once per store uop (and cleared on replay),
  that no runtime logic reads. It exists only to make an invariant statable.
- **Fix:** delete the field (keep the invariant as a statement about the
  translation-clear edge), or name a real consumer (e.g. a verification/debug read).

### L-38 — [B-18] `mdp_wakeup` batch overflow: drop or queue? (MEDIUM)

- **Where:** StoreSetCL §3.3 step 2.
- **Evidence:** "payloads from multiple STA instances completing in one cycle are batched
  up to `DependentBroadcastWidth` per `tid` (Block §2)."
- **What is wrong:** the bound is stated but the overflow behavior is not. More stores can
  complete in one cycle than the width allows (up to `storeAddrPorts + VStoreAddrPorts`
  STA completions); the excess is either dropped or queued, and the spec says neither.
  Dropping is safe (the wake is spurious-benign and the LRQ frontier poll is the
  backstop) but must be stated.
- **Fix:** state overflow = drop (safe by the poll backstop) and bound the completion
  fan-in, or add the queue and its depth.

### L-39 — [B-19] NSQ promotion is strictly FIFO, one grant per cycle, with no bypass or multi-grant path (MEDIUM)

- **Where:** LSQParentCL §3.6 rules 1/2/4.
- **Evidence:** rule 2: "the head promotes first (one per cycle — `FreeList`-bound)".
  Rule 4: "an NSQ entry promotes when its own owner has credits". Rule 1: "an entry
  whose turn has not come holds its position".
- **What is wrong:** no bypass: an entry whose own credits are available cannot promote
  past a blocked head (e.g. a parked vector head waiting for a large credit), even
  when the head's own owner's credits are unavailable and the later entry's are. One
  grant per cycle against a dispatch rate of up to `StoreInsertPorts` stores per cycle
  makes NSQ drain a structural bottleneck after a squash recovery (128 entries × 1
  grant/cycle = 128 cycles to re-promote a full NSQ).
- **Impact:** head-of-line blocking on the promotion path, plus a slow squash-recovery
  ramp.
- **Fix:** either allow bypass when the head's owner lacks credits (with a per-owner
  fairness bound), or grant multiple promotions per cycle (bounded by the credit
  pool's per-cycle debit width), and state the chosen policy.

### L-40 — [C-04] RAW P1 has no entry-liveness re-check, although §3.2 #2 claims the squash mark kills the P1 match (MEDIUM)

- **Where:** RAW §3.3 P1, §3.2 #2, §4 intra-pass order.
- **Evidence:** §3.3 P1: "`match[i] = need_check[i] ∧ violation_match(S.key, cam[i],
  S.whole_line) ∧ overlap_match(S.byte_present, mask_cam[i])`" — no `allocated[i]` or
  mark conjunct. §3.2 #2: "The mark makes the entry **LOGICALLY DEAD at the mark**
  (ADR §20 G-42): dead to every test the moment it lands — §3.3's P0 `allocated[i]`
  candidate gate, **the P1 match**, §3.1's fold — **no registration of a marked entry
  can fire or be compared**". §4, step 6: "P1 of the previous cycle's latched
  contributors (**all of them, in parallel**)".
- **What is wrong:** the P0 gate only helps if the squash lands *before* the P0 latch.
  A squash landing at cycle N+1 step 1 — which the intra-pass order applies before P1
  at step 6 — has no stated effect on the `need_check` latched at cycle N: P1 reads
  the latched `need_check`, the committed CAM key and mask (freeing never writes
  keys), and nothing else. The same hole covers revoke: the `willRevoke` mask is
  same-cycle-only (revoke at N, P0 at N), so a P0 latched at N−1 whose entry is revoked
  at N still matches at P1 in cycle N+1.
- **Impact:** a stale nuke for an already-squashed load (redundant re-squash of an
  already-refetching range — benign only if the parent/Commit drops it by `sre_id`,
  which no section in this file states) and, worse, a `violation(store_vsq_id,
  load_pc)` StoreSet training event for a violation that no longer exists — a false
  dependency learned. §3.4 trains "once per PRESENTED payload", so a stale nuke trains.
- **Fix:** add a liveness conjunct to the P1 match (`allocated[i]` re-read, or
  equivalently ¬squash-marked ∧ ¬revoked-since-P0), or state explicitly that P1 reads
  the post-step-1 mark and that the parent drops stale nukes by `sre_id`; add a test
  (squash, and separately revoke, landing between P0 and P1 → no nuke, no training).

### L-41 — [C-05] The RAW CAM key ignores PA bits ≥ 28: deterministic aliasing at 256 MB stride (MEDIUM)

- **Where:** RAW §0; LQSupport §3.2/§3.3.
- **Evidence:** LQSupport §3.2: "Key = **`paddr[27:4]`**"; §3.3 kind 1: the line check
  compares "`entry_key[23:2] == query[23:2]`" = `paddr[27:6]`. Contrast, LQSupport
  §3.1: the RAR hash folds "`paddr[6..49]` … covers `paddr[6..49]` once each".
- **What is wrong:** two lines whose PAs differ only above bit 27 alias on *every*
  access — not random 2⁻²² noise but a systematic stride cliff. The set contemplates
  PAs to at least bit 49 (the RAR hash's coverage), so on any configuration with PA
  wider than 28 bits this is real. The spec's "false positives accepted (XS §7.3
  parity)" does not distinguish random hash collisions from deterministic stride
  aliasing, and no PA width is stated in these three files, so a reader cannot compute
  the aliasing rate.
- **Impact:** correctness-preserving (false positives → spurious nukes only), but a
  workload with arrays/buffers at 256 MB stride, or a large array with a 256 MB period,
  gets a spurious nuke per overlapping store→load pair — a performance cliff, not
  background noise.
- **Fix:** XOR-fold the high PA bits (e.g. `paddr[49:28]`) into the stored 24-bit key —
  same CAM width, a few XOR gates — or state the assumed PA width and bound the
  aliasing (e.g. "PA ≤ 28 bits in this configuration", which would contradict the RAR
  hash's 49-bit coverage and needs reconciling).

### L-42 — [C-06] LRQ Level-1 strict data-class priority contradicts §3.8's "no starvation" claim (MEDIUM)

- **Where:** LRQ §3.3 Level 1; §3.8 liveness.
- **Evidence:** §3.3 Level 1: "if any **data-class** candidate exists (`C_FF ∨ C_TM` …),
  **only that partition's data-class candidates are eligible this cycle**". §3.8:
  "**selection is oldest-wins (no starvation among unblocked candidates)**, so every
  blocked cflow eventually re-issues".
- **What is wrong:** selection is not oldest-wins: it is data-class-first. An older
  unblocked non-data candidate (e.g. `C_MA`, whose blocking store just became
  addr-ready) can be passed over indefinitely while younger data-class candidates
  stream in — each new load behind the waiter can generate `C_FF`/`C_TM` re-issues,
  and the ROB keeps feeding new loads behind it. The §3.8 liveness argument's
  "oldest-wins" premise is false as written, so "every blocked cflow eventually
  re-issues" is unproven for non-data causes.
- **Impact:** liveness/fairness: an unblocked waiter can starve (not merely be delayed)
  under a sustained stream of data-class re-issues. This is the one hole in the
  replay-termination argument.
- **Fix:** add aging — e.g. promote the oldest unblocked candidate after N cycles, or
  make Level 1 oldest-first with data-class as a tiebreak — or prove a bound on the
  data-class arrival rate (< 1/cycle in steady state). State the bound or the
  mechanism; do not leave both claims standing.

### L-43 — [C-07] The §3.2 liveness gate omits the `marked` conjunct its own cited home requires (MEDIUM)

- **Where:** LRQ §3.2 (liveness gate paragraph); VSQ §1.3/§3.3b.
- **Evidence:** LRQ §3.2: "the waiter reads the target VSQ entry's **`allocated` bit**
  (one bit-read per compare — the VSQ's §1.3 export…)". VSQ §1.3 `age_matrix` row:
  "the consumer reads the target VSQ entry's `allocated` bit first **and its
  `marked` bit** (ADR §20 G-42 — **live = not-marked ∧ allocated**; liveness tests
  read *mark-or-freed*, §3.3b)".
- **What is wrong:** a VSQ entry can be `allocated` *and* `marked` (VSQ §2:
  `cancel_after` marks; the physical free is asynchronous, so the entry stays
  `allocated` while marked). The LRQ gate as stated treats such an entry as live and
  performs the `is_not_before(frontier, block_ref)` sign-of-subtraction compare against
  a dead target — exactly the defect class the G-18 gate exists to prevent. (RAR §3.3's
  parallel gate is fine: the VLQ's `cancel_after` *clears* `allocated`, so the
  allocated read suffices there.)
- **Impact:** a wrong age verdict on a dead target: a `C_FF`/`C_MA`/`C_SMF` wait can
  clear early (re-issuing against a store that no longer exists, then failing again —
  a wasted round trip at best) or fail to clear (the compare's result on a wrapped/dead
  key is meaningless). The gate's purpose is to make the compare unreachable on dead
  targets; as written it does not.
- **Fix:** restate the gate as "live = ¬marked ∧ allocated" (both bits, per VSQ §3.3b)
  and read both at the gate; extend `test_cause_wake_matrix.py` with a marked-target
  case.

### L-44 — [C-08] The §20 G-16 slot hold's D-Cache-echo half has no observation path into the LRQ (MEDIUM)

- **Where:** LRQ §1.1 (`squash_cancel` row), §3.5, §1.2 (status reads).
- **Evidence:** §1.1: "the slot stays out of the FreeList, until the `translate_req`
  issued under that identity has landed and its `translate_result` has been
  matched-and-dropped — **AND until every D-Cache echo issued under that identity has
  landed and been matched-or-dropped** (ADR §20 G-41…)". §3.5: "the slot is not
  entered into the FreeList while a `translate_req` … is still outstanding **OR a
  D-Cache `LoadDCacheResp` echo issued under it** …". §1.2 lists the LRQ's status reads:
  frontiers, `rob_head`, `rar_full`, `ld_wb_ptr`, `raw_full`, `visibility`,
  `tlb_walk_done`, `sq_empty`, `free_count` — no D-Cache echo signal, and §1.1 has no
  callee port for echo notification.
- **What is wrong:** the translate half is observable (the parent fans `translate_result`
  out by `tlb_hint` — Parent §1.2a mesh row). The D-Cache half is not: D-Cache responses
  go to the LoadUnit, which matches `cflow_hint`, and nothing in this file states how
  the LRQ learns that an echo landed or was dropped. §3.5 says "A response arriving
  while its slot is held is **dropped**, not consumed" — but does not say who drops it
  or how the LRQ is told.
- **Impact:** if the LRQ cannot observe the echo, the held slot either never returns (a
  slow slot leak under a kill stream — the very wedging §3.5 claims cannot happen) or
  returns on the translate half alone, defeating the hold and re-creating the aliasing
  the hold exists to prevent (a late echo attributed to a recycled slot, with no epoch
  bump on reuse to catch it).
- **Fix:** add the observation: either a parent-published "echo landed/dropped for
  `lrq_idx`" event, or a LoadUnit→LRQ notification (e.g. a
  `dcache_echo_done(lrq_idx)` callee port), with the LRQ's mask-entry step keyed on
  it; add a test (kill with an outstanding D-Cache echo → slot held until the echo
  lands, then returned exactly once).

### L-45 — [C-09] The NC/device born-released preset manufactures the only violations NC loads can ever have, with no bound (MEDIUM)

- **Where:** RAR §3.1 #2, §5.
- **Evidence:** §3.1 #2: "`is_nc_or_device` loads do not participate in coherence release
  tracking — **they can never violate, so they register with `released` preset True**
  (the entry is born 'already released'). **An exact-key older load to the same NC
  address can still match it ⇒ a conservative benign `flushAfter`** (F-39 wording: the
  exemption is safe because the preset makes the entry matchable by an older same-key
  query — correctness-preserving, performance-only)."
- **What is wrong:** the reasoning is inverted: if NC loads "can never violate", the
  preset is what makes them violable. NC lines never reside in L1, so the RAR hazard
  (line leaves L1, refills with newer data) cannot occur for them; and IO/device loads
  are already serialized by the LRQ head-gate (LRQ §3.3), so the preset's violations
  are unreachable for them too. What remains is plain-NC overlapping loads to the same
  address: every younger one is born released, so every older same-address query fires
  a `flushAfter` — a pipeline squash per overlapping pair — with no bound and no
  workload argument anywhere in the file. The spec never states *why* an NC load needs
  to be RAR-matchable at all.
- **Impact:** performance: spurious `flushAfter`s (each a full younger-window squash and
  refetch) on overlapping same-address plain-NC loads; plus wasted RAR occupancy for
  entries that can never detect a real violation.
- **Fix:** either do not register plain-NC loads in RAR at all (they cannot suffer the
  RAR hazard — state the reason), or restrict the preset to the case the spec actually
  needs and bound the spurious-flush rate. At minimum, replace the "they can never
  violate, so preset True" sentence with the real justification or delete the preset.

### L-46 — [C-10] The §3.9 squash-breaker keys (iii) on `ld_wb_ptr` while the head-gate it invokes keys on `rob_head`; and the deadlock it breaks is never constructed (MEDIUM)

- **Where:** LRQ §3.9, §3.3 (head-gate), §3.8.
- **Evidence:** §3.9 (iii): "the stalled thread's oldest IO/device load is **NOT at that
  thread's own VLQ head (read via that thread's published VLQ head pointer, §1.2's
  `ld_wb_ptr` read** …). The test's purpose is to spare a load already at head,
  **which the §20 G-44 head-gate releases to proceed** and free its slot without a
  squash". §3.3 head-gate: "an entry whose cflow is IO/device … is a candidate
  **ONLY when its instruction is ROB head (`uop.rob_idx == rob_head`…)**". §3.8: "The
  LRQ-full case — **where the head cannot advance because the waiters hold all
  entries** — is the §3.9 squash-breaker, not a liveness hole."
- **What is wrong:** (a) the justification for (iii) is false as stated: the head-gate
  releases on `rob_head`, not on `ld_wb_ptr`. An IO/device load can be the oldest
  unfinished load (at `ld_wb_ptr`) while its instruction is not the ROB head — e.g. an
  older non-load instruction is complete but un-retired — in which window the breaker
  spuriously spares it although the head-gate still holds it. Retirement progress does
  not depend on the LRQ, so this is a delay rather than a deadlock, but the stated
  rationale does not hold. (b) §3.8 never constructs the deadlock: waiters wait on
  *older* stores, and stores execute independently of the LRQ, so on the face of the
  text the waiters should complete, free entries, and let the head's generation resume.
  The deadlock needs a cycle the spec never states — e.g. head load H feeds a store
  S's address/data, a waiter W waits on S, and W holds the last LRQ entries H's
  generation needs. Without the construction a reader cannot tell whether the breaker
  is necessary, sufficient, or correctly targeted.
- **Impact:** (a) is a spurious-suppression window for the breaker; (b) leaves the
  liveness argument's key case asserted rather than proven.
- **Fix:** key (iii) on `rob_head` (the same fact the head-gate uses), or prove
  `ld_wb_ptr`-at-head ⟹ `rob_head` for an IO/device load. And construct the deadlock
  cycle explicitly in §3.8/§3.9 (name the waiter class and the dependence that closes
  the cycle), so the breaker's victim selection (the stalled thread's own oldest
  IO/device load) is justified rather than stipulated.

### L-47 — [C-11] One release per cycle with no real producer until PL2; identical-refill spurious flushes unquantified (MEDIUM)

- **Where:** RAR §1.1 (`release` row), §3.2, §5.
- **Evidence:** §3.2: "**One release per cycle** (v1 `snoop_inv` surface, single
  Valid)". §1.1: "**TB as producer (C-G13):** the TB release injector
  (TestbenchInjection §1) **drives this port until PL2 exists**". §5: "A collision can
  mark a non-related entry released → a **spurious (benign) `flushAfter`**".
- **What is wrong:** in the integrated system RAR detection is inoperative until PL2
  lands — no snoop/eviction source is wired, only the testbench injector. And a real
  L1/PL2 can evict more than one line per cycle, so a single-release port either drops
  releases (missed `flushAfter`) or needs an arbiter/queue the spec does not define.
  Separately, the release carries no data-change information: an eviction followed by a
  refill with *identical* data still marks the entry and can still fire a `flushAfter`
  — a second spurious-flush source, alongside hash collisions, that the spec never
  quantifies.
- **Impact:** functional (detection absent without PL2; dropped releases if the real
  producer exceeds 1/cycle) and performance (unquantified spurious flushes from
  identical refills).
- **Fix:** state the PL2 release-source contract as a Block §3.7(iii) obligation (rate,
  arbitration when >1 line/cycle leaves, ordering vs the s2 read), and either quantify
  the identical-refill spurious-flush rate or record it as accepted with a workload
  argument.

### L-48 — [D-03] High-side injection cycle stated two ways (MEDIUM)

- **Where:** LoadUnit §3.1 #3 vs §3.6 #2.
- **Evidence:** §3.1 #3: the high side is injected "the next cycle" after the head.
  §3.6 #2: "the high side is injected the cycle after the head's s1". The head's s1
  is two cycles after its own injection (s0 → s1), so §3.6 #2 places the high side
  three cycles after the head's injection, not one.
- **What is wrong:** the two statements differ by a cycle and contradict the "one stage
  apart" invariant (§3.6 #5: "the pair is one stage apart"). The discrepancy matters
  for the `hold.frag0` lifetime (when the head's data is latched vs when the high side
  can consume it) and for the s2 RAR/RAW query timing of the high side.
- **Fix:** state one cycle (the "one stage apart" reading: high side injected one cycle
  after the head, i.e. the cycle after the head's s0) in both places, and say which
  stage the high side is in when the head is in s1/s2/s3.

### L-49 — [D-04] §3.4 row 4 (RAR violation) bypasses row 5c `hold.frag0` hold → premature single completion of a misaligned head (MEDIUM)

- **Where:** LoadUnit §3.4 rows 4, 5c, 6.
- **Evidence:** Row 4: a RAR violation (`violation` on the response) → "Replay (C_RAR)
  — revoke, enqueue, `fu_nack` if early-fired" — with no mention of the merge hold.
  Row 5c: "head cflow, data arrived, high side not yet complete → hold at s3 in
  `hold.frag0`". Row 6: "merge if line-crossing (two-cflow merge, §3.6)".
- **What is wrong:** a misaligned head whose data has arrived (and is therefore in
  `hold.frag0` awaiting the high side) can take row 4 on a RAR violation and replay
  immediately, while the high side is still in flight or parked. The head's replay
  discards its data (row 3 beats row 5c), but the high side's eventual completion then
  finds `hold.frag0` empty/invalid — the L-10 orphan case from the other direction —
  and the pair's single `mark_committed` can fire twice (once for the replayed head's
  new merge, once for the orphaned high side) or the high side can complete alone.
- **Fix:** make row 4 respect the merge hold: a misaligned head with a live high side
  holds at s3 (like 5c) until the high side's fate is known, or kills the high side
  explicitly (kill the partner cflow on the head's violation replay) and states which.

### L-50 — [D-05] "High side holds at its own s3 register" contradicts one-s3-register-per-instance (MEDIUM)

- **Where:** LoadUnit §3.6 #7 vs §3.5.
- **Evidence:** §3.6 #7: "the high side holds at its own s3 register until the head's
  data lands". §3.5: one s3 latch per LoadPorts instance (the pass's s3 state is a
  single register set per instance).
- **What is wrong:** a LoadPorts instance processes one pass at a time through s3; there
  is no second s3 register for a high side to hold in while the head occupies s3 (or
  vice versa). The sentence implies per-cflow s3 state that the pipeline does not
  have.
- **Fix:** restate in terms of the actual state: the high side's data waits in its
  instance's s3 latch while the head's data waits in `hold.frag0` (or vice versa, per
  the corrected §3.6 #8), and name the register that holds each half.

### L-51 — [D-06] For streaming vector stores `psLsElem` is discovered incrementally, not "known at s1" (MEDIUM)

- **Where:** StoreUnit §3.2 #1a/#1c; §3.1a.
- **Evidence:** §3.2 #1a: "`psLsElem` is known at s1" (used for the credit release
  `nsLsElem − psLsElem` and for `mark_store_addr_ready`). §3.1a: streaming vector
  stores generate cflows incrementally as elements arrive (the store's flow count is
  a function of the arriving data, not of the static shape).
- **What is wrong:** for streaming modes the store's cflow count is not known until
  generation finishes, so the s1 credit release and the `mark_store_addr_ready` fire
  (which per Parent W4 fires "only at the uop's last successful landing") are computed
  from a count that does not exist yet at s1. The spec's own §3.1a acknowledges
  incremental discovery; §3.2 #1a/#1c assume it away.
- **Impact:** wrong credit release (over- or under-release) and a premature
  `mark_store_addr_ready` for streaming vector stores — the StoreSet LFST learns a
  store is addr-ready before all its addresses exist.
- **Fix:** carve streaming modes out of the s1-knowledge assumption: release credits and
  fire `mark_store_addr_ready` at the generation-complete edge for streaming stores,
  and state the edge.

### L-52 — [D-07] Per-cycle `generation_alloc` union omits the high-side injection (MEDIUM)

- **Where:** LoadUnit §3.1 #2; §3.6 #2.
- **Evidence:** §3.1 #2: the per-cycle `generation_alloc` union covers "the head cflow
  and the vector cflows" — no high-side term. §3.6 #2: the high side is injected as a
  separate pass the cycle after the head.
- **What is wrong:** the atomic prealloc race fix (W6a's `generation_alloc` union) exists
  to reserve LRQ/RAR slots for every cflow born in a cycle before any of them can be
  observed. A high side injected in a later cycle is born outside the union, so its
  slot can collide with a same-cycle allocation from another pass (the exact race the
  union was introduced to close).
- **Fix:** include the high-side injection in the union (reserve its slot at the head's
  `generation_alloc` time, or state that the high side's slot is reserved by the head's
  union and the injection merely activates it).

### L-53 — [D-08] Misaligned AMO has no carve-out in LoadUnit §3.1 classification (MEDIUM)

- **Where:** LoadUnit §3.1 classes (b)/(c) vs §3.9.
- **Evidence:** §3.9: a misaligned AMO raises (the AMO cannot be split across lines).
  §3.1 classes (b) (line-crossing scalar) and (c) (vector) contain no AMO carve-out:
  a misaligned AMO would be classified as a two-cflow line-crossing load and split.
- **What is wrong:** the load side would split an AMO that the store side (§3.9, and
  StoreUnit's placement of the AMO) treats as raising. The two sides disagree on the
  same instruction's shape.
- **Fix:** add the carve-out to §3.1: a misaligned AMO is class (b)-excluded and raises
  at s1 (cite §3.9), never split into two cflows.

### L-54 — [D-09] `sc_rec` is created at STA s1, so an `sc_eval` release arriving before STA has no record to arm (MEDIUM)

- **Where:** StoreUnit §2 (`sc_rec` row); §3.4 #7; Block §6.3.
- **Evidence:** §2: "`sc_rec` is created at STA s1". §3.4 #7: "`sc_eval` release …
  arms the record; the armed record is polled under `sc_rec.valid ∧
  sc_rec.addr_valid`". Block §6.3: "an `sc_eval` release can never be lost".
- **What is wrong:** the parent's commit router can fire `sc_eval` (W30) before the SC
  reaches STA (the LR's retirement releases the reservation while the SC is still
  queued). With no `sc_rec` yet, the release has nothing to arm and is dropped — the
  "can never be lost" claim is unsupported. The SC then polls an unarmed record and
  can stall at the ROB head (the SC's verdict depends on the armed bit).
- **Impact:** possible ROB-head wedge for an SC whose LR retired before the SC reached
  STA.
- **Fix:** create `sc_rec` at dispatch (or latch the `sc_eval` release in a pending bit
  the STA-s1 creation consumes), and state the ordering.

### L-55 — [D-10] Scalar shift register origin `T_issue` never defined (MEDIUM)

- **Where:** LoadUnit §3.5 (shift register); §2.
- **Evidence:** the scalar ordering-gate shift register is clocked from `T_issue`, which
  is never defined — s0 (issue) or s2 (the gate's evaluation stage) differ by 2 cycles,
  and the depth-0 boundary (whether a zero-depth register still gates) is undefined.
- **Impact:** a 2-cycle difference in when the ordering gate opens; an implementer must
  guess, and the guess changes which loads are held.
- **Fix:** define `T_issue` (s0) and the depth-0 boundary behavior in §2.

### L-56 — [D-11] NC one-shot rule: a TB-refused NC request is never retried (MEDIUM)

- **Where:** LoadUnit §3.5 (NC one-shot); TestbenchInjection §4.
- **Evidence:** "an NC request is issued once; a refused request is not retried".
  TestbenchInjection §4 states no always-accepts rule for the TB (the TB may refuse a
  request).
- **What is wrong:** "issued once" conflates *issued* with *accepted*. A request the TB
  refuses was never accepted, so under the one-shot rule it is lost — the load never
  completes and its LRQ entry never frees except by squash.
- **Fix:** restate as "accepted once": a refused NC request is re-presented (with the
  same identity, so no duplicate side effect) until accepted; the one-shot applies to
  accepted issues.

### L-57 — [D-12] Misaligned merge "single ADR 0033 set" vs §3.8 one compensating `fu_real_complete` per early (MEDIUM)

- **Where:** LoadUnit §3.6 #9 vs §3.8.
- **Evidence:** §3.6 #9: the merge produces "a single ADR 0033 set" (one completion
  accounting entry for the pair). §3.8: one compensating `fu_real_complete` per
  early-fired cflow.
- **What is wrong:** both halves of a misaligned pair can early-fire (each half's data
  arrives early), producing two compensating `fu_real_complete`s against one ADR 0033
  set — one early is uncompensated and IQ `wbOutstanding` leaks by one per such pair.
- **Fix:** either make the merge emit one compensating `fu_real_complete` per pair
  (deduplicated by the LoadUnit's persistent record, as §3.8's kill-compensation leg
  already does for kills), or state that the ADR 0033 set is per-cflow for misaligned
  pairs.

### L-58 — [E-02] First-arrival initialisation has no `has_exec_context` gate (MEDIUM)

- **Where:** MergeBuffer §3.1 #2; §2 `dst_initialised`.
- **Evidence:** §3.1 #2: "the first-arrival write initialises the destination from the
  policy value". The ordering guarantee that the first arrival is the one that
  initialises is stated only as an aside about completion ("completions arrive in
  `mb_index` order"), not as a gate on the write.
- **What is wrong:** if a later beat arrives first (out-of-order cflow completion, which
  the file acknowledges), it initialises as "first arrival" and a genuinely earlier
  beat's later arrival re-initialises (see L-11). The `has_exec_context` gate that
  would serialize initialisation is never stated as a condition on the write.
- **Fix:** gate the first-arrival initialisation on `has_exec_context` (or on the
  `mb_index`-ordered completion discipline stated as a rule, not an aside).

### L-59 — [E-03] Faulted MB completions hold their slot until fire — rationale doesn't survive scrutiny (MEDIUM)

- **Where:** MergeBuffer §3.4 #4; §2 `state_completion_q`.
- **Evidence:** "a faulted completion holds its slot until it fires — the queue record
  already carries the payload, so the hold is not needed for data retention".
- **What is wrong:** the stated rationale (the record carries the payload) is a reason
  the hold is *unnecessary*, not a reason it exists. A fault burst can fill all 8
  minimal-tier slots with faulted completions waiting to fire, blocking live vector
  loads.
- **Impact:** MB slot exhaustion under a fault burst (e.g. a faulting vector load stream),
  throttling vector-load throughput to the fire rate.
- **Fix:** either release faulted completions' slots at fire *enqueue* (the queue record
  carries the payload, so nothing is lost) or state the real reason for the hold
  (e.g. a fire-ordering constraint) and bound it.

### L-60 — [E-04] `state_completion_q` called a "small drain queue" but bounded by `VLQSize` = 120 records (MEDIUM)

- **Where:** MergeBuffer §2 `state_completion_q`; §3.5.
- **Evidence:** "a small drain queue" — with bound "`VLQSize` = 120 records".
- **What is wrong:** 120 records is not small, and the fire width is `VLoadPorts` = 1
  per cycle, so a full queue takes 120 cycles to drain. The sizing claim and the bound
  contradict each other, and the queue is the MB's completion bottleneck.
- **Fix:** either bound the queue at the MB's own size (≤ MergeBufferSize = 16) with a
  backpressure rule, or cost it at 120 and raise the fire width above `VLoadPorts` = 1.

### L-61 — [E-05] `vrf_partial_write` PhysRegFile consumer side PARKED; same-cycle same-register masked writes need byte-masked (not RMW) semantics (MEDIUM)

- **Where:** MergeBuffer §8 #14; §3.4 #2.
- **Evidence:** §8 #14: "the PhysRegFile consumer side of `vrf_partial_write` is
  PARKED". §3.4 #2: masked writes are described as read-modify-write against the
  destination register.
- **What is wrong:** the MB's output edge has no consumer — the write's destination
  semantics are undefined on the PRF side. And RMW semantics are wrong for two
  same-cycle masked writes to the same register (the second RMW reads the pre-first
  value, losing the first write's lanes); byte-masked write semantics (each write
  carries its lane mask and only its lanes land) are required.
- **Fix:** un-park the consumer (name the PRF port and its arbitration) and state
  byte-masked, not RMW, semantics for `vrf_partial_write`.

### L-62 — [E-09] Limbo/stale frontier-hold claims contradict the monotone no-pull-back pointer discipline (MEDIUM)

- **Where:** PSQ §3.3/§3.9, §6 test; §3.8.
- **Evidence:** §3.3/§3.9: "a limbo/stale entry holds the frontier until it re-fires".
  §3.8: "no entry is ever re-scanned" / "the pointers are monotone, no pull-back".
  §3.9: "the RAW re-fire nuke" is what actually repairs a load that completed ahead
  of a stale store.
- **What is wrong:** a frontier that "holds" at a stale entry and then advances past it
  when the entry re-fires is a pull-back (the frontier's advance predicate changed
  under it) or a re-scan — exactly what §3.8 forbids. The spec never says which
  mechanism covers the already-passed case: the frontier hold or the §3.9 RAW re-fire
  nuke. "Recomputed" (commit fold) vs "never re-scanned" is also unreconciled.
- **Impact:** a reader cannot tell whether a stale store's re-fire is covered by a
  frontier hold (and therefore whether a load that completed in the window is repaired)
  or by the nuke alone.
- **Fix:** state which mechanism covers the already-passed case (the §3.9 RAW re-fire
  nuke, per the slice's reading — the frontier never pulls back), and reconcile
  "recomputed" with "never re-scanned" (the fold is computed once per cycle over live
  entries; it does not re-scan settled ones).

### L-63 — [E-11] No `memory_type` term in PSQ §3.3 forwarding supplier predicate; `forward_query` payload carries none (MEDIUM)

- **Where:** PSQ §3.3 (supplier predicate); §1.1 `forward_query` row.
- **Evidence:** supplier predicate (verified): "`allocated ∧ entry.tid == Q.tid ∧
  addrValid ∧ ¬no_valid_translation ∧ PSQ-resident ∧ sc_state≠failed ∧ ¬cbo(clean/
  flush/inval) ∧ has_exception=0 ∧ in_window ∧ key-match`" — no `memory_type` term.
  The `forward_query` payload carries no `memory_type` either.
- **What is wrong:** nothing stops a PSQ-resident NC/MMIO store from forwarding its
  bytes to a younger load. An NC store's bytes must be read from the device (side
  effects, ordering), not forwarded from the store buffer; forwarding them returns a
  stale or wrong value (e.g. a device register that changed) and skips the device
  read entirely.
- **Impact:** stale/wrong MMIO reads if an NC store forwards — a functional correctness
  hole on the device path.
- **Fix:** add `memory_type == cacheable` (or `¬is_nc_or_device`) to the supplier
  predicate and carry `memory_type` on the `forward_query` payload, or state that NC
  stores never allocate a forwarding-visible PSQ entry.

### L-64 — [E-12] PSQ replay search is a single-cycle combinational selection over the whole 64-entry array, unbudgeted (MEDIUM)

- **Where:** PSQ §3.2 (replay search); §4.
- **Evidence:** the replay search "selects the youngest eligible victim by a single-cycle
  combinational pass over the 64-entry array" — with no timing budget, no registered
  alternative, and no stated bound on the selection logic's depth.
- **What is wrong:** a 64-entry priority selection (youngest eligible, with the
  `¬canWB` and window predicates) in one cycle is the PSQ's largest combinational
  path, and it sits on the STA critical path (the search gates the waiting store's
  promotion). The spec budgets other single-cycle scans (e.g. the VLQ dequeue scan,
  L-75) and never budgets this one.
- **Fix:** budget the search (register it over two cycles with the STA-side wait
  accounting for the latency, or bound the candidate set), and state the bound in §4.

### L-65 — [F-03] Time-last free rule's counting mechanism unspecified (MEDIUM)

- **Where:** VectorLSQ §3.2 #4, §3.3 #3.
- **Evidence:** "the IQ entry's residence ends when the instruction's last outstanding
  sibling edge lands in time, counted from the outstanding latches; no `uopNum`
  operand is consulted by the free edges".
- **What is wrong:** no mechanism is named for counting "last": a scan over the
  outstanding latches (unbudgeted — ≤ VLQSize + VSQSize latches) or a per-instruction
  outstanding counter (which would need a home — the IQ entry, which the LSQ does not
  own). The LSQ-side record was eliminated (SQ-Q19), so the count lives somewhere the
  spec does not name.
- **Fix:** name the mechanism (per-instruction outstanding counter on the IQ entry, or
  a bounded scan with its cost) and its home.

### L-66 — [F-04] Replay re-issue after delivery-done vs ended IQ residence unresolved (MEDIUM)

- **Where:** VectorLSQ §3.2 #3 (joint case); §3.3 #3.
- **Evidence:** §3.2 #3: "the joint case — a cflow replaying after that residence has
  ended — is stated at §3.2 #3, W4-PF05". The text states the case exists but does
  not resolve it: the cflow's IQ entry has been freed (delivery-done), so the re-issue
  has no IQ entry to return to.
- **What is wrong:** either the re-issue re-allocates an IQ entry (use-after-free of the
  freed entry, or a new entry with a new `iq_local_id` that no longer matches the
  latched one) or the second delivery-done is dropped (the store's STD trigger never
  fires, or the load's completion is lost).
- **Fix:** state the resolution (e.g. the residence is held until all cflows are
  delivery-done, not merely until the last sibling's accept — i.e. time-last is
  delivery-last, not accept-last) and align §3.2 #4's "last sibling's accept" wording.

### L-67 — [F-05] VLQ marked-entry physical free has no consuming predicate in the §3.3 dequeue scan; `lq_free_edge` never wired into §4.1 pass order (MEDIUM)

- **Where:** VirtualLoadQueue §3.3 (dequeue scan); §4.1 (pass order); §1.3
  (`lq_free_edge` row).
- **Evidence:** §3.3: the dequeue scan's predicate is stated for the normal case
  (oldest completed entry) with no marked-entry arm. §1.3 names `lq_free_edge` as the
  marked-entry free edge, but §4.1's pass order never invokes it.
- **What is wrong:** a marked entry (squashed, awaiting physical free) is never selected
  by the scan as written, so `state_deq_ptr` never advances past it — the literal
  implementation wedges the dequeue pointer at the first marked entry. The edge that
  would free it exists as a named row but is never called.
- **Fix:** add the marked-entry arm to the §3.3 scan predicate ("a marked entry is
  dequeued by `lq_free_edge` regardless of completion") and wire `lq_free_edge` into
  §4.1's pass order.

### L-68 — [F-06] VSQ landing (c) (cancel-marked async free) has no named delivery signal (MEDIUM)

- **Where:** VirtualStoreQueue §3.2 (landing (c)); §1.1 (W37/`clear_resp_pending`).
- **Evidence:** §3.2 landing (c): "a cancel-marked entry frees asynchronously on the
  VSQ's FREE/DEALLOC edge". The delivery signal for that edge is never named: W37 /
  `clear_resp_pending` is the response-clear edge, not a free-delivery signal, and no
  row connects it to landing (c).
- **What is wrong:** the free is stated but not delivered — no port, no W-row, no fan-out
  entry carries it to the VSQ entry's landing (c).
- **Fix:** name the delivery signal (the parent's W20 `uop_drained` edge for the
  drain-path free, and the VSQ-side retire-edge trigger for the zero-cflow case — or
  a single named edge) and connect it to landing (c) in §1.1.

### L-69 — [F-07] `uop_drained` vec bound "≤ MaxThreads" unexplained; three different rates invoked (MEDIUM)

- **Where:** VirtualStoreQueue §3.2 #1a; PSQ §3.5.
- **Evidence:** VSQ: "`uop_drained` vec ≤ MaxThreads, one per per-thread cursor".
  PSQ §3.5: "one vector call per cycle carrying the cycle's popped entries (≤
  MaxThreads, one per per-thread cursor — PSQ pop rate, §3.5 cursor paragraph)".
  Elsewhere the same edge is described by the pop rate (one entry per cursor per
  cycle) and by the accept rate (one per accepted beat).
- **What is wrong:** three different rates are invoked for one edge (MaxThreads,
  PSQ pop rate, accept rate), `N` (the vec width) is undefined, and the excess-per-cycle
  behavior is unstated. At parity (MaxThreads = 1, one cursor) the bound is 1/cycle,
  so deallocation throttles to 1/cycle — which is the drain rate, not a separate bound,
  and the spec never says which one binds.
- **Fix:** size the vec to the PSQ pop rate (one per cursor per cycle), state the excess
  behavior (queue or drop — dropping is not safe for a free event), and delete the
  "≤ MaxThreads" bound or derive it from the cursor count.

### L-70 — [F-08] VSQ commit-fold vacuous pass: §2 general vs §3.6 narrow — a zero-participation store is neither, so `sta_done` never sets (MEDIUM)

- **Where:** VirtualStoreQueue §2 (general); §3.6 (narrow).
- **Evidence:** §2 general: "a zero-cflow entry passes the fold". §3.6 narrow:
  "a placeholder or barrier passes the fold". A zero-participation store (e.g. `vl=0`
  / `vstart ≥ vl` store, which never calls `write_addr`) is neither a placeholder nor
  a barrier — it is a real store uop with zero cflows.
- **What is wrong:** under the narrow reading, the zero-participation store's `sta_done`
  never sets, so it never passes `retire_ready` and the commit gate wedges at it.
  Block §0 I17/I18's settled-`psLsElem=0` reading covers retire/visibility, but the
  fold itself never cites it — the two readings are not connected.
- **Fix:** state the fold once, in one place, with the zero-participation case named
  explicitly (the §2 general reading, citing Block §0 I17/I18's settled-`psLsElem=0`
  rule), and delete the narrow §3.6 wording.

### L-71 — [F-10] TestbenchInjection scalar stub's ordering marks sourcing unspecified (MEDIUM)

- **Where:** TestbenchInjection §1 (scalar stub); §14 G-12.
- **Evidence:** the scalar stub produces `sq_snap` / `ss_dep` / `aq_class` /
  `strictly_ordered` for its injected loads/stores, but no sourcing rule is stated —
  the stub has no Dispatch, no StoreSet, and no ROB to derive them from.
- **What is wrong:** the stub must not fabricate DUT state. The vector side forbids
  exactly this (TestbenchInjection §14 G-12 + probe read: the vector stub reads the
  DUT's ordering state through the PAR-19 test-only probe), but the scalar side has no
  equivalent rule — so a scalar test can pass with ordering marks the real Dispatch
  would never produce, or fail for marks the stub invented.
- **Fix:** give the scalar stub the same discipline as the vector side (read ordering
  marks through the probe, or state the stub's fixed mark values and their test-only
  scope).

### L-72 — [F-11] VSQ §1.1 conflates `set_executed` (W19, with fault leg) and `set_store_delivery_done` (W19b, vector-only, no fault leg) (MEDIUM)

- **Where:** VirtualStoreQueue §1.1 (W19/W19b rows).
- **Evidence:** "the door" sentence: "`set_executed` is the door through which
  `set_store_delivery_done` enters" — but W19 carries a `fault` leg and W19b is
  vector-only with no fault leg, and the two edges have different consumers (VSQ
  `executed` vs the delivery-done notification).
- **What is wrong:** one-edge-two-consumers vs two-edges is unstated: a reader cannot
  tell whether `set_store_delivery_done` rides the W19 call (and if so, where the
  fault leg goes) or is a separate W19b call with its own arity.
- **Fix:** state the arity of each edge separately and delete "the door" sentence, or
  state explicitly that W19b is a separate call riding the same fan-out row.

### L-73 — [F-12] TB stub's `cluster_id`/`iq_local_id` assignment discipline unspecified (MEDIUM)

- **Where:** TestbenchInjection §1 (stub); §3.
- **Evidence:** the stub assigns `cluster_id` / `iq_local_id` to injected uops, but no
  discipline is stated — no IQ exists in a block test, so there is nothing to assign
  from.
- **What is wrong:** reuse would alias IQ entries in VectorLSQ's latch (which keys on
  the latched iq idx), so two injected instructions could share one residence and free
  each other's edges.
- **Fix:** state the stub's assignment discipline (e.g. monotonically increasing
  `iq_local_id` per injected instruction, never reused within a test) and the aliasing
  guard.

### L-74 — [F-13 + B-20] Implementation and §6 test paths in the specs do not exist in the tree (MEDIUM)

- **Where:** headers of LSQParentCL, LQSupport, StoreSetCL, VectorLSQ, VLQ, VSQ,
  TestbenchInjection; §6 test tables.
- **Evidence:** the specs name `pymtl3/o3/lsq_v2/lsq_parent_cl.py`,
  `pymtl3/o3/lsq_v2/lq_support_cl.py`, `pymtl3/o3/lsq_v2/store_set_cl.py`,
  `pymtl3/o3/lsq_v2/vector_lsq_cl.py`, `pymtl3/o3/lsq_v2/virtual_load_queue_cl.py`,
  `pymtl3/o3/lsq_v2/virtual_store_queue_cl.py`, `pymtl3/o3/lsq_v2/physical_store_queue_cl.py`,
  and test dirs under `pymtl3/o3-block-tests/LSQv2/`.
- **Consolidation note (verified):** `find` confirms no `pymtl3/o3/lsq_v2/` directory
  exists; the real files are `pymtl3/o3/lsq_parent_cl.py`, `pymtl3/o3/free_list_cl.py`,
  `pymtl3/o3/store_set_cl.py`, `pymtl3/o3/lq_core_cl.py`, etc. And
  `pymtl3/o3-block-tests/LSQv2/` contains only `conftest.py`, `pytest.ini`, and
  `test_w0_frozen_ports.py` — none of the four named test dirs exists, so the ~50
  cited test files (e.g. `test_wrow_census.py`, `test_frontier_monotone.py`,
  `test_per_cflow_registration.py`) are unverifiable from the tree.
- **Impact:** every "Implementation:" header line is wrong, and every §6 test citation
  is a pointer to a file that does not exist — the spec set's verification story is
  unverifiable as written.
- **Fix:** correct the Implementation paths to the real files (or to "not yet written",
  if the CL does not exist), and either write the §6 test files or mark the §6 tables
  as test *plans* with an owner and a landing condition.

### L-75 — [F-14] VLQ's 120-entry single-pass dequeue scan asserted HW-realizable with no cost argument (MEDIUM)

- **Where:** VirtualLoadQueue §3.3 (dequeue scan); §3.5 (retire assert).
- **Evidence:** "the dequeue scan covers all 120 entries in one pass" — with no cost
  argument, no registered alternative, and no stated bound on the scan's depth.
- **What is wrong:** a 120-entry priority scan per cycle is the VLQ's largest
  combinational path. Capping it (XS caps at 8) would break §3.5's retire assert,
  which requires the scan to see the oldest completed entry every cycle — so the cap
  and the assert cannot both hold, and the spec never resolves the tension.
- **Fix:** either cost the 120-entry scan (and state the timing budget) or cap the scan
  at 8/cycle and restate the retire assert to match (e.g. retire advances by at most
  the scan width per cycle, with the liveness argument updated).

---

## 3. LOW findings

| ID | Slice | Where | Defect | Fix |
|---|---|---|---|---|
| L-76 | A-11 | Block header line 13; §8; §9 | Header open items (W33, F06, T31, P20) are not in the §8 register; F06 and P20 appear nowhere in the file (only line 13, line 257 W4-T31 date tag, line 910 W33). | Add W33/F06/T31/P20 to §8 with owning specs, or correct the header to point at where each lives (W33 → §9; T31 → §2.3 tag; F06/P20 → define or delete). |
| L-77 | A-12 | Block §0 `drained` row; §6.2 steps 5/6; §3.6 | `drained` definition-home citation mismatch: §0 says "Fact definition: PSQ §3.5"; §6.2 step 6 cites "(PSQ §3.8)" for the accept-based redefinition. Separately §3.6 cites PSQ §3.8 for the `resp_frontier` issue gates while §6.2 step 5 cites "(PSQ §3.5; 2026-11-04 barrier-issue-gate ruling)" for the same gate. | Pick one home per fact (§3.8 for frontier definitions, §3.5 for the drain engine) and cite it uniformly. |
| L-78 | A-13 | Block §0 predicate row | `is_before` count inconsistency: "240 uses set-wide, 58 as is_before, 117 as is_not_before, 65 as is_after" (58+117+65 = 240 ✓) vs Direction paragraph: "inverts every one of the ~21 `is_before` sites set-wide". | Reconcile — either ~21 is a stale count, or "sites" (distinct call sites) differs from "uses" (textual occurrences); define both terms and give both numbers. |
| L-79 | A-14 | Block §4 row 1 | §4 map row 1 mislabels §6 and §7: "block vocabulary (§0), config/widths (§2), vector access (§3.5), publication (§3.6), tests (§6) and gates (§7)" — but §6 is End-to-end Flows and §7 is Validation and Cutover Gate. There is no "tests" section. | "flows (§6) and validation/gates (§7)". |
| L-80 | A-15 | Block §7 | §7 census arithmetic does not reconcile: 304 total vs 272 attested + 22 added 2026-11-01 + 2 later = 296. The text concedes "the added-rows story is not repaired by arithmetic". | Repair the census (identify the 8 rows or correct the total) — a validation census that does not add up cannot be used as a cutover gate. |
| L-81 | A-17 | Block §3.1 | `fu_real_complete`: "W is the `iq_completion_port_width` parameter, value TBD." | Give W a value or a derivation (it sizes the completion port the whole load side fans into). |
| L-82 | A-18 | Block §6.3 | SC verdict "LR-older" is undefined: "SC verdict = `valid ∧ same-line ∧ LR-older` (C-6)". | Define "LR-older" (presumably: the LR is older than the SC in program order and its reservation is still valid — state which, and the `rob_idx` comparison used). |
| L-83 | A-19 | Block §2.6; §3.1 | RAR/RAW partial-PA CAM safety direction unstated: RAR "16-bit hashed partial-PA CAM", RAW "24-bit partial-PA CAM + mask CAM" — the parent never states the over-match-only (never a missed violation) direction, i.e. hash collisions can only cause spurious nukes/replays. | State the direction explicitly (over-match-only) and the cost of a collision (one spurious nuke/replay). See also L-30/L-41. |
| L-84 | A-20 | Block §2.6 | RAR/RAW hard floor ≥ 2 derivation unstated. | Derive it (presumably: one slot for the in-flight registration plus one for the P0 bypass pending payload — state which). |
| L-85 | A-21 | Block §3.1 `dcache_va_probe_req` | VA-probe vs PA-read port sharing unstated: bound given as "LQ probe group (DcacheReadPorts) / SQ probe group (storeAddrPorts)" — no sum rule vs separate budgets. | State whether the VA probe and the PA read share one D-Cache port per cycle (sum ≤ DcacheReadPorts) or have separate budgets. |
| L-86 | A-22 | Block §0 PSQCredits row; §7 G-12; PSQ §1.1 W19 | `sta_nsLsElem` / `psLsElem_latched` latch sites unqualified in §0: §0 says latched on the first `write_addr` call; PSQ §1.1 W19 says for zero-participation they land at the coalesce edge, with `psLsElem_latched := 0`. | Qualify §0 ("first `write_addr` call, except zero-participation, which latches at the coalesce edge per §7 G-12"). |
| L-87 | A-23 | Block §6.2 step 2; Parent W4 | `mark_store_addr_ready` timing imprecise in §6.2 step 2: "arrives at the `write_addr` edge" (which call of a multi-cflow uop is not said). Parent W4: "per-uop, never per-cflow, fired only at the uop's last successful landing (U-F30)". | Say "last `write_addr` call (U-F30)" in §6.2 step 2. |
| L-88 | A-24 | Block §9 (prefix-walk note) | Frontier-walk per-cycle advance bounds delegated with no minimum rate: "its per-cycle bound and its advance predicate stay at the consuming site". Frontier lag delays C_MA/C_ST/C_SMF/C_RAW/C_FF wakes and the retire walk; a walk advancing 1 entry/cycle while entries become ready up to 3/cycle (storeAddrPorts 2 + VStoreAddrPorts 1) lags. | State a minimum advance rate (e.g. ≥1/cycle, or a same-cycle combinational fold for the head position) as a requirement in §0, with the lag bound it implies. |
| L-89 | A-25 | Block §2.6 | DTLBPorts=7 census: serialization of concurrent entry-driven re-translations unstated (residual). Census 3+2+1+1=7 checks out arithmetically; the "+1 entry-driven re-translation" class counts as one requester, implying concurrent re-translations (many entries staled by one TLBI) are serialized to ≤1/cycle — but the serializing mechanism (PSQ §3.9 handler pacing) is never stated in the parent spec. | State the serialization rule in §2.6 or cite PSQ §3.9's pacing explicitly. |
| L-90 | B-21 | LSQParentCL §1.2a | `reader_guard` tombstone in normative mesh row: the ORB swap's guard is dead (ORB deleted by ADR 0058) but the mesh row still carries it as a live read surface. | Delete the row or mark it as the tombstone of the deleted swap guard. |
| L-91 | B-22 | LSQParentCL §1.2b index | Census preamble typo: "W26–W37 (…, W38)" — the range label says W37 but enumerates W38. | "W26–W38". |
| L-92 | B-23 | StoreSetCL §3.4 #5 | Dangling "row below" pointer: #5 references "the row below" for the `free_store` transport, but no such row follows in §3.4. | Retarget to Parent §3.2 order 8b (the `free_store` fan-out row). |
| L-93 | B-24 | StoreSetCL §3.2 #0 | Cross-tid `check_inst` returns a foreign SSID: `check_inst(tid, pc)` walks the shared SSIT/LFST without an owner filter, so a load of thread A can be handed thread B's SSID. | Add the owner filter (entry.tid == tid) to the `check_inst` walk, or state that SSIDs are thread-scoped and the walk is per-thread. |
| L-94 | B-25 | StoreSetCL §3.2 #2 | "Seeds `alloc_store`" misdescribes re-lookup: the text says the violation "seeds `alloc_store`", but `alloc_store` is the dispatch-time allocation; the training path re-looks-up, it does not allocate. | "Re-looks up (and, if absent, allocates) the SSID" — or name the actual training write. |
| L-95 | B-26 | LSQParentCL §3.6 rule 4 | W33 IQ-side mirror owed, port/full behaviour unnamed: the NSQ→IQ replay notification (W33) has no IQ-side port name and no stated behavior when the IQ is full. | Name the IQ-side port and the full behavior (drop with retry, or queue). |
| L-96 | B-27 | LSQParentCL §3.7 #5 | Pending-table lifetime rests on a "flagged for overrule" derivation: the Q-5′ table's lifetime argument cites a derivation the file itself flags as "for overrule". | Replace with the live derivation or state the lifetime rule directly. |
| L-97 | B-28 | LSQParentCL §1.1 | Capacity bound formula struck to prose, `free_width` per-instance statement missing: the FreeList capacity bound is stated as prose, not a formula, and the per-instance `free_width` (all listed sizes divisible by 4) is never stated. | Restore the formula and state `free_width` per instance. |
| L-98 | C-12 | RAR §3.4 | The `rar_p0` admission gate's "wait" has no defined mechanism: "Admission gate (U-PF04): a call is admitted only when free `rar_p0` slots cover its whole payload; **otherwise it waits** — no drop, no partial admission." No stall/Nack/backpressure behaviour for a non-admitted `alloc_and_query` call is defined anywhere (the LoadUnit has no "RAR staging full" input; §1.3 lists only `rar_full`/`free_count`/`ld_wb_ptr`). The U-PF04 proof claims the gate never triggers. | Delete the gate and rely on the proof, or define the wait (LoadUnit holds the pass at s2 and re-presents the call next cycle, with a named signal). |
| L-99 | C-13 | RAW §1.1, §0, §3.3 | Dangling "§3.6" cites for the replay re-fire; the re-fire's producer label is missing: "and the replay re-fire at re-STA (** — a new (cflow, epoch) pair, §3.6**)". RAW has no §3.6 (§3 ends at §3.4; §6 is tests). Same dangling cite in §0 and §3.3; the §1.1 row's parenthetical is missing its producer label. | Retarget the cites to the real home (presumably PSQ §3.6, the replay-free/re-STA home — but PSQ §3.6 is itself a deletion record, so verify the home) and fill in the producer label. |
| L-100 | C-14 | RAR §3.3, §6 | §3.3's liveness gate vs §6's test description: the test claims a gate the text does not state. §3.3's gate is stated only on the §3.3 #1 `deq_not_block` compare ("the compare in #1 … is gated"). §6 describes `test_age_key_uop.py` as "plus its **stale-target counterpart — a `lq_idx` whose target no longer exists RELEASES the registration instead of being compared (§3.3's gate)**" in the context of the §3.4 *query* compare, which has no gate. | Correct the test description to scope the gate to the #1 compare, or state a query-compare gate if one is intended. |
| L-101 | C-15 | RAR §1.1, §3.1 #3 | `data_valid` still carried in the `alloc_and_query` payload although its arm is struck and the caller always passes False ("the LU caller always passes `False` (C-C10(iii))"). A struck payload member that is constant-False is dead wire. | Remove it from the payload, or mark it explicitly reserved. |
| L-102 | C-16 | LRQ §1.1, §3.1, §3.8, §0 V13 | "The whole set" names two different atomicity units: "Gated by `free_count ≥ k` (k = the payload's cflow count this cycle — **the whole set or nothing**)" and "allocating **the whole set in one atomic combined step**" — vs the C-D04 note in §1.1: "**a maximal set is born over `MaxFlowNum` cycles**" (per-cycle combined call ≤ LoadPorts + 1 = 4 cflows) — vs §0 V13: "**a uop's cflows are all LRQ-resident simultaneously**". If a maximal uop's set is born over several cycles, its early cflows can execute/complete while later siblings are unborn, so the uop's cflows are *not* all resident simultaneously during birth — contradicting the stated rationale for `LRQSize ≥ MaxFlowNum`. | Define the atomicity unit as the per-cycle combined payload, and restate V13's rationale (steady-state/at-completion) or state explicitly that partial residency during birth is observable and harmless, naming where uop-completion accounting tolerates it. |
| L-103 | C-17 | LRQ §3.1 | Garbled sentence: "and **`False` for a cause-free generation that proceeds straight to the query/data path** — the entry exists regardless". The `False` has no subject (presumably `blocking=False`). | Give it a subject. |
| L-104 | C-18 | RAW §1.4 | `st_addr_ready_frontier` retained as a "diagnostic/cross-check" read with no consumer: "Retained as a **diagnostic/status read only** (and a cross-check: the visibility frontier is ≤-advanced relative to it…)". No test, assertion, or consumer uses it. | Either define the cross-check assertion or delete the row. |
| L-105 | D-13 | LoadUnit §3.4 row 5b | "No post-gate replay cause can fire" justification false (C_RAR/C_RAW are post-gate; conclusion survives). The row's justification claims no replay cause can fire after the gate, but C_RAR and C_RAW are evaluated post-gate by construction. | Correct the justification (the conclusion — the gate's verdict stands — survives on the RAR-response gate, not on "no post-gate cause"). |
| L-106 | D-15 | StoreUnit §3.2, §3.4 | "M14(a)" cited twice, expanded nowhere. | Expand the cite or delete it. |
| L-107 | D-16 | LoadUnit §3.8 | Early-form `write_data` arity differs from ruled signature, creating port unnamed: the early-completion `write_data` call's arity does not match the ruled `write_data` signature, and the extra port it implies is never named. | Align the arity with the ruled signature or name the port. |
| L-108 | D-17 | LoadUnit §3.4 row 2 | "Gate evaluated once per uop" reads as one-shot; scalar s2 hold re-evaluation/occupancy unstated. | State that the gate is re-evaluated while the scalar pass holds at s2, and the occupancy cost of the hold. |
| L-109 | D-18 | LoadUnit §1.0 s3 row | §1.0 s3 row's "exactly one fate: complete/park/replay-enqueue" contradicts §3.4's fuller fate set (which includes hold, kill, fault, and the RAR-gate hold). | Align the s3 row's fate list with §3.4. |
| L-110 | D-19 | StoreUnit §2 | TLB txn table "n=4/16 kept" ambiguous (4? 16? per-what). | State the size and what it is per (per thread? per StoreUnit instance? global?). |
| L-111 | D-20 | LoadUnit §3.4 row 1 | "A same-cycle redirect loses to nothing" undefined (kill visibility cycle). | State the cycle in which a same-cycle redirect's kill becomes visible to the s3 fate. |
| L-112 | D-21 | StoreUnit §3.2 #3 | "Pre-`vstart` bytes" wrong term in fault clip (mask is to elements `< elem`). | "Elements before the faulting element" (or "elements `< fault_elem`"). |
| L-113 | E-06 | MergeBuffer §3.2 #1 | `chunk_idx = uop_idx` for non-segment loads asserted without a producer rule (checked VectorLSQ §1.2, LoadUnit §1.1/§3.1a — not found there). | State the producer rule (decode/rename assigns `chunk_idx := uop_idx` for non-segment loads) or delete the assertion. |
| L-114 | E-14 | PSQ §3.3 (youngest-partial rule) | Youngest-partial ⇒ `incomplete` even when an older entry fully covers (correct but pays a full drain wait — performance). | Performance only: allow the older full cover to satisfy the query (with the age-ordering argument stated), or record the drain-wait cost as accepted. |
| L-115 | F-15 | VirtualLoadQueue §2 | VLQ `retired`-bit slot mapping undefined, no recycled-slot guard (record-only). | Define the slot mapping and the recycled-slot guard, or delete the bit. |
| L-116 | F-16 | VirtualLoadQueue §3.5 | Vacuous-completion `dst_initialised_set` edge unspecified (cross-links L-11/E-01). | Name the edge (or state that vacuous completion does not fire it). |
| L-117 | F-17 | TestbenchInjection §6 | TB `vstart_resume` knob description contradicts its own §6 test row (asserts "writes no NEW value" while noting that half "is struck"). | Reconcile the knob description with the test row. |
| L-118 | A-16 + F-18 | Block §3.5(b); §3.1 Q-6 §8.2; VectorLSQ §2; VLQ/VSQ | `seqnum` functionally inert under a set-wide ban yet carried through three structures (delete or label diagnostic-only). Block `create_vec_load(seqnum, tid, dest_vec_reg, data, squashed=False, fault_info=None, vl_new=None)` carries `seqnum` with no diagnostic-only note, unlike the `fu_early_complete`/`fu_nack` rows; the seqnum ban is Q-6 §8.2 (§3.1). VectorLSQ §2 and the VLQ/VSQ record rows carry it the same way. | Annotate `seqnum` as diagnostic-only in all three signatures, or delete it from them. |

---

## 4. Cross-cutting assessment

### 4.1 Consistency

The set is internally consistent on its headline invariants: the six frontier names and
their publication match Block §0/§3.6; `NSQSize = MaxThreads × VSQSize` (128/32)
matches; the StoreSet size rows match Block §2.2 (`SSITEntries=1024`,
`LFSTEntries=64`, clear threshold 250000, strictResetPeriod 8192); the RAR/RAW/LRQ
sizes match Block §2.2/§2.4; the `P0Slots`=4 census
(`storeAddrPorts+VStoreAddrPorts+DeferredFirePorts` = 2+1+1) matches Block §2.3;
`free_width`=4 and the size-divisibility rule match Block §2.6.

The inconsistencies are concentrated in three places: (1) **live-text vs live-text**
contradictions (L-07, L-08, L-12, L-22, L-26, L-04, L-13) — in each case a ruling
was landed in one place while its superseded twin survived as live text elsewhere;
(2) **the struck-text archaeology**: roughly a third of several files is
struck-through ruling history, and the strikes are not always complete (e.g. RAR
§0's R4 tail, §7's Gate-A/B/C clause, Parent order 3's `free_credits +=` sentence);
(3) **the same mechanism told twice with different words** (the five-mutator credit
census in PSQ §3.0 vs Parent §3.2's order-3/8c payments; the `uop_drained` firing
point in PSQ §3.5 vs §6; the commit fold in VSQ §2 vs §3.6).

### 4.2 Clarity

The writing is dense but mostly precise, and the ruling archaeology (dated rulings,
tombstones, "RULED" tags) is genuinely useful for tracing *why* a rule exists. The
clarity failures are: undefined terms used normatively (`eorn`/`IORN`, `e0`,
`T_issue`, `LR-older`, `prior_confirmed_this_cycle`, "headroom", `M14(a)`,
`W`/`iq_completion_port_width`); undefined units (`elem` in the `vstart` formula);
and sentences whose subject is missing (LRQ §3.1's bare "`False`"). The spec's
honesty about open obligations (g-21, post-ORB liveness, `eorn` proof owed) is a
strength — but an open obligation stated in §8 does not make the spec implementable;
it makes it honestly unimplementable, which is the right verdict to record and the
wrong state to sign off.

### 4.3 Self-containment

The parent's self-containment claim overreaches (L-18). Within the LSQ set itself,
the cross-reference discipline is mostly good: frontier homes, participation formula,
retire gate, and credit mutators are all cited to their homes. The failures are
cites to homes that do not exist or do not say what is claimed (RAW's dangling §3.6
cites, L-99; the `drained` home variance, L-77; the §4 map mislabel, L-79), and the
six §9 dependencies outside the mapped set (Commit/ROB, IQ, WriteBack, ReadOperand,
Dispatch, MMU, ADRs) that are load-bearing but parked/owed.

### 4.4 Logical coherence

The design's logic is coherent in its central thread (R5 + visibility key + M1 +
settled escape + mark-then-free), and the slice reviews found no case where the
architecture is *inherently* unable to work. The incoherences are local and
fixable: the two-cflow paths (L-09, L-10, L-49, L-50), the free/dealloc event chain
(L-13, L-14, L-67, L-68), the replay selection and termination argument (L-42, L-46,
L-02), and the credit accounting's two homes (L-04, L-31). The replay trigger set
itself (nine causes + stale re-translation) is complete as far as the slices could
construct cases, with two caveats recorded as open questions (§7 Q1–Q2).

### 4.5 Closed during consolidation (do not re-raise)

- **Does the PSQ forward CAM use the same `[1:0]` word term as RAW?** No — verified:
  PSQ §3.3 `key-match = L == entry.line ∧ B ∩ entry.byte_present ≠ ∅`. L-01's hole
  is RAW-detection only.
- **Does re-STA re-write `link_head`?** Yes, from the PSQ side — PSQ §2: "A replay-free
  clears the allocation facts the head names … and the re-STA allocation writes the
  head afresh; no head value survives a replay-free." What remains open is the VSQ
  side's "one write per occupancy" rule (contradicted unless "occupancy" means per
  run) and the pop-advance half — both carried in L-13.
- **G-28 head-priority applies to scalar arrivals** (Parent §3.6 rule 0 scope note) —
  the architecture question is closed; what remains is the Block spec's internal
  contradiction, L-22.
- **`mark_store_addr_ready` fires at the last landing** (Parent W4/U-F30) — architecture
  closed; the Block spec's imprecise wording is L-87.
- **W19 zero-participation release is mutator 2's arm** (PSQ §3.0) — the five-mutator
  enumeration does account for it; the residual is the §0 latch-site qualification,
  L-86.
- **DTLBPorts=7 census arithmetic** (3+2+1+1) — closed except the serialization
  residual, L-89.
- **PSQ-full retreat is cancel + fresh re-promotion** (PSQ §3.2) — closed as a
  mechanism; the open part is the effect on granted in-window entries, L-25.
- **The AMO double-resolution scare** is closed by squash-inclusiveness + VSQ-ordered
  drain (slice D).
- **A load cannot observe a stale value through PSQ forwarding as specified**
  (youngest-match, `data_invalid`/`incomplete` waits, `sta_done`-gated visibility,
  RAW re-fire nuke; L1D Sbuffer overlay verified in L1D §0/§3.9) — except for the
  NC/MMIO forwarding gap, L-63.

---

## 5. Architecture assessment

### 5.1 What is sound

- **Per-cflow, line-granular registration (RAR + RAW).** One registration per load
  cflow, keyed on its line, with the cross-line split into two ordinary cflows on both
  the load and store sides (W4-F03(a)), is the right decomposition; it is what makes
  partial overlap tractable per line.
- **The visibility key for RAW (ADR §13 R5).** Keying registration *and* release on
  `is_before`/`is_not_before(visibility_frontier, sq_snap)` with one condition covering
  the TLB-miss store and the replay-freed store is correct and strictly better than the
  addr-ready key it replaces; the matched-delay argument (RAW `num_w_delay`=2 paired
  with the 3-stage P0–P3 pipeline, plus the §20 G-36 same-pass bypass closing the N/N
  window) is coherent, and the release-vs-detection race keystone (release evaluated
  against the *committed* frontier, so the last-blocking-store's own query completes
  before the free lands) is stated and pinned by test.
- **The age keys.** RAR's `lq_idx` (not `rob_idx`) age key under D-1=B and RAW's
  `vsq_id` (not `rob_idx`) re-key for the PSQ-side fire are both forced and both
  correct; the `sq_snap`-pre-own-reserve rule keeps an AMO's own SQ half out of its own
  load half's registration, release, and P0 age test.
- **RAR lifetime ownership (ADR §14 G-4).** The registration outliving the LRQ entry
  until `deq_not_block` is the load-bearing correctness property of RAR, and the
  `rar_reg` deletion (association carried by RAR's own `entries[i].lrq_idx`) is
  consistently applied across all three files.
- **LRQ birth-at-generation + fate edge.** Splitting allocation (source) from fate
  (s3 free/reuse) with the `scheduled`/`pass_in_flight` two-bit discipline (birth sets
  `scheduled`, fate clears both, selection sets `pass_in_flight`) is the correct fix for
  the two-passes-one-cflow hazard, and the intra-pass orders in all three files are
  consistent with it.
- **The six-frontier decomposition with monotone prefix walks** is the right shape:
  each frontier is a single monotone pointer with a stated advance predicate, the walks
  are incremental (not full 128-entry combinational folds per cycle), and the five
  `sta_done`-sharing frontiers plus the accept-based `resp_frontier` have cleanly
  separated concerns.
- **Credit accounting** is carefully done: pending-inclusive fullness, the five-mutator
  enumeration with the W19 zero-participation arm, and the parity/minimal arithmetic
  all check out (80 ≥ 22, 24 ≥ 22).
- **The age-key discipline** (`(n+2)`-bit keys, sign-of-subtraction, safe distance
  2^(m−1), liveness gate) is the correct approach for a wrapping id space, and the
  spec is explicit about where raw comparison would invert.
- **Drain-in-VSQ-order with `canWB` set only at the ROB head**, and the squash ∩
  canWB = ∅ invariant, give the store side a clean exactly-once story.
- **Vector handling** (MergeBuffer coalescing, per-uop participation, chunk-wise fault
  resume) is a reasonable decomposition of the vector LSQ problem.
- **Stale re-arm on the mark (ADR §20 G-10)** and the **nuke = squash + refetch**
  discipline (ADR §14 G-6) are both correctly scoped: the mark is durable state so
  the wake cannot be lost, and a nuked load never replays from a freed entry's stored
  address.

### 5.2 Functional-correctness risks (in priority order)

1. The two owed proofs (L-02): everything rests on the liveness gate + span bound,
   which is asserted and reason-checked but not proven or tested.
2. The RAW word-term hole (L-01): silent stale data on misaligned cross-word accesses.
3. The C_TM s3 wedge (L-09) and the misaligned-merge breakage (L-10): both on paths
   a real workload hits (TLB misses; misaligned loads).
4. The credit-conservation contradiction (L-04) and the `uop_drained` two firing
   points (L-14): the store side's two most load-bearing event chains are stated two
   ways.
5. The commit gate with no delivery (L-03): the ordering gate the NSQ/PSQ-full design
   leans on exists only as prose.
6. The NC carve-out's false rationale and unstated aliasing assumption (L-17), plus
   the NC forwarding gap (L-63): the device path is the least-proved part of the set.
7. `rob_idx` wrap in MergeBuffer arbitration (L-19): a real ordering defect across a
   ROB wrap, same class as an already-fixed bug.
8. Scalar head-priority contradiction (L-22): the architecture is right, the Block spec
   is self-contradictory, and an implementer following I1 builds a starvation hazard.
9. Undefined `e0` and unstated `elem` unit (L-20, L-21): both affect vector
   fault-resume correctness.
10. The "same barrier clause" misstatement (L-23): a reader implementing it literally
    mis-gates two of the five frontiers.

### 5.3 Hardware-friendliness verdict

**Implementable, but CAM/structure-heavy; the costs are mostly acknowledged.**

Largest structures: PSQ 64 entries × VLEN data + bank map; VSQ 128; VLQ 120; LRQ 120;
NSQ 128 instruction holders (ids only, per §0 — good); RAR 96-entry 16-bit hashed CAM;
RAW 56-entry 24-bit partial-PA + mask CAM; forwarding 64-entry line+bitmap CAM; the
128×128 VSQ-id age matrix (16,384 bits) with a full row/column write per alloc/free
event. The incremental prefix-walk discipline (vs combinational folds) is the right
cost call for the six frontiers.

Concerns: (i) the age matrix's per-event update traffic — a 128-bit row + 128-bit
column write per VSQ alloc/free — is the largest single hidden cost, and no
alternative is discussed; (ii) the RAW P1 oldest-select is a single-pass scan over
RAWSize entries per cycle (bounded, acceptable, but a 56-wide priority select on the
nuke path, and the 4-wide P1 is the cost center of the RAR/RAW/Replay trio); (iii)
three separate CAMs (RAR, RAW, forwarding) plus the age matrix is a lot of
associative logic for one block — worth one paragraph justifying why the three cannot
share a structure (they have different keys, granularities, and lifetimes, which is
presumably the answer, but it is never given); (iv) all three specs explicitly drop
XS banking (§5), so every scan is a flat full-table pass — acceptable at 56–120
entries, but the absence of banking should be revisited if any size grows; (v) the
FreeList drain (`free_width`=4) means a full 120-entry squash takes 30 cycles to
return slots, which is a redirect-rate limiter worth measuring rather than assuming
away; (vi) the VLQ 120-entry single-pass dequeue scan (L-75) and the PSQ 64-entry
single-cycle replay search (L-64) are both unbudgeted.

### 5.4 TestbenchInjection verdict

TestbenchInjection belongs as a separate harness spec, but the observability surface
(the six-frontier sampler set, PAR-19 test-only probe) is a leak — it should be
defined in the parent/Block spec and cited, not owned by the harness file. The scalar
stub's ordering-mark fabrication (L-71) and `cluster_id`/`iq_local_id` discipline
(L-73) need the same treatment the vector side already got. The TB is the only
producer of RAR releases until PL2 lands (L-47), which means RAR detection is
inoperative in the integrated system until then.

---

## 6. Performance and hardware-cost suggestions

1. **Delete the `violation_match` word term (L-01).** It buys no precision (the
   64-bit byte mask already decides overlap exactly) and costs false negatives;
   deleting it also removes a 2-bit comparator per CAM entry.
2. **Fold high PA bits into the RAW key (L-41).** A few XOR gates, same 24-bit CAM
   width, removes the deterministic 256 MB stride-aliasing cliff.
3. **RAR: merge the release-mark scan and the query scan into one table pass per
   cycle.** Both read the same 96-entry table in the same pass (mark step 2, scan step
   3); a single combined pass halves the CAM read bandwidth. If the separation is
   load-bearing for timing, say so and budget the two passes explicitly.
4. **RAW: treat `RAWSize` as the cost dial it is.** The 4-wide P1 cost scales with
   `RAWSize`; dropping 56 → 32 cuts the match cost ~43% at the price of more `C_RAW`
   replays. Measure the replay rate at both sizes rather than carrying 56 as an XS
   literal.
5. **LRQ: widen the re-issue funnel.** One `reissue_out`/cycle serves all replay
   traffic against a 3-wide LoadUnit; consider a second re-issue lane, or at least a
   data-class fast lane. And bound stale-class preemption (a TLBI storm currently
   preempts all normal replays indefinitely — cap it, e.g. at most one stale re-issue
   per N cycles, or serve the oldest normal candidate when the stale backlog is old).
6. **RAR `rar_full` margin: evaluate 1×`LoadPorts` + headroom vs the retained 2×.**
   The 2× is XS heritage whose original rationale (the deleted unaligned pair) is
   gone; the margin's only live job is admitting one call's whole multi-cflow payload.
   Fewer spurious `C_RAR` replays if 1× suffices.
7. **Do not register plain-NC loads in RAR (L-45).** Saves occupancy and removes a
   spurious-`flushAfter` source; the hazard RAR guards cannot occur for lines that
   never reside in L1.
8. **Cause mask on the LRQ entry.** One 4-bit cause serializes multi-cause waits; a
   small cause mask (or two cause slots) lets a waiter wake on either condition and
   re-issue once instead of twice.
9. **Generation allocator width.** `alloc_width = MaxFlowNum` (16) vs a per-cycle max
   of 4 cflows: if `do_allocate` is ever timing-critical, split the ceiling into a
   per-cycle reservation plus a remainder counter — no protocol change, narrower
   combinational path.
10. **Widen the FreeList drain (full 120-entry squash = 30 cycles at `free_width`=4)
    or use per-thread drain masks** (L-06's companion cost); make `storeList` point
    lookups direct-indexed (keep the parallel walk only for squash).
11. **Fix the NSQ promotion bottleneck (L-39)** — bypass or multi-grant; and use
    promotion-before-dispatch pass order so a parked head cannot be starved by the
    next dispatch bundle.
12. **Publish the tight `bc_free_sq_entries`** (`min(VSQ_free, ⌊free_credits/2⌋)`,
    L-36); **delete `addr_ready`** (L-37); **fix the vector MDP enable**: 
    `slvpredctl.VEC_LFST_ENABLE` (bit 9 of `0x5C2`, reset 0) has no named writer —
    vector MDP is dead by default.
13. **State the composed effective vector bounds (L-24)** and, if vector throughput
    matters, consider raising MergeBufferSize to 32 or decoupling the load-MB from the
    store-STD budget — as specified, vector loads are capped at 16 in flight and
    vector stores at 8 in STD delivery, against VLQ/VSQ depths of 120/128.
14. **Quantify the drain bottleneck:** `DcacheWritePorts = 1` means 16 cycles to drain
    a maximal vector uop, and the vector STA occupies `psLsElem` cycles per uop on the
    single vector-STA pipeline (both acknowledged as accepted cost, §2.3, W4-T31) —
    state the steady-state store throughput (1 cflow/cycle = 16 B/cycle at VLEN=128)
    next to the load side's 3 beats/cycle so the asymmetry is visible, and cost a
    second write port.
15. **Consider replacing the 128×128 age matrix with an `is_before` reduction tree**
    over the forwarding candidate set: the matrix buys O(1) youngest-comparison per
    pair but costs O(VSQSize) bit-writes per alloc/free; a tree over the (small)
    candidate set is cheaper in updates and only slightly more expensive per query.
16. **State a minimum frontier-walk advance rate (L-88):** a walk that advances 1
    entry/cycle while entries become ready 3/cycle lags, delaying wakes and retire; a
    stated rate turns this from an emergent property into a budgeted one.
17. **Budget the parent's `@update_once` serial `avail` chain** (the per-request
    program-order `avail` decrement across a dispatch bundle is a serial combinational
    chain whose depth grows with `StoreInsertPorts`); **implement `visibility` /
    `retire_ready` as one fold with two consumers** (the spec itself records they
    "coincide extensionally").
18. **Extend the MergeBuffer completion queue to faulted completions (L-59); cost the
    queue at 120 or raise fire width above `VLoadPorts`=1 (L-60); pack the
    exec-context mask to `VLEN/SEW` bits; add a two-entry forwarding merge; register
    the PSQ replay search (L-64); delete `eorn` or prove its invariant (L-31).**
19. **VectorLSQ: cap the VLQ scan at 8/cycle + restate the retire assert (L-75); size
    the `uop_drained` vec to the PSQ pop rate (L-69); use an explicit per-instruction
    outstanding counter for time-last (L-65); deliver VStd data per PSQ entry (per-cflow
    `write_data` at `VStoreDataPorts`=1 takes up to `MaxFlowNum` cycles); delete
    `seqnum` and possibly `link_head` (L-118, L-13); keep MB allocation at dispatch.**

---

## 7. Open questions (a spec reader cannot resolve from this set)

1. **Faulting `translate_result` vs the `C_TM` wake.** The wake is "the per-request
   `translate_result` match". Does a *faulting* walk's result match and wake the waiter
   (with the fault raised on the re-issue), or is a fault delivered by another path? If
   a faulting result does not match, a TLB-missed load whose walk faults waits forever.
2. **Is `reissue_out` acceptance at LoadUnit s0 guaranteed every cycle?** LRQ §1.3
   states "LoadUnit s0 accepts it next cycle". If s0 arbitration can reject or defer
   a re-issue, `pass_in_flight` is set with no pass in flight and no s3 fate will ever
   clear it — the entry wedges (never selectable, never freed except by squash). The
   s0 arbitration row (LoadUnit §1.0 row 2) must guarantee acceptance or define the
   deferral.
3. **LoadUnit §3.5's s3 park — shape not verified in this slice.** RAR's park re-query
   (U-F12) depends on the LoadUnit parking at s3 until `resp[slot]` is valid and
   re-presenting the query each park cycle. The park's existence and its interaction
   with the staged-query deferral need a direct check.
4. **Same-cycle s2-read vs release ordering (underlies L-08).** Does a release landing
   in the same cycle as a younger load's s2 registration precede or follow that load's
   data capture? The fold's purpose sentence assumes an ordering the spec never states.
5. **StoreSet resolver (StoreSetCL §3.2 #0).** RAW's training call
   `violation(store_vsq_id, load_pc)` depends on the StoreSet resolving `store_pc`
   from `storeList[vsq_id]`; the resolver was cited, not verified in this slice — and
   L-05 shows the CL has no such field.
6. **PL2 release contract (underlies L-47).** What is the release rate, arbitration,
   and ordering contract the future PL2 producer must satisfy at RAR's `release` port?
   Currently only the TB injector is named.
7. **What is `e0`?** (L-20)
8. **What is the unit of `elem` in the `vstart` resume formula when EEW ≠ SEW?**
   (L-21)
9. **What happens to entries granted in `(W, psq_resv_ptr]` when the pointer retreats
   on an empty PSQ-full search?** (L-25)
10. **What is the minimum per-cycle advance rate of the six frontier walks, and what
    lag bound does it imply for wakes/retire?** (L-88)
11. **What serializes concurrent entry-driven re-translations to ≤1/cycle for the
    DTLBPorts=7 census?** (L-89)
12. **Is "no PA is accessed with two different memory types" (no PBMT aliasing) a
    stated architectural assumption anywhere, and who owns it?** (L-17)
13. **Are the RAR/RAW partial-PA CAMs over-match-only (spurious nuke/replay, never a
    missed violation)?** (L-83, L-30)
14. **What derives the RAR/RAW hard floor of ≥2?** (L-84)
15. **Do the VA probe and the PA read share one D-Cache port budget per cycle, or have
    separate budgets?** (L-85)
16. **What is W (`iq_completion_port_width`) for `fu_real_complete`?** (L-81)
17. **What does "LR-older" mean in the SC verdict, and which comparison implements
    it?** (L-82)
18. **Where are F06 and P20 tracked, given they appear nowhere in the file except the
    header?** (L-76)
19. **Do the 8 unaccounted §7 census rows indicate missing attestation or stale
    arithmetic?** (L-80)
20. **What is the `seqnum` in `create_vec_load` for, given the Q-6 seqnum ban?**
    (L-118)
21. **Where is the post-ORB liveness proof (PSQ §3.6) and what is its test?** (L-02)
22. **What is the `eorn`/`IORN` definition, and what is the `eorn`/`free_credits`
    invariant?** (L-27, L-31)

---

## Appendix A. Slice → consolidated finding map

| Slice | Consolidated |
|---|---|
| A-01 | L-02 (merged with E-10) |
| A-02 | L-17 |
| A-03 | L-18 |
| A-04 | L-19 |
| A-05 | L-20 |
| A-06 | L-21 |
| A-07 | L-22 (merged with B-14) |
| A-08 | L-23 |
| A-09 | L-24 |
| A-10 | L-25 |
| A-11…A-15, A-17…A-25 | L-76…L-89 (A-16 → L-118) |
| B-01 | L-12 |
| B-02 | L-05 |
| B-03 | L-04 |
| B-04 | L-06 |
| B-05 | L-03 |
| B-06 | L-26 |
| B-07 | L-27 (definition gap; invariant half → L-31) |
| B-08 | L-28 |
| B-09 | L-29 |
| B-10 | L-30 |
| B-11 | L-32 |
| B-12 | L-33 |
| B-13 | L-34 |
| B-14 | L-22 (merged with A-07) |
| B-15 | L-35 |
| B-16 | L-36 |
| B-17 | L-37 |
| B-18 | L-38 |
| B-19 | L-39 |
| B-20 | L-74 (merged with F-13) |
| B-21…B-28 | L-90…L-97 |
| C-01 | L-01 |
| C-02 | L-07 |
| C-03 | L-08 |
| C-04 | L-40 |
| C-05 | L-41 |
| C-06 | L-42 |
| C-07 | L-43 |
| C-08 | L-44 |
| C-09 | L-45 |
| C-10 | L-46 |
| C-11 | L-47 |
| C-12…C-18 | L-98…L-104 |
| D-01 | L-09 |
| D-02 | L-10 |
| D-03 | L-48 |
| D-04 | L-49 |
| D-05 | L-50 |
| D-06 | L-51 |
| D-07 | L-52 |
| D-08 | L-53 |
| D-09 | L-54 |
| D-10 | L-55 |
| D-11 | L-56 |
| D-12 | L-57 |
| D-13, D-15…D-21 | L-105…L-112 (D-14 → L-31) |
| E-01 | L-11 |
| E-02 | L-58 |
| E-03 | L-59 |
| E-04 | L-60 |
| E-05 | L-61 |
| E-06 | L-113 |
| E-07 | L-14 |
| E-08 | L-13 (merged with F-09) |
| E-09 | L-62 |
| E-10 | L-02 (merged with A-01) |
| E-11 | L-63 |
| E-12 | L-64 |
| E-13 | L-31 (merged with B-07/D-14) |
| E-14 | L-114 |
| F-01 | L-15 |
| F-02 | L-16 |
| F-03 | L-65 |
| F-04 | L-66 |
| F-05 | L-67 |
| F-06 | L-68 |
| F-07 | L-69 |
| F-08 | L-70 |
| F-09 | L-13 (merged with E-08) |
| F-10 | L-71 |
| F-11 | L-72 |
| F-12 | L-73 |
| F-13 | L-74 (merged with B-20) |
| F-14 | L-75 |
| F-15, F-16, F-17 | L-115…L-117 |
| F-18 | L-118 (merged with A-16) |

## Appendix B. Method note

Six slices, each spec-first, each barred from `docs/reviews/` and `docs/status.md`:
A — parent Block spec; B — LSQParentCL / LQSupport / StoreSetCL; C — LoadQueue
RAR / RAW / Replay; D — LoadUnit / StoreUnit; E — MergeBuffer / PhysicalStoreQueue;
F — VectorLSQ / VirtualLoadQueue / VirtualStoreQueue / TestbenchInjection. Cross-references
were checked only against other `block_spec_cl/` spec files. The consolidation
deduplicated six overlaps, re-verified the highest-stakes findings by grep against the
spec text (L-01, L-02, L-04, L-05, L-07, L-08, L-09, L-12, L-13, L-15), checked two
slice open questions against other slices' evidence (§4.5), and verified the CL side
of L-05/L-74 against the tree (no `pymtl3/o3/lsq_v2/` directory; `store_set_cl.py`
violation signature and storeList fields). No review file, no `status.md`, and no
prior LSQv2 review was opened at any point. No test suite was run. No commit or push
was made.
