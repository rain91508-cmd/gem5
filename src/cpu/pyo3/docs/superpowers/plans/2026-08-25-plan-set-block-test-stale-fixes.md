# Plan-set: Block-level test failures — stale-test fixes (2026-08-25)

Phase-1 analyzer consensus: **all three remaining block-test failures are
STALE TESTS** (assert pre-ADR/plan behavior). Zero model changes required.
Fixes are test updates in the shared canonical `o3-block-tests/` dir.

Cross-fix conflicts: **none** — three disjoint test files
(`FUPool/test_fu_pool_cl.py` + conftest, `IEW/test_iew_cl.py`,
`O3Control/test_o3_control_e2e.py`). No shared functions.

Test-infra note (all three): `o3-block-tests/` is NOT copied by
`make_pymtl3_copy.sh` (it copies `pymtl3/` only), and the block-test
conftest hardcodes `_o3_dir = <testdir>/../..` → canonical `pymtl3/`,
shadowing `PYTHONPATH` copy. So test-file fixes land directly in the
canonical test dir (user pre-authorized: "if the tests are stale due to
recent ADR or plan, update the tests").

---

## Problem 1 — FUPool `test_end_to_end_fadds_through_fupool`

- **Root cause:** test feeds a bare decoded `Fadd_s` into
  `fu_operand_float`; the FUPool mstatus.FS=off illegal-instruction trap
  block (`fu_pool_cl.py:833-842`, 2026-08-12 FS-trap extension) reads
  `getattr(req.inst, "mstatus_fs", 0)` and misreads the missing stamp as
  FS=OFF → `fault_detect=True, fault_type=2`. Real pipeline stamps
  `inst.mstatus_fs = FPUStatus.DIRTY` in `ReadOperandBaseCL`
  (`read_operand_base_cl.py:441-444`) for `IsFloating` ops. Compute path
  itself is clean (probe with stamp=3 → `fault_detect=False`).
- **Mechanism (test update):** in `o3-block-tests/FUPool/conftest.py`
  `make_float_add_instruction` (or test body), after decode set
  `inst.mstatus_fs = FPUStatus.DIRTY (3)` — mirroring ReadOperandBaseCL —
  so the FPU_RR handoff exercises the pure-compute path as the docstring
  intends. Assert `fault_detect is False, fault_type == 0`.
- **Restores:** FUPool_Block_Spec §2.4 (FS=off trap, RISC-V unpriv §8.1);
  pyisa ADR 0002 scope boundary (Instruction carries Execute-scope
  metadata).
- **Optional (grill):** add an explicit FS=OFF test (`mstatus_fs = 0` →
  assert `fault_detect=True, fault_type=2`) to lock in the trap path.
- **Validation:** target + full FUPool suite (50→51) + IEW FPU_RR tests +
  `rv64uf-p-*`/`rv64ud-p-*` + `rv64mi-p-illegal` spot check.

## Problem 2 — IEW `test_csr_read_returns_misa_default`

- **Root cause:** test asserts pre-change ADR-0011 misa reset
  `0x8000000000141129` (C=0). Model's architecturally-correct value is
  `0x800000000014112D` (C=1, RVC-always-on) per Fetch_Block_Spec §2.5
  GRILL DECISION 3 (2026-08-13, commit `8ce8f595ad`). `MISA_DEFAULT =
  0x800000000014112D` at `csr_file_cl.py:49`; CSRFile sibling test already
  asserts 0x112D. No wiring bug.
- **Mechanism (test update):** change expected value to
  `0x800000000014112D`; **recommended form:** import and assert against
  `from o3.csr_file_cl import MISA_DEFAULT` so future GRILL-driven misa
  changes can't strand the test again.
- **Restores:** Fetch_Block_Spec §2.5 GRILL DECISION 3 (RVC-always-on).
- **Spec-gap flag:** ADR 0011 (status: Implemented) still documents
  `0x...1129` and is not formally superseded — recommend a one-line ADR
  0011 amendment/pointer to GRILL DECISION 3.
- **Validation:** target class (3 tests) + full IEW file (111 stay green)
  + CSRFile suite regression.

## Problem 3 — O3Control `test_fault_sets_trap_pending`

- **Root cause:** stale/wrong sampling point. Since DECISION 1
  (2026-08-13, `rob_cl.py:2194-2210`), decode-injected faults are stamped
  on the ROB entry at insert → Commit traps the head the FIRST cycle
  visible (before WB). `trapLatency=1` → TrapPending is a 1-cycle
  transient; test's fixed 4-tick schedule samples after collapse
  (`commit_status=1` ROBSquashing, not `2` TrapPending). Trace:
  cyc2=TrapPending, cyc3=ROBSquashing, cyc4=ROBSquashing (sampled → FAIL).
- **Mechanism (test update):** assert the transient — in the cycle
  immediately after ROB insert, assert
  `get_commit_status(0) == TrapPending` AND `get_trap_pending(0) == True`
  AND `get_bc_trap_pending(0) == True`, mirroring the already-updated
  canonical Commit block tests (`test_commit_cl.py:358-432`). Do NOT
  change `trapLatency` — 1-cycle TrapPending is spec-correct (§3.6).
- **Restores:** Commit_Block_Spec §3.6 (fault at ROB head → TrapPending
  at detection cycle); ADR 0040 §4 (core-owned trap dict).
- **Flags:** (a) `cpu_trap` port (commit_cl.py:1489-1494) is now a
  harmless guarded dead path for exceptions — cleanup note only, no
  behavior change; (b) O3Control e2e conftest does not wire
  `trap_write`/`csr_read`, so e2e dict assertions are not observable
  there — acceptable (Commit suite covers it); optional to add mocks.
- **Validation:** target + `test_trap_triggers_cpu_trap_call` +
  O3Control file in isolation + Commit suite (65, incl. `test_fault_guard_*`,
  `test_trap_sets_trap_pending`, `test_no_capable_fu_mce_follows_fault_path`).
  `test_squash_walk_bridge_activated` EXCLUDED (shared-process artifact,
  passes in isolation).

---

## Grill items

1. P1: stamp-only fix (recommended) vs also add explicit FS=OFF coverage?
   → **Stamp-only fix.**
2. P2: minimal literal `0x...112D` vs `assert val == MISA_DEFAULT`
   (recommended)? → **Assert vs MISA_DEFAULT.**
3. P3: test-update only (recommended) vs also wire trap_write/csr_read
   mocks into the O3Control e2e harness for dict coverage? → **Test-update
   only.**
4. P2 spec-gap: add the one-line ADR 0011 amendment note (recommended) —
   in scope for this session or defer? → **Add the amendment note.**

All rulings = recommended. No model changes; three test-file updates +
one ADR 0011 docs note.

---

## Problem 4 — O3Control `test_squash_walk_bridge_activated` (spec gap, NEW)

**Discovered during implementation** — this test FAILS deterministically in
isolation (not a shared-process artifact as earlier believed). Analyzer
verdict: **genuine logic gap**, not a flake, not a stale test.

- **Root cause:** the test squashes at `SQ=4` on the FIRST instructions
  ever renamed. No checkpoint has ever been taken (interval counter saves
  at instruction 16; `SquashCheckpointInterval=16`), so rename's CAM
  lookup CAM-misses (`ckpt_valid[slot]==False` for all 64 slots) →
  fallback restores nothing → Phase 3 of the walk frees P8 while
  `spec_map` still maps arch0→P8 → **double-alloc** (P8 both free and
  mapped) → invariant fires. Deterministic across seeds 0-9,
  `PYMTL3_DETERMINISTIC_SCHED=1`, all `PYMTL3_SCHED_PERM_SEED`; passing
  run (invariant suppressed) has byte-identical trace.
- **Spec gap:** Rename §3.9 / RenameMap §4.8 / O3_Control §3.4 all claim
  "the interval-counter safety net guarantees CAM never misses," but none
  cover reset→first-save (instructions 0-15). `invalidate_all_checkpoints()`
  on reset actively creates the hole.
- **Proposed mechanism (analyzer):** **boot checkpoint** — seed checkpoint
  slot 0 at reset with `ckpt_seqnum[0]=0, ckpt_tid[0]=tid, ckpt_map[0]=
  spec_map` (reset architectural map). CAM "largest seqnum <= SQ" then
  always hits; Phase 1 restores reset map, Phase 2 replays survivors,
  Phase 3 frees squashed. Closes the cold-start hole with one
  architecturally-true snapshot. HW-friendly (one static slot; no extra
  CAM port). Alternative (rejected): CAM-miss fallback doing a full
  arch_map-style restore — duplicates trap path, leaves "CAM never misses"
  false.
- **Files:** `rename_map_cl.py` (reset + construct init: seed slot 0),
  possibly `rename_cl.py` if CAM lookup needs a guard. Tests:
  `test_squash_walk_bridge_activated` 10× across seeds, O3Control
  neighbors, Commit + Rename/RenameMap/ROB suites, full regression.
- **Grill:** mechanism choice (boot-checkpoint vs CAM-miss-recovery vs
  test-only) + spec-doc amendment in scope?
  → **Boot checkpoint.** Spec-doc amendment deferred until aligned.
- **Implemented (2026-08-25):** boot checkpoint seeded in
  `rename_map_cl.py` (construct-init + reset + trap arch-restore re-seed:
  `_seed_boot_ckpt()` helper, `ckpt_map[0]` ← reset spec_map, seqnum 0,
  tid 0, valid) AND in `rename_cl.py`'s local checkpoint-metadata mirror
  (`_state_ckpt_meta_valid[0]=True, seqnum[0]=0` at construct + reset +
  trap invalidation re-seed) — the CAM lookup in `rename_cl` reads its
  own mirror, so both must be seeded.
- **Validated:** target 4× seeds PASS; O3Control 45/45, Rename 84, ROB
  59, Commit 65; full block sweep **2284 passed / 0 failed**; ISA
  **204/204 PASS**; pending-var check: no new violations.
