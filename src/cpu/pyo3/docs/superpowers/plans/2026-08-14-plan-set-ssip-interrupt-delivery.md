# Plan-Set 2026-08-14 — SSIP / Global-Interrupt Delivery (rv64mi-p-illegal)

> **Status:** INTERRUPT MECHANISM MERGED (2026-08-14) — see §7 Plan-Gap.
> Grill consensus reached (Decision 1-4, user-approved 2026-08-14).
> **Date:** 2026-08-14
> **Problem:** `rv64mi-p-illegal` TIMEOUT at `test_vectored_interrupts` (the only
> failing/timeout rv64 test per status.md; the LQ squash-walk and
> rv64si-p-dirty items are latent/pre-existing-verified, not active failures).
> **Analyzer:** `sa-ssip-delivery-pymtl3` (Phase 1) — root cause confirmed by
> gold-trace-first (Spike trace `spike-traces/rv64mi-p-illegal.trace`).

---

## 0. Cross-fix conflicts

Single-problem plan — no cross-fix conflicts. Files touched: `commit_cl.py`,
`o3_core_bare_metal_tb_cl.py` (TB), optionally `riscv_isa.py` (constant
only). No other analyzer/implementer runs concurrently on these files.

---

## 1. Root cause

The OoO core has **no interrupt source wired**. Commit's interrupt latch
(`_state_interrupt[tid]`, Commit_Block_Spec §2.2/§3.11) is never populated;
`_next_bc_interrupt_pending[tid]` is forced `False` every cycle
(commit_cl.py:517). The `mip & mie & mstatus.MIE` interrupt-pending
computation does not exist anywhere in the model. The fetch-side plumbing is
already implemented and dormant: `bc_interrupt_pending` → Fetch TrapPending
stall (Fetch spec §3.12) and the O3Control bridge (o3_control_cl.py:363) —
they just never receive a pending signal.

The test sets `mip=2` (SSIP), `mie=2` (SSIE), `mtvec=handler+1` (vectored),
`mstatus.MIE=1`, then spins on `j 0x800001f8`. Spike takes interrupt **#1**
(mcause `0x8000000000000001` = SSIP) at epc `0x800001f8` and redirects to
`0x80000404` = `mtvec_base + 4·1` (vectored). The CL model commits the spin-j
forever → TIMEOUT.

> **Correction to prior status note:** SSIP is mcause code **1**
> (`0x8000000000000001`), NOT 3. Code 3 (`…0003`) is MSIP. The analyzer
> verified this against the Spike trace.

## 2. Evidence (first divergence)

```
CL (commit log): commits csrsi mstatus,8 (MIE=1), then 0x800001f8 × 1582, never 0x80000404
Spike (line ~258): exception interrupt #1, epc 0x800001f8
                   → j 0x80000404  (vectored target = base 0x80000400 + 4·1)
```

## 3. Affected blocks/functions

| Block | Change |
|---|---|
| `o3/commit_cl.py` | **Primary.** `_next_interrupt` capture (`propagateInterrupt`), `_next_bc_interrupt_pending`/`_next_bc_clear_interrupt` drive, `processInterrupt` take hook at top of `commitInsts()` reusing the §3.6 fault/trap path (`cpu_trap` → TrapPending → trap_squash → `_next_trap_pc`). |
| `o3_testbench/o3_core_bare_metal_tb_cl.py` | `_cpu_trap_handler`: interrupt routing branch (mcause bit-63, mepc, MPIE/MIE/MPP, **vectored mtvec target**). |
| `o3/riscv_isa.py` | Optional: `FAULT_TYPE_INTERRUPT = 1<<63` sentinel constant (follows `FAULT_TYPE_MISALIGNED_FETCH = 0x100` convention). |
| Fetch / O3Control | **NO change — already implemented, dormant.** |

## 4. Proposed mechanism (functional spec)

### 4.1 Interrupt-pending computation

Inputs: `mip` (0x344), `mie` (0x304), `mstatus` (0x300), `mideleg` (0x303),
`prv` (MISCREG_PRV_KEY).

- `eligible = (mip & mie)`, filtered by delegation vs current privilege:
  - `prv == M` → `eligible &= ~mideleg`; gate = `mstatus.MIE`
  - `prv == S/U` → delegated bits gate on `mstatus.SIE`, non-delegated on `mstatus.MIE`
- Pick highest-priority enabled bit → code; emit
  `FaultInfo(fault_valid=True, fault_code=(1<<63)|code, fault_addr=0)`.
- (Only SSIP code 1 is enabled by this test; priority order not exercised.)

### 4.2 Capture (propagateInterrupt, commit up_commit start)

When pending and the latch is empty: latch the FaultInfo into
`_next_interrupt[tid]`; drive `_next_bc_interrupt_pending[tid] = latch.valid`.
This flows over the already-wired O3Control bridge to fetch, which enters the
already-implemented TrapPending stall (Fetch spec §3.12) → **ROB drains**.

### 4.3 Take (processInterrupt, before commitHead in commitInsts)

