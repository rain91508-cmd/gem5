# PyO3 CL Model — Handover Document

> **Last updated:** 2026-08-05
> **Latest commit:** `3c14edda96` — cpu-o3: CSR validation refactor + trap redirect + SRE/LSQ fixes
> **Branch:** `pycpu` (tracks `mygithub/pycpu`)

---

## 1. What Was Done This Session (2026-08-05)

### CSR Validation Refactor (primary work)

Replaced the parallel `_LEGAL_CSR_NUMBERS` whitelist in `phase_executor.py`
(Trap #5 anti-pattern — don't add a parallel mechanism when an existing one
already works) with pyisa's existing CSR validation mechanism.

**Files changed:**

| File | Change |
|------|--------|
| `pymtl3/pyisa/riscv/riscv_isa.py` | Added `validate_csr_access_for_prv(csr, is_write, current_prv, rv_type)` classmethod returning `(ok, err, min_priv)`. Added `FAULT_TYPE_ILLEGAL_INSTRUCTION=2`. Expanded `_CSR_INFO` with Smrnimi CSRs (mnstatus 0x744, mnepc 0x745, mncause 0x746) + machine counters (mcycle 0xb00, minstret 0xb02). |
| `pymtl3/o3/fu_pool_cl.py` | Injected CSR legality check between `inst.compute(operands)` and `extract_results(result)`. For CSR-category instructions, calls `validate_csr_access_for_prv` with `inst.csr_num` + `inst.priv_mode`; on failure sets `result.fault_detect=True, fault_type=FAULT_TYPE_ILLEGAL_INSTRUCTION`. |
| `pymtl3/pyisa/riscv/phase_executor.py` | Removed `_LEGAL_CSR_NUMBERS` whitelist; `_extract_csr` now just propagates fault flags set by FUPool. |
| `pymtl3/o3/read_operand_base_cl.py` | Sets `inst.priv_mode = csr_read(tid, MISCREG_PRV=1)` for CSR-category instructions (same pattern as `inst.mepc`/`inst.sepc` for SYSTEM_PRIV). |
| `docs/block_spec_cl/FUPool_Block_Spec.md` | Documented the CSR legality check refinement in §2.4. |

### Also committed (from prior sessions, verified)

- **Trap redirect fix** (`commit_cl.py`, `conftest.py`, `o3_core_bare_metal_tb_cl.py`):
  Commit now uses the mtvec value returned by the `cpu_trap` handler for exception
  redirect instead of a hardcoded `0x80000004` (Commit_Block_Spec §3.6).
- **SRE squash handling** (`rob_cl.py`): ADR 0034 §3.2 monotonic SRE boundary
  lowering for cascading squashes + SRE exhaustion backpressure (`ack=False`).
- **LSQ ring-buffer wrap-around** (`lq_core_cl.py`, `sq_store_cl.py`): Scan loops
  guarded on `count>0` with break moved to loop end so entries are not skipped
  when `head==tail && count>0`.

### Bug found & fixed during verification

The initial `_CSR_INFO` omitted **mnstatus (0x744)** — a Smrnimi CSR that the
riscv-tests startup writes (`csrwi mnstatus, 8`) during trap-vector setup. This
caused store tests (sb/sh/sd) to **hang** (false-trap → TIMEOUT). Fixed by adding
the Smrnimi CSRs to `_CSR_INFO`.

> **Note:** mnstatus is currently ALLOWED (not trapped) to match baseline
> behavior. Spike actually traps mnstatus (it's not in Spike's committed
> instruction stream), but the CL model's trap handler has a pre-existing issue
> causing hangs. Trapping mnstatus to match Spike would require fixing the trap
> handler first — see §3, Open Issue #2.

---

## 2. Test Status

### Block tests (all PASS)

| Suite | Count | Command |
|-------|-------|---------|
| FUPool | 51 | `python3 -m pytest pymtl3/o3-block-tests/FUPool/ -x -q` |
| CSRFile | 11 | `python3 -m pytest pymtl3/o3-block-tests/CSRFile/ -x -q` |
| ReadOperand | 48 | `python3 -m pytest pymtl3/o3-block-tests/ReadOperand/ -x -q` |
| Commit | 65 | `python3 -m pytest pymtl3/o3-block-tests/Commit/ -x -q` |

> **Gotcha:** Run block-test directories SEPARATELY (not combined) — cross-
> directory collection causes conftest conflicts.

