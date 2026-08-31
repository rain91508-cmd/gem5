# Plan-set: 2026-08-31 block-test stale-fix (SC fast-complete + O3Control squash-prop)

Status: analyzer phase complete; pending user grill gate. Canonical HEAD `557b914c54`.

## Cross-fix conflict analysis

| Problem              | Primary file                                     | Secondary file                                                                          |
| -------------------- | ------------------------------------------------ | --------------------------------------------------------------------------------------- |
| A (LSQParent SC)     | `o3-block-tests/LSQParent/test_lsq_parent_cl.py` | block specs (LSQ\_Block\_Spec.md, SQStoreCL\_SubBlock\_Spec.md, Commit\_Block\_Spec.md) |
| B (O3Control squash) | `o3-block-tests/O3Control/test_o3_control_cl.py` | —                                                                                       |

**No file overlap** between the two plans. Merge order irrelevant; can implement in parallel.

Both problems are **STALE-TEST fixes** (no model code change). Both root causes were confirmed against recent user-authorized plan/ADR changes:

- Problem A: lrsc plan-set `2026-08-27-plan-set-vv-lrsc-ziccid.md` Revision 6 (committed `c0098f384b`) changed SC `canWB` to RELEASE-ONLY (`commit_stores` skips `is_sc`; only `non_spec_release` sets it). The 3 LSQParent SC tests drive `commit_stores` and expect SC writeback → stale.

- Problem B: Rename enters and exits `Squashing` within a single tick (walk completes in one beat). The tests assert transient rename status after 1 tick → oversensitive. Model behavior is spec-correct (Rename\_Block\_Spec §6.2, ADR 0005). Not a `c0098f384b` regression.

***

## Plan A — LSQParent 3 SC fast-complete tests are stale (drive commit\_stores; SC canWB is now release-only)

### Root cause

The 3 tests drive `commit_stores(tid, youngest)` and expect the SC's `canWB` to be set so writeback reaches the reservation check → `sc_failed`/D-Cache write. Under lrsc Revision 6 an SC's `canWB` is RELEASE-ONLY: `sq_store_cl.py:3001-3006` gates canWB on `not sq_entry["is_sc"]`; only `non_spec_release` (parent `nonSpecInstReady`) at the ROB head sets it (`:1668-1669`). The tests never drive the release → SC stays `canWB=False` → WB walk skips → `sc_failed` never set / no D-Cache write.

### Evidence

`assert entry["sc_failed"] is True` → `assert False is True` (test line 3429). Model gate `sq_store_cl.py:3005` (`and not sq_entry["is_sc"]`).

### Classification

**STALE TEST** — model matches the user-authorized plan-set Revision 6 ("`commit_stores` does NOT set canWB for SCs (release-only canWB)"). ISA tests `rv64ua-p/v-lrsc` PASS 19/19. The SQStore-dir twins were already fixed this exact way in the `c0098f384b` merge (test\_sq\_store\_cl.py uses `non_spec_release` instead of `commit_stores` for SCs).

### Proposed mechanism (test update)

In all 3 tests replace the `commit_stores` drive with the already-exposed parent-level release interface `dut.nonSpecInstReady(seqnum=<SC seqnum>)` and re-time the writeback/pop ticks. Final assertions stay (they already encode the correct new semantics):

1. `test_sc_fast_complete_path_via_parent` (\~line 3410): `commit_stores(...)` → `nonSpecInstReady(seqnum=1)`; 4 ticks before the `sc_failed`/`valid`/`committed` asserts.
2. `test_e2e_sc_failure_fast_complete` (\~line 3807): same replacement with `nonSpecInstReady(seqnum=SC_SEQNUM)`; `store_fired==0` + `sc_failed`/`valid`/`committed` asserts unchanged.
3. `test_e2e_ll_sc_success` (\~line 4129): `commit_stores(...)` → `nonSpecInstReady(seqnum=SC_SEQ)`; `store_fired>=1` assert unchanged.
   Optionally update the "commit → canWB" comments/docstrings to "release → canWB".

### Spec amendment (ordered by Revision 6, not yet applied — include in this change)

The plan-set's "Spec amendments (with the merge)" were NOT applied to the block specs; they still describe the deleted mechanism. Update:

