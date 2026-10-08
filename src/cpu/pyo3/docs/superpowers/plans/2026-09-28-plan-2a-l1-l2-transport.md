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

**Remaining order as of 2026-10-02, corrected the same day** (the first version of this list
opened with a training fix that turned out to be already implemented — ADR-0050 §1(b)).
T1–T6, T7a and T7c are landed (T5 `b9eed42186`, T6 `4b8a3d060e`; T7a/T7c and the `ready` fold
are committed-pending in the working tree).

```
  2A.8a   measure k: branch-dense microbench + members-per-window histogram
             ── LANDED (histogram + pins + measurement); the authored ELF is
                demoted because median.riscv already gives 30% multi-member windows
  #40     a composed L1/L2 disagreement       ── MET at shipped geometry:
                median.riscv armed default, retry_total 42 three runs running,
                every law PASS.  See the T7b precondition note.
  #42     armed-lrsc bimodality               <- no longer a T7b gate (see the T7b section)
  T7b     front registers + the RETRY leg     <- LANDED 2026-10-07 (B1 447a9a8c2a / B2a 5aaa2e94e8 / B2b)
  2A.8b   D1 BTB banking, per-bank buffers + MRU slots, L1 window-wide fill
  2A.8c   D4 sat bit in SHADOW + D2/D3/D5 banks, buffers, drop vocabulary
  T7d     write-law sweep over the new ports  ← ADR-0050 closed its 3 blocking questions
                (#49 bank-count sweep RUN 2026-10-04; the write-LAW half is open)
  2A.8d   D6 suppression enabled + the §7.1/§3.9/§6.5 amendments
  2A.8e   D2 part 1: per-bank counter port census + the L1 bank knob  ← LANDED
  2A.8f   #49's bank-count sweep: the curve, its plateau and its price  ← RUN
  2A.8g   R9: a train is an RMW — the read port serves maintenance too  ← LANDED
  2A.8h   #57: census-harness cycle counts are order-dependent; committed stream is not ← RESOPED
  2A.8i   R10: fold field, L1 16/2R1W, L2 32/1RW, window-wide reads  ← BUILT, gate open
```

**Every step in 2A.8 is cycle-neutral in the dark configuration.** This package used to open
with a training behavior change that would legitimately move dark cycle counts and force a
one-time re-baseline of the gate numbers; that change turned out to be already implemented, so
the exception is withdrawn and the **inert-through-2A.4 property above holds for the whole
remainder of the plan**. §5's risk 6 (the two opposite acceptance criteria) is withdrawn with
it — there is no longer a step that must move cycles to be correct.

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
  **#33 CLOSED 2026-10-07.** The dark marks moved off the ANB allocation to a
  single post-refusal site (exactly where the armed L2 probe sits), so both
  configurations count **accepted predicts**: `accept == finalize` is now a law
  between two marks rather than one site writing two names. The magnitude the old
  site hid: `rv64ui-p-add` marked **66** against **1028** accepted, because only a
  BB's *entry* allocates and every continuation window inside a live BB was
  invisible; and `_pending_accept[tid] = 1` was a flag, so two allocations in one
  cycle collapsed into one. Dark now 1028 vs armed 1057 on the same ELF — the 29
  gap is real geometry (refusals/stalls differ between the paths), not a unit
  mismatch, which is the first thing this makes comparable.
  Correction to the filed diagnosis: the missed case is a **non-entry
  continuation**, not a branch-less FT — a branch-less *entry* allocates like any
  other. The pin is cut accordingly (`test_dark_accept_counts_every_accepted_predict`:
  accept 3 / finalize 3 / alloc 2). Behaviourally inert, as the task predicted:
  dark streams byte-identical to HEAD on `add` and `bge` (same cycles, same `seq`).
  The census's L2-off VERDICT no longer carries a "#33 open" caveat; it asserts the
  dark invariants (ring never holds a window, nothing voided, no triple compared)
  with the accept/finalize pair stated in the new unit.
  **Follow-on the fix itself exposed:** `accept_multift` — the witness for a cycle
  accepting more predicts than `maxFTPerCycle`, a value §7.1 calls ASSERTED — had
  never joined `get_perf()` and was never printed. With dark now marking per
  accepted predict instead of setting a flag, that guard became live in dark too, and
  an unprintable guard is #33's own defect class in a new place. It is exported,
  printed and asserted 0 in both configurations: measured dark `add` 1028/1028,
  armed 1057/1057, dark `median` 26745/26745 (`refused_cycles=2071`), all at
  `maxFTPerCycle=1` with `accept_multift=0` — so the assert is live but
  **unexercised** at this geometry, which is recorded rather than smoothed over.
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

#### T5 — the L2 access path: probe at accept, allocate-always-in-L2, L1 ← L2 fill — **LANDED `b9eed42186`**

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

#### T6 — cPred-L2: the second counter stage that vets every member — **LANDED `4b8a3d060e`; its non-vacuity acceptance line later withdrawn by T7a**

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

#### T7 — decomposition, as sequenced after T6 landed (2026-09-30)

T6 was re-scoped to cPred-L2 (the plan's original "T6 = front registers + retry"
moved here), so 2A.6 now owns four separable laws. They are serialized because all
four touch `_do_finalize`, and each one's evidence is the previous one's regression
baseline:

**T7a — the §3.9 triple compare, READ-ONLY.** Compute the L2 triple from what the
record already carries (`l2_resp` + `tag_image`) and census the disagreement **by
reason**; consume nothing, change no control flow.
- **The terminal is compared by SLOT, never by list index.** T6 established the
  reason and the re-keying helper (`_slot_dir_of`): the two member lists come from
  two different array reads, so the k-th record of each is not the same branch.
  The record therefore gains one carried field — the provisional terminal's
  absolute slot — written at accept where the index is still meaningful.
- **What the L2 stage owns, and what it therefore may not answer.** §1.8's array
  rows make the L2 stage exactly BTB-L2 + cPred-L2; RAS and iPred are single-stage.
  So an L2 terminal that is a `return`/`indirect` at a slot L1's terminal was not
  has **no L2 target**, and inventing one would be a second lookup. That case is
  reported as a *shape* retry — which is also what §3.9's "the triple subsumes
  every trigger" bullet says to do, since I-B turns a direction difference into a
  shape difference. A target difference is therefore only claimed when the terminal
  slot is the SAME and its class is BTB-owned (`direct`/`call`), where
  `rec.target` is a legal answer.
