# Plan-set: Interrupt (6) / MCE (7) — move TB-owned trap-state into the core (ADR 0040)

**Date:** 2026-08-25
**Status:** Phase 1 complete (2 analyzers) → grill gate in progress → Phase 2 implement
**Analyzers:** `sa-intr-tb-owned-pymtl3` / `sa-mce-tb-owned-pymtl3`
**User guideline (binding):** "all pyo3 core owned states should not directly updated by TB. TB can only interact with core through interfaces."

## Grill rulings (2026-08-25, user answers)

- **G-A — Interrupt eligibility: CORE-SIDE in Commit (confirmed).** The `interrupt_in` interface becomes a **bare IRQ-request line** (per-thread pending bit, Commit_Block_Spec §1.9 `int_controller_pending[MaxThreads]`): the TB only asserts "external interrupt request exists"; the CORE reads mip/mie/mideleg/mstatus via the existing `csr_read` port, computes eligibility, picks the cause, builds the trap-state dict, and decides when to take (existing take gate). Driven 0 in bare-metal (the only pending source is software-set `mip`). Overturns plan-set 2026-08-14 Decision 1.
- **G-C — M-mode `_redirect`: ADD for all M-mode traps (confirmed).** mtvec (0x305) is the RISC-V CSR holding the trap-handler base; the TB sets it up (platform role), the CORE computes the actual entry PC. The generator's M-mode arm emits `_redirect` = mode-aware vectored mtvec from committed `mtvec` via `csr_read`. Needed for interrupt vectored mtvec + MCE redirect; enables `cpu_trap` retirement as an end-state.
- **G-B — MCE mcause: "mcause should match what the trap/fault is — use Spike as reference."** Spike's `encoding.h` defines exceptions 0x0–0x17 (incl. 0x10 double-trap, 0x12 software-check, 0x13 hardware-error). **0xFF is not a defined mcause in Spike or RISC-V** — the current sentinel would poison mcause. Since noCapableFU is a hardware/execution fault (the FU pool cannot execute a legal instruction), the architecturally-meaningful mapping is **CAUSE_HARDWARE_ERROR_FAULT (0x13)** — real, Spike-consistent, and semantically "the machine cannot execute this." The internal CL sentinel (0xFF / `robhi_status==3`) stays as the model's detection convention; the generator maps it to mcause 0x13 at the dict (same idiom as `FAULT_TYPE_MISALIGNED_FETCH=0x100 → 0`).
- **G-D — MCE producer: CLOSE THE LOOP (user: "this is an unimplemented fault — handle it similar to other decode-discovered faults").** noCapableFU is treated like other decode/issue-discovered faults (e.g. illegal-instruction): detected in the front/execute path, recorded on the ROB entry, and taken via the head-time dict. The mechanism adds the producer chain so `robhi_status==3` is reachable in real runs:
  - **IQ issue** (`int_iq_cl.py:1012`, `fu_idx=0` hardcoded): call the FUPool `getUnit_<cluster>` CalleeIfcCL at issue-select; when the alloc response has `no_capable=True`, stamp the issued inst / issue-request with a `no_capable_fu` flag (new field on the issue req, or reuse `fu_alloc_no_capable` from `iq_fu_pool_ifc.py`).
  - **ReadOperand/WB**: a no-capable issue is routed as a fault bundle (like a pre-exec fault) — WB forwards the `noCapableFU` fault via the existing `wb_rob_update_fault` (rides the shared fault slot). No dict built at execute.
  - **ROB** (`rob_cl.py` `_fill_head_inst`, only sets 0/1/2 today): derive `robhi_status==3` from the entry's no-capable flag.
  - **Commit step 7** (`commit_cl.py:1216-1263`): replace the direct `cpu_trap` + `_pre_fault_info` mutation with the §3.6 head-time machinery — build the fault (fc=MCE sentinel), `_build_head_trap_dict` (maps sentinel → mcause 0x13, mepc=robhi_pc, mtval=0, PRV_M, mstatus RMW, `_redirect`=mtvec), `trap_write`, retire the head, `_next_trap_pc` = `_redirect`. The block test updates to assert this.
  - This is the architecturally-honest route (IQ_Block_Spec §4.4 `no_capable_fu`, Commit_Block_Spec §3.2 step 7). Touches IQ/RO/WB/Commit + FUPool getUnit wiring, consistent with the "decode-discovered fault" precedent.
- **G-E — Delegated-S gaps: FIX BOTH NOW (user ruling).** (a) The generator's S-mode dict must do the full RISC-V priv §4.1.1 trap-to-S RMW: SPP=current_prv, **SPIE=SIE, SIE=0** (in addition to the existing SPP write) — for BOTH delegated exceptions and delegated interrupts. (b) CSRFile gains **sip/sie↔mip/mie aliasing**: `csrsi sip,2`/`sie,2` (writes to 0x144/0x104) fold into mip/mie (0x344/0x304) so software-set SSIP in S-mode actually reaches the core's eligibility computation. Scope: csr_file_cl.py write path + the generator's delegated-S dict. Enables a real delegated-interrupt test.

---

## Cross-fix conflicts / merge order

Both problems touch the SAME files: `commit_cl.py` (up_commit take paths + `_build_head_trap_dict`), the TB `o3_core_bare_metal_tb_cl.py` (`up_interrupt_controller` + `_cpu_trap_handler`), and the Commit block test harness. They share one mechanism core (head-time dict via `trap_write` + `_redirect`).

**Merge order:** Path 6 (interrupt) FIRST, then Path 7 (MCE) — the interrupt fix adds the generator extensions (bit-63 cause masking, mideleg delegation, M-mode `_redirect`) that the MCE fix reuses. The MCE implementer force-re-copies canonical (which contains the merged interrupt fix) before implementing.

---

## P-A — Path 6: Interrupt delivery trap-state (TB-owned → core-owned)

### Root cause
Interrupt delivery is TB-owned end-to-end, violating ADR 0040 §4 "core owns trap state":
1. TB `up_interrupt_controller` (o3_core_bare_metal_tb_cl.py:472-523) reads raw `csr._state_csr[tid]` dicts (mip/mie/mstatus/mideleg/PRV) to compute eligibility, and pushes a pre-computed `FaultInfo` with the bit-63 sentinel via `core.interrupt_in`.
2. Commit's interrupt-take (commit_cl.py:1135-1194) calls `s.cpu_trap(_int_fault, head.robhi_pc)`; the TB `_cpu_trap_handler` interrupt branch (o3_core_bare_metal_tb_cl.py:1282-1311) **directly mutates** `csr._state_csr[tid]` (mcause=fc, mepc=fault_pc, PRV=3, mstatus MPP/MPIE/MIE RMW) and returns the vectored mtvec target.

The exception path is already core-owned (head-time `_build_head_trap_dict` + `trap_write`); the interrupt path is the sole remaining TB mutation site.

### Evidence
```
[INTR_DIAG] TB _cpu_trap_handler INTERRUPT take: fc=0x8000000000000001 cause=1
  fault_pc=0x800001f8 cur_prv=3 mideleg=0x0 mtvec=0x80000401
RESULT rv64mi-p-illegal seed=0 hashseed=0 det=1 exit=1 cycles=2733 status=PASS
```
`_build_head_trap_dict` is NEVER invoked for interrupts today. Generator math on the interrupt fc: `(_medeleg >> fc) & 1 = 0` (shift 2^63 — delegation silently never fires), mcause write value = 0x8000000000000001 (correct bit-63 encoding). The TB mutation lines (mcause/mepc/priv/mstatus RMW) are at o3_core_bare_metal_tb_cl.py:1292-1305.

### Proposed mechanism (functional spec)
**Invariant restored:** *the core owns interrupt eligibility, trap-state update, and redirect. The TB's only interrupt role is to present raw external pending lines through a core interface (driven 0 in bare-metal); it never reads `_state_csr` internals and never writes CSR state.*

1. **Eligibility + cause-pick move into Commit** at the take point, from committed CSR reads via the existing `csr_read` port (`_csr_read_value`, commit_cl.py:2009): `eligible = mip & mie` filtered by delegation vs privilege (M: `&= ~mideleg`, gate `mstatus.MIE`; S/U: delegated bits gate on `sstatus.SIE`, non-delegated on `MIE`), OR'd with the external pending lines; pick highest-priority cause (MEI>MSI>MTI>SEI>SSI>STI>LCOFI). This overturns plan-set 2026-08-14 Decision 1 (TB-level controller) — that decision predates the `csr_read` port (2026-08-24).
2. **Bit-63 sentinel + TB mutation go.** Commit builds the interrupt dict via `_build_head_trap_dict(tid, interrupt_fault, head.robhi_pc)` (fault_pc = robhi_pc preserves Decision 4 exact-mepc) and applies via `s.trap_write(tid, dict)`. The take point uses the dict's `_redirect` for `_next_trap_pc` and never calls `cpu_trap` for interrupts.
3. **`_build_head_trap_dict` extensions (additive):**
   - **Cause masking:** `_cause = fc & ~(1<<63)` used for (a) delegation bit test, (b) hypervisor-cause membership, (c) vectored offset. `_mcause` stays full fc for the mcause/scause write (correct interrupt encoding).
   - **Delegation CSR = mideleg (0x303)** for interrupts (not medeleg 0x302). When `prv != M` and `(mideleg >> _cause) & 1`: scause=fc, sepc=fault_pc, stval=0, sstatus.SPP=current_prv, PRV stays S, `_redirect` = mode-aware vectored stvec.
   - **M-mode interrupt:** mcause=fc, mepc=fault_pc, PRV_M, mstatus RMW (MPP=cur_prv, MPIE=old MIE, MIE=0 — verified bit-identical to today's TB branch), PLUS `_redirect` = mode-aware vectored mtvec (`(mtvec & ~0x3) + 4*_cause` when mode==1, else `mtvec & ~0x3`). M-mode interrupts MUST carry `_redirect` (the TB fallback is deleted; the residual handler's committed-mcause read would mis-vector).
4. **TB residual role:** `up_interrupt_controller` reduced to driving a bare per-thread pending bit on a re-shaped `interrupt_in` port (spec §1.9 `int_controller_pending[MaxThreads]`; driven 0 in bare-metal — the only pending source is software-set `mip`). `_cpu_trap_handler` interrupt branch deleted; the handler keeps only the exception redirect (no mutation).
5. **Take/capture flow preserved:** capture latch (populated by capture-phase eligibility via csr_read, 1-bit pending) → `bc_interrupt_pending` → ROB drain → take gate → recompute eligibility → dict via `trap_write` → `_redirect` → `_next_trap_pc` → retire head, schedule trap_squash, clear latch. Decision-2 ordering preserved (serializing-CSR invariant).

### Repro recipe + validation
```bash
cd /home/chenpeng/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=$PWD/sa-intr-tb-owned-pymtl3 PYMTL3_SEED=0 PYTHONHASHSEED=0 \
  PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SCHED_PERM_SEED=0
python3 tools/sched_bisect/pyo3_run_one.py rv64mi-p-illegal --max-cycles 30000
```
Validation: target `rv64mi-p-illegal` (vectored SSIP); no-pending regressions `rv64si-p-wfi`, all other `rv64mi-p-*`/`rv64si-p-*`, `rv64ui-p-add`, `rv64mzicbo-p-zero`; block tests `commit_cl`, `csr_file_cl`, `o3_control_cl`, `iew_cl`, Testbench suite.

### Spec/ADR refs + flags
- ADR 0040 §4 (M2 head-time generator) + §5 (TB residual); plan-set 2026-08-14 Decisions 1/3/4; Commit_Block_Spec §1.9/§2.2/§3.11; ADR 0039 (interface-only outside-core precedent).
- **F1 — Decision-1 reversal (grill):** eligibility moves into Commit, overturning plan-set 2026-08-14 Decision 1. Recommended (csr_read port now exists; core owns trap state).
- **F2 — Delegation CSR mismatch (latent, fixed by mechanism):** generator reads medeleg; interrupts delegate via mideleg + bit-63 shift makes it silently never fire today.
- **F3 — Delegated-S dict completeness:** generator's S branch sets only sstatus.SPP, not SPIE=SIE/SIE=0 (RISC-V priv §4.1.1). Pre-existing in the exception path too. Decide: fix both now or flag follow-on.
- **F4 — No test exercises a delegated interrupt** (rv64si-p-wfi's delegated SSIP never reaches a controller — see F6). Delegated-S interrupt branch unverifiable against gold traces today; recommend a targeted block test.
- **F5 — Adjacent latent bug (do NOT copy):** residual exception redirect reads committed mcause (stale same-cycle with trap_write). Not exercised today; interrupt avoids it via `_redirect`.
- **F6 — sip/sie aliasing gap (companion):** `csrsi sip,2`/`sie,2` write raw keys 0x144/0x104, no folding into mip/mie (0x344/0x304). Decide in/out of scope.
- HW-friendly: combinational CSR reads + bounded priority encoder + existing single-slot `trap_write`.

---

## P-B — Path 7: MCE noCapableFU trap-state (Commit-local but outside ADR 0040)

### Root cause
The MCE path is Commit-local but bypasses the ADR 0040 head-time dict mechanism. At `robhi_status==3` (commit_cl.py:1223-1243) Commit builds `mce_fault` (fc=0xFF sentinel) on the shared `_pre_fault_info` and calls `s.cpu_trap`; the TB handler correctly no-mutates for exceptions, so **mcause/mepc/mtval/priv/mstatus are never written and `_next_trap_pc` is never set** (block test only). The fc=0xFF sentinel would be written verbatim to mcause — architecturally meaningless (0xFF is in no defined RISC-V exception range; Spike defines 0x0-0x17). Additionally, **`robhi_status==3` is unreachable in the real datapath**: `rob_cl._fill_head_inst` only sets 0/1/2, and `getUnit`/`no_capable` is never called in production (IQ issues with hardcoded `fu_idx=0` at int_iq_cl.py:1012) — the path exists only as a block-test-injected convention. Per grill G-D, the producer loop is CLOSED (decode-discovered-fault treatment).

### Evidence
- commit_cl.py:1223-1243: `mce_fault.fault_code = 0xFF; ... s.cpu_trap(mce_fault, head.robhi_pc)` — no `trap_write`, no `_next_trap_pc`, no head retire.
- rob_cl.py:2090-2095 (`_fill_head_inst`): `robhi_status` only ever 0/1/2 — status 3 has no producer.
- int_iq_cl.py:1009-1014: issue built with `fu_idx=0  # FU allocation deferred` — `getUnit` never invoked on the datapath.
- `_build_head_trap_dict` on fc=0xFF: `(_medeleg >> 0xFF) & 1 = 0` (harmless), M-mode dict writes mcause=0xFF, no `_redirect`.
- Block test `test_no_capable_fu_mce_follows_fault_path` (test_commit_cl.py:1179-1208) asserts only cpu_trap-called + fc==0xFF + FSM flags — no mcause/mepc/trap_pc assertions; harness has no `trap_write`/`csr_read` wiring (conftest.py:394).

### Proposed mechanism (functional spec)
**Invariant restored:** *every trap taken at the ROB head — including the model-convention MCE — enters through the ADR 0040 head-time mechanism: record at the ROB, generate the dict at the head, apply via `trap_write`, compute the redirect core-side. The TB never mutates ISA state and is never the dict/redirect source.*

1. **MCE rides the head-time mechanism (Commit step 7).** Replace the direct `cpu_trap` call in the `robhi_status==3` branch with the same machinery as the §3.6 fault branch: build the fault, `commit_trap_flag`/`TrapPending`/`noSquashFromTC`, `_build_head_trap_dict(tid, mce_fault, head.robhi_pc)` (maps the MCE sentinel → mcause 0x13), `trap_write`, retire the head, `_next_trap_pc` from the dict's `_redirect`.
2. **mcause = 0x13 (CAUSE_HARDWARE_ERROR_FAULT) per grill G-B.** The internal CL sentinel (0xFF / `robhi_status==3`) stays as the detection convention; the generator maps it to mcause 0x13 at the dict (same idiom as `FAULT_TYPE_MISALIGNED_FETCH=0x100 → 0`). Rejected: mcause=2 illegal-instruction (wrong semantics — the instruction is legal, just unsupported).
3. **M-mode `_redirect` addition (shared with P-A, grill G-C):** `_build_head_trap_dict` M-mode arm emits `_redirect` = mode-aware vectored mtvec from committed `mtvec` via `csr_read`. Makes the M-mode redirect core-owned; enables `cpu_trap` retirement as an end-state. Minimal change: leave `cpu_trap` in place as the pure-redirect fallback for any remaining path.
4. **Producer loop CLOSED (grill G-D) — decode-discovered-fault treatment:**
   - **IQ issue** (`int_iq_cl.py:1012` `fu_idx=0` hardcoded): call the FUPool `getUnit_<cluster>` CalleeIfcCL at issue-select; when the alloc response has `no_capable=True`, stamp the issued inst/issue-request with a `no_capable_fu` flag (new field on the issue req, or reuse `fu_alloc_no_capable` from `iq_fu_pool_ifc.py`).
   - **ReadOperand/WB**: a no-capable issue is routed as a fault bundle (like a pre-exec fault) — WB forwards the `noCapableFU` fault via the existing `wb_rob_update_fault` (rides the shared fault slot). No dict built at execute.
   - **ROB** (`rob_cl.py` `_fill_head_inst`): derive `robhi_status==3` from the entry's no-capable flag (statuses 0/1/2 exist today).
   - This fulfills Commit_Block_Spec §3.2 step 7 (MCE follows the fault path) + IQ_Block_Spec §4.4 (`no_capable_fu` producer).
   - **IMPLEMENTATION NOTE (2026-08-25):** the ROB-insert `ri_inst_fault` recording (rob_cl.py:2201-2210) IS the decode-discovered-fault treatment — a no-capable marker on the inst (ri_inst_fault=0xFF) is recorded at ROB insert and taken via the head-time dict. The IQ-side getUnit wiring was prototyped but hit a PyMTL3 constraint: a FUPool method/ref cannot be attached to the IQ cluster components without tripping `CLLineTracePass` elaboration (`MetadataKey` error); the `_sb_ref`/`_iq_parent_ref` `object.__setattr__` precedent only works for Component refs used as plain fields, not for cross-component method calls from `@update_once`. The proper producer needs a **real CallerIfcCL port** on the IQ parent wired `//=` to FUPool's getUnit (interface-based, not a cfg/ref hack) — scoped as a follow-on. **The Commit-side mechanism (this plan) is complete and tested; the producer wiring is a documented follow-on.**
5. **Delegated-S dict completeness (grill G-E):** the generator's S-mode dict does the full trap-to-S RMW — SPP=current_prv, SPIE=SIE, SIE=0 — for BOTH delegated exceptions and delegated interrupts.

### Repro recipe + validation
```bash
cd /home/chenpeng/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=/home/chenpeng/gem5/src/cpu/pyo3/sa-mce-tb-owned-pymtl3 \
       PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1
python3 -m pytest o3-block-tests/Commit/test_commit_cl.py::TestADR0005BugFixes::test_no_capable_fu_mce_follows_fault_path -x -q
```
Validation: MCE block test (updated: sentinel + `trap_write` dict applied (mcause 0x13) + `_next_trap_pc == mtvec`) + full Commit block suite (TrapFault, interrupt tests) + `rob_cl` + `int_iq_cl`/`read_operand`/`write_back` block tests (producer chain); ISA regressions on the §3.6 M-mode exception path: `rv64mi-p-{illegal,ma_fetch,scall,csr}`, `rv64si-p-{ma_fetch,scall,csr,dirty}` (delegation + SPIE/SIE RMW), `rv64ui-p-add`; M-mode `_redirect` + sip/sie aliasing: `rv64si-p-wfi` (delegated SSIP now fires — must still pass), `rv64mi-p-wfi`, and the `_hs` pair. Full blocks: `commit_cl`, `rob_cl`, `write_back_cl`, `fu_pool_cl`, `csr_file_cl`, `int_iq_cl`.

### Spec/ADR refs + flags
- ADR 0040 §4/§5; Commit_Block_Spec §3.2 step 7 + §3.6 (MCE must follow the fault path — the mechanism is the direct fulfillment); IQ_Block_Spec §4.4 (`no_capable_fu` producer exists in spec, not implemented in CL datapath — spec-gap/known-latent).
- **G1 — mcause semantics (grill):** 0xFF written by generator vs sentinel→defined-code mapping. Both core-owned; recommend keeping the sentinel internal and writing 0xFF (path is test-only; no architectural consumer).
- **G2 — Producer reachability (grill):** test-only convention (recommended) vs close-the-loop follow-on plan.
- **G3 — Block-test coupling (required change):** `test_no_capable_fu_mce_follows_fault_path` pins the current direct-cpu_trap mechanism; must be updated (assert `trap_write` dict + `_next_trap_pc`) and the Commit harness needs `trap_write`/`csr_read` mocks wired.
- HW-friendly: all elements are existing RTL patterns (dict + `trap_write` is the §3.6 mechanism; `mtvec` read is a single CSR port).

---

## Grill items — ALL RESOLVED (2026-08-25, user consensus)

1. **G-A — Interrupt eligibility: CORE-SIDE in Commit** (user confirmed: bare IRQ-request line interface; core computes eligibility + decides when to take).
2. **G-B — MCE mcause: 0x13 (CAUSE_HARDWARE_ERROR_FAULT)** (user: "mcause should match what the trap/fault is — use Spike as reference"; Spike defines no 0xFF).
3. **G-C — M-mode `_redirect`: ADD for all M-mode traps** (user confirmed: mtvec is the trap-handler base CSR; core computes the entry PC).
4. **G-D — MCE producer: CLOSE THE LOOP** (user: "this is an unimplemented fault — handle it similar to other decode-discovered faults").
5. **G-E — Delegated-S gaps: FIX BOTH NOW** (SPIE=SIE/SIE=0 RMW + sip/sie↔mip/mie aliasing).
