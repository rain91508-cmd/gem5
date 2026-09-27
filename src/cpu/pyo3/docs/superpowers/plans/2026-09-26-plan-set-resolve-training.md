# Plan-set: Resolve-Time Training (Step 1 of the L1/L2 BPU)

Date: 2026-09-26. Status: **authorized for implementation.**
Grill: this session, 11 rulings, recorded below.
Successor: `2026-09-24-plan-set-ci-regressions.md` (closed).
Predecessor scope note: this is **Step 1 of two**. Step 2 is ADR-0021's L1/L2
multi-cycle predictor and is NOT in this plan.

## 0. Why this plan exists

The v2 frontend trains its predictors on **mispredictions only**. The sole
reachable cPred write site is `_do_squash` step 1
(`o3/bpred_unit_v2_cl.py:1712-1745`, `squashed=1`); the commit arm at
`:1555-1566` is structurally dead (`SUPPORTED_TRAIN_MODES = ("squash",)` at
`:131` raises at construct otherwise, and its payload fields have no producer
on the frozen `BPUUpdateReq`). A correctly predicted branch therefore produces
**no event at all**, so a counter can never *strengthen*: it moves only when
the predictor was wrong.

For gshare that is survivable. For TAGE it is fatal — provider-counter and
useful-bit strengthening is precisely the correct-but-disagreed case
(ADR-0021 §9 makes `cPred-L2 = TAGE`). This plan moves training to the branch
resolution event so that ADR-0021 has a substrate to sit on.

Two spec claims this plan supersedes:

- `BPredUnit_CL_v2_Block_Spec.md:579` — "commit mode is required for TAGE
  (per-member path bits live only on the branch event)". The path-bit premise
  is false (§1.4 below) and the direction premise was already false: `:577`
  says members train at resolve "including leading members", but the code
  folds leading members into the **history** (`_kcnt_of`/`_gprime_of`,
  `:1748-1755`) and writes **no counter** for any of them.
- ADR-0021 §4's "one stored image serves both predictors' training" — false for
  a path-history TAGE. Corrected by ADR-0048 (two-history rule), which is a
  Step-2 dependency, not Step-1 work.

## 1. Rulings (the grill record)

