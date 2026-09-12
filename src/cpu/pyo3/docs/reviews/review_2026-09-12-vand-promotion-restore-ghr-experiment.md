# Round-3 experiment: the promotion path's restore GHR (2026-09-12)

**Status: diagnosis CONFIRMED by a controlled experiment. The experiment is deliberately NOT
shippable; the shippable fix needs an interface decision (see §5).**

## 1. What was wrong (measured, not inferred)

For the dominant residual branch `0xffffffffffe02494` (`handle_fault`'s loop-closing `bne`,
278 predictions / 127 squashes):

- **127/127 corrective squashes look up a hist row whose `pc` is NOT this branch.** The squash's
  `bpu_squash_bb_idx` does not name the branch's own predict-time row.
- **126/127 of those rows are invalid** (`valid=False`, `condBbIdx=-1`), so `_do_squash` takes the
  **ADR-0023 resolve-time promotion** path and creates a fresh row with `condBbIdx = -1`.
- With no checkpoint of its own, the promotion restores the GHR from **`s.cpred_curr_ghr(tid)`**
  (`bpred_unit_cl.py`, the `if entry["condBbIdx"] < 0:` arm) — the *live* running GHR at squash
  time, which has nothing to do with the history context the branch was read in.
- Consequence: **train GHR = read GHR >> 1** (one advance behind), so the counter trained is not the
  counter read. Measured, the four entries the branch actually reads (**238, 1762, 1889, 2270**) are
  read 175 times and trained **zero** times, while three *other* entries (**2841, 1793, 2079**)
  absorb 121/127 trains and are already saturated at 3.

This is exactly the contradiction flagged in round 1 and then deprioritised: ADR-0023's own
*Consumer audit* says the promotion restore must read the row's **stored checkpoint**; the code reads
the live register. On this branch the promotion path is not a corner case — it is **126/127** of the
trains.

## 2. The experiment

`sa-vand-r3-experiment.py` (env-gated, `--strip`): remember at predict time the GHR each branch read
with (module-level dict keyed by `(tid, pc)`), and at the promotion restore use that remembered value
instead of the live GHR. `PYO3_VAND_R3=1` enables it, `=0` keeps the legacy live-GHR restore.

## 3. Result (det=1, seed=42, `rv64ui-v-and`, `--max-cycles 200000`)

| tree | cycles | `all_squashes` | `cpred_mispred_squash` | `cpred_btb_miss_redirect` |
|---|---|---|---|---|
| pre-regression baseline `12a023909b` | **19901** | 412 | 549 | — |
| landed ADR-0042 (current canonical) | 20874 | 367 | 130 | 283 |
| **+ experiment (R3=1)** | **19995** | **334** | **92** | **247** |
| + experiment disabled (R3=0, control) | **20874** | 367 | 130 | 283 |

The control reproduces 20874 **exactly**, so the injection is inert and the 20874 → 19995 delta comes
only from the mechanism. 19995 is within **0.5 %** of the pre-regression baseline — i.e. this single
wrong value accounts for essentially the whole residual gap, and with fewer squashes than the
pre-regression tree (334 vs 412).

## 3b. NEGATIVE result: it cannot simply be read back out of the hist row / checkpoint

The obvious alternative to carrying new state — "the value is already in the checkpoint, just read it
at squash time" — was implemented and measured (`sa-vand-r3b-fix.py`, `PYO3_VAND_R3B=1`): on the
promotion path, restore from **`s.hist_tail(tid)`'s row's checkpoint**
(`s.cpred_chkpt_ghr(tid, cur_entry["condBbIdx"])`) instead of the live register, falling back to the
live GHR when that row is missing/invalid/`condBbIdx < 0`. This is exactly what ADR-0023's
*Consumer audit* ("read directly from the current BB row's checkpoint") prescribes, needs no new
state and no interface change.