- `LSQ_Block_Spec.md` §1.13:278 — delete the 08-29 "release barrier = SC at WB head" paragraph (Revision 6 ordered deletion); §1.3:85 / §3.5:893-913 (commit\_stores sets canWB for all) → release-only for SCs; §1.2:58 / §2.2:347 ("AMO/SC set canWB at execute" → SC release-only).

- `SQStoreCL_SubBlock_Spec.md` §3.6:251 — same.

- `Commit_Block_Spec.md` §1.7:162 + §3.5:314-339 — remove the deleted `non_spec_store_at_wb_head` query; document canonical non-spec release (A)+(B) semantics.

### Repro + validation

- Repro: `pytest sa-sc-fastcomplete-pymtl3/o3-block-tests/LSQParent` → 3 failed / 262 passed.

- Validation: the 3 tests pass; full LSQParent suite 262 green (audit: no other SC test drives via `commit_stores`); SQStore (117) / LQCore (118) / Commit / WriteBack / ROB suites; `rv64ua-p/v-lrsc`.

***

## Plan B — O3Control 2 squash-propagation tests are stale (assert transient rename status; walk completes in one beat)

### Root cause

The 2 tests assert `dut.rename.get_status(0) == 5` (Squashing) after exactly one `sim_tick()`, but rename enters **and exits** Squashing within that single tick: the ROB squash walk completes in one beat (`rob_replay_walk_done=True` AND `rob_free_walk_done=True` on the first response) → rename Phase 4 immediately transitions Squashing→Running. A second tick does NOT help (rename is back to Running). Commit's backward-bus squash signals are correct and DO reach rename.

### Evidence

`[REN_UP_P2] SET SQUASHING squash_sq=5` … `[REN_P4_WALK] replay_done=True free_done=True` … `[REN_UP_END] _next_rename_status[0]=1` (same tick). `dut.commit.get_bc_rename_squash_seqnum(0) == 5` already PASSES.

### Classification

**STALE / oversensitive TEST** — model is spec-correct (Rename\_Block\_Spec §6.2: `Squashing | … | Walk done → Running`, no minimum Squashing duration; ADR 0005 exit-when-both-walks-complete). Not a `c0098f384b` regression (o3\_control change is a blank line; rename changes are unrelated prints + SC can\_commit). Matches documented project pattern: assert the backward-bus signal, not transient rename status.

### Proposed mechanism (test update)

Assert the backward-bus signals that actually carry the squash (both validated to pass):

1. Keep `assert dut.commit.get_bc_rename_squash_seqnum(0) == 5`.
2. Replace `assert dut.rename.get_status(0) == 5` with `assert dut.commit.get_bc_rename_squash(0) is True` — the same contract as the already-passing `test_iew_squash_sets_commit_squash`.
3. Optional (rename-side receipt): use `make_o3_control_with_mocks()` and assert `wrapper.backward_ctrl_out_mock.calls[-1].bc_rename_squash[0] is True`.

Alternative (rejected — brittle): make the walk genuinely multi-cycle by inserting non-committable entries; rename stays Squashing but the free-on-complete gate makes it a weaker contract.

### Repro + validation

- Repro: `pytest sa-squash-prop-pymtl3/o3-block-tests/O3Control -k "squash_reaches_rename or squash_seqnum_reaches_rename"` → 2 failed.

- Validation: the 2 tests pass; full O3Control dir (45) + Rename (84) / Commit (65) / ROB (59) suites stay green (incl. `test_iew_squash_sets_commit_squash`, `test_squash_walk_bridge_activated`, `test_fault_sets_trap_pending`).

***

## Grill decisions requested

1. **Plan A**: confirm the 3 LSQParent SC tests are stale (lrsc Revision 6 release-only SC canWB) → update tests to drive `nonSpecInstReady`, and apply the plan-set's pending block-spec amendments (LSQ/SQStoreCL/Commit specs) in the same change?
2. **Plan B**: confirm the 2 O3Control squash-prop tests are oversensitive → update tests to assert `commit.get_bc_rename_squash(0) is True` (bus signal) instead of transient rename status?
3. **Scope**: both are test-only updates (no model code change). Confirm no model change is expected.