- **Step 4b's demote law applies to the L2 triple too.** `{terminal >= 0,
  target = NO_PRED_TARGET}` is not a prediction on either stage; comparing an
  undemoted L2 triple against a demoted provisional one would census the demote as
  a disagreement.
- **Reasons censused:** `retry_shape` (terminal slot or `end_pc` differ),
  `retry_target` (same slot, different BTB-owned target), `retry_total`.  Plan
  2A.7 names exactly this "by reason" split.
- **Non-vacuity.** `retry_total > 0` on at least one branch-heavy ELF, and a
  mutation that deletes the compare must take `member_disagreements`' companion
  numbers to zero without changing anything else. If the compare is zero
  everywhere, T7b has no evidence to justify the restore and that is the finding.
- **Zero cycles may move** — armed and dark. A cycle move at T7a means the compare
  is already feeding control flow.

**T7b — the `front` registers and the RETRY leg.** The §3.9 `advance` line is
unimplemented: the GHR pushes stayed at accept, so accept and finalize advance the
same register and there is no `front` to restore *from*.  This package introduces
the committed view per speculative register (cPred GHR first — RAS `saved_tos`
already travels in the record), advances it with the FINAL direction bits at
finalize, and makes `lookahead ← front` + kill-younger exact.  BAC's half already
exists (`_state_lookaheadPC` vs `_state_bacPC`); the §1.8 `retry` message is the
missing edge.

**T7c — `ready` as a port, §6.1's `Busy`/`FinalizeStall`, retiring the armed
`hist_full` reject.**  Landed — see the T7c report below.

**T7d — the write-law and port sweep.**  §3.9's priority (older squash → younger
resteer → **fill → update**) extended to the T6 training writes, which made the
resolve a third writer on the same arrays.  **The three law questions that blocked it are
CLOSED (2026-10-02), and the answers came from ADR-0050's review rather than from a sweep** —
which is what re-sequences this rung:

1. *what counts as a collision between two counter-table writes in the same cycle* → a
   **per-bank-port** collision, and the two tables are separate ports (task #45, whose own
   acceptance line is the forced non-vacuity test).
2. *a fill wider than the 8-entry install buffer* → **the question dissolves.** D1 makes the
   `L1 ← L2` fill one window-wide write per bank, so it is never partially placed and never
   "wider than" a buffer whose entries are whole windows (D5's never-droppable row).
3. *queue or port* → **both, under two names** (D5): a queue refuses admission and costs
   latency, a port arbitrates and loses writes. `l1_update_dropped` currently straddles the
   two and must be split before any sweep reads it.
   **SPLIT 2026-10-07 (ADR-0050 D5 landed)**: `btb_l1_fill_port_lost` and
   `btb_dual_install_queue_full` on the BTB, `cpred_lN_train_law_skipped` and
   `cpred_lN_train_skid_full` per counter table, with `writes + law_skipped + skid_full ==
   resolve_train − filtered` asserted in the census. This removes the last stated blocker
   for T7d/#56, and the sweep now has a column that moves only with ports — measured
   `fill_port_lost = 33` against `queue_full = 0` on `median --l2 1`.

**T7d therefore runs after 2A.8b and 2A.8c, not before them.** A priority sweep over
array-wide single ports would validate the resource set the banking step then replaces, and
its numbers would be evidence about a model that no longer exists. The priority *order* is
unchanged by any of this — ADR-0050 refines §9's port story and leaves the order intact.

#### T7a — the §3.9 triple compare, read-only — **DONE 2026-09-30**

Landed as specified: `_do_finalize` forms the L2 triple from what the in-flight
record already carries (one pass, so no member is read twice), compares it in
**slot** space against the provisional triple, and counts the difference by
reason.  Nothing consumes the census.  New instruments `triple_compared`,
`retry_shape`, `retry_target`, `retry_total`; one carried field
`terminal_slot`; 16 pins in `test_bpu_v7_triple_compare.py`.

**The package earned its keep by refuting itself, not by adding a number.**  The
first version reported `retry_shape` 2 on `add`, `bge` and `sw` and 3 on `jalr`,
and every one of those events had L1 and L2 holding the **identical** record: the
census was measuring the compare's own reading rules rather than any disagreement
between the stages.  Two laws came out of it, both now pinned as regressions:

1. **The L2 triple is read over the FT's forward range.**  BAC filters its L1
   window read by `start_pc` (BAC §3.3), so the provisional triple describes the
   part of the window at and after the FT's start; a whole-window L2 read does
   not.  All four `-p-` events were the reset vector's slot-0/slot-2 record
   sitting **behind** the FT (`wbase=0x80000000`, `start_pc=0x80000004` and
   `0x80000008`).  Left in, T7b's retry would have fired on every mid-window
   entry — which is precisely the thrash §3.9's "retries target the oldest
   in-flight window only" is written to make cheap, and it would have looked
   like the mechanism working.
2. **Step 4b's targetless demote applies to the L2 triple too.**  `{terminal >= 0,
   target = NO_PRED_TARGET}` is not a prediction on either stage, and
   `_end_pc_of` is evaluated on the demoted value, so a targetless provisional
   triple is `(-1, window_edge, 0)`.  `jalr`'s three events were `IndirectUncond`
   records whose target reads back 0 — the null pool slot a metadata-only record
   holds — demoted on one side only.
3. Related, and it **amends T6's acceptance**: the L2 stage must not consult a
   counter for a non-conditional member (§2.4 forces those taken).  T6 read every
   member's cell, so an untrained counter under a forced-taken L1 answer counted
   as a direction disagreement.  `add`/`bge` at seed 1:
   `member_disagreements` **3 → 0** and `cpred_l2_reads` **36/37 → 31/32**.  T6's
   "non-vacuity number" was therefore partly an artifact of the reading rule, and
   §T6's acceptance line "`member_disagreements > 0` on a branch-heavy ELF" is
   **withdrawn** — the mechanism is real (the pins prove per-member vetting
   fires) but on these ELFs the two counter tables simply do not disagree.

**Measured, at the pinned seed, bound 2.**  L2-off is byte-identical: `add` 2453 /
`bge` 2726 with **0-line retire-log diffs** (877 / 556 commits) against the
pre-T7a tree, and gate `bge/bne/bgeu` pass — plus, by construction, every new line
in the model sits under `cfg_l2_enable`.  Armed, ten locally-runnable ELFs
(`rv64ui-p-{add,bge,bne,bgeu,jal,jalr,beq,sw}`, `rv64uc-p-rvc`, `rv64ua-p-lrsc`):
cycles unmoved relative to pre-T7a (`add` 2457 / `bge` 2730),
`triple_compared == finalize_count` and the conservation law hold on all ten,
`provisional_alloc == 0` everywhere, and `retry_target == 0` everywhere.

**`retry_total > 0` is NOT established by any composed run — and that is the
honest state of the acceptance line, not a passing grade.**  After the two
refutations above, all ten locally-runnable ELFs report zero retries.  The
reading is that these tests are too small and too straight-line for two BTBs of
this geometry to disagree about the forward part of a window: L2 is 16x L1, every
install goes to both, and a capacity miss that changes the FT's terminal needs a
working set L1 cannot hold.  The consequence for **T7b** is concrete and is now
its precondition: the retry leg must not be built on the composed runs available
here, because they cannot show it firing.  The mechanism has to be validated
first on the case §6.5 already names as a required TDD anchor — the **branch-dense
microbench**, two 2B conds inside one aligned 32B window — or on a deliberately
starved L1 geometry.  Building the restore before that exists would repeat the
T5/T6 pattern of shipping a mechanism whose evidence is a block test alone.

**The gap law 1 exposed, and the recommended §3.9 amendment.**  The spec pins
`finalize(w)` at **block** granularity, where `w` is an FT, and the L2 probe at
**window** granularity (§1.8's `btb_window_req` row — "same window key, same
cycle").  BAC filters its L1 window read by `start_pc` (BAC §3.3: an FT begins at
`bacPC`, which is mid-window after any resteer), so the provisional triple
describes the window's forward part while the L2 read describes the whole window.
§3.9 says nothing about reconciling the two, and the first version of the compare
invented retries out of that seam.  **Recommended one bullet under the `RETRY`
block of §3.9:** *"The L2 triple is formed over the FT's own range — the records
of the probed window at and after the FT's start PC. A branch behind that PC is
not a member of this FT on either stage, and counting it as one is a disagreement
the model introduced."*  That is a functional rule, so it belongs in the spec, not
only in this file.  Law 2 needs no amendment: §3.1's step-4b demote is already
configuration-independent and §3.9's triple simply inherits it — the code, not the
spec, was the side that had skipped it.

#### T7c — `ready` as a port, BPredUnit §6.1's named states, the armed `hist_full` reject retired — **DONE 2026-09-30**

Three legs, all spec-stated, all landed together because the middle one is what
makes the other two checkable.

1. **`ready` is now a port.**  BPredUnit §1.8's row (`ready | BPU -> BAC |
   1 | Deasserted at the in-flight bound, and TRANSITIVELY when finalize stalls`)
   is implemented as a `CalleeIfcCL` reading the SAME pending-inclusive view the
   accept leg uses: one expression, two readers, so the caller's hold and the
   callee's refusal cannot disagree about the cycle they are made in.  It is
   deliberately ONLY the bound — the stall's effect on `ready` arrives
   transitively through the ring filling, and a `ready` that also tested the pools
   would deassert for windows that need no row and stall a productive fetch.
   **BAC holds on it BEFORE the window read**, not just before the predict:
   `BTBv2CL._window_req` buffers an MRU promotion on a hit, so a "held" cycle that
   still reads the array is not held.
2. **The armed `hist_full` reject is retired** (§3.9: pools-short stalls
   finalize, and the side-effect-free reject is a ONE-CYCLE mechanism that does not
   apply).  The one-cycle reject stays exactly where §5.5 keeps it.  A
   consequence this file did not name: the F-72 forward-progress detector read
   `predict_refused` as its "blocked" conjunct, which is the ONE-CYCLE signal;
   under the transport that conjunct is now always false, so the detector would
   have gone blind in exactly the configuration with the new deadlock shape.  Its
   predicate is configuration-aware now: armed reads `finalize_stalled`, dark
   reads `predict_refused`.  Retire and detector term ship in one package, which is
   what 2A.6's "its replacement must land in the same package" requires.
3. **The §6.1 states are named.**  `finalize_stalled` (per-cycle level),
   `finalize_stall_cycles` (census) and `bpu_status` in
   `Ready`/`Busy`/`FinalizeStall` — DERIVED from conditions the block already
   computes, with no state register to drift.  `Retrying` is absent, and its
   absence is pinned.

**Measured (`rv64ua-p-lrsc`, the only locally-runnable ELF with real pool pressure,
pinned seed).**

| run | cycles | accept refusals | holds on `predict_ft.rdy()` | finalize-stall cycles |
|—|—|—|—|—|
| pre-T7c, armed | 17420 (10 runs, one value) | 1609 | (no guard existed) | (not counted) |
| T7c, armed — mode A | 17420 (×7 of 16) | 0 | 1609 | 11607 |
| T7c, armed — mode B | **19294** (×3 of 16) | 0 | 3868 | 13439 |
| pre-T7c, dark | 19290 (6 runs, one value) | 3646 | n/a | n/a |
| T7c, dark | 19290 (6 runs, one value) | 3646 | 0 | 0 |

The dark rows are the control and they are unchanged to the cycle, which is the
point: the one-cycle reject is untouched, and dark is stable at 19290 across six
processes before and after.  **The armed paragraph I wrote here — that the retire
cost +1874 cycles and therefore "the armed configuration was looking better than it
is" — is withdrawn; see the retraction below.**  What is actually true is weaker
and more interesting: the retire moved nothing reliable, but the armed configuration
acquired a second mode that the pre-T7c tree does not have.

**Correction, on the record.**  An intermediate version carried TWO gates at the same
site (an armed-only early return ahead of the census-bearing one), so the census read
0 while the port went low 1866 sampled cycles, and I reported that as "BAC was blocked
upstream on every one of those cycles".  It was not — the second gate was
unreachable.  Deduplicating them turned the census on; the "+1874" it appeared to
explain was never the dedup either — it was the two modes of a run that is not
single-valued.  A claim about an unexercised arm needs a number, and a claim about a
cycle delta needs a DISTRIBUTION.

**Other armed ELFs** are unchanged to the cycle (add 2457, bge 2730, bne 2486, bgeu
2960, jal 1107, jalr 1502, beq 2431, sw 2396, rvc 1670) with `finalize_stall_cycles`
220--1488 and `ready_hold_cycles == 0`: the `ready` port is live only where the pools
are actually pressured, and locally that is `lrsc` alone.

**Verified.**  L2-off byte-identical: add 2453 / bge 2726 with 0-line retire-log diffs
against the pre-T7a/T7c tree (877 / 556 commits); gate `bge/bne/bgeu` pass.  BPredUnitV2
**405 + 1 xfail** (11 new pins in `test_bpu_v7c_ready_states.py`), BACV2 110, FTQ 168,
Fetch 208, Decode 115, Commit 70, FrontEnd 19.

**RETRACTION --- `rv64ua-p-lrsc` armed is bimodal, so no single-run delta on it is
evidence (2026-10-01).**  The table above quotes armed `lrsc` at 19294 cycles
(pre-consolidation) against 17420 (pre-T7c) and reads that as the retire making the
armed configuration look better than it is.  Re-measuring the SAME tree, five runs at
`PYMTL3_SCHED_PERM_SEED=1`, `PYMTL3_DETERMINISTIC_SCHED=1` and `PYTHONHASHSEED=1`,
returns BOTH values, and the pairing is not seed-determined:

    det=1 hash=1 : 17420 17420 19294
    det=1 hash=2 : 19294 19294 19294
    det=1 hash=7 : 17420 17420 17420
    det=1 hash=13: 17420 17420 19294

Ten-run controls settle the attribution, and they reverse the obvious reading:

    PRE-T7c tree, armed lrsc : 17420, 10 runs, ONE value
    CURRENT  tree, armed lrsc : 17420 x7, 19294 x3
    either tree, dark lrsc    : 19290, 6 runs, ONE value
    either tree, armed add    : 2457, 6 runs, ONE value

So the bimodality is **not** pre-existing per-process noise that both trees share: it
is **introduced by T7a/T7c**, it is confined to the armed configuration, and locally
it is confined to the one ELF where the transport is actually pressured.  And the two
modes are not one execution measured twice — each is self-reproducing and internally
consistent, with different work in it:

    mode A : cyc 17420, accept_count 5729, alloc_total 2479, stall 11607, holds 1609
    mode B : cyc 19294, accept_count 5771, alloc_total 2481, stall 13439, holds 3868

42 more accepts, 2 more rows, 1832 more stall cycles, +1874 cycles.  Something at the
start of the run forks the fetched stream, and the fork survives a pinned schedule
seed AND a pinned `PYTHONHASHSEED` — which points at the residual order
nondeterminism already recorded in status.md (`DynamicSchedulePass._stable_src_loc`
("",0) for codeless blocks, ties broken by `id()`), now with a *behavioral* consequence
because T7c removed the accept-time early-out that used to make the order not matter.
The 1874 magnitude is also the exact signature of BTB install-ADMISSION churn recorded
in the 2A.0 entry, so the amplifier is plausibly the same one: whether a hot branch's
install reaches admission, and so re-orders the set's replacement state.

This invalidates every single-run comparison above built on armed `lrsc`, including
"+1874 cycles from the retire" and the inference drawn from it.  What survives: the dark-vs-armed
DISTINCTION (dark refuses 3646 accepts; armed refuses 0, structurally now) and the
census lines that count events rather than cycles.  Two consequences to carry forward:

* `finalize_stall_cycles` and `ready_hold_cycles` on `lrsc` are likewise
  run-dependent (13439/3868 and 11607/1609 are the two modes' values).  Quote them as
  a pair of modes, never as one number.
* Any T7b acceptance criterion must be measured as a DISTRIBUTION over repeated
  processes, or it will be mistakable for an effect.  This is the same class of defect
  as task #32 (unpinned-schedule resolve/ROB) and the recorded `det=1` residual
  (`DynamicSchedulePass._stable_src_loc` ("",0) ties broken by `id()`), now seen to
  change a cycle count by ~10% on a real ELF.

**T7b's precondition — task #40 — is MET at shipped geometry, on one program, three times
(2026-10-02).**  The blocking finding since T7a was that all ten locally-runnable `-p-` ELFs
report `retry_total == 0`: no composed run disagreed, so the restore had nothing to restore
*from*, and the branch-dense microbench became its stated precondition. Running the existing
instrument over `riscv-tests/benchmarks/` found the case without authoring anything:

| program | geometry | compares | `retry_total` | shape / target |
|---|---|---|---|---|
| `dhrystone` | armed, `--l1-sets 1` (16× ratio kept) | 36912 | 1932 | 1932 / 0 |
| `median` | armed, `--l1-sets 1 --l1-ways 1` (one-sided) | 41663 | 3208 | 3208 / 0 |
| `dhrystone` | armed, **DEFAULT** 16×4 L1 / 256×8 L2 | 35313 | **0** | 0 / 0 |
| `median` | armed, **DEFAULT**, complete run to `tohost` | 28184 / 28203 / 28203 | **42 / 42 / 42** | 42 / 0 |

The middle row is why the first two are not the answer: the same program, seed and cycle budget
at the geometry the model actually configures disagrees **zero** times. `dhrystone`'s retries
were a property of a 1-set L1.  The last row is the answer, and it holds three times over —
cycles moved 47875 / 47896 / 47896 and `triple_compared` 28184 / 28203 / 28203, but
`retry_total` was **42 in all three processes**, so it is a number and not a mode (unlike
`lrsc`, task #42).  Every law passes in both repeat runs:

```
accept == finalize + voided + live   30781 = 28184 + 2596 + 1      provisional_alloc == 0
triple_compared == finalize_count    28184                          peak(2) == bound(2)
retry_total == shape + target        42 = 42 + 0                    halted, exit=1 (real halt)
```

And the same run exercised the rest of 2A for the first time on a real program:
`ready_hold_cycles = 2025`, `finalize_stall_cycles = 14435`, `bpu_status = Busy`.  T7c's hold
had only ever been counted under artificial pool pressure; here the bound closes the port two
thousand times in a program that runs to completion and exits correctly.

What the result licenses:

1. **#40 closes and T7b is unblocked on evidence**, with a caveat that shapes it: the rate is
   **0.15%** of compares (42 / 28203), and only `median` produces it.  Nothing in the ISA suite
   does, and `dhrystone` does not at shipped geometry.  A 0.15% arm is worth building because
   §3.9 requires it, not because traffic demands it.
2. **Reachability is an L1-capacity phenomenon.** L1 is 16 sets × 4 ways ≈ 64 windows.
   `dhrystone`'s taken-branch window footprint fits inside that, so L2 knows nothing L1 lost
   and the two agree by construction.  `median`'s does not.  The retry arm is therefore not
   "rare", it is **footprint-dependent**, and the sweep of what else crosses that line is
   `mm` / `mt-matmul`, which exceeded the local wall-clock budget and are unmeasured.
3. **`retry_target == 0` in every program and every geometry**, starved included.  §3.9 admits
   a target claim only when the terminal slot matches and the class is BTB-owned, so the
   target half of T7b's restore has no composed evidence anywhere.  Building it against a
   hypothetical would repeat the pattern the T5/T6 retractions are on the record about; T7b
   should be the shape arm, with the target arm pinned by a block test that constructs the
   disagreement rather than waiting for one.
4. **The starved runs remain a legitimate test bed, not a measurement.**  They prove the
   compare and the census work end to end on real code, which T7a could not claim, and they are
   where a high retry *rate* can be produced on demand for T7b's tests.  They cannot estimate
   how often the retry fires in a machine anybody would ship — that number is 42/28203.

**Follow-up consolidation (2026-09-30, same package).**  T7c shipped the bound as a
THREE-way description of one law — `predict_ft.rdy()` tested it, the callee refused
it, and the new `ready` port reported it — which is exactly how three descriptions
drift.  They are now one predicate (`_ready_now`) with two views: `ready(tid)` is the
per-thread level BAC consults, and `predict_ft.rdy()` is its ANY-tid reduction.  The
callee's over-bound **refusal became a raise**, because §3.9 retiring the predict
reject leaves a refusal with nothing to mean, and a tolerant path was the only thing
that let a caller which never consulted `ready` keep running with the violation buried
in a census.  Consequences, all measured:

**Second consolidation, same day (the user waived R20).**  The fold above still left
§1.8's `ready` as its own `CalleeIfcCL`, with `predict_ft.rdy()` reducing the same
predicate — one law, two surfaces.  With R20 waived (a port's guard MAY state more
than the occupancy of the buffer its method writes), **the separate signal is gone**:
`s.ready` and BAC's `s.bpu_ready` rung are deleted, and §1.8's `ready` IS
`predict_ft.rdy()`.  That is the CL idiom for "may I send" — the level and the
acceptance test are the same object, so they cannot drift into disagreeing.  Two
consequences, both stated in the code rather than buried:

* **The guard is coarser than the level it replaced.**  `rdy()` takes no tid, so it
  is the ANY-tid reduction: one thread filling its ring closes the port for all.  At
  `numThreads == 1` — every configuration that exists today — the two are the same
  statement.  A second thread makes the coarseness real, and that is what the waiver
  buys; it is written at the BPU raise and at BAC's gate, not left as a footnote.
* **§1.8's row must be amended or it describes a signal that does not exist.**  The
  table lists `ready | BPU -> BAC | 1` as an interface.  Functionally the row is
  still exactly right (deasserted at the bound, transitively when finalize stalls);
  what changed is that it is carried by the request port's own guard.  Proposed
  wording for the row's Law cell: *"`ready` is `predict_ft`'s guard — BAC may not
  issue while it is low; there is no separate signal."*  Held pending confirmation,
  because a spec table is the contract and this is the first row whose implementation
  is a guard rather than a wire.

* **Behavior-neutral --- on the ELFs where the measurement means anything.**  Dark
  add 2453 / bge 2726 with 0-line retire-log diffs, armed add 2457 / bge 2730 / sw
  2396 unchanged, gate passes.  The `lrsc` row of the table above is NOT evidence,
  and the claim that the retire moved it +1874 cycles is retracted below.  What the
  raise does is structural: a correct caller never reaches it, so removing the
  tolerant path changes nothing except what a violation costs.
* **`predict_refused` is now a one-cycle-configuration signal, full stop.**  Armed it
  cannot pulse at all (the sole armed producer was the bound refusal).  The F-72
  detector's armed conjunct was already moved to `finalize_stalled` in T7c, so it
  stays sound; the census comment and `test_a_caller_that_ignores_ready_raises…` say
  so in the suite.
* **Six pins re-derived** rather than deleted: T1's bound pin and three in
  `test_bpu_v3a_skid_ring.py` moved from "refuses side-effect free" to "raises
  side-effect free" — every allocation/registry/census assertion kept — one T3b pin
  now asserts `finalize_stalled == 1` and `predict_refused == 0` where it asserted the
  opposite pulse, and one probe loop in the T7c file became ready-aware because a
  sampling loop is now a caller too.  BPredUnitV2 **406 + 1 xfail**.
* **A known limit, stated not hidden:** `rdy()` takes no arguments, so at
  `numThreads > 1` it is strictly coarser than `ready(tid)` — one thread filling its
  ring would close the port for all.  At one thread they coincide, and that is the
  configuration every local run uses.

**Instrument additions that carry weight**: `predict_refused_cycles` (the pulse
`predict_refused` is a per-cycle flag, so reading it at the end of a run reports only
what the LAST cycle did — which is how "the armed reject never fired" could have been
claimed either way), and the driver-side `refused_cycles` sum, which is what let the
same number be read off a tree that has no census and never had to be edited.

### 2A.7 — Acceptance and instruments
- Instruments (all already declared in the design): `predict_accept_count`,
  `finalize_count`, `retry_count` **by reason** (L2-hit / shape / target),
  `fill_count`, `l1_update_dropped`, `in_flight_max`, `zero_provisional_alloc`,
  `i1_violation` at finalize, and the **no-functional-seqnum** assertion (D1).
- 2A.8 adds: the **members-per-window histogram** (`k` distribution, both configurations —
  D2's bank count is sized to this and to nothing else), `sat_skip_correct` /
  `sat_skip_wrong` (shadow only until 2A.8d), per-bank buffer occupancy and
  `cpred_train_buf_full`, and D5's split of `cpred_train_pair_skew` into a dropped leg and a
  filtered leg.
- Gates: install-visibility (ADR-0049 §9) re-run; composed riscv-tests `-p-`
  suite locally; the `-v-` farm owns the wide regression (standing rule: do not
  run it locally); branch-dense microbench reporting restart rate and effective
  FT/cycle; 5-seed sweep. **Every 2A.8 step additionally holds the dark gate numbers
  exactly** — after the §1(b) retraction there is no behavior change in this package, so a
  dark cycle move in any 2A.8 step is a bug, not a re-baseline.

### 2A.8 — Array port model (ADR-0050) — **AUTHORIZED as a package, nothing landed**

Authority: `docs/superpowers/o3_core/adr/0050-array-port-model-ft-writes-banks-write-buffers.md`
(review round 1 complete 2026-10-02, R1–R4 all ruled). It refines ADR-0049 §9 without
superseding it, and it is a separate package rather than a T7 rung because **it changes what
a port *is***, while T7d sweeps the write *law* over whatever the ports are.

**Nothing in this package moves a dark-configuration cycle count, and that is itself the
correction.** This package opened with a step whose premise was that the model fails to train
per member. It does not — see 2A.8a. So the one-time re-baseline of the gate numbers this
section used to require is cancelled, the inert property holds through 2A.8, and §5's risk 6
is withdrawn.

**2A.8a — measure `k`. (task #44 closes as no-defect; replaces "per-member training")**

The retraction, in one paragraph: §1.3 says *"a branch resolves once, so it trains once"*;
§3.8's Ports note says *"`IssueWidth_Branch = 1`, so one resolve per cycle: a single pending
slot, **no vector**"*; §7.1 says *"one batch read + **one train write** per cycle"*. And the
transport enforces that rather than merely omitting it — `write_back_cl.py:877` reports every
resolved branch "correct included", `iew_cl.py:216` buffers into one slot per thread and
asserts it free, `bpred_unit_v2_cl.py:3147` asserts again at the BPU. A k-member FT is
therefore trained by **k resolve events over ≥k cycles**, which produces exactly the counter
state the alleged defect wanted. **Ruling 2026-10-02: mechanism (a) is kept; throughput comes
from multi-banking, not from batching k writes into one resolve.**

What is actually missing is the measurement every decision in this package was sized without:
**how many conditional members a window really holds.** Task #38 records that `multimember_ft`
has no producer — no locally-runnable ELF forms a k≥2 FT at all — so D2's read-side demand (a
batch read of up to 16 counters) has never been observed outside a unit test, and #40 has no
composed disagreement because two tables cannot disagree about a window holding one branch.
- **Deliverable.** The branch-dense microbench §6.5 already names as a required anchor — two
  2-byte conds inside one aligned 32B window — plus a members-per-window histogram over the
  ten existing ELFs, reported in both configurations. Instrument only.
- **Acceptance.** `multimember_ft > 0` on the microbench (which closes #38's dead-census
  report as a side effect); **dark gate numbers unmoved**, since nothing here changes
  behavior; `retry_total` read on the microbench — the first genuine shot at #40, and the
  precondition for T7b.
- **The result binds D2.** If the histogram comes back k=1 nearly always, then banking to
  `num_banks = slots = 16` is sized to a phantom demand and the bank count must follow the
  measured `k` instead. That is a finding the ADR has to carry, not a tuning disappointment.
- **LANDED 2026-10-02 (histogram half; microbench-ELF half open).** `ft_k0`..`ft_k16` in
  `get_perf`, incremented at the same site as `multimember_ft` so the two identities hold by
  expression; pinned by `test_bpu_v8a_k_hist.py` (7 pins, all pass, including the k=2
  non-vacuity case #38 needed); reported by `transport_census.py`, which gained `--elf` so a
  benchmark can reach it — the `-p-` ISA tests are straight-line and cannot produce the number
  that matters. **Measured:** the ten `rv64ui/uc/ua-p-*` ELFs are `kmax = 1` in both
  configurations; `dhrystone` over 60000 cycles gives `k≥2` = **0.73%** (`kmax` 3); `median`,
  run to completion, gives `k≥2` = **30.2%** with `k=3` alone at 24.3%. A 41× spread between
  two programs of the same suite, which is the finding: **`k` is not a workload constant and
  no bank count may be chosen from one program** — D2's sweep must report per program, never
  pooled, or `median`'s tail hides in `dhrystone`'s bulk. The first cut of this note
  concluded from dhrystone alone that 16 banks sized to a phantom demand; that is retracted in
  ADR-0050 D2, where the table is.
- **D4's saturation bit, in SHADOW ONLY, moves to 2A.8c** — it no longer rides a training
  change that does not exist, and its own rationale is now "make §7.1's port budget honest"
  (the RMW read was never counted), not "free a contended write port".

**2A.8b — D1: BTB banked by set index, per-bank write ports and MRU slots, and a fill that is
never partially placed.** Files: `o3/btb_v2_cl.py` plus the two bank-count parameters on the
BPU. Bank boundary cannot be finer than a set — the target pool (`_cfg_pool = cfg_slots + 1`
= 17), `_state_lru[set]` and the slot claims are all set-local, and a smaller bank would put
two banks inside one pool, re-coupling what banking exists to separate. The finding that makes
this step mandatory rather than optional: `window_req.rdy()` is the availability of ONE
array-wide `_pending_mru` triple, so reads are already serialized across the whole array —
bank the writes and leave that shared and the design buys nothing.

- **Acceptance, corrected the same day it was first written.** The first version of this
  bullet said the step "must be cycle-neutral in both configurations or it is not
  structural." That is false, and it was false because it assumed the BTB already had a write
  port. It does not: `_apply_installs` walks all eight pending slots and places **one merged
  window write per `(set,tag)` leader with no limit**, so eight installs across three windows
  place three writes in one cycle — writes one SRAM cannot do, and the reason §3.9's priority
  chain has had nothing to arbitrate against. Imposing a port is therefore a tightening at
  **every** bank count, including 1, and cycles may move in the dark configuration too.
  **Ruled 2026-10-02: the bound applies always; it does not switch on only when the knob is
  turned up.** Acceptance is commit-stream identity plus the deferral census as the
  non-vacuity witness — `port_defer_cycles == 0` on a composed run means the bound never
  bound there, which is a finding about the traffic, not a passing grade for the port model.
- **Attempted 2026-10-02, reverted, and REBUILT the same day — now LANDED.** The first
  attempt surfaced two constraints by doing rather than reading. **(1)** The bank count cannot
  be a per-bank *buffer* without an argument to `rdy()`: a CL guard takes no arguments, so it
  would answer "room" from a bank that has room while the callee's own bank is full, and
  `_buffer_update` finds no slot and **drops the record silently** — the exact failure §1(a)
  identifies, reintroduced by the fix. **(2)** Getting the fill's never-droppable guarantee out
  of one shared pending array by partitioning it into regions needs a second writer method on
  `_pending_installs`, which **R14a** forbids; `cl_checker --fv-strict` reported 20 violations
  against a file that had **zero** at HEAD. The rebuild took the two-array shape — a separate
  `_pending_fills` with its own port and exactly one writer — and landed with **zero** checker
  violations, checked BEFORE any pin was written, which is the process correction the first
  attempt was paid for.
- **A third constraint, found by the rebuild and binding on 2A.8c: the group helpers cannot be
  parameterized by the array.** `range(depth)` over a passed-in bound is **R_FV02**, which
  cannot be waived, and `len(arr)` is the same error in a different spelling. So the §3.6 walk
  exists twice — once bounded by `s._cfg_update_pending`, once by `s._cfg_fill_pending` — and
  what is shared between them is the LAW, at record granularity: `_cell_off`, `_cell_need`,
  `_cell_agrees`, `_record_agrees`, `_write_cell(inst, …)`. A reviewer should read that as the
  intentional shape it is: two walks over two structures that genuinely differ (installs
  coalesce by coincidence of window, fills arrive already merged), with one definition of what
  a record costs and one definition of when a cell already says it.
- **What actually landed.** `cfg_num_banks` on `BTBv2CL` (power of two, `<= num_sets`, both
  asserted at construction) plumbed through `cfg_btb_l1_num_banks` / `cfg_btb_l2_num_banks` on
  the BPU as R2's independent knobs; the MRU triple as per-bank lists, so a read buffers its
  own bank's promotion instead of queueing behind the array's single slot; `window_req.rdy()`
  as the **any-bank** reduction, named as such in the code because a guard that takes no
  argument cannot state more; one `fill_req` port carrying one whole `BTBWindowResp`;
  `_apply_write_pass()` running the fill walk before the install walk against ONE per-bank port
  vector (§7.1's 1R1W per bank), with two deferral censuses (`_state_port_defer_cycles`,
  `_state_port_defer_cycles`, `_state_fill_port_defer_cycles`) read straight off the arrays by
  `tools/diag/transport_census.py` — deliberately not mirrored onto the BPU, because the bound
  is the array's law and a mirror is a second place for it to be wrong — and printed for both
  `btb` and `btb.l2` alongside each array's `cfg_num_banks`. The tool now takes
  `--btb-banks` / `--btb-l2-banks`, which rebind the two BPU ctor defaults.
- **Measured, on the composed runs, as the non-vacuity witness this step was written to
  produce — and it says the bound never binds.** `install_port_defer_cycles == 0` and
  `fill_port_defer_cycles == 0` on all six armed ELFs (`--l2 2`: fills 12/29/22/10/4/6 with
  `l1_subset_violation == 0`) and on `rv64ua-p-lrsc` dark **at `--btb-banks` 1, 2, 4 and 8**.
  The bound is real and observable — 13 pins in `test_btb_v2_ports.py` force two same-bank
  groups into one cycle and read the census at 1, then watch the deferred group land one cycle
  later — but **no workload here produces two install groups in one bank in one cycle**, which
  is ADR-0050 D1's own argument ("at `numThreads = 1` there is at most one resolve per cycle")
  confirmed against the model rather than asserted. The consequence belongs to #49: banking the
  BTB buys **no** measurable throughput on the local corpus, so the bank sweep's BTB axis should
  be reported as a cost (entropy, area) against a zero benefit, not run as if a winner were
  waiting to be found.
- **Left undone, and it is the remaining half of D1: the install BUFFER is still
  array-shared.** The port and the MRU slot are per-bank; `_pending_installs` is one 8-deep
  array any bank may fill. That is not a shortcut around finding (1) — it is the honest
  resting place of it, because the reservation finding (1) describes needs the guard to name a
  bank, which a CL guard cannot do. Per-bank install buffers therefore need either a spec
  statement that `rdy()` is deliberately coarser than the truth (the shape `predict_ft.rdy()`
  already has, §7.1) plus an assert that the callee's own bank had room, or a different port
  shape. **Open question for the review, not a task to start silently.**
  - **RESOLVED by #52 (2026-10-03), and by the second of the two options, not the first.** No
    spec statement was needed that `rdy()` is coarser than the truth, because the coarseness was
    never a property of `rdy()` — it was a property of there being ONE port. Per-bank ports make
    the guard exact without giving it an argument: the bank is chosen by the caller, which already
    holds the address, and each bank's `rdy()` then describes the only slot it can be asked about.
    The array-wide `window_req`/`update_req`/`fill_req` are gone from `BTBv2CL` rather than made
    honest; the BPU's own forwarding port keeps one surface and takes the AND, exact while
    `maxFTPerCycle=1`, with an assert behind it. See the #52 entry below for what that split then
    exposed (#53), which is a schedule-order finding rather than a port finding.
- **The dark-`lrsc` cycle move this step produced is REAL, and the explanation I wrote here
  the same day was wrong and is retracted.**  Dark gate: six of seven ELFs bit-identical to
  HEAD (add 2453, bge 2726, bne 2482, lw 1731, sw 2392, rvc 1666); `rv64ua-p-lrsc`
  **17416 → 19290**, with accept 2438 → 2478 and BAC's refused cycles 1350 → 3646.
  **The retraction:** I wrote that this was schedule-order sensitivity, on the evidence that
  the new tree's SCHEDHASH reorders 95 of 97 blocks with an unchanged block set. That inference
  is refuted by direct experiment (2026-10-03): each tree is *stable* across every arm —
  HEAD gives 17416 under plain / `DETERMINISTIC_SCHED=1` / `PYTHONHASHSEED` 0,1,7 /
  `SCHED_PERM_SEED` 1-4, and the current tree gives 19290 under all the same arms — and two
  arms of the current tree that differ in **80 of 97 block positions** produce the *same*
  19290. Reordering blocks does not move this number. The 17389 I cited as "a third mode from a
  semantically null reshape" is not evidence either: that scratch swapped a scalar for a
  one-element list, and `if s._pending_mru:` on a non-empty list is permanently truthy, so it
  measured a broken instrument.
  **What is actually established:** the delta lives in `btb_v2_cl.py` (HEAD's BPU + the new BTB
  still gives 19290), and it is NOT the port bound — disabling the bound leaves 19290, deleting
  the new ctor parameter leaves 19290, and the deferral census reads 0 at 1/2/4/8 banks. The
  per-bank MRU slot accounts for 18 cycles (reverting it to HEAD's scalar gives 19272 with the
  refuses unchanged). **The remaining ~1856 cycles are unattributed.** The census signature says
  what kind of change it is: `+42` FTs predicted, `+40` rows allocated AND `+40` rows released
  by squash, with `ALL squashes`, `mispredict squashes`, LR/SC/store counts and every other
  architectural number identical — the same control flow, walked further between events.
  Finding that is a trace-diff at the first divergent cycle.

  **RESOLVED 2026-10-03 by merging `origin/pycpu`, whose `0b0f53d03a cpu: fix ff-order-dependent
  lrsc cycles — PHYS_REG_INVARIANT moved to comb` retires the delta.** On the merged tree, under
  `PYMTL3_DETERMINISTIC_SCHED=1`: dark gate 2453 / 2726 / 2482 / 1731 / 2392 / 1666 / **17416** —
  HEAD's number, i.e. 2A.8b and 2A.8c are cycle-neutral, as their acceptance required — and armed
  2457 / 17420 with the 2A.8c shadow unchanged (1007 L1 against 1008 L2 correct, 0 wrong), defer
  censuses 0 and `l1_subset_violation` 0; suites and `cl_checker` green. **The ~1856 cycles were a
  backend ordering defect that this package's frontend edit exposed, not caused** — which is
  exactly why a change touching no law could move the number, and why the three single-element
  bisect arms each landing on 19272 was measurement noise rather than a puzzle about the code.
  **The residual, which is now the whole of #42 — and it is neither of the two things I first said.**
  Not run-to-run nondeterminism (eight `plain` runs give 17410, five `det=1` runs give 17416, so
  repeating one tree cannot expose the effect), and not nothing either: the branch merged here
  documents it in `status.md` line 336 — *det=1's tie-break leaks `id()` through `co_filename` /
  `co_firstlineno` keys, so **any code perturbation** flips order-sensitive cycle counts, lrsc
  **17416 ↔ 18353**, and cycle-parity gates need layout-matched controls or the tie-break fixed as
  its own work item*. The 18353 is therefore a known mode of this ELF reached by *editing code*,
  which is why my lone observation of it was real and why my "unreproduced" retraction was wrong in
  the other direction. Rules for this package set: a cycle number names its mode **and its tree
  layout**; "cycle-neutral" means equal to the predecessor tree at the same mode (that is the
  comparison that returned HEAD's 17416 post-merge); and `#42`'s concrete fix is to drop source
  location from the deterministic sort key. Consequence for #52: a per-bank component split is
  precisely such a perturbation, so it must be gated on commit-stream identity and block-order
  proofs rather than cycle parity.

  **Correction, same day, after measuring it: the sort key is not the mechanism.**
  `tools/diag/key_probe.py` finds `(host_repr, func_name)` collision-free on this core (97 blocks,
  0 ties), so `co_firstlineno` is never consulted and removing it is a no-op — applied, measured
  (lrsc 17416/17420, add 2453, all unchanged), reverted, no fork change left standing. The real
  source is one line away: the deterministic key covers only the intra-cycle `@update_once` order,
  while `SimpleSchedulePass.schedule_ff` is `list(top.get_all_update_ff().copy())`, unkeyed set
  iteration, so `@update_ff` ordering stays `id()`-dependent under every env var. That is what
  `origin/pycpu`'s `0b0f53d03a` fixed at the model level, and what the standing position on ff
  order says must not be pinned away. #42's remaining question is whether ANY ff-order sensitivity
  is left — not why the key carries line numbers.
  **Where it bites, measured (2026-10-03):** the sensitivity is **dark-only on this ELF**. Four
  armed runs (`--l2 2`) give **17420 in both modes** — 2 plain, 2 `det=1` — while dark gives 17410
  plain against 17416 `det=1` (8 and 5 runs respectively, no spread within a mode). So the tied
  blocks whose relative order matters belong to the single-stage path, which also localises the
  tie-break fix: the armed configuration's cycle parity is already safe, and the dark one is what a
  code perturbation moves.