**Measured: 20871 cycles / 367 squashes — indistinguishable from the 20874 baseline.** So the
fallback is effectively always taken: at the moment of the corrective squash, the current BB row is
*also* not usable (the same invalid/released row the squash already failed on).

**Consequence — this is the important part:** the read GHR genuinely does not survive to the point
where it is needed. It is in the checkpoint at predict time, and it is gone by squash time — the row
has been released in between. That rules out option 3 of §5 as a *local* fix, and it is why the
shippable fix must either (a) carry the value with the instruction, or (b) stop the row from being
released before the branch resolves. Carrying it is redundant state only in appearance: at the moment
of use, the checkpoint copy no longer exists.

## 4. Why the experiment is not the fix

It keeps a module-level `dict` keyed by `(tid, pc)` that survives across cycles. That is not
implementable in a cycle-level model: it is unbounded global state with no reset on squash/thread
switch, and it silently aliases if two in-flight instances of the same PC coexist. It is valid
**evidence**, not a design.

## 4b. Why the row is unreachable: the squash looks up the WRONG row index

`sa-vand-life-probe.py` (`PYO3_VAND_LIFE=1`) logs the row lifecycle (`PR` = row given at predict,
`BS` = `_bulk_squash_to`, `SQ` = row the corrective squash looks up). Two measurements kill the
"an earlier squash released it" hypothesis:

| measurement | result |
|---|---|
| `_bulk_squash_to` between the branch's predict and its squash | **0 in 127/127** |
| squash `bb_idx` == the row the branch was given at predict | **0 in 127/127 (always different)** |

Sample (`PR` what it was given → `SQ` what was looked up):
`37→0`, `0→34`, `50→0`, `34→47`, `47→37`, `50→47`, `37→49`, `49→34`.

**So nothing released the row — the squash simply never asks for it.** It arrives with a different
`bb_idx` (very often **0**), finds a row that is invalid, and therefore takes the promotion path.

The likely source is `bac_cl.py:920`:
```python
bpu_hist_valid = branch_found and pred_resp is not None and pred_resp.bpu_predict_resp_valid
bb_idx = pred_resp.bpu_predict_bb_idx if bpu_hist_valid else 0
```
i.e. **0 is a sentinel for "no history"** (it is also the value used when the predict response is
invalid — `_complete_prediction` returns `bpu_predict_resp_valid=False` when the hist free list is
exhausted). The other squash emitters use `tick_req.bc_bb_idx[tid]`, i.e. whatever the backend bus
carries. Either way the index handed to `_do_squash` is not the branch's own row.

**Consequence:** this rehabilitates "fix the bb_idx plumbing" as the correct *local* fix — but the
fix is not "reconstruct the GHR from the checkpoint" (§3b shows that fails); it is **"make the squash
receive the branch's own row index"** (or stop collapsing it to the sentinel 0). That is a
`bac_cl.py` / FTQ / backward-bus question, still an interface-level change, but far smaller than
carrying a 20-bit GHR with every instruction.

## 4c. The checkpoint is NOT released — and yet reading it still does not help

`sa-vand-scan-probe.py` (`PYO3_VAND_SCAN=1`) scans the whole hist buffer at each corrective squash and
reports whether the branch's **own** row (same `pc`, `valid`, `condBbIdx >= 0`) is still present.

| measurement | result |
|---|---|
| this branch's squashes where its own row is **still alive and valid** | **84 / 127** |
| across all branches: asked-row invalid **and** a live own row exists | 86 / 191 (45 %), and **86/86 of those have `condBbIdx >= 0`** |

**So the checkpoint was never released.** The value is sitting in a live row's checkpoint; the squash
just asks for a different `bb_idx` and never reads it.

That suggested the obvious fix — at the promotion restore, look up the branch's own row and take the
GHR from *its* checkpoint (`sa-vand-r3c-fix.py`, `PYO3_VAND_R3C=1`; O(depth) scan, only a probe).
**Measured: 20874 cycles / 367 squashes — bit-identical to the baseline.** Reading the still-live row
does not recover the value.

Why: matching the row by **`pc`** picks the wrong *dynamic instance*. This branch executes 278 times
and several instances of the same `pc` can be live at once, each with its own history context; the
first match is not necessarily the one being squashed. Its checkpoint therefore holds a value that
coincides with the live GHR, making the change a no-op.

**This closes the question of "can it be re-derived":** neither the current BB row (§3b) nor the
branch's own row found by PC (§4c) yields the value the branch was read with. It has to be tied to
**the instruction instance** — captured at that instance's own predict and carried to its own squash.
The R3 experiment (§3) did exactly that (keyed by `(tid, pc)`, which works because the squash follows
its predict closely) and recovered 20874 → 19995.

## 4d. THE FIX (architect's diagnosis): the promotion must allocate R_{n+1}

ADR-0023 point 4 requires the resolve-time promotion to **create R_{n+1}** just like the predict path
does: a promoted *conditional* branch is still a conditional branch, so its target row must carry a
real checkpoint `(BB-start GHR << 1) | own_resolved`. The predict path does exactly this
(`bpred_unit_cl.py:1218-1256`: E keeps R_n's `condBbIdx` as its own BB-start and allocates R_{n+1}
carrying `cond_bb_idx`).

**The promotion path does neither.** It creates a single row with `condBbIdx = -1` and calls **no
allocation at all**. And the API written for exactly this is **dead code**:

```python
# gshare_cl.py:192-206
# ADR-0023 point 4 (2026-09-10): allocate a checkpoint with an EXPLICIT
# GHR.  Used by the resolve-time promotion so the promoted no-lookup
# branch's target row R_{n+1} carries the advanced BB-start GHR
# (R_n GHR << 1) | own_resolved ...
s.chkpt_alloc_ghr = CalleeIfcCL(method=lambda tid, ghr: s.chkpt_alloc(...))
```
It is wired into BPredUnit (`bpred_unit_cl.py:616-617`) and **has zero call sites.** So the
promotion silently drops the checkpoint the ADR demands — which is why the refetched target's row
inherits `condBbIdx = -1` and everything downstream trains from the live register.

### Measured (sa-vand-r3d-fix.py, `PYO3_VAND_R3D=1`)

| tree | cycles | `all_squashes` | `cpred_predicted` |
|---|---|---|---|
| landed ADR-0042 (current canonical) | 20874 | 367 | 1215 |
| **+ allocate R_{n+1} on promotion** | **20339** | **355** | 1177 |
| + same patch disabled (control) | 20874 | 367 | 1215 |

Recovers **535 of the 973-cycle residual (55 %)**, with the control reproducing 20874 exactly.
**This is the shippable fix**: one site, no interface change, no cross-cycle state, and it makes the
code do what ADR-0023 §4 already says.

### Relation to the carried-GHR experiment (§3)

The two are complementary, and that is the point. R3D still builds the R_{n+1} payload from
`cpred_curr_ghr(tid)` — the live register — which §3/§4c showed is *itself* the wrong "BB-start GHR"
on this path. R3 (which carried the branch's true read GHR) reached 19995 = 90 % of the residual.
So: **fix the missing allocation (R3D) *and* feed it the branch's real read GHR** should recover the
whole residual. Carrying that GHR requires the interface change of §5; R3D does not.



## 4e. Is the R3D payload itself correct? NO — measured 1/162 (Q1 probe)

The architect then asked the natural follow-up: the promotion now allocates R_{n+1}, but **is the
value it stores the right one?** Answered with a dedicated probe (`sa-vand-q1-probe.py`,
env-gated `PYO3_VAND_Q1=1`, cycle-neutral: 20339/355 identical to the R3D-only run):

- At each predict, remember the GHR the branch read with (key `(tid, pc)` — the keying R3 validated).
- At each promotion alloc, log `live` (the register at squash time), the R3D payload
  `(live << 1) | actual`, and the CORRECT payload `(read << 1) | actual`.

**Result over 189 promotion events (162 with a captured read GHR):**

| measure | value |
|---|---|
| R3D payload == correct payload | **1 / 162 = 0.6 %** |
| R3D payload maps to the same counter index as correct | **1 / 162 = 0.6 %** |
| `live == read` | 1 / 162 |
| `live == read << 1` (one advance NEWER) | 44 / 162 = 27 % |
| `live` unrelated by any one-shift | 117 / 162 = 72 % |

For the hot branch `0x…2494` (126 promotions): the `live` set and the `read` set are almost
disjoint orbits (e.g. read `0x598c6` vs live `0xb318c`), and only one event matches.

**Interpretation.** The R3D payload has the right FORM (`(BB-start << 1) | own_resolved`, ADR-0023
§4) but the wrong BASE TERM: the live register at promotion time is not the branch's read GHR — the
restore/replay chain between predict and squash scrambles it (72 % unrelated). So R3D's 535-cycle
gain does **not** come from storing the correct value; the plausible channel is **row validity**:
with `condBbIdx >= 0`, inheriting branches restore from *a* checkpoint instead of cascading into
fresh `-1` promotions. The value being wrong is exactly why R3D (20339) stays far above R3 (19995),
where the true read GHR was used.

**⇒ Final decomposition of the remaining ~940 cycles over the pre-regression baseline:**

| variant | cycles | what the train/restore base is |
|---|---|---|
| R3 (true read GHR carried to the promotion restore) | 19995 | correct |
| R3D (row allocated, payload from live) | 20339 | form right, base wrong |
| R3D alone does not fix the current branch's own train | — | its train still restores from live |
| landed ADR-0042 (no alloc) | 20874 | promotion restores live |

A complete fix = allocate R_{n+1} **and** source both the promotion restore and the R_{n+1} base
from the branch's **predict-time read GHR**. That value does not survive to the point of use in any
table (§3b/§4c), so it must be carried with the instruction (predict → FTQ → squash request) — the
plan gap in §5 stands, now with a measured payoff: 20874 → 19995 (−879) for the full mechanism,
of which R3D already banks 535.

**Evidence:** `docs/reviews/vand_q1_promotion_payload_2026-09-12.txt` (189 `PR` lines);
probe `sa-vand-q1-probe.py` (inject/`--strip`).

## 5. The shippable fix needs a decision (plan gap)

The invariant is: **the GHR a branch trains with must be the GHR it read with.** That value exists at
predict time and must travel with the *instruction*, because by squash time the hist row is gone.

Candidate carrier (in increasing invasiveness):

1. **Carry it with the predict result.** Add `bpu_predict_ghr` to `BPUPredictResp`
   (`interfaces/bpu_predict_ifc.py`), store it in the FTQ entry next to `bb_idx`
   (`bac_cl.py:920`), propagate via the backend bus like `bc_bb_idx[tid]`, add
   `bpu_squash_ghr` to `BPUSquashReq` and use it in the promotion arm. Touches roughly
   `bpu_predict_ifc.py`, `bpu_squash_ifc.py`, `bpred_unit_cl.py`, `bac_cl.py` + the tick/FTQ
   interface that carries `bc_bb_idx`.
2. **Store both values in the checkpoint** (the branch's own BB-start GHR alongside the advanced
   value), so a promoted row can still find its history. Smaller, but widens every checkpoint entry.
3. **Fix the stale `bb_idx` instead** — make the squash reach the branch's own row so the existing
   restore-from-checkpoint path is used. Most faithful to ADR-0023, but the cause of the staleness is
   not yet established.

All three change interfaces that the current ADR set does not cover, so this is a **plan gap**: it
needs an ADR (and a grill decision on the carrier) before implementation, not a unilateral edit.

**Interim:** canonical stays at 20874 (correct, verified, committed as `d20ec150e1`). The extra ~5 %
is now fully explained and bounded.
