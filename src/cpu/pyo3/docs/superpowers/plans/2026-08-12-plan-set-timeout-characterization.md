# 2026-08-12 Plan-set: rv64 timeout characterization (lrsc + rvc)

Investigated the two known 20K-cap TIMEOUTs from the full rv64 sweep to answer:
**is it genuine throughput (passes with longer time) or a freeze?**

## rv64ua-p-lrsc — GENUINE THROUGHPUT (no fix needed)

- **PASS@~53.8K** at 60K/100K caps across every schedule tested (det=0/1 seed
  0/42, PERM_SEED 3/7/9) — matches the documented 2026-08-08 baseline
  (53,820/53,827) within PYTHONHASHSEED noise (±12 cyc).
- STALL_TRACE at the 20K cap shows the pipeline **advancing** (fetch PC walks
  the serialized LR→SC loop, FTQ drains/refills), not a frozen identical state.
- Root cause: lrsc.S test_5 = 1024 **serialized non-spec SC iterations**
  (~52 cyc/iter), each SC's D-Cache store must complete before the next LR can
  read it → ~53.8K total. The sweep's flat 20K cap is simply too short.
- No interaction with the recent fix set (none touch the SC/SQ/LR reservation
  path). Cycle count unchanged from baseline.
- **Resolution: no code fix.** `run_all_rv64ua_p.sh` already raises lrsc's cap
  to 60000 (`LRSC_CYCLES=60000`). status.md's note remains accurate.

## rv64uc-p-rvc — FREEZE (deadlock, latent bug exposed by Part C)

- Documented PASS@~1600; pre-fix it TIMEOUTs at 20K **AND 100K** → deadlock.
- Stuck state (det=1, cyc 2332): ROB full (192), commit frozen at 1401, LQ
  seq1402 `c.ldsp a0,8(sp)` stalled on SQ seq1404 `c.sdsp a0,8(sp)`
  (`waiting_data`, fsm=waiting_data) — the store waits on data from an addi,
  which waits on the load's destination → **circular dependency → full-ROB
  deadlock**.
- **Attribution (A/B):** baseline `658e19ed4d` PASS@1383; `a7706c1d1c` TIMEOUT.
  Reverting only Part C (true-NOP elimination in `decode_cl.py`) → PASS@1383.
  Part C exposed a **latent bug** in `LSQParentCL.up_process` `insert_load`.
- **Root cause:** the same-cycle-store `sq_head += 1` adjustment (lines
  1262-1274) fires whenever a store insert is pending, **without checking store
  age**. Part C changed dispatch batching so rvc test_41's
  `ld(1402); addi(1403); sd(1404); ld(1405)` dispatches with the `ld` and a
  YOUNGER `sd` in the same cycle → the load's forward scan includes the younger
  store → stalls on it (ADR 0027 dynamic dependency) → the store depends on the
  load's dest → deadlock. The `+1` was designed for the older-store case (a
  store dispatched earlier in the same cycle the scan would miss); it was never
  triggered for a younger store until Part C aligned the batch.
- **Proposed mechanism:** apply `sq_head += 1` ONLY when the pending store is
  OLDER than the load (`pending_insert_store_seqnum < pending_insert_load_seqnum`).
  A younger same-cycle store is excluded from the load's forward scan (the load
  reads memory/older stores; the younger store is handled by violation detection
  when its PA is known). Matches the spec's `sqIt` ("youngest store at load
  dispatch"). AMOs (load+store same seqnum) unaffected — the `is_atomic` guard
  already skips the AMO's own SQ entry.
- **Validated in copy (10-line age-guard):** rvc PASS@891 det=0/1 + 10/10
  perm-seeds; 79/79 non-ua rv64 tests at perm-seed 0; rv64ua 18/18 (lrsc
  unchanged); auipc 6/6; block tests LQCore 116 / SQStore 117 / LSQParent 265.
- **Spec/ADR:** `LSQParentCL_SubBlock_Spec.md` §3.1 (`sq_head=state_sq_alloc`),
  `LQCoreCL_SubBlock_Spec.md` `sqIt` + `forward_query`. No spec gap — the fix
  restores the spec'd behavior.

## Grill state (2026-08-12)

- G1 (RESOLVED): lrsc — NO FIX (genuine throughput; cap raise already in runner).
- G2 (RESOLVED — user approved): rvc age-guard. User confirmed the scope: the
  adjustment applies ONLY to same-cycle same-thread load+store dispatch
  (`pending_insert_load && pending_insert_store && same tid`). The age-guard
  keeps `+1` for an OLDER store (needed so the load finds it, avoiding stale
  D-Cache read), EXCLUDES `+1` for a YOUNGER store (which would cause the
  spurious dynamic-dependency stall → deadlock). AMOs (same seqnum) excluded
  (guard `seqnum < seqnum` false; the `is_atomic` guard already skips the AMO's
  own SQ entry). Different-thread stores already excluded by `same tid`.

## Authorized implementation (2026-08-12, grill consensus)

In `src/cpu/pyo3/pymtl3/o3/lsq_parent_cl.py` `up_process` `insert_load` (lines
1262-1274): apply the same-cycle-store `sq_head += 1` ONLY when the pending
store is OLDER than the load — `s.pending_insert_store_seqnum <
s.pending_insert_load_seqnum`. Update the comment to document the age-guard.

**Validation set:** rvc PASS@~890 (det=0/1) + 10/10 PERM_SEED; 79/79 non-ua
rv64 tests at perm-seed 0; rv64ua 18/18 (lrsc unchanged); auipc 6/6; block
tests LQCore 116 / SQStore 117 / LSQParent 265.

## Merge progress (2026-08-12)

- G1/G2 resolved. Implementer dispatch pending.
