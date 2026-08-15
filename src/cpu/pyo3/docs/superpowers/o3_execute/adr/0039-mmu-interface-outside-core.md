# ADR 0039: MMU Outside the Core — Core↔MMU Translation Interface Contract

> **Status:** Accepted
> **Date:** 2026-08-14
> **Related:** [CONTEXT.md — MMU outside the core](#language), [ADR 0012 (identity TLB, superseded §Identity TLB)](../../o3_testbench/adr/0012-o3-bare-metal-testbench.md), [plan-set 2026-08-13-syslevel-extensions DECISION 1](../../../superpowers/plans/2026-08-13-plan-set-syslevel-extensions.md), [DTLBProbeCL_SubBlock_Spec.md §2](../../../block_spec_cl/DTLBProbeCL_SubBlock_Spec.md)

## Context

The model historically used a **bare identity TLB** (ADR 0012 §Identity TLB: `dtlb_resp(paddr=vaddr, fault=0, miss=False)`). Sv39 virtual memory, NAPOT superpages (rv64ssvnapot), rv64si-p-dirty/icache-alias, and the hypervisor's two-stage translation all require real address translation.

The user's architectural decision (grill DECISION 1, 2026-08-13): **the MMU is OUTSIDE the core.** The core does NOT implement the page-table walker or translation logic. The core's scope is the **interface**: (1) update the existing TLB lookup interface, (2) add the additional core→MMU interface carrying all the information the MMU requires. The **testbench (TB) emulates the MMU behavior** — it performs the page-table walks.

This ADR defines that interface contract. It supersedes ADR 0012's §Identity TLB (the identity behavior is replaced by the TB walker; the rest of ADR 0012 stands).

## Decision

**The core emits per-request, self-contained translation context; the TB (as MMU) walks; faults return as a descriptor.**

### Request side — `LSQToDTLBReq` (extended)

The core's D-side translation request `lsq_dtlb_req` carries, in addition to the existing `(tag, vaddr, tid, is_load)`:
- `size` — access size in bytes
- `cur_priv` (2b) — actual privilege (0=U, 1=S, 3=M)
- `mprv` (1b), `mpp` (2b) — mstatus.MPRV/MPP (M-mode memory-address override)
- `sum` (1b), `mxr` (1b) — mstatus.SUM/MXR
- `v` (1b) — hstatus.V (virtualization)
- `force_virt` (1b) — forced-virtual flag (hlv/hsv; `hlvx` needs a second bit)
- `satp` (64b) — S-mode translation CSR (Sv39 MODE/ASID/PPN)
- `vsatp` (64b), `hgatp` (64b) — hypervisor translation CSRs (two-stage)
- `hade_m`/`hade_h` (1b each) — menvcfg/henvcfg bit 61 (A/D writeback enable)

**Why per-request context (F1):** the request is self-contained so the MMU can be **stateless** — it derives the translation regime purely from the request (M∧¬(MPRV∧MPP≠M) → bare; S/U → Sv39 single-stage; `force_virt ∨ v` → two-stage). No reprogram events; `sfence.vma`/`hfence` are not MMU events — the walker reads through the D-Cache store path (committed memory + a store-buffer forwarding probe), so the next request sees a mapping change (exactly what rv64si-p-icache-alias demands). This avoids an event-based `csr_program` port's same-cycle reprogram-vs-request ordering hazard.

### Response side — fault descriptor (replaces bare `fault:int`)

`dtlb_resp(tag, paddr, fault, miss)` keeps `tag`/`paddr`/`miss` (walker always `miss=False` — no caching), but the bare `fault:int` is replaced by a **fault descriptor** extending `FaultInfo`:
- `fault_code` — mcause (12 instr-page-fault / 13 load / 15 store single-stage; 0x14/0x15/0x16/0x17 two-stage guest-page-fault)
- `fault_addr` — mtval (faulting VA for single-stage, GVA for two-stage)
- `fault_addr2` — mtval2 (faulting-PTE-GPA>>2 on G-stage fail, 0 on VS-stage fail)
- `fault_inst` — htinst/mtinst (virtualized encoding: 0x3000 load / 0x3020 store)

The descriptor flows through the existing chain `dtlb_resp → translate_result → set_phys_addr → LSQExecuteRespBundle (new field) → wb_rob_update_fault FaultInfo → ROB → Commit → cpu_trap`. The TB `_cpu_trap_handler` writes mtval/mtval2/mtinst, and on medeleg delegation stval/htval/htinst.

### Two hard core gaps fixed (F2/F3)

- **F2 — store translation faults were silently dropped:** SQ `set_phys_addr` marked the faulted store completed/committed with no fault bundle → no trap ever fired. Now the SQ fires a fault-carrying `lsq_execute_resp` mirroring the LQ `fault_complete` path.
- **F3 — mtval was always 0:** memory faults carried no fault-VA. The fault-VA now flows to the trap path (single-stage and I-side).

### I-side (new)

`FetchToICacheReq` is extended with `cur_priv/satp/mxr/sum/v/force_virt` context (MPRV/MPP do NOT apply to fetch — F5). `ICacheToFetchResp` gains `icache_resp_fault_addr` (mtval for mcause 12). The TB icache responder walks too; the fetch fault routes via `fd_inst_fault` + the fault VA.

### TB (MMU) emulation

The TB's `up_tlb_resp` performs a functional **Sv39 3-level walker** (fixed depth; V-bit per level; leaf R/W/X; U-from-S requires SUM; MPRV/MPP override; NAPOT N-bit reserved → fault) and a **two-stage walker** for `force_virt ∨ v` (VS-stage via vsatp, each VS PTE fetch via G-stage hgatp; VS-fail → guest-page-fault mtval2=0, G-fail → mtval2=PTE-GPA>>2; `hlvx` requires X). **A/D writeback is gated on HADE** (bit 61 of menvcfg/henvcfg). The core must NOT walk, cache translations, or encode faults. The TB must emit at most **one `dtlb_resp` per cycle** (the single-slot DTLBProbe pending buffer drops back-to-back responses).

## Alternatives Considered

### Event-based `csr_program` port (rejected)

An MMU-facing port fired on satp/vsatp/hgatp/hstatus/mstatus/menvcfg/henvcfg writes, with the MMU caching the CSR values. Narrower requests, but introduces a same-cycle reprogram-vs-request ordering hazard and makes the MMU stateful (caching stale mappings).

**Rejected because:** the per-request self-contained context keeps the MMU stateless and hazard-free; the request fan-out cost is acceptable in CL/FL.

### In-core walker (rejected)

The page-table walker lives inside the core (gem5-style).

**Rejected because:** the user's architectural decision places the MMU (and cache) OUTSIDE the core; the core is interface-only. A Python functional walker in the TB is correct for CL/FL; RTL conversion would place a real TLB/walker outside the core anyway.

## Consequences

- The core emits a wide per-request context; the TB MMU is stateless and derives the regime itself.
- Memory faults carry a full descriptor (mcause/mtval/mtval2/mtinst) — mtval is no longer always 0.
- Store translation faults now trap (F2).
- `sfence.vma`/`hfence.*` are not MMU events — the MMU stays stateless (no reprogram). The walker probes the store buffer, so committed stores are visible **without** a sync; the fence's ordering (serialize behind the store-buffer drain) is a **core-side** behavior (`commit_cl.py` releases the fence only when `not iew_has_stores`), not an MMU event.
- Hypervisor two-stage translation (hlv/hsv via `force_virt`) works through the same interface.
- The TB must serialize `dtlb_resp` to one per cycle.
- **TB responder scheduling contract (2026-08-14):** (1) the TB I-Cache responder is **rdy-guarded** — it fires `icache_resp` only when `s.core.icache_resp.rdy()` (the core's single-slot CalleeIfcCL; a blind send overwrites an un-consumed response → fetch hang); backpressured responses are held at countdown 0 and retried next cycle (mirrors `ICacheCL.up_forward_outputs`). (2) the TB `up_tlb_resp` (which produces the DTLB fault) is ordered **before** core `DTLBProbeCL.up_fire_result` (`U(up_tlb_resp) < U(up_fire_result)`) so a store page fault lands before fetch free-runs off the end of the code — without it, a bad `random.shuffle` delays the trap-squash and fetch livelocks on an access fault.
