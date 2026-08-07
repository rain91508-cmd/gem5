# Plan-Set: rv64ui-p-sd Schedule-Dependent Frontend Deadlock (Problem 7)

**Date:** 2026-08-06
**Analyzer:** sa-sd-frontend-deadlock-pymtl3 (Phase 1)
**Status:** Grill-gate APPROVED (2026-08-06). User chose M<M root-cause fix in frontend_cl.py.

---

## Cross-fix-conflict section

Single problem, no conflicts. The fix touches only `frontend_cl.py` (adding M<M constraints in `FrontendCL.construct()`). No other plan touches this file's constraint section.

---

## Problem 7: rv64ui-p-sd schedule-dependent frontend deadlock

### Root cause

The PyMTL3 scheduler does not infer the constraint chain
`U(up_backward_bus) < M(frontend.backward_ctrl) < M(bac.tick_req_ifc) < U(bac.up_tick)`
because it does not trace through CalleeIfcCL methods that call CallerIfcCLs
(the M<M link is missing). When the scheduler places `bac.up_tick` before
`up_backward_bus`, BAC's `_check_signals_and_update` is entirely skipped
(because `_pending_tick_req` is still None), preventing BAC from exiting the
FTQFull state (Priority 10) or recovering from Invalid FTQ (Priority 7).
BAC can **enter** FTQFull via the check in `_generate_fetch_targets`
(independent of `tick_req`), but can **only exit** via Priority 10 inside
`_check_signals_and_update`, which is gated by `if tick_req is not None`.
This asymmetry creates a permanent deadlock.

### Evidence

- Seed 0 (PASS): BUS=46, BAC=47 (BUS before BAC, tick_req visible)
- Seed 6 (FAIL): BUS=51, BAC=46 (BAC before BUS, tick_req=None, _check_signals_and_update SKIPPED)
- Passing seed 2 also has BUS after BAC (BUS=49, BAC=43), polluting the consensus
- BAC code: line 403 gates `_check_signals_and_update` on `tick_req is not None`; lines 600-603 Priority 10 (exit FTQFull) is inside that gate; line 765 FTQFull entry is NOT gated
- Deadlock loop: BAC fills FTQ (cnt=8) -> enters FTQFull -> up_backward_bus runs after bac.up_tick -> tick_req=None -> Priority 10 never checked -> BAC permanently stuck -> Fetch can't consume -> Decode starved -> permanent deadlock

### Data flow chain (verified by main agent)

```
U(up_backward_bus) [o3_control_cl.py:343, @update_once]
  -> calls s.backward_ctrl_out(bus) [line 449]
    -> M(frontend.backward_ctrl) [//= connection, frontend_cl.py:242]
      -> _backward_ctrl_method [frontend_cl.py:221] calls:
        -> s.call_fetch_bc(req) [line 226] -> M(fetch.backward_ctrl) -> writes fetch._pending_*
        -> s.call_decode_bc(req) [line 228] -> M(decode.backward_ctrl) -> writes decode._pending_*
        -> _forward_bac_bc_from_backward_bus(req) [line 231]
          -> s.call_bac_bc(bac_bus) [line 353] -> M(bac.tick_req_ifc) -> writes bac._pending_tick_req

Existing M<U constraints (inside consumers, already correct):
  M(fetch.backward_ctrl) < U(fetch.up_dispatch)  [fetch_cl.py:1632]
  M(decode.backward_ctrl) < U(decode.up_dispatch) [decode_cl.py:2369]
  M(bac.tick_req_ifc) < U(bac.up_tick)            [bac_cl.py:1258]

BROKEN LINKS (M<M not inferred by scheduler):
  M(frontend.backward_ctrl) < M(fetch.backward_ctrl)  [via call_fetch_bc]
  M(frontend.backward_ctrl) < M(decode.backward_ctrl) [via call_decode_bc]
  M(frontend.backward_ctrl) < M(bac.tick_req_ifc)     [via call_bac_bc]
```

### Affected block(s)/functions

- `frontend_cl.py` (FrontendCL): **THE FILE TO CHANGE** - add M<M constraints in `construct()` for the `_backward_ctrl_method` -> CallerIfcCL forwarding chain
- `bac_cl.py` (BACCL): The `if tick_req is not None` gate around `_check_signals_and_update` (line 403) - NOT changed, but is the code location where the bug manifests
- `o3_control_cl.py` (O3ControlCL): `up_backward_bus` - NOT changed, but is the producer