**#52 — the ports become components (2026-10-03), the remaining half of 2A.8b.** Files:
`btb_bank_v2_cl.py` (new), `btb_v2_cl.py` (rewritten as a container), `bpred_unit_v2_cl.py`,
`tools/diag/transport_census.py`, `test_btb_v2_cl.py`, `test_btb_v2_ports.py`,
`test_harness_v2.py`, `conftest.py`, and five BPU test files.

- **What landed.** `BTBBankV2CL` is the old array restricted to one bank's sets: it takes the
  array's geometry plus a `cfg_bank_id`, translates global→local set index at its boundary, and
  **asserts on a request naming a set that falls to a sibling**. Its MRU slot is a plain scalar
  again. `BTBv2CL` keeps no `window_req`/`update_req`/`fill_req` at all — only the flush broadcast
  (the one request with no address to route on), the routed accessors (`bank_of`, global
  `_win_index`, `committed_window`, `agrees_committed`) and the census sums. The BPU's four BTB
  legs became per-bank caller arrays, routed by one `s._bank_of(array, pc)` accessor, and L1 and
  L2 route independently because their bank counts are independent (R2).
- **Why the guard was the whole problem.** 2A.8b banked the state and left the ports shared, and
  a shared port's `rdy()` — which takes no argument — can answer only "SOME bank has room" (the
  §1(a) silent drop: a read accepted on a sibling's availability loses its own bank's promotion)
  or "EVERY bank has room" (safe, and no parallelism). Per-bank ports dissolve it because the
  *requester* is the only party holding the address. The BPU's own forwarding `btb_window_req`
  keeps one port and uses the AND, exact while one read issues per cycle (`maxFTPerCycle=1`,
  §1.8), with an assert in the callee that the routed port was free — so a caller that skipped
  the guard fails by name instead of dropping a promotion.
