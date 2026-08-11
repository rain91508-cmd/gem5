# 2026-08-10 Plan-set: Block-test failure fixes (45 fails + ma_data)

Goal: fix all 45 block-test failures + `rv64ui-p-ma_data` on the PyO3 O3 CL
model. Phase 1 analyzers dispatched 2026-08-10 on per-problem copies
(`sa-{problem}-pymtl3`), all completed. **Revised attribution after
analysis:** the failures split into (a) **stale-test fixes** (no model change)
— BAC 1, Fetch 1, SQStore 2, IEW 4, P3b 2, P4 12, P1 5 = 27; (b) **model
fixes** — P3a 18 (valid-gate regression from `a34d37a83c`) + P6 1 (forward
byte-select); (c) P5's 2 "SQStore" SC-failure tests are actually in the
LSQParent split file (P3b), while SQStore's own 2 are the ADR 0027 data_valid
ones (P5c). The earlier "36 pre-existing vs 9 introduced" split was distorted
by the baseline `3b648617a3` including `a34d37a83c`.

## Failure → problem map (verified evidence)

| # | Dir | Tests | Count | Cause class | Fix |
|---|-----|-------|-------|-------------|-----|
| P1 | FUPool | `adr0033_squash_force_ack` 1 | 1 | D4 3-tuple (stale test) | test |
| P1 | LQCore | `adr0033_l1_shift_reg` ×2 + `adr0033_l2_shift_reg` ×2 | 4 | D4 3-tuple (stale test) | test |
| P2 | IEW | `test_fadd_s_completes_through_float_cluster`, `test_readoperand_float_to_physregfile_wire`, 2× sret | 4 | FP stale test (D8 NaN-box + PRV-key) | test |
| P3a | LSQParent | 18 in `test_lsq_parent_cl.py` (split-fragment) | 18 | MODEL REGRESSION (`a34d37a83c` valid gate) | **model** |
| P3b | LSQParent | 2 in `test_lsq_parent_cl.py` (SC fast-complete) | 2 | stale test (Fix A pop) | test |
| P4 | LSQParent | 12 ADR0033 (l1_push/l2_push/squash_force_ack/l1_miss_nack/l1_hit_cancel_l2/adr0033) | 12 | stale test stimulus (+D4 3-tuple) | test |
| P5a | BAC | `test_resteer_guard_while_squashing` | 1 | stale test (a66287a5) | test |
| P5b | Fetch | `test_f35_ineligible_states` | 1 | stale test (10aeb168) | test |
| P5c | SQStore | SC-failure ×2 | 2 | stale test (ADR 0027 data_valid) | test |
| P6 | — | `rv64ui-p-ma_data` | 1 | MODEL BUG (forward byte-select) | **model** |

NOTE: the earlier "~11 ADR0033 force-ack" label for P4 was WRONG (see P4 §);
the "32 LSQParent pre-existing" was distorted because baseline `3b648617a3`
includes `a34d37a83c` (the P3a regression commit). Re-audit found 30 LSQParent
failures (18+2+12), of which 20 are the valid-gate/SC regressions and 12 are
stale ADR0033 stimulus.

## GRILL CONSENSUS (2026-08-10, user-approved)

| Decision | Verdict |
|----------|---------|
| D1 LSQParent root cause | **Fix tests only** — insert a dispatch `sim_tick()` between `insert_*` and `execute_*` in all 30 tests (P3a 18 split + P4 12 ADR0033); model unchanged. Resolves the P4 Fix-3-hardening question (keep model + fix tests). |
| D2 P3a mechanism A/B | N/A — user chose tests-only, so neither model mechanism. |
| D3 ma_data suite | **Add `rv64ui-p-ma_data` to `run_all_rv64ui_p.sh`** after the forward byte-select fix. |
| D4 spec docs | **Update the 3 block specs now** (BAC §3.2/T3, Fetch §3.11/§6.3, SQStore §3.10 + ADR 0023 exception) alongside the test fixes. |

