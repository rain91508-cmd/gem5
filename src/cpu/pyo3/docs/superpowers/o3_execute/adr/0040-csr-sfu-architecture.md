# ADR 0040 (o3_execute): Dedicated CSR Special Function Unit (CSR SFU)

## Status: Accepted (2026-08-21, pending implementation)

## Motivation

Two defects converge on the CSR/trap path:

1. **SRET/SPP bug (rv64mi-p-illegal exit=5):** the TB `_cpu_trap_handler`
   (`o3_testbench/o3_core_bare_metal_tb_cl.py:1399-1414`) restores privilege
   from **MPP** (mstatus bits 12:11) for ALL return-from-trap instructions.
   RISC-V priv §3.1.6.4 requires **SRET** to restore from **SPP** (bit 8).
   Consequence: the test_tsr `sret` (0x80000294, SPP=1) returns to U-mode,
   bad8 (0x80000298) traps from U-mode, bad9's `csrw sepc` traps (priv=0 <
   S) → tohost=5. pyisa's `do_sret()` (runtime.py:1705-1741) already
   implements SPP restore correctly — the CL never calls it.

2. **Architectural deviation:** Commit_Block_Spec §3.6 requires Commit to
   dispatch SYSTEM_PRIV traps by `inst.opClass` to `do_ecall()` /
   `do_mret()` / `do_sret()` / `do_wfi()` — core-owned ISA-state updates.
   The current model routes ALL trap/fault state updates through the TB's
   `cpu_trap`, which directly mutates CSRFileCL's `_state_csr` dict (mcause,
   mepc, mtval, mstatus, priv, sepc/scause, medeleg, hypervisor mtval2/
   mtinst/htval/htinst). The TB owns core internal state — a deviation.

## Verified current state (2026-08-21)

- **FU routing:** CSR ops (`IprAccessOp` — ECALL/EBREAK/CSRRW/WFI) → Branch
  cluster `BranchFU`. SRET/MRET (`IntAluOp`) → **Int cluster `IntALU`**
  (`get_cluster_for_opclass` → Cluster_Int). The Branch cluster has ONLY 2
  BranchFUs (no IntALU). `FU_Branch` lists `OpClass_IntAlu` (params.py:511)
  as a config fallback but nothing routes IntAluOp there — a latent
  inconsistency.
- **CSR read access is universal:** ALL 5 ReadOperand clusters wire the full
  `csr_read` port to `csr_file.read` (iew_cl.py:411-415) + `read_triggers`
  + `fflags_read`. CSR access is gated by instruction **category**
  (SYSTEM_PRIV/CSR/FP-fflags), not by physical port limits. There is no
  per-cluster CSR restriction.
- **CSR write is single-slot:** `csr_file.write` → `_pending_write`
  (ADR 0011 single-slot). FPU fflags uses a separate physical SRAM path
  (2R+2W, D9/ADR 0007). Commit's retire fflags write uses `cmt_write`.
- **Non-spec issue at ROB head:** `nonSpecInstReady` (commit) → IEW fan-out
  → IQ `scheduleNonSpec` — already wired to all clusters incl. branch_iq.
- **Op_class does NOT reach Commit:** ROBHeadInst has no op_class/trap_type
  field; Commit's trap path only sees `FaultInfo` (fault_code/fault_addr).

## Decision

### 1. Dedicated CSR SFU (Branch cluster, 1 instance)

Add a dedicated **CSR-SFU** as the only FU that accesses the general CSR
space. One instance, connected to the branch IQ issue port → ReadOperand →
WB datapath (mirrors other FUs). It accepts:

- `IprAccessOp` (ECALL/EBREAK/CSRRW/CSRRS/CSRRC + imm variants, WFI)
- `SYSTEM_PRIV` (SRET/MRET/MNRET) — **re-routed from the Int cluster
  IntALU** to the CSR SFU