### rv64ui-p regression (no regression vs baseline)

**42 PASS / 4 FAIL / 1 TIMEOUT** — validated via `run_all_rv64ui_p.sh`.

| Category | Tests | Notes |
|----------|-------|-------|
| PASS (42) | add through ld (all ALU, branch, jump, load tests) | |
| FAIL (4) | sb (exit=9), sh (exit=7), sw (exit=5), sd (exit=23) | Pre-existing checkpoint-restore bug — see §3 |
| TIMEOUT (1) | fence_i | Pre-existing fence.i flush issue — see §3 |

> **Script bug:** `run_all_rv64ui_p.sh`'s SUMMARY section reports "PASS: 0
> FAIL: 47" regardless of actual results — its grep pattern ` PASS$` doesn't
> match the actual output format `status=PASS (Xs)`. Read the per-test RESULT
> lines for accurate status.

---

## 3. Open Issues (pre-existing, NOT caused by this session)

### Issue #1: Store tests FAIL (sb/sh/sw/sd) — checkpoint-restore bug

- **Symptom:** Store tests fail at ~576-1520 cycles with exit codes 9/7/5/23.
- **Root cause (re-diagnosed 2026-08-04):** Checkpoint-restore bug — `bne`
  @0x800001f4 reads stale `a4` after squash. NOT ring-wrap, NOT checkpoint-timing.
- **Do NOT repeat:** The `sh-finish` agent's CAM `>=`/duplicate-invalidation fix
  was WRONG (caused TIMEOUT regression).
- **Status:** Needs owner. Leading hypothesis for sh: missed/mis-paired
  STA→STD wakeup via `paired_idx` in `mem_iq_cl.py`.

### Issue #2: fence_i TIMEOUT — trap handler + fence.i flush

- **Symptom:** fence_i hangs at 5000 cycles. Gold-trace divergence at
  instruction #38 (PC 0x800000e0 vs Spike 0x800000e4).
- **Root cause:** Two intertwined issues:
  1. The `csrwi mnstatus, 8` at 0x800000e0: Spike traps it (not committed);
     the CL model currently ALLOWS it (to avoid hangs). Matching Spike requires
     a working trap handler.
  2. The fence.i non-speculative fix is SOUND but HELD (unverified until the
     trap handler / checkpoint-restore is fixed).
- **Status:** Blocked on Issue #1 (checkpoint-restore) and trap handler fix.

### Issue #3: Trap handler hangs on CSR illegal-instruction traps

- **Symptom:** When a CSR instruction traps (illegal instruction), the trap
  handler does not correctly resume execution at the next instruction, causing
  a hang.
- **Impact:** Cannot trap mnstatus (0x744) to match Spike without fixing this.
- **Status:** Needs investigation in `commit_cl.py` trap path + testbench
  `cpu_trap` handler (`conftest.py`).

### Issue #4: DEFECT B instrumentation (rv64ui-p-sd) — needs owner

- Text-only ticket in `docs/reviews/sw-trap-semantics-residual.md` §8.
- Five debug-gate widenings touching fenced files (free_list_cl / rename_cl /
  read_operand_base_cl) — must be applied by an UN-FENCED owner.
- Repro: `BGE_DEBUG=1 PYMTL3_SCHED_PERM_SEED=0` on `rv64ui-p-sd`, seed 0,
  ~1405cy, exit=21.

---

## 4. How to Run Tests

```bash
cd /home/cp/gem5/src/cpu/pyo3

# Block tests (run each directory SEPARATELY)
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/FUPool/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/CSRFile/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/ReadOperand/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/Commit/ -x -q

# Single rv64ui-p test (deterministic)
PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 _run_one_test_worker.py --max-cycles 5000 rv64ui-p-add

# Full rv64ui-p regression (subprocess per test)
PYMTL3_SEED=0 bash run_all_rv64ui_p.sh 300 5000

# Gold-trace comparison (CL commit log vs Spike)
PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 tools/diag/commit_log.py --test rv64ui-p-fence_i --max-cycles 5000 > /tmp/cl.log 2>&1
python3 tools/diag/diff_spike.py --spike spike-traces/rv64ui-p-fence_i.trace --cl /tmp/cl.log
```

