# `cl_checker --fv-strict` violation inventory — o3 CL model

Date: 2026-09-15. HEAD: `453e2b4b33` (branch `pycpu`), `o3/` clean at run time.

Command:

```bash
cd src/cpu/pyo3/pymtl3
python3 -m cl_checker --fv-strict o3/ --format json
```

Raw data: `/tmp/fv_strict_o3.json` (208 records), per-rule text dump:
`/tmp/fv_strict_report.txt`. Waiver-honored vs `--no-suppress` delta recorded
in §6 below.

## 1. Headline

| metric | value |
|---|---|
| total records | **208** |
| errors (exit ≠ 0, these are what block the proof gate) | **140** |
| warnings | **68** |
| distinct error sites (file, line) | **120** |
| non-waivable `R_FV*` errors | **33** at **29** sites |
| waivable base-rule errors (`R_VAR`/`R17`/`R24`/…) | **107** at **96** sites |
| files with ≥1 error (block the per-file gate) | **20** |
| files with only warnings | 4 |
| files clean | ~30 of `o3/` + all of `o3/interfaces/` |

`fv_cl_rtl/auto/prover.py:_check_fv_strict` runs the checker **per CL file** and
refuses to prove if that file's exit code is non-zero, i.e. if it has ≥1
*error*. Warnings never block a proof.

## 2. By rule

| rule | sev | count | non-waivable | shape |
|---|---|---|---|---|
| R32 | warn | 42 | – | external calls: mostly `FaultInfo()` / `VMContext()` / `BPUSquashResp()` dataclass constructions, plus `open()`, `as_fault_info()`, `fault_code_of()` |
| R_VAR | err | 32 | – | 13 diagnostic vars with no prefix (`_diag_*`, `_df_*`, `_pair_out`, `_vand_pair_state`); 15 `per_thread_fetch_cl` `_next_icache_buf_*` written by both callee and `@update_ff`; 2 `state_*` written in callee/`update_once` (`_state_rob_entries`, `state_sq`); `_pending_vfx_pend` multi-context |
| R17 | err | 19 | – | 13 vars declared but never reset in `if s.reset:`; 6 reset value ≠ construct initial value |
| R24 | err | 15 | – | `.append()` in update blocks / callee methods (`_pair_cur.append()` ×6 in `storage_manager`, `.append()` in `bac`/`rename`/`rob`/`lq_core`/`sq_store`) |
| R23 | err | 14 | – | `for x in <iterable>` instead of `range(N)` (`_ranges`, `hcalls`, `ccalls`, `sorted(...)`, `enumerate(...)`) |
| R_FV08 | err | 14 | **YES** | `@update_ff` calls unknown function: `FaultInfo()` ×10, `print()` ×4 |
| R33 | warn | 12 | – | string literals assigned to vars (diag tags, `chkpt`, `amo_op`, `fault` info) |
| R14 | warn | 10 | – | state var declared, never written in any `@update_ff` (the same `_diag_*` / `_pair_out` / `_vand_pair_state`) |
| R19 | err | 7 | – | callee method writes non-pending: `s.chkpt` / `s.ckpt_sram` in `_squash_to_req_method` (bimodal/gshare/ras), `s._state_rob_entries` + `_df_*` in `rob._rob_squash_walk_method` |
| R26 | err | 7 | – | direct cross-component call: `s.chkpt.clear()`, `s.ckpt_sram.clear()`, `s.ras.ckpt_head()`, `s.ipred.ckpt_head()` |
| R21 | err | 6 | – | `while` loops: `storage_manager:526` (`up_process`) + `:970` (`_find_in_next_data_upd`, reported once per each of 5 callee readers) |
| R_FV01 | err | 6 | **YES** | same 6 `while` sites as R21 (FV twin) |
| R_FV04 | err | 6 | **YES** | list comprehensions in update blocks: `rename:1376/1383/1384`, `rob:1545/1563`, `sq_store:2112` |
| R_FV02 | err | 4 | **YES** | non-constant `range()` bound: `bac:1015`, `rename:1573` (`min(_insts_count(...),12)`), `rename:1916`, `storage_manager:618` (`i+1`) |
| R15 | err | 4 | – | `state_*` written outside `@update_ff` (`_state_last_placeholder_bb_idx` in `@update_once`; `_state_rob_entries` ×2 in callee; `state_sq` in `@update_once`) |
| R20 | err | 3 | – | `rdy()` guard doesn't check the pending var it writes (`bpred squash_req` ×2, `commit interrupt_in`) |
| R_FV12 | err | 3 | **YES** | non-constant construct initial value: `rob._state_squash_ranges`, `rob._state_fault_info`, `storage_manager._pair_out` |
| R34 | warn | 3 | – | gshare callee methods defined outside `construct()` (`_counter_at`, `_chkpt_ghr_at`, `_curr_ghr`) |
| R29 | warn | 1 | – | `fetch_cl.s.ftq_peek_reset` declared, never called/connected |