- **Gated as this package requires: commit-stream identity, not cycle parity.** With
  `PYMTL3_DETERMINISTIC_SCHED=1`, `tools/diag/commit_log.py` logs are **byte-identical** across
  `btb_num_banks` ∈ {1,2,4} and between this tree and HEAD (9ea90f547d) on six ELFs — add 2454,
  bge 2727, bne 2483, lw 1732, sw 2393, uzba-p-add_uw 2456. Earlier numbers thrown around in this
  session for the same ELF (1867/2453/1838) were the unpinned ordering lottery and are retracted;
  the rule "a number enters the record only with the command that produced it" is why they are
  named here rather than deleted.
- **New pins (16 in `test_btb_v2_ports.py`, +2).** A busy bank refuses *its own* read port while
  an idle sibling accepts (the exactness 2A.8b could not state); the array exposes **no** addressed
  port and must keep `flush_req`; a misrouted request is a named failure on both legs — the read
  synchronously, the install one tick later from the bank's own write pass, because the install
  port buffers a record it has not yet consulted the index for; and the partition is a partition
  (each set owned by exactly one bank, `local = global >> log2(banks)`).
- **The false alarm this step produced (#53, closed no-defect) and the effect it left
  behind (#49's amended premise).** The first gate read `rv64ui-p-add` retiring 242 instructions at
  banks=4 against 322 at banks 1-2 — one instruction missing after each of 80 redirect boundaries, test
  passing anyway. It was the instrument, not the model: `tools/diag/commit_log.py` sampled the ROB
  **head** once per cycle while `commit_cl` retires up to `commitWidth = 8` per cycle (`params.py:214`,
  `rob_retire_count = s._cfg_commit_width`), so anything that changes how many instructions share a
  commit cycle changes the line count and nothing else. The register values refuted the alarm on the
  spot: at 4 banks `add a4,a1,a2` still yields 2 / 0xa / -32768, which requires the supposedly-skipped
  `li a2,1` to have run. Fixed by emitting every entry with seqnum in `(prev_cmt_sn, cmt_sn]` — the rule
  `tools/run_o3_trace.py:306` already documented — which also cures the `IndexError` on a non-integer
  destination that had made `rv64uziccid-p-ziccid` unloggable. After the fix, banks 1 and 4 are
  **byte-identical unpinned** on all seven locally runnable ELFs: stronger than the pinned result first
  reported here, and the cross-tree check re-run on the fixed instrument is byte-identical against HEAD
  on all seven ELFs with no pin at all.<br/>**What IS real:** banking is not inert. `rv64ui-p-add` reads 883 FTs predicted /
  1867 cycles at 1 bank against 874 / 1838 at 4 (2 reps per cell, stable within a bank count, so
  bank-attributable rather than an ordering draw), and every locally runnable ELF is faster at 4 banks in
  the commit_log harness (add 2454→1871, bge 2727→2371, bne 2483→2136, lw 1732→1500, sw 2393→2111,
  uzba-p-add_uw 2456→1877, uziccid 7353→7280). The install and fill deferral censuses are **0 in both
  columns**, which falsifies this plan's earlier reading — "the deferral census is zero at every bank
  count, so per-bank buffers have no demonstrated demand". There IS a demonstrated benefit, and the
  census says where it is NOT: the printout is identical at 1 and 4 banks except two numbers, and the
  `k` histogram puts all nine missing FTs in the EMPTY bucket
  (`{0: 861, 1: 22}` → `{0: 852, 1: 22}`) — every branch-bearing window is predicted identically. So it
  is neither a port waiting nor a prediction arriving sooner; it is fetch work behind a redirect that
  lands inside a window. #49 must add a quantity for that before the bank axis can be costed, and its
  cycle numbers are comparable only inside one harness (add at 1 bank reads 1867 in transport_census,
  2454 in commit_log).
- **Also deferred (#54).** `flush_req` is wired on the BPU and called by nothing. The container's
  broadcast is correct but is the one remaining callee-calls-callee edge in this subtree; either
  give it a real driver, per-bank it, or delete it as the dead surface R29 describes.

**2A.8c — D4's saturation bit in SHADOW, then D2 + D3 + D5.** Files: `gshare_v2_cl.py`,
`bimodal_v2_cl.py`, `interfaces/bpu_cpred_ifc_v2.py`, BPU §2.1's row, both BTB arrays.
- **Shadow first, and it suppresses nothing.** Sample `sat_i` from the batch read that already
  happens (`== 3` / `== 0` of a cell the predict path is reading anyway for its MSB), widen
  `CPredBatchLookupResp` to carry the second mask, re-key it onto `rec.offset` exactly as
  `_slot_dir_of` does, store `sat_l1_bitmap` / `sat_l2_bitmap` beside `ft_bitmap`, and census
  `sat_skip_correct` vs `sat_skip_wrong`. Suppressing before those numbers exist repeats
  2A.0's S6 mistake, where the decision sat on the wrong side of the port.
- **PART 1 LANDED 2026-10-02 — and the numbers are worth reading before Part 2 is scoped.**
  `CPredBatchLookupResp.sat_mask`, `CPredTrainReqV2.filter_skip`, the row's
  `sat_l1_bitmap` / `sat_l2_bitmap`, both engines sampling through one shared predicate
  (`sat_in_dir`, in the contract module — two engines must not be able to disagree about what
  "saturated" means), and two censuses that live on the counter TABLES because only a table
  can see the cell the bit was sampled against. Measured: `add` 13 skippable of 32 trains,
  `bge` 7 of 47, `lrsc` **1007 of 1029 (97.9%)**, and armed `lrsc` gives **1007 for L1 against
  1008 for L2** — R2's independence claim appearing as traffic rather than as a rule.
  `sat_skip_wrong == 0` everywhere, which is a fact about this corpus and NOT safety evidence,
  so the aliasing arm is manufactured in `test_bpu_v8c_sat_shadow.py` (16 pins) instead of
  awaited. Cycle-neutral in both configurations, measured (dark 2453/2726/2482/1731/2392/1666/
  19290, armed 2457/2730/2486/2396/1670/17420 — bit-identical to the 2A.8b tree), which is the
  acceptance a shadow has to meet: nothing is suppressed, so nothing may move.
  **One design simplification fell out of implementing it:** the filter needs no
  predicted-direction field anywhere. `filter_skip = NOT mispredict AND sat_bit` — on a correct
  prediction the predicted direction IS the resolved one, so D4's `pred_dir_i == actual_dir_i`
  conjunct is supplied by the resolve's own mispredict flag, and a target-only mispredict
  trains anyway, which is the conservative side for a bit that can only ever OMIT a write. The
  row therefore carries the two masks R2 ruled, not four.
  **Amends the frozen §1.6.2 contract** (both field-set pins updated with the ADR citation) and
  §2.1's row table, which is what those pins exist to make loud.
- **Then banking.** Bank field is the PC's 2-byte slot field with the fold and history
  strictly above it, so an FT's members land in distinct banks by construction — which serves
  the **batch read**, since training is one write per cycle by §3.8. `b ≤ 4` is structural and
  `num_banks = 16` is the only fully conflict-free point, so the sweep is between *one FT
  readable in parallel* and maximum index entropy, with the middle not conflict-free — and
  sized against 2A.8a's measured `k`, not against `FT_SIZE / minInstSize`. Cost is index
  entropy: `log2(num_counters) − b` bits reach the history.
- **Buffers merge by composing** (N updates to one cell applied in order), never by
  overwriting, and R1 is implemented as what it is: any record in a bank's buffer, at any age,
  is visible to that bank's read. D5's rename lands here: queue refusal and port loss get
  different names in §7.1, and `cpred_train_pair_skew` splits into dropped leg vs filtered leg
  or it stops meaning what it was built to mean.

**2A.8d — D6 suppression + the spec amendments. LANDED 2026-10-03.** Only after 2A.8c's
shadow numbers exist: the no-op train is dropped **before the bank is claimed**, which is
the whole reason it needs the predict-time bit rather than the RMW read — and what it frees
is the **read** port, because §7.1 counts "one batch read + one train write" and never
charges the RMW's read. Then §7.1's port rows, §3.9's priority wording, and the lookup-path
law R1 created — a predict read may observe an in-flight write — which no block spec has
ever stated and which must be written down rather than left to fall out of the bypass.

**Landed shape, and the one thing that changed on the way.** `_train_both_tables` takes the
row's bit and either issues both legs or counts one filtered event; `CPredTrainReqV2` lost
`filter_skip` (a field the table had to read is proof the table was addressed); the tables
lost their grading censuses with it. The amendment is **ADR-0050 R5**: the row carries ONE
saturation bit for the provider pair instead of R2's two, and both terms are sampled
against the row's own direction. Enabling D6 on the per-table reading would have shipped a
latch — L1 saturated-taken (3) with L2 saturated-not-taken (0) on a correctly-predicted
taken branch ANDs to 1 under R2's wording, the write that could move L2's cell is
withheld, and the bit its own value set keeps it withheld; the model would count the
disagreement in the same cycle it refuses the repair. Cost: one event per warm-up where a
single table was already at its target (shadow's 1007 L1 / 1008 L2 legs → 1007 filtered
events). Measured on the landed tree:

```
$ tools/diag/transport_census.py rv64ua-p-lrsc
  cpred.train_filtered = 1007  (events; writes: l1=23 l2=0)
$ tools/diag/transport_census.py rv64ua-p-lrsc --l2 1
  cpred.train_filtered = 1007  (events; writes: l1=23 l2=23)
$ tools/diag/transport_census.py rv64ui-p-add  --l2 1
  cpred.train_filtered = 13    (events; writes: l1=20 l2=20)
```

Gate: `rv64ui-p-{add,bge,bne,lw,sw}`, `rv64uzba-p-add_uw`, `rv64uziccid-p-ziccid` under
`tools/diag/commit_log.py --max-cycles 20000` — commit streams byte-identical to pristine
HEAD (0 diff lines on all seven) at identical cycles (2454/2727/2483/1732/2393/2456/7353),
which is the acceptance claim for a filter whose every omission is a no-op. Block suites:
BPredUnitV2 456 passed + 1 xfailed, BACV2 109, FTQ 168, Commit 70, FrontEnd 19.
`member_disagreements == 0` on every ELF measured, so R5's latch case exists in the corpus
only as the constructed pin in `test_bpu_v8d_train_filter.py` — mutation-checked by
re-aiming the L2 term at L2's own direction, which fails it.

**Still open from this package, and where it went.** R1's lookup-path law (a predict read
observing an in-flight write) is a spec rule the model does NOT implement — no bypass
buffer exists yet — so it is recorded against 2A.8c's remaining D3 work rather than
asserted in passing. Two findings the run surfaced are filed here because they are traps
for the next person: `_vet_l2_members` iterates the members the **L2 BTB array** returns,
so a test that installs and predicts in the same cycle gets `sat_l2`'s term through the
`l2w.count == 0` early-out and cannot tell a cold array from a cold counter (two ticks of
`settle` is the idiom); and `docs/superpowers/plans/…`-level note — the FrontEnd compose
fixture still called `btb.update_req` directly and was missed by #52's test migration.

**2A.8e — D2 part 1: the counter table's ports become per-bank FACTS. LANDED 2026-10-03.**
ADR-0050 §3 step 4 opens here. `GshareV2CL` and `BimodalV2CL` each carry the census on the array
(`port_reads` / `port_read_accesses` / `port_read_collisions`, plus the write and read-write
arms, plus a per-bank vector), cPred-L1 gets `params.CPredNumBanks` threaded through BAC the way
L2's already is, and `transport_census.py` gains `--cpred-banks` / `--cpred-l2-banks`. Closes
#45 (counter collision = per-port, with the forced non-vacuity pins: a 2-bank same-bank write
pair, an 8-bank slot-wrap read pair, a 16-bank conflict-free window). 16 new pins in
`test_cpred_v2_bank_ports.py`.

Three results, in ADR-0050's D2 section, and one of them was not predicted by the ruling:
`median`'s vetting path wants 2.7 cells per read-cycle and reports **16159 collisions at one
bank, 0 at eight** (so the demand is real and the ISA tests cannot see it, `kmax = 1`); the
collision column moves the *writes* too (1166 → 1080 → 1153 → 1184), which is the index-entropy
cost arriving in the same run; and **the low bank bit is dead on 4-byte-aligned code** — a 4B

**Amended the same day by ADR-0050 R6 — the bank field is now `slot ^ group`.** The dead-bit
finding was right; the fix drawn from it (take the field from the 4-byte group index alone) was
ruled, implemented, and reversed on measurement. The group field raised `median`'s vetting
collisions at the shipped 2-bank default from 8937 to **12977**, because compressed code makes
co-located 2-byte pairs commoner than the reasoning assumed. The XOR of the two indices is Grey
code and needs no bet on code density: 8942 @2 (ties the original slot field), **3180 @4**
(best of the three), no dead bank on either program. Pins restated for it in
`test_cpred_v2_bank_ports.py` and `test_bpu_v6_cpred_l2.py` — the pair and the four-byte-spread
claims are now pinned together, because that is the pair the single-bit candidates each failed.
Spec §1.6.2 gained the banked index form (it had never stated one) and §7.1's port row its new
expression. Gate unchanged by the reversal: dark streams byte-identical on all seven ELFs,
474 + 1 xfail / 109 / 168 / 19 / 70, both engines and the contract checker-clean.

The process lesson, since this package has now measured a ruling into a reversal twice in two
days (§1(b) before it): a candidate field whose two options differ only in which code density
they favor cannot be settled by arguing which case is rarer. Two more items for the same
reason are folded into #49's sweep, which now has to report `bank_reads` per program — the
vector, not the knob.
branch's last-2-byte key is always odd-slotted, so `add` puts every read in bank 1 at 2 banks
and 4 of 8 banks at 8 — `b` nominal banks are `b/2` effective for RVC-free code, which #49 has
to read off `bank_reads` rather than infer from the knob.

Gate: seven ELFs byte-identical at unchanged cycles; BPredUnitV2 472, BACV2 109, FTQ 168,
FrontEnd 19; `cl_checker` clean on both engines, params, and BAC at its own baseline. Found on
the way: `BimodalV2CL._batch_lookup` was re-reading every cell for its second mask — the second
access D4's own comment forbids — now collapsed to one pass.

**Not in this part, and where it goes.** Storage stays one flat array and the guard stays
array-wide: a collision is counted, never stalled, because a per-bank refusal is #52's
`rdy()`-takes-no-argument problem and needs a bank to be a component — and refusing a read is
only safe once the bypass can feed the next lookup (D3 + R1). The L1 count stays unruled;
default 1 is the sweep's start, not its answer.

**2A.8f — #49's bank-count sweep: the curve, its plateau, and its price. RUN 2026-10-04.**
The two 1-D sweeps `transport_census.py --l2 1 [--cpred-banks N | --cpred-l2-banks N]` sized to
finish in one sitting: 34 cells, cPred-L1 at 1/2/4/16 dark and cPred-L2 at 1/2/4/8/16 armed on
`median` to halt, `rv64ui-p-add` as the zero-signal control at every count, `dhrystone` on an
equal 25k window, plus 3-draw repeats on two cells to establish the drift floor (reads vary by
≤0.1%, so the cycle moves worth reporting are ≥1%). The tables and their interpretation are in
ADR-0050's D2 section; four things came out that the plan did not predict:

- The demand is real and concentrated where ADR-0049 put it: L2 armed goes
  **16159 → 8942 → 3180 → 0** collisions from 1 → 2 → 4 → 16 banks, and the same shape on L1
  dark (15524 → 8823 → 3272 → 0). `add` reports **zero at every count on both levels**, which is
  what `kmax = 1` predicts — the ISA corpus cannot price this knob and would have concluded
  "banking is free" from it. That was §3 step 1's failure mode, now measured rather than argued.
- **The curve plateaus before it is flat, at exactly the arithmetic's number.** L2 reads
  3180 @4 → 3185 @8: `slot ^ group` is a bijection over `2^b` consecutive slots, so a 16-slot
  window has 8 duplicate-bank pairs at 8 banks. Conflict-freeness for a whole window needs
  `num_banks = slots = 16`, and anything between 4 and 16 pays the entropy without buying the
  guarantee. Predicted from the expression before the two runs existed.
- **The cycle column is a price, not a throughput.** L1@16 is +4.1% cycles against the shipping @1
  row (+5.4% against the fastest row) at ZERO collisions; L1@4 is the fastest cell in the table at
  13% collisions and −1.2% versus shipping. Nothing stalls yet, so every cycle
  difference is the index change re-aliasing branches — which means a configuration can be *paid*
  to bank. That is the case §3 step 4 warned about, and it is why no shipped default changed here.
- Balance is layout, not structure: L1@4 on `median` reads `[5550, 10591, 8727, 23]` (one bank
  nearly idle) while `add`@4 reads `[4, 2, 7, 9]` — all four live, where the same cell under the
  pre-R6 slot field read `[0, 25]`.

**Ruling taken on this evidence — ADR-0050 R8 (2026-10-04).** `CPredNumBanks` stays 1 and
`CPredL2NumBanks` stays 2: the benefit column becomes cycle counts only when a collision can cost a
cycle, which is D3, and choosing a count now spends measured accuracy to buy unmeasurable service.
The sweep's output is an input to #48's D2 part 2 — design the per-bank guard so the collision
column becomes cycles, then re-run this table; if banking does not then *save* cycles, R8 was right
for the wrong reason. L2@16 is recorded as the first candidate. T7d's *other* half, the write-**law**
sweep over the new ports (§3.9's priority ordering), was never in this package's scope and stays
open.

**2A.8g — ADR-0050 R9: a counter write is a read-modify-write, so the bank's READ port serves
maintenance too. LANDED 2026-10-04 (uncommitted).** Found by the question "does cPred's bank
selection agree between read and write?", which is what a bypass has to assume. Bank: yes, by
construction (`bank_field` is a function of the key alone — no image can move a member between
banks). Cell: only when the train's captured ckpt image equals the live register the predict read —
which is ADR-0048's design, with `_do_train`'s dead-`ckpt_idx` fallback the one exception. So
**D3's bypass must forward on an exact `(bank, idx)` match**, recorded before the code exists.
`_do_train` reads the cell, so the census was under-counting a bank's read demand by its entire
write side and §7.1's "read-first" looked vacuous; corrected in both engines (`_pending_rmw_reads`,
own writer per R14a; `port_reads = predict + rmw`; `port_rw_conflicts` keyed on PREDICT reads only,
because a train is not a second requester contending with itself). §7.1's array-ports row now states
the law. Restated on `median` dark: 15616 / 8881 / 3334 / **57** at 1/2/4/16 banks — the rise at each
row is exactly the old `rw` count, and at 16 banks the residue is ALL maintenance, so the predictor
is conflict-free there and D6's filter now carries a port number (2006 RMW reads withheld vs 1106
performed). R8 is unchanged and slightly strengthened. 3 new pins; gate 7 ELFs byte-identical at
unchanged cycles; `cl_checker` identical to baseline.