| # | Ruling | Consequence |
|---|---|---|
| R1 | Training happens at **branch resolution**, not retirement. A correct prediction trains; a mispredict additionally squashes and may install. | The event is new; the corrective's training step dies. |
| R2 | **Single writer.** The resolve event owns all cPred counter writes; `_do_squash` step 1 is deleted. | No dedup mechanism needed; the two events are disjoint by construction. |
| R3 | **Carrier = the existing chain** WriteBack → IEW → Commit → backward bus → BAC → BPU. No new block-to-block edge. | Resolve and its corrective share a carrier, so their relative order is fixed by construction. Preserves ADR-0004 (BAC's bus merged into the backward control bus). |
| R4 | **Assembler = Commit**, joining the ROB by **direct `rob_idx` array indexing** (NOT `rob_find`, which is seqnum-keyed and searches). | Backward bus grows; `fu_complete_ifc`/FUPool/Dispatch stay untouched. `rob_idx` already reaches IEW from WB (`iew_cl.py:170-182`). Validity uses the ADR-0009 `(rob_idx, gen)` tag (§5 risk 3). |
| R5 | **Training set = BTB-resident after the event.** Predict-time members train (both directions); a BTB-miss resolving taken trains because it is the install event; a BTB-miss resolving NT trains nothing. | One law covering three cases. The NT exclusion is a *BTB-allocation* fact that happens to coincide, because `pred_target = PC+4` for a predicted-not-taken (`fu_pool_cl.py:1315-1323`). |
| R6 | **All predictor *training* writes move to the resolve**: the cPred counter and the §3.5 BTB install. **Re-application stays** with the corrective: RAS push/pop (step 6, `:1820`) and `iPred correct` (step 7, `:1842-1856`), plus anchor check, truncation and `set_ghr`. | Steps 6-7 must run *after* step 5's truncation to place their checkpoint immediately after the anchor (§2.4/R12). Only the cPred counter and the install are training. |
| R7 | **§3.5 moves wholesale** to the resolve event. Condition 2's subject is rewritten; conditions 1, 3-6 keep their wording. `cfg_update_btb_at_squash` is renamed. | ADR-0021 §1's "every training event always allocates in L2" stays a one-event sentence. |
| R8 | **Condition 5b stays as landed.** A resident DirectCond emits no install; wrong-target repair remains Decode Case 2's job. | Consequence (b) keeps its documented, accepted, unreachable-by-construction status. Re-argued and re-affirmed here (see §5 risk 4). |
| R9 | **Decode keeps install authority, never trains.** Double-install is impossible because §3.6 reuses the slot in place. | Install-set claim verified: §3.5's allocation arms (conditions 2, 3) are both "resolved taken after a not-taken prediction", hence always mispredicts, hence already had a corrective. Moving them is timing-only. |
| R10 | **A resolve naming a dead/unreachable row raises**, in BAC, via the same `_anchor_or_fail` as a corrective. | Every legitimate row-death path is filtered upstream (`write_back_cl.py:560-595` pre-scan; `:586-589` squash-boundary). A raise is a bug report, not a nuisance. |
| R11 | **cPred counter table = 1R1W, read-first.** A same-cycle read+write to the same index gives the predict the OLD value; counted, never asserted. | BTB and iPred keep current behaviour (their writes are already once-per-mispredict). |
| R12 | **Acceptance gate = counter-saturation pin + train census with a sever-it non-vacuity proof.** Mispredict rate is reported, never a pass condition. | Necessary because no correctness test can see this change (see §6). |

Asserted, not asked (veto surface for review):

- A1 `train_req` loses its checkpoint-release side effect
  (`gshare_v2_cl.py:262-264` gates `chkpt_release_head` on `not req.squashed`);
  a correct resolve trains with `squashed=0` and would free the **list head**,
  which at that moment is some other row's. Release exists independently at
  `bpred_unit_v2_cl.py:2096` → `cpred_train_release_head` →
  `chkpt_release_head` (`gshare_v2_cl.py:152-153`). Once every train is a
  resolve train, `squashed` is constant and is deleted.
- A2 Only **conditional-class** branches write counters: `:57-61` "an
  always-taken class is forced 1 regardless of what its counter says", so a
  counter written for `DirectUncond`/`CallDirect`/`Return` is unreadable.
- A3 One resolve per cycle (`IssueWidth_Branch = 1`, `params.py:220`): single
  pending slot, no vector, no new backpressure surface.
- A4 A resolve mutates **no history**. The FT's speculative advance happened at
  predict; the corrective repairs it.
- A5 Faulting/trapping branches emit no resolve — `fu_pool_cl.py:1342` already
  gates the whole mispredict computation on `and not bundle.fault_detect`.
- A6 Interior members need no new index machinery: `gshare_v2_cl.py:198-206`
  reads `ghr = s._state_ghr[tid]` once and derives every member's index from
  that one image, so `row.ckpt_idx` + `_last2byte_key(pc, size)` reproduces any
  member's predict-time index. This is the load-bearing check for R5.

## 2. The event

```
BranchResolve = {
  valid, tid, rob_idx, gen,             # identity: ADR-0009 tag, NOT seqnum
  pc, inst_size, branch_type,
  is_call, is_uncond,
  taken, target,                        # the RESOLVED outcome, not predicted
  bb_idx,                               # the row that predicted it
  mispredict                            # selects squash+reapply, not training
}
```

Identity follows **ADR-0009**: a tag is `(rob_idx, 2-bit window-generation)`,
because "bare mod-M rob_idx distance is unsound", and seqnum columns are
**diagnostic payload only**. This plan therefore reads no seqnum anywhere; the
in-flight seqnum-removal program (`plan-set
2026-09-25-plan-set-seqnum-p6-p8-feasibility.md`, P2/P4/P5/P6/P8 landed as ADR
0008/0009) ends at "zero seqnum reads", and re-introducing one here would undo
that in a place no test covers.

No `pred_taken`/`pred_target`: the BPU holds the prediction in the row, and
putting a second copy on the wire would create the `pred == 0` sentinel
ambiguity that ADR-0042/0047 exist to prevent. No correctness bit is needed for
*training* under R5 either — residency answers it — but `mispredict` rides along
because it is what additionally triggers the corrective (R2).

Ordering law, one sentence, load-bearing: **within a cycle, the resolve is
processed before the corrective**, and the corrective never re-trains (R2).
Resolve-before-squash keeps the image alive at training, is architecturally
faithful (a predictor that trains only when wrong cannot strengthen a
correct-but-weak prediction), and is what makes R10's raise meaningful: it
catches a resolve arriving *after* a flush, which is a bug rather than a race.

## 3. Predicate (R5+R7+R8, stated once)

At the resolve, against row `R = rows[event.bb_idx]` and `off = (pc -
R.ft_wbase) >> 1`:

```
resident_now = (window(pc) == R.ft_wbase) and ((R.ft_bitmap >> off) & 1)
install_arms = resolved_taken and not (class DirectCond and resident_now)  # §3.5 1-5b
trains_cpred = conditional_class(pc) and (resident_now or install_arms)    # R5 + A2
```

`resident_now` is the same primitive as landed condition 5b
(`_btb_resident`, window-compare **before** the bit test, because
`_member_ft_off` clamps an out-of-window PC to offset 0 and would read a
different branch's bit). It is reused, not re-derived.

## 4. Files to change

### 4.1 Spec (do first; it is the implementers' contract)

| File | Change |
|---|---|
| `docs/superpowers/o3_core/adr/0048-resolve-time-training.md` | **NEW.** Status Accepted. Context = §0. Decision = §1-§3. Amendment to ADR-0021 §4 (two-history rule) and to `BPredUnit v2:577-579`. Consequences: the acceptance-gate argument (§6) and the pollution tolerance (§5 risk 2). |
| `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` | New §3.x "resolve()" (event, predicate, 1R1W budget, raise). §3.3: delete the commit train arm, event becomes release-only. §3.4-1: delete the train step; steps 6-7 stay. §3.5: subject of condition 2 → resolve; keep 1, 3-6 verbatim; 5b unchanged. §7: delete `cfg_cpred_train_mode`; rename `updateBTBAtSquash`. §8: interface map gains the resolve port. Strike `:577-579`. |
| `docs/block_spec_cl/BAC_CL_v2_Block_Spec.md` | §1.4 request list + §3.2 priority chain: resolve leg, its place ahead of the corrective, and `_anchor_or_fail` reuse for it. |
| `docs/block_spec_cl/Frontend_Block_Spec.md` | BAC↔BPU event table: resolve row; BPU↔cPred: 1R1W read-first. |
| `docs/block_spec_cl/Decode_Block_Spec.md` | Record that Decode retains **install** authority and trains nothing (R9). |
| `docs/superpowers/o3_core/adr/0021-multi-cycle-bpu-l1-l2-btb.md` | §4 amendment note pointing at ADR-0048. No design change. |
| `docs/status.md`, `docs/session_log.md` | Current Focus entry + narrative. |

### 4.2 Model

| File | Change |
|---|---|
| `o3/interfaces/backward_ctrl_ifc.py`, `o3/interfaces/bac_ctrl_ifc.py` | New `BranchResolve` record + a per-tid slot on the backward bus and on `BACBackwardCtrlBus`, with `to_dict`/`from_dict`. Both dataclasses and the `frontend_cl.py` copy line, as with every prior bus field. |
| `o3/commit_cl.py` | Detect a branch completion each cycle; join the ROB by **direct `rob_idx` indexing**, validating the ADR-0009 `(rob_idx, gen)` tag; publish the resolve. Suppress publication in a cycle where it publishes a squash (squash and resolve are born in the same block, so there is no cross-block in-flight window). |
| `o3/iew_cl.py` | Report branch completions to Commit — including the non-mispredicting ones — via the existing per-cycle request. Today `up_mispredict` (`:1064-1124`) publishes only mispredicts, and the WB handler already keeps `rob_idx` (`:170-182`). |
| `o3/bac_v2_cl.py` | New leg: validate the anchor through `_anchor_or_fail`, then call `s.resolve_req` ahead of the corrective. Buffer it separately from the depth-1 `_state_pending_squash`. |
| `o3/bpred_unit_v2_cl.py` | `_do_resolve`: predicate (§3), counter write, §3.5 install. Delete step 1 training (`:1712-1745`), the commit arm (`:1555-1566`), its `_ev_*` helpers, the mode gate (`:131,:171,:182-193`), the stale `:1545-1554` gap comment and the `:1713-1737` prose (already falsified by the ruling 2026-09-23 PART 1 change). Add the resolve port, constraints, the census and collision counters. Keep steps 2-7. |
| `o3/gshare_v2_cl.py`, `o3/bimodal_v2_cl.py`, `o3/interfaces/bpu_cpred_ifc_v2.py` | `CPredTrainReqV2{key, taken, squashed, ckpt_idx}` (`:81`) loses `squashed`; drop the `not req.squashed` release arm (`gshare_v2_cl.py:262-264`). |
| `o3/params.py` | Rename the BTB-install knob; drop the train-mode param. |

### 4.3 Explicitly NOT touched (Step 2)

`btb_v2_cl.py` internals, the L2 array, the lookahead pipeline, finalize/retry,
deferred allocation, `bpu_predict_req_ready`/Busy (v2 §9 deleted them), iPred and
RAS **semantics**, TAGE, and the v1 `CPredTrainReq` (`bpu_cpred_ifc.py:107`)
residue — v2 uses `CPredTrainReqV2`, so those three fields are a separate
deletion, not this change.

## 5. Risks

1. **Constraint cycles.** A second BPU event method plus a BAC caller port is
   the shape that produced Traps #14/#16/#17. Mitigation: add the resolve to the
   existing `up_bpu_comb` as a **branch, not a second `@update_once`**, so
   predict/resolve/corrective/commit stay one sequential chain and only BAC
   grows a leg. If a cycle survives, it is a **plan gap to report**, not a hint
   to reorder phases.
2. **Wrong-path training.** Training before the corrective is a strict increase
   over the present "only a flushed branch trains". Accepted in the grill; needs
   its own counter so "training got worse" and "training got polluted" stay
   separable in the census.
3. **`rob_idx` validity — and it needs a NEW O(1) `rob_peek`.** `rob_find` is
   rejected on **cost, not keying**: P8 already re-keyed it to `rob_idx`
   (`rob_cl.py:810-812`, "req.seqnum stays a diagnostic payload"), but it walks
   `for i in range(rob_size)` from the head — an O(ROBSize) scan per resolve at
   branch rate, where today only the rare corrective lookup pays it. Adopted:
   `_phys_index(tid, rob_idx)` (the mapping already exists, `rob_cl.py:2621`)
   plus the free self-check `entry.rob_idx == rob_idx`, since the identity is a
   stored field. Full soundness across a wrap comes from the 2-bit window
   generation the ROB already exports (`:773`, `resp.gen_per_thread`).
   My first draft said "raise when the found seqnum differs" — **withdrawn
   twice over**: it would reinstate a dependency P8 deletes, and P8 had already
   moved the key off seqnum anyway. The gap between completion and publish is
   ~1 cycle, but the squash path is same-cycle, so the window is real.
4. **R8 was re-argued and re-affirmed.** The mispredict bit (`branch_mispredict
   = actual_target != pred_target`, `fu_pool_cl.py:1342-1348`, with
   `pred_target` stamped at `dispatch_cl.py:486`) is now on the resolve event,
   so it *could* replace 5b's row derivation and would close consequence (b).
   Rejected again: after §3.6's in-place slot reuse a resident record's target
   is correct by construction, so the arm would add per-resolve traffic to fix
   a case that cannot occur. Revisit only if a run shows a DirectCond
   re-mispredicting with a stable, non-evicting window.
5. **Install-set claim.** "Moving §3.5 changes only timing" was derived from the
   conditions, not measured. Pin it: the census must show install counts equal
   before/after the move, with only the issue cycle shifted.

## 6. Acceptance gate (R12)

Correctness suites are **structurally blind** to this change — training never
redirects control flow, so `rv64ui-p-*` passes identically whether the resolve
arm exists. That is the same shape as the `dec_bpu_btb_miss` defect (field with
no producer, arm with no test, both green).

1. **Value pin (non-vacuous by construction).** A directed loop with a stably
   taken conditional; assert `counter_at(index)` reaches the saturating maximum
   (`gshare_v2_cl.py:549` caps at 3, taken threshold `>= 2` at `:206`). This is
   unsatisfiable under mispredict-only training, so it cannot pass without the
   mechanism.
2. **Census + sever-it proof.** `resolve_train_count`, plus §6's assertion-A
   non-vacuity rule: severing the resolve arm must drive it to 0 while every
   other suite stays green.
3. **Predicate coverage.** Direct tests for all three arms: resident member
   trains both directions; BTB-miss resolving taken trains; BTB-miss resolving
   NT trains nothing and installs nothing.
4. **Ordering pins.** Same-cycle resolve + corrective → train then restore, one
   write; resolve naming a dead row → raise; stale `(rob_idx, gen)` tag → raise.
5. **Reported, never gated:** mispredicts-per-branch and FT/cycle on the
   branch-dense microbench; install-count equality (risk 5); pollution count.
6. Suites: `BPredUnitV2`, `BACV2`, `Commit`, `IEW`, `Fetch`, `Decode`,
   `Testbench` — **per-directory** (Trap #30), and every consumer of a changed
   interface, not merely every file edited. No broad `-v-` run locally; the
   remote farm owns the ISA set.

## 8. PART 2 — completing the producer chain (analysis 2026-09-26)

Steps 1-2 of §7 are **done**: the record exists, and the BPU's `_do_resolve` +
deletions landed (BPredUnitV2 223 pass / 22 expected re-points). Step 2 also
**created a defect if left here**: both surviving call sites of
`cpred_train_req` (`:1516`) and `_do_btb_install` (`:1531`) live inside
`_do_resolve`, and nothing outside the BPU references `resolve_req` — so today
the model writes **no counters and installs no BTB records at all**. That is not
"weaker training", it is a forward-progress risk: a taken branch that misses the
BTB re-mispredicts every pass with no path to admission. **Nothing runs an ELF
until P2.6's census gate reads non-zero.**

### 8.1 Who holds what (verified this pass)

| Data | Holder | Evidence |
|---|---|---|
| `branch_taken`, `actual_target`, `branch_mispredict`, `squashed`, `rob_idx`, `tid` | the completion bundle | `interfaces/fu_complete_ifc.py:171-190`. **No `pc`, no `inst_size`, no `branch_type`** |
| the *gate* that discards correct resolutions | WriteBack | `write_back_cl.py:760 if bundle.branch_mispredict: _invoke_mispredict_handler(...)` |
| `rob_idx` already reaching IEW | IEW's WB handler | `iew_cl.py:170-182` ("buffers the branch's rob_idx … so the commit-side recovery matches on rob_idx") |
| the outcome's wire slots | `iew_to_commit` | `ic_next_pc = actual_target`, `ic_branch_taken` (`:1121-1125`); `IEWCommitMispredictInst` has `pc`/`pred_pc` but IEW fills them with **0** |
| `pc`, `inst_size`, `bb_idx`, `branch_type`, `is_uncond`, `rob_idx` | ROB entry, via `ROBHeadInst` | `interfaces/commit_rob_ifc.py:522-553`. **No `branch_taken`/`actual_target`** — so the outcome must come from IEW and the statics from the ROB. `bb_idx` is `Optional[int]` |
| the window generation | ROB → Commit already | `rob_cl.py:773` `resp.gen_per_thread[t]`, from `_state_ckpt_gen` |
| O(1) index mapping | ROB | `_phys_index(tid, ptr)` at `rob_cl.py:2621`; `entry.rob_idx` is a stored field, so the self-check is free |
| `is_call` | **nowhere** | absent from `ROBHeadInst` and the bundle → derive `branch_type ∈ {CallDirect, CallIndirect}` at the assembler, do not add a field |

Consequence: the resolve is genuinely a **two-source record** — outcome from the
backend, statics + anchor from the ROB — which is exactly what ruling R4
predicted, and why `rob_peek` is new work rather than an existing accessor.

### 8.2 Steps, each with its own gate

**P2.1 — ROB: add `rob_peek`.** O(1): `phys = _phys_index(tid, rob_idx % max_e)`,
read the entry, fill a `ROBHeadInst`, return `{found, gen}` where
`found = entry.valid ∧ entry.rob_idx == rob_idx`. Do **not** reuse `rob_find`
(§5 risk 3). Callee-comb, always ready, no state write.
*Gate:* `ROB` suite green; a new test proves a peek of a live slot returns that
entry's `pc`/`bb_idx` and that a recycled slot returns `found=False`.

**P2.2 — WriteBack: stop discarding correct resolutions.** At `:760`, report
**every** branch completion whose bundle is not `squashed`, as a distinct
`_wb_resolve_handler(...)` call carrying `{tid, rob_idx, taken, target,
mispredict}`. Keep the mispredict handler exactly as is — the corrective's route
does not change (R3), and the pre-scan at `:560-595` remains the wrong-path
filter.
*Gate:* `IEW` + `WriteBack` suites green; the new handler fires for a correct
branch in a directed test.

**P2.3 — IEW: carry the resolve, not just the squash.** Buffer
`pending_resolve[tid] = (tid, rob_idx, taken, target, mispredict)` and publish a
new per-tid `ic_resolve_valid/ic_resolve_rob_idx/ic_resolve_taken/ic_resolve_target/
ic_resolve_mispredict` on `iew_to_commit` (`interfaces/iew_commit_ifc.py:69-84`),
**independent of `ic_squash`** — the mispredict case sets both.
*Gate:* `IEW` suite green + a test that a correct branch publishes a resolve with
`ic_squash` false.

**P2.4 — Commit: assemble, validate, publish.** Where the `rob_resp` is already
in hand (`:994-1032`'s block scope), call `rob_peek`, check
`entry.rob_idx == rob_idx` and the gen against `gen_per_thread[tid]`, fill the
STATIC half of `BranchResolve` (`pc`, `inst_size` converted to the 0/1 enum at
this single producer, `branch_type`, `is_uncond`, `bb_idx`; derive `is_call` from
`branch_type`, do not add a field), and set `commit_info[tid].resolve`.
**CORRECTED suppression rule** (found while implementing P2.3, and it invalidates
this section's first draft): do NOT suppress a resolve merely because this cycle
publishes a squash. A mispredicting branch fires **both** WB handlers from the
same completion scan, so its resolve arrives riding its own squash message — and
suppressing there means **mispredicting branches never train**, which is the same
hole ADR-0048 exists to close, merely inverted. The rule is instead: suppress a
resolve only when the squash belongs to a DIFFERENT, older instruction (the
resolve's branch is then being flushed and will never retire) or to a **trap**,
which has no branch record and flushes everything younger. P2.3 already
guarantees the mispredict case shares one message, so the comparison is
`resolve.rob_idx == squash.rob_idx` — both keys already exist on the request.
*Gate:* `Commit` suite green; a test for each suppression case, and one proving
a mispredicting branch still publishes both its train and its corrective.

**P2.5 — BAC: the leg that feeds the BPU.** Add `s.resolve_req = CallerIfcCL()`
beside `:246-247`, wire it in `frontend_cl.py`, and in `_check_signals_and_update`
per tid, **before** the P1 squash handling:
`resolve = ci.resolve`; if present → `_anchor_or_fail(resolve.bc_resolve_bb_idx,
"resolve")` then `s.resolve_req(resolve)`. It must run even when
`_next_bacStatus == Squashing`: **training is not a redirect**, so unlike the
squash it must never be deferred or dropped by backpressure — if
`resolve_req.rdy()` is False, that is a stall condition to report, not to
silently swallow.
*Gate:* `BACV2` suite green; a test that a resolve is delivered on a cycle that
also carries a squash, and that a dead-row resolve raises with the message
naming "resolve".

**P2.6 — the census gate (do this before re-pointing any test).** Drive
`rv64ui-p-add` and read `resolve_train_count` / `resolve_install_count`.
Zero means the chain is broken at some step in P2.1-2.5 and **no block suite is
allowed to be the evidence** — the whole point of ADR-0048 §8 is that
correctness suites cannot see training. Non-zero, then the §6 saturation pin.

**P2.7 — re-point the 22, delete the mode-gate pair.** `test_bpu_v2_btb_install.py`
(install tests: drive `resolve_req` instead of `squash_req`) and
`test_bpred_unit_v2_cl.py::TestL5CorrectiveTrain` (same move). Per §6,
`test_squash_mode_does_not_train_on_a_non_squashed_event` and
`test_commit_mode_does_not_train_on_a_squashed_event` are **deleted, not
inverted**.

**P2.8 — finish the deletions.** Remove `CPredTrainReqV2.squashed`
(`interfaces/bpu_cpred_ifc_v2.py:81`) and bimodal's arm-dependence
(`bimodal_v2_cl.py:185`, `:417`) — with train no longer releasing, bimodal's
"corrective" arm must also issue **no** `squash_to`, since the BPU owns
truncation; train becomes counter-write-only in both cPreds. Then
`cfg_cpred_train_mode` / `SUPPORTED_TRAIN_MODES` (BPU `:131`, `:171`,
`:182-193`, and the `frontend_cl.py`/`bac_v2_cl.py` pass-throughs) and
`updateBTBAtSquash` → `updateBTBAtResolve`.

### 8.3 Risks specific to Part 2

1. **A second stall path.** `resolve_req.rdy()` going False is new backpressure
   on an event that must never be lost (unlike an install, which §3.5 says may
   be abandoned). If depth-1-per-tid is insufficient at branch rate, that is a
   plan gap to bring back, not something to absorb by dropping.
2. **Same-cycle resolve + squash ordering.** P2.5 puts the resolve first, and the
   BPU drains it first (`:2347`). If a `UpblkCyclicError` appears across
   BAC↔BPU, the fix is **not** a second `@update_once` in the BPU (§4.6).
3. **`bb_idx` is `Optional[int]` in `ROBHeadInst`.** A `None` from the peek must
   reach `_anchor_or_fail` and raise there, not be coerced to 0 — 0 is a legal
   row index and the coercion is the exact defect class the anchor law removed.
4. **Commit's publish cycle is the resolve's birth, not the branch's commit.**
   Add the ADR-0048 §1 ordering instrument: count resolves published for entries
   still un-retired, and assert the count equals the resolves published. If a
   resolve ever rides the retire path instead, this catches the silent
   regression to commit-time training.
