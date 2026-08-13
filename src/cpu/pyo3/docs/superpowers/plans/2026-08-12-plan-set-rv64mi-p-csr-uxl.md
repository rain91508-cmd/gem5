# 2026-08-12 Plan-set: rv64mi-p-csr FAIL exit=37 — mstatus UXL/SXL WARL

**Symptom:** `rv64mi-p-csr` FAIL `exit=37` (det=0 seed=0, cycles~399). Decoded:
`37 = (0x12<<1)|1` → TESTNUM 18. Test 18 (`rv64si/csr.S`) reads `mstatus`
(M-mode alias of `sstatus`) and expects `SSTATUS_UXL & (SSTATUS_UXL<<1) =
0x200000000` (UXL=2, RV64).

## Analyzer report (sa-csr-mi-pymtl3, complete)

**Root cause:** CSRFileCL `_state_csr[tid][0x300]` (mstatus) is a raw dict value
with **no UXL[33:32]/SXL[35:34] fields**. Reset = `0x1800` (MPP=M only). The
boot `csrwi mstatus, 0` (env/p/riscv_test.h:241) wipes the register raw to 0,
permanently destroying UXL/SXL. RISC-V §3.1.6.1 makes UXL/SXL **WARL** fields
that must read back `0b10` (2, RV64). Spike gold: `mstatus = 0x0a00000080`
(UXL=2, SXL=2, MPIE=1). Model returns 0 → test 18 fails.

**Evidence (first divergence):**
```
spike: (0x800001ac) csrr t1, mstatus  -> x6  0x0a00000080
spike: (0x800001bc) csrr a0, mstatus  -> x10 0x0a00000080; and a0,a0,a1 -> 0x200000000
model: 0x800001ac x6  0x0000000000000000   <- first observable divergence
model: 0x800001bc x10 0x0000000000000000
```
Diagnostic: CSRFileCL[0x300] `0x1800 →(csrwi 0)→ 0 →(csrs 0x1800)→ 0x1800
→(csrc t0=0x1800)→ 0`.

**Affected:** `csr_file_cl.py` (`_write_method`/`_read_method`, reset dict);
`o3_core_bare_metal_tb_cl.py` `_cpu_trap_handler` (direct `_state_csr[0x300]`
RMW writes). Secondary (out of scope): mret never fires cpu_trap → CSRFileCL
MIE/MPIE/MPP stale; pyisa `_csrs[2]` is a separate mstatus.

## GRILL DECISION (2026-08-12, user-approved)

**Write-side masking in CSRFileCL `_write_method`.** For csr_num==0x300
(mstatus), mask the write so UXL[33:32] and SXL[35:34] are **preserved**
(OR the current value with `0xA00000000` before storing, or mask the incoming
value to clear+re-OR the WARL bits). The reset value also gains the UXL/SXL
bits: `0xA00001800`.

**Key implication (user's choice vs analyzer's read-side rec):** write-side
masking does NOT cover the tb trap-handler's direct `_state_csr[0x300]` writes
(`_cpu_trap_handler` in `o3_core_bare_metal_tb_cl.py`). To keep the fix
consistent, the implementer MUST also apply the same UXL/SXL preservation at
the trap handler's direct mstatus RMW write (a second site). This is in-scope
(the analyzer flagged it).

**Mechanism (functional spec):**
1. `_write_method`: for csr_num==0x300, mask UXL/SXL = preserve current bits:
   `value = (value & ~0xA00000000) | (cur & 0xA00000000)` (or OR the current
   WARL bits in). Ensures csrwi/csrs/csrrc/csrrw cannot destroy UXL/SXL.
2. Reset dict: `0x300: 0xA00001800` (UXL=2<<32 | SXL=2<<34 | MPP=M).
3. TB trap handler `_cpu_trap_handler` direct mstatus write: apply the same
   UXL/SXL preservation (it does RMW on `_state_csr[0x300]` for MIE/MPIE/MPP).
4. No decoder.isa/phase_executor change (O3 CSR value flows from CSRFileCL).

## Validation set
- `rv64mi-p-csr` must PASS (exit=1).
- CSRFile block tests (`o3-block-tests/CSRFile/`) — the existing 11 + 3 new
  TestTwoWriterSlots must stay green.
- `rv64ui` sweep (regression).
- rv64mi-p-* trap/mstatus siblings where ELFs exist: breakpoint, illegal,
  mcsr, ma_addr, scall, sbreak, misaligned-ld/st, pmpaddr.
- Check `rv64si-p-csr` separately: it uses REAL sstatus (0x100), a separate
  storage key — the analyzer flags it as a latent bug (out of scope, but verify
  whether the alias matters; note in report if it fails and why).

## Spec/ADR
RISC-V unpriv §3.1.6.1 (mstatus UXL/SXL WARL); env/encoding.h
SSTATUS_UXL=0x300000000. FLAG: ADR 0011 documents default "mstatus=0" but the
implementation diverged to 0x1800; no ADR documents UXL/SXL WARL. This fix
adds the WARL semantics; note in the implementer report for a possible ADR
amendment.