## 3. By file

| err | warn | gate | file | rules |
|---|---|---|---|---|
| 30 | 8 | FAIL | `rob_cl.py` | R14,R15,R17,R19,R23,R24,R32,R33,R_FV04,R_FV08,R_FV12,R_VAR |
| 23 | 1 | FAIL | `storage_manager_cl.py` | R14,R17,R21,R24,R_FV01,R_FV02,R_FV12,R_VAR |
| 17 | 0 | FAIL | `per_thread_fetch_cl.py` | R17,R_VAR |
| 12 | 1 | FAIL | `bac_cl.py` | R14,R23,R24,R_FV02,R_VAR |
| 11 | 16 | FAIL | `sq_store_cl.py` | R14,R15,R24,R32,R33,R_FV04,R_FV08,R_VAR |
| 9 | 8 | FAIL | `commit_cl.py` | R14,R17,R20,R32,R33,R_VAR |
| 7 | 0 | FAIL | `rename_cl.py` | R24,R_FV02,R_FV04 |
| 6 | 5 | FAIL | `bpred_unit_cl.py` | R15,R20,R26,R32,R33,R_VAR |
| 5 | 3 | FAIL | `lsq_parent_cl.py` | R17,R32,R33,R_FV08 |
| 4 | 6 | FAIL | `lq_core_cl.py` | R24,R32,R33,R_FV08,R_VAR |
| 3 | 8 | FAIL | `dtlb_probe_cl.py` | R32,R_FV08 |
| 2 | 4 | FAIL | `gshare_cl.py` | R19,R26,R33,R34 |
| 2 | 1 | FAIL | `csr_file_cl.py` | R23,R32 |
| 2 | 0 | FAIL | `bimodal_cl.py` | R19,R26 |
| 2 | 0 | FAIL | `ras_cl.py` | R19,R26 |
| 1 | 1 | FAIL | `btb_cl.py` | R23,R32 |
| 1 | 0 | FAIL | `indirect_pred_cl.py` | R26 |
| 1 | 0 | FAIL | `int_iq_cl.py` | R_VAR |
| 1 | 0 | FAIL | `mem_iq_cl.py` | R_VAR |
| 1 | 0 | FAIL | `tage_cl.py` | R26 |
| 0 | 2 | ok | `read_operand_base_cl.py` | R32 |
| 0 | 2 | ok | `write_back_cl.py` | R32 |
| 0 | 1 | ok | `decode_cl.py` | R32 |
| 0 | 1 | ok | `fetch_cl.py` | R29 |

## 4. Natural problem clusters (for Phase-1 dispatch)

Grouped so that each cluster is one analyzer, and cross-cluster file overlap is
explicit (merge order matters where listed):

- **C1 diag-counter vars** — `_diag_*` / `_df_*` in `commit_cl`, `int_iq_cl`,
  `lq_core_cl`, `mem_iq_cl`, `sq_store_cl`, `rob_cl`, `bac_cl._vand_pair_state`,
  `storage_manager._pair_out`. R_VAR + R14 + R33 (R_FV12 for `_pair_out`).
  Likely one design decision: give the diagnostic scaffolding a recognized
  prefix or an explicit `cfg`/waiver policy. Touches 7 files.
- **C2 `per_thread_fetch_cl` icache-buffer writer split** — 15 R_VAR + 2 R17.
  `_next_icache_buf_*` written by both callee methods and `@update_ff`;
  `_pending_fetch_buf_fault*` unreset; `_next_icache_buf_fault_addr` reset ≠
  init. One file, one redesign.
