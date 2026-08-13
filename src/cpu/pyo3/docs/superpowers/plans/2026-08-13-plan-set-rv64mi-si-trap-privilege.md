# 2026-08-13 Plan-set: rv64mi/rv64si privileged failures — trap/privilege arc

**Scope:** The 9 failing rv64mi/rv64si tests (privileged arc). Baseline (det=0):
rv64mi FAIL 2 (breakpoint exit=5, ma_fetch exit=17) + ERROR 1 (illegal);
rv64si FAIL 4 (csr exit=37, sbreak/scall exit=1339, wfi exit=1337) + ERROR 2
(dirty, icache-alias). 6 analyzers → 6 problems. Root causes are ALL in the
privileged/trap path (CSRFile, S-mode SYSTEM_PRIV, generated system `.isa`
bodies, testbench trap handler) — none are OoO-pipeline core issues.

**Cross-fix conflicts (read first):**
- **CONFLICT A — the `sepc` CSR key `0x140`(sscratch)→`0x141`(sepc) bug** is
  hit by BOTH `si-csr` (flag 1) and `si-trapreturn` (facet A). It's the SAME
  one-line fix in `read_operand_base_cl.py`. Assign to `si-trapreturn` (its
  primary), and `si-csr`'s plan depends on it.
- **CONFLICT B — `_cpu_trap_handler`** (testbench `o3_core_bare_metal_tb_cl.py`)
  is the shared trap entry. `si-trapreturn` (medeleg delegation) and the WFI
  fix both touch it. Assign all trap-handler edits to `si-trapreturn`.
- **CONFLICT C — SystemOp format / system `.isa` bodies** (`standard.isa`,
  `decoder.isa` wfi/sfence_vma): `si-trapreturn` (WFI-as-trap) and
  `si-privilege` (sfence_vma `xc.do_fence` crash) both edit these. Assign WFI
  to `si-trapreturn`, sfence_vma to `si-privilege` — distinct lines.
- **CONFLICT D — CSRFileCL** (`_write_method`, `_CSR_INFO`): `mi-breakpoint`
  (trigger CSRs), `mi-mafetch` (misa WARL), `si-csr` (sstatus alias) all add
  WARL/masking there. Same file, distinct CSR numbers — merge in order, watch
  for the shared `_write_method` WARL idiom.

## Problem 1: mi-breakpoint — trigger CSRs absent (exit=5)

**Root cause:** `csrw tselect, x0` false-traps (illegal) because trigger CSRs
(tselect 0x7a0, tdata1-4 0x7a1-4) absent from `RiscvISA._CSR_INFO`. Spike
implements MCONTROL triggers; the write succeeds and the test proceeds. The
EBREAK instruction path is NOT the bug (sbreak PASSes).

