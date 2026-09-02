# Plan-set: -v- Sv39 instruction-page-fault livelock (rvc-v, ziccid-v)

Date: 2026-08-31
Author: main agent (per pyo3-debug two-phase workflow)
Status: ROUNDS 1+2 complete; **R2 mechanism APPROVED by user (2026-08-31) → Phase 2 implement authorized**.

## Revision history

- **R1 (wrong, superseded):** fetch-fault wrong-path trap-dict poison. Analyzer
  proposed a commit-side ROB-head guard (the poisoned 0x4ffe write). Implementer
  placed it (2 variants); it removed the 0x4ffe writes but did NOT fix the
  livelock, because 0x4ffe is architecturally CORRECT (see R2). Guard reverted;
  commit trap-take is NOT the bug.
- **R2 (approved by user, then PLAN-GAP — no implementable target):** Sv39
  instruction-TLB fault-RECOVERY failure — `sfence.vma`/`fence.i` should
  invalidate the ITLB cached negative entry so a re-mapped page re-translates.
  **APPROVED by user**, but the implementer found the approved mechanism has NO
  implementable target in the validated harness: the bare-metal TB
  (`O3CoreBareMetalTbCL` → `_sv39_walk_fetch`, o3_core_bare_metal_tb_cl.py L1036)
  re-walks the Sv39 page table STATELESSLY on every fetch (no ICacheCL, no ITLB
  object, no cached translation/negative entry to invalidate). Fetch DOES
  re-probe 0x4ffe repeatedly (4×) yet the walker STILL returns fault even after
  handle_fault mapped page 0x4fc0 and the sret committed → points at the **Sv39
  walker / PTE-by-store visibility** (`_dcache_fwd_probe` / `_sv39_walk_fetch`
  fault result), NOT an ITLB stale entry. Mechanism does not apply; report as
  plan-gap.
- **R3 (implemented, then MISDIAGNOSIS):** "walker must emulate hardware A/D
  update (HADE=1)". Implementer added HADE-gated A/D writeback to
  `_sv39_walk_fetch` (mirroring `_sv39_walk`), but HADE=0 is the CORRECT state
  for rvc-v: `vm.c`'s `handle_fault` does SOFTWARE A/D update
  (`user_llpt[idx] |= PTE_A`), so the walker is supposed to fault on A-clear and
  let the handler set A (matching Spike). menvcfg/henvcfg are absent from the
  model (csr_file_cl.py:390), so HADE can never be 1. Fix inert under HADE=0;
  forcing HADE=1 would mask a real defect and is disallowed. Change reverted.
  **R3 premise refuted.**
- **R4 (analyzed, DISPROVEN):** "handler's PTE store not visible to walker"
  (PTE store-visibility gap). Trace shows the walker DOES see the A=1 store,
  demand-paging fills the code page, the leaf resolves, and fetch delivers the
  correct recovered instruction (`inst 0x4ffe = 0x8593`) — matching Spike
  byte-for-byte. The livelock persists AFTER fetch recovers (zero further
  fetch/PTE events before the timeout) — the core stalls DOWNSTREAM, not on the
  fetch walker/PTE path. `_sv39_walk_fetch`, `_sv39_walk`, `up_icache_resp`,
  store responder, `_dcache_fwd_probe` EXONERATED.
- **R5 (implemented, ACCEPTED-but-insufficient + plan-gap for completion):** the
  `_prepare_merge()` demand-fetch fix for the straddled next line was translated
  (direct inlined demand, avoiding `_pending_pc` coupling) and VERIFIED: the
  mapped straddle at 0x80004ffe completes, `addi` retires, no regressions
  (uc-p-rvc ni=1@1577, ui-p-add=1@2455, ui-p-sw=1@2390). **But does NOT HALT
  rvc-v**: two residual aliases of the same straddling code block it —
  (1) bare alias 0x4ffe: the straddled line 0x5000 is genuinely UNMAPPED
  (fault=12); the merge path `return False` and never surfaces the faulting
  straddled line into the fetch-fault DynInst recovery; (2) sign-extended alias
  0xffffffffffe04ffe: a pre-existing sign-extended-VA fetch-buffer instability
  (current line re-fetched every ~3-4 cyc races the straddle demand into the same
  shadow slot, shadow never stably fills). Both are NEW mechanisms. R5 fix itself
  is a genuine, regression-clean improvement.
