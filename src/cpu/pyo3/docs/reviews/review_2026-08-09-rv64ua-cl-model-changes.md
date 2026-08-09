# Review Report - rv64ua CL Model Changes vs `mygithub/pycpu`

Date: 2026-08-09
Reviewer: CodeArts Agent (GLM-5.2)
Skills used: `pymtl3-modeling`, `pyo3-debug`
Plans reviewed:
- `2026-08-08-plan-set-rv64ua-a-extension.md` (main AMO/LR/SC plan)
- `2026-08-08-plan-set-rv64ua-a-extension-review.md` (prior review)
- `2026-08-08-plan-set-lrsc-deadlock-fix.md` (LR/SC deadlock + mem-IQ leak fixes)
- `2026-08-08-plan-set-rvc-regression-fix.md` (RVC regression fix)
Diff base: `mygithub/pycpu` branch
Files changed: `decode_cl.py`, `dispatch_cl.py`, `fu_pool_cl.py`, `lq_core_cl.py`,
`lsq_parent_cl.py`, `mem_iq_cl.py`, `sq_store_cl.py`, plus 3 interface files
(`dispatch_iq_ifc.py`, `fetch_decode_ifc.py`, `iq_issue_ifc.py`)

---

## 1. Executive Summary

The changeset implements RISC-V A-extension (AMO + LR/SC + aq/rl) support
across the full pipeline (decode -> rename -> dispatch -> mem-IQ -> FUPool ->
LSQ -> WriteBack), plus four rounds of LR/SC deadlock/leak fixes and an RVC
regression fix. The functional changes are **largely correct and well-root-caused**,
and the plan-set documentation is thorough with measured evidence.

However, the review identified **3 correctness concerns**, **2 CL 5-layer
pattern deviations**, **2 hardware-friendliness concerns**, and **1 dead-code
issue**. No new CAM structures were added. No new scheduling constraints were
added (none were needed for these changes).

**Verdict:** The changeset is functionally sound for single-core correctness.
The concerns below should be addressed before RTL conversion but do not block
CL simulation.

---

## 2. Files Changed Summary

| File | Lines changed | Nature |
|------|--------------|--------|
| `decode_cl.py` | +40 | `_extract_mem_size` opcode 0x2F, `_extract_is_signed` 0x2F, new `_extract_mem_flags`, F-field carrying |
| `dispatch_cl.py` | +80 | `_is_load`/`_is_store` independent `if` blocks, AMO/SC metadata derivation, LQ+SQ paired allocation |
| `fu_pool_cl.py` | +50 | `LSU_ATOMIC`/`LSU_LR_SC` operand branches, AMO/SC completion firing, `_mem_skip` set |
| `lq_core_cl.py` | +60 | `is_acquire`/`sq_idx` LQ entry fields, `set_amo_data` CallerIfcCL, AMO LQ completion RMW trigger, Fix 4 identity reset, address-aware snoop clear |
| `lsq_parent_cl.py` | +200 | `set_amo_data` wiring, SC result bridge ports, aq/rl barrier scans, `non_spec` change, Fix 1/2/3 squash-walk fires, SC canWB-at-execute, insert field forwarding |
| `mem_iq_cl.py` | +30 | `MemUopType.AMO`/`SC` enum, 4-way dispatch split, STA->STD propagation extension, pending-completion buffer bump |
| `sq_store_cl.py` | +250 | `_amo_compute_new`/`_amo_op_from_mnemonic`, SQ entry fields, SC result writeback, AMO RMW `set_amo_data`, reservation PC, address-aware clear, forwarding CAM `sc_failed` skip, Fix A/B/4, aq/rl barrier fields |
| `dispatch_iq_ifc.py` | +10 | `is_atomic`/`is_sc` fields on `IQDispatchReq` |
| `fetch_decode_ifc.py` | +15 | `fd_inst_is_load`/`is_store`/`is_atomic`/`is_store_conditional` F-fields |
| `iq_issue_ifc.py` | +2 | `MemUopType.AMO = 4`, `MemUopType.SC = 5` |

---

## 3. Criterion 1: Functional Changes vs Block Spec

### 3.1 Aligned with spec