**2A.8h — #57 OPEN: the model's cycle count depends on intra-cycle block order, dark included.**
Restating `median --l2 1` for R9 gave 43550 against the recorded 47633. The A/B: this tree unpinned
43550 (3/3 identical), the HEAD-baseline copy unpinned 44326 (2/2), and **both trees at `--seed 1`
and at `--seed 2` give 47633** — with the seven dark commit streams byte-identical between the trees.
**And the dark path moves too**: the same geometry at `--seed 1` runs 47535 against 44519 unpinned
(+6.8%) with its PREDICT traffic moving with it (24521 → 25618), so this is a different execution
rather than a slower one. The tool's `random.seed(42)` with `_perm_seed` unset makes each tree repeat
its own answer convincingly enough that two sessions of sweeps read a per-tree artifact as
reproducibility.
**That stronger claim is now retracted by a stream diff, and it changes what #57 is.** The same ELF
through `commit_log.py` at `--seed 1`, 2, 3 and unpinned commits an **identical 18,290-line
instruction stream** — same PCs, same architectural values — with cycles differing by **one tick**
(47536 vs 47535) and speculative counters by ~0.01% (FTs predicted 28700 vs 28703). The only content
differences are the `(a3=P86)` rename annotations, which follow Python object order. So order moves
**timing and burned speculation, not the program**: a performance-model precision problem, not a
correctness hunt, and not a blocker for 2A.8i's geometry (whose correctness surface — the committed
stream — is order-insensitive).
**Two instrument rules came out of the same test and apply retroactively.** (1) A cycle figure names
its **tool** as well as its seed: `commit_log` and `transport_census` disagree on the same ELF and
tree (`add` 2454 vs 1870), so no number crosses between them. (2) Percentages from one
harness/order carry that label — R9's dark series is printed at two orders side by side (4 banks best,
16 worst **in both**, price +4.1% → +1.4%), and the L2 sweep's cycle column, including
"+0.08% ⇒ L2@16 is free", is void as a comparison. What remains of #57 is one constraint fix for a
clean performance instrument, with the candidate races still `up_process`'s train drain vs the BPU's
finalize, the L2 vetting read vs the same-cycle fill, and `_next_counters` read by the predict in the
pass the train writes it.

**2A.8i — ADR-0050 R10: the fold field, L1 16 banks × 2R1W, L2 32 banks × 1RW, and a cPred read of
the WHOLE window. BUILT 2026-10-04, uncommitted; the cycle gate is re-baselined, not passed.**

Premise change, from the user: the BTB and cPred are read **in parallel**, so which slots hold
branches is unknown when the counter read issues. The model had been reading only the BTB's members
(`bac_v2_cl.py:1114-1150` filters `r.valid` before `predict_ft`), which is why every D2/R8/R9 port
figure is a member-counted one. What landed:

- `bank_field(..., field="fold")` — group in the low `b-1` bits, **slot parity in the top bit**. In a
  low bit that parity is wasted on 4-byte code (R6's objection to the plain slot field, which is
  still correct); in the top bit it separates a group's two slots AND keeps every bank reachable.
- `params.CPredNumBanks 1→16`, `CPredL2NumBanks 2→32`, plus `CPredPortClass="2R1W"` and
  `CPredL2PortClass="1RW"` threaded BAC → BPU → both engines.
- `window_at(keys, count, ghr)` on BOTH engines (§1.8 makes either a legal cPred-L2), returning
  per-slot VALUES — masks cannot carry R5's disagreement case, which needs L2's cell tested against
  the direction L1's row took.
- L2's vetting stage went from k `counter_at` calls to ONE window read plus k selections, retiring
  the "a second loop reads every counter twice" worry §1.8 recorded. L1's batch read charges the
  window through the request's new `window_keys`/`window_count` fields, which answer nothing.
- The census became port-class aware: `2R1W` reconciles `reads == served + over`, `1RW` reconciles
  `ops == served + over` because on one port a write is port traffic too. Putting a train's write
  into the demand is what yields `train_defers`, and the tool's own identity assert caught my stale
  form on the first armed run.

Measured (`median --l2 1 --seed 1`, to halt): L1 180,656 reads with **0 collisions / 0 defers**;
L2 245,760 reads + 1,104 writes with 1,174 collisions and **train_defers = 1,174, equal**, because
read-first means a prediction never loses the port to its own maintenance. And cycles at 16 banks
are IDENTICAL under Grey and fold (48,220), which separates the two claims the word "banking" had
been covering: the FIELD moves port pressure only; the COUNT moves the within-bank modulus and so
moves predictions.

Pins: 3 new (window charged whole; fold conflict-free at the ruled counts; Grey is NOT — the
counterexample, so the reason cannot be lost), plus the per-class identity pin, and the R6-era pins
that asserted a one-read-port law restated to cover both classes. BPredUnitV2 **481 + 1 xfail**,
BACV2 109, FTQ 168, Commit 70, FrontEnd 19. `cl_checker --fv-strict` on the six touched files:
**76 findings against 74 at the HEAD baseline** — the 2 extras are R30 WARNINGS that the L1 array's
new `window_at` is not re-exported at the BPU. That is true, and the rule resolves an instantiation
line by scanning `construct`'s top-level statements, so a construction inside an `if/else` cannot be
waived where it lives; recorded rather than suppressed.

**Gate: RUN, 7/7 PASS, one figure re-baselined.** Both trees through `run_o3_trace.py --seed 1`, seven
ELFs, streams normalized by dropping `seq=` and the `(a3=P86)` rename annotations. **Six are
byte-identical in committed stream and identical in cycles** (add 2456, bge 2729, bne 2485, lw 1734,
sw 2395, add_uw 2458): R10 changed nothing for them, because at those key counts the table never
aliases within a bank, so the field and the count permute labels without moving a value — the same
mechanism that made Grey and fold agree to the cycle at 16 banks. **The seventh,
`rv64uziccid-p-ziccid`, diffs as `1791a1792,1816`: insertions only, zero deletions, every inserted line
in the tohost/exit region** — the test body commits identically, only the tail differs, and its cycle
figure is re-baselined **7355 → 7469**. That is the package's entire cost on the ISA corpus.

Two tooling facts the gate exposed reach back over every cycle figure in this plan. (1) **The
gold-trace diff diverges at instruction #38 for all seven ELFs on BOTH trees** — one extra retired
instruction at `0x800000e0` in the init trampoline, at a `seq` gap of 208 → 313 (a replayed
instruction the model commits and Spike does not log). Shared startup code, pre-existing, not R10's,
and it means `diff_spike.py` cannot serve as this project's pass/fail gate as things stand. (2)
**Three harnesses, three cycle bases for one ELF on one tree**: `rv64ui-p-add` reads 2454
(`commit_log.py`), 2456 (`run_o3_trace.py`), 1870 (`transport_census.py`). The last is a different
stopping point, not rounding, so ADR-0050's percentages are comparable only within their own tool.

**Still open, which is why this is "built" and not "landed".** (1) D3 proper: defers are counted,
nothing buffers them, so R1's bypass and the `(bank, idx)` forward remain unimplemented; until then
`train_defers` is demand, not latency. (2) D5's vocabulary drop and §7.1's port row rewritten into the
two classes. (3) The #38 init-trampoline divergence against Spike, now its own task.

**What 2A.8 does NOT absorb.** T7b's `front` registers and retry, and T7c's already-landed
`ready` work, stay in 2A.6: 2A.8 touches the arrays and their ports, T7b touches `_do_finalize`
control flow, and folding them would make a retry bug indistinguishable from a port bug. The
serialization that does exist runs the other way — see T7d's amendment below.

## 4. What each package does to the specs

2A.0 rewrites §3.5 condition 5b's evaluation site (§2 above). 2A.2/2A.4 extend
BPU §3.9 with the record fields and the retry comparison actually implemented.
2A.3 re-derives BAC §3.1's phase table and §4.2's enqueue-to-consumption table
(the 2 becomes a floor). 2A.5 makes ADR-0049 §8's bound observable. 2A.6 retires
BAC §4.5 for this configuration and lands §6.1/§7.1. 2A.8 touches four spec
surfaces: BPU **§2.1** (the BB row gains `sat_bitmap` beside `ft_bitmap`, and invariant I-A is what
bounds it to 16 bits; R5's ruling is why it is ONE bit for the provider pair and not the
two 2A.8c shipped in shadow), **§6.5's anchor row**
(amended 2026-10-02: `H₀ << k_i | 0^k_i` there is a *history* expression, not an index —
§1.6.2's normative rule differentiates members by their own PC, and one resolve is one
write), **§7.1** (the port count is now per bank, the bank count is the throughput term,
the queue/port name split, and — new territory — the lookup-path rule that a
predict read may observe an in-flight write), and BTB **§3.6**, where the
`(set, tag)` coalescing survives as the *fill's* grouping rule and stops being
described as the general install merge. §1.8's arrays row gains the bank counts.
Implementation status stays in this file; the specs state only the functional rule.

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
6. **Withdrawn 2026-10-02** (it was the two-criteria risk, and one of the two criteria was
    the training fix that turned out not to exist). What replaces it is simpler and stricter:
    **every 2A.8 step must be byte-identical in the dark configuration**, so there is no step
    where a moved cycle count is legitimate, and no re-baseline to argue about.
7. **D2's cost is accuracy, and the model cannot predict it a priori.** Cutting index bits
   makes two branches share a counter, and a shared counter means one branch's resolves move
   another's direction. The sweep is the only instrument, and a bank count that raises MPKI is
   a finding to record, not a tuning failure to retry until it looks good.
8. **R1's bypass fails silently.** Once a prediction may depend on an in-flight write, a bug
   in the bypass shows up as a *different prediction*, not a corrupted structure — and a
   different prediction is legal. A retire log will not catch it. The only surfaces that can
   are the array-level censuses (buffer occupancy, visibility-gate violations) and the
   install-visibility re-run named in 2A.7, so 2A.8c does not land without them.
9. **Sizing banks to an unmeasured `k` is this package's failure mode, and 2A.8a exists to
   catch it before 2A.8c spends the entropy.** The bank rule's whole point is that one FT's
   members land in distinct banks, so the bank count should follow the number of members a
   window really holds — which has never been observed outside a unit test (#38:
   `multimember_ft` has no producer). Building to `num_banks = 16` on the assumption that
   windows are full, when the measured histogram says otherwise, pays index entropy for
   parallelism no workload requests. ADR-0050 §3 step 1 is the instrument; the finding is
   allowed to say D2 is smaller than designed.

## 6. Task #42 — the armed-`lrsc` two-mode defect (analysis in progress, 2026-10-02)

**What it is.** Armed `rv64ua-p-lrsc` has two executions of one configuration:
**17420** (`holds 1609 / stall 11607 / accept 5729 / finalize 5570`) and **19294**
(`holds 3868 / stall 13439`). Both are stable within themselves — 11 processes on one
driver, 8 on another — so this is not flakiness but two deterministic outcomes, and the
pair was already recorded in the T7c note as "the two modes' values". The dark
configuration is unaffected (`add` 2453 / `bne` 2482, 0-line retire diffs).

**Ruled out, each by a measurement rather than an argument.**

| candidate | how it was killed |
|---|---|
| the address-bearing `_stable_host_repr` in pymtl3's "stable" sort key | post-`apply` a component's repr carries no address; the intra-cycle fingerprint is identical across processes and between the address-key and path-key variants. The helper's docstring overpromises, but it is not this bug. |
| the between-tick reads `transport_census.py` performs | `_predict_rdy` is provably pure (reads `_pending_predict[tid]` and ring occupancy, writes nothing), and adding those exact reads to the bare harness moved nothing: 3/3 still 17420, with `ready_low=1866` proving the reads actually executed. |
| load / concurrency | 6 concurrent runs stayed 6/6 on mode A. |
| global `random.seed(42)` alone | seeding it and otherwise changing nothing still gave mode A (2/2), while the census with the same seed gives mode B. |

**The ff/flip theory — proposed, tested, and FALSIFIED.** Your ruling that the random
`ff`/`posedge_flip` order correctly models concurrent flip-flop commits is the right
frame, and it makes the question sharp: if the outcome followed that order, the model
would be reading a value another component's `@update_ff` publishes in the same edge,
and the fix would be a missing guarantee in the model. I built the draw for it
(`PYO3_SEED_GLOBAL` varies `schedule_ff` while `update_schedule` stays fixed) and ran
five: four distinct ff orders — `31e535958b68`, `f06d4f318c41`, `e9a48977e6e0`,
`30291b8ba094` — and **all five land on 17420**. `schedule_posedge_flip` is a single
compiled element and cannot vary at all. So **ff order is not the lever**, the
same-cycle-read-across-the-edge line is closed, and the search is back to an
unexplained difference between two drivers.

**Method asymmetry found while correcting this.** I added the census's between-tick
reads to the bare harness (3/3, mode A unchanged) but never REMOVED them from the
census — and those are not equivalent tests if some other difference co-varies. A
`PYO3_NO_TICKREADS` guard was added for that direction; until it reports, "reads are
inert" is supported by one arm only.

**What is eliminated so far, each by measurement:** config (35 `_cfg_*` keys, both
machines built in one process, zero differences); intra-cycle order (identical
fingerprint); ff order (above); between-tick reads (one arm); global RNG seeding;
concurrency (6 parallel, one mode); `DUMP_SCHED` (19294 with and without); the
address-bearing `_stable_host_repr` (post-`apply` repr has no address, and the hash is
identical under both key variants).

**Two null results I produced with broken instruments, recorded because they were
mistaken for evidence.** The first ff/flip hash was taken at `apply` time, before those
lists are populated, and printed `d41d8cd98f00` — the MD5 of the **empty string** — for both
schedules; "5 seeds, 5 identical ff orders" was really "5 times I hashed nothing". The
attribute names were also wrong (`schedule_ff` / `schedule_posedge_flip`, not
`update_ff_schedule`). And the first cross-harness comparison hashed bare `__name__` in one
tool and host-qualified paths in the other, so their digests were never comparable — which is
how "identical schedule, different outcome" was asserted from numbers that could not have
shown anything else. Any digest equal to that prefix is now flagged in the tool as
`EMPTY/WRONG-ATTR?`, because a silent empty read is exactly the failure mode that has cost
this session three retractions.

**Confirmed while this was open: #40 is not a census artifact.** `median` through the bare
harness to completion gives `cyc 47894, accept 30802, finalize 28203, holds 2025,
stall 14433, retry 42` — the census's numbers, with 19 cycles of slack. `lrsc` is the only
ELF where the harnesses diverge functionally. So T7b's evidence stands independent of how #42
resolves, and the 2A.8 banking acceptance ("cycle-neutral") must be judged with `lrsc`
flagged, not with the suite silenced.

**Next instrument, built and waiting on this result:** `tools/diag/ff_divergence.py` runs
two machines in one process under two global seeds and reports the **first tick** their
front-end decisions diverge, with the differing field named. End-to-end counts say two modes
exist; that says where they separate.

**2A.8j — ADR-0050 D3 + R1: the deferred train becomes a queue, and the counter reads answer
from it. LANDED 2026-10-05, uncommitted.**

