# ADR 0043: Carry the predict-time read GHR on the corrective squash request

- **Status:** Accepted (2026-09-12)
- **Supersedes:** nothing (closes the plan gap left by
  `review_2026-09-12-vand-promotion-restore-ghr-experiment.md` §5)
- **Extends:** ADR-0023 §4 (the promotion's R_{n+1} payload base term is now
  well-defined), ADR-0042 (the checkpoint-payload ≡ register invariant)
- **Related:** `review_2026-09-12-vand-promotion-restore-ghr-experiment.md`
  (§1–§5, §4e), `review_2026-09-12-vand-residual-squash-census.md` §3c

## Context

ADR-0042 + the round-2 heal restored the invariant "the checkpoint a branch
trains with equals the GHR it reads with" for the owner path, and the R3D
landing (`bb222045ba`) made the resolve-time promotion allocate R_{n+1} per
ADR-0023 §4. What remains broken is the **value**: at the promotion, both the
train-restore GHR and the R_{n+1} payload base are the **live register**, which
the restore/replay chain has already moved off the branch's own read value
(Q1 probe: the R3D payload equals the correct value in only 1/162 promotions;
72 % of live values are unrelated to the read value by any one-shift).

The read GHR cannot be recovered at the point of use. Measured falsifications:

| reconstruction attempt | result |
|---|---|
| R3B — read the current BB row's checkpoint | 20871 ≈ no change (the row at hand is not the branch's) |
| R3C — scan hist rows by PC (unlogged) | 20874 exact (instrument suspect) |
| R3C2 — logged PC scan, feeding both consumption sites | 20339 exact: **100/105 scans find no matching row** (the ring churns before the squash), and the surviving matches cannot distinguish in-flight instances (one hit's checkpoint == live) |
| seqnum stamping on hist rows | impossible: prediction happens at fetch, before seqnum assignment (`BPUPredictReq` has no seqnum; rows are created with `seqnum: 0`, stamped only at commit-walk — which the mispredicting branch never reaches normally) |
| R3 — module-level dict keyed `(tid, pc)` | **19995 (−879 cycles)** — validates the value but is not hardware-plausible |

## Decision

Bind the read GHR to the instruction's **fetch-block instance** and carry it
through the existing frontend structures:

1. **`BPUPredictResp.bpu_predict_ghr`** (new, `-1` = not carried): populated at
   the success response with `s.cpred_curr_ghr(tid)` — the exact value the
   branch indexed its counter lookup with.
2. **`FTQInsertReq.ftq_ghr` / `FTQEntry.ghr`**: BAC records the response's GHR
   on the FTQ entry at insert (`-1` when the prediction was not valid, i.e.
   BTB-invisible branches — preserving ADR-0013's BTB-invisible invariant).
3. **`FTQCL.get_ghr_for_pc(tid, pc)`** (new, combinational, read-only): returns
   the GHR of the **oldest live FTQ entry** whose `[start_pc, end_pc)` contains
   `pc`, else `-1`. Oldest-first matches commit order (the committing instance
   is the oldest un-committed one).
4. **`BPUSquashReq.bpu_squash_ghr`** (new, `-1` = not carried): populated at the
   two **corrective** senders (commit-origin and decode-origin), captured
   **before** `s._squash` flushes the FTQ. Simple (type-0) and bulk squashes
   carry `-1` — their behaviour is unchanged.
5. **Consumption in `_do_squash`'s promotion path** (both gated on `>= 0`,
   live-GHR fallback otherwise):
   - the train-restore GHR (`_restore_ghr`),
   - the R_{n+1} payload base (`(carried << 1) | actual`).

With (5) both consumers use the same event's value and
`train_index ≡ lookup_index` holds **by construction** again — completing
ADR-0042's invariant on the promotion path.

## Consequences

- **Positive:** removes the residual misprediction loop on branches whose
  squash cannot find their own row (the `handle_fault` loop-back class);
  restores counter learning for the promotion path.
- **Cost:** one 20-bit field on the predict response, the FTQ entry, and the
  squash request; one combinational PC-range lookup over the live FTQ entries
  at each corrective squash (O(FTQ depth), same class as the existing
  `get_oldest_bpu_anchor`).
- **Limitations (documented, accepted):**
  - PC-keyed lookup assumes the block's FTQ entry is still live at resolve;
    entries drained early yield `-1` → legacy live-GHR fallback (no
    correctness risk — the fallback is today's behaviour).
  - Multiple in-flight instances of the same PC in *different* blocks are
    disambiguated by containment + oldest-first; two instances inside ONE
    block's PC range is not representable (a block has one ending branch).
  - `FTQInsertReq.to_dict/from_dict` were not extended (serialization parity
    only; the composed model passes the object directly).
- **Rejected alternatives:** full ROB/pipeline carry (heavier: touches
  dispatch/rename/ROB/commit for a value the frontend already holds);
  hist-row PC scan (R3C2, falsified above); global dict (R3, not
  hardware-plausible).

## Verification

`rv64ui-v-and` (det=1, seed=42, `--max-cycles 200000`), canonical sequence:
19901 (pre-regression) → 47772 (regressed) → 20874 (ADR-0042+heal) →
20339 (R3D) → **this ADR**. Result recorded in
`review_2026-09-12-vand-promotion-restore-ghr-experiment.md` §6 and
`docs/status.md`.