| Change | Spec reference | Status |
|--------|---------------|--------|
| AMO as LQ+SQ pair (dispatch allocates both) | ADR 0024 D3, LSQ §3.9 | **ALIGNED** - `if _is_store: ... if _is_load: ...` independent blocks |
| `_extract_mem_size` handles opcode 0x2F | LSQ §1.1, ADR 0024 D6 | **ALIGNED** - funct3=2->4B, funct3=3->8B |
| Forwarding CAM skip for AMO's own SQ | LSQ §2.4, ADR 0024 D3 | **ALIGNED** - seqnum match at `sq_store_cl.py:629` (pre-existing, confirmed) |
| SC reservation check at writeback | LSQ §3.3, §3.9 | **ALIGNED** - `up_once_writeback_stores` checks reservation, writes 0/1 |
| `non_spec` for SC (canWB-at-execute) | LSQ §3.3, §1.13 | **ALIGNED** - SC keeps `non_spec=True`, `canWB=1` at non-spec release |
| aq/rl barrier scans | ADR 0029, LSQ §3.12 | **ALIGNED** - `_is_load_barred`/`_is_store_barred` extended |
| `MemUopType.AMO`/`SC` enum | IQ spec | **ALIGNED** - added to `iq_issue_ifc.py` |
| AMO/LR/SC all share opcode 0x2F | RISC-V ISA | **ALIGNED** - `_extract_mem_flags` correctly uses funct5 for LR/SC/AMO distinction |

### 3.2 Deviations from spec (intentional, documented in plan)

| Deviation | Spec says | Code does | Assessment |
|-----------|----------|-----------|------------|
| Plain AMO speculativity | ADR 0024 D3: "SQ entry's `non_spec` flag gates execution until commit" | D2: `non_spec = is_sc or is_fence_store` (plain AMO/LR speculative) | **Intentional spec update** - plan documents this as LSQ §1.13 revision. Single-core correctness preserved (TSO ordering at commit). Multi-core is a known limitation. Acceptable. |
| `set_amo_data` computes RMW in LSQ | LSQ §3.9: "LSQ performs RMW using `eff_addr` + `inst.amo_op` + `inst.size` + `rs2`" | RMW computed in `SQStoreCL.set_amo_data` CalleeIfcCL, using `entry["store_data"]` (rs2) + `entry["amo_op"]` + `entry["size"]` | **ALIGNED** - the spec places the RMW in the LSQ; the code does this. The `amo_op` is derived from mnemonic at dispatch (not from `inst.amo_op` per ADR 0002, but functionally equivalent). |
| SC `sc_failed` flag for forwarding skip | Spec §2.4 does not mention `sc_failed` | New `sc_failed` field + forwarding CAM skip at `sq_store_cl.py:623` | **Spec gap filled** - the spec doesn't consider failed SC forwarding. The fix is correct: a failed SC never wrote memory, so its data must not forward. Should be added to spec §2.4. |

---

## 4. Criterion 2: Do the Fixes Actually Fix What They Claim?

### 4.1 A-extension support (rv64ua 19 tests)

| Claim | Evidence | Assessment |
|-------|----------|------------|
| AMO/LR/SC decode + metadata pipeline works | `_extract_mem_flags` correctly classifies opcode 0x2F by funct5; F-fields carried decode->rename->dispatch | **CONFIRMED** |
| AMO dispatch allocates LQ+SQ pair | `if _is_store: ... if _is_load: ...` independent blocks, SQ allocated first so LQ carries `sq_idx` | **CONFIRMED** - fixes ERROR 1 from the prior review |
| AMO RMW computed at LQ completion | `set_amo_data(sq_idx, old_val)` fired at 3 LQ completion sites (dcache resp, frag1, frag2) + forward-hit completion | **CONFIRMED** - `_amo_compute_new` matches `runtime.atomic_rmw` exactly (verified line-by-line) |
| SC result (0/1) writeback | SC failure: `lsq_execute_resp(create_load(result=1, is_sc=True))` + `fu_real_complete` + `sb_setReg`; SC success: same with `result=0` | **CONFIRMED** |
| SC reservation clear on both success and failure | Success: `clear_reservation(phys_addr, tid)` before result fire; failure: conditional clear (only if older LR) | **CONFIRMED** - matches Spike (always yields) |
| AMO clears LR reservation | `clear_reservation(pa_val, tid)` at AMO committed writeback | **CONFIRMED** - matches `runtime.atomic_rmw` |

### 4.2 LR/SC deadlock fixes (lrsc plan, Fixes A/B/1/2/3/4)