---

## EXTENSION (2026-08-12, user-approved after plan gap): test-13 FS-trap gap

**Plan gap (implementer report):** after the UXL fix, rv64mi-p-csr progresses
exit=37→**exit=27 = TESTNUM 13** (test 13). Test 13 requires `fsw` with
mstatus.FS=off to raise an illegal-instruction trap; the O3 phased path runs
`Fsw.compute()` (no FS check) so the store executes instead of trapping.

**Analyzer (sa-csr-mi-pymtl3, complete):** `updateFPUStatus` is injected only
into FP `execute()` (FloatPhasedDeclare, fp.isa), never `compute()`, and never
into load/store templates (mem.isa) at all. `compute()` has no csr_val for FP
ops. Spike gold confirms `fsw` FS=off → `trap_illegal_instruction`.

**GRILL DECISION: FUPool-side FS check** (mirrors FUPool_Block_Spec §2.4
CSR-legality precedent):
1. `ReadOperandBaseCL.up_process`: for `IsFloating` ops (LSU_FLOAT_STORE/
   LSU_FLOAT_LOAD/FPU_*), read `inst.mstatus_fs = (s.csr_read(tid, 0x300)>>13)
   & 0x3` at Execute time (pattern of `inst.priv_mode`,
   read_operand_base_cl.py:314).
2. `FUPool.up_execute` after `result = inst.compute(operands)` (fu_pool_cl.py
   :702): if `inst.mstatus_fs == FPUStatus.OFF` → set
   `result.fault_detect=True; result.fault_type=FAULT_TYPE_ILLEGAL_INSTRUCTION`
   (mirror of CSR-legality block fu_pool_cl.py:725-745).
3. Existing propagation (bundle.fault_detect → WB wb_fault → ROB FaultInfo(2)
   → Commit mtvec mcause=2) handles the trap. Stores are commit-time (LSQ
   commit_stores) so memory untouched.
4. Covers fadd/fmul/FMA/FP ld/st uniformly. FS defaults 0 at reset — check on
   committed mstatus (serialize_after guarantees csrc retires before fsw).
**NO decoder.isa regen** (CL-side fix; out/ never edited directly).

**Spec gap (flagged):** FUPool §2.4 operand-dependent-fault list (misaligned
EA, illegal SRET) doesn't name FS=off; FS is a state-dependent fault, so per
ADR 0002 it belongs CL-side (FUPool) — needs a spec note/ADR amendment.

**Validation:** rv64mi-p-csr exit=1; rv64uf-p-fadd must NOT trap with FS
normal; rv64ud/uf sweep; CSRFile block tests; rv64ui sweep.

---

## EXTENSION 2 (2026-08-12, user grill): CSR serialize-after gap

**Plan gap (FS-trap implementer):** the FUPool FS-check faithfully implemented
but REGRESSED rv64mi-p-csr exit=27→25 (TESTNUM 12): the Execute-time
`csr_read(0x300)` reads committed mstatus, but the model has **no CSR
serialize-after** (`decode_cl.py:1289` sets it only for FENCE.I; pyisa CSR
`IsSerializeAfter=True` never propagated) → younger `Fmv_w_x` after `csrs
mstatus` reads stale FS=0 → false illegal-trap.

**Analyzer (sa-csr-mi-pymtl3, complete):** `decode_cl.py:1289` is FENCE.I-only;
the CSR idiom exists at 1226-1236 (opcode 0x73, funct3 ∈ {1,2,3,5,6,7}). The
full squash-after chain (decode:1289→rename:842→rob:2008→commit:1391) is live
and FENCE.I-proven; rename:2033 sets CSR ops can_commit=True (IsNonSpeculative)
so the squash fires promptly at head. Do NOT fold funct3=0 (mret/ecall/wfi —
separate trap/syscall paths).

**User grill question + answer — serialize-after scope:** "does CSR serialize-after
apply only to CSR writes? do implicit-fflags writers (flag-raising FP ops)
trigger serialization?" **Answer: NO implicit-writer serialization needed.**
- The decode fix serializes all 6 **CSR instructions** (csrrw/csrrs/csrrc/imm —
  all `IsSerializeAfter` + `IsNonSpeculative`), including fcsr-family (0x001/2/3).
- Flag-raising FP ops write fflags via the **renamed** D9 chain (FUPool
  result_data[fflags_dest] → fflags_write SRAM → cmt_csr_write at commit);
  fcsr-family CSR ops read the **renamed** fflags phys value
  (read_operand_base_cl.py:292-304), so they're ordered by the rename dependency
  (scoreboard/rename-map) — no serialize-after needed on that path.
- Only CSR *instructions* whose writes a younger inst reads via the archival
  path (`csr_read(0x300)` = mstatus/mepc/mtvec) need serialization — exactly
  what the decode fix provides.

