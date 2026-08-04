# SH: Load-Side Ordering Spec Gap (Test-8 escape) — Handoff Doc

**Author:** sh-debug2
**Date:** 2026-08-02
**Status:** APPROVED by team-lead. No code written (cross-file, needs spec amendment).
**Team:** pyo3-debug-round1

---

## 0. TL;DR

The `sh` test FAILs on a memory-ordering violation that the PyMTL3 o3 LSQ **cannot detect by construction** because the spec only models two order-enforcement scans (both store→younger-LQ), and explicitly **skips** any entry whose `eff_addr_valid == 0`. A load whose older store has an *unresolved physical address* therefore never gets checked — it executes, forwards, and commits out of order with the still-in-flight older store. This is the **test-8 escape**. It is a **spec gap**, not an implementation bug: the design faithfully implements what the spec sanctions.

The independently-justified SCAN-FIX commit (§3.4 Stage C spec-conformance + removes a `waiting_resp` silent-reset hazard) is **correct but insufficient**: it does nothing for `sh` (measured cycle-for-cycle inert, 12/12 pinned seeds). It must NOT be framed as a `sh` fix.

---

## 1. Verification Evidence (12/12 pinned seeds)

All runs used `PYMTL3_SCHED_PERM_SEED` to pin the schedule (see §2 for why `PYO3_SCHED_SEED` does not reach the scheduler RNG).

| Path | PERM_SEED=0 | PERM_SEED=3 | 12-seed batch |
|------|-------------|-------------|---------------|
| Canonical (loaded tree) | exit=17 / 813 cycles | exit=19 / 852 cycles | 12/12 FAIL |
| + scan fix | identical to canonical | identical | 12/12 FAIL |
| + scan fix + rename fix | identical to canonical | identical | 12/12 FAIL |

- Canonical, +scan-fix, and +scan-fix+rename-fix are **cycle-for-cycle identical** across all 12 seeds.
- The rename fix is **measured inert** on `sh` (collapse to exactly two deterministic exit classes is genuine evidence of control, not of any fix-induced timing shift).
- **Test-8 escape method:** the violator PC set is invariant across 12/12 seeds, both exit classes, both fix combinations. `0x80000328` is **never** in the `VIOLATION_HIT` line set.

> **Method self-correction (do NOT repeat):** an initial grep counted the PC `0x80000328` *anywhere in the log* and produced a false-positive "18/23" hit rate. The correct scope is `VIOLATION_HIT` lines only. Restricting to those lines, the PC is absent in all 12 runs. The next reader must grep the `VIOLATION_HIT` channel, not the whole log.

---

## 2. Seed Mechanism (root cause of "why pinning works")

`PYO3_SCHED_SEED` (worker `_run_one_test_worker.py:99-101`) calls the **global** `random.seed()`. The scheduler RNG is a **private** `random.Random()` instance inside `pymtl3_submodule/pymtl3/passes/sim/DynamicSchedulePass.py` (L95-117), seeded only by `PYMTL3_SCHED_PERM_SEED`. L103 `if _deterministic or _perm_seed:` confirms `PERM_SEED` implicitly forces the deterministic shuffle branch. The global seed cannot reach the private RNG.

Proof direction (hash of emitted schedule order):
- `PERM_SEED=0/1/2` → three distinct, individually reproducible orders (813 / 777 / ...).
- `PYO3_SCHED_SEED=5` vs `99` under otherwise-fixed config → reports `seed=<unset>` and yields two different hashes — it neither pins nor deliberately varies the schedule.

**Conclusion:** to make a run reproducible you MUST set `PYMTL3_SCHED_PERM_SEED`. Setting `PYO3_SCHED_SEED` alone gives a fresh random schedule per invocation. (Cite the submodule path, not `pymtl3/o3/DynamicSchedulePass.py`, which does not exist.)

---

## 3. The Spec Gap — (B)

### 3.1 What the spec models

- **§2.5 Violation CAM:** exactly two scans.
  1. **Store-side:** when a store executes, scan *younger* LQ entries (`store.lqIt` → LQ tail) for address overlap → raise `violation` → full squash.
  2. **Load-side:** when a load executes (gated by `LSQCheckLoads`), scan *younger* LQ entries for snoop-tracked overlaps. **This is snoop-tracking on LQ entries, not an SQ ordering check.**

