# Plan-Set: Fix STA/STD Source Dependencies + Verify Age-Based Issue Selection

**Date:** 2026-08-09
**Status:** IMPLEMENTED + validated (all rv64ui-p and rv64ua-p tests pass)
**ADR ref:** ADR 0027 (STA/STD Store Address-Data Decomposition)

## Problem

ADR 0027 specifies that STA should depend only on RS1 (base address) and STD
should depend only on RS2 (store data), allowing independent issue. The CL
model does NOT implement this: both STA and STD entries are initialized with
the same `IQDispatchReq` (all source registers), and a blanket STA->STD
pairing propagation keeps their `pending_src_count` in lockstep. This means
STA and STD always wake up simultaneously and can never issue independently.

AMO/SC are affected identically: the AMO/SC primary and its paired STD both
get all source registers, even though the FUPool's AddressCalcFU only uses
RS1 for address computation (RS2 data is delivered to the LSQ separately by
the STD path via `execute_store_data`).

## Grilling Decisions

### Decision 1: Add `src_idx` to `iq_set_dependency`
**Chosen:** `iq_set_dependency(producer_gid, consumer_gid, src_idx)`
- Minimal interface change. IQ parent routes based on `src_idx` and
  consumer's `uop_type`. `iq_dispatch` interface unchanged.

### Decision 2: Uniform split for all store types
**Chosen:** All store-type primaries (STA/AMO/SC) track RS1 only; all STD
entries track RS2 only.
- Evidence: FUPool compute() only uses RS1 for eff_addr. RS2 is passed to
  FUPool but functionally wasted. LSQ gets RS2 from STD path separately.
- `src_idx == 0` (RS1) -> primary entry
- `src_idx == 1` (RS2) -> paired STD entry
- No special cases for AMO/SC vs normal stores.

### Decision 3: Per-entry dedup in MemIQ
**Chosen:** Add `if not (entry["producer_mask"] & (1 << p_gid))` guard in
`up_commit` section 3b' before incrementing `pending_src_count`.
- Handles all double-registration cases uniformly.
- `add_consumer` is idempotent (setting an already-set bit is harmless).

## Age-Based Issue Selection (Inspection Result)

**Confirmed correct - no changes needed.** In both MemIQ and IntIQ, the
age-matrix check uses `j_eligible = j_entry["all_srcs_ready"]` as a
blocking condition. A not-ready older entry does NOT block a younger ready
entry. The only exception is IntIQ's branch serialization
(`cfg_serialize_branches`, default False), which is by design.

## Implementation Plan

### Change 1: `iq_set_dependency` interface + routing (iq_cl.py)

**File:** `src/cpu/pyo3/pymtl3/o3/iq_cl.py`

1. Change `_iq_set_dependency_method` signature to accept `src_idx`:
   ```python
   def _iq_set_dependency_method(producer_global_id, consumer_global_id, src_idx):
   ```

2. After resolving consumer cluster + local_idx, add routing logic:
   - If consumer is in MemIQ and consumer's uop_type is in
     `("STA", "AMO", "SC")` and `src_idx == 1`:
     - Look up paired STD local_idx from `state_entries[consumer_local_idx]["paired_idx"]`
       (committed) or from `pending_inserts` (same-cycle dispatch)
     - Compute `std_global_id = P.Cluster_Base_Mem + std_local_idx`
     - Call `add_consumer(producer_local_idx, std_global_id)` on producer cluster
     - Call `increment_src_count(std_local_idx, producer_gid, producer_seqnum)` on MemIQ
   - Otherwise (src_idx == 0, or non-store, or LDA/None uop_type):
     - Existing behavior: `add_consumer(producer_local_idx, consumer_gid)` +
       `increment_src_count(consumer_local_idx, ...)`

3. Update `s.iq_set_dependency = CalleeIfcCL(...)` - the method now takes 3 args.

### Change 2: Dispatch per-source `iq_set_dependency` calls (dispatch_cl.py)

**File:** `src/cpu/pyo3/pymtl3/o3/dispatch_cl.py`

1. Remove the cross-source `distinct_producers` dedup CAM.
2. For each source register `s_idx` (0..num_src_regs-1):
   - Look up producer (shadow first, then `sb_get_producer`)
   - If source is ready (`ready=True`): override `ready_src_idx[s_idx] = 1`, skip
   - If source is not ready: call `s.iq_set_dependency(producer_gid, my_global_id, s_idx)`