- `SYSTEM_FENCE_I` (fence.i)
- `CSR_*` pyisa categories (existing CSR ops)

Non-spec issue gating at the ROB head is preserved (scheduleNonSpec, already
wired to branch_iq). Int/FP/Vec register dependencies are handled like
normal instructions (rename/scoreboard/read-operand/bypass unchanged). Only
**one CSR instruction in flight** is allowed (the single-slot serialization
of ADR 0011 is extended to the CSR SFU's issue port).

### 2. Per-CSR write ports on CSRFileCL (replace single-slot for the SFU)

Instead of one `write(tid, csr_num, value)` slot, the CSRFileCL gains a
**per-CSR write port**: each CSR the SFU may write has a dedicated
write-enable + write-data pair, e.g.:

- `csr_wen_mstatus`, `csr_wdata_mstatus`
- `csr_wen_mepc`, `csr_wdata_mepc`
- `csr_wen_mcause`, `csr_wdata_mcause`
- `csr_wen_mtval`, `csr_wdata_mtval`
- `csr_wen_priv`, `csr_wdata_priv`
- `csr_wen_sepc`/`scause`/`stval`, plus hypervisor mtval2/mtinst/
  htval/htinst for the SFU's trap/return update

All per-CSR writes commit in the SAME `@update_ff` edge (atomic multi-CSR
update — matches the single-cycle trap latency). The existing single-slot
`write`/`cmt_write` stays for legacy/other callers (commit-time fflags).

**Renamable CSRs:** fflags (and any future renamable CSR) carries the
**renamed physical CSR number** through the SFU, so the read/write accesses
the correct physical register (per ADR 0007 D9 physical fflags SRAM
pattern). The architectural committed value still lands at retire.

### 3. Per-cluster restricted CSR ports (all clusters)

Every cluster gets its OWN restricted CSR read/write port that only allows
access to the CSRs that cluster legitimately needs:

- **Int cluster (IntALU/IntMult/IntDiv):** no general CSR access (remove the
  universal `csr_read` from the Int RO path; SRET/MRET leave the Int
  cluster entirely).
- **FP cluster:** fflags/frm/fcsr physical SRAM read/write ONLY (existing
  D9 2R+2W ports); no general CSR space access.
- **Branch cluster (BranchFU + CSR-SFU):** BranchFU no CSR access; the
  **CSR-SFU** has the full per-CSR port set.
- **Mem cluster / Vector cluster:** no CSR access.

This replaces the current universal `csr_read` wiring (iew_cl.py:411-415)
with per-cluster restricted ports — the CSRFileCL exposes the union of the
per-cluster port sets, and the SFU's set is the full trap-relevant set.

### 4. Core-owned trap/return semantics (TWO mechanisms, applied at ROB head)

The trap/return ISA-state update is split into TWO distinct mechanisms, both
applied at the ROB head in Commit. The FUPool/CSR SFU computes the per-CSR
update dict at execute but NEVER writes CSR state at execute time (a
speculative/wrong-path faulted instruction must not poison mstatus/mepc).

> **2026-08-24 amendment (hypervisor `_hs` arc, plan-set
> `2026-08-24-plan-set-hypv-hs.md`):** Mechanism 2's fault-taken dict for
> **exceptions (fc>0) is now GENERATED AT THE ROB HEAD** by Commit's head-time
> generator (`commit_cl._build_head_trap_dict`), not computed at execute.
> WB/FU/LSU forward only `FaultInfo` (fault_code/addr/addr2/inst) to the ROB's
> shared fault slot; Commit builds the dict from the slot + `robhi_pc` +
> **committed CSR state** via a new Commit→CSRFile `csr_read` port (wired
> through IEW). This resolves the delegated-LSQ-fault gap (the WB `_bfi2`
> builder hardcoded PRV_M with no medeleg) and the sepc gap (WB had no PC;
> the head has `robhi_pc`). The serializing-CSR invariant (every CSR op is
> `IsSerializeAfter`+`IsNonSpeculative`, squashes+re-fetches younger at commit)
> makes the committed-state read equal to the Execute-time snapshot, so
> head-time generation is architecturally correct. Returns (SRET/MRET/MNRET,
> fc=0) keep their FUPool-computed dict (Mechanism 1). See §4 Mechanism 2
> delegation below.
>
> **2026-11-18 amendment (F1, grill Q2, plan-set
> `2026-11-18-plan-set-ci-run-44198909122-f1-f4-cosim.md`) — tval class table +
> unconditional tval write; the 2026-08-24 WB accommodation is OVERTURNED.**
> The "keep `fault_addr`=0 so tests' mtvec handlers skip the mtval compare"
> accommodation contradicted ADR 0013 D9 Spike parity and is retired.
> Contract ("detector stamps, Commit writes verbatim"): each fault producer
> stamps the per-class tval into `FaultInfo.fault_addr` at detection (class
> table: illegal→zero-extended insn encoding, RVC 16-bit pattern;
> breakpoint→PC/EA by trigger side; misaligned fetch→target; misaligned
> ld/st→EA; access/page faults→VA; ecall/interrupts→0; guest faults→GVA —
> full table in Commit_Block_Spec §3.6 F1 amendment); Commit's
> `_build_head_trap_dict` writes mtval/stval **unconditionally** on every
> trap entry and mtval2/mtinst with 0 on non-two-stage entries (Spike
> `take_trap` parity). Returns (fc=0) remain unstamped (`fault_addr`
> return-target overloading preserved).

- **Mechanism 1 — CSR SFU commit update:** when an SFU-routed instruction
  (sret/mret/mnret/ecall/wfi/CSR_*) COMMITS at the ROB head, its pre-computed
  per-CSR update dict is applied via `csr_file.trap_write(tid, dict)`:
  - **SRET** (trap_type=4): `priv = SPP (mstatus bit 8)`; sstatus:
    SIE=SPIE, SPIE=1, SPP=0, MPRV clear if leaving S; redirect to sepc.
  - **MRET** (trap_type=3): `priv = MPP (bits 12:11)`; mstatus: MIE=MPIE,
    MPIE=1, MPP=U, MPRV clear if leaving M; redirect to mepc.
  - **MNRET** (trap_type=7): mnstatus/mnepc equivalents (or MRET fallback
    when the model has no Smrnmi).
  - **ECALL/EBREAK/WFI** (IprAccessOp): mcause=11/3, mepc=fault_pc,
    MPP=current_prv, MIE=0, MPIE=MIE, priv=M; medeleg → S-mode
    (scause/sepc/SPP) when delegable; redirect to mtvec/stvec (mode-aware
    vectored base+4*cause).
- **Mechanism 2 — fault-taken update:** speculative faults are recorded at
  the ROB, but **only the OLDEST NON-SQUASHED faulted instruction's fault
  info is saved — one shared per-thread fault slot**. When that instruction
  reaches the ROB head, Commit takes the fault and applies its per-CSR
  update dict. **Since 2026-08-24 the exception dict is GENERATED AT THE
  HEAD** (`commit_cl._build_head_trap_dict` from `robhi_fault` + `robhi_pc`
  + committed `csr_read` — see amendment above):
  - **Illegal/fault** (fc>0), M-mode: mcause=fc, mepc=fault_pc,
    mtval=fault_addr, MPP=current_prv, priv=M; hypervisor fc 0x14-0x17 write
    mtval2/mtinst.
  - **Illegal/fault (fc>0), DELEGATED S-mode** (taken from S/U and
    `medeleg bit[fc]` set): scause=fc, sepc=fault_pc, stval=fault_addr,
    sstatus.SPP=current_prv, **priv stays S**, hypervisor fc 0x14-0x17 write
    htval/htinst; redirect to stvec (mode-aware vectored). This branch
    covers ALL fault sources (FUPool-computed AND LSQ-detected translation
    faults, direct_complete, I-fetch) — the hypervisor `_hs` tests
    (`load_error_hs`/`store_error_hs`) delegate fc 0x15/0x17 to S-mode.
  - A younger fault never overwrites the oldest; a squashed faulted entry is
    skipped (the next-oldest non-squashed fault survives).
- **Carry path:** `FUCompleteBundle.trap_updates` (new dict field) →
  `wb_rob_update_trap_updates` → `ROBEntry.trap_updates` (or the shared
  per-thread fault slot for M2). Commit applies at the head only. For
  exceptions (fc>0) the FUPool no longer produces `trap_updates` — WB
  forwards `fault_info` only, and the head generator builds the dict.
- **fence.i**: flush (existing icache interface).

Commit's §3.6 fault branch no longer calls `s.cpu_trap` → TB. It applies the
carried dict via `csr_file.trap_write` at the fault-taken point and preserves
the redirect-PC logic (mtvec for exceptions, fault_addr for returns). The TB
keeps ONLY external side effects.

### 5. TB residual role

The TB retains: magic-store exit detection, icache/DTLB/memory walker
emulation, CSRFileCL instantiation + wiring. The `_cpu_trap_handler` is
deleted; no TB code mutates ISA state.

## Why

- **Fixes the SRET/SPP bug** at the architectural level (core owns the
  SPP/MPP restore), not a TB patch.
- **Spec-compliant:** Commit_Block_Spec §3.6 (dispatch by op_class to
  do_*), FUPool/CSRFile spec boundaries.
- **Hardware-realistic:** a real OoO core has exactly one CSR pipe (CSRs
  are a serialization point); per-CSR write enables match physical CSR
  write ports; per-cluster restricted ports match gem5's
  `srcBase`/`miscReg` access discipline and prevent accidental cross-
  cluster CSR coupling.
- **Removes the latent config inconsistency** (BranchFU claiming IntAluOp)
  and the universal-csr_read over-permission.

## Trade-offs / flags

- **Larger change:** touches params.py (FU config), dispatch_cl.py (route
  SYSTEM_PRIV to branch cluster), iq/read_operand/write_back wiring,
  CSRFileCL (per-CSR ports), commit_cl.py (drop TB cpu_trap), TB.
  Mitigated by progressive merge + block tests per touched block.
- **Single in-flight CSR op** (was already the case via ADR 0011's
  single-slot) — throughput-neutral for the current suites.
- **Spec-gap note:** Commit_Block_Spec §3.6 implies Commit calls do_*
  directly; this ADR places the do_* logic in the CSR SFU's compute (the
  instruction executes there and Commit retires the fault) — functionally
  equivalent, hardware-faithful. Recommend a one-line spec amendment:
  "the CSR SFU executes the SYSTEM_PRIV trap semantics; Commit dispatches
  the faulted head to it."
- Existing ADR 0011 (single pending slot) is partially superseded: the
  SFU path uses per-CSR ports; the legacy single-slot stays for other
  callers. ADR 0038 (FP-CSR aliasing + PRV key) is preserved (renamable
  fflags + MISCREG_PRV_KEY unchanged).

## Cross-references

- Commit_Block_Spec §3.6 (trap/fault dispatch), §3.2 step 5-8.
- FUPool_Block_Spec §2.4 (operand-dependent faults), §3.2 (fu_operand).
- CSRFile_Block_Spec / ReadOperand_Block_Spec §1.7 (ADR 0011 csr_read).
- ADR 0007 (fflags renamable register class), ADR 0011 (single CSR slot),
  ADR 0038 (FP-CSR aliasing + PRV key relocation).
- RISC-V Priv §3.1.6.3 (MRET), §3.1.6.4 (SRET), §4.1.1 (sstatus/mstatus),
  §3.1.6.1 (TVM/TSR).
- pyisa `runtime.py` `do_mret()`/`do_sret()` (reference semantics).
