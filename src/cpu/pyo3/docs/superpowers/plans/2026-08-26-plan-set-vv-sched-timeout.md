# Plan-set — vv add/addw schedule-dependent TIMEOUT (det=0 livelock)

**Date:** 2026-08-26 · **Phase:** 2 (Implement) — grill DECIDED
**Copy:** `sa-vv-sched-timeout-pymtl3` (contains the cpred-leak fix from commit 803ea6f67e)
**Analyzer:** ac26d2b6f054d5ba8 (first dispatch); ae5b386b42b41d4b9 (second — confirmed
FTQ already implements inheritance, killed mid-analysis).
**Grill gate (2026-08-26):** **Decode + type/uncond promote authorized** — the full
architecturally correct fix. The FTQ already inherits no-branch FTs' bb_idx from the
last branch (not 0), so cross-FT aliasing is structurally impossible; the BAC `bb_idx=0`
is a harmless placeholder overwritten at FT insert. The implementer's earlier `exit=841`
was a bug in their BAC threading, not a fundamental bb_idx aliasing issue.

---

## Cross-fix conflict section

Single problem → no cross-fix conflicts. Files touched: `decode_cl.py` (taken-flag),
`bpred_unit_cl.py` (type/uncond promote), `bac_cl.py` (BAC threading) — all ALSO
touched by the merged ADR-0015 poison fix (parts a–c), so the implementer works on
the shared copy that already contains that fix. Regression surface: ADR-0016 guard
set (si-p-dirty, fadd, amoxor_d, rvc) + block tests.

---

## Problem: rv64ui-v-add / rv64ui-v-addw det=0 TIMEOUT

### Symptom
Under the det=0 -v- sweep (`run_all_vv_80000.sh`, cap 80000), add/addw never
reach `dut.halted` → TIMEOUT at 80K cycles. Neighboring addi/addiw PASS in the
same run. Both tests PASS under det=1 (add @35435, addw @35431). Repro:
`PYMTL3_SCHED_PERM_SEED=1` + det=0 → TIMEOUT frozen at committed=6095.

### Root cause — two layers

**Layer 1 (trigger):** the memset byte-fill loop terminator `j` (0x80002078) sits
in a no-branch FT. Decode's Case-2 uncond resteer targets `bpu_squash_taken=False`
(no `or is_uncond` on Case-2), so the type-1 corrective never fires the BTB update
or trains `actuallyTaken=True`. Promote-in-place writes `pc`/`target` but not
`type`/`uncond`, so the row stays `type=4, uncond=0` from the preceding `beqz` →
the j never trains as taken → permanent mispredict livelock.

**Layer 2 (structural, now resolved):** the FTQ already protects no-branch FTs from
cross-FT aliasing — no-branch FT entries inherit the last branch's `bb_idx`
(`ftq_cl.py:811-815`), not the BAC's hard-coded 0. The BAC's `bb_idx=0` is a
harmless placeholder. The implementer's `exit=841` was a BAC threading bug, not a
bb_idx aliasing problem.

### Evidence
- Frozen: `committed` stuck at 6095 from ~cyc 4476 to 80000; fetch "Running" at
  0x8000205c in an 8-cycle loop.
- Decode-only fix (taken=pred_taken OR is_uncond) converges the test at ~35K.
  Guard-set tests all PASS: si-p-dirty@1628, fadd@58831, amoxor_d@41870, rvc@68062.

### Affected blocks/functions
- `decode_cl.py`: Case-2 `_initiate_decode_squash` — `dec_bpu_branch_taken = fd_inst_pred_taken` missing `or is_uncond`.
- `bpred_unit_cl.py`: `_do_squash` type-1 corrective — doesn't write `type`/`uncond`.
- `bac_cl.py`: decode-origin Corrective `BPUSquashReq` — missing `bpu_squash_branch_type` and `bpu_squash_is_uncond` fields.
- **No BAC `bb_idx` change needed** — FTQ already handles inheritance.

---

## Authorized mechanism (2026-08-26 grill)

**Change 1 — decode-squash taken-flag (`decode_cl.py`):**
```python
bpu_req.dec_bpu_branch_taken = inst.fd_inst_pred_taken or bool(
    getattr(inst, "fd_inst_is_uncond", False)
)
```
for ALL decode-origin squashes. Makes the type-1 corrective carry
`bpu_squash_taken=True` → squash-path BTB update fires, `actuallyTaken=True`.
Already verified PASS by the first implementer: add@35620, addw@35616 under perm=1,
det=1, and default det=0.

**Change 2 — type/uncond promote + BAC threading:**
- `bpred_unit_cl.py` `_do_squash` type-1 corrective (~line 1420-1428): add
  `entry["type"] = req.bpu_squash_branch_type`
  `entry["uncond"] = req.bpu_squash_is_uncond`
- `bac_cl.py` decode-origin Corrective `BPUSquashReq` (~line 637-647): add
  `bpu_squash_branch_type=tick_req.dec_bpu_branch_type,`
  `bpu_squash_is_uncond=tick_req.dec_bpu_is_uncond,`

With the FTQ's per-cluster bb_idx, the j's `uncond=1` stays in its own cluster's
hist row. No cross-FT aliasing. No boot regression.

**No BAC `bb_idx` change needed.** The FTQ already inherits per-cluster.

### Supersedes
- Option A (fresh-row per branch): abandoned (3× PLAN-GAP).
- Option B (gshare train only): keep change 1 for the taken-flag; change 2 is the
  real hardware intent.
- BAC bb_idx default change: NOT NEEDED.
- ADR-0015 Q4 release-at-block-end hold: NOT NEEDED.

### Implementer validation mandate
1. Change 1 applied (decode_cl.py) — yield add/addw PASS under all 3 schedules.
2. Change 2 applied (bpred_unit + bac threading) — yield add/addw PASS + no boot
   regression (no `exit=841`).
3. ADR-0016 guard set: si-p-dirty, fadd, amoxor_d, rvc all PASS.
4. Block tests: ~baseline.
5. Report the BAC threading diff precisely so the first implementer's bug can be
   identified and avoided.

---

## Repro recipe + validation test set
- **Failing repro:** `PYO3_PYMTL3_COPY=$COPY PYMTL3_SCHED_PERM_SEED=1
  PYMTL3_SEED=0 PYTHONHASHSEED=0 python3 tools/sched_bisect/pyo3_run_one.py
  rv64ui-v-add --max-cycles 80000` → TIMEOUT frozen committed=6095.
- **Passing baseline:** same + `PYMTL3_DETERMINISTIC_SCHED=1` → add PASS@35435,
  addw PASS@35431.
- **Validation:** target under 3 schedules; regression (addi, addiw, simple, lb..sd);
  guard set (si-p-dirty, fadd, amoxor_d, rvc); block tests.

---

## Spec/ADR ref + flags
- **ADR 0015** — addendum 2026-08-26 updated: inheritance via FTQ, no BAC change.
- **ADR 0014** — the `bb_idx=0` spec-gap is naturally resolved by the FTQ.
- **No flag.**
