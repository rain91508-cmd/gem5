# 2026-08-12 Plan-set: rv64ui-p-auipc tohost=3 — squashed-head bulk-retire bug

Arc: fix the pre-existing `rv64ui-p-auipc` failure (tohost=3) under the pytest
default schedule. Surfaced by the iq-stall fix (commit `a7706c1d1c`), which
un-deadlocked the auipc ELF's fence/nop so this latent bug became reachable.

## Symptom

- Fails `tohost=3` under pytest default schedule (~1.3s, not a timeout).
- PASSES under `PYMTL3_DETERMINISTIC_SCHED=1` (~440 cyc) and all
  `PYMTL3_SCHED_PERM_SEED` 0-9.
- Schedule-**manifested** but **logic-rooted** — NOT a missing `U<U`/`M<U`
  constraint. The race is **intra-`@update_ff`** (WB update sets `can_commit`
  before the retire step inside `up_rob_ff`), so the sched-bisect constraint
  flow does not apply.

## Root cause (analyzer `auipc-sched`, on copy `sa-auipc-sched-pymtl3`)

`commit_cl.py` Step 6 "silently retire squashed heads" sends
`rob_retire_count = commitWidth` (8) when the ROB head is squashed. The ROB
retire loop (`rob_cl.py` `up_rob_ff` step 7) then pops ALL contiguous
`can_commit` entries — including **non-squashed** instructions (the redirected
`fence` + `li gp,1`) that became `can_commit` in the same cycle via the WB
update — silently discarding them with no `last_cmt` advance and no
`commit_set_req`, so `arch_map.x3` is never updated to `li gp,1`'s P152. The
later `ecall` trap's `arch_map_restore` then copies the stale `arch_x3 =
P138(0x3)` into `spec_map`, and the tohost store reads `gp=3`.

Evidence (failing run): at cyc=235 `last_cmt=298`, ROB head seq=298 (bne,
committed), next fence seq=336 `can_commit=True`, `li gp,1` seq=337
`can_commit` set True by same-tick WB. cyc=236: fence+li popped, never
committed, `spec_x3=P152 arch_x3=P138`. cyc=246: ecall trap restore → stale
x3=3. Passing run: `li gp,1` commits normally → arch_x3=P152 → tohost=1. No
squash active when they vanished (`rob_st=1`). All other committed values
correct (auipc/addi/jal/sub → -10000, test_3 passes); only the tohost gp
operand is wrong. First Spike divergence (`csrwi mnstatus`) is a
schedule-independent artifact present in both runs, not the differentiator.

## Affected blocks/functions

- `commit_cl.py` — `up_commit` Step 6 "If head is squashed, silently retire"
  (lines 963-974): sends `rob_retire_count = cfg_commit_width` (=8) with no
  per-entry commit accounting.
- `rob_cl.py` — `up_rob_ff` step 7 retire loop (lines 1686-1705): pops any
  contiguous `can_commit` entry with no `is_squashed` guard. The code comment
  claims "ROB stops at the first non-can_commit entry" — but it breaks on
  non-`can_commit`, NOT non-`is_squashed`, so a non-squashed entry that IS
  `can_commit` gets popped.

## Proposed mechanism (analyzer) — restore the invariant

**A retire request initiated by commit's squashed-head drain must retire ONLY
squashed entries; non-squashed `can_commit` entries behind the squashed region
are retired only by commit's normal per-instruction path (count=1), which
performs full accounting (last_cmt + `commit_set_req` → arch_map).**

Two acceptable mechanisms:
- **(a) `rob_retire_count = 1`** for the squashed-head path — drains one
  squashed head/cycle, correct, spec-faithful (Commit_Block_Spec §3.2: "retire
  in order, one committed instruction per cycle").
- **(b) `squashed_only` qualifier** on the retire request — ROB retire loop
  `break`s at the first non-`is_squashed` entry, preserving bulk drain of
  contiguous squashed heads while never consuming a non-squashed entry.

Note: a `U<U`/`M<U` constraint CANNOT fix this (intra-`@update_ff` race). The
`o3_core_cl.py` constraint set (2026-07-30) is not the right place. Pre-existing
(the silent-retire predates the iq-stall fix); the fix just makes it reachable.

## Repro recipe + validation test set

```bash
cd /home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests
python3 -m pytest "Testbench/test_riscv_tests_isa.py::test_rv64ui_p[rv64ui-p-auipc:add upper immediate to PC]" --no-header -q
# currently FAILED tohost=3; must PASS after fix
```
Fix must pass: auipc under (a) pytest default, (b) `PYMTL3_DETERMINISTIC_SCHED=1`
(~440 cyc), (c) `PYMTL3_SCHED_PERM_SEED` 0-9; plus rv64ui-p-* neighbors (add,
sub, lui, jal, beq/bne/bge, fence_i) and IEW/ROB/Commit block tests. Watch for
`UpblkCyclicError` / perf regressions from over-constraining (none expected —
logic fix, not constraints).

## Spec/ADR ref + flags

- **Spec:** `Commit_Block_Spec.md` §3.2 ("retire in order, one committed
  instruction per cycle") is violated by the bulk silent-retire's implicit
  multi-retire of unexamined entries. The ROB squash-drain behavior (ADR 0005
  3-phase walk) is preserved — only the retire-side interaction is wrong.
- **Flags:** spec gap — the "silently retire squashed heads in bulk"
  optimization (documented in the code comment) omits the case where
  non-squashed `can_commit` entries sit behind a squashed head. The fix is a
  design decision (count=1 vs `squashed_only` qualifier) → grill gate. Not
  HW-unfriendly (a `squashed_only` bit or count=1 is trivially synthesizable).

## Grill state (2026-08-12)

- G1 (RESOLVED — user chose **Option B**): add a **`squashed_only` qualifier**
  to the retire request. The ROB retire loop `break`s at the first
  non-`is_squashed` entry, preserving bulk-drain performance for long squash
  runs while NEVER consuming a non-squashed `can_commit` entry (which commit's
  normal per-instruction path accounts individually).

## Authorized implementation (2026-08-12, grill consensus)

Realize Option B on the shared copy `sa-auipc-sched-pymtl3`:

1. **`commit_cl.py` Step 6** (lines 963-974): the squashed-head drain sends a
   retire request qualified `squashed_only` (new field on the retire request,
   e.g. `rob_retire_squashed_only = True`), with `rob_retire_count` left at
   `commitWidth` (bulk drain intent preserved).
2. **`rob_cl.py` `up_rob_ff` step 7** (lines 1686-1705): the retire loop, when
   `squashed_only` is set, `break`s at the first entry with
   `not entry.is_squashed` (instead of popping it). Entries with
   `is_squashed=False` are never consumed by the drain — they remain for
   commit's normal per-instruction path (count=1), which performs full
   accounting (last_cmt + `commit_set_req` → arch_map).
3. No new `U<U`/`M<U` constraints (intra-`@update_ff` race — constraints cannot
   fix it). No spec/ADR change required; the code comment in commit Step 6
   should be updated to reflect the `squashed_only` guard.

## Merge progress (2026-08-12)

- Implementer realized Option B on `sa-auipc-sched-pymtl3` (3 files: commit_rob_
  ifc.py field additions + to_dict/from_dict; commit_cl.py Step 6 + reset; rob_
  cl.py both retire loops). Verified in copy: auipc pytest-default 1 passed,
  det=1 PASS, PERM_SEED 0-9 10/10 PASS, 8 neighbors PASS, Commit 65 / ROB 59 /
  IEW 111+1 (pre-existing fence).
- Merged to canonical (byte-identical), imports clean. Verification sub-agent
  on canonical: auipc pytest-default **1 passed** (was FAILED tohost=3), det=1
  PASS@428, PERM_SEED 0-9 10/10, 8 neighbors PASS, Commit 65 / ROB 59 / IEW
  111+1 (pre-existing fence, proven identical at HEAD), broad regression all
  green (IQ 132 / Decode 105 / Rename 84 / Dispatch 47 / WriteBack 89 / LQCore
  116 / LSQParent 265 / SQStore 117 / BPredUnit 93).
- **COMMITTED `ec99747948`** (3 files, 55+/9-). Copy removed.

**Validation set:** auipc under (a) pytest default (currently FAILED tohost=3 →
must PASS), (b) `PYMTL3_DETERMINISTIC_SCHED=1` (~440 cyc), (c) `PYMTL3_SCHED_
PERM_SEED` 0-9; rv64ui-p-* neighbors (add, sub, lui, jal, beq/bne/bge,
fence_i); IEW/ROB/Commit block tests. Watch for `UpblkCyclicError` (none
expected — no constraints added) and perf regressions from the drain no longer
consuming non-squashed entries.