## GRILL ROUND 2 (2026-08-11) — P7 load-to-use race (NEW mechanism, re-grill)

After the P6 byte-select fix, `rv64ui-p-ma_data` progressed from test 92 to
test 122 (exit=245). The remaining failure is a **separate OoO load-to-use
race** (NOT byte-select, NOT the page-boundary hypothesis):
- A load that stalls on a store-forward dependency (`fwd_waiting_data` /
  `pending_producers > 0`) keeps its L2 speculation shift entry alive. When
  the L2 shift pops, it broadcasts `fu_early_complete`, speculatively waking
  the dependent consumer — which reads the stale PhysRegFile value. The
  scoreboard is correct; the speculative-wakeup path bypasses it.
- **Mechanism (D4-incomplete-fix extension):** at every site where a load
  transitions to `fsm='stalled'` in `lq_core_cl.py::up_once_load_translated`
  (the `pending_producers>0` branch ~:1862 and `fwd_waiting_data` branch
  ~:1956), call the existing `_cancel_shift_speculation(cluster_id,
  iq_local_id)` helper (D4, `lq_core_cl.py:356`). The natural pop becomes
  silent; the consumer waits for the load's `fu_real_complete` and reads via
  WriteBack bypass.
- **Spec-gap flag (minor):** ADR 0033 §12 silent on the L2 speculation entry
  when a load stalls before issuing the L2 access. Cancel-at-stall is the
  in-spec extension consistent with the D4/Q16 cancel pattern. HW-faithful.

**D5 (re-grill, user-approved 2026-08-11): approve the P7 cancel-at-stall
mechanism.** Add `_cancel_shift_speculation()` at the two `fsm='stalled'`
sites in `lq_core_cl.py::up_once_load_translated` (the `pending_producers>0`
branch ~:1862 and `fwd_waiting_data` branch ~:1956), matching the existing D4
pattern at the forward-hit site (~:1977).

**Implementation consequence of D1:** P3a and P4 both become test-stimulus fixes.
P3a's 18 split tests + P4's 12 ADR0033 tests each get ONE `sim_tick()` between
insert and execute. P4 additionally updates the `fu_early_complete` assertions
to the D4 3-tuple (the D4 change is layered on the same stale tests). P3b's 2
SC-fail tests keep the expectation change (`sc_failed is True`). The
`a34d37a83c` valid gate / Fix-3 / Fix-A are preserved unchanged — they are
load-bearing for rv64ua-p-lrsc.

## Cross-fix conflict summary (grill decisions)

| File | P3 (split) | P4 (adr0033) | P1 (d4-tuple) | Resolution |
|------|-----------|--------------|---------------|------------|
| `o3/lsq_parent_cl.py` | **MECH A/B** (valid gate fix) | test-only (no model) | | **CONFLICT**: model fix vs test fix for the SAME same-cycle insert+execute root cause. Grill D1. |
| `o3-block-tests/LSQParent/test_lsq_parent_cl.py` | **MECH** (test fix ×2 SC) + stimulus | | | |
| `o3-block-tests/LSQParent/test_lsq_parent_cl_adr0033*.py` (6 files) | | **MECH** (add tick + 3-tuple asserts) | | P4 owns |
| `o3-block-tests/LQCore/test_lq_core_cl_adr0033_l*_shift_reg.py` | | | **MECH** (3-tuple asserts) | P1 owns |
| `o3-block-tests/FUPool/test_fu_pool_cl_adr0033_squash_force_ack.py` | | | **MECH** (3-tuple asserts) | P1 owns |
| `o3/sq_store_cl.py` | P6 (forward byte-select) | | | P6 owns |

