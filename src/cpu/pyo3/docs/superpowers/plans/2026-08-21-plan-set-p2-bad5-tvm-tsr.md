# Plan-Set: rv64mi-p-illegal bad5 — MSTATUS.TVM/TSR conditional illegal-instruction trap

**Date:** 2026-08-21
**Analyzer:** analyzer-p2-bad5 (run_00009)
**Grill decision:** Split — sfence.vma/TVM + satp/TVM in FUPool post-compute; sret/TSR in `Sret.compute()`.

## Problem

rv64mi-p-illegal FAILs (exit=5 = TESTNUM=5 = bad5) after the P1 interrupt-priority reorder fix
(committed `000efb6894`) broke the SSIP livelock. Root cause: the CL FUPool has no
MSTATUS.TVM/TSR conditional illegal-instruction trap. In S-mode (priv=PRV_S=1) with
MSTATUS.TVM=1, `sfence.vma` (bad6, 0x80000268) executes as a legal no-op instead of trapping.
The same gap affects `satp` reads (TVM=1, bad7) and `sret` (TSR=1, bad9). Spike traps on all
three; CL traps on none. The test path is bad6→bad7→…→bad8→bad9→skip_bare_s→PASS.

## Root cause (confirmed)

FUPool `validate_csr_access_for_prv` only checks CSR existence + min_priv + read-only + RV-type.
No TVM gate for satp, no notion of sfence.vma/sret. The FUPool post-compute fault-injection
block (handles mstatus.FS-off and CSR-legality) does not check TVM/TSR bits.

Evidence (P2_DEBUG): `mn=sfence_vma pc=0x80000268 priv=1 mstatus=0xa00100088 TVM=1 TSR=0`
Spike traps at epc 0x80000268 (illegal instruction); CL commits it as legal no-op → j fail.

## Mechanism (authorized — implementer realizes ONCE, translation-only)

### Invariant (RISC-V Privileged ISA §3.1.6.1, §3.1.6.4, §4.2.1)

When effective privilege is S-mode (PRV_S=1):
- **MSTATUS.TVM=1** → `sfence.vma` and `satp` (CSR 0x180) read/write raise illegal-instruction trap (mcause=2).
- **MSTATUS.TSR=1** → `sret` raises illegal-instruction trap (mcause=2).
- M-mode never gated. TVM=0/TSR=0 S-mode never gated.

### Part A: ReadOperandBaseCL — capture mstatus.TVM/TSR at Execute

File: `o3/read_operand_base_cl.py` (up_process, SYSTEM_PRIV ~309–326 and CSR ~338–369).
Capture `inst.mstatus_tvm = (mstatus>>20)&1` and `inst.mstatus_tsr = (mstatus>>22)&1` alongside
existing `inst.priv_mode`. Gate to SYSTEM_PRIV (sfence.vma/sret) and CSR (satp). Reuse the
same `csr_read(tid, 0x300)` call — no extra CSR read port, just wider extract.

### Part B: FUPool post-compute — sfence.vma/TVM + satp/TVM fault injection

File: `o3/fu_pool_cl.py` (up_execute, post-compute block ~817–879, after FS-off + CSR-legality).
Add two predicates:
1. `priv==PRV_S AND mstatus_tvm==1 AND category==SYSTEM_PRIV AND mn==sfence_vma` → fault_detect=True
2. `priv==PRV_S AND mstatus_tvm==1 AND category==CSR AND csr_num==0x180 (satp)` → fault_detect=True
Both set `fault_type=FAULT_TYPE_ILLEGAL_INSTRUCTION`. TVM trap takes precedence over normal
sfence.vma execution; `fault_detect=True` suppresses the normal path.

### Part C: Sret.compute() — sret/TSR=1 fault injection

File: wherever `Sret.compute` lives (check if generated or hand-written override).
Add: `if priv_mode==PRV_S AND mstatus_tsr==1: fault_detect=True` alongside the existing
U-mode fault (`if priv_mode==PRV_U: fault_detect=True`).
**WARNING (Trap #1):** `pyisa/out/` files are generated — check whether Sret.compute is in a
generated file or a hand-written override. If generated, change the source template.

## Cross-fix conflicts

None. Touches `read_operand_base_cl.py`, `fu_pool_cl.py`, possibly `pyisa/out/` — no overlap
with committed auipc/rvc/P1 fixes.

## Repro + validation

Repro (FAIL): `PYO3_PYMTL3_COPY=$PWD/sa-p2-bad5-pymtl3 PYMTL3_DETERMINISTIC_SCHED=1
PYMTL3_SCHED_PERM_SEED=0 python3 tools/sched_bisect/pyo3_run_one.py rv64mi-p-illegal --max-cycles 60000`

Validation:
- `rv64mi-p-illegal` → PASS (exit≠5; bad6→bad7→bad8→bad9→skip_bare_s→gp=1).
- Regression: `sfence.vma`@0x80000258 + `csrr satp`@0x8000025c with TVM=0 must NOT trap.
- No regression in rv64mi/rv64si/rv64ui CSR/system tests.
- rv64ui-p-auipc PASS, rv64uc-p-rvc PASS.

## Spec/ADR ref

- FUPool_Block_Spec §2.4 (spec gap: no TVM/TSR mention — recommend amending §2.4).
- ADRs: ADR 0006, ADR 0012 / pyisa ADR 0002.
- RISC-V: Privileged ISA §3.1.6.1 (TVM/TSR), §3.1.6.4 (SRET), §4.2.1 (SFENCE.VMA).
