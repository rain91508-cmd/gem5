# Plan 2A — L1/L2 multi-cycle BPU transport (cPred-L2 = gshare)

Date: 2026-09-28. Status: **authorized to implement** (user ruling).
Design record: [ADR-0049](../o3_core/adr/0049-l1-l2-multicycle-bpu-design.md) —
this file is the *sequencing*, not the design. Derivations of the rulings
S1–S21: [2026-09-26-plan-set-l1-l2-tage.md](2026-09-26-plan-set-l1-l2-tage.md).

## 0. Baseline

`0abdf70e93` (S21 2-byte counter index + S18 `maxFTPerCycle = 1`) and
`adf89f3e07` (ADR-0049 + spec de-stale) are committed; the tree is clean.
Already true of the model: resolve-time training with one writer, the slot-folded
counter index, `maxFTPerCycle = 1`. **Not** in the model: everything in this plan.
Out of scope for 2A (phase 2B): TAGE, real banks, the `gindex`/`gtag` folded
history — so nothing in 2A may depend on a bank existing.

## 1. The three items ADR-0049 §14 left open — closed here

| # | Item | Ruling for 2A | Why it is not a punt |
|---|---|---|---|
| O-1 | Dense-window member count vs bank count: does the arbiter extend the in-flight bound? | **Deferred to 2B.** No answer needed now. | Banks exist only for TAGE's tagged tables (S14); 2A's cPred-L2 is gshare, which keeps the combinational batch read that the one-cycle configuration already assumes. The question is a property of the bank count, so it is answered when the bank count exists. |
| O-2 | L2 eviction/replacement policy | **L2 inherits §3.6's policy verbatim**: whole-window admission, no reference counts, invalid-way-first then LRU victim, in-place slot reuse. | L2 is specified as "the same window structure with more capacity" (ADR-0049 §2), so a second policy would contradict that. `L1 ⊆ L2` (allocate-always-in-L2) is what makes L1 eviction loss-free, and it depends on the *array* semantics, not on which way is chosen — so the inheritance is safe and the choice is not load-bearing yet. |
| O-3 | Provisional taken-returns / indirects: RAS + iPred at stage 1, or stall? | **Stage 1, with the shadow RAS and the read-only iPred lookup.** Accepted cost: 1 FT/2c for those classes (already ADR-0049 §8). | Deferring them to finalize would mean the lookahead PC cannot advance past a taken return or an indirect — which is the entire purpose of run-ahead. ADR-0049 §3 already establishes that a predictor's *history* gets a lookahead view and its *table* does not, and S8 verified the iPred read path writes nothing, so stage 1 needs no restore leg for it. |

## 2. Design correction to my own spec text, found while planning 2A.0

§3.5 as committed says the **resolve** emits an install "only if the stored record
disagrees". That is not implementable at the resolve: the row is pointer-only
(§2.1) and holds `ft_wbase` + `ft_bitmap` — **not** the record's target or class —
and reading the BTB window again at the resolve would be a second read-port use
per cycle on an array this design declares 1R1W (ADR-0049 §9), for a value the
predict already read cycles earlier.

**Correction (recorded, not silently implemented): the agreement test is evaluated
by the BTB's update path, which is the only holder of the record.** Hardware-
faithful (a matched-way write compares before writing), it preserves in-place slot
reuse and never re-allocates, and the port-pressure motive survives because
installs now fire at ≤1 per resolve (the resolve is scalar), so the pending buffer
is not the constraint it was when the commit walk issued per-member installs.
Consequences: `_do_resolve`'s `arms` becomes `taken` (no residency term at all for
issuance), `btb_resident()` stays as the *training* predicate, and §3.5's condition
5b becomes a property of `btb_update_req`'s effect rather than of emission.
Spec §3.5/§3.8 + ADR-0049 §9/§10 get that wording in 2A.0.

## 3. Work packages

Ordered so that **every package through 2A.4 is behaviourally inert against the
baseline** — the machinery is introduced at zero latency first, so any deviation
after it is attributable to the new mechanism alone.

**Criterion revised by measurement (2A.1).** The original wording was
"cycle-exact", and 2A.1 replaced it with the instrument that actually holds:
**commit-stream identity**. `rv64mi-p-csr` moved +25 cycles and the merged tree
moves `rv64ua-p-lrsc` +1874 relative to pre-merge, and in both cases the retire
logs are **byte-identical** (10509 and 301 lines, `tools/diag/commit_log.py`,
same `PYMTL3_SCHED_PERM_SEED`): the same instructions, in the same order, with
the same register values — only the timing differs. So a package is inert when
its stream matches, and a stream mismatch is the only signal that may not be
explained away.

**A claim this plan made and then retracted.** The first version of 2A.1's note
said the shift came from the placeholder `s.l2 = None` perturbing the CL
schedule. Measured properly on the merged tree, that is **false**: the
placeholder form, an inert private attribute and an inert public attribute all
give the same count *and* the same `DUMP_SCHED` schedule dump as the clean tree.
The +1874 was a confound in my own A/B (I had restored `btb_v2_cl.py` from a
snapshot taken before the 2A.0 admission fix, which is the change that really
moves that number). Consequence: **2A.1b is withdrawn** — the schedule-float
thesis it was built on had no evidence behind it.