**Mechanism (GRILL DECISION 1: FULL MCONTROL IMPL — user chose over stub):**
Implement functional MCONTROL hardware breakpoints: add tselect/tdata1-4
(0x7a0-0x7a4) to `_CSR_INFO` as fully-functional M-mode writable CSRs with
proper WARL semantics; implement **trigger matching in fetch/LSU** (address
match on tdata2 when tdata1.type=6 MCONTROL, mode/action fields), **raise
trap_breakpoint mcause=3**, and **mepc-on-trigger semantics** (mepc = the
triggered instruction's PC). Do NOT add tcontrol (0x7a5) — Spike traps on it.
This is a real feature, not a stub. Substantial — spans CSRFile, fetch, LSU,
and the trap path. Test must PASS via actual trigger functionality (the test
arms a trigger, executes the matching address, and expects a breakpoint trap).

## Problem 2: mi-mafetch — misa.C WARL write-ignore (exit=17)

**Root cause:** `csrci misa,4` at a PC where the next fetch is 2-mod-4 wrongly
clears misa.C in the model (RISC-V WARL: the write must be silently ignored
when clearing C would violate IALIGN=32 at the next fetch). Plus a cascade:
the mret to 2-mod-4 mepc with C cleared must mask mepc[1].

**Mechanism (localized, in-spec):**
1. PRIMARY — FUPool CSR post-processing: if `csr_num==0x301` clears bit 4 and
   `(inst.npc % 4) != 0`, OR the old C bit back (idiom of the mstatus UXL/SXL
   WARL preservation).
2. SECONDARY (required for PASS) — pre-read misa.C for mret; when trap_type==
   MRET and C==0, return target = `mepc & ~0x2`.
3. **Fetch-misalignment trap (GRILL DECISION 3: INCLUDE — not deferred):**
   implement the instruction-fetch misalignment trap: IALIGN check in fetch
   (`per_thread_fetch_cl.py`), new fault type + fault injection at fetch/
   branch-target, commit routing for the new fault type (collides with the
   existing `fault_code==0 ⇔ return-from-trap` encoding — must resolve),
   and a Fetch_Block_Spec change (minInstSize currently assumes RVC-always-on).
   This is a real spec change, in-scope for this plan.

## Problem 3: mi-illegal — compute() raises IllegalInstFault (ERROR)

**PLAN-GAP REVISION (2026-08-13, re-analyzed — in-spec, no re-grill):** the
FUPool try/except fix (implemented, ERROR→FAIL) plus a dispatch-side fix is
needed for full PASS. bad2's `.word 0` is fetched as TWO 16-bit halves; the
FIRST (machInst==0, pc=0x800001a4) is swallowed by `dispatch_cl.py:442`'s
`if real_inst is None and mach_inst != 0:` guard (conflates machInst==0 with
pipeline bubble — but there IS no bubble at dispatch, ri_valid already gates),
so the fault lands at the SECOND half (mepc=0x800001a6) while Spike traps at
0x800001a4. **REVISED MECHANISM (in-spec):** drop the `mach_inst != 0`
conjunct → `if real_inst is None:`. `decode_inst(0x0)` → C_addi4spn (reserved)
→ compute raises → existing try/except → fault at mepc=0x800001a4. Fixes
bad2/bad5/bad8. Must re-run Dispatch block tests (they inject static_opcode=0
dicts — after the change they re-decode but dispatch overwrites fields from
the dict, assertions should hold).

**Root cause:** reserved `0x0000` (c.unimp) → `C_addi4spn.compute()` raises
`IllegalInstFault` as a Python exception; FUPool calls `compute()` with no
try/except → escapes sim → ERROR. The model's illegal-trap convention is
fault-flags-on-result, not exceptions.

**Mechanism (recommended):** in `fu_pool_cl.py method(req)`, wrap `compute()` in
`try/except IllegalInstFault`, synthesize duck-typed fault result
(`fault_detect=True, fault_type=2`), fall through to existing extraction/fault
path → traps at Commit. Placed beside the existing FS=off/CSR-legality blocks.

**FLAG (grill):** alternative is fixing pyisa `.isa` to return fault-flags
(ADR 0012 / pyisa ADR 0002 say compute should return, not raise) — deeper,
invasive. Recommended: localized FUPool catch. Also: test has 7 illegal
sub-tests; crash fix covers bad2/bad5/bad8; bad6 (sfence.vma), bad7 (csrr satp),
bad9 (wfi) are TVM/context-dependent with SEPARATE mechanisms.

## Problem 4: si-csr — sstatus↔mstatus alias missing (exit=37)

**Root cause:** `csrr a0, sstatus` reads `_state_csr[0x100]` → absent → 0.
Architecturally sstatus is the S-mode view of mstatus (must return UXL=2 →
`0x200000000` at test 18). Prior rv64mi arc flagged this as latent.

**Mechanism:** CSRFileCL sstatus↔mstatus aliasing (mirror FP-CSR fflags/frm/
fcsr alias): read 0x100 = `mstatus & 0x80000003000DE122` (RV64 sstatus mask);
write 0x100 folds into mstatus (0x300) with RW mask, then existing UXL/SXL
WARL preservation. Never create a 0x100 key. (Depends on CONFLICT A: the sepc
0x141 fix from si-trapreturn is also needed for full PASS.)

## Problem 5: si-trapreturn — S-mode SYSTEM_PRIV unimplemented (exit 1339/1337)

**Root cause:** three facets of the unimplemented S-mode trap/return path:
(A) SRET reads sepc from `0x140` (sscratch) not `0x141` (sepc);
(B) no medeleg delegation — S-mode EBREAK/ECALL go to M-mode mtvec;
(C) WFI misclassified as a trap (`fault_detect=True`) → Commit traps instead
of retiring the no-op.

**Mechanism (3 parts):**
1. **(A) sepc key fix** — pre-read sepc from `0x141` (CONFLICT A, owns it).
2. **(B) medeleg delegation** in `_cpu_trap_handler`: if medeleg (0x302) bit
   for `fc` set + trap from S/U, write scause/sepc/SPP, keep PRV S, redirect
   stvec. (CONFLICT B — owns all trap-handler edits.)
3. **(C) WFI no-op** — exclude WFI from the SystemOp fault-marking branch so
   it retires at PC+4. (CONFLICT C — owns WFI.)

**FLAGS:** spec-vs-code divergence (ADR 0012/pyisa ADR 0002 say unconditional
traps dispatched by Commit reading op_class; impl diverged into compute/fault);
SRET/MRET share MRET-only `fc==0` handler (latent); a medeleg delegation ADR
warranted if implemented.

## Problem 6: si-privilege — sfence_vma compute() crash (ERROR ×2)

**Root cause:** `Sfence_vma.compute()` contains raw gem5-style `xc.do_fence(...)`
left verbatim by codegen → `NameError: 'xc' is not defined` at the first
sfence.vma in each test. Same class of bug as the Z-suite codegen gap.

**Mechanism (crash fix, in-scope):** rewrite sfence_vma (+ hfence_vvma,
hfence_gvma) bodies in `decoder.isa` to pure phased no-op returning
`SystemPrivResult()`; regen. (CONFLICT C — owns sfence_vma.)

**GRILL DECISION 2: FIX CRASH + DEFER VM (user chose).** After the crash fix
both tests go ERROR→FAIL (dirty exit=7, icache-alias exit=5). Mark both
`rv64si-p-dirty` and `rv64si-p-icache-alias` as **known-unsupported (needs
functional Sv39 VM)** in status.md — the testbench uses an identity TLB; real
PASS requires page walks, PTE A/D maintenance, and VA aliasing (major scope,
deferred). Update the Test Status table + Planned-next-tasks accordingly.

**FLAG:** codegen silently leaves unmapped `xc.*` — a generator-time residual-
`xc.` guard would catch this class at build (worth a follow-up).

## NEW PROBLEM 7: MRET double-squash double-free (2026-08-13, this arc)

**Root cause:** return-from-trap extractor (`phase_executor.py _extract_system_priv`
L1326-1332) sets BOTH `branch_taken=True` (IEW mispredict redirect) AND
`fault_detect=True` (Commit trap) → two same-SQ squash walks; the ROB
`squash_seq == SQ` guard conflates squash *value* with squash *event* → second
walk re-frees phys regs → FreeList double-free. Pre-existing (exposed by the
mi-illegal dispatch fix; rv64mi-p-csr hides it because its squashed entries
have num_dests=0). Spec gap: Commit §3.7 assumes one squash source per
instruction per cycle.

**GRILL DECISION 5 (user-approved, 2026-08-13): Option A — trap-only.**
Drop `branch_taken=True` from `_extract_system_priv`; return-from-trap is a
trap only (frontend redirect at commit-time trap squash, like ECALL). Matches
gem5 + pyisa ADR 0002 (MRET = unconditional trap via fault_detect only).
~trapLatency cycles wrong-path fetch (benign). Validation: rv64mi-p-illegal
PASS + rv64mi-p-csr + faulting-branch regression + random-schedule sweep.

**PLAN-GAP EXTENSION 1 (in-spec, 2026-08-13 — no re-grill):** the extractor
change alone is insufficient because FUPool's mispredict guard is
`if extracted.branch_taken or extracted.actual_target:` — the nonzero
`actual_target` (mepc) alone still sets `bundle.branch_mispredict=True` →
IEW squash still fires alongside the trap. **EXTENSION:** gate the FUPool
mispredict guard on `not bundle.fault_detect` too (execute-path fix; still no
ROB/commit/rename/free_list change). Empirically proven to eliminate the
double-free (test progressed past the MRET). **FLAG (secondary, pre-existing,
separate):** even with the double-free fixed, rv64mi-p-illegal cannot FULL
PASS because `test_vectored_interrupts` needs SSIP interrupt delivery
(mip.SSIP→interrupt) — the model has no interrupt source wired. Interrupt
delivery is a separate future mechanism.

**Recommended merge order** (updated):

1. **Problem 5 (si-trapreturn)** — owns the sepc 0x141 fix (A) that si-csr
   depends on; owns all `_cpu_trap_handler` edits; owns WFI. Merge first.
2. **Problem 4 (si-csr)** — sstatus alias on top of the sepc fix.
3. **Problem 1 (mi-breakpoint)** — CSRFile `_CSR_INFO` + WARL.
4. **Problem 2 (mi-mafetch)** — FUPool misa WARL + mret mask.
5. **Problem 3 (mi-illegal)** — FUPool try/except.
6. **Problem 6 (si-privilege)** — sfence_vma .isa body + regen. Independent.
7. Single regen for Problem 6; sync util/pyisa.

**GRILL DECISIONS (2026-08-13, user-approved):**
1. **mi-breakpoint → FULL MCONTROL impl** (not stub/skip). Real hardware
   breakpoint support: trigger matching in fetch/LSU, trap_breakpoint
   mcause=3, mepc-on-trigger semantics. Substantial feature — the trigger
   CSRs must be fully functional, not just present.
2. **si-privilege → fix crash, DEFER VM.** Fix sfence_vma `xc.do_fence` crash
   (ERROR→FAIL for dirty/icache-alias), then mark both tests known-unsupported
   (needs functional Sv39 VM; identity TLB). Update status.md.
3. **mi-mafetch → ALSO fix fetch-misalign trap.** Include the instruction-fetch
   misalignment trap (IALIGN check in fetch, new fault type + injection, commit
   routing, Fetch_Block_Spec minInstSize change) in this plan, not deferred.