**GRILL DECISION (user-approved):** extend `decode_cl.py:1287-1289` to set
`fd_inst_serialize_after` when `_opcode==0x73 and _funct3 in (1,2,3,5,6,7)` OR
the existing FENCE.I test — reusing the 1226-1236 idiom. rename/rob/commit
unchanged. This completes the FS-trap fix (rv64mi-p-csr exit 25→1).

**Validation:** rv64mi-p-csr exit=1; rv64ui sweep (CSR boot preamble — ~1-3
CSRs/test, one extra commit-time flush each, perf-only); rv64uf/ud sweep
(fcsr-family now serializes); rv64mi siblings; CSRFile block tests.

---

## EXTENSION 5 (2026-08-13, user grill): test-14 CSR read-only write trap

**Plan gap (MRET implementer):** rv64mi-p-csr reaches exit=29 (TESTNUM 14).
Test 14 requires `csrrw a0, cycle, x0` (write to read-only CSR) to trap; it
doesn't.

**Analyzer (sa-csr-mi-pymtl3, complete):** TWO independent defects.
1. `fu_pool_cl.py:771` hardcodes `is_write=False` → validate_csr_access_for_prv
   never applies its read-only check (riscv_isa.py:331). The comment's premise
   ("csr_write_valid=True for all CSR") is false.
2. `riscv_isa.py:264-268` marks 0xC00-0xC1F `read_only=False` (should be True).
   The write distinction lives in compute's `csr_write_valid` (Csrrw/Csrrwi:
   True; Csrrs/Csrrc: RS1!=0; Csrrsi/Csrrci: CSRIMM!=0) — no funct3 logic in
   runtime.py. Spike: ALL 0xC00-0xFFF read-only; misa WARL-writable (model has
   misa=True, wrong). Gold trace: csrrw cycle → trap_illegal_instruction.

**GRILL DECISION (user-approved): complete mechanism.**
1. `fu_pool_cl.py:771`: `is_write=getattr(req.inst, "csr_write_valid", False)`.
2. `_CSR_INFO`: 0xC00-0xC1F (and 0xC20-0xC3F) → `(3, True, ...)` read-only;
   misa 0x301 → `(3, False, ...)` writable.
3. No decoder.isa regen. Fault propagation proven (FS-trap precedent).

**Spec gap:** FUPool_Block_Spec §2.4 documents `is_write=False` on a false
premise — amend spec text + code comment. Also flag read_operand_base_cl.py:369
(wbinfo.csr_write_valid forced True for all CSR; pure reads fire no-op write —
out of scope) and coverage gap 0xC80-0xC9F cycleh absent (rv64mi-p-zicntr —
separate).

**Validation:** rv64mi-p-csr exit 29→? (a0 must be 255 after trap); stay green:
rv64mi-p-zicntr read-forms (csrrc/csrrs/csrrci/csrrsi x0/0 — must NOT trap),
rv64mi siblings, rv64ui sweep, FP sweep, CSRFile block tests; legal writes
(mscratch/mstatus/minstret) must NOT regress.

---

## EXTENSION 3 (2026-08-13, user grill): store-fault routing to WB

**Plan gap (CSR serialize-after implementer):** with UXL + FS-check + CSR
serialize-after all in place, rv64mi-p-csr reaches exit=27 (test 12 PASSES —
csrs serializes, fmv sees FS=3). Test 13 still fails: the FUPool FS-check fires
`FS_TRAP` on the fsw, but **zero CMT_FAULT commits for it** — the store's fault
is dropped at the FUPool→LSQ boundary (`fu_complete_lsq_store` passes no fault;
`execute_store_addr` has no illegal-instruction path). The store writes 0 to the
signature → `lw` reads 0≠1 → test 13 fails. The architectural intent (RISC-V
§3.1.6.3, test comment "make sure FP stores have no effect when mstatus.FS is
off") is a TRAP, so the store must never commit.

**User grill question — "why does the store have a fault?":** answered — the
fault is the architecturally-required FS=off illegal-instruction trap, not a
store error; the bug is purely that the store's fault doesn't reach the ROB.

**GRILL DECISION (user-approved): route faulted store bundles to WB.** In
FUPool mem-cluster completion (fu_pool_cl.py:1783-1792 `fu_complete_lsq_store`),
if a store bundle has `fault_detect`, route it to WB (`fu_complete`) instead of
the LSQ, so the existing `wb_fault → ROB FaultInfo(2) → Commit mtvec mcause=2`
path fires and the store never commits/writes memory. Applies to ALL faulted
mem-store bundles (FS-trap + any future store fault). FUPool_Block_Spec §2.4
operand-dependent-fault precedent.

**Validation:** rv64mi-p-csr exit=1; rv64uf/ud FP sweep (no false store traps);
rv64ui sweep; rv64mi siblings; CSRFile block tests; LQCore/LSQParent block
tests (store path unaffected for normal stores).
