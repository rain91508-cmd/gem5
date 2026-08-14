# Plan-set: system-level / extensions arc (svnapot, zicbo, hypervisor)

Date: 2026-08-13. Arc goal: pass the remaining non-VM-`-v-` riscv-tests
(`rv64ssvnapot-p-napot`, `rv64mzicbo-p-zero`, hypervisor suite 5 tests).
Leftovers (`rv64ui-p-simple/ld_st/st_ld`) already PASS — runner committed
`2e89f6fd70` (54/54).

**STATUS: COMPLETE 2026-08-14.** All commits landed: `c3acdbf405` (zicbo),
`9610128bb0` (Sv39), `c5b6d01801` (icache-alias), `dc816456cf` (hypervisor).
Full sweep ALL GREEN. IALIAS plan-gap resolved as GRILL DECISION 3 (fix now).


Phase 1 = 3 analyzers on `sa-{svnapot,zicbo,hypervisor}-pymtl3`. This doc is
the authoritative input for Phase 2 implementers, AFTER the user grill gate.

## GRILL DECISION 2 (user, 2026-08-13) — CBO/cache scope + cache interface

**User chose: implement ALL cbo operations (inval/clean/flush/zero), with the
CACHE OUTSIDE the o3 core and out of scope.**
- Same architecture as the MMU: the cache is OUTSIDE the core; the core does
  NOT implement cache behavior.
- Add the necessary core→CACHE interface for the cbo operations. The TB
  emulates cache behavior (cbo.zero → zero 64-byte block; cbo.inval/clean/
  flush → cache-hint no-ops).
- The zicbo implementer's scope = the core-side interface ONLY (carry
  cbo_type/address to the cache interface); the TB cache emulation implements
  the per-op behavior.
- **This reframes the zicbo mechanism:** the "size=64 + store_data=0" store
  path becomes (or is complemented by) a cache-interface CBO request carrying
  (address, cbo_type). The pyisa 4-op zero-write divergence is resolved by the
  TB emulation honoring cbo_type (only ZERO zeroes), NOT by the core
  hardcoding which op zeros.

### DECISION 2 mechanism — CBO core→cache interface contract (sa-zicbo-pymtl3)

Store-writeback reuse — no new port, no new constraint. All four cbo ops
(funct12 0x0/0x1/0x2/0x4 = inval/clean/flush/zero) are generated
`opClass=MemWriteOp`, `category=LSU_INT_STORE`, `mem_size=64`.
1. **cbo_type enum** (`o3/interfaces/lsq_dcache_ifc.py`): `0=NONE,
   1=INVAL, 2=CLEAN, 3=FLUSH, 4=ZERO` (renumbered from ADR 0018's
   CLEAN/FLUSH/ZERO — adds INVAL; field is dead today, update the ADR).
2. **decode_cl.py `_extract_mem_size`**: return 64 for opcode 0x0F ∧
   funct3==2. New helper `_extract_cbo_type(machInst)`: funct12
   {0,1,2,4}→{1,2,3,4}.
3. **dispatch_cl.py** store branch: `cache_maintenance=(cbo_type!=0),
   cbo_type` → `lsq_insert_store` (signature already accepts both).
4. **Core→cache request**: `dcache_store_pa_req(StoreToDCacheReq{pa=raw
   EA, size=64, data=0, cbo_type∈{1..4}, ...})`; ack = existing
   `StoreDCacheResp`. Same-cycle-safe (identical to regular stores).