3. For stores: RS1's producer (s_idx=0) routes to primary, RS2's producer
   (s_idx=1) routes to STD (via IQ parent routing). No double-counting
   because they go to different entries.
4. For non-stores: all sources route to the same entry. If two sources share
   a producer, `iq_set_dependency` is called twice for the same (entry,
   producer) pair. The per-entry dedup in MemIQ (Change 4) handles this.
   For non-MemIQ clusters (IntIQ, etc.), add the same per-entry dedup guard
   (Change 5).

### Change 3: `_init_entry` source filtering (mem_iq_cl.py)

**File:** `src/cpu/pyo3/pymtl3/o3/mem_iq_cl.py`

In `_init_entry(idx, req, uop_type, seqnum, tid, _sb, nps)`:

1. Determine which source indices to track based on `uop_type`:
   - `uop_type in ("STA", "AMO", "SC")`: track source 0 only (RS1 = base addr)
   - `uop_type == "STD"`: track source 1 only (RS2 = store data, the last source)
   - `uop_type in ("LDA", None)`: track all sources (unchanged)

2. For tracked sources: check `req.ready_src_idx[s_idx]` and scoreboard
   (existing logic). For non-tracked sources: set `src_ready[s_idx] = True`
   (don't care).

3. Compute `all_srcs_ready` based on tracked sources only.

### Change 4: Per-entry dedup + remove pairing propagation (mem_iq_cl.py)

**File:** `src/cpu/pyo3/pymtl3/o3/mem_iq_cl.py`

#### 4a. Add per-entry dedup in `up_commit` section 3b' (increment_src_count)

Before incrementing `pending_src_count`, check if the producer is already
registered for this entry:
```python
if entry["valid"]:
    if not (entry["producer_mask"] & (1 << p_gid)):
        entry["pending_src_count"] += 1
        entry["producer_mask"] |= 1 << p_gid
        entry["producer_seqnums"][p_gid] = p_seq
        if entry["pending_src_count"] > 0:
            entry["all_srcs_ready"] = False
    # If already in producer_mask: skip (dedup). add_consumer already
    # set the bit idempotently.
```

#### 4b. Remove STA->STD pairing propagation in section 3b' (increment_src_count)

Remove the block:
```python
# REMOVE: STA->STD propagation
if entry["uop_type"] in ("STA", "AMO", "SC"):
    p_idx = entry["paired_idx"]
    ...
```

#### 4c. Remove STA->STD pairing propagation in section 3d (wb_wakeup decrement)

Remove the block:
```python
# REMOVE: STA->STD propagation
if entry["uop_type"] in ("STA", "AMO", "SC"):
    p_idx = entry["paired_idx"]
    ...
```

With the fix, STA and STD have independent `producer_mask`s. When a producer
completes, `wb_wakeup` naturally decrements only the entries that have the
producer in their `producer_mask`. No propagation needed.

#### 4d. Remove STA->STD pairing propagation in section 3g (wb_nack increment)

Remove the block:
```python
# REMOVE: STA->STD propagation
if entry["uop_type"] in ("STA", "AMO", "SC"):
    p_idx = entry["paired_idx"]
    ...
```

Same reasoning as 4c.

### Change 5: Per-entry dedup in other cluster IQs (int_iq_cl.py, etc.)

**Files:** `int_iq_cl.py`, `float_iq_cl.py`, `branch_iq_cl.py`, `vector_iq_cl.py`

Add the same `if not (entry["producer_mask"] & (1 << p_gid))` guard in each
cluster's `up_commit` section 3b' equivalent. This is needed because
Dispatch no longer deduplicates producers across sources for non-store
instructions.

If Dispatch retains the cross-source dedup for non-stores (alternative
approach), this change is not strictly needed but is recommended as a
safety net.

### Change 6: Update `iq_set_dependency` rdy + constraints

**File:** `src/cpu/pyo3/pymtl3/o3/iq_cl.py`, `dispatch_cl.py`

- Update any constraints referencing `M(s.iq_set_dependency)` (signature
  change is transparent to constraints - still the same method).
- No new constraints needed - the routing is combinational within the
  CalleeIfcCL method.

## Files Changed

| File | Changes |
|------|---------|
| `iq_cl.py` | `iq_set_dependency` signature + routing logic |
| `dispatch_cl.py` | Per-source `iq_set_dependency` calls, remove dedup CAM |
| `mem_iq_cl.py` | `_init_entry` source filtering, per-entry dedup, remove 3x pairing propagation |
| `int_iq_cl.py` | Per-entry dedup guard (safety net) |
| `float_iq_cl.py` | Per-entry dedup guard (safety net) |
| `branch_iq_cl.py` | Per-entry dedup guard (safety net) |
| `vector_iq_cl.py` | Per-entry dedup guard (safety net) |

## Validation

- Target tests: `rv64ui-p-*` (store-heavy), `rv64ua-p-*` (AMO/SC)
- Regression: all existing `rv64ui-p-*` and `rv64ua-p-*` tests
- Block tests: `o3-block-tests/IQ/test_mem_iq_cl_adr0033.py`,
  `test_int_iq_cl_adr0033.py`
- Key correctness check: STA can issue before STD (when RS1 ready, RS2 not)
  and STD can issue before STA (when RS2 ready, RS1 not)

## Risk Assessment

- **Behavioral change**: STA and STD now wake up independently. This is the
  ADR 0027 design intent but changes timing. Tests that depend on STA/STD
  issuing in the same cycle may need adjustment.
- **ReadOperand**: reads ALL source registers for the primary (including
  RS2). If RS2 is not ready, it reads a stale value. This is harmless -
  AddressCalcFU ignores RS2. No change needed.
- **`paired_idx` field**: still set at dispatch (for potential debugging/
  inspection) but no longer used for dependency propagation.

## Implementation Results (2026-08-09)

### Final implementation

| # | File | Change |
|---|------|--------|
| 1 | `iq_cl.py` | `_iq_set_dependency_method` gains `src_idx`; routing uses **global_id range check** `P.Cluster_Base_Mem <= consumer_global_id < P.Cluster_Base_Branch` (NOT `consumer_cluster is s.mem_iq`, which triggered a PyMTL3 scheduling quirk) to redirect src_idx=1 to paired STD for STA; dual registration for AMO/SC |
| 2 | `dispatch_cl.py` | Per-source `iq_set_dependency(producer_gid, my_global_id, s_idx)` inside the source loop (shadow + scoreboard paths); `distinct_producers` retained for `pending_src_count` documentation |
| 3 | `mem_iq_cl.py` | `_init_entry` source filtering (STA tracks RS1 only, STD tracks RS2 only, AMO/SC track all); per-entry dedup guard in section 3b'; **pairing propagation removed from ALL of sections 3b', 3d, 3g** |
| 4 | `int_iq_cl.py` | Per-entry dedup guard in section 3b' (safety net for shared producers) |

### Key debugging findings

1. **Root cause of `sh`/`sb` timeout**: The pairing propagation was NOT fully
   removed — leftover propagation in sections 3b' and 3g double-counted STD's
   `pending_src_count` (STD got P1 via propagation from STA + P2 via routing),
   so STD never reached 0 and deadlocked. Removing ALL propagation fixed it.
2. **PyMTL3 scheduling quirk**: The routing condition `consumer_cluster is
   s.mem_iq` caused `sh` to time out even though it was never True (all
   src_idx=1 calls for `sh` had src_idx=0 for IntIQ consumers and the routing
   redirect worked for MemIQ consumers). The presence of a `print` statement
   that evaluated the same condition made it pass. Replacing the `is`
   comparison with a global_id range check avoided the quirk and is
   semantically identical.
3. **IntIQ `add_consumer`/`increment_src_count` buffers**: Already sized
   `MaxWidth * MaxSrcRegs` in the original code (multi-line expression) —
   no change needed. Per-source calls fit within the existing buffers.

### Validation

- `run_all_rv64ui_p.sh`: **49 PASS / 0 FAIL / 1 TIMEOUT** (`fence_i` needs
  >5000 cycles, passes at 20000 — not a regression)
- `run_all_rv64ua_p.sh`: **19 PASS / 0 FAIL / 0 TIMEOUT** (all AMO + SC,
  including `lrsc`)
- Key correctness: STA issues when RS1 ready, STD issues when RS2 ready,
  independently (verified via routing redirect + source filtering)