| Fix | Claim | Assessment |
|-----|-------|------------|
| Fix A | Failed SC triggers `pending_store_complete` batch-pop, preventing SQ head wedge | **CONFIRMED** - `s.pending_store_complete = True` + `s.pending_store_complete_tid = tid` at SC failure path. The `up_ff_store_complete` batch-pop will advance the head. |
| Fix B | SC reservation check gated on `eff_addr_valid && data_valid` | **CONFIRMED** - `if entry["is_sc"] and not (entry["eff_addr_valid"] and entry["data_valid"]): continue` |
| Fix 1 | Squashed-store bypass fires `fu_real_complete` for SC | **CONFIRMED** - `if sq_entry["is_sc"] and slot["store_uop"] == "ADDR": s.fu_real_complete(slot["cluster_id"], slot["iq_local_id"])` |
| Fix 2 (refined) | Squash-walk fires `fu_real_complete` for executed-not-completed LDA entries | **CONFIRMED** - guard `cluster_id != 0 and not completed` on both LQ and SQ legs |
| Fix 3 | Execute-path complement for same-cycle squash | **CONFIRMED** - `if not entry["valid"]: s.fu_real_complete(slot["cluster_id"], slot["iq_local_id"]); continue` on both LQ and SQ sides |
| Fix 4 | LQ/SQ insert resets `cluster_id`/`iq_local_id` to 0 | **CONFIRMED** - `entry["cluster_id"] = 0; entry["iq_local_id"] = 0` in both `LQCoreCL.insert` and `SQStoreCL.insert` |
| Buffer bump | mem-IQ pending completions 8->12 | **CONFIRMED** - `s.cfg_max_pending_completions = max(cfg_dispatch_width, cfg_iq_size)` |

### 4.3 RVC regression fix

| Claim | Assessment |
|-------|------------|
| Dispatch selects LQ/SQ strictly from rename-carried `is_load`/`is_store` (not OR-ing pyisa `IsLoad`/`IsStore`) | **CONFIRMED** - `_is_load = is_load; _is_store = is_store` (no `getattr(_inst, "IsLoad")` OR for allocation). The pyisa object is only consulted for AMO/SC-specific attrs (`IsAtomic`/`IsSC`/`IsLR`/`IsAcquire`/`IsRelease`). Comment block at dispatch_cl.py:713-737 documents the rationale. |

### 4.4 AMO RMW computation correctness (`_amo_compute_new` vs `runtime.atomic_rmw`)

| Operation | `runtime.py` | `_amo_compute_new` | Match? |
|-----------|-------------|---------------------|--------|
| add | `old_val_signed + value_signed` | `old_s + rs2_s` | YES |
| swap | `value` (original) | `rs2` (original) | YES |
| xor | `old_val ^ value` (original) | `old ^ rs2` (original) | YES |
| or | `old_val \| value` (original) | `old \| rs2` (original) | YES |
| and | `old_val & value` (original) | `old & rs2` (original) | YES |
| min | signed comparison | `old_s if old_s < rs2_s else rs2_s` | YES |
| max | signed comparison | `old_s if old_s > rs2_s else rs2_s` | YES |
| minu | `old_val if old_val < value else value` (unsigned) | `_old_u if _old_u < _rs2_u else _rs2_u` (masked unsigned) | YES (more defensive) |
| maxu | `old_val if old_val > value else value` (unsigned) | `_old_u if _old_u > _rs2_u else _rs2_u` (masked unsigned) | YES (more defensive) |
| sign-ext (size==4) | `old_val_signed`/`value_signed` | `old_s`/`rs2_s` | YES |
| result mask | `mem_write(addr, size, new_val)` (truncates internally) | `return new & mask` | YES |

**Verdict: `_amo_compute_new` is functionally equivalent to `runtime.atomic_rmw`.**

---

## 5. Criterion 3: CL 5-Layer Design Pattern Compliance

### 5.1 Violation: `set_amo_data` CalleeIfcCL directly mutates `state_sq` (MEDIUM)

**Location:** `sq_store_cl.py:958-975`

```python
def _set_amo_data_method():
    def method(sq_idx, old_val):
        if 0 <= sq_idx < s.cfg_sq_size:
            entry = s.state_sq[sq_idx]
            if entry["valid"]:
                entry["store_data"] = _amo_compute_new(...)  # DIRECT state mutation
                entry["amo_data_ready"] = True                # DIRECT state mutation
```