The package 2A.8i left explicitly open: R10 counted `train_defers` and then wrote the cell anyway,
so the column was demand wearing latency's clothes and every R10 timing claim was provisional.
Landed as D3.1–D3.4 in ADR-0050 §6: deferral is a property of the **port class** (`1RW` only, so
L1's buffer is *provably* empty and reported as such); a queued train costs **two consecutive
port-cycles**; **bimodal is banked first**, which retired the code's premise that an engine without
path history cannot be banked (the field is raw PC bits; history is applied strictly above it);
depth **2 (L1) / 4 (L2)**.

Two of this package's answers came from measurement, not review, and both reversed a written plan.
The census could not be *reinterpreted* — making `port_writes` mean "landed" silently zeroed
`port_train_defers`, the number D3 exists to explain, and three pins in
`test_cpred_v2_bank_ports.py` (:192, :450, :494) failed rather than letting it through; demand and
landing are now separate columns, which is also why R10's published rows remain byte-comparable.
And R1's bypass hit-count could not live where the merge lives: that is a `CalleeIfcCL` writing
`_next_*`, which R_FV05 will not waive, so the hits ride per-path `_pending_*` vectors paid by
`up_process` — three vectors because R14a gives one pending variable one writer.

The finding that qualifies 2A.8i's own reasoning: a bank needs **two idle port-cycles per
arrival**, so `num_banks = 2 × window_slots` buys idle *banks* and only an **advancing** window base
buys idle cycles for a *particular* bank. Measured at the shipped 32-bank shape — a stationary
covering window fills the queue at `depth + 1` arrivals, exactly like a one-bank array, while
advancing bases drain to `peak 1 / residual 0`. The overflow refusal therefore names the rate law
rather than advising a deeper buffer, which would only postpone the same assert.

Numbers, commands and pin list are in `docs/status.md` (2026-10-05 entry) and ADR-0050 §6; the
headline is that **1,174 refused port-cycles resolved to 70 retained occurrences, a queue one deep,
with every update landed and nothing stranded** — the contention R10 measured was never a backlog.
`bypass_hits = 20` is the reason the gate (next item, #66) is a re-baseline rather than a
confirmation: merged values reached predictions, and those feed R5's conjunction and D4's filter.

---

#### T7b — the `front` registers and the §3.9 RETRY leg — **LANDED 2026-10-07, in three parts**

**B1** (`447a9a8c2a`) added the FRONT history view (`_state_ghr_front` + `advance_front_req`);
**B2a** (`5aaa2e94e8`) advanced it at §3.9's allocate→advance position with the sequence stage 1
pushed, carried in the record. Both were inert — nothing read the front. **B2b** is the half that
reads it.

**The ruling, taken from measurement rather than preference (2026-10-07).** §3.9's RETRY block reads
`lookahead views ← front; kill w and every younger window; re-form w from the L2 results already
computed`, and its trailing comment says `w re-enters stage 1 at the L2 shape`. Those sentences have
two readings, and the difference between them is a hang or a repair:

- *rewind-only* — kill, restore, tell BAC, fire the (BTB) fill, and let the re-entered stage 1
  re-read L1. Productive **only** where the disagreement is an L1 capacity miss the fill repairs.
- *adopt-L2* — the re-entered stage 1 must see L2's answer, which means something has to write L1.

Measured, `median` at **shipped L1/L2 capacity** with the counter arrays unbanked produces 495
disagreements and **every one is a direction disagreement** — `l1count == l2count`, identical slot
sets, `member_disagreements = 693`, whole-window BTB misses **0**. Rewind-only therefore livelocks on
the entire composed population of the class that actually occurs. The ruling: **widen §3.9's fill to
cPred — `L1 ← L2` per member — as a plain write, not a read-modify-write** (the user's correction:
*"the fill l1 is not a RMW, it's just write for the branches in the FT window"*). That wording is
load-bearing twice over: it is why a fill charges no read port, and why it needs no place in D3's
train buffer — a fill that may queue is a §3.9 fill that may not land.

**What landed.** `_do_finalize`'s compare returns before the allocation: nothing allocated, nothing
emitted, no ANB/`cur_bb_idx` effect. `_do_retry` then (1) fills the BTB window **and** installs L2's
cells into cPred-L1 keyed by the window's own `tag_image`, (2) issues `retry_restore_req`
(`lookahead ← front`), (3) empties the ring and pays `void_retry`, (4) raises §1.8's one-cycle
pulse. **The front advance moved below the compare** — B2a had deliberately left it above with a note
naming this seam. BAC consumes the pulse before generation (`_consume_retry`): `lookaheadPC ← bacPC`,
`windows_in_flight ← 0`, and **supersedes** it when a committed-PC reset ran the same tick
(`retry_total == retry_consumes + retry_superseded`). The `L1 ⊆ L2` sample moved onto **both**
finalize exits, because the retry is precisely the exit where an unrepairable disagreement must
name itself instead of looping.

**Census.** New: `void_squash` / `void_retry` (a REFINEMENT of `voided_count`, which keeps its
meaning so the transport law is unchanged), `retry_fill_btb` / `retry_fill_cpred`, per-engine
`cpred_fills` / `bank_installs` / `fill_train_collisions`, BAC's `retry_consumes` /
`retry_superseded`. Amended law in `transport_census`: `triple_compared == finalize_count +
retry_total` — T7a's `== finalize_count` held only because nothing could be vetoed.

**The beds, with their commands.**

```
tools/diag/transport_census.py --elf riscv-tests/benchmarks/median.riscv --l2 2 \
    --cpred-banks 1 --cpred-l2-banks 1 --btb-banks 1 --btb-l2-banks 1 --max-cycles 60000
  cyc=47300 exit=1  retry 269 (= shape 269)  voided 3233 = squash 2695 + retry 538
  consumed 267 + superseded 2 == 269   fills btb 269 / cpred 717   triple_compared 28682
  == finalize 28413 + retry 269   VERDICT PASS

tools/diag/transport_census.py --elf riscv-tests/benchmarks/median.riscv --l2 2 \
    --l1-sets 1 --l1-ways 1 --max-cycles 60000
  cyc=54585 exit=1  retry 8068  voided 18760 = 2624 + 16136
  consumed 7854 + superseded 214 == 8068  VERDICT PASS
  (the same command on the inert tree never finished inside 60000 cycles)
```

**Gate.** Dark `rv64ui-p-add` **byte-identical** (857 lines, md5 `9d457df239fef1a551a953a94292d335`,
CYCLES=2456) against `sa-b2b-head-pymtl3` running HEAD's file under
`run_o3_trace.py --no-ifc-trace --no-line-trace --seed 1`. Armed `commit_log.py --test
-{rv64ui-p-add,rv64ui-p-bge,rv64ui-p-sw} --l2 1` **identical** to pre-B2b (236/142/240 lines), which
is expected rather than a null: shipped-geometry `median` reads `retry_total = 0`, so nothing on the
gate ELFs should move. Suites, one session per directory: **BPredUnitV2 519 passed / 1 xfailed**,
BACV2 109, FrontEnd 19, FTQ 168, Commit 70. `cl_checker --fv-strict` on the four touched models:
41 errors / 30 warnings against a 40/30 pre-B2b baseline — the +1 is `R26` on
`s.bpu.retry_pending`, the same read-of-the-child form `bac_v2_cl.py:1436` already carries unwaived.

**Corrected by this package — #40.** "#40 CLOSED: median at default geometry gives
`retry_total=42`, stable across 3 processes" **no longer reproduces**: `median --l2 2` reads **0**,
pinned *and* unpinned (identical schedules — cyc 48023, `triple_compared` 26296 — so this is not
#42's basin effect). The 42 predated R10's default bank counts, and retries at shipped capacity turn
out to be **bank-count-sensitive**: same capacities, `--*-banks 1` → 495; shipped 16/32 → 0. The
reachability argument survives (the class exists at shipped *capacities*, just not under the shipped
*hash*); the retry's evidence is now explicitly the two named beds plus constructed block tests, and
no composed cycle claim may cite 42.

**Ten pins restated per cause, not deleted.** T1×2, v8a×3 and v8d×1 failed because a standalone
fixture hands `predict_ft` records **neither array holds** — harmless while the compare consumed
nothing, fatal once a disagreement acts. The fix arms L1 **and** L2 through the arrays' own install
ports (`arm_records` / `predict_armed` in the shared fixture module; `_arm_scripted_window` plus the
idle ticks the install buffer needs in BAC's harness) and deliberately does **not** revive the
`_install_into_btb` determinism crutch upstream deleted. v7×3 and v7c×1 asserted the retired "the
compare consumes nothing" law and now assert the veto, the kill, the repair, and the convergence
(`test_a_reissued_window_after_the_repair_finalizes` is the loop-vs-repair pin). v8d's
opposite-saturation pin is the honest loss: that pair can no longer reach a row, because the retry
repairs L1 toward L2 — measured `retry_fill_cpred = 1`, L1's cell then reads L2's value — which
closes the D6 latch by a stronger route than clearing the bit.

**Not built, deliberately.** The `retry_target` arm still has no composed evidence anywhere (item 3
above stands unchanged); it is pinned by construction only. And there is no counter-side eviction or
back-fill story: an installed L1 cell is thereafter trained by ordinary resolve traffic.

#### Follow-up (2026-10-08) — the three half-built port pairs, and the checker number above

The `+1` this section records as *accepted* was not a cost of the retry leg. It was
`R26` on `s.bpu.retry_pending`, and looking at the other two sites the same way showed
that **three** BAC→BPU edges had been wired as a callee port with no caller end —
`void_inflight`, `notify_ftq_full` and `retry_pending` — each justified by a comment citing
`s.bpu.hist_is_reachable(...)`. That citation is false: `hist_is_reachable` is a
**CallerIfcCL the BPU forwards to its own StorageManager** (`bpred_unit_v2_cl.py:1467`), so it
is BAC reaching through a *port*, which argues the opposite of what all three sites used it
for. The file's real rule was already the six `//= s.bpu.…` rungs. Two of the three
`allow=R26` comments did not suppress their finding (the checker counted `notify_ftq_full` and
`retry_pending` as errors; only `void_inflight`'s one-line form worked), which is why removing
all three moved 41 to 39 and not 41 to 38.

Fixed as one commit, all three sites, because they are one error. The rule is now
normative in BPU §1.8 and amended into ADR-0049 §6: **a row of the message table that has
a payload type and a lifecycle of its own crosses a connected pair, even when the initiator
reads and even when the target is its own child.** `retry_pending` is the case that forces
the "reads" clause; `finalized_record` stays a plain method because its payload is data the
consumer already accounts for — a ruling about that specific read, not a general
"reads are exempt" test.

**Gate (the same command as above, on the same four models): 39 errors / 30 warnings, 46
waivers.** Both surviving `R26`s are parent→child array calls in `bpred_unit_v2_cl.py:2903`
and `:2908`, untouched by this package. Rungs add schedule-graph nodes, so behaviour was
re-gated rather than assumed: dark `rv64ui-p-add` **byte-identical** (md5
`9d457df239fef1a551a953a94292d335`, CYCLES=2456); armed `commit_log.py --test
{rv64ui-p-add,rv64ui-p-bge,rv64ui-p-sw} --l2 1` **identical** to the B2b baselines; the
direction bed `transport_census.py --elf median.riscv --l2 2 --*-banks 1 --max-cycles
60000` **byte-for-byte identical** to `/tmp/t7b_unbanked_final.txt` (cyc=47300, retry 269 =
consumed 267 + superseded 2, `voided 3233 = squash 2695 + retry 538`, fills btb 269 / cpred
717, VERDICT PASS); suites BPredUnitV2 521 passed / 1 xfailed, BACV2 109, FTQ 168, Commit
70, FrontEnd 19. The census being identical is the strongest of these: it re-runs the retry
leg itself, so a permutation introduced by a new M-node would have moved a column.

**Wording retired with the waiver it justified.** §1.8's retry row had argued the pull from
"BAC constructs this block, so a push would need a caller port on the child" — true, but it
was doing double duty as an argument for having no port at all. It now argues the pull from
the one fact that decides it: the composition edge `U(bac.up_tick) < U(bpu.up_process)`, so
a level the BPU raises is readable ahead of BAC's generation next cycle, while a push lands
after it.

#### T7d — the write-LAW sweep (#56) — **first half landed 2026-10-08; it found the law was not implemented**

**What the task assumed and what the tree said.** #56 was filed as "sweep §3.9's write
priority (`older squash → younger resteer → fill → update`) over the per-bank ports". Two
things had changed under it since it was written: D3 gave cPred a train buffer, and B2b
gave it a second writer — the retry's `L1 ← L2` counter fill. Reading the code first,
three claims in the record did not survive:

1. **Four names, two resources.** A squash and a resteer write the **history
   StorageManager**, never an array; the BPU already said so in its own fill comment
   (`bpred_unit_v2_cl.py:2850`, "the squash/resteer terms above `fill` are hist-SM writes
   and never contend for this array") while §3.9 and ADR-0049 §9 both printed the four as
   one port chain. So the sweep's subject was not a four-way arbitration; only
   `fill → update` is an array-port question, and it is a different question on each array.
2. **The BTB leg was real and already pinned** (`_l1_fill_claim` returns early, dropping
   the update and counting `btb_l1_fill_port_lost`; v5's pins force it). **The cPred leg
   was not an arbitration at all.** B2b ran the fill pass *after* `_train_arbitrate()`, so
   on a same-cell pair the fill's plain write overwrote the train's step — the step was
   lost, silently, and `fill_train_collisions` counted the pair as though a priority had
   run. On a different-cell pair nothing was lost and the same column still bumped. One
   number, two meanings, and the meaning it reported was the one that had not happened.
3. **`train_buf_peak == 0` on L1 was a code path, not a measurement.** D3 ruling 1 returned
   early for the `2R1W` class, so L1 could not park anything — which was argued as
   "nothing can starve a write with its own port". True against a *prediction*. A fill also
   wants that one write port, and it may never wait.

**Rulings taken (2026-10-08), both by the user.** *Same cell, same cycle:* **compose** —
the fill is the base, the step folds onto it, one value through the fill's own write cycle,
neither writer lost. *Deferral law restated:* **a 2R1W bank defers nothing to a prediction
and everything to a fill**; a 1RW bank defers to both, unchanged.

**Landed.** The fill pass moved above `_train_arbitrate()` and records the cells it wrote in
a same-pass ledger (the `_l1_fill_claim` idiom, R_VAR waived, and for the same reason: a
register would describe last cycle's fills). The two engines now share **one** arbitration
body, differing only in whether a prediction can take the cycle; a `2R1W` deferral costs one
port cycle, not D3.2's two, because its read port is free. A fill landing on a cell with an
occurrence **already queued** demotes that entry from phase 1 to phase 0, because a stored
composed value would otherwise land later and undo the repair using an event queued before
it — the case the beds never produce and the pins must. `_buf_base` folds onto
`_next_counters`, not `_state_counters`, for the same reason. The collision column split
into `fill_train_composed` / `fill_train_deferred` with `collisions == composed + deferred`
asserted in the census.

**One existing law had to be narrowed, and the census is what caught it.** R1's
non-vacuity check read "if anything parked, some read must have answered from the queue",
which was sound only while a shared-port starvation was the sole way to park one: such an
occurrence waits several cycles *while the predictor is reading that bank*. A fill-parked
`2R1W` entry is a one-cycle handover, and the bed measured `enqueued = 3, bypass_hits = 0`
— a correct model failing a check that had quietly encoded "only the shared class ever
parks". The check now fires on the deferral it was written for and **reports** the parked
case instead. Recorded in ADR-0050 D3.1's amendment, because a weakened assertion with no
trace is how a census starts lying.

**Measurements, each with its command.** `tools/diag/transport_census.py --elf
riscv-tests/benchmarks/median.riscv --max-cycles 60000`, two geometries:

| bed | L1 banks | cells | collisions | composed | deferred | `train_buf_peak` | cycles |
|---|---|---|---|---|---|---|---|
| `--l2 2 --cpred-banks 1 --cpred-l2-banks 1 --btb-banks 1 --btb-l2-banks 1` | 1 | 717 | 3 | 0 | 3 | 0 → **1** | 47300 (unmoved) |
| `--l2 2 --l1-sets 1 --l1-ways 1` | 16 | 22,398 | 46 | **10** | 36 | 0 → **1** | 54585 (unmoved) |

`fill_burst_peak` — cells one retry asks of one bank in one cycle — reads **3** at 1 bank and
**1** at 16. That is the fourth question, and it is **not** settled by this package: ADR-0050
D1/R3 ruled the BTB fill to be one window-wide write per bank so the question dissolved
there, and a cPred repair is one request per member, so two fills of one bank in one cycle
are two writes on one write port and the model lets both land. At the shipped bank count the
number is 1, so nothing is misrepresented today; the case is reachable only by shrinking the
count. It is reported as an open item rather than given a law invented at the last minute.

**Gate.** Dark `rv64ui-p-add --seed 1`: **byte-identical** (md5 `9d457df239fef1a551a953a94292d335`,
CYCLES=2456) — correct, since the transport is dark there and no fill is ever issued. Armed
`commit_log.py --test {add,bge,sw} --l2 1`: **identical** to the B2b baselines, also expected:
`retry_total == 0` on those ELFs, so the fill leg never runs. Suites, one session per
directory: **BPredUnitV2 535 passed / 1 xfailed** (14 new pins over both engines), BACV2 109,
FTQ 168, Commit 70, FrontEnd 19. `cl_checker --fv-strict` on the four touched models:
**39 errors / 30 warnings, 50 waivers** — the error and warning counts are unchanged from the
committed baseline and the four added waivers are exactly the two same-pass ledger
declarations per engine. **The before/after is a line diff, not a recollection.** The HEAD-pinned tree ran the same
bed with the same tool (`git show HEAD:…/transport_census.py` against
`PYO3_PYMTL3_COPY=sa-t7d-base-pymtl3`, `median --l2 2 --l1-sets 1 --l1-ways 1 --max-cycles
60000`) and the two outputs differ on **two lines**: L1's `train_buf` row
(`enqueued 0 → 36`, `peak 0 → 1`) and the new `fill` row. `accept 46295`, `finalize 27534`,
`voided 18760`, `retry 8068`, `consumed 7854 + superseded 214`, `cpred fills 22398`,
`alloc 9459` and `cyc 54585` are byte-identical. So the sweep's deliverable is a claim with
its control beside it: the law changed what the array *does* with a fill-train meeting, and
in this program at this seed nothing downstream noticed.

**What the package broke in its own census, and how it was found.** The install accumulator
`_pending_bank_installs[bank]` is drained by the last consumer, which is the census fold —
and the fold's closing statement was that drain. One of my own edits replaced that line
instead of keeping it, so a single §3.9 install re-counted itself on every subsequent cycle
(the probe read `cpred_fills = 3` for one install over four ticks). The suite did not catch
it: 533 pins assert on cells, ports, queue depths and the two engines' agreement, and every
one of those stayed correct. `cpred_fills == sum(bank_installs)` cannot catch it either,
because both sides inflate together — which is the general lesson, and the reason the
`fill_burst_peak` column needed its own drain pin. `test_one_install_is_reported_once_however_long_the_run_continues`
holds the input constant and varies time; verified non-vacuous by reintroducing the leak in
a scratch copy, where it fails on bimodal with "1 once the install was visible and 6 five
cycles later" and passes on gshare.

**The beds were measured before the commit hook reformatted the engines, and that is
worth stating rather than smoothing over** (#57: a cycle number is valid only against a
byte-stable source file). Black re-wrapped three files; `ast.dump` of the staged
pre-format content equals `ast.dump` of the working content for all three, so the two bed
rows above describe the code that landed. The suite, the checker, the dark stream and the
three armed streams were all re-run after the reformat and are the numbers quoted here.

**No stream re-baseline was needed, and that is a property of these
two programs at this seed, not of the law**: ten cells were composed differently from the way
B2b would have written them and no prediction observed it.

### 2A.7 — Acceptance and instruments: **the armed `-p-` gate exists now, and it is not green (2026-10-08)**

The gate list asked for a composed riscv-tests `-p-` run and an instrument set
(`retry_count` by reason, `fill_count`, `in_flight_max`, `zero_provisional_alloc`,
`i1_violation`). Two things were missing in practice, and both were found by looking rather
than by running:

1. **Nothing could arm the regression.** `_run_one_test_worker.py` constructed the testbench with
   no `cfg_l2_enable`, so `run_regression_status.sh` — the thing CI runs over all 204 `-p-` ELFs —
   could only ever produce the one-cycle configuration. Every `-p-` PASS in the history of this
   project is therefore a statement about a configuration in which §3.9's retry, both `L1 ← L2`
   fills and the T7d write law do not exist. Added `--l2 N` to the worker, `PYO3_L2` to the runner
   (unset ⇒ byte-identical to today, so CI's job is untouched), and an `l2=` token on each RESULT
   line, because a row that cannot name its configuration is how 204 PASS got read as a gate on
   code that never ran.
2. **The instruments existed on the block and nowhere else.** All of §2A.7's list except
   `in_flight_max` was already produced by `BPredUnitV2CL.get_perf()`; none of it was in
   `o3/perf_counters.py`, so no regression row carried it. Registered 18 rows + their TB sources —
   reporting only, no new model state. `in_flight_max` is the ONE named instrument with no
   producer: `in_flight_occupancy` is a level at halt, not a peak, and the peak currently exists
   only as something `transport_census.py` samples from outside. Not invented here.

**Result, `PYO3_BASE_SEED=20261008`, jobs=16, cap 20000 cycles/test.**

| config | PASS | FAIL | ERROR | TIMEOUT |
|---|---|---|---|---|
| dark (`PYO3_L2` unset) | 204 | 0 | 0 | 0 |
| armed (`PYO3_L2=2`) | 203 | 0 | 0 | 1 |

Both rows are complete runs of the tree being committed (`^PASS:` summary lines, identical
`PYO3_BASE_SEED`). The armed run's `0 ERROR` is the second half of the process lesson below: the
first armed run's 16 ERRORs vanished on a stable tree, which confirms the mid-flight-edit cause
instead of leaving it as an inference.

The dark row is the standing gate and it is unchanged by T7b+T7d. The armed row's single failure,
`rv64uziccid-p-ziccid`, is a **retry livelock** (#75): `retry_total 16729`, all of it
`retry_shape`, `retry_target 0`, `retry_fill_btb 16729 against `retry_fill_cpred 7`,
`member_disagreements 0`, and `accept_count 38126` versus `finalize_count 4024` at 40000 cycles —
accepted, vetoed on shape, filled, re-entered, vetoed. **Why this program and not the other 203: it
is the only one in the set with `multimember_ft > 0` (441), the population #38 recorded as absent
from every toy ELF and the only population a shape veto needs.** B2b's repair was ruled on the
measurement that composed disagreements are all direction disagreements, taken on `median` at two
starved geometries; the counter fill converges on that class and loops on the class that was never
in the sample. The armed gate's first job — telling us which of 2A.6's laws has composed evidence
and which has none — is done, and the answer for the retry arm was "none until now, and now one
that fails".

The same census run also fires `l1_subset_violation` (#76), which **reproduces on the pre-B2b
control tree** where the program halts normally (`cyc 7694 exit=1`), so it is older and independent;
it is currently hidden behind #75 because the livelocked run never reaches the check.

**Two self-inflicted process failures, recorded because both were caught by the harness and not by
the suite.** (a) An armed run reported 16 ERRORs that reproduced nowhere else — same test, same
`perm`, serial and concurrent. Cause: I edited `perf_counters.py` and the testbench's source table
*while that run was in flight*, so workers starting in the gap imported a registry whose names had no
sources; the rows were unattributable because the runner's ERROR branch printed `RESULT` and dropped
the worker's `EXC` line. Fixed. (b) The re-run then died with a syntax error at a line that parses
cleanly: bash reads a script lazily, so editing a running `.sh` resumes it at a stale byte offset.
Both are the same class as the T7d census-accumulator leak — an edit that replaces a line instead of
adding one. **Standing rule for the next gate: no source edits while a regression is in flight.**

### 2A.7b — the armed gate's one failure closed a §3.6 hole (#75 + #76 → ADR-0050 R11)

The armed `-p-` row was not a slow program and not two defects. §3.6 rule 2 says a **way hit** writes
its own cell and leaves its siblings untouched; the admission path carried an exception that destroyed
the way being written when the set's pool was full, rebuilt the window from the pending group alone,
and counted nothing. L2 (8 ways per set on a pool one window deep) hit that branch 59 times on
`rv64uziccid-p-ziccid --l2 2`; L1 (4 ways) hit it zero times — so the two arrays, fed by ONE atomic
install precisely so they could not diverge, diverged at admission instead. §3.9's refill merges, so it
cannot remove the records L1 kept: `retry_total 16729`, every one `retry_shape`, forever.

**Ruled (2026-10-08, after two clarifying rounds):** a way hit takes pool slots from OTHER ways,
LRU→MRU, never from its own window; the write lands in the same way with its records intact. The
refuse-if-that-fails branch was considered and dropped as unreachable by arithmetic (a window's own
slot-holders plus `needed` are bounded by its `cfg_slots` cells, which IS the usable pool), so it is an
assert. Whole-window eviction of OTHER ways is accepted as capacity behavior, and the fill leg follows
the same law. A way MISS keeps `_choose_victim_next` unchanged.

**Gate after the ruling:** dark 204 PASS and **armed 204 PASS** — the first green armed run, with
`l1_subset_violation = 0` on every armed row and one row still retrying (ziccid, 18). Dark is inert at
row level (all 204 rows match the pre-change run by name and cycle, and the seven-ELF streams are
byte-identical at unchanged cycles against the `sa-r11-base-pymtl3` control); armed moves
ziccid TIMEOUT → `cyc=7950` and costs cycles on lrsc (17267→18206), fcmp (2204→2234), uzfh-fcmp,
fence_i and illegal. Suites: BPredUnitV2 538+1xf, BACV2 109, FTQ 168, Commit 70, FrontEnd 19,
Testbench 115+1xf; `cl_checker --fv-strict` 39/3 with one added *stated* waiver (§1.8's pure read).
Three new pins were watched RED against the pre-R11 bank.

**Left open on purpose:** independent whole-window eviction means L2 can still destroy a window L1
holds, which is the one shape §3.9 cannot refill. The capacity argument that it should not happen is an
argument, not a measurement, so `l1_subset_violation` stays the tripwire; the rejected alternative —
making the fill a window REPLACEMENT — is recorded in R11 as the answer if that tripwire ever fires
from a different cause.

### 2A.7d — R11's residual case falsified: the way ratio is a construction law, and L2 ships at 4

The user asked whether forcing `L2Ways = L1Ways` would close the one shape R11 left open (L2 replacing
a whole window L1 still holds). The claim that geometry already prevented it was in ADR-0049 §2 as the
sentence "`L1 ⊆ L2` is maintained by allocate-always-in-L2, **not by eviction**" — untested, so it was
tested in the direction it forbids, at `L1 8 / L2 4`: 19,713 subset samples **all** `L2 win_count=0`,
6,551 shape retries performing **zero** fills of either array (`retry_fill_btb = 0`,
`retry_fill_cpred = 0`), no halt in 20,000 cycles. The refill can only ADD, so this shape has no
repair; the §2 sentence is amended to name both conditions (refining index **and**
`ways(L2) >= ways(L1)`), and `BPredUnitV2CL` now raises on the inverted ratio.

Shipped geometry: `cfg_l2_ways` 8 → **4**, i.e. ON that boundary, because the extra ways measured as
cost and never as benefit — median 48023 cycles and all of dhrystone's counters identical at 4 and at 8;
ziccid at 8 pays 121 pool-pressure evictions and 18 retries, at 4 it pays neither (7935 cycles). L2 keeps
4x L1's window capacity through its sets, which is what a refill authority needs.

Gate on the shipped change: dark 204 PASS with all 204 rows identical to the 8-way tree (L2 is not
constructed in dark, so the guard cannot fire there); armed 204 PASS with **exactly one** row moving
(ziccid 7950 → 7935) and `retry_total = 0` plus `l1_subset_violation = 0` across **all 204 armed rows**
— R11's 18 residual retries were pool pressure too. BPredUnitV2 540+1xf, BACV2 109, FTQ 168, Commit 70,
FrontEnd 19, Testbench 115+1xf; `cl_checker --fv-strict` unchanged at 39/3 with 28 waivers. Tooling: the
census gained `--l2-ways` (the ratio question was unaskable before it) and its
`l1_subset_violation` assert moved below the report, because a gate that aborts before printing
`retry_total` hides the evidence its own failure needs.

### 2A.7e — an empty L2 window ABSTAINS; it no longer answers "fall-through"

Ruled by the user 2026-10-08, in answer to "is there a way to make the L1-hit / L2-miss case halt?":
L2 hit keeps today's law (L2 decides, and the refill repairs L1); **L2 miss becomes an abstention** —
finalize adopts the record's own (stage-1) triple, runs no compare, raises no retry, and counts the arm
in a new census, `l2_abstain_fallback`.

Why the old arm was not merely slow but unrepairable: §3.9's refill is gated on a non-empty L2 answer, so
a veto raised against an empty L2 could never be cleared by anything in the model. Measured at
`L1 8 / L2 4` ways: 6,551 shape retries, `retry_fill_btb = 0`, `retry_fill_cpred = 0`, no halt. Under
2A.7e progress is structural: the emit IS a decision, the skipped branch resolves, and a resolve
installs atomically into BOTH arrays, so L2 regains the window.

**What it does NOT do: relax `L1 ⊆ L2`.** A window L1 holds and L2 lacks is still the violation
ADR-0050 R11's write and capacity laws forbid; `l1_subset_violation` still samples at both finalize
exits and still must read 0. The abstention makes the state survivable, which is a robustness property,
and keeps the tripwire's meaning intact. The rejected alternative recorded in R11 — making the fill a
window *replacement* — is a different move (it repairs the divergence rather than declining to treat an
absence as an answer) and remains the answer if the tripwire fires from a new cause.

**Two documents had a hidden dependency on the old wording.** §3.9 justified `lookahead ← front` as
exact because "every elder finalized only because its provisional triple matched L2's" — with an
abstention arm the premise widens, and the argument survives only because BOTH arms emit the triple the
record carries (finalize re-derives nothing of the shape). ADR-0049 §9's "the divergence is realigned by
the retry/fill loop" is likewise conditional on L2 having an answer to realign FROM. Both amended.

**The measurement this arm produced, which no one asked for:** on `rv64uziccid-p-ziccid --l2 2` the
abstention covers **3,792 of 4,786 finalizes** — 79% — because most windows miss BOTH arrays, so their
old "match" was two nothings agreeing. Behavior is unchanged (`accept 5524`, `finalize 4786`, `cyc=7935`,
`retry_total 0` before and after), but the compare's denominator was mostly noise, and the law is now
`triple_compared + l2_abstain_fallback == finalize_count + retry_total` (was
`triple_compared == finalize_count + retry_total`). This is the second time in this package that
counting an arm honestly revealed a census that had been measuring its own convention rather than a
disagreement (the first being #76's inability to name a record).

Restated pin: `test_mutation_blinding_the_l2_probe_blinds_the_compare` asserted the OLD law (an empty L2
answer is a shape veto). It is split into two, both keeping the mutation's teeth: the empty-window
mutation now must **emit** (`finalize_count == 1`, `retry_total == 0`, `l2_abstain_fallback == 1`,
identity asserted inline), and a short-but-non-empty L2 answer must still **veto**
(`retry_shape == 1`, `finalize_count == 0`). 17 passed in that file.

### 2A.7f — the armed gate has no window coverage, and a benchmark leg fixes it (#81 falls out immediately)

Ruled 2026-10-08 after measuring what the armed `-p-` gate actually exercises: across all 204 rows,
193,952 predicted FTs contain **520 multi-member windows (0.27%)**, and **3 programs** have any at all.
Every law this stage ruled in its last three packages is about a state only a multi-member window can
produce — R11's way-hit loss, the `ways(L2) >= ways(L1)` capacity law, 2A.7e's abstention — so a green
gate over single-member windows was a weaker claim than it looked.

`tools/diag/bench_gate.sh` adds the missing leg: `median / dhrystone / memcpy / mt-memcpy`, armed, per
program requiring **halt + exit 1 + the census's own `VERDICT PASS` + the census process exiting 0**
(the laws are asserts inside `transport_census.py`; the script is a harness, deliberately not a second
copy of them), and reporting `multimember_ft`, the k histogram, `retry_total` and
`l1_subset_violation`. `retry_total` is reported, not budgeted; a retry is legal, an unrepairable one is
not, and the halt is what distinguishes them.

**What it found on its first two programs.** `median` PASSES and carries **10,289 k>=2 windows of 26,296
(39.1%)** — `k histogram {0: 15598, 1: 409, 2: 2030, 3: 8259}` — i.e. ~20x the multi-member traffic of
the entire 204-program gate in one run, at `cyc=48023 exit=1 retry=0 subset=0`. `memcpy` then crashed:
`IndexError` in `_vet_l2_members` selecting from R10's window-wide read (`bpred_unit_v2_cl.py:3165`),
**reproduced on the pre-R11 control tree**, so it is older than this week's work and is filed as #81
with the arithmetic and the negative-index hazard spelled out. That exchange — one PASS that proves the
coverage and one crash the `-p-` set cannot reach — is the argument for the leg in two programs.

**Also answered: the plan's `dhrystone` armed figure is stale.** It does not halt inside 60,000 cycles
in EITHER configuration (`--l2 2`, `--l2 1`, and dark, where `accept == finalize == 37682`), so the
recorded 35,313 is not an armed-versus-dark cost and the leg is given a 400,000 cap to produce a real
number (#80).