- **§3.7** closes the taxonomy at exactly three mechanisms: store-on-load, load-on-load snoop, snoop-driven re-exec. None is a load-side *older-store* PA-unknown check.

- **L322 / L333** (eff_addr_valid skip): *"Downstream consumers (forwarding CAM §2.4, violation CAM §2.5, snoop scan §1.7) skip entries with `eff_addr_valid=0`; this is the reschedule signal..."* — described as a reschedule signal, **never** a violation.

- **L386** (§2.5 body) enumerates the two scans explicitly; the load-side one is snoop-tracking only.

### 3.2 The escape

When a **load** executes before its **older store** has resolved a physical address,
- the store's `eff_addr_valid == 0`, so even the store-side scan (which runs when the *store* executes, not the load) cannot have fired yet, and
- there is **no load-side scan over the SQ** at all — the load path's SQ walk is **forwarding-only** and silently skips stores with `eff_addr_valid == False`.

Result: the load completes and commits with no violation raised. gem5's `lsq_unit.cc` performs a symmetric load-side check, but the spec only models its *snoop-marked* variant (§1.7 / `lsq_unit.cc:549-568`), **not** the unresolved-PA-older-store case. That precise omission is the gap.

### 3.3 gem5 contrast

- Spec cites `lsq_unit.cc:549-568` for the load-on-load snoop scan — gem5's symmetric load-side ordering check exists in the C++ the spec references.
- The spec models only the snoop-marked variant, not the unresolved-PA-older-store check. This is the gap to close.

---

## 4. Proposed Amendment (for the next owner — spec change required)

Add a **load-completion SQ scan** gated by the load's own execute, covering *older* SQ entries:

```
when a load executes and eff_addr_valid == 1:
    for sqIt in [load.storeWBIt .. load.sqIt):   # older stores only
        if state_sq[sqIt].eff_addr_valid == 0:
            # older store PA still unknown -> defer load (reschedule),
            # NOT a violation; do NOT forward/commit
            mark_load_needs_older_store_resolve(load)
            continue
        if overlap(state_sq[sqIt].phys_addr, load.phys_addr):
            raise violation(violator=sqIt, loader=load)  # oldest-store-wins
```

**Critical edge case — `eff_addr_valid == False` on the older store:** per L322/L333 this is the *reschedule* signal, not a violation. The new scan must **defer** the load (re-issue after the older store resolves) rather than raise a violation or silently forward. This preserves the existing reschedule semantics and closes the escape without changing the violation taxonomy.

This is a spec amendment + cross-file implementation (LSQ CL blocks + possibly IQ/Commit handshake), so it is **out of scope** for this round's `sh` work and descoped here.

---

## 5. SCAN-FIX Commit Framing

Keep SCAN-FIX as its **own independently-justified commit**. Commit message must say:

> "spec-conformance (§3.4 Stage C) + removes `waiting_resp` silent-reset hazard"

**NOT** "fixes `sh`". It is correct and insufficient for the test-8 escape, and this doc makes that explicit. The rename fix (sw-debug2) remains approved and inert on `sh`.

---

## 6. Files Touched / Not Touched

- **Touched:** none of the contested files. This is a documentation handoff only.
- **Written:** `docs/reviews/sh_load_side_ordering_spec_gap.md` (this file).
- **Next owner inputs needed:** a spec amendment to §2.5/§3.7 adding the load-completion older-store SQ scan, then the matching LSQ CL implementation.

---

## 7. Citations Index

| Claim | Location |
|-------|----------|
| Two scans, load-side is snoop-only | LSQ_Block_Spec.md §2.5 (L384-390) |
| Three mechanisms taxonomy | §3.7 (L993-1000) |
| eff_addr_valid==0 skipped / reschedule | L322, L333 |
| Scan enumeration | L386 |
| gem5 load-on-load snoop scan | `lsq_unit.cc:549-568` (spec §1.7 / §3.7) |
| Scheduler private RNG | `pymtl3_submodule/pymtl3/passes/sim/DynamicSchedulePass.py` L95-117 |
| Worker global seed | `_run_one_test_worker.py` L99-101 |