**D1 — the core conflict (RESOLVED: fix tests only):** P3's analyzer proved a
MODEL REGRESSION (the `a34d37a83c` valid gate breaks same-cycle inserts; 18
tests) and recommended Mechanism A or B (model fix). P4's analyzer proved the
SAME root cause (the `lsq_parent_cl.py:1566` Fix-3 early-exit on not-yet-valid
entries) but recommended fixing the TEST STIMULUS (insert a dispatch tick),
keeping the model unchanged — arguing the combined-call pattern never occurs in
the real pipeline. The two analyzers converged on the same mechanism root cause
with opposite fix directions. **Grill verdict (user): fix tests only.** All 30
tests get a dispatch `sim_tick()`; model unchanged. This preserves the
load-bearing Fix-3/Fix-A rv64ua-lrsc behavior and zeroes model risk; the
combined-call path is no longer exercised by block tests (real pipeline never
same-cycles dispatch+issue anyway).


## P1 — D4 `fu_early_complete` 3-tuple (FUPool 1 + LQCore 4) — DIAGNOSED

D4 (`c7b5e8759f`) extended the `fu_early_complete` payload from
`(cluster_id, iq_local_id)` to `(cluster_id, iq_local_id, seqnum)` at the
FUPool fire site (`fu_pool_cl.py:1423` etc.). The ADR 0033 block-test spies
still assert the old 2-tuple:

- `FUPool/test_fu_pool_cl_adr0033_squash_force_ack.py:109` — `assert (0, 7) in fired_acks`; model fires `[(0, 7, 42)]`.
- `LQCore/test_lq_core_cl_adr0033_l1_shift_reg.py:125,151` — `assert (4, 7) in fired_acks`; model fires `[(4, 7, 0)]`.
- `LQCore/test_lq_core_cl_adr0033_l2_shift_reg.py` — same pattern.

**Root cause:** stale test expectation; model behavior is correct per ADR 0033
+D4 (the seqnum suppresses broadcasts on recycled local indices).

**Proposed mechanism:** update the test spies/assertions to match the 3-tuple.
Two options:
- (a) Assert membership of the full 3-tuple: `(0, 7, 42) in fired_acks` /
  `(4, 7, 0) in fired_acks`.
- (b) Assert on the first two elements (payload-agnostic to seqnum):
  `any(a[0] == 0 and a[1] == 7 for a in fired_acks)`.

**Validation:** the 5 D4 tests pass; FUPool 50→51, LQCore 112→116.

## P2 — IEW 4 — 4 STALE TESTS (analyzed, model correct)

Analyzer report: all 4 are **stale tests**; model behavior correct (both
model-internal changes landed in the FP merge `9debb2ddf9`). **Env blocker
for the copy: run IEW pytest with `--import-mode=importlib`** (a path-
dependent partial re-import of `pymtl3.dsl` makes the copy's `make_iew()`
crash in CLLineTracePass; NOT one of the 4 failures).

### P2a — 2 fadd NaN-box tests (STALE harness)
- **Root cause:** tests pre-load float phys regs with UNBOXED 32-bit singles
  (`state_float[8]=0x3FC00000`), but the model's D8 read-side NaN-box rule
  (`fu_pool_cl.py::_nan_box_fp_operand`) canonicalizes any single whose high
  32 bits ≠ 0xffffffff to qNaN → both operands become qNaN → `fadd= qNaN`,
  NaN-boxed on write to `0xffffffff7fc00000`. Full-core rv64uf-p-fadd passes
  because real flw/FUPool writes always NaN-box.
- **Proposed mechanism (test fix):**
  - Stimulus: `state_float[8]=0xFFFFFFFF3FC00000`, `[9]=0xFFFFFFFF40200000`.
  - Assertion: `(dest_flat, 0xFFFFFFFF40800000)` (write-side NaN-box of 4.0).
  - Sites: lines 2098-99+2126-28 and 2675-76+2740 (also fix latent unboxed
    stimulus at 2713-14, 2748-49, 5851-52 for consistency).
- **Validation:** the 2 tests + full test_iew_cl.py pass.