5. **TB cache agent**: branch on `req.cbo_type`: ZERO → mem_write
   block-aligned 64B zero (TB does alignment — core must NOT align; the
   test's tdat is not 64-aligned); INVAL/CLEAN/FLUSH → no memory write,
   ack. Core must NOT decide which op zeros.
- **Flags:** ADR 0018 renumber (add INVAL, stale ifc name); semantic shift
  (`size` = block metadata not bytes for cbo). Hard decision: store-writeback
  reuse over a dedicated CBO port (SAME-CYCLE-safe by construction).
  senvcfg S-mode gating out of scope (M-mode test).

- Same architecture as the MMU: the cache is OUTSIDE the core; the core does
  NOT implement cache behavior.
- Add the necessary core→CACHE interface for the cbo operations. The TB
  emulates cache behavior (cbo.zero → zero 64-byte block; cbo.inval/clean/
  flush → cache-hint no-ops).
- A cache-interface analyzer (`sa-zicbo-pymtl3`, extension) is investigating
  the complete core→cache interface contract; its proposal is the grill-gate
  input for the zicbo portion. The zicbo implementer's scope = the core-side
  interface ONLY (carry cbo_type/address to the cache interface); the TB cache
  emulation implements the per-op behavior.
- **This reframes the zicbo mechanism:** the "size=64 + store_data=0" store
  path becomes (or is complemented by) a cache-interface CBO request carrying
  (address, cbo_type). The pyisa 4-op zero-write divergence is resolved by the
  TB emulation honoring cbo_type (only ZERO zeroes), NOT by the core
  hardcoding which op zeros.



## GRILL DECISION 1 (user, 2026-08-13) — VM scope + MMU architecture

**User chose: do EVERYTHING (zicbo + Sv39 + hypervisor) with the MMU OUTSIDE
the pyo3 core.**

- **MMU is outside the core.** The core does NOT implement the page-table
  walker / translation logic.
- **MMU behavior is EMULATED IN THE TESTBENCH (TB).** The TB plays the MMU.
- **Core scope = interface-only:** (1) update the existing TLB lookup
  interface, (2) ADD the additional core→MMU interface needed to carry all
  information the MMU requires (Sv39 single-stage for svnapot/rv64si/-v-;
  two-stage for hypervisor).
- An interface-design analyzer (`sa-mmu-ifc-pymtl3`) is investigating the
  complete interface contract; its proposal is the grill-gate input for the
  VM portion. The VM implementer's scope is the core-side interface ONLY; the
  TB-side walker emulation is implemented by the testbench emulation.

**Scope consequence:** the svnapot / hypervisor mechanism sections below are
REFRAMED as interface contracts (core↔TB-MMU), not in-core walkers. zicbo
remains a self-contained core fix.

### DECISION 1 mechanism — MMU interface contract (analyzer sa-mmu-ifc-pymtl3)

Per-request self-contained context; TB walks; two hard core gaps (F2/F3).
- **Request side** `lsq_dtlb_req(tag, vaddr, tid, is_load)` extended with:
  `size`, `cur_priv(2b)`, `mprv`, `mpp(2b)`, `sum`, `mxr`, `v`(hstatus.V),
  `force_virt`(1b; `hlvx` needs a 2nd bit), `satp`(64b), `vsatp`(64b),
  `hgatp`(64b), `hade_m`/`hade_h`(menvcfg/henvcfg bit 60). Walker derives
  regime itself (M∧¬(MPRV∧MPP≠M) → bare; S/U → Sv39 single-stage; two-stage
  iff `force_virt ∨ v`). Per-request context recommended (F1): stateless
  MMU, zero reprogram hazards; sfence.vma/hfence remain no-ops (walker
  stateless → next request sees the change — exactly what
  rv64si-p-icache-alias needs).
- **Response side** `dtlb_resp(tag, paddr, fault, miss)`: keep tag/paddr/miss
  (walker always miss=False, no caching); REPLACE bare `fault:int` with a
  **fault descriptor** extending `FaultInfo`: `fault_code` (mcause 12/13/15
  single-stage; 0x14/0x15/0x16/0x17 two-stage), `fault_addr` (mtval: faulting
  VA / GVA), `fault_addr2` (mtval2: faulting-PTE-GPA>>2 on G-stage fail, 0 on
  VS-stage fail), `fault_inst` (htinst/mtinst: 0x3000 load / 0x3020 store).
  Plumbed: `dtlb_resp`→`translate_result`→`set_phys_addr`→
  `LSQExecuteRespBundle`(new fault-descriptor field)→`wb_rob_update_fault`
  FaultInfo→ROB→Commit→`cpu_trap`. TB `_cpu_trap_handler` writes
  mtval/mtval2/mtinst (+htval/htinst on medeleg).
- **TWO HARD CORE GAPS (F2/F3, not plumbing):** (a) **store translation
  faults are SILENTLY DROPPED today** — SQ `set_phys_addr` marks the faulted
  store completed/committed and fires NO fault bundle → no trap ever fires.
  Required for napot/dirty store-page-fault. Add a fault-carrying
  `lsq_execute_resp` mirroring the LQ `fault_complete` path. (b) **mtval is
  always 0** for memory faults — fault-VA must be added to the bundle/FaultInfo
  chain (single-stage + I-side).
- **I-side (new):** extend `FetchToICacheReq` with `cur_priv/satp/mxr/sum/v/
  force_virt`-context (MPRV/MPP do NOT apply to fetch — F5); extend
  `ICacheToFetchResp` with `icache_resp_fault_addr` (mtval for mcause 12); TB
  icache responder walks too; fetch fault routes via `fd_inst_fault` + VA.
- **SAME-CYCLE-safe:** request N → response ≥N+1 (DTLBProbeCL registered
  `translate_result` already ≥1 cycle). Walker pure function of (request,
  committed `s.pages`); tests always `PTE-store; sfence.vma; access`.
- **TB emulation:** functional Sv39 3-level walker (V-bit/leaf RWX/SUM/MPRV/
  MPP override; NAPOT N-bit reserved→fault = napot.S) + two-stage walker
  (VS via vsatp, each VS PTE fetch via G-stage hgatp; VS fail→guest-pf
  mtval2=0, G fail→mtval2=PTE-GPA>>2; hlvx requires X). **A/D writeback
  gated on HADE** (F6: dirty needs D clear at HADE=0; svadu needs the implicit
  PTE store at HADE=1, itself through G-stage). Core must NOT walk/cache/
  encode faults.
- **Flags:** F1 (per-request vs reprogram — per-request recommended), F2/F3
  (store-fault trap path + mtval), F4 (residual same-cycle CSR-write race,
  covered by tests' sfence ordering), F5 (no MPRV on fetch), F6 (HADE A/D).


| Problem | Files touched | Conflicts |
|---------|---------------|-----------|
| zicbo | `o3/decode_cl.py`, `o3/dispatch_cl.py` | none with others (svnapot/hypervisor touch CSRFile/LSU/testbench) |
| svnapot (Sv39) | `o3/csr_file_cl.py` (satp), `o3/tlbi_controller_cl.py`, `o3_testbench/*_tb_cl.py`, `o3/dtlb_probe_cl.py` + LSU plumbing (read-only consumers) | **OVERLAP with hypervisor** on `csr_file_cl.py` (satp vs hgatp/vsatp) + LSU translate path. Serialize: hypervisor after svnapot if both approved. |
| hypervisor | `pyisa/riscv/riscv_isa.py` (_CSR_INFO), `o3/csr_file_cl.py`, `o3/fu_pool_cl.py` (legality), `o3/commit_cl.py` (trap fields), LSU translate | **OVERLAP with svnapot** on csr_file_cl + LSU. Merge after svnapot. |

Merge order if both VM problems approved: **zicbo → svnapot → hypervisor**.

## Problem SNAPOT — rv64ssvnapot-p-napot (FAIL exit=3)

**Root cause:** testbench DTLB is a hard-coded identity TLB (`paddr=vaddr,
fault=0`). `csrw satp` (0x180) + `sfence.vma` are legal no-ops with no
consumer; the NAPOT store writes to the identity PA instead of the
translated PA, and no page fault fires. Spike (rv64gc) treats the N=1 leaf
PTE as reserved → store-page-fault (mcause 0xf) → PASS via the trap path.
The model delivers neither the correct NAPOT translation nor the clean
page-fault → `sw` to wrong PA → verify load reads 0 → die → exit=3.

**Affected blocks/functions:** `o3_testbench/o3_core_bare_metal_tb_cl.py`
(identity TLB agent `_dtlb_req_method`/`up_tlb_resp`); `o3/csr_file_cl.py`
(satp 0x180 stored, no consumer); `o3/tlbi_controller_cl.py` (sfence.vma
no-op). Plumbing (iew/lsq_parent/lq_core/dtlb_probe) already carries
paddr+fault — no interface change.

**Proposed mechanism (user must decide A/B):**
This test **requires full Sv39 VM** (deferred by GRILL DECISION 2,
2026-08-13). Functional spec:
1. **satp state** — MODE(Sv39)/ASID/root-PPN becomes a real translation
   regime.
2. **Fixed-depth 3-level page-table walker** on DTLB request (replacing
   identity response), reading PTEs from the memory agent; enforce V-bit per
   level, leaf R/W/X, U-page-from-S requires SUM, and MPRV/MPP=S (the test
   sets MPRV+MPP=S+SUM so the M-mode store translates as S-mode).
3. **Fault encoding** — walk failure or reserved PTE → load/store page fault
   (mcause 12/15, mtval=faulting VA) routed through the existing `dtlb_resp`
   fault path → Commit trap path.
4. **Svnapot** — EITHER (a) implement NAPOT PPN masking
   (0b1000→2 pages, 0b1100→4, 0b1110→8, 0b1111→16) with region check →
   data-path PASS, OR (b) NAPOT-as-reserved (N=1 leaf → fault) matching the
   Spike rv64gc gold trace → trap-path PASS. (b) is the minimal
   Spike-conformant mechanism; both need the walker to reach the leaf.

**Flags:** spec-gap/deferred feature (full Sv39 VM). Hard decision:
implement NAPOT vs reserved; walker placement (replace testbench identity
stub vs add a translation sub-block). HW-friendly (fixed 3-deep walk).

**Validation:** `rv64ssvnapot-p-napot` PASS + `rv64si-p-dirty`,
`rv64si-p-icache-alias` (the two known-unsupported that become actionable).
Regression: rv64si/rv64mi suites, full rv64ui/um/uc/ua/uf/ud/uz; block tests
DTLBProbe, LSQParent, LQCore, CSRFile, TlbiController, IEW, Testbench.

## Problem ZICBO — rv64mzicbo-p-zero (FAIL exit=3, TESTNUM 1)

**Root cause:** `cbo.zero` decodes correctly as a store (`MemWriteOp`,
`LSU_INT_STORE`) and allocates an SQ entry, but dispatch derives its store
`size` via `decode_cl._extract_mem_size`, which does not handle opcode `0x0F`
(CBO/MISC-MEM) and returns **0**. The LSQ spec §3.5 zero-size shortcut
(size==0 → complete immediately, no D-Cache send) retires the store as a
no-op → the 64-byte block at `tdat` is never zeroed → first verify load reads
`0xdeadbeefdeadbeef` → fail. exit=3 = TESTNUM 1 (`(1<<1)|1`).

**Evidence:** Spike gold writes 64 zero bytes at `0x800001a4`; CL commits
`0x800001a4` with no memory write. Verify load: CL `x14 0xdeadbeefdeadbeef`
vs Spike `x14 0x0`. Diagnostic: `[ZICBO_DSP] ... is_store=True mem_size=0
op_class=MemWriteOp`; `[ZICBO_SQ] ZERO-SIZE store skipped`.

**Affected blocks/functions:** `o3/decode_cl.py` `_extract_mem_size`
(opcode `0x0F` falls through to 0); `o3/dispatch_cl.py` `up_process`
(`lsq_insert_store` doesn't pass `cache_maintenance`/`cbo_type`). Consuming
infra (LSQParent/SQStore/testbench) already correct.

**Proposed mechanism (restores ADR 0018 CBO-as-store):**
1. **Size derivation (primary):** `_extract_mem_size` returns 64 for opcode
   `0x0F`. cbo.zero SQ entry `size=64, store_data=0` → writeback sends
   `StoreToDCacheReq(pa, 64, 0)` → testbench `mem_write` zeros the block.
   Confirmed alone makes the test pass (env-gated trial: exit=1).
2. **Cache-maintenance classification (completing ADR 0018):** dispatch
   classifies `0x0F` stores `cache_maintenance=True` + `cbo_type` (funct12
   `0x004` → ZERO), forwarded through `lsq_insert_store` (plumbing exists).
   Restores the forwarding-CAM exclusion (already implemented, currently
   dead) + lets D-Cache distinguish CBOs.
3. **Spec gap (user must decide):** pyisa generates ALL FOUR CBO ops
   (inval/clean/flush/zero) as 64-byte zero-writes. Applying the size fix to
   all `0x0F` makes cbo.inval/clean/flush ALSO zero memory — divergent from
   Spike/HW (cache hints, no write). Only cbo.zero is tested today. Decide:
   restrict the 64-byte zero-write to cbo.zero via `cbo_type`, or accept the
   divergence (latent, untested).

**Flags:** spec gap (the 4-op zero-write divergence). Hard decision (size-only
vs full ADR 0018 classification + load-ordering for cache_maintenance).

**Validation:** `rv64mzicbo-p-zero` PASS. Regression: `rv64ui-p-add/bne/lwu`,
`rv64ua-p-*`, `rv64uz-p-*`; block tests Decode/Dispatch/LSQParent/SQStore/
LQCore.

## Problem HYPERVISOR — 5 tests (uniform exit=1339)

**Root cause:** the hypervisor CSRs (vsatp 0x280, hgatp 0x680, hstatus 0x600,
htval 0x643, htinst 0x64A, mtval2 0x34B, mtinst 0x34A, menvcfg 0x30A,
henvcfg 0x60A) are **absent from `RiscvISA._CSR_INFO`**. The FUPool CSR-
legality check (`validate_csr_access_for_prv`, added in the S-mode arc) traps
any unimplemented CSR as illegal-instruction. The FIRST hypervisor CSR write
in every test traps (mcause=2); mtvec → `trap_vector` → `handle_exception`
`ori TESTNUM, TESTNUM, 1337` → tohost=2|1337=**1339**. Per-variant: tests
1–3 trap at `csrw vsatp`; svadu tests 4–5 at `csrs menvcfg`; `_hs` variants
prove S-mode `mret` works, still trap at first H CSR. The `csrwi mnstatus,8`
divergence is a red herring (mtvec re-converges; shared with passing suites).

**Affected blocks/functions:** `pyisa/riscv/riscv_isa.py` `_CSR_INFO` +
new FAULT_TYPE mcause constants (0x14/0x15/0x16/0x17 = guest-page-fault
etc.); `o3/csr_file_cl.py` (`_read`/`_write`/`_make_csr_storage`/reset);
`o3/fu_pool_cl.py` (legality passes once `_CSR_INFO` populated);
`o3/commit_cl.py` + cpu_trap handler (report mtval2/mtinst/htval/htinst;
extend medeleg for causes 0x14–0x17); LSU translate path (lq_core/
lsq_parent/dtlb_probe/pyo3_mmu_cl); `decoder.isa`/`mem.isa` (plumb the
existing `XlateFlags::FORCE_VIRT` mem_flag into a per-instruction attr for
hlv/hsv).

**Proposed mechanism (user must decide Part 1 / Part 2):**
- **Part 1 — CSR-only (0/5 alone):** register the H CSRs with correct
  `(min_priv, read_only, ...)`: vsatp/hgatp/hstatus/htval/htinst/henvcfg at
  PRV_S (HS≡S in this model), mtval2/mtinst/menvcfg at PRV_M, plus vs*
  virtualized S-views (vsstatus 0x200, vstvec 0x205, vsepc 0x241, vscause
  0x242, vstval 0x243). Storage in CSRFileCL. Unblocks setup but cannot pass
  any test (no walk → hlv.w reads SPA 0x0; no guest-page-fault).
- **Part 2 — full two-stage translation (5/5):** for hlv/hsv (identified by
  a FORCE_VIRT-derived inst attr), replace the single-stage satp translate
  with a functional Python two-stage walk at the LSU translate step: VS-stage
  via vsatp (GVA→GPA), then G-stage via hgatp (GPA→SPA); each VS PTE fetch
  itself goes through G-stage. Faults: VS-stage fault → guest-page-fault,
  mtval=GVA, mtval2=0; G-stage fault during implicit PTE fetch (tests 2–5 via
  PTE_V/PTE_W omission) → mtval=GVA, mtval2=faulting-PTE-GPA>>2; mtinst/htinst
  = virtualized encoding (0x3000 load / 0x3020 store); `_hs` delegates causes
  0x14–0x17 via medeleg → scause/stval+htval/htinst. Svadu variants gate the
  A/D-bit writeback (implicit PTE store) on menvcfg/henvcfg HADE (bit 60).
  Test 1 needs the successful walk; tests 2–5 need the faulting side.

**Flags:** no H ADR exists; S-mode arc planned H "last". Hard decision
(CSR-only 0/5 vs full two-stage 5/5). Spec gap (no V/HS privilege
distinction; VS views + SPVP undefined; trap path has no mtval2/mtinst
fields). HW note: Python functional walk fine for CL, RTL needs a real
two-stage TLB.

**Validation:** all 5 targets PASS; regressions rv64si-p-*/rv64mi-p-*;
block tests csr_file_cl/fu_pool_cl/commit_cl + LSU files.

## Problem IALIAS (PLAN GAP from svnapot) — rv64si-p-icache-alias SQ store-leak

**Root cause (analyzer sa-sqwcommit-pymtl3, CONFIRMED):** a mispredicted `jr`
in the trap handler leaves wrong-path `write_tohost` stores (seq 2403–2429)
alive in the SQ because the **LSQ squash walk's ring-termination condition
fails when the SQ ring is fragmented**: it breaks on `local_idx ==
state_store_head`, which at squash time (squashed_num=2397, head=23,
tail=25) only covered idx 24+23 — never the wrapped-region survivors at idx
16–22. Those survivors get `canWB=True` from a later correct-path
`commit_stores`, and the writeback engine (no squashed-store guard — only
`canWB`+`valid`) fires seq 2403 to tohost. **PRE-EXISTING** (fails without
Sv39; the merge only made the trap path reachable).

**Proposed mechanism (analyzer):**
1. **Primary — fix the squash-walk ring termination** (restore invariant "all
   entries with seq > squashed_num && canWB==0 are invalidated"). The walk
   must not break at head when valid entries exist below head (holes strategy
   reuses freed slots, so live entries live in `[0,head)` too). Iterate the
   full per-thread partition (bounded ≤ cfg_sq_per_thread) or terminate after
   `state_store_count` examined entries, squashing every
   `valid && seq > squashed_num && !canWB`, dropping break-on-head. `canWB`
   guard stays (committed SC/AMO must survive).
2. **Defense-in-depth (optional)** — writeback engine restores "a store may
   write memory only if its ROB entry committed and not squashed": either the
   squash `squash_entry` marks per-entry `is_squashed` checked by
   `up_once_writeback_stores`, or `commit_stores` canWB-setting skips
   squashed entries. Primary alone passes this test.

**Affected:** `o3/lsq_parent_cl.py` (up_process squash walk),
`o3/sq_store_cl.py` (up_clear, up_once_writeback_stores).

**Validation:** target PASS + rv64si-p-* full + rv64mi-p-* + rv64ui-p-add/lwu
+ block tests SQStore 117 / LSQParent 265 / LQCore 118.

**Flags:** spec gap (LSQParent §3.4 walk silent on ring-wrap termination;
SQStore §3.10 writeback has no squash guard). Pre-existing: yes. HW-friendly:
yes (bounded loop / CAM check). Hard-decision minor: WB guard in commit_stores
vs writeback engine.

## Open issue carried (NOT in this arc)

`rv64mi-p-illegal` — SSIP interrupt delivery (vectored-interrupts test).
Separate mechanism; not part of this plan-set.
