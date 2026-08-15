# Plan rv64si-p-dirty — walker must observe committed stores (store-forwarding probe)

> **Status:** REVISED + RE-GRILL APPROVED (2026-08-14) — Phase 2 implementer authorized
> (round 2 of the plan-revision loop; the revised mechanism adds the TB responder fix).
> **Date:** 2026-08-14
> **Problem:** `rv64si-p-dirty` schedule-flakiness (open issue). The TB walker reads PTEs
> from TB memory directly, bypassing the store queue — a ROB-retired but not-yet-SQ-
> written-back store is invisible to a younger store's walk (FAIL exit=9 TESTNUM 4 /
> TIMEOUT TESTNUM 3).
> **Analyzers:** `sa-rv64si-dirty-pymtl3` (2 phases: root cause + sync investigation).
> **User redirect (grill):** "isn't there any sync operation after writing the PTEs?" →
> investigated: the test DOES use `sfence.vma` after both PTE writes, and the model's
> fence is ALREADY a store-draining sync (`IsNonSpeculative`, Commit releases only when
> `not iew_has_stores`) — but its gate has a ~1-cycle lag that lets it slip past a not-yet-
> fired store, and the A/D-writeback case has NO software sync. **The probe is required;
> a sync-flush alone is insufficient.**

---

## 1. Root cause

`_sv39_walk` / `_sv39_walk_fetch` / `_two_stage_walk` in `o3_core_bare_metal_tb_cl.py`
read each PTE via `s.mem_read(pte_paddr, 8)` directly from TB memory. The store queue's
writeback to TB memory is schedule-dependent (5-9 cycle window); a store that ROB-retired
but hasn't reached TB memory yet is invisible to a younger store's walk → stale PTE →
FAIL/TIMEOUT. This is a **missing memory-ordering guarantee at the core/TB boundary**
(ADR 0039's "committed memory" lags the SQ writeback), not an in-core M<U/U<U gap.

## 2. Mechanism (grill-approved)

### 2.1 Keep the core-side fence-release gate (already correct)

The model's `sfence.vma` is `IsNonSpeculative=True`; Commit releases it only when
`not iew_has_stores` (`commit_cl.py:1171-1184`, `iew_has_stores = storesToWB>0 OR
storeInFlight OR pending_store_complete OR pending_commit_stores`) — a real store-buffer
drain. This is the correct TSO ordering and stays.

### 2.2 Add the TB-side store-forwarding probe (D1: TB-side only)

In `_sv39_walk` / `_sv39_walk_fetch` / `_two_stage_walk`, before each `mem_read(pte_paddr, 8)`:
check the TB's D-Cache store buffers (`_dcache_store_pending` + held list) for a store whose
`phys_addr` matches the PTE address (8-byte aligned); use the latest forwarded data on hit.
This is exactly the `BGE_FWD_FROM_TB` experiment, which fixes the FAIL deterministically.
HW-friendly: models the real store-buffer-forwarding path; does NOT drain the store buffer
on a fence. (The SQ-side phys-addr probe — completeness/future-proofing — is explicitly
out of scope for this fix; TB-side is sufficient for the current model's timing.)

### 2.3 ADR 0039 wording update (D2)

Two phrasing changes to `/home/cp/gem5/src/cpu/pyo3/docs/superpowers/o3_execute/adr/0039-mmu-interface-outside-core.md`:
1. Line 32 "the walker reads committed memory" → "reads through the D-Cache store path
   (committed memory + store-buffer forwarding probe)".
2. Line 76 "sfence.vma/hfence.* remain no-ops — a stateless walker sees mapping changes on
   the next request" → the MMU-stays-stateless part stands, but add that the walker probes
   the store buffer so committed stores are visible without a sync, and that the fence's
   ordering (serialize behind the store-buffer drain) is a core-side behavior, not an MMU event.

## 2.4 REVISED mechanism — TB responder scheduling fix (re-grill D1+D2, 2026-08-14)

The implementer's plan-gap analysis (round 1) showed the probe eliminates the FAIL exit=9 but
elevates a pre-existing natural-schedule TIMEOUT (~0-17% → ~50-100%). The plan-gap analyzer
(root cause): the elevated TIMEOUT is a **pre-existing missing-scheduling-constraint bug** at the
core↔TB responder boundary — the relative order of TB `up_tlb_resp`/`up_icache_resp` vs core
`DTLBProbeCL.up_process`/`up_fire_result` is unconstrained, so under a bad `random.shuffle`
order the trap-squash races fetch, which free-runs off `.text.init` → fetch access-fault livelock
→ TIMEOUT. Ruled out: icache_resp "drop" (zero drops by instrumentation) and "stale MPRV/MPP"
(Spike-proven architecturally correct).

**Re-grill-approved fix (D1 — rdy-guard + trap-first ordering):**
1. **rdy-guard the TB `up_icache_resp`:** mirror the in-core `ICacheCL.up_forward_outputs`
   pattern (`icache_cl.py:712-729` — `if s.icache_to_fetch.rdy(): s.icache_to_fetch(resp)`) so
   the TB only fires a response when the core can accept it (backpressure, not blind send).
2. **trap-first ordering:** constrain the DTLB fault-result path ahead of fetch's free-run — the
   TB `up_tlb_resp`/`dtlb_resp` must be ordered before core dispatch so the trap lands before
   fetch runs off the end of the code.
**Re-grill-approved scope (D2 — both fixes in this arc):** the probe (FAIL) + the responder race
(TIMEOUT), plus the ADR 0039 wording update (probe + responder ordering contract).

## 3. Scope boundaries

- **NOT in scope:** the SQ-side phys-addr probe (future-proofing, deferred); draining the store
  buffer on a fence (HW-unfriendly); the natural flake (not reproducible without stall injection
  — the latent bug is the walker bypassing the store buffer).
- `_two_stage_walk` and `_sv39_walk_fetch` get the same probe (same latent bug class).
- **NOT in scope:** the "stale MPRV/MPP" (ruled out — Spike-proven correct); the icache_resp
  "drop" (ruled out — zero drops).

## 4. Repro + validation test set

- **Repro (forced):** `export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-rv64si-dirty-pymtl3`
  then `PYTHONHASHSEED=3 BGE_STORE_STALL=10 python3 src/cpu/pyo3/tools/sched_bisect/pyo3_run_one.py
  rv64si-p-dirty --max-cycles 30000` → FAIL exit=9; with fix → PASS.
- **Validation:** rv64si-p-dirty (stall 0/8/10/40), perm-seeds 0-39, det=1 4 seeds; regression:
  rv64si-p-icache-alias, rv64si-p-csr, rv64mi-p-csr, rv64ssvnapot-p-napot, rv64mzicbo-p-zero,
  rv64ud-p-fcvt, rv64ui-p-add; relevant block tests (LSQParent/SQStore/DTLBProbe/Testbench).
  (Note: rv64mi-p-illegal flakes FAIL/TIMEOUT in both canonical and copy — pre-existing, unrelated.)

## 5. Refs + flags

- ADR 0039 (amended per §2.3); the fence-release gate (`commit_cl.py:1171-1184`,
  `lsq_parent_cl.py:2245-2262`) is the core-side sync the user asked about.
- **Flag (grill D1):** TB-side probe only — sufficient now; SQ-side probe deferred.
- **Flag (grill D2):** ADR 0039 wording updated in this fix.