### P2b — 2 sret fault_type tests (STALE priv-mode stimulus)
- **Root cause:** tests set privilege to U-mode with
  `dut.csr_file._state_csr[0][1] = 0`, but the FP merge relocated
  `MISCREG_PRV` from CSR key 1 to `MISCREG_PRV_KEY = 0x80000001` (key 1 is now
  fflags). ReadOperandBaseCL reads `inst.priv_mode = csr_read(tid,
  MISCREG_PRV_KEY)`, so model still sees M-mode (priv_mode=3) → Sret.compute()
  doesn't fire the illegal-SRET fault → fault_type=0 instead of 1.
- **Proposed mechanism (test fix):**
  `dut.csr_file._state_csr[0][0x80000001] = 0` (prefer importing
  MISCREG_PRV_KEY from o3.csr_file_cl), at lines 3537 and 4155.
- **Fault_type encoding:** `1` IS the model's FAULT_ILLEGAL_SRET (WriteBack
  spec §1.1/§1.9; isa_header.py). Test's expected value was correct; only the
  priv-mode stimulus was wrong.
- **Flags:** no spec-gap, no hard-decision, no HW-unfriendliness — pure
  test-only stimulus/expectation corrections.

## P3 — LSQParent split ~21 — MODEL REGRESSION (18) + STALE TEST (2) (analyzed)

Analyzer report: the ~21 `test_lsq_parent_cl.py` failures are TWO distinct
regressions, both introduced by the SINGLE commit `a34d37a83c`
(rv64ua-p-lrsc deadlock chain fix). **Not genuinely pre-existing** — the
pre-FP baseline `3b648617a3` INCLUDES `a34d37a83c`, so comparing against it
mislabeled these as pre-existing. At `5729807d49` (parent of the lrsc fix)
all 220 tests PASS; at `a34d37a83c` the 20 fail.

### P3a — 18 failures: model regression, FIXED VIA TEST STIMULUS (D1)
- **Root cause:** `LSQParentCL.up_process` gates DTLB issue + split detection
  + execute-time field writes on `state_lq[idx]["valid"]` /
  `state_sq[idx]["valid"]` (the "Fix 3" squashed-entry skip,
  `lsq_parent_cl.py:1566` load side, `:1711` store side). In the
  same-cycle combined-call pattern (`insert_load` + `execute_load` buffered
  before any `sim_tick`), the insert is committed by `LQCoreCL.up_process` /
  `SQStoreCL.up_process_insert`, which runs AFTER the parent's `up_process`
  (constraint `M(lq_core.insert) < U(lq_core.up_process)`). So at
  execute-processing time `valid` is still False; the gate misclassifies the
  in-flight insert as squashed and skips DTLB. `split` stays None, no
  `parent_translate_req`, `vaddr` never propagates.
- **Evidence:** `assert entry["split"] is not None` → None (line 417);
  `assert len(translate_calls) == 2` → 0. 2-cycle control probe passes
  (split populates correctly). Decisive A/B: 5729807d49 → 220 PASS,
  a34d37a83c → 20 FAIL, test file byte-identical.
- **Proposed mechanism (D1: TEST STIMULUS fix, model unchanged):** insert ONE
  `dut.sim_tick()` between `insert_load`/`insert_store` and
  `execute_load`/`execute_store` in the 18 split tests so the LQ/SQ entry is
  valid when the parent processes execute. The model's Fix-3/Fix-A valid gate
  is preserved (load-bearing for rv64ua-p-lrsc). The 2-cycle pattern was
  verified by the analyzer's control probe (split populates correctly).

### P3b — 2 failures: stale test (model correct per Fix A)
- `TestN2DecodeInfoAtInsert::test_sc_fast_complete_path_via_parent` +
  `TestEndToEndIntegration::test_e2e_sc_failure_fast_complete` — assert
  `completed is True` several ticks after fast-complete, but Fix A
  (`sq_store_cl.py:1583-1598`) now sets completed=True AND triggers the
  store-complete batch-pop to retire the failed SC; the pop resets
  `completed=False` on free (`:2299`). Model behavior correct.