- **R6 (current, this doc — complete mechanism):** BOTH residuals share one root:
  the R5 straddle demand added a **second writer on the single shadow fetch slot
  with no arbitration**. Complete fix (extends R5, same fetch block):
  (1) **On straddle FAULT** (residual 1): emit ONE fetch-fault DynInst for the
  spanning PC (fault=12, mtval=straddled VA 0x5000) via the existing fetch-fault
  path, and stop re-issuing B until the redirect-trap — mirroring current-line
  fault handling; reproduces Spike's fetch→fault→map→sret→re-fetch.
  (2) **On straddle VALID** (residual 2): full-VA dedup + reserve the straddle
  demand's shadow-slot ownership (current-line re-demand suppressed + shadow
  invalidation skipped while straddle in flight) so B fills stably. Extends ADR
  0017 (demand-XOR-peek-XOR-straddle), does not overturn it.
- **DTLB check (2026-08-31): CLEAN (code-verified)** — the `-v-` livelock is a
  fetch line-boundary merge stall, NOT an MMU/TLB defect. The D-side does NOT
  share the fetch fault-dropping mechanism: (1) every `_dtlb_req` is served by a
  FRESH stateless Sv39 walk (`_sv39_walk` / `_two_stage_walk`,
  o3_core_bare_metal_tb_cl.py) with no result caching and no negative-entry
  cache to go stale; (2) a DTLB translation fault takes `outcome ==
  "fault_complete"` in lsq_parent_cl.py — the load/store completes with a fault
  bundle that routes to the ROB as a real exception and SKIPS the D-Cache access,
  so it cannot re-demand into a livelock the way the fetch straddle did. R5 run
  also confirms no `D-TLB REQ` was even issued for the recovered (non-memory)
  instruction. The D-side shares no defect.

## Current status

