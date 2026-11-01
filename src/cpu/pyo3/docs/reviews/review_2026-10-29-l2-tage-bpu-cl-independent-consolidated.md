# L2 TAGE BPU CL — Independent Consolidated Review (2026-10-29)

**Scope.** `pymtl3/o3/tage_v2_cl.py` (TageV2CL — L2 TAGE, phase 2B), its BPU-side
integration in `pymtl3/o3/bpred_unit_v2_cl.py` (accept transport, vet/finalize,
D6 filter, checkpoint write, train legs), the shared contract
`pymtl3/o3/interfaces/bpu_cpred_ifc_v2.py`, the block tests
`pymtl3/o3-block-tests/BPredUnitV2/test_tage_v2_*.py`, and the BPU-level L2 tests
(`test_bpu_v6_cpred_l2.py`, `test_bpu_v5_l2_access.py`, `test_bpu_v2_l2_config.py`,
`test_tage_v2_transport.py`, `test_tage_v2_ckpt_transport.py`). Normative base:
`docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` §1.6.2a (with §1.6.2, §1.8,
§2.1, §3.8, §3.9, §4, §7).

**Independence.** This review was performed entirely in the main agent, reading
only the implementation, the spec, and the tests. No other file in
`docs/reviews/` was opened; no other reviewer's findings were consulted.

**Verification run (2026-10-29, this machine).**
- Full `o3-block-tests/BPredUnitV2/` suite: **689 passed, 2 xfailed** (75 s).
  The 2 xfails are pre-declared strict xfails, not new failures.
- TAGE CL tests re-run 5x with the harness's randomized schedule
  (conftest: `PYMTL3_SEED` unset = random): 5/5 stable.
- `tools/spec_law_scan.py`: clean.

---

## 1. Verdict summary

| Question | Answer |
|---|---|
| Hardware friendly? | **Mostly yes**, with one material gap: bank port arbitration is not modeled (H1). CAM use is bounded and spec-mandated (H2). Fixed geometry, no unbounded/dynamic structures, 4-stage pipeline, 1 window/cycle, latency 4. |
| Functionally correct? | **Yes against its own reading of the spec.** All index/tag/path/train math verified against the spec prose and pinned by independent-reference tests. No behavioral bug found. Deviations from the spec text exist in the training path (F1–F6) and are mostly forced by spec gaps. |
| Spec match / spec gaps? | **The spec set has genuine conflicts** the model had to resolve unilaterally — D6 semantics (G1) is the biggest. The checkpoint terminal map is spec-mandated but consumed by nothing (F1/G2). Several port-surface mismatches (G4/G5). |
| Tests complete? | **Strong core, four real gaps**: hot-window drain (untestable — H1), long-run useful-saturation + `uroom=0` counter (T2), S16 overwrite pin (T3), composed due-gate pin (T4). |