- **Proposed mechanism (test fix):** assert `entry["sc_failed"] is True`
  (persists, `:1559`) and `entry["valid"] is False` / count decremented,
  optionally keeping `committed is True` — instead of `completed is True`.

### P3c — overlap note with P4
P4 (ADR0033, same back-to-back stimulus) shares the same root-cause pattern
(same-cycle insert+execute) — the lsq-adr0033 analyzer and this one
converged independently. P4's 12 + P3a's 18 likely share ONE model fix
(Mechanism A/B) OR a test-stimulus fix; the grill must reconcile: fix the
model once, or fix the test stimulus in all 30. (See cross-fix conflict
section.)

## P4 — LSQParent ADR0033 ~11 (12 tests) — STALE TEST STIMULUS (analyzed)

Analyzer report: **stale test stimulus**, not a model bug. 12 tests.

### P4 — back-to-back insert/execute + D4 3-tuple assertions
- **Root cause:** Tests drive `insert_load` (dispatch) and `execute_load`
  (issue) **back-to-back with no `sim_tick()` between**. The LQ entry only
  becomes `valid=True` via `LQCoreCL.up_process`, which runs AFTER
  `LSQParentCL.up_process` in the same tick (constraint `M(lq_core.insert) <
  U(lq_core.up_process)` → `U(parent.up_process) < U(lq_core.up_process)`).
  So when the parent processes the execute slot, `entry["valid"]` is still
  False, and the rv64ua-lrsc "Fix 3" early-exit (`lsq_parent_cl.py:1566-1571`)
  misinterprets the not-yet-inserted entry as squashed: fires
  `fu_real_complete(4,7)` spuriously, skips the L1/L2 shift-reg push AND the
  cluster_id/iq_local_id write. Downstream fires read the entry's default
  `(0,0)`. Real pipeline: issue always follows dispatch by ≥1 cycle, so the
  model is correct; tests compressed dispatch→issue latency to zero.
- **Secondary (HEAD-only):** D4 (`c7b5e8759f`) extended `fu_early_complete` to
  3 args; tests (pre-D4, `93d05a5597`) assert 2-tuples. Not the pre-existing
  root cause, but the HEAD fix must update the assertion shape.
- **Proposed mechanism (test fix, model unchanged):**
  1. Insert exactly one `dut.sim_tick()` between `insert_load` and
     `execute_load` in each of the 12 tests (dispatch-commit latency). For
     `test_squash_walks_only_matching_seqnum`, tick between EACH insert/exec
     pair. Post-execute tick counts stay valid (T_issue = first tick after
     execute_load).
  2. Update `fu_early_complete` assertions to the D4 3-tuple:
     `(4, 7, 1)` (l1/l2 pop + squash force-ack), `(4, 20, 10)` fires /
     `(4, 10, 1)` does not (walks). `fu_nack`/`fu_real_complete` stay 2-tuple.
- **Hard-decision flag (grill):** the LQ-side Fix-3 path (`lsq_parent_cl.py:
  1566`) is UNGATED — fires `fu_real_complete` for any invalid entry at execute
  processing with no discriminator between "squashed" (intended) and
  "not-yet-inserted". Correct for the real pipeline but brittle to same-cycle
  insert+execute stimulus. **Grill decision:** keep model + fix tests
  (analyzer recommended) vs. harden Fix-3 with a squashed-marker discriminator
  (model change). Note: same back-to-back stimulus may underlie the ~21
  `test_lsq_parent_cl.py` split tests (owned by lsq-split analyzer).
- **Spec/ADR ref:** LSQParentCL_SubBlock_Spec §1.16 / ADR 0024 Decision 1
  (insert at dispatch, execute at issue); ADR 0033 §9/§11/§12; D4 extends
  fu_early_complete to 3 args as in-spec extension.



## P5 — BAC / Fetch / SQStore — 3 STALE TESTS (analyzed, approved model behavior)

Analyzer report: all three are **stale tests**; the model behaviors were each
reviewed-and-APPROVED and the specs were flagged for update but never updated.
No model change required. **D4 (grill): update the 3 block specs alongside the
test fixes** (BAC §3.2/T3, Fetch §3.11/§6.3, SQStore §3.10 + note the ADR 0023
exception), so test/spec/model are consistent.

### P5a — BAC `test_resteer_guard_while_squashing`
- **Root cause:** STALE TEST. Asserts pre-`a66287a5` behavior (resteer while
  `Squashing` is dropped). Model buffers the resteer unconditionally and in
  `up_tick` runs `Squashing→Running` auto-transition BEFORE consuming the
  buffer, so the resteer overrides, re-enters `Squashing` with new PC, sets a
  pending ack (True, not False).
- **Proposed mechanism (test fix):** after the post-resteer `sim_tick`, assert
  `bac._next_pending_resteer_ack[0] is True`, `bac._next_bacPC[0] == 0x2000`,
  `bac._next_bacStatus[0] == BACStatus.Squashing`; then one more `sim_tick` →
  `bac.get_resteer_ack(0) is True` and pending ack clears. Pre-`sim_tick`
  assertions (pc 0x1000, Squashing, `resp.bac_resteer_ack is False`) stay.
- **Spec gap:** BAC_Block_Spec.md §3.2 Priority 4 + T3 stale — review
  `review_2026-08-08_last_2days_commits.md` §2 (`a66287a5` APPROVE). Doc
  follow-up should pair with the test fix.

### P5b — Fetch `test_f35_ineligible_states`
- **Root cause:** STALE TEST. Lists `TrapPending` as ineligible, but commit
  `10aeb168` (2026-08-07) deliberately added `TrapPending` to the
  fetching-eligible tuple so a TrapPending thread is ticked and can take the
  Priority-3a `TrapPending→Running/FtqWait` transition — otherwise
  `rv64ui-p-sd` deadlocks. Test already removed `Squashing`/`FtqWait` but not
  `TrapPending`.
- **Proposed mechanism (test fix):** remove `FetchStatus.TrapPending` from the
  ineligible list. Corrected list `[QuiescePending, NoGoodAddr]`, both must
  return `InvalidThreadID` (-1).
- **Spec gap:** Fetch_Block_Spec.md §3.11/§6.3/§6.4 stale — review
  `review_2026-08-08_last_2days_commits.md` §5 (`10aeb168`).

### P5c — SQStore SC-failure ×2
- **Root cause:** STALE TESTS predating ADR 0027 STA/STD decomposition. The
  reviewed "Fix B" gate (`sq_store_cl.py:1533-1536`) requires
  `eff_addr_valid and data_valid` before the SC reservation check. The
  sub-block has no `execute_store_data` CalleeIfcCL — `data_valid` is set only
  by the parent's STD path — and the tests never simulate STD arrival, so
  `data_valid` stays False and the SC path never runs (`completed` never set).
  Test 1 also samples one cycle too late (entry batch-popped the cycle after
  the SC fast-complete fires).
- **Proposed mechanism (test fix):**
  - `test_sc_failure_completes_without_write`: after `set_phys_addr` + settle
    ticks, poke `dut.state_sq[0]["data_valid"] = True`; after `commit_stores`
    + **1** `sim_tick` assert `completed is True` and `committed is True`;
    optionally after 2nd tick assert pop outcome (valid False, head 1, count 0)
    and no dcache_store_pa_req.
  - `test_sc_store_fires_after_batch_pop`: after B's settle ticks, poke
    `dut.state_sq[1]["data_valid"] = True`; existing flow then passes
    (`head==1`, `write_calls[0][0]==0x2000`).
- **Spec gap:** SQStoreCL_SubBlock_Spec.md §3.10 SC path lacks the
  data_valid/eff_addr_valid gate (Fix B undocumented); ADR 0023 has an
  unrecorded exception (SC-failure skip path sets completed=True at decision
  time + Fix A manual batch-pop).

## P6 — ma_data — REAL MODEL BUG (analyzed, in-scope)