Gated `interrupt.valid && canHandleInterrupts && rob_is_empty &&
!iew_has_stores_to_wb && !committedStores` (spec §3.11 + deviation note).
**Reuse the §3.6 fault path verbatim**: `cpu_trap(interrupt_fault,
interrupted_pc)`, set TrapPending, `bc_trap_pending`, `noSquashFromTC`,
schedule trap_squash (trapLatency), `_next_trap_pc` = handler return,
`bc_clear_interrupt=1`, clear `_next_interrupt` to NoFault. The existing
trap-squash block (commit_cl.py:678-720) redirects fetch to the target.

### 4.4 Handler extension (TB `_cpu_trap_handler`)

Route on `fc & (1<<63)` → interrupt: `mcause = fc`,
`mepc = interrupted PC`, `mstatus: MPIE=MIE, MIE=0, MPP=prv`, return
**vectored target = (mtvec & ~0x3) + 4·code** when `mtvec` mode==1, else
`mtvec & ~0x3`. (Current exception path returns raw mtvec — wrong for
vectored mode; make it mode-aware.)

### 4.5 No-pending ⇒ no regression

When `(mip & mie & gate)==0`, `_next_bc_interrupt_pending` stays False, the
latch stays NoFault, the trap path is untouched — all 16 passing rv64mi +
rv64si 7/7 unaffected (they never enable mip&mie together with MIE).

## 5. Repro recipe + validation test set

```
cd /home/cp/gem5/src/cpu/pyo3 && PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SCHED_PERM_SEED=0 \
  PYO3_PYMTL3_COPY=$PWD/sa-ssip-delivery-pymtl3 \
  python3 tools/sched_bisect/pyo3_run_one.py rv64mi-p-illegal --max-cycles 30000
```
→ TIMEOUT today; must become PASS (tohost=1) after fix.

Validation set:
- **Target:** `rv64mi-p-illegal` PASS.
- **rv64mi other 16:** breakpoint, csr, ma_addr, ma_fetch, mcsr, pmpaddr,
  sbreak, scall, ld/lh/lw/sd/sh/sw-misaligned, zicntr, instret_overflow.
- **rv64si 7/7:** csr, dirty, icache-alias, ma_fetch, sbreak, scall, wfi.
- **Block tests:** Commit 65, O3Control 45, CSRFile 11, Testbench 100; a
  no-pending spot-check (rv64ui-p-add) to confirm the off-path is untouched.

## 6. Spec/ADR refs + flags

Refs: Commit_Block_Spec §1.9 (interrupt-controller interface, "Optional,
Full-System") / §2.2 (`interrupt[tid]` latch) / §3.11 (capture+take flow) /
§4.1 phase 0; Fetch_Block_Spec §3.12 (interrupt stall — implemented);
O3_Control_Spec §1.6 + `o3_control_cl.py:363` (bridge — implemented);
ADR 0012 (trap-at-commit, the path reused); status.md open issue.

**FLAGS (grill decisions below):**
1. **Spec gap — interrupt encoding in the trap route.** The ROB/commit fault
   convention (`fc==0` ⇔ return-from-trap, `fc>0` ⇔ exception) has **no
   interrupt case**. The bit-63 sentinel is a NEW encoding convention the
   spec does not define. → Decision 3.
2. **Correction:** SSIP code = 1 (not 3; 3 = MSIP). No user decision.
3. **Hard decision — pending-computation location:** spec §1.9 assumes an
   external interrupt controller (absent in bare-metal). (a) TB-level
   controller driving a new commit interface vs (b) in-commit CSR-read
   accessor (no new interface). → Decision 1.
4. **Hard decision — take gate:** strict ROB-empty (spec; needs the
   fetch-stall drain) vs at-ROB-head (shorter latency, risk of interrupting
   the MIE-enabling csrsi itself). → Decision 2.
5. **mepc precision:** commit PC is branch-naive (spin self-loop →
   mepc=0x800001fc vs Spike 0x800001f8). This test never reads mepc (the
   handler overwrites it), so it passes regardless. → Decision 4.
6. **Priority encoder:** spec silent; only SSIP enabled — order moot.

---

## Grill Decisions (consensus 2026-08-14)

### Decision 1 — Where does the interrupt-pending computation live?

- **Option A (CHOSEN): TB-level interrupt controller driving a new commit
  input interface.** Spec §1.9 assumes an external interrupt controller.
  The TB (as the bare-metal platform) computes `(mip & mie & gate)` from the
  CSR file's exposed state and drives a new commit interrupt input (feeds
  the existing `_state_interrupt`/`_next_interrupt` latch). Keeps commit
  free of CSR reads; preserves the controller boundary; mirrors the
  MMU-outside-core precedent (ADR 0039).
- Option B (rejected): in-commit computation via a CSR-read accessor.

### Decision 2 — Interrupt take gate