### Authorized mechanism (grill-gate approved)

Add M<M constraints in `FrontendCL.construct()` (frontend_cl.py) to fix the
root cause: the scheduler cannot trace through CalleeIfcCL method bodies that
call CallerIfcCLs. The `_backward_ctrl_method` (behind `s.backward_ctrl`)
calls `s.call_fetch_bc`, `s.call_decode_bc`, and `s.call_bac_bc` without
M<M constraints, so the scheduler doesn't know these sub-calls must be
ordered after `backward_ctrl`.

**Constraints to add** (in `frontend_cl.py`, near the existing
`add_constraints` block around line 432-443):

```python
s.add_constraints(
    M(s.backward_ctrl) < M(s.call_fetch_bc),
    M(s.backward_ctrl) < M(s.call_decode_bc),
    M(s.backward_ctrl) < M(s.call_bac_bc),
)
```

Optionally add rdy constraints following the existing pattern (e.g., BAC has
`M(s.tick_req_ifc.rdy) < U(up_tick)`), but the primary fix is the three M<M
constraints above.

**Invariant restored:** The backward control bus (carrying commit squash,
drain stall, resource availability) must be forwarded from
`frontend.backward_ctrl` to all sub-component CalleeIfcCLs
(fetch.backward_ctrl, decode.backward_ctrl, bac.tick_req_ifc) before their
`@update_once` blocks read the pending buffers. The M<M constraints complete
the inference chain:
`U(up_backward_bus) < M(frontend.backward_ctrl) [inferred] < M(sub-callees) [NEW] < U(consumers) [existing]`

**No cycle risk (verified):**
- Forward chain: `U(up_backward_bus) < M(backward_ctrl) < M(sub-callees) < U(consumer blocks)`
- No back-path from fetch/decode/bac update blocks to `up_backward_bus` or `backward_ctrl`
- Existing constraints compatible: `U(iq.up_fu_complete) < U(fetch.up_dispatch)` (IQ before fetch) doesn't interact with the backward_ctrl chain

### Repro recipe + validation test set

**Reproduce:**
```bash
cd /home/cp/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-sd-frontend-deadlock-pymtl3
PYMTL3_SCHED_PERM_SEED=6 python3 tools/sched_bisect/pyo3_run_one.py rv64ui-p-sd --max-cycles 20000
# Expected: TIMEOUT
```

**Validate fix (must PASS all):**
- rv64ui-p-sd at ALL 20 perm seeds (0-19) - `for s in 0..19: PYMTL3_SCHED_PERM_SEED=$s python3 tools/sched_bisect/pyo3_run_one.py rv64ui-p-sd --max-cycles 20000`
- Regression: representative rv64ui-p-* (add, ld, sd, jal, beq, sw, sh) at failing seeds {6,8,9,15,17}
- No UpblkCyclicError (model construction succeeds)
- Block tests: Frontend (72/72), Fetch (186/186), Decode (105/105), BAC (96/96)
- No new PendingVarCheckPass violations

### Spec/ADR ref + flags

- **Spec ref:** Frontend Block Spec §3.5 (Squash Flow), BAC Block Spec §2.2 (Signal Checking and State Update - 13-priority chain), FTQ Block Spec §5.3 (Transition Priority)
- **Flag: Spec gap (documentation only, not a code change).** BAC Block Spec §2.2 defines the 13-priority chain as running during `checkSignalsAndUpdate()`, which the CL implementation gates on `tick_req is not None`. The constraint fix doesn't change this - it just ensures correct scheduling order. The spec gap is a CL modeling artifact (in HW, the backward bus is combinational).
- **Flag: HW-friendly.** The constraint fix is HW-neutral (constraints are CL-only scheduling hints; HW has combinational backward bus).
- **Flag: PyMTL3 framework limitation.** The root cause is that PyMTL3's constraint inference does not trace through CalleeIfcCL -> CallerIfcCL -> CalleeIfcCL call chains. This affects all multi-level CalleeIfcCL forwarding patterns.