### 2A.0 — S6: update-if-disagreeing — **DONE**, measured cycle-neutral
- **Files:** `o3/btb_v2_cl.py` (`_write_cell` / update path: skip the write when
  `target`, `br_type` and the class flags already match), `o3/bpred_unit_v2_cl.py`
  (`_do_resolve`'s `arms` per §2 above), `o3-block-tests/BPredUnitV2/`
  (`TestDirectCondResidencyFilter` — 4 tests flip from "emits nothing" to
  "agrees → no write, disagrees → repair write"), new BTBv2 pins.
- **Exit (met):** suites green and every gate ELF at its HEAD value — add 2453,
  bne 2482, ld_st 4452, mi-csr 3527, ua-p-lrsc 17416, uc-p-rvc 1666.
- **What the exit criterion caught.** The first implementation put the agreement
  test inside `_write_cell` and cost **+1874 cycles on `rv64ua-p-lrsc`**
  (17416 → 19290). Not from the extra requests (restoring the old emission rule
  reproduced the same number) and not from the skipped cell write — from the
  install request's **admission side effects**: it re-marks the way live and
  promotes it in the set's LRU. A hot loop branch re-installing its own identical
  record every iteration was re-ordering replacement state for the whole set.
  Dropping the agreeing group before admission restored every value exactly. Both
  directions are now pinned through the victim choice they imply.
- **Method note, because it nearly misled the diagnosis:** a single gate-ELF run is
  not determinism evidence — the runner prints `det=0`, and `rv64mi-p-csr` was read
  as both 3552 and 3527 from identical code. ×3 repeats plus one fixed hash seed are
  what separated the real +1874 from a ±25 noise band.
- **Also fixed en route:** `_do_update`'s docstring still described the commit-time
  train arm and `cfg_cpred_train_mode` routing that ADR-0048 deleted; the stale
  "Called ONLY from the corrective path" note on `_do_btb_install` too.
- **Design consequence carried into 2A.6:** an install's port cost is not just a
  pending slot — the array's admission/replacement state is part of what a request
  buys. The write-priority rule must count requests that were DROPPED as no-ops
  separately from those that wrote, or the census will hide this exact bug class.

### 2A.1 — Configuration surface + the L2 array, inert — **DONE** (inert proven by commit stream)
- **Files:** `o3/params.py` (`L2Enable=false`, `predict_latency=2`, `L2Entries`,
  `L2Ways`), `o3/bpred_unit_v2_cl.py` (instantiate a second `BTBv2CL` as `l2`;
  with `L2Enable=false` it is constructed but never probed), BPU §7.1 wiring note.
- **Exit (met, on a criterion 2A.1 itself revised):** suites green (BPredUnitV2
  293+1xf, BACV2 84) and the **commit streams identical to HEAD** for `rv64ua-p-lrsc`
  and `rv64mi-p-csr` at a fixed permutation seed. Three things the measurement
  forced:
  * **`l2` is constructed only when enabled — no `None` placeholder**, because an
    idle 16× array is pure elaboration and memory cost in every block test. The
    original justification (schedule perturbation) was measured and withdrawn;
    see the preamble.
  * **Guard placement:** `predict_latency >= 1` raises only when L2 is enabled, so
    the one-cycle configuration stays constructible with a parameter it ignores
    (`test_latency_below_one_without_l2_is_not_rejected`).
  * **Pass-through pinned, not assumed.** BAC owns the BPU, so `cfg_l2_enable` /
    `cfg_predict_latency` are BAC's to thread — and pinned in BACV2, because Step
    1's `dec_bpu_btb_miss` lesson is that a knob with no producer stays invisible to
    every test.
  * Tooling: `tools/diag/commit_log.py` looked for the ELFs three directories too
    high (`src/cpu/riscv-tests`) and could not have run as checked in.

### 2A.1b — **WITHDRAWN** (its evidence was a confound; kept as a method note)

Filed as "the frontend's timing is not invariant to incidental layout, so an
unpinned same-cycle edge must exist". The controls kill it: placeholder, private
and public inert attributes each reproduce the clean tree's cycle count **and**
its `DUMP_SCHED` schedule dump exactly, and the two shifts I attributed to float
have other explanations — one was my own file-restore confound, the other is
upstream's merge (a real +1874 timing change with an identical retire stream).

**What survives from it, and is adopted:** `DUMP_SCHED=<file>` plus
`commit_log.py` under `PYO3_PYMTL3_COPY` are now the standard pair for any "the
cycles moved" claim — stream first, schedule dump if the stream matches and the
count doesn't, and a copy-tree run before attributing anything across two
trees.

### 2A.2 — accept/finalize split at latency 0 — **part A landed; the relocation is BLOCKED with a 5-second reproducer**
- **Files:** `o3/bpred_unit_v2_cl.py`. New state: the in-flight record
  `{in_flight_id, window_base, tag_image, saved_tos}` (a skid array sized
  `predict_latency × maxFTPerCycle`), the provisional-response latch, and
  `_do_finalize()` that **runs in the same cycle it accepts** when
  `predict_latency == 1`. Allocation moves *into* finalize even though nothing
  yet runs ahead — so the allocation sites relocate without a behavior change.
- **Rule check:** `tag_image` must be captured at stage-1 accept (S3). I1 parity
  moves to the finalize point (§0 I1's multi-cycle clause); `i1_violation`
  re-pointed, and a new instrument `zero_provisional_alloc` asserted (a stage-1
  accept must change no SM occupancy).
- **Exit (met, on the revised criterion):** the FULL retire log — PCs, order,
  architectural register values, `seq=` numbers and physical-register labels — is
  **byte-identical to HEAD** on `rv64ui-p-add`, `rv64mi-p-csr` and
  `rv64ua-p-lrsc` at a fixed permutation seed, with the other tree supplied by a
  real checkout through `PYO3_PYMTL3_COPY`. `accept_count == finalize_count ==
  alloc_total` is pinned per window; `provisional_alloc` is the should-never-fire
  counter, and its severability is structural: only an allocation performed while
  the accept guard is set, or a finalize with no record in flight, can raise it.

- **Part A landed** (the record + the three censuses + their load/pay/commit
  sites, with the allocation statements left exactly where they were): bge/bne/
  bgeu pass, retire logs byte-identical to HEAD on bge (556 lines), bne (529) and
  add (877) at a fixed permutation seed, BPredUnitV2 293+1xf, BACV2 84.
- **Part B — the relocation — is blocked, and the exclusions are verified, not
  guessed.** Three gated variants, each differing from the previous by one thing:
  marks/counters inline (**passes**) → same marks, allocation moved into
  `_finalize_window()` (**fails bge**) → plus the accept-side `cpred_curr_ghr`
  read removed (**still fails**).
- **The hypothesis above was WRONG, and two probes close it (2026-09-29).** The
  composed gate does not run `CLLineTracePass` at all: `run_elf` applies
  `DefaultPassGroup()` and nothing else, and the pass appears in this tree only
  in `tools/run_o3_trace.py` behind `--line-trace`. So no wrapper rebinding is in
  the loop. The two probes separate *call frame* from *placement*:
  - **Probe 1 — frame only.** The five allocation statements moved verbatim into
    a nested `_finalize_window()` called at exactly the same point in
    `_predict_ft`, returning `(row_idx, ckpt_idx, h0_image)`. **bge/bne/bgeu 3
    passed.** A deeper frame changes nothing.
  - **Probe 2 — placement only.** The same helper hoisted to `construct` scope,
    with the callee marking `_pending_accept[tid]` and `up_process` — which
    composition puts LATER in the same cycle (this file's own ordering note at
    `:1129-1139`) — doing the allocation. **3 failed in 3.08 s** with
    `AssertionError: StorageManager: peek-advance buffer full
    (cfg_max_peek_advances=1)` (`o3/storage_manager_cl.py:1503`).
  **Verdict: the blocker is WHEN the allocation runs, not how it is framed.**
  Deferring it past the callee's return is not a behavior-neutral relocation,
  because (a) `predict_ft` returns `row_idx`/`allocated` synchronously and the
  callee body then reads the fresh row twice more in the same call (`i1_row`
  §0-I1, `wrow["ft_wbase"]`), and (b) the admission check `_can_cover_entry()`
  is evaluated on the *callee-side* SM view, so an allocation performed in
  `up_process` spends a second per-cycle pending-alloc credit the check never
  accounted for.
- **Consequence for the package split (a plan change, not a code bug).** The
  relocation is inseparable from the **provisional-response latch**: allocation
  can only move to the finalize stage once the response no longer has to carry a
  row index. At `predict_latency == 0` the two stages are the same cycle by
  definition, so 2A.2 was never a behavior-neutral step — it is 2A.5's step. Two
  options for the retry, in order of preference: keep the allocation in the
  callee and split only the *census* until the latency opens (part A is exactly
  that, and it is committed), or build the latch first — provisional response
  without `row_idx`, finalize installs it — and move the allocation with it.
- **Outcome of attempt 1: reverted.** It passed the predictor suites, all three block suites and
  the retire-log comparison — and still **broke `rv64ui-p-bge`** deterministically
  in the composed ISA gate (2/2 runs; `bne` also failed once, then passed: two
  *different* tests across runs, so treat any single-run pass there as noise). At
  HEAD all three of bge/bne/bgeu pass. Bisect got one step: the checkpoint payload
  source is **excluded** — forcing `_finalize_window` to read the live register
  again, exactly as before the split, still failed. Untouched suspects are the
  accept-side read of `cpred_curr_ghr` and the new `up_process` load/pay sites
  (`_next_accept_count` etc. were inserted next to a `_next_* = _state_*` block
  whose loads sit inside a conditional, so the counters may not be loaded every
  pass — a census bug at worst, and that is the next thing to check).
  *(Attempt 1's suspect list is now closed by the probes above: the second one is
  the right site, but nothing is wrong with it — an allocation moved there is a
  timing change, not a census bug, and the first one is innocent.)*

- **Process lesson, adopted as a rule for 2A.3+: `rv64ui-p-bge` takes 5 seconds.**
  The composed ISA tests for the branch classes are the cheapest real gate this
  model has, and they go in the loop *from the first edit*, not after a suite
  pass. Retire-log identity on three sampled ELFs is evidence about those three
  ELFs. 2A.1/2A.2 both illustrate it: the criterion is right, the *sampling* was
  the weak part.
- **The R19 finding — a discipline rule that turned out to be load-bearing.** The
  first implementation had stage 1 write `_next_inflight_id` and a persistent
  `_inflight` list from inside the `predict_ft` **callee**, which this file's own
  comments forbid (R19/R_FV05: a CalleeIfcCL may write `_pending_*`, never
  `_next_*`). Measured consequences, none of them stylistic: the retire log
  diverged from HEAD on `rv64mi-p-csr` in **132 lines** (same PCs, same
  architectural values, different `seq=` and phys-reg labels), and the composed
  Testbench **failed an ISA test, `rv64ui-p-bgeu`**. Moving the record into a
  `_pending_inflight[tid]` buffer paid and cleared by `up_process` made all three
  retire logs bit-identical again and the failure disappear.
- **Datum for the parallel scheduling investigation:** so a callee writing
  `_next_*` produces real timing divergence in this model, while genuinely inert
  perturbations (an unread attribute, private or public; a new pending buffer; a
  new payment loop) produce none in the schedule dump or the counts. That points
  at same-cycle visibility of `_next_*` state rather than at block-order
  permutation per se.

### 2A.3 — BAC lookahead PC, advance-on-finalize (still latency 0) — **DONE, cycle-exact**
- **Files:** `o3/bac_v2_cl.py` (`_state_lookaheadPC` per tid, `_next_*` mirrors,
  P0/P1 order), BAC §4.6/§3.1, BPU §1.1/§1.8.
- **The two-PC discipline** (ADR-0049 §3, BAC §4.6): `bacPC`/FTQ/committed history
  move **only** on finalized records; the lookahead PC advances on provisional
  responses. At latency 0 the two are the same cycle, so behavior is unchanged and
  the *plumbing* is what lands.
- **`BPUProvisionalResp` / `BPUFinalizedRecord` are DEFERRED to 2A.5** (revision of
  this section's original file list). Two reasons: `bpu_predict_ifc_v2.py` declares
  itself FROZEN at Layer 0, and this package has no consumer for either shape, so
  adding them now buys a dead dataclass — the same class of surface step 1 spent a
  whole pass deleting ("a field with no producer, an arm with no test, both
  green"). The accept bit is deferred with them for the same reason.
- **What landed instead:** generation now *reads* `lookaheadPC`; the provisional
  response advances it; `ftq_insert` + the `bacPC` advance are the finalize leg.
  Seven committed-PC reset sites were enumerated and paired (`_squash`, `set_pc`,
  `clear_states`, deactivate, the `up_commit` reset mirror) — that enumeration is
  the actual content of this package, and the §4.6 parity check is what proves it
  complete.
- **Exit met:** cycle-exact. `rv64ui-p-bge` 2727 / `rv64ui-p-add` 2454, FULL retire
  logs byte-identical to HEAD under a HEAD worktree via `PYO3_PYMTL3_COPY`; gate
  bge/bne/bgeu 3 passed; BACV2 91 (7 new `TestBACV2LookaheadPC` pins), Fetch 208,
  Decode 115, FrontEnd 16, FTQ 168, BPredUnitV2 293+1xf.
- **The parity check has teeth — mutation-verified, and the mutation caught me.**
  Dropping the `_squash` mirror makes `rv64ui-p-bge`/`bgeu` fail in 2.3 s with
  `BAC §4.6: lookaheadPC 0x800000e0 != bacPC 0x80000050`, i.e. the check names the
  split rather than corrupting silently. Restoring it by `cp good ../bac_v2_cl.py`
  from inside `Testbench/` did **not** restore the model (wrong `..`) — it wrote a
  stray file into `o3-block-tests/` and left the mutation in place, which is why
  the new squash pin failed. A block test caught a mistake an ISA run would also
  have caught but attributed to something else; the stray is removed and the final
  bytes are the ones re-verified above.

### 2A.4 / 2A.5 — **SUPERSEDED by ruling A (2026-09-29): merged into 2A.4′ below**
- Their grill premise was that the accept/finalize split is inert at latency 0.
  2A.2's probes plus `bpred_unit_v2_cl.py:1129-1139` show it is not (see 2A.2's
  verdict). What cannot be staged cannot be sequenced, so the two packages become
  one. Their file lists, their constraint-risk note and their acceptance criterion
  are adopted below unchanged.

### 2A.4′ — The transport package: provisional accept, finalize-domain allocation, real retry — **IN PROGRESS**
- **Ruling (A).** One package, `predict_latency >= 1`, **scoped behind
  `cfg_l2_enable`** the way §4.6 scopes it: the one-cycle path stays normative and
  byte-identical when L2 is off, and the split legs exist only when it is on.
  Acceptance is therefore two things, not one — the existing composed gate must
  not move (L2 off, `rv64ui-p-bge/bne/bgeu` + retire logs), and an **L2-enabled
  run must be correct** with censuses behaving as designed.
- **Files:** `o3/interfaces/bpu_predict_ifc_v2.py` (accept bit on the request;
  `BPUProvisionalResp`, `BPUFinalizedRecord`), `o3/bpred_unit_v2_cl.py` (accept
  path, `_do_finalize` in `up_process`, triple compare → retry),
  `o3/bac_v2_cl.py` (finalize-consume leg: insert + `bacPC` advance; retry leg:
  restore `lookaheadPC`, discard younger records; generation gated by `ready`),
  `o3/btb_v2_cl.py` (pipelined-response latch, in-order and latency-generic),
  `o3_control`/frontend wiring for the new caller/callee pairs. BPU §1.1/§1.8/§3.9,
  BAC §3.1/§4.5/§4.6.
- **Ordering inside BAC's tick** is what makes the split legal, and it is fixed by
  the composition fact: retry consume → **finalize consume (insert, `bacPC`
  advance)** → generate (provisional only, `lookaheadPC` advance). Generation can
  never consume a record finalized in its own cycle, because `bac.up_tick` runs
  before `bpu.up_process`.
- **The frozen-interface note:** `bpu_predict_ifc_v2.py` declares itself FROZEN at
  Layer 0. This package widens it. That is authorized by S1/S7 (plan-set
  `2026-09-26-plan-set-l1-l2-tage.md` §4 — a provisional response carries no
  `bb_idx`, the finalized record carries it), and the header's freeze note is
  amended with it rather than silently violated.
- **Constraint risk (Traps #14/#16/#17), adopted from 2A.5:** the new same-cycle
  edges are `M(bpu.provisional_resp) < U(bac.up_tick)`,
  `M(bpu.finalized_record) < U(bac.up_tick)`, `M(bpu.retry) < U(bac.up_tick)`, and
  BAC's window read before `predict_req`. A cycle here presents as
  `UpblkCyclicError`; the fix is an edge removal or a phase split, never a
  `@update_ff` doing interface work.
- **Stages, each gated:** **T1** BPU accept/finalize + the two message shapes
  (BAC untouched, so the composed gate is the control); **T2** BAC's
  finalize-consume leg + `ready` gating; **T3** retry leg, kill set, squash/resteer
  void all in-flight; **T4** instruments and acceptance — censuses
  (`retry_count`, `fill_count`, `in_flight_max <= bound`), a
  `PYMTL3_SCHED_PERM_SEED` sweep, and the L2-enabled correctness run.

#### T1 — the mechanism (authorized 2026-09-29, ruling A) — **DONE `fdb952715e`**

- **Landed as written**, with three decisions the mechanism text left open:
  1. `_alloc_pair(tid, tag_image, stage)` is the **single** site that spends
     `hist_alloc`+`cpred_chkpt_alloc`; the `provisional_alloc` census is raised
     *inside* it when `cfg_l2_enable and stage != FINALIZE`, so the census and the
     rule share one code path — the census cannot be bypassed by a fourth call.
  2. `_can_cover_entry()` **stays at accept**. It is a read of the SM's pending
     view, and with `maxFTPerCycle = 1` nothing else can spend the credit between
     accept and finalize — which is also exactly the accounting that probe 2
     violated when it allocated from `up_process` without moving the check.
  3. The row effects (`cur_bb_idx`/ANB) ride the **existing** `_pending_predict`
     channel, emitted by finalize, so one-cycle and multi-cycle publish them from
     the same code. The `i1_violation` instrument moved to finalize with them
     (ADR-0049 §5).
  4. The bound is the one-deep `_pending_inflight[tid]` slot itself: an occupied
     slot refuses a second accept, **side-effect free**, before any lookup or push.
- **Amended two 2A.1 pins** in `test_bpu_v2_l2_config.py`, because ruling A
  supersedes their premise — "enabling L2 changes NO prediction" is no longer the
  contract, "the answer may not change; the allocation carrier does" is. The
  strong half of the second pin (the L2 array stays empty) is kept, and its drive
  now names the finalize's row — with the armed path its `correct()` call was
  raising the §1.4 anchor law on `bb_idx=-1`, which is the law working, not a bug.
- **Verified.** L2-off is the control and it is unmoved: `bge` 2727 / `add` 2454
  with **0-line retire-log diffs** against the pre-T1 tree, gate bge/bne/bgeu
  pass, BACV2 91, FTQ 168, Fetch 208, Decode 115, FrontEnd 16, BPredUnitV2
  **305+1xf** (12 new `test_bpu_v2_transport_t1.py` pins).
- **Frozen-interface note applied, not bypassed:** `bpu_predict_ifc_v2.py`'s
  header now says the freeze holds for §1.1's two shapes (which stay exactly as
  frozen and remain the one-cycle response) and is superseded **for the transport
  shapes only**, citing plan-set §4 / spec §1.8 / ADR-0049 §6.
- **Still open after T1 (that is T2, not a defect):** nobody consumes
  `finalized_record(tid)`, so an L2-on run cannot yet drive the composed core —
  `bacPC`, the FTQ and BAC's status must move to the finalize-consume leg, and
  `ready` must become a port instead of a callee-side refusal.


**T1 deliberately does not re-read the tables at finalize, and does not retry.**
The reason is a dependency, not a shortcut: §3.9's `RETRY: lookahead views ← front`
is an *exact* restore only if every speculative view has a `front` register to
restore to — direction GHR, RAS tos, iPred history, path history (ADR-0049 §7's
five views). Today each has exactly one register, advanced at predict. Inventing
the retry before those registers exist would make "lookahead ← front" restore to
whatever the predict-time advance left behind, which is not the law. So:

1. **Accept (the `predict_ft` callee, only when `cfg_l2_enable`).** Everything
   today's callee does — steps 1-4b, the terminal mux, the RAS push/pop, the iPred
   lookup, the GHR bit push — stays at accept and keeps mutating the single view.
   What is *removed* from the callee is the allocation pair
   (`hist_alloc` + `cpred_chkpt_alloc`) and the row stamping; what is *added* is
   the provisional triple `(terminal_idx, end_pc, pred_target)` and `count` into
   the `_pending_inflight[tid]` record that part A already carries, plus
   `_pending_accept[tid]`. The callee returns the provisional shape: `valid=True`,
   `accepted=True`, **`bb_idx` absent** (`NO_BB_IDX`), `hist_full` never set.
2. **Finalize (`up_process`, one window per cycle, strictly in order).** Reads
   `_pending_inflight[tid]`, performs the allocation part A deferred —
   `hist_alloc`/`cpred_chkpt_alloc` from the record's `tag_image`, ANB/`cur_bb_idx`
   exactly as §3.1 — stamps `ckpt_idx`, and latches an
   `FTQInsertReq`-shaped **finalized record**. It re-derives nothing: the record's
   own provisional triple is what is emitted. `_pending_provisional_alloc` becomes
   the should-never-fire census (an allocation outside finalize raises it).
3. **In-order latch.** A one-deep per-tid skid holds the finalized record until
   BAC consumes it in T2; until T2 lands, **nothing consumes it**, so with L2 off
   (every composed run today) BAC's synchronous path is untouched and the control
   gate stays byte-identical.
4. **Bound.** In-flight capacity is `_cfg_inflight_bound = predict_latency ×
   maxFTPerCycle`; `ready` (T2 consumes it) is deasserted at the bound.

**T1's acceptance is not "cycles unchanged with L2 on" — L2 on has no consumer
yet.** It is: (a) L2-off composed gate + retire logs byte-identical; (b) new BPU
unit pins driving the callee with `cfg_l2_enable=True`, asserting accept allocates
nothing, finalize allocates exactly once, the emitted record's triple equals the
provisional one, and `provisional_alloc` stays 0; (c) BPredUnitV2's existing suite
still green.

**Known debt this leaves, stated rather than hidden:** with one view per predictor,
accept and finalize mutate the *same* GHR, so the "allocate from `w.tag_image`"
line of §3.9 is honored only because part A snapshots the image at accept. T3 must
either add the front registers or re-grill that clause.

- **Carried over from 2A.2:** part B's relocation is not a separate step any more;
  it is T1. Part A's record and censuses are its already-landed substrate.
- **Carried over from 2A.4:** the `retry_count == 0` pin is retired as an
  aspiration — at latency >= 1 the comparison is real and may fire; what stays is a
  unit test that hand-injects a disagreeing provisional triple and proves the
  retry leg is exercised.


#### T2 — the mechanism: BAC consumes the finalized record (authorized 2026-09-29) — **T2a DONE `577e4e7145`; T2b open**

- **T2a landed** items 1, 2, 3 and 4 of the mechanism below: the consume leg at
  P1.5 (after P0/P1, before generation), generation provisional-only under the
  flag, the parity assert replaced under the flag, and `_void_transport(tid)` on
  squash/resteer/clearStates/deactivate. `void_inflight` is a BPU callee the
  BPU applies in `up_process` **ahead of** `_do_finalize`, so a killed window
  emits nothing; the already-latched record is handled by the same
  taken-delivery bookkeeping the consume leg uses, so there is no second
  clearing mechanism to keep in sync.
- **T2b remains:** `ready` as a port (today the bound is a refusal inside the
  callee), the `o3_control`/frontend cfg pass-through, and the first **composed
  L2-on run** — i.e. criterion (b) below, which T2a could not reach because the
  core cannot yet be built with the flag on.
- **T2a's acceptance, as measured.** L2-off is untouched: BACV2 110 (19 new pins),
  BPredUnitV2 305+1xf, FTQ 168, Fetch 208, Decode 115, FrontEnd 16; gate passes at
  perm seeds 1-2 and under `PYMTL3_DETERMINISTIC_SCHED=1`; `bge` 2727 / `add` 2454
  with **0-line retire-log diffs** against the pre-T1 tree.
- **A correction about the instrument, mine.** I first reported a 3-of-4 unpinned
  `bgeu` failure as a T2a regression and said the differential was decisive. It
  wasn't. Canonical at HEAD hits the same
  `CommitCL ADR-0048 §5: a resolve named a ROB slot that is not live` assert in
  **2 of 5** unpinned runs, and both trees pass every *specified* schedule
  (perm 1-4; det=1 × hashseed 1-3). An unpinned run draws a random schedule, so
  pass/fail counts at n≈4 measure the draw, not the change — the same sampling
  mistake this plan already records twice. Filed as its own work item (task #32),
  with the rates above, and probably the same scheduling issue the parallel
  `rv64ua-p-lrsc` investigation is on. **Rule, restated with teeth: a gate result
  is only evidence at a pinned seed, and a differential needs both trees run at
  that seed.**


**This is where cycles legitimately move**, with `cfg_l2_enable` on. Ruling A says
so explicitly; the L2-off path stays the byte-identical control.

1. **Consume leg, new P-level in BAC's tick, BEFORE generation.** Read
   `bpu.finalized_record(tid)` — the **committed** `_state_finalized` view, not
   `_next_finalized`. The documented composition edge `U(bac.up_tick) <
   U(bpu.up_process)` means a record produced by the BPU this cycle is *not*
   readable by BAC this cycle; reading the committed view is therefore a
   one-cycle consume, which is exactly what `predict_latency >= 1` means. If a
   record is present: `ftq_insert` it **verbatim** (§1.8's finalized-record law —
   no re-derivation, no field edits), advance `bacPC ← end_pc | pred_target` by
   the same terminal/no-terminal rule the one-cycle path uses today, then run the
   post-insert FTQFull latch.
2. **Generation becomes provisional-only when armed.** `start_pc` still comes
   from `lookaheadPC`; the response's `terminal_idx/end_pc/pred_target` advance
   `lookaheadPC` and **nothing else** — no `ftq_insert`, no `bacPC`, no status.
   `§4.6`'s table is the authority for which leg owns what. The 2A.3 parity
   assert is **disarmed under `cfg_l2_enable`** (it is a one-cycle invariant) and
   replaced there by a weaker, real one: `lookaheadPC` is never behind `bacPC` in
   program order, and the two may differ by at most the windows in flight.
3. **`ready` becomes a port.** BAC gates generation on `bpu.ready(tid)`; the BPU
   exports the predicate T1 currently hides inside the callee's refusal (skid
   occupied). Keep the callee's refusal as the last line of defense — a `ready`
   that lies must still not overwrite an outstanding record.
4. **Squash / resteer discard is T2, not T3.** `ftq_squash` already flushes the
   FTQ, so a record that finalizes after the squash would re-insert a dead path.
   Therefore a squash or resteer **voids the outstanding in-flight window and the
   latched finalized record** (§3.9's kill set, restricted to its squash/resteer
   trigger). What stays in T3 is the *other* trigger — the L2-vs-provisional
   triple compare that issues a retry.
5. **The reject protocol retires only when armed.** §3.1/§4.5's side-effect-free
   `hist_full` reject remains normative for the one-cycle configuration; under
   the transport, pools-short and FTQ-full both stall *finalize* and transitively
   deassert `ready` (§3.9, §4.6). The `predict_refused` pulse keeps its meaning
   ("this cycle's predict was refused") and gains the bound as one of its causes.

**Acceptance (T2).** Not cycle-exactness with L2 on. It is: (a) L2-off control —
`bge`/`bne`/`bgeu` pass and `bge`+`add` retire logs stay 0-line-diff vs canonical;
(b) L2-on **correctness** — at least `rv64ui-p-add`/`-bge`/`-bne` and
`rv64mi-p-csr` reach `exit=1` on an L2-enabled build, even at a moved cycle count;
(c) censuses — `accept_count == finalize_count == alloc_total`,
`provisional_alloc == 0`, `in_flight_max <= bound`; (d) BACV2/BPredUnitV2/FTQ/
Fetch/Decode/FrontEnd green at their new baselines; (e) a
`PYMTL3_SCHED_PERM_SEED` sweep of one L2-on ELF reproducing itself.

**How to get an L2-on build without touching params defaults:** every knob is a
constructor kwarg (`cfg_l2_enable`, `cfg_predict_latency`) and `BACV2` already
passes them through to the BPU it owns — so a diag/test driver can construct
`BACV2(cfg_l2_enable=True, cfg_predict_latency=1)`; a composed-core run needs the
same pass-through from `o3_control`/frontend, which is part of this package.



#### T2b — the armed core, and what the first L2-on run said — **DONE `cace216374` / `e412966279`**

- **Threading.** `cfg_l2_enable` + `cfg_predict_latency` now flow
  `O3CoreCL → FrontendV2 → BACV2 → BPredUnitV2CL`, and the bare-metal TB takes
  them, so `run_elf(...)` and `commit_log.py --l2 1` build an armed core.
- **First composed L2-on run (`predict_latency = 1`, pinned permutation seed):**
  `exit=1` on add 2456 (+2), bge 2729 (+2), bne 2485 (+2), sw 2395, lrsc 19293
  (+3), mi-csr 3529. **The +2 is the expected shape, not a missed cost:**
  generation runs one cycle ahead of the consume, so the FT stream shifts by a
  cycle and steady-state throughput is preserved — one cycle to fill, one to
  drain. Census on add: `accept == finalize == 1057`, `provisional_alloc == 0`,
  peak in-flight `1 <= bound 1`.
- **`ready` did not become a port in this stage, and that is a decision, not an
  omission.** The bound is already enforced twice — a side-effect-free refusal in
  the callee and a one-deep skid that cannot hold a second record — and the armed
  run never exceeds it. A port reporting a condition the storage already enforces
  would be a third place for the same law to drift, so it waits for 2A.6, where
  `Busy`/`FinalizeStall`/`Retrying` give it something to arbitrate.
- **The default moved from the architectural 2 to the implemented 1.** I added a
  raise for `latency > 1` expecting it to protect a default; it instead made 14
  L2-enabled tests unconstructible, because the accept skid holds ONE record per
  tid and bound = latency × maxFTPerCycle. An unconstructible default is worse
  than a narrower one: `params.py` says 1 with the reason, the raise stays
  (refusing beats silently degrading every second window into a bound refusal),
  and the widen-to-the-bound leg is explicitly 2A.6's. Amended pins: the default
  is 1; `test_two_windows_travel_in_order_one_emit_per_cycle` asserts bound 1 and
  says why its two windows are sequential — in-order *advance* is the property it
  checks, two-at-once is separately pinned by the bound-refusal test.
- **Instrument added:** `tools/diag/transport_census.py` (peak in-flight is
  sampled by the driver, not stored in the model).
- **Two findings it surfaced, filed rather than papered over:** task **#33** —
  `accept_count` counts rows with L2 off and windows with L2 on, so the dark run
  is not yet a valid control for the armed one; and a pre-existing
  `commit_log.py` `IndexError` on `rv64mi-p-csr` that fires in **both**
  configurations, so that crash was tool damage, not transport damage — the armed
  run passes csr on the pytest path.
- **Verified:** BPredUnitV2 306+1xf, BACV2 110, FTQ 168, Fetch 208, Decode 115,
  FrontEnd 16; L2-off gate 3 passed and `add`/`bge` retire logs 0-line diffs vs
  the pre-T1 tree.
- **Next is T3** — the L2 probe, the finalize triple compare and the retry leg,
  which needs the `front` registers T1 named as debt. 2A.6 still owes the wider
  skid, the write law and `ready`.

#### T3a — widen the accept skid to the bound — **ring DONE `sa-t3a-skid-pymtl3`; the armed run is NOT clean, and my T2b decision is what broke it**

- **The ring landed and is green at block level:** BACV2 110, BPredUnitV2 **323+1xf**
  (17 new pins in `test_bpu_v3a_skid_ring.py`), FTQ 168, Fetch 208, Decode 115,
  FrontEnd 16.
- **But the armed latency-2 run dies on BAC's own §4.6 gap assert:**
  `the finalized record starts at 0x800001c0 but the committed front bacPC is at
  0x800001a0` — exactly one FT (0x20) ahead, i.e. **a window was lost**.
- **Mechanism of the loss.** BAC's consume leg is gated on `bacStatus == Running`
  and relies on the skid *holding* the undelivered record: "the skid is a LEVEL: it
  holds its entry until the next finalize overwrites it" (`bac_v2_cl.py:655-660`).
  At bound 1 that held — one outstanding record means one outstanding finalize, so
  a stall could not be over-produced. At bound 2 the BPU emits a record **every**
  cycle it finalizes, so one FTQFull cycle in BAC lets the next emit overwrite a
  record BAC never took. Silent drop, then a gap.
- **This refutes the T2b decision, recorded as such.** I deferred
  `ready`/FTQ-full with the argument that a port reporting what the storage already
  enforces is a third place for the law to drift. The run says otherwise: the
  enforcement was only ever *accidentally* correct at depth 1, because the bound and
  the delivery capacity were the same number. §3.9's
  `if pools_short or ftq_full: STALL finalize` is not redundant with the ring — it
  is what makes a deeper ring safe.
- **T3b (authorized as the fix, not a workaround):** the BPU must not emit a record
  BAC cannot take. Per §3.9/BAC §4.6 ("FTQ full | checked at **finalize**; a full
  FTQ stalls finalize and transitively `ready`"), BAC tells the BPU its FTQ is full
  and `_do_finalize` **stalls instead of emitting** while it is. Reverting to the
  alternative — queueing records in a depth-`bound` delivery FIFO — would hide the
  drop but let the BPU keep finalizing into a stalled front end, so it is rejected
  on the spec's own wording.
- **Acceptance for T3b:** the census at `--l2 2` reaches `exit=1` with
  `accept == finalize`, `provisional_alloc == 0`, `peak == bound == 2` (never merely
  `<=`), the gap assert never fires, and the run shows the **`latency + 1`** cost
  law from point 5 (~+3 fill/drain at latency 2, not +2). L2-off stays byte-identical.

#### T3b — the finalize stall — **stall LANDED in the copy; three rulings issued 2026-09-30**

**Landed and correct as authored.** BAC drives a per-tid FTQ-full level;
`_do_finalize` stalls while it is set — no allocate, no emit, no drop, census
frozen, head stays at ring position 0 — and `pools_short` joins the same condition.
The §4.6 gap assert is silent at `--l2 2` on all four ELFs, and the stall was
mutation-checked in five directions (off → 6 fail; **drops instead of holds** → 6
fail; pools term removed → 5 fail; self-clearing level → 1 fail). Suites: BACV2
110 unamended, BPredUnitV2 331+1xf, FTQ 168, Fetch 208, Decode 115, FrontEnd 16;
L2-off gate 3 passed at perm=1 in both trees with 0-line retire diffs.

**Ruling 1 — the row index is resolved at FINALIZE, and this is T3a's bug, not a
T3b side effect.** `_do_finalize` published `cur_bb_idx`/`arm_anb` from the record's
**accept-time** `row_idx`. At bound 1 that is invisible because only one window is
ever alive; at bound 2 accept k+1 reads `cur_bb_idx` before finalize k spends it, so
finalize k+1 **rewinds** the register — the ring's `row_idx` ping-pongs 1↔2 while the
hist list holds only row 2, `cur_bb_idx=1` names a released row, Commit names it, and
BAC's `_anchor_or_fail` correctly raises. §3.9 already decides this ("a later window
of the same BB reuses `front_cur_bb_idx` unchanged") and BAC §4.6 rule 2 says a
window in flight **holds no row concept**. So: resolve the index at finalize; the
accept-time `row_idx` field goes. **Authorized.** Measured by the implementer and
deliberately not shipped: add 2457 / bge 2730 / bne 2486 / sw 2396, all `exit=1`,
`peak == bound == 2`, `provisional_alloc == 0`.

**Ruling 2 — `accept == finalize` was the wrong criterion from the start; it needs
the voided term.** §3.9's kill set voids *all* in-flight windows on a squash, so at
bound ≥ 2 a squash legitimately discards accepted-but-unfinalized windows. It held at
bound 1 only because the ring is empty at every cycle boundary there. The census gains
`voided`, and the law becomes **`accept == finalize + voided`** — measured residue on
add is 49 ≈ the squash count. Amending the criterion, not the transport.

**Ruling 3 — +4 stands; the expectation was not softened.** The plan asked for
`latency + 1` ≈ +3 and the run measures +4 (and +2 at bound 1). The extra cycle is
the inform-at-top-of-tick conservatism (deviation 1), i.e. the stall is **one cycle
conservative** — the safe direction, the opposite of the "consumed before produced"
+2 the plan warns about. Accepted as-is and recorded as a known, characterized cost.

**Pin gap filed, not waved.** Deleting `M(s.notify_ftq_full) < U(up_process)` was
caught by **nothing** — 8 tests passed at 9 perm seeds. The unit pins call the port
between ticks, so the edge is unobservable there; in composition the ordering is
carried by `U(bac.up_tick) < U(bpu.up_process)` (`frontend_cl.py:389`). A law with no
test is a law that will be deleted by the next refactor, so a composed-level pin is
owed.

**Carried-forward conflict to resolve in 2A.6, not here:** `alloc_total` rises
72 → 112 at bound 2. More rows for the same program is exactly what a rewind would
produce, so it must be re-measured after Ruling 1 and explained before it is called
correct.



**Why this comes before the retry, and why it is not 2A.6 work.** T2b left the
default at 1 because the accept skid is one record deep per tid; a latency of 2
would ask for a bound the storage cannot keep, so I raised instead of degrading.
That guard is now the thing being removed, and it has to be removed *before* T3:
an L2 that takes 2 cycles to vet a window cannot be modeled at all while bound 1
is the only legal configuration, and a retry leg tested only at the configuration
where the L2 answer arrives one cycle later is not testing the L2. The rest of
2A.6 (write law, port priority, `Busy`/`FinalizeStall`/`Retrying`) stays there.

**Mechanism.**
1. **The ring.** `_pending_inflight[tid]` becomes a fixed-size ring of
   `cfg_inflight_bound` record slots per tid: `_next_inflight[tid][k]`,
   `_next_inflight_head[tid]`, `_next_inflight_occupancy[tid]`. Fixed-size arrays,
   no dynamic allocation — hardware has none (R24), and the depth is a cfg value
   so the ring is `predict_latency × maxFTPerCycle` entries, never more.
2. **Occupancy is the SM's own pattern.** The callee refuses when
   `occupancy + accepted-this-cycle >= bound`, reading the same *pending-inclusive*
   view `_can_cover_entry()` already uses for `hist_is_full`/`chkpt_alloc.rdy` —
   that precedent is why a refusal at accept can be sound even though the marks are
   paid later in the cycle by `up_process`.
3. **`maxFTPerCycle = 1` is what makes per-cycle occupancy arithmetic exact**, and
   it becomes an *asserted* assumption, not a background fact: at most one accept
   mark per tid per cycle, else the bound arithmetic in (2) silently over-accepts.
   A census counts cycles where it violated.
4. **Strictly in order.** Finalize takes the head; a squash/resteer `void_inflight`
   empties the **whole ring** and resets head/occupancy — with depth > 1 the T2a
   version of the void (one slot) becomes a bug that leaves younger windows alive,
   so this is the part of §3.9's kill set that the widening must carry, not an
   add-on.
5. **Visibility, stated plainly.** The BPU emits a record at finalize; BAC reads the
   *committed* view, one cycle later. So the window's total front-end cost is
   `predict_latency + 1`, and a latency-2 run must show roughly +3 fill/drain, not
   +2. Any measurement that reads +2 at latency 2 means something is being consumed
   before it is produced.
6. **Configuration.** Drop the `latency > 1` raise; default goes back to
   `PredictLatency = 2` in `params.py` and the five signatures; add the upper guard
   that the ring is sized from the bound at construct time (no magic 2 anywhere).

**Acceptance.** (a) L2-off stays byte-identical — gate pass + `add`/`bge` retire logs
0-line diff; (b) at latency 2 an armed run reaches `exit=1` on
`rv64ui-p-add/bge/bne/sw` with the census `peak_in_flight <= 2`, `accept == finalize`,
`provisional_alloc == 0`, and `accept - finalize ≈ bound` on a branch-dense ELF (the
ring is actually holding more than one window — otherwise depth 2 was never
exercised); (c) `transport_census.py` gains `--l2 N` reporting peak vs bound; (d)
BACV2/BPredUnitV2 green at their new baselines, with the bound pins amended from 1 to
the configured value and a new pin that a void clears a **multi-entry** ring.

#### T5 — the L2 access path: probe at accept, allocate-always-in-L2, L1 ← L2 fill — **IN PROGRESS**

**Why this is the next package and not the retry.** §3.9's `RETRY` compares
`(terminal_idx, end_pc, pred_target)_L2` against the provisional triple. There is
no L2 answer to read: `s.l2` is constructed when `cfg_l2_enable` and is touched by
nothing — `test_nothing_ever_reaches_the_l2_array` is a passing pin of that fact.
Wiring the compare first would build a mechanism that can never fire, against a
table that is permanently empty, which is the dead-surface class step 1 deleted.
So the L2 array has to be given its reads, its installs and its fill law first.

**Mechanism (all of it already normative; this package implements, it does not
decide).**
1. **Probe at accept.** `predict_ft` issues `s.l2.window_req(...)` with the **same
   window key** in the **same cycle** as the L1 read (§1.8: "btb_window_req (L1) /
   L2 probe | same window key, same cycle"). **An L1 hit does NOT cancel the L2
   probe** — the spec's own reason is that discarding the L2 response breaks
   `L1 ⊆ L2` bookkeeping, so no `if l1_hit: skip_l2` shortcut is allowed.
2. **Keep the L2 result with the window.** The L2's answer for the window is stored
   in the in-flight record and consumed at finalize. **This package does NOT
   compare it and does NOT retry** — it lands the read, the write and the fill, and
   the L2's answer is used only for the `L1 ← L2` fill decision below. Stated
   plainly so nobody reads a silent compare into it.
3. **Allocate always in L2.** Every install path that today writes L1 also installs
   into L2 (`§1.8`/ADR-0021's "always allocates in L2", whose antecedent ADR-0048
   moved to the **resolve** event). One install, two arrays, same
   update-if-disagreeing law in each — L1's admission no-op from 2A.0 is not
   duplicated logic to re-derive; it is one rule applied to each array.
4. **The fill at finalize.** §3.9's last line: `if L2_hit and L1_miss: L1 ← L2
   fill`, capacity-driven and **independent of the retry decision**, and a fill is
   never droppable (a record L1 lacks is invisible to L1 forever), whereas an
   *update* may be dropped and counted.
5. **Ports and the write law follow.** Two arrays means one 1R1W port each, so the
   §7.1 "1R1W per array, read-first" accounting becomes real instead of nominal.
   Where one cycle wants both an install and a fill on the same array, §3.9's
   priority (older squash → younger resteer → **fill → update**) decides, and
   `l1_update_dropped` counts rather than asserts. **If a clean implementation of
   1–4 forces a port decision that is not already written down, that is a plan gap
   to report — do not settle it in code.**
6. **`L1 ⊆ L2` is the acceptance invariant**, and it must be checked by a census or
   an assertion, not argued: every valid L1 entry exists in L2.

**Amends, does not delete:** `test_nothing_ever_reaches_the_l2_array` (2A.1) now
asserts the OPPOSITE — with L2 on, an install must reach L2. Keep its strong form
inverted as a pin, and keep the L2-off half of that class (the dark path touches
nothing).

**Acceptance.**
- **L2-off is byte-identical** (the L2 code path does not exist when disabled):
  gate `bge/bne/bgeu` pass and `add` 2454 / `bge` 2727 stay **0-line** retire-log
  diffs vs the pre-T1 tree.
- **Armed, bound 2:** add/bge/bne/sw still `exit=1`; censuses `l2_reads > 0`,
  `l2_hits > 0`, `fills > 0` on a branch-heavy ELF, `provisional_alloc == 0`,
  conservation `accept == finalize + voided + live` exact.
- **A non-vacuity mutation for every new number**: deleting the L2 probe must make
  `fills` and the `L1 ⊆ L2` check fail, not merely change a count.
- **`L1 ⊆ L2` holds at the end of every armed run.**
- Suites green at their new baselines; **no cycle-exactness claim** — with L2 on,
  cycles are expected to move and that is legitimate.

**Sequencing after T5:** T6 = the front registers (`_state_*` per speculative view
plus a `front` copy) and the §3.9 triple compare + retry + kill set; T7 = 2A.6's
`ready`/`Busy`/`FinalizeStall`/`Retrying`, retiring the accept-side `hist_full`
reject in the armed configuration, and the full write-law sweep; then 2B = TAGE.

#### T6 — cPred-L2: the second counter stage that vets every member — **AUTHORIZED, dispatch serialized behind T5**

**Confirmed missing, by search rather than memory:** zero hits for `cpred_l2` /
`l2_cpred` / `CpredL2` across `o3/`, `o3/interfaces/` and `params.py`. The BPU holds
**one** cPred instance, selected `gshare | bimodal`, which is cPred-L1. §1.8's row
"cPred-L2 = selectable {gshare, TAGE}, vets **every** BTB-resident member of the
window" has no implementation at all. So the direction path is still
single-stage while the *target* path is getting its second stage in T5 — and a
finalize compare with no second direction answer is exactly the never-firing
mechanism T5 was sequenced to avoid.

**Why gshare-L2 first, and why that is inside the decision record, not a new one.**
§11 assigns TAGE to phase 2B and §18's/§1.8's "selectable {gshare, TAGE}" makes the
L2 engine a configuration choice. Instantiating the **same family at a larger
geometry** therefore (a) needs no TAGE code, (b) makes the compare real for the
reason §10 states — an interior member can disagree and I-B promotes it to terminal
— and (c) leaves the TAGE slot open rather than closing it. The knob added is
`cfg_cpred_l2_type`, default `gshare`; `TAGE` must raise "implemented in 2B" rather
than silently falling back to a gshare table the run then mistakes for TAGE.

**Mechanism.**
1. **A second cPred instance** (`gshare_v2_cl` or `bimodal_v2_cl` per the knob),
   larger geometry, its own cfg block: `CPredL2NumCounters`, `CPredL2GhrWidth`,
   plus the bank fields §10 requires. Its checkpoints come from the **same** cPred
   checkpoint machinery the L1 uses today — one list of images, two readers, not two
   parallel checkpoint chains.
2. **Read at finalize, not at accept.** §1.8: the accept leg answers from L1; the
   finalize stage is where the L2 result exists (§10: "L2 predicts **every**
   BTB-resident member"). So the L2 lookup is issued for the window's member set at
   finalize, using the record's carried `tag_image` — the H₀-reader rule and I1 are
   unchanged and configuration-independent.
3. **Per-member vetting is the actual semantic gain.** Today a single nominated
   terminal gets a direction; the L2 must produce a direction for **each** member, so
   the finalize can discover that an interior member flips to taken, which changes
   the terminal and therefore the triple. That is what makes the §3.9 compare
   meaningful and is the reason "compare the terminal only" is not an acceptable
   subset.
4. **Conflict-freeness is structural, per §10**: the **bank bit comes from the PC's
   2-byte slot field**, and folded path history XORs **only into index bits above
   it**. S21's rule is already landed for L1 (`index = ((key >> shift) ^ fold ^ ghr)
   % N`, `fold = SLOT_FOLD_MASK % N` when `key[1]`) and must be **reused, not
   re-derived** — the same contract-owned `slot_fold_for()`. Any hash that touches
   the bank field silently voids conflict-freeness, so a pin must fail if the fold
   is applied at or below the bank bit.
5. **Training stays one event.** §10's first bullet: resolve-time training, one
   writer, unchanged and configuration-independent. Per-array question — does the
   resolve train L1 and L2, or only L2? — is **the one genuine gap in this package's
   authority**. ADR-0049 §10 gives the install arm for arrays but does not spell out
   counter-table training duplication. **Do not decide it in code.** If the
   implementation reaches a point where it must pick (only-L2, both, or
   both-with-L1-suppressed-on-agreement), stop and report it as a plan gap; the
   three answers have different accuracy/area consequences and the user rules.
   **RULING RECEIVED (2026-09-30): both tables are trained at every resolve, and a
   collision follows §3.9's port priority with a counted drop.** The deciding
   argument was measurement hygiene, not area: if L1's counters drift stale against
   the committed path, L1 and L2 disagree for a reason the model introduced, and the
   retry census that T6/T7 exist to read becomes an artifact of the training rule.
   Sequencing ruling in the same exchange: **T6 before T7, nothing in parallel.**
   Consequences that follow from the ruling and are therefore in scope now:
   (a) `l1_update_dropped` and its L2 counterpart become real counters, and a
   resolve that can only reach one table must count the drop, not silently skew the
   pair; (b) the T5 port claim (`_l1_fill_claim`) must extend to the training writes,
   since direction (5) makes the resolve a third writer on the same arrays; (c) the
   ADR-0049 §10 silence on counter duplication should be closed with a one-line
   amendment once T6 lands, citing this ruling.
6. **`ready`/bound/stall machinery is unchanged.** The L2 read at finalize is a new
   port user, so §7.1's read-first accounting now has three claimants on the
   direction path; if that creates an arbitration the spec doesn't state, it is the
   same class of gap as (5) — report, don't arbitrate in code.

**Merge order: T5 → T6, serialized.** Both edit `bpred_unit_v2_cl.py`; a parallel
dispatch would have to rebase an entire run. `sa-t6-cpredl2-pymtl3` is created by
force-re-copying **after** T5 merges.

**Acceptance.** L2-off byte-identical (gate 3 passed; `add` 2454 / `bge` 2727 with
0-line retire diffs). Armed: `exit=1` on add/bge/bne/sw; a new census
`l2_direction_reads > 0` and **`member_disagreements > 0`** on a branch-heavy ELF —
without the latter the per-member vetting is dead code and the compare still only
sees terminal-level differences; `provisional_alloc == 0`; conservation
`accept == finalize + voided + live` exact; conflict-freeness pinned by a table where
a co-located pair would collide if the fold touched the bank bits. **No cycle
expectation** — with cPred-L2 present, direction disagreements are legitimate and are
the point, and until T7 they must not change control flow, so a cycle move at this
stage means something is consuming the disagreement early. Report which numbers
actually differ across permutation seeds before calling any sweep evidence.






### 2A.6 — Write law, ports, `ready`/Busy, the bound and the skid
- **Files:** BPU (`ready`, Busy/FinalizeStall/Retrying states per §6.1; FTQ-full
  check moves from BAC's post-insert leg to a **finalize stall**; `hist_full`
  predict-reject retired for this configuration), `o3/btb_v2_cl.py` (1R1W
  read-first accounting; write priority older-squash → younger-resteer → L1 fill →
  L1 update, with `l1_update_dropped` counted not asserted), BAC §4.5/§4.6,
  BPU §1.8/§3.9/§6.1/§7.1, **and** `o3_control`/`frontend` wiring for the new
  caller/callee pairs.
- **Note the spec dependency:** retiring the `hist_full` reject changes a
  *documented deadlock guard* ("never emit a fall-through FT through a rejected
  predict"), so its replacement (a window that cannot finalize never touches
  committed state) must land in the same package, and BACV2's rewritten reject-protocol
  tests are the ones that will argue — expect to re-derive them, and keep them as
  one-cycle-configuration tests if `L2Enable=false` still supports the leg.

### 2A.7 — Acceptance and instruments
- Instruments (all already declared in the design): `predict_accept_count`,
  `finalize_count`, `retry_count` **by reason** (L2-hit / shape / target),
  `fill_count`, `l1_update_dropped`, `in_flight_max`, `zero_provisional_alloc`,
  `i1_violation` at finalize, and the **no-functional-seqnum** assertion (D1).
- Gates: install-visibility (ADR-0049 §9) re-run; composed riscv-tests `-p-`
  suite locally; the `-v-` farm owns the wide regression (standing rule: do not
  run it locally); branch-dense microbench reporting restart rate and effective
  FT/cycle; 5-seed sweep.

## 4. What each package does to the specs

2A.0 rewrites §3.5 condition 5b's evaluation site (§2 above). 2A.2/2A.4 extend
BPU §3.9 with the record fields and the retry comparison actually implemented.
2A.3 re-derives BAC §3.1's phase table and §4.2's enqueue-to-consumption table
(the 2 becomes a floor). 2A.5 makes ADR-0049 §8's bound observable. 2A.6 retires
BAC §4.5 for this configuration and lands §6.1/§7.1. Implementation status stays
in this file; the specs state only the functional rule.

## 5. Risks

1. **Constraint cycles** at every new BPU⇄BAC edge (Traps #14/#16/#17) — the
   highest-probability blocker, and the reason 2A.2–2A.4 run at latency 0.
2. **BACV2 suite re-derivation**: 2A.6 removes a backpressure mechanism those tests
   pin; if `L2Enable=false` keeps the old leg alive, both configurations need
   coverage and the test file must be split by configuration, not edited in place.
3. **`_anchor_or_fail` stage move**: anchors now name finalize-created rows; a
   squash arriving while a window is in flight must not reference a row that does
   not exist yet — the kill set (2A.4) is what makes this safe, so 2A.4 must land
   before any latency is opened.
4. **Slot-reuse interactions**: 2A.0 changes write behavior on a path that P3
   fixed for double-allocation; the BTBv2 slot-pool exhaustion pin must stay green.
5. **Measurement honesty**: after 2A.4 the cycle-exact property is the only
   regression signal available; if it breaks early, stop and diagnose rather than
   "re-baseline" — re-baselining at 2A.5 is legitimate, at 2A.2 it is a bug.