> **Important:** Run tests in SEPARATE Python processes (or with the
> `reset_pymtl3_test_state` fixture) — sharing one process causes state leakage
> and spurious failures. `run_all_rv64ui_p.sh` spawns a subprocess per test.

---

## 5. CSR Validation Architecture (this session's work)

```
ReadOperand (Phase A)                    FUPool (Phase B compute)
  ├─ reads CSR value from CSRFileCL       ├─ inst.compute(operands) → CsrResult
  ├─ sets inst.csr_num (from machInst)    ├─ validate_csr_access_for_prv(     ← NEW
  └─ sets inst.priv_mode (from CSRFile)   │     csr=inst.csr_num,
                                           │     is_write=False,
                                           │     current_prv=inst.priv_mode)
                                           ├─ if fail: result.fault_detect=True
                                           └─ extract_results(result)
                                                ↓
                                           fu_complete → WriteBack → Commit
                                           (fault → trap to mtvec, mcause=2)
```

**Key design decisions:**
- `is_write=False` is used because the model sets `csr_write_valid=True` for ALL
  CSR instructions (even CSRR reads) — passing `is_write=True` would false-trap
  on reads of read-only CSRs (mhartid, misa).
- `_CSR_INFO` must cover every CSR Spike implements so legal accesses are not
  false-trapped. The riscv-tests startup writes mnstatus (0x744/Smrnimi) during
  trap-vector setup.

---

## 6. Key Files

| File | Role |
|------|------|
| `pymtl3/pyisa/riscv/riscv_isa.py` | ISA definitions, `_CSR_INFO` dict, `validate_csr_access_for_prv` |
| `pymtl3/pyisa/riscv/phase_executor.py` | Three-phase execution dispatcher (read_operands / compute / extract_results) |
| `pymtl3/o3/fu_pool_cl.py` | FUPool — Phase B compute owner, CSR legality check |
| `pymtl3/o3/read_operand_base_cl.py` | ReadOperand — Phase A, sets inst.priv_mode for CSR |
| `pymtl3/o3/commit_cl.py` | Commit — trap handling, redirect to mtvec |
| `pymtl3/o3/csr_file_cl.py` | CSRFileCL — CSR storage (read/write by tid+csr_num) |
| `pymtl3/o3/rob_cl.py` | ROB — SRE (Speculation Recovery Entry) management |
| `pymtl3/o3/lq_core_cl.py` | LQCore — load queue, violation detection |
| `pymtl3/o3/sq_store_cl.py` | SQStore — store queue, commit_stores |
| `docs/status.md` | Live status board (current focus + test status + open issues) |
| `docs/session_log.md` | Completed-task narratives (reverse-chronological) |
| `docs/block_spec_cl/FUPool_Block_Spec.md` | FUPool block spec (§2.4 has CSR legality note) |

---

## 7. Warnings / Gotchas

1. **`run_all_rv64ui_p.sh` SUMMARY is broken** — it reports "PASS: 0" regardless.
   Read the per-test `RESULT` lines for actual status.
2. **Block tests must run in separate directories** — cross-directory collection
   causes conftest conflicts.
3. **`det=0` (non-deterministic scheduler)** produces slightly different cycle
   counts between runs. Use `PYMTL3_DETERMINISTIC_SCHED=1` for reproducible
   results.
4. **Do NOT repeat the `sh-finish` agent's CAM fix** — it was wrong and caused a
   TIMEOUT regression.
5. **`BGE_DEBUG` env var** gates an inert print statement in `fu_pool_cl.py`
   (line ~35) — harmless diagnostic, not a code issue.
6. **Untracked `sa-*-pymtl3/` directories** are sub-agent checkpoint copies —
   do NOT commit them.

---

## 8. Suggested Next Steps

1. **Fix the trap handler** (Issue #3) so CSR illegal-instruction traps correctly
   resume at the next PC. This unblocks trapping mnstatus to match Spike.
2. **Fix the checkpoint-restore bug** (Issue #1) — the root cause of sb/sh/sw/sd
   failures. Leading hypothesis: `mem_iq_cl.py` `paired_idx` STA→STD wakeup.
3. **Revisit fence_i** (Issue #2) once the trap handler and checkpoint-restore
   are fixed — the fence.i non-speculative fix is sound but held.
4. **Add missing CSRs to `_CSR_INFO`** if new tests exercise CSRs not yet listed
   (compare against Spike's CSR set for the configured ISA string).