- **Option B (CHOSEN): at-ROB-head**, not strict ROB-empty. Per the user's
  grill, the take point is the ROB head (next-to-execute instruction after
  the drain), with the existing fetch-side interrupt stall still draining
  the ROB first. Exact mepc = ROB-head next PC. The interrupt is taken at
  the committed head's successor, so the MIE-enabling `csrsi mstatus,8`
  retires before the interrupt can be recognized — the ordering hazard the
  strict-ROB-empty guard guards against is preserved by taking at the head
  AFTER that commit. (Verify at implementation: `can_handle_interrupts`
  (commit_cl.py:1328) is set on commit, so recognition can only begin once
  the enabling write has retired.)
- Option A (rejected): strict ROB-empty drain-only.

### Decision 3 — Interrupt encoding in the fault/trap route (spec gap)

- **Option A (CHOSEN): bit-63 interrupt sentinel** — `fault_code =
  (1<<63) | cause_code`; TB routes on `fc & (1<<63)`. Matches the real
  mcause encoding, no collision with existing positive exception codes.
- Option B (rejected): negative-code sentinel.

### Decision 4 — mepc source precision

**User ruling:** if Option 1 (use commit's `_state_pc[tid]`) is not
architecturally exact, prefer the exact source. Resolution: **make mepc
exact by tracking the real next-to-execute PC at the interrupt take point,
not the commit-PC approximation.**

---

## 7. Plan-gap (implementer report, 2026-08-14) — TVM/TSR privilege checks

The authorized interrupt mechanism is faithfully translated and **works** —
the TIMEOUT is fixed (test now completes in ~1714 cycles), and
delivery/target/mepc/mcause match the Spike gold trace. But the validation
criterion ("rv64mi-p-illegal PASS") is not met because the test now runs
past the interrupt into code requiring a **second, plan-unscoped feature**:

- **mstatus.TVM trap** (`sfence.vma`/`satp` in S-mode with TVM=1 →
  illegal-instruction). `pyisa/riscv/isa/formats/standard.isa:504-505` has
  `tvmChecks` **commented out**. Fails at `bad6` (0x80000268): the
  interrupt handler's msip body mrets to S-mode, sets TVM=1, and the
  `sfence.vma` at 0x80000268 commits as a no-op instead of trapping.
- **mstatus.TSR trap** (`sret` with TSR=1). The same file only implements
  the SRET-from-U-mode check, not the TSR check. Would fail at `test_tsr`
  next.

These are pre-existing, previously-unreachable gaps (no test could reach
them while the interrupt TIMEOUT blocked the binary at the spin-j). They
are a missing feature in pyisa ISA semantics, not a defect in the interrupt
mechanism.

**Follow-up:** a separate plan-set to implement the TVM/TSR privilege
checks in pyisa (`standard.isa` or the equivalent compute path), after
which `rv64mi-p-illegal` should PASS.

**Merge status:** interrupt mechanism merged to canonical (5 files:
commit_cl.py, o3_control_cl.py, o3_core_cl.py, TB, riscv_isa.py); the
implementer's BGE_DEBUG diagnostics were stripped at merge.

### Decision 4 — mepc source precision

**User ruling (grill):** if Option 1 (use commit's `_state_pc[tid]`) is not
architecturally exact, prefer the exact source. Resolution: **make mepc
exact by tracking the real next-to-execute PC at the interrupt take point,
not the commit-PC approximation.**

`_state_pc[tid]` is NOT "branch-naive" in the per-instruction sense: each
ROB entry carries the real fetched PC (`fd_inst_pc=pc` in
per_thread_fetch_cl.py:1508 → decode/rename/dispatch → ROB `entry.pc`
rob_cl.py:1972 → commit `robhi_pc`), and commit advances `_next_pc =
robhi_pc + robhi_inst_size` (commit_cl.py:1340). But `_state_pc` is
`last_committed_pc + inst_size` — an approximation that equals the true
next PC ONLY for sequential fall-through. In the self-loop `j 0x800001f8`,
the ROB holds the same instruction repeatedly, so the only `_state_pc` value
while the ROB drains is `0x800001fc` — never Spike's `0x800001f8`.

Spike's semantics: the interrupted instruction is the next-to-execute
instruction at the take point. Under the spec's strict ROB-empty gate, after
the drain the next-to-execute PC is exactly `robhi_pc` of the instruction
that would retire next (the spin-j). So the **exact** mepc source is the
ROB head's next PC after the drain — not the last-retired `_state_pc`.

This test never reads mepc (the msip handler overwrites it), so it passes
with either source. But the user prefers exactness, and the exact source is
a small, contained computation: capture `_state_pc`/next-PC at the take
point from the ROB head (the next-to-execute instruction) rather than the
last-committed `_state_pc`. This does NOT require a branch-aware commit-PC
rewrite and does NOT touch `test_commit_advances_pc` — it only chooses a
different source for the mepc value written on interrupt take.

- **Option B (chosen): exact mepc from the next-to-execute PC at the take
  point** (ROB head's PC after drain, or the fetch-side next-PC). Branch-free
  self-loop → 0x800001f8, matching Spike. Contained; no commit-PC rewrite.
- Option A (rejected): `_state_pc` gives 0x800001fc in this loop — the
  approximation, not architecturally exact.