**R1-R4 disproven. R5 + R6 IMPLEMENTED and VERIFIED (2026-08-31).** R6 mechanism
complete: straddle-fault surfacing (#1) + straddle shadow-slot ownership /
full-VA dedup (#2), extending R5. Focused regression confirms the `-v-` livelock
is resolved and no regressions:
- `rv64uc-v-rvc` **PASS** exit=1 cycles=114242 (within 200K cap) — primary target fixed.
- `rv64uc-p-rvc` PASS 1577 · `rv64ui-p-add` PASS 2455 · `rv64ui-p-sw` PASS 2389 — clean.
- DTLB check: **CLEAN (code-verified)** — stateless Sv39 walk + DTLB faults
  surface via `fault_complete` to the ROB; no negative caching / no re-demand
  livelock (see DTLB check notes).
- `rv64uziccid-v-ziccid` remains a **separate pre-existing timeout** (documented
  in run_all_vv_80000.sh); not resolved by R6.
Next: full `-p-` (204) + `-v-` (173) sweeps + Fetch/FrontEnd/BAC block tests.

## Problem: rv64uc-v-rvc (TIMEOUT) + rv64uziccid-v-ziccid (TIMEOUT) — Sv39 livelock

Both `-v-` tests livelock at user VA 0x4ffe with an Sv39 instruction-page-fault
appearance, but the REAL stall (R5) is a fetch line-boundary merge `data_stall`.
ONE shared fault.

### Root cause (R5 — evidence-backed, OVERRIDES R1-R4)

The recovered 32-bit instruction at VA `0x4ffe` (`0x8593`, `addi x11,x1,0`)
**straddles the 64-byte cache-line boundary** (byte offset 62, rem=2) into VA
`0x5000` (PA `0x80058000`). `_prepare_merge()`'s partial-line branch requires the
straddled next line to ALREADY be in the shadow fetch buffer, but ADR 0017
deleted the linear next-line prefetch, and the FTQ-peek prefetch only covers the
next-FT line (not a mid-FT straddled line). The shadow is never filled → fetch
livelocks in `data_stall` at PC `0x4ffe`.

### Evidence (R5, quoted ≤10 lines)

- The fetch recovers the code page correctly, THEN stalls on the straddle:
```
[COH IFREAD]  cyc=16993 vaddr=0x4fc0 pa=0x80057fc0 fault=0 inst 0x4ffe=0x8593
[FETCH-LOOP]  pc=0x4ffe byte_off=62 rem=2 isz=4 hw=0x8593 shadow_valid=False
[FETCH-MERGE-STALL] pc=0x4ffe shadow_not_ready -> data_stall HANG   (repeats to 20000)
```
- `0x8593` = `opcode 0x13` (OP-IMM / `addi`, rd=x11, rs1=x1) — a non-memory ALU
  op; no data access is ever issued. The D-TLB / D-cache / `_sv39_walk` translate
  correctly throughout (D-side exonerated).
- Affected: `per_thread_fetch_cl.py` `_prepare_merge()` (partial-line branch
  returns silently without issuing a fetch), `_fetch_cache_line()`,
  `_issue_peek_icache_request()`, fetch-loop merge site. NOT the Sv39 walkers.

### Proposed mechanism (R5 — functional spec)

Restore the spec-required **demand-fetch cascade** for line-straddling
instructions, reconciled with ADR 0017. Invariant: *the fetch never stalls
indefinitely on `remaining ∈ {1,2,3}` with a straddled next line and no request
in flight.*

1. **`_prepare_merge()` partial-line branch:** if the shadow does NOT hold the
   straddled line (`!shadow.valid || shadow.pc != active.pc + CacheLineWidth`),
   issue a **DEMAND fetch for `active.pc + CacheLineWidth`** via `_fetch_cache_line`
   — exactly what the branch's own `remaining==0` case already does — then stall
   (`data_stall`) WITH the request in flight; complete the merge when the response
   fills the shadow. Not a speculative prefetch (a 32-bit inst was detected
   crossing via `hw`/`inst_size`), so it does NOT reintroduce ADR 0017's blind
   linear prefetch.
2. **Request-source arbitration:** the straddled-line fetch is a DEMAND and owns
   that cycle's single I-cache request slot; it suppresses that cycle's FTQ-peek
   prefetch (extend ADR 0017's "demand XOR peek" guard so the merge-triggered
   demand has priority). Bounded by the existing linked-buffer quota.
3. Composes with demand paging: the straddled line VA `0x5000`→PA `0x80058000`
   fetches through the normal I-side path; its page-fault recovery proceeds via
   the software A/D + demand-page-fill flow that already worked.

**Fetch-side core change** (`per_thread_fetch_cl.py`). No TB/Sv39/PTE/TLB change
needed.

### Hard-decision flag (needs grill)

- **Arbitration strictness:** does the merge-demand suppress the FTQ-peek
  prefetch for that cycle (recommended: YES, demand-xor-peek, matching ADR 0017's
  single-request-source intent), or allow both with a priority queue? Recommended:
  demand-suppresses-peek, minimal and ADR-0017-consistent.

### Spec-gap flag (needs grill)

The code's partial-line `_prepare_merge()` omits the spec-mandated fetch cascade.
Fetch_Block_Spec §2.5 "Line boundary merge" — `fetchLine()` is "also triggered by
`prepareMerge()` when the shadow buffer needs the next cache line"; the
implementation omits it for `remaining ∈ {1,2,3}`. Fix is a small
spec-conforming change (not a hard-design divergence). Resolve: implement the
demand-fetch cascade (spec-conforming), keeping ADR 0017's no-blind-prefetch.

### Validation set

- `rv64uc-v-rvc` PASS (exit 1, within 200K cap); `rv64uziccid-v-ziccid` PASS
  within 200K cap; regression: `rv64uc-p-rvc`, `rv64ui-v-add` (or `rv64ui-p-add`),
  `rv64si-p-*`/`-v-` MMU set, a store-path test (`rv64ui-p-sw`/`rv64ui-v-sb`), all
  `-p-` (204) + `-v-` (173) sweeps, Fetch/FrontEnd/BAC block tests (the merge path
  is fetch-side).

### Spec/ADR ref

Fetch_Block_Spec §2.5 (Line boundary merge / `fetchLine`); ADR
`superpowers/o3_core/adr/0017-ftq-peek-driven-icache-request.md` (deleted the
linear next-line prefetch that used to fill the merge shadow — the fix re-adds a
bounded DEMAND, not a blind prefetch). The Sv39/MMU/TLB path (R1-R4) is NOT the
source. **Spec-gap + hard-decision flagged — resolve via grill.**