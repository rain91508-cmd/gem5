# 2026-08-12 Plan-set: ma_data exit=245 — LQ L2-speculation cancel vs pending-push race

Arc: fix the `rv64ui-p-ma_data` regression surfaced by the full rv64 sweep
(FAIL exit=245 under every schedule).

## Symptom + bisection

- `rv64ui-p-ma_data` FAILs `tohost=245` (case #122 of ma_data.S,
  `MISMATCHED_STORE_TEST`, `sh`→`lb` cacheline-crossing) at ~7.1K cyc, under
  det=1 seed=42 AND all `PERM_SEED` 0-9 — deterministic wrong-value, not
  schedule-dependent.
- PASSES at baseline `658e19ed4d` (@8393), FAILS at `a7706c1d1c`.
- **Bisection (worktree A/B): reverting Part C (true-NOP elimination) alone
  does NOT fix it** — the failure persists at both `a7706c1d1c` and HEAD. So
  Part C is NOT the trigger; the regression is a latent race exposed when
  `a7706c1d1c` (Part A) un-deadlocked the P2 rewrite (which had masked it with
  a TIMEOUT).

## Root cause (analyzer `ma-data`, on copies sa-ma-data-*)

**Latent load-to-use race in the LQ L2-speculation path, introduced by
`704298a34f` (P1 class L, `lq_core.push_l2_spec` pending-buffer, "+1 cycle"
grill decision).** When a load stalls on a dynamic store dependency in the SAME
cycle its L2 speculation entry is pushed, the P7 cancel-at-stall
(`_cancel_shift_speculation`) scans only committed `state_l1/l2_spec_shift_reg`
state and MISSES the still-pending push. The entry survives, pops later, and
its `fu_early_complete` speculatively wakes the dependent `bne` to read stale
data (case #122: `bne` branches with stale t3=0x48 from test 121 instead of
the correct 0x4b).

Evidence (analyzer): same-cycle `push_l2_spec(4,6,5910)` + `forward_query →
fwd_waiting_data stall` → cancel misses pending; `cyc=6943
mem_iq.fu_early_complete(6,5910)` → `wb_wakeup` wakes the bne early; `cyc=6976`
store data lands too late. Baseline trace: 0 push_l2_spec/fu_early_complete
(direct-write push was same-tick visible, so cancel always worked).

**Part C (true-NOP elimination) is ORTHOGONAL — KEEP it.** Narrowing/reverting
Part C neither causes nor fixes this.

## Affected block(s)/functions

- `o3/lq_core_cl.py::_cancel_shift_speculation` (lines 365-400) — scans
  committed shift-register state only; must also suppress a **pending** push.
- `o3/lq_core_cl.py::_push_l2_spec_method` + `up_clear` (lines ~841-852,
  2789-2800) — the P1 pending-buffer (+1 cycle) that creates the same-cycle
  window.

## Proposed mechanism (analyzer)

Restore the P7/ADR-0033-§12-Q15 invariant "a stalled load's L2 speculation
entry never fires": **extend `_cancel_shift_speculation(cluster_id,
iq_local_id)` to also clear a matching not-yet-applied `pending_push_l2_spec`
(and symmetrically `pending_push_l1_spec`), so the cancel is idempotent across
both the committed shift-register and the pending push buffer.** When a load
stalls in the same cycle its push is buffered, the pending slot is dropped
before `up_clear` applies it; the entry never enters the shift register, its
pop is silent, no `fu_early_complete` fires, and the dependent consumer waits
for the load's `fu_real_complete`/WriteBack bypass. Requires the push method to
be visible to the cancel in the same tick (empirically satisfied — verified
PASS under det=1 seeds 0/3/7/9/42 @8216 current, @8393 704+PartA minimal repro
— exact baseline count); confirm/add an explicit `M(push_l2_spec) <
U(up_once_load_translated)` constraint. This is a code fix restoring a
documented invariant — not a spec-gap, not HW-unfriendly (a mux on the pending
buffer).

## Repro + validation set

```bash
cd /home/cp/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-ma-data-pymtl3
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=42 python3 tools/sched_bisect/pyo3_run_one.py rv64ui-p-ma_data --max-cycles 20000
# expect: exit=245 status=FAIL
```
Fix must pass: `ma_data` under det=1 seeds 0,3,7,9,42 → exit=1 + PERM_SEED
sweep; neighbors `add/lbu/lw/sw/lwu/ld/sd/lh/sh/amoadd_w` exit=1; block tests
LQCore 116 / LSQParent 265 / SQStore 117 / Decode+IQ 237.

## Spec/ADR ref + flags

- **P7 invariant:** `docs/superpowers/plans/2026-08-10-plan-set-block-test-failures.md`
  D5 re-grill (cancel-at-stall); ADR 0033 §12 Q15 (D4-race fix), Q16
  force-ack-clear pattern.
- **P1 change:** `docs/superpowers/plans/2026-08-11-plan-set-fv-strict-clean.md`
  P1 grill "C/L accept +1 cycle" → `704298a34f`.
- **Flags (grill triggers):**
  1. **Undocumented ADR-interaction (plan gap):** the P1 "+1 cycle" acceptance
     and the P7 cancel-at-stall invariant interact in a way NEITHER decision
     considered — same-cycle push+stall. The pending-clear mechanism restores
     the P7 invariant without re-introducing the R15 violation the direct-write
     had. This extends the P7 mechanism to the pending buffer — a mechanism
     change → grill.
  2. **Part C KEPT** (orthogonal).
  3. Minor: apply the same pending-clear to `pending_push_l1_spec`
     (inactive at default `L1_HIT_LAT=1` since shift depth=0, symmetric for
     robustness).

## Grill state (2026-08-12)

- G1 (RESOLVED — user approved the pending-clear mechanism): extend
  `_cancel_shift_speculation` to also clear matching `pending_push_l1/l2_spec`
  before `up_clear` applies them, + explicit `M(push_l2_spec) <
  U(up_once_load_translated)` constraint. Part C kept.

## Authorized implementation (2026-08-12, grill consensus)

Realize the pending-clear mechanism on the shared copy `sa-ma-data-pymtl3`:

1. **`lq_core_cl.py` `_cancel_shift_speculation`** (lines 365-400): extend to
   also clear a matching not-yet-applied `pending_push_l2_spec` (and
   symmetrically `pending_push_l1_spec`) — same `cluster_id`/`iq_local_id`
   match, set its valid flag False / invalidate. The cancel becomes idempotent
   across both the committed `state_l1/l2_spec_shift_reg` and the pending push
   buffer, so a load that stalls in the same cycle its push is buffered drops
   the pending slot before `up_clear` applies it.
2. **Constraint:** confirm/add `M(push_l2_spec) < U(up_once_load_translated)`
   in `o3_core_cl.py` (or the appropriate `add_constraints`), per the analyzer.
3. **Part C (decode NOP elimination) is KEPT** — do not touch it.

**Validation set:** ma_data under det=1 seeds 0,3,7,9,42 → exit=1 + PERM_SEED
sweep; neighbors add/lbu/lw/sw/lwu/ld/sd/lh/sh/amoadd_w exit=1; block tests
LQCore 116 / LSQParent 265 / SQStore 117 / Decode+IQ 237.

## Merge progress (2026-08-12)

- Grill G1 approved. Implementer dispatch pending.