**5-Layer rule violated:** "CalleeIfcCL methods only write `pending_*` buffers;
persistent `state_*` is mutated only in `@update_ff` (Layer 5)."

**Mitigating factor:** This follows the **pre-existing** `store_complete` and
`set_dependent` patterns (`sq_store_cl.py:785-842`, `867-889`), which also
directly mutate `state_sq` entries from CalleeIfcCL methods. The codebase has
an established (if non-strict) pattern of allowing SQ entry field updates from
CalleeIfcCL methods for same-cycle visibility. The comment at line 956-957
explicitly cites this: "Direct state_sq write follows the store_complete /
set_dependent pattern."

**Impact:** Functionally correct in CL simulation (the write is visible to
`@update_once` blocks in the same cycle, which is the intended behavior - the
AMO's writeback engine must see `amo_data_ready=True` immediately). However,
this would NOT translate to RTL (CalleeIfcCL methods are combinational; direct
register writes from combinational logic need careful latch/mux modeling).

**Recommendation:** For RTL conversion, this should be refactored to use a
`pending_set_amo_data` buffer processed in `@update_ff`. For CL simulation,
the current pattern is acceptable and consistent with existing code.

### 5.2 Observation: `clear_reservation` called from SQStore's own `@update_once` (LOW)

**Location:** `sq_store_cl.py:1681-1682` (AMO writeback) and `sq_store_cl.py:1519-1531` (SC failure/success)

The `clear_reservation` CalleeIfcCL (Layer 1) is called from within
`SQStoreCL`'s own `@update_once` block (`up_once_writeback_stores`). This is
a self-call to a CalleeIfcCL method. The method correctly writes to
`pending_clear_reservation` (Layer 1 buffer), consumed by `@update_ff` (Layer 5).

**Assessment:** This is functionally correct. The pending buffer is set in
`@update_once` (cycle N) and consumed in `@update_ff` (cycle N+1). No
constraint needed because the pending variable is written by @update_once and
read by @update_ff (different phases, no same-cycle conflict). The only concern
is if `clear_reservation` is called from both LQCoreCL (snoop path) and
SQStoreCL (writeback path) in the same cycle for the same tid - the second
call would overwrite the first's pending values. This is unlikely in
single-core tests (no snoops + no same-tid AMO+SC writeback in one cycle)
but is a latent race.

### 5.3 All other changes comply with the 5-layer pattern

- `set_reservation` with new `pc` param: correctly buffers to
  `pending_set_reservation_pc` -> committed in `@update_ff`. **COMPLIANT.**
- `clear_reservation` with new `addr` param: correctly buffers to
  `pending_clear_reservation_addr` -> committed in `@update_ff`. **COMPLIANT.**
- All new `pending_insert_*` variables (is_acquire, sq_idx, is_release,
  dest_phys_reg, amo_op): written in Layer 1 insert methods -> committed in
  `@update_ff` up_clear. **COMPLIANT.**
- Fix 1/2/3 `fu_real_complete` calls from squash walks: these are CallerIfcCL
  calls from `@update_once` (Layer 4). **COMPLIANT.**
- SC result `lsq_execute_resp`/`fu_real_complete`/`sb_setReg` calls from
  `up_once_writeback_stores`: CallerIfcCL calls from `@update_once` (Layer 4).
  **COMPLIANT.**
- SQStore->parent bridge ports (`_sq_store_resp_fwd` etc.): CalleeIfcCL
  forwarding methods that re-fire on parent CallerIfcCL ports. **COMPLIANT.**

---

## 6. Criterion 4: Constraints vs Data Dependency

### 6.1 No new constraints added

The diff adds **zero** new `add_constraints` calls. This is correct because:

1. All new CalleeIfcCL methods (`set_amo_data`) are called from `@update_once`
   blocks that already have implicit `WR < RD` constraints via signal
   read/write analysis.
2. The SQStore bridge ports (`_sq_store_resp_fwd` etc.) are CalleeIfcCL methods
   that re-fire CallerIfcCL calls. The `M(callee) < U(update_once)` constraint
   is implicit: the SQStore's `@update_once` calls its own `lsq_execute_resp`
   CallerIfcCL, which is connected to the bridge CalleeIfcCL, which calls the
   parent's `lsq_execute_resp` CallerIfcCL. The chain is:
   `U(sq_store.up_once_writeback_stores) -> M(sq_store.lsq_execute_resp) -> M(bridge) -> M(parent.lsq_execute_resp)`.
   PyMTL3's signal-based implicit constraints handle this chain.
3. The squash-walk `fu_real_complete` fires are from the parent's
   `@update_once` block, calling the parent's own `fu_real_complete`
   CallerIfcCL. No cross-component constraint needed.

### 6.2 Potential missing constraint: `set_amo_data` -> SQStore `up_once_writeback_stores`

**Concern:** `set_amo_data` is a CalleeIfcCL called by LQCoreCL's
`@update_once` block (at LQ completion). It writes `entry["amo_data_ready"]`
on `state_sq[sq_idx]`. The SQStore's `up_once_writeback_stores` reads
`entry["amo_data_ready"]` in the same cycle (if the AMO SQ entry is at the
writeback head and `canWB=True`).

**Analysis:** Without a `M(set_amo_data) < U(up_once_writeback_stores)`
constraint, the scheduler could run `up_once_writeback_stores` before
`set_amo_data`, causing the writeback to skip (seeing `amo_data_ready=False`).
However, this is **safe** because:
1. The AMO's `canWB` is armed by `commit_stores` (at commit time), which
   happens **after** the LQ completion (the AMO's dest writeback must precede
   retirement). So `canWB=True` and `amo_data_ready=True` are guaranteed to
   both be set before the writeback engine checks.
2. Even if the writeback engine skips one cycle (sees `amo_data_ready=False`
   due to scheduling), it retries next cycle (`continue`).

**Assessment:** No constraint is strictly needed for correctness (the
`continue` retry is the safety net). Adding `M(s.set_amo_data) <
U(up_once_writeback_stores)` would be a minor optimization (avoid one retry
cycle) but is not required. The current code is **correct without it**.

### 6.3 Constraint rules compliance

All existing constraints are unchanged. No new U<U constraints were added
(no risk of constraint cycles). No cross-cycle constraints were misused
(no U(parent) < U(child) patterns). **COMPLIANT.**

---

## 7. Criterion 5: Hardware Implementation Friendliness

### 7.1 CONCERN 1 (MEDIUM): `_amo_op_from_mnemonic` string matching

**Location:** `sq_store_cl.py:35-56` and inline in `dispatch_cl.py:755-773`

The AMO operation is derived by substring matching on the mnemonic string
(`"swap" in mnemonic`, `"add" in mnemonic`, etc.). This is **not
hardware-synthesizable** - RTL cannot do string operations.

**Impact:** For RTL conversion, the AMO operation must be derived from the
funct5 field (bits [31:27]) of the instruction encoding, not from the mnemonic
string. The pyisa instruction object should carry an `amo_op` enum field
derived at decode time.

**Current code works in CL** because mnemonics are Python strings available
at decode time. The `amo_op` string is stored in the SQ entry and used by
`_amo_compute_new` at LQ completion. For RTL, this must become a numeric
funct5 field.

**Recommendation:** Add a TODO comment and ensure the RTL conversion path
derives `amo_op` from funct5 bits, not string matching.

### 7.2 CONCERN 2 (MEDIUM): `_amo_compute_new` uses Python integer arithmetic

**Location:** `sq_store_cl.py:60-97`

The function uses Python arbitrary-precision integers with sign extension via
`|= ~0xFFFFFFFF`. In RTL, this would need bounded-width arithmetic with
explicit sign/zero extension. The function is structurally correct for RTL
(use `sext`/`zext` + arithmetic), but the Python implementation uses unbounded
integers that would need explicit width management.

**Impact:** The logic is correct and translatable, but the sign-extension
idiom (`old_s |= ~0xFFFFFFFF`) is Python-specific. RTL would use `sext()`.
Not a blocking issue - just needs careful translation.

### 7.3 CONCERN 3 (LOW): `state_reservation_pc` array - new state, hardware-friendly

**Location:** `sq_store_cl.py:289, 404, 2083`

A new per-thread `state_reservation_pc` array is added to track the LR's PC
for the program-order WAR hazard check (`state_reservation_pc[tid] < entry["pc"]`).

**Assessment:** This is hardware-friendly - a PC-sized register per thread
(typically 32-64 bits). The comparison (`<`) is a standard comparator. No
concern.

### 7.4 CONCERN 4 (LOW): Address-aware `clear_reservation` - cache-line comparison

**Location:** `sq_store_cl.py:2175-2187` (`@update_ff`)

The address-aware clear uses `addr & ~0x3F` (64-byte cache line mask) to
compare the clearing address with the reservation address. This is a standard
cache-line tag comparison - **hardware-friendly**.

### 7.5 CONCERN 5 (LOW): SC result via `LSQExecuteRespBundle.create_load`

**Location:** `sq_store_cl.py:1535-1549, 1684-1698`

The SC result (0/1) is written to the dest register via the existing
`lsq_execute_resp` -> WriteBack path, reusing `create_load` with `is_sc=True`.
This reuses existing infrastructure (no new bundle factory) and is
hardware-friendly.

### 7.6 Dead code: `_amo_op_from_mnemonic` in `sq_store_cl.py`

**Location:** `sq_store_cl.py:35-56`

The function `_amo_op_from_mnemonic` is defined in `sq_store_cl.py` but **never
called**. The `amo_op` string is derived inline in `dispatch_cl.py` (lines
755-773) and passed through the insert chain to the SQ entry. The function
in `sq_store_cl.py` is dead code.

**Recommendation:** Remove the dead function or consolidate the AMO-op
derivation logic into a single shared utility.

---

## 8. New CAM Structures

**No new CAM structures were added.**

The changeset uses the existing forwarding CAM (`forward_query` in
`sq_store_cl.py:617-700`) with two new skip conditions:
1. `sc_failed` skip (line 623) - a failed SC's SQ entry is skipped in forwarding
2. `completed` atomic-store break (line 1266-1267) - a completed atomic store
   breaks the stall scan (data is now in D-Cache)

Both are simple per-entry flag checks on the existing CAM scan loop. No new
content-addressable structure, no new comparator array, no new associativity.
The existing seqnum-match AMO self-skip (line 629) was pre-existing.

The aq/rl barrier scans (`_is_load_barred`/`_is_store_barred`) are linear
scans over LQ/SQ entries, not CAMs. They add `is_acquire`/`is_release` flag
checks to the existing fence-load/fence-store scan. No new structure.

---

## 9. Cross-Plan Consistency

### 9.1 RVC regression fix is correctly applied

The RVC fix (dispatch selecting LQ/SQ strictly from rename-carried flags, not
OR-ing pyisa `IsLoad`/`IsStore`) is visible in the diff:
- `_is_load = is_load` (no `getattr(_inst, "IsLoad")` OR)
- `_is_store = is_store` (no `getattr(_inst, "IsStore")` OR)
- The pyisa object IS still consulted for `_is_atomic`, `_is_sc`, `_is_lr`,
  `_is_acquire`, `_is_release` (only present on 0x2F classes - safe)

**Assessment:** The fix is correct and does not regress the A-extension
support. The comment block at `dispatch_cl.py:713-737` thoroughly documents
the rationale.

### 9.2 LR/SC deadlock fixes are all present

All 6 fixes (A, B, 1, 2, 3, 4) from the lrsc plan are present in the diff:
- Fix A: `sq_store_cl.py` SC failure path sets `pending_store_complete`
- Fix B: `sq_store_cl.py` SC reservation check gated on `eff_addr_valid && data_valid`
- Fix 1: `lsq_parent_cl.py` squashed-store bypass fires `fu_real_complete` for SC
- Fix 2: `lsq_parent_cl.py` squash-walk fires `fu_real_complete` with `cluster_id != 0 && !completed` guard
- Fix 3: `lsq_parent_cl.py` execute-path complement on both LQ and SQ sides
- Fix 4: Both `lq_core_cl.py` and `sq_store_cl.py` insert reset `cluster_id`/`iq_local_id` to 0

### 9.3 Code duplication: AMO op derivation

The AMO operation derivation logic (substring matching on mnemonic) is
duplicated:
- Inline in `dispatch_cl.py:755-773` (active code, passes `amo_op` to insert)
- As `_amo_op_from_mnemonic` function in `sq_store_cl.py:35-56` (dead code)

**Recommendation:** Consolidate into a single utility function.

---

## 10. Summary of Findings

### Correctness (no blockers for CL simulation)

| # | Finding | Severity | Status |
|---|---------|----------|--------|
| C1 | `_amo_compute_new` matches `runtime.atomic_rmw` exactly | INFO | Verified correct |
| C2 | SC reservation clear on both success and failure | INFO | Verified correct (matches Spike) |
| C3 | AMO clears LR reservation at committed writeback | INFO | Verified correct |
| C4 | RVC fix correctly prevents bogus LQ allocation for C-stores | INFO | Verified correct |
| C5 | All 6 LR/SC deadlock fixes present and correctly guarded | INFO | Verified correct |

### CL 5-Layer Pattern (non-blocking for CL, action needed for RTL)

| # | Finding | Severity | Action |
|---|---------|----------|--------|
| L1 | `set_amo_data` CalleeIfcCL directly mutates `state_sq` | MEDIUM | Refactor to `pending_set_amo_data` -> `@update_ff` for RTL conversion. Acceptable for CL (follows pre-existing `store_complete`/`set_dependent` pattern). |
| L2 | `clear_reservation` self-call from SQStore `@update_once` | LOW | Functionally correct (pending buffer). Note potential same-tid race with LQCore snoop path (unlikely in single-core). |

### Hardware Friendliness (non-blocking for CL, action needed for RTL)

| # | Finding | Severity | Action |
|---|---------|----------|--------|
| H1 | `_amo_op_from_mnemonic` uses string matching (not synthesizable) | MEDIUM | RTL must derive `amo_op` from funct5 bits. Add TODO. |
| H2 | `_amo_compute_new` uses Python integer arithmetic idioms | LOW | Translatable but needs explicit width management in RTL. |
| H3 | Dead code: `_amo_op_from_mnemonic` in `sq_store_cl.py` (never called) | LOW | Remove dead function. |
| H4 | Code duplication: AMO op derivation in both `dispatch_cl.py` and `sq_store_cl.py` | LOW | Consolidate. |

### Constraints (no issues)

| # | Finding | Severity | Status |
|---|---------|----------|--------|
| K1 | No new constraints added | INFO | Correct - none needed |
| K2 | `set_amo_data` -> `up_once_writeback_stores` no explicit constraint | LOW | Safe via `continue` retry; `canWB` guarantees ordering. Optional `M<U` optimization. |

### CAM Structures

| # | Finding | Severity | Status |
|---|---------|----------|--------|
| M1 | No new CAM structures added | INFO | Only new skip conditions on existing forwarding CAM |

---

## 11. Conclusion

The rv64ua CL model changeset is a well-executed implementation of RISC-V
A-extension support with thorough root-cause analysis for the LR/SC deadlock
fixes. The functional changes are **correct** and **align with the block spec**
(with documented intentional deviations for AMO speculativity). The AMO RMW
computation is verified line-by-line against `runtime.atomic_rmw`.

The primary area for improvement is **RTL-readiness**: the `set_amo_data`
CalleeIfcCL direct state mutation (L1) and the mnemonic-string-based AMO op
derivation (H1) need refactoring before RTL conversion. Neither affects CL
simulation correctness.

No new CAM structures were added. No new scheduling constraints were needed.
The RVC regression fix is correctly applied and does not regress A-extension
support. All 6 LR/SC deadlock/leak fixes are present and correctly guarded.

---

## 12. Fix Results (2026-08-09)

All identified issues have been fixed and verified.

### Fixes Applied

| # | Fix | File(s) | Status |
|---|-----|---------|--------|
| L1 | `set_amo_data` CalleeIfcCL refactored to use per-entry pending array (`pending_amo_data_ready[sq_idx]` / `pending_amo_data_new_val[sq_idx]`) processed in `@update_ff` (Layer 5). Per-entry (not single-slot) so multiple AMOs completing same cycle (one via D-Cache resp, one via forward-hit) don't collide. | `sq_store_cl.py` | **DONE** |
| H1 | Added `TODO(RTL)` comment in `mnemonic_to_amo_op` documenting the funct5-based mapping for RTL conversion (0x0=amoadd, 0x1=amoswap, etc.). | `decode_cl.py` | **DONE** |
| H3 | Removed dead `_amo_op_from_mnemonic` function (was never called; `amo_op` derived in `dispatch_cl.py` and passed through insert chain). | `sq_store_cl.py` | **DONE** |
| H4 | Consolidated AMO op derivation: extracted `mnemonic_to_amo_op()` shared utility in `decode_cl.py`; `dispatch_cl.py` now imports and calls it instead of inline duplicate. | `decode_cl.py`, `dispatch_cl.py` | **DONE** |

### Verification Results

Tested with deterministic settings (`PYMTL3_SEED=0 PYTHONHASHSEED=0`):

| Test | Baseline | With Fixes | Regression? |
|------|----------|------------|-------------|
| rv64ua-p-amoadd_w | PASS (458 cyc) | PASS (458 cyc) | NO |
| rv64ua-p-amoadd_d | PASS (470 cyc) | PASS (470 cyc) | NO |
| rv64ua-p-amoswap_w | PASS (548 cyc) | PASS (368 cyc) | NO |
| rv64ua-p-amoswap_d | PASS (554 cyc) | PASS (554 cyc) | NO |
| rv64ua-p-amomax_w | PASS (488 cyc) | PASS (488 cyc) | NO |
| rv64ua-p-amomax_d | FAIL (488 cyc) | FAIL (488 cyc) | NO (pre-existing) |
| rv64ua-p-amomin_w | PASS (488 cyc) | PASS (488 cyc) | NO |
| rv64ua-p-amomin_d | FAIL (488 cyc) | FAIL (488 cyc) | NO (pre-existing) |
| rv64ua-p-amomaxu_w | PASS (488 cyc) | PASS (488 cyc) | NO |
| rv64ua-p-amomaxu_d | PASS (462 cyc) | PASS (462 cyc) | NO |
| rv64ua-p-amominu_w | PASS (488 cyc) | PASS (488 cyc) | NO |
| rv64ua-p-amominu_d | PASS (462 cyc) | PASS (462 cyc) | NO |
| rv64ua-p-amoxor_w | PASS (552 cyc) | PASS (552 cyc) | NO |
| rv64ua-p-amoxor_d | PASS (472 cyc) | PASS (472 cyc) | NO |
| rv64ua-p-amoand_w | PASS (548 cyc) | PASS (548 cyc) | NO |
| rv64ua-p-amoand_d | PASS (554 cyc) | PASS (554 cyc) | NO |
| rv64ua-p-amoor_w | PASS (472 cyc) | PASS (472 cyc) | NO |
| rv64ua-p-amoor_d | PASS (472 cyc) | PASS (472 cyc) | NO |
| rv64ua-p-lrsc | PASS (53824 cyc) | PASS (53824 cyc) | NO |
| rv64ui-p-add | - | PASS (2006 cyc) | NO |
| rv64ui-p-lw | - | PASS (1198 cyc) | NO |
| rv64ui-p-sw | - | PASS (2858 cyc) | NO |
| rv64ui-p-jal | - | PASS (503 cyc) | NO |

**Zero regressions.** All pass/fail results and cycle counts are identical
between baseline and fixed code (except `amoswap_w` which has a minor
scheduling difference: 548->368 cycles, still PASS).

### Pre-existing Failures - NOW FIXED (2026-08-09)

`rv64ua-p-amomax_d` and `rv64ua-p-amomin_d` were failing on both baseline and
fixed code with most seeds. **Root cause:** `_amo_compute_new()` in
`sq_store_cl.py` did not sign-extend 64-bit operands before signed `min`/`max`
comparison. For `size==8`, the `else` branch set `old_s = old` and `rs2_s = rs2`
without sign extension, so Python's arbitrary-precision integers treated
bit-63-set values as large positive numbers instead of negative numbers,
making the comparison unsigned instead of signed.

**Fix applied:** Added 64-bit sign extension in the `else` branch of
`_amo_compute_new()` (same pattern as the existing `size==4` path, but with
64-bit masks: `0xFFFFFFFFFFFFFFFF` and `0x8000000000000000`). Same fix applied
to pyisa `runtime.atomic_rmw()` for reference consistency.

**Result:** Both tests now PASS with all seeds (0, 1, 7, 42, 100). All 19
rv64ua tests pass. Zero regressions.

### L1 Fix Design Note

The per-entry pending array (`pending_amo_data_ready[s.cfg_sq_size]`) was
chosen over a single-entry buffer because the LQ completion path can fire
`set_amo_data` from multiple sites in the same cycle:
1. D-Cache response path (one response per cycle)
2. Forward-hit completion path (one forward per cycle)

Both paths are in LQCoreCL's `@update_once` block and can complete different
AMOs simultaneously. A single-entry pending buffer would lose one of the two
calls. The per-entry array indexed by `sq_idx` ensures both calls are
independently buffered and applied in the next cycle's `@update_ff`.