- **C3 `FaultInfo()` / dataclass construction in update blocks** — R_FV08 (×10
  of 14) + the R32 `FaultInfo()`/`VMContext()`/`BPUSquashResp()` warnings.
  Spans `rob`, `sq_store`, `lq_core`, `lsq_parent`, `dtlb_probe`, `commit`,
  `csr_file`, `write_back`, `read_operand_base`, `bpred_unit`. Needs one
  mechanism (pre-allocated `state_fault_info` struct + field writes, or a
  construct-level `const_func` factory) applied at ~20 sites.
- **C4 `print()` in `@update_ff`** — 4 sites (`lq_core:3313`, `rob:1752/1869`,
  `sq_store:2926`). Guard behind a `cfg`/assert or move to `@update_once`.
- **C5 `storage_manager_cl` unbounded structures** — `while` ×2 (R21/R_FV01),
  `_pair_cur.append()` ×6 (R24), `_pending_pp*_tid` reset ≠ init (R17 ×2),
  `range(i+1)` (R_FV02), `_pair_out` (R_VAR/R14/R_FV12). Highest coupling to
  BPU correctness; ADR-0023/0042/0043 territory.
- **C6 linked-list/range iteration in `rob_cl`** — `for _r in _ranges` ×4
  (R23), `enumerate(...)` (R23), `_ranges.append()` (R24), ListComp ×2
  (R_FV04), `_state_squash_ranges`/`_state_fault_info` init (R_FV12, R17),
  `_pending_set_end_of_bb` reset (R17 ×2). `rob_cl` also carries C1/C3 sites →
  **conflicts with C1/C3**; needs its own merge order.
- **C7 dynamic lists + comprehensions in `rename_cl` / `bac_cl` / `sq_store`** —
  R24 `.append()` (rename ×2, bac ×4, lq_core/sq_store `_parts` ×2), R_FV04
  ListComp (rename ×3, sq_store ×1), R23 non-`range` loops (bac ×4), R_FV02
  non-constant bounds (rename ×2, bac ×1).
- **C8 BPU callee-writes-state cluster** — R19/R26 in `bimodal`, `gshare`,
  `ras`, `indirect_pred`, `tage`, `bpred_unit` (`s.chkpt.clear()` /
  `s.ckpt_sram.clear()` / `ckpt_head()` direct calls, `_squash_to_req_method`
  writes), R15 `_state_last_placeholder_bb_idx` in `@update_once`, R20
  `squash_req` rdy guard, R34 gshare out-of-construct methods, R33 `chkpt`
  strings. Overlaps `bpred_unit_cl` with C1/C3.
- **C9 pending-reset completeness (`commit_cl` / `lsq_parent_cl`)** — R17 ×10:
  `_pending_interrupt` reset ≠ init, `pending_insert_{load,store}_*` unreset,
  `_next_cmt_simple_bb_idx`/`_next_bc_*` unreset; R20 `interrupt_in` rdy.
- **C10 misc one-offs** — `fetch_cl.s.ftq_peek_reset` unused (R29),
  `btb_cl._l2b_key()` external (R32/R23), `csr_file` R23 loops,
  `commit_cl:1342 open()` (R32 — debug file I/O in `up_commit`, must be removed
  or moved out of the update block).

## 5. Files outside `o3/` (in scope only if the gate is widened)

`pyo3_cpu_cl.py` + `pyo3_mmu_cl.py` → **7 errors, 8 warnings**: R26 `s.core.get_pc/set_pc/get_reg/set_reg`
direct calls ×4, `pyo3_mmu_cl` `s.bridge` / `s.ifetch_req_ready` /
`s.dmem_req_ready` R_VAR, R29 unused MMU response ports, R30/R31 warnings.

## 6. Waiver state

The tree already carries **137 `# cl_check: allow`** comments (heaviest:
`lq_core` 24, `rename` 17, `iew` 16, `sq_store` 9, `read_operand_base` 9).
Running with `--no-suppress` adds only **2** violations (both R_VAR), so the
existing waivers are not masking the current backlog — the 208 are what the
model actually looks like today. FV rules are non-waivable by design, so the
33 `R_FV*` errors cannot be waived at all.