Severity counts: 1 HIGH (H1, because it invalidates the model as evidence for
the spec's own stall/liveness claims), 3 MEDIUM (F1, F3/G1, F2), rest LOW/INFO.

---

## 2. Hardware-friendliness

### 2.1 CAM usage — bounded, spec-mandated, one clarification needed

The only associative structure is the per-`(array, bank)` **4-entry write
buffer** (`TageTables.buffers`, `tage_v2_cl.py:196-198`), used for three things:
write-to-read bypass (`_read`, :210-217), same-cell merge on enqueue
(`enqueue_atomic`, :235-245), and capacity admission (`can_enqueue`, :221-233).

- Cost in RTL: 9 arrays × 32 banks × 4 entries ≈ **1152 buffered cells**, each
  read comparing its 10-bit cell index against ≤4 entries in its own
  (array, bank) — the 144-read window pays 144×4 comparators on the stage-2
  path (≈2 NAND2 levels added to the SRAM read). Small and local; no wide CAM,
  no cross-bank search.
- Everything else is direct-indexed or priority-encoded: allocation candidates
  scan 8 known indices (no CAM), provider/alternate select is a 9-way tag-match
  priority encode per slot (spec estimates ≈4 levels), checkpoint access is by
  `ckpt_idx`, the in-flight ring is indexed.
- **H2 (LOW).** The same-cell **merge policy** ("newer supersedes, dict position
  preserved", `tage_v2_cl.py:170-177`) is required for correctness of the
  RMW composition (the gshare contract states the left-fold law,
  `bpu_cpred_ifc_v2.py:150-163`), but the spec (§1.6.2a §1 geometry table) only
  says "read-first; write-to-read bypass". The merge rule and its drain-order
  consequence (a merged cell drains at its **original** FIFO position) should be
  stated in the spec.

**Verdict:** CAM use is minimal and intentional. PASS.

### 2.2 Logic-level balance between stages — acceptable; one spec/code mismatch

Per the model's stage assignment (and a NAND2-level read of the datapath):

| Stage | Work in the model | Assessment |
|---|---|---|
| 1 accept+index | 8 path folds of raw P (≤40-input 10-bit XOR trees ≈ 6 levels) + 400-bit path push + 16×8 index XOR + 16×8 **tag** XOR + base indices | Deepest stage; at the top of the spec's 10-12 estimate, dominated by the fold trees |
| 2 read | 9 arrays × 16 slots 1RW reads + 4-entry bypass compare/mux (≈4-6+2 levels) | OK |
| 3 select | 144×12-bit tag compare + 16×9 priority + counter mux + snapshot | Matches spec's 8-13; shallow |
| 4 finalize (BPU) | vet/triple/fill, 568-b checkpoint write, path push (shift+OR ≈4 levels) | OK |

- **H3 (INFO).** The spec's stage table (§1.6.2a §4) puts "compute the 12-bit
  tag (`G_i`)" in **stage 3**; the model forms tags at **stage 1**
  (`_make_window_request`, `tage_v2_cl.py:796-819`) and registers them. This is
  functionally equivalent and slightly *better* for balance (stage 3 becomes
  pure compare), but the spec text and the model disagree about where the tag
  XOR lives. Reconcile the stage table (the spec's own remedy clause only covers
  splitting select, not re-assigning tag formation).
- **H5 (INFO).** The 8 fold trees at stage 1 (also recomputed for
  `checkpoint_image`) are real logic; the spec's stage-1 budget implicitly
  includes them but is at its limit. If stage 1 does not close, the spec's legal
  remedy is `predict_latency = 5` with the transport/BAC updated together.
- **H4 (INFO, design observation).** Because the bank field must stay raw-PC
  (ADR-0050 R10), history is folded only into the 5-bit `within` field
  (`tage_within`, `tage_v2_cl.py:95-97`) — i.e. **only 5 bits of history
  entropy reach the index**; the remaining history dispersion lives in the
  12-bit tag. This is the spec's own formula (§1.6.2a §2), not a model defect,
  but it is a predictor-accuracy trade-off worth keeping visible.

### 2.3 Throughput / latency — optimized to the spec's bound

- 4-stage pipeline, `predict_latency = 4` enforced at construction
  (`bpred_unit_v2_cl.py:253-261`; `cfg_num_threads != 1` refused :779-790).
- Sustained **1 window/cycle** when not back-pressured; result held until
  consumed; `window_at.rdy()` chains stage-frees correctly
  (`_window_at_rdy`, `tage_v2_cl.py:1040-1052`) and matches `up_process`'s
  movement logic (:1207-1268). Latency pinned by
  `test_tage_v2_component.py::test_a_window_result_arrives_after_the_pipeline`.
- Training: one resolve event/cycle through a single pending slot with atomic
  4-write enqueue (`_train_req_method`, :1118-1149); refusals held and
  re-offered by the BPU (`_reoffer_tage_train`, `bpred_unit_v2_cl.py:5385-5397`).
- The accept gate (`_tage_accept_admissible`, `bpred_unit_v2_cl.py:2122-2143`)
  implements spec §8's rule exactly (admit iff a stage is free now, or this
  pass's due, non-stalled finalize will consume the held result).

### 2.4 Dynamic structures — none of concern

All storage is fixed-geometry: table arrays, fixed-size stage registers, fixed
16-slot window vectors, bounded loops (8 tables, 16 slots, 40 fold slices,
4-deep buffers). The Python dict used as the write buffer is bounded by
`can_enqueue` and models a 4-entry CAM/FIFO; `drain()` order is deterministic
insertion order (`tage_v2_cl.py:247-258`). The CL-only construct closures and
shadow `_next_*` variables are the project's standard CL idiom, not HW
structures. **PASS.**

### 2.5 H1 (HIGH) — bank port arbitration is not modeled; the drain is idealized

The spec's port law (§1.6.2a §5 "Resolve port budget") is explicit: all accesses
are per-bank **1RW**, shared between the window reads and buffered writes; a
buffered write takes its bank after at most one read-first deferral, the
affected window read is deferred one cycle, and **a bank serving a repeated
window alternates read/write and the pipeline takes a bubble**.

The model has none of this. `_drain_all()` (`tage_v2_cl.py:1030-1033`, called
unconditionally every `up_tage`, :1344) drains **one cell of every
(array, bank) every cycle — up to 288 commits/cycle — regardless of the 144
reads that cycle**. There is no read/write port conflict, no deferral, no
bubble, and no "a member's own bank is one of the window's 16 active banks"
case. Consequences:

1. Buffer drain bandwidth is ~288 writes/cycle where HW can drain at most the
   banks whose single port is free; buffer-full refusals are strictly rarer in
   the model than HW would see.
2. `cpred_l2_train_skid_full` ("should-never-fire; non-zero is a sizing or
   liveness defect", §1.6.2a §5) is therefore **under-stressed**: the model
   cannot validate the sizing claim it is meant to police.
3. The read-deferral bubble the spec predicts is invisible; sustained window
   throughput in the model is optimistic vs the spec's own design.

This is the one place where the CL is not a faithful model of the described
hardware. Recommendation: either implement a per-bank busy/deferral state in
`TageTables` (drain only when the bank is read-idle, defer one read per spec),
or amend the spec to say the model idealizes drain and that the skid/liveness
claims must be validated analytically or in RTL.

---

## 3. Functional correctness

### 3.1 Verified correct (formulas recomputed from spec prose, independently tested)

- Path push / 400-bit wrap / fold (`path_push`, `path_fold`, `path_folds`,
  `tage_v2_cl.py:51-73`) vs §1.6.2a §1 — exact, including the partial-slice
  zero-extension and the fold-is-an-image rule.
- `G_i = rotl10(H_i, i)`, `group`, `slot_fold`, `bank`, `within`, `index`,
  `tag`, base index (:86-113) vs §1.6.2a §2 — exact; the shared
  `bank_field`/`slot_fold_for` helpers are used so gshare/bimodal/TAGE cannot
  diverge (contract `bpu_cpred_ifc_v2.py`).
- Entry width 17 b, checkpoint 568 b + valid / 576 b store
  (`TAGE_CKPT_BITS`, :39-48) vs §1.6.2a §3/§7 — exact, pinned by
  `test_tage_v2_checkpoint.py::test_the_payload_is_568_bits_rounded_to_576`.
- Select: longest match = highest table index (ladder order), alternate = next
  match else base, base provider when nothing matches, final value = provider
  counter (`select_slot_reads`, :421-455) — exact.
- Training (`plan_train`, :503-604): provider+base step every resolve
  saturating 0..3; useful ±1 saturating on provider/alternate disagreement only;
  allocation on mispredict in the two longest-history non-provider tables whose
  entry is not useful (invalid counts as not useful); `counter = 2 if taken
  else 1`, `useful = 0`; no allocation on a correct resolve; `uroom` = candidate
  count. All match §1.6.2a §5, pinned by `test_tage_v2_train.py`.
- Checkpoint lifecycle: allocation carries pre-advance raw P + GHR; stage-4
  writes terminal fields only; corrective restores P and re-applies leading
  members + Z; retry restores lookahead ← front; squash repairs both registers
  (§1.6.2a §6/§7) — pinned by `test_tage_v2_checkpoint.py`,
  `test_tage_v2_path_component.py`, `test_tage_v2_ckpt_transport.py`.
- Pipeline kill semantics: flush voids stages 1-3 and the pending accept but
  preserves a same-pass accept issued after the flush; retry drops the killed
  younger window's buffered accept (`test_tage_v2_component.py`,
  `test_tage_v2_transport.py` — the squash/ retry witness tests are strong).
- The resolve trains at the **checkpoint's carried `H_i` image** (I1): the BPU
  assembles `TageCheckpoint(p_path, tage_result.h_i, tag_image)`
  (`bpred_unit_v2_cl.py:3831-3843`) with the carried in-flight image, not a
  re-derived fold — pinned by
  `test_tage_v2_ckpt_transport.py::test_a_resolve_trains_the_tage_at_the_rows_checkpoint_image`.
- Stage boundaries are real: the select consumes the registered stage-2
  snapshot, never a fresh read (`test_tage_v2_reads.py`).

### 3.2 Deviations and defects

**F1 (MEDIUM) — the terminal checkpoint snapshot is written and never read.**
Spec §1.6.2a §3/§5/§7: "the TAGE reads `payload.H_i` for the member's
index/tag **and the terminal fields when the resolving branch is the terminal**";
the provider/alternate counters are read from tables but the *identity* of the
terminal's provider/alternate comes from the snapshot, and S16's recompute
applies to **interior** members only. The model's `train_req` always recomputes
(`_train_req_method` passes `provider=None, alternate=None`,
`tage_v2_cl.py:1135-1144`), so the terminal behaves like an interior member and
the S16 accepted risk (an older resolve's allocation replaces the predict-time
provider; training then applies at the currently-matching table) now also
touches the terminal — a case the spec deliberately excluded. Consequently the
payload fields `provider`, `alternate`, `sat`, `base_pred`, `base_index` are
**dead**: written at finalize, read by nothing (only `p`, `h_i`, `ghr` are
consumed). Root cause is the message shape (G2): `{key, taken, ckpt_idx}` cannot
say "this resolve is the terminal", so the model punted uniformly to recompute.

**F2 (MEDIUM) — `train_req` is widened with `d6_sat`.**
Spec §1.6.2a §5: "delivered as one `train_req {key, taken, ckpt_idx}` … **it does
not widen the train message**"; the shared contract `CPredTrainReqV2`
(`bpu_cpred_ifc_v2.py:260-312`) explicitly rejects a sat field and states D6
"withholds the whole event" at the decision site. The TAGE port is
`train_req(key, taken, ckpt_idx, d6_sat=False)` (`tage_v2_cl.py:1118`) and the
BPU passes the row's `skip` through (`bpred_unit_v2_cl.py:4463`). This is forced
by G3 (the D6 bit for interior members lives in the BB row's `sat_bitmap`, which
the TAGE cannot read), but it contradicts both the spec's port law and the
frozen contract's normative docstring. Pick one owner for the D6 verdict and
align all three documents.

**F3 (MEDIUM, spec conflict resolved unilaterally by the model).**
§3.8 (normative pseudo-code + table): a D6-filtered event issues **no request at
all** — "the request is never issued, so no counter table is addressed". §1.6.2a
§5: "A set bit withholds **only the provider counter write** … the useful update,
both allocations and the base counter **always execute** … the filter saves a
write-buffer slot, not a read." These cannot both hold. The model implements
§3.8 for the gshare/bimodal L2 (`_train_both_tables` returns early,
`bpred_unit_v2_cl.py:4413-4416`) and §1.6.2a for the TAGE (event issued with
`d6_sat`; only the provider counter step withheld, `plan_train`,
`tage_v2_cl.py:533-543`). The choice is defensible (the TAGE must read anyway
for provider/useful), but it must be made normative — see G1.

**F4 (LOW) — an extra withholding conjunct not in the spec.**
`new_p_counter = p_counter if (d6_sat and correct) else counter_step(...)`
(`tage_v2_cl.py:539-543`): withholding additionally requires the *recomputed*
provider to have been correct. §1.6.2a §5 states the withholding unconditionally
on the bit (§3.8's `not ev.mispredict` conjunct is applied upstream at
`bpred_unit_v2_cl.py:4627-4631`). The two differ only when the provider
identity/counter changed between predict and resolve (S16 corner); the model's
behavior (still step a stale-wrong provider) is arguably safer, and
`test_d6_does_not_withhold_on_a_mispredict` pins it — but the spec text does not
authorize it.

**F5 (LOW) — `train_req.rdy()` does not reflect buffer room.**
Spec §1.6.2a §5: "`train_req.rdy()` is true iff all four target banks' 4-entry
buffers have room". The model's `rdy()` is only "no pending train"
(`tage_v2_cl.py:1115-1116`); the room check is inside the method, which returns
False on refusal. The BPU handles the refusal correctly (holds + re-offers,
counters attributed per D5), but a caller that treats "rdy() true ⇒ accepted"
per the spec's wording would misread the interface. Align the spec's rdy law
with the single-pending-slot design (G6).

**F6 (LOW) — `payload.sat` semantic mismatch (and vestigial).**
The checkpoint's `sat` is the stage-3 select's own-direction sample
(`select_slot_reads`: `sat = value==3 if value>=2 else value==0`,
`tage_v2_cl.py:451`), while the D6 decision that actually governs training is
the row's `sat_bitmap`, sampled "in the direction the row takes"
(`sat_in_dir(counter, l1_taken)`, `bpred_unit_v2_cl.py:3404-3407`, merged with
the L1 term at :3889). The two can disagree; the payload field is never read
(F1). Either define `payload.sat` as the row-direction sample and consume it, or
drop it from the payload map.

**F7 (INFO) — `_state_last_consumed_result` never updates in the composed flow.**
The guard against re-delivering a consumed `window_result`
(`tage_v2_cl.py:1101-1113, 1346-1349`) works only when the result is consumed
between ticks (the unit-test style): in the composed flow the call happens in
the BPU's `up_process` (up-once phase), `up_process` clears
`_pending_result_consumed` in the same pass (:1279), and `up_tage` (which runs
first in the next tick) therefore never sees it. Harmless — the hold logic makes
a duplicate impossible (`_next_stage3_result` is only held when *not* consumed)
— but it is a schedule-dependent dead path and its comment overstates its
effect. Simplify or fix the flag lifetime.

**F8 (LOW) — a double-refused train is dropped (counted), not held.**
D5: a refused event "is **never** dropped". If the single per-tid hold slot
(`_next_pending_tage_train`) is occupied and a second event is refused, the
model counts `cpred_l2_train_skid_full` and drops the event
(`bpred_unit_v2_cl.py:4478-4498`). The spec sanctions the counter as a
should-never-fire sizing tripwire, so this is a qualified "never dropped"
(under the sizing assumption), but the spec sentence is absolute and the
overflow behavior is unpinned by tests (T5).

**F9 (INFO) — the pure `checkpoint_alloc`/`PathHistory.checkpoint` helper
derives `h_i = folds(p)`**, against §1.6.2a's "H_i is the carried in-flight
image". The integration does the right thing (F1's analysis, BPU
:3822-3834) and even documents the counterexample ("a type-0 bulk squash leaves
the lookahead stale … so the resolve must name the carried image, not re-derive
it from P"). The helper is only used by tests, which pin the derived behavior —
a trap for future callers. Mark it steady-state-only or remove the derivation.

---

## 4. Spec conformance and spec gaps

Answer to "does the CL match the spec, or is the spec missing statements":
**both** — the CL matches the spec wherever the spec is unambiguous (§3.1), and
the training/checkpoint surfaces are where the spec is silent or
self-contradictory, forcing model-side inventions.

### 4.1 Spec gaps / conflicts to fix (each forces one of F1–F6)

| # | Gap | Forced effect |
|---|---|---|
| **G1** | **D6 contradiction:** §3.8 "request never issued / no table addressed" vs §1.6.2a §5 "withhold only the provider counter write; useful/allocations/base always execute" (also §2.1's "withholds both tables' writes or neither" vs the TAGE exception). | F3 |
| **G2** | No way to express **terminal-ness** on `{key, taken, ckpt_idx}`, yet §5 trains the terminal from its stored snapshot. | F1 |
| **G3** | The D6 bit for interior members lives in the **row's `sat_bitmap`** (§2.1), unreachable by the TAGE; the message carries no sat (and §5 forbids widening). | F2 |
| **G4** | §7's allocation needs a read of the **live pre-advance front** (`P` and its folds); §8's port table lists only `chkpt_ghr_at`/`chkpt_path_at` (payload readers). The model added `checkpoint_image`; the spec should name it. | surface |
| **G5** | §8 lists a **snapshot query** port (`{ckpt_idx, slot} → {provider, alternate, sat, base}`) with no defined consumer; the built design has no such port. Define its caller or delete the row. | surface |
| **G6** | Two readiness laws for one port: §5's "rdy iff all four banks have room" vs §3.8's single pending train slot ("one resolve per cycle"). | F5 |
| **G7** | §5 D6: "withholds only the provider counter write" vs "the base counter always execute" — contradictory when the **base is the provider**. The model chose "base always executes" (pinned by `test_d6_with_a_base_provider_still_steps_the_base`). | F3/F4 |
| **G8** | §4.6 claims "the complete list … any edge not listed does not exist", but §1.6.2a §8 adds `U(up_process) < U(TAGE.up_process)` (and the TAGE has its own `M(<port>) < U(up_process)` edges). The completeness claim is stale. | hygiene |
| **G9** | §5's useful-aging ruling relies on "the 2B plan counts `uroom = 0` on mispredicts" and a long-run saturation measurement; no census section defines a `uroom` counter and the component discards `TrainResult.uroom` (`_train_req_method` returns only accept/refuse). The S17 measurement is not implementable as specified. | T2 |
| **G10** | §4's stage table puts the 12-bit tag compute at stage 3; the model (plausibly the HW) forms tags at stage 1. | H3 |
| **G11** | The write-buffer **same-cell merge** rule (newer supersedes; drain position preserved) is required by the model and by the left-fold law of `counter_step`, but unstated in §1.6.2a. | H2 |
| **G12** | §6's "in-order finalize makes [front at finalize] equal the window's pre-image" is contradicted by the recorded type-0 bulk-squash stale-lookahead case (the model's own comment at `bpred_unit_v2_cl.py:3826-3829`). §7's "H_i is the carried in-flight image" is the authoritative rule; the equality claim should be qualified. | F9 |

### 4.2 Port-surface checklist (§1.6.2a §8 vs `TageV2CL`)

| Spec port | Model | Status |
|---|---|---|
| `window_at {keys[16], count, tag_image, path_mode}` | `window_at(keys, count, image, path_mode)` | match (`tag_image` arrives as the fold image / branch keys) |
| `window_result → {in_flight_id, slots[16], h_i}` | match | OK |
| `finalize_path {keys[k]}` | match | OK |
| `retry_path {}` | match | OK |
| `squash_path {ckpt, leading_keys, z_key}` | match | OK |
| `flush_pipeline {}` | match | OK |
| `train_req {key, taken, ckpt_idx}` | `+ d6_sat` | **widened (F2/G3)** |
| `counter_at {key} → value` | `(key, h_i)` | shape drift (image must be supplied; minor) |
| snapshot query `{ckpt_idx, slot}` | **absent** | G5 |
| `chkpt_ghr_at(idx)` | on the L1 store (`cpred_chkpt_ghr`), not the TAGE | acceptable split; document |
| `chkpt_path_at(idx) → {P, H_i}` | match | OK |
| (unnamed) pre-advance image read | `checkpoint_image` | **model-added (G4)** |

Configuration law is fully enforced: TAGE requires `L2Enable` + `predict_latency
= 4`, single-thread only, 8 tables required (`bpred_unit_v2_cl.py:253-261,
779-790`; `tage_v2_cl.py:863-867`). One nit: `TageV2CL.construct` validates the
table count but not `cfg_table_size`/`cfg_banks` against the §1.6.2a geometry
(1024 / 32) — a non-conforming geometry would elaborate silently.

---

## 5. Test review

### 5.1 Strengths

- Core tests (`test_tage_v2_core.py`) recompute every formula from the spec's
  prose in-file ("a test that calls the DUT's own formula cannot pin the
  formula") — genuinely independent references, including fold/rotate/index/tag
  and the 16-slot conflict-freeness property.
- Training semantics are exhaustively pinned (`test_tage_v2_train.py`):
  counters, useful both directions + saturation, allocation ordering and
  `uroom`, D6 provider-only with the base still stepping, interior recompute
  (S16), atomic refusal leaving no partial state, retry-after-drain.
- Pipeline/timing pinned at the component level (latency-4 arrival, in-order
  results, held-result backpressure, flush/accept same-pass ordering) and at the
  BPU level (checkpoint map shape and terminal-only write, train-at-checkpoint-
  image, hold-and-reoffer, corrective path restore, path stops at terminal,
  accept admissibility incl. the FTQ-full stall term).
- Schedule robustness verified here: 5× randomized-schedule runs all green.

### 5.2 Gaps (mapped to spec §9's own acceptance list)

- **T1 — "the hot-window drain" (§9: "atomic four-write train with refusal held
  and the hot-window drain") is untestable**: H1 means the model has no bank
  arbitration to exercise. The refusal/hold half is tested; the read-deferral
  bubble half does not exist.
- **T2 — "the long-run useful-saturation case and the `uroom = 0` counter"
  (§9 / §5 S17) have no test and no plumbing**: `uroom` exists only in the pure
  `TrainResult` and is discarded by the component; no long-run saturation test
  exists anywhere in the suite (only single-shot `test_uroom_is_zero_when_every_candidate_is_useful`).
- **T3 — the "interior-member provider-overwrite behavior pin (S16's accepted
  risk)"** is only partially covered: `test_an_interior_member_trains_the_current_longest_match`
  pins the recompute, but not the full overwrite-then-recompute sequence §3
  describes (an older resolve's allocation replacing the would-be provider).
- **T4 — the composed due-gate pin is a strict xfail marker**
  (`test_tage_v2_transport.py::test_the_tage_accept_is_due_gated`, xfail reason:
  "belongs to the composed TAGE test (6c.4), not the block harness"). No such
  composed test exists in the model's suite; until it does, the accept-level
  gating is pinned only at the `tage_accept_admissible` unit level. The test
  body also carries a leftover `print("DBG1", ...)` debug line.
- **T5 — F8's double-refusal drop is unpinned** (and cannot be triggered
  without knowing the drain idealization).
- Minor: several tests poke private state (`dut._tables`, `b._state_inflight_*`,
  `b._pending_ftq_full`) — effective as white-box pins but brittle under
  refactor; the harness's default randomized schedule (conftest) is the right
  default and should stay.

---

## 6. Recommendation list (priority order)

1. **H1** — model the per-bank read/write arbitration (or formally idealize it
   in the spec and move the skid/liveness claims out of the model's evidence
   set).
2. **G1/F3** — reconcile D6: state that §3.8's "never issued" governs
   gshare/bimodal and §1.6.2a §5's provider-only withholding governs TAGE (or
   unify), and fix §2.1's "both or neither" sentence accordingly.
3. **F1/G2** — decide the terminal's training identity: either add a
   terminal/interior discriminator to the resolve path and consume the
   checkpoint snapshot, or rule S16-recompute-for-all normative and delete the
   now-dead terminal fields from the 568-b payload (and §3's "the terminal
   fields when the resolving branch is the terminal" sentence).
4. **F2/G3** — give the D6 verdict a single owner: either keep `d6_sat` on the
   TAGE port (and amend §1.6.2a §5 + `CPredTrainReqV2`) or move the verdict into
   a payload field the TAGE can read.
5. **G4/G5/G6** — repair the §8 port table (name `checkpoint_image`; define or
   delete the snapshot query; reconcile the rdy law).
6. **T2/G9** — plumb the `uroom = 0` census and add the long-run
   useful-saturation test before relying on the S17 "no adaptive reset" ruling.
7. **T3/T4/T5** — add the S16 overwrite pin, the composed due-gate pin (or
   retire the xfail), and the double-refusal pin; drop the `DBG1` print.
8. **H2/G11, H3/G10, G7, G8, G12, F9** — editorial/spec hygiene fixes listed
   above.

## 7. Files reviewed

- `pymtl3/o3/tage_v2_cl.py` (full, 1381 lines)
- `pymtl3/o3/bpred_unit_v2_cl.py` (TAGE-related paths: construct/wiring
  :230-860, accept gate :2122-2203, vet/finalize :3200-3500 & :3780-3965,
  train/resolve :4326-4660, accept issue/flush :5367-5410, constraints
  :5859-5905)
- `pymtl3/o3/interfaces/bpu_cpred_ifc_v2.py` (full)
- Tests: `test_tage_v2_{core,tables,select,reads,train,component,path_component,checkpoint,ckpt_transport,transport}.py`
  (full), `test_bpu_v6_cpred_l2.py`, `test_bpu_v5_l2_access.py`,
  `test_bpu_v2_l2_config.py`, `test_bpu_v8c_sat_shadow.py`,
  `test_bpu_v8d_train_filter.py`, `test_bpu_v2_resolve_train.py` (headers and
  fixtures), plus the BPredUnitV2 suite as a whole (run).
- Spec: `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` §0, §1.6.2/§1.6.2a,
  §1.8, §2.1, §3.8, §3.9, §4, §7/§9 (read in full for these sections).