Analyzer verdict: **real model bug**, NOT a stale test and NOT out-of-scope.
Valid under ADR 0005 (full split/unaligned LSQ support). Fix should be
implemented, not exclusion.

### P6 — SQStore forward byte-select missing
- **Root cause:** Store-to-load forwarding returns the full, unshifted
  `store_data` from the SQ forwarding CAM. When a load is fully contained in a
  store but starts at a non-zero byte offset within it (e.g. `sh 0x9b9a @
  data+1`, then `lb @ data+2`), the LQ extracts the store's low bytes (`0x9a`)
  instead of the byte at the load's offset (`0x9b`). Spec mandates a
  `byte_select` by `(load_addr - store_addr)`; implementation omits it.
- **Evidence:** test 92 (`sh 0x9b9a @ data+1`; `lb @ data+2` expected `0x9b`,
  got `0x9a`). No `[MEM_READ]` ever issues for the `lb` — satisfied by the
  forwarding CAM. Test 91 (offset 0) passes, isolating the bug to byte offset.
- **Affected block(s)/functions:**
  - `sq_store_cl.py::_forward_method` (live `forward_query` CalleeIfcCL, ~:692-696) — full-coverage match returns raw `entry["store_data"]`.
  - `sq_store_cl.py::up_process_forward` (legacy/redundant, ~:1211-1213) — same raw return; fix for consistency.
  - Consumers `lq_core_cl.py` `up_once_load_translated`/`set_amo_data` need NO change once SQ byte-selects.
- **Proposed mechanism:** restore the spec's forward-data invariant —
  `forward_query` returns data right-aligned to the load's start address.
  At each full-coverage forward match: return
  `(store_data >> ((load_addr − store_addr)*8)) & ((1 << (load_size*8)) − 1)`.
  Zero-fill stores and offset-0 forwards unchanged (no regression). Partial
  overlap (stall → replay → D-Cache) untouched.
- **D3 (grill): ADD `rv64ui-p-ma_data` to `run_all_rv64ui_p.sh`** after the fix
  (user-approved) to prevent regression. Place in the TESTS array; it needs the
  default 5000-cyc cap (fails at 6851 currently, but the fix should bring it
  well under).
- **Spec/ADR ref:** `LSQ_Block_Spec.md §3.3` line 528 + line 622 —
  `fwd_data = byte_select(...)` is EXPLICIT; implementation deviates. **No spec
  gap.** ADR 0005 (Accepted). Predates FP (2026-07-07 `bae42e9106d`).

## P7 — ma_data test-122 load-to-use race (NEW mechanism, re-grill D5)

**Status: MERGED + VERIFIED (2026-08-11).** P6 byte-select fixed test 92;
ma_data progressed to test 122 (exit=245). Analyzer root cause: a load that
stalls on a store-forward dependency (`fwd_waiting_data`/`pending_producers`)
keeps its L2 speculation shift entry; the L2 pop broadcasts `fu_early_complete`
and speculatively wakes the dependent consumer before the load's data lands.
Scoreboard correct; the speculative-wakeup path bypasses it.

**Proposed mechanism (analyzer, re-grill D5):** at every `fsm='stalled'`
transition site in `lq_core_cl.py::up_once_load_translated` (the
`pending_producers>0` branch ~:1862 and `fwd_waiting_data` branch ~:1956),
call `_cancel_shift_speculation(cluster_id, iq_local_id)` (D4 helper,
`lq_core_cl.py:356`). Natural pop becomes silent; consumer waits for the
load's `fu_real_complete` and reads via WriteBack bypass.

**Spec-gap flag (minor):** ADR 0033 §12 silent on the L2 speculation entry
when a load stalls before issuing the L2 access. Cancel-at-stall is the
in-spec extension consistent with the D4/Q16 cancel pattern. HW-faithful.

**Validation:** `rv64ui-p-ma_data` exit=1 (full run); regression
`rv64ui-p-*` store/load family + `rv64ua-p-*` + `rv64uf-p-*` + LQCore/LSQParent
block tests.
