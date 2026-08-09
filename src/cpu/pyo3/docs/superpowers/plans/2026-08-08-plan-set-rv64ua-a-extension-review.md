# Review Report — rv64ua / A-extension Plan-set

Date: 2026-08-08
Reviewer: CodeArts Agent (GLM-5.2)
Plan reviewed: `2026-08-08-plan-set-rv64ua-a-extension.md`
Skills used: `pymtl3-modeling`, `pyo3-debug`

## 1. Executive Summary

The plan correctly identifies the root cause of all 19 `rv64ua-p-*` test
failures and proposes a coherent end-to-end mechanism spanning pyisa → decode
→ rename → dispatch → mem-IQ → FUPool → LSQ → WriteBack. The 5-layer failure
chain is **fully validated** against the actual code with file:line evidence.
The design decisions D1-D6 are largely sound and consistent with the existing
spec/ADR set (ADR 0024 D3, ADR 0029, ADR 0030).

However, the review uncovered **4 correctness errors** in the work breakdown
that would cause the implementation to fail or produce wrong results, and
**3 missing correctness requirements** that the plan does not mention. There
are also **2 hardware optimization opportunities** worth considering.

**Verdict:** The plan is a solid foundation but **must be revised** before
Phase-2 implementation. The errors are concentrated in L2 (dispatch `elif`
structure) and L4 (reservation clearing, forwarding CAM skip). With the fixes
below applied, the mechanism should produce functionally correct results for
the 19 target tests.

---

## 2. Root Cause Validation (Phase-1)

All 5 layers of the failure chain are **CONFIRMED** with code evidence:

| Layer | Claim | Status | Evidence |
|-------|-------|--------|----------|
| 1 | AMO/LR/SC decode with `opClass="IntAluOp"`, only `IsInteger=True`; aq/rl bits ignored | CONFIRMED | `isa_header.py:16419-17391` — all 22 AMO/LR/SC classes have `opClass="IntAluOp"`, `IsInteger=True`, no `IsLoad`/`IsStore`/`IsAtomic`/`IsSC`/`IsLR`. `AQ`/`RL` bit extractors exist at `bitfields.isa:97-98` but are never referenced in AMO class bodies. |
| 2 | `_convert_to_decode_rename` never carries load/store/atomic flags; rename derives `is_load`/`is_store` from opClass ∈ {MemReadOp,MemWriteOp} | CONFIRMED | `decode_cl.py:1018-1048` — 22 fields copied, no `dr_inst_is_load/is_store/is_atomic`. `rename_cl.py:121-122` (`_MEM_READ_OPS={10,12}`, `_MEM_WRITE_OPS={11,13}`), `rename_cl.py:744-746` (derivation), `rename_cl.py:1591-1593` (LQ/SQ check). `IntAluOp`=1, not in either set. |
| 3 | `if is_load / elif is_store` → AMO gets no LQ, no SQ; `_extract_mem_size` returns 0 for opcode 0x2f | CONFIRMED | `dispatch_cl.py:818-847` — `if is_load: ... elif is_store: ...`. `decode_cl.py:247-277` — handles 0x03/0x23/0x07/0x27, falls through to `return 0` for 0x2f. |
| 4 | `opClass="IntAluOp"` → INT cluster; `_build_operands` raises on `LSU_ATOMIC` | CONFIRMED | `params.py:361-364` (IntAluOp → Cluster_Int). `fu_pool_cl.py:988-991` — `raise ValueError(f"Unhandled category in _build_operands: {category}")`. No `LSU_ATOMIC`/`LSU_LR_SC` handler in lines 789-986. |
| 5 | `atomic_rmw`/`_mem_access_atomic` unreferenced in `o3/`; no SC dest-result path; `is_release` not forwarded by parent; no aq/rl ordering | CONFIRMED | Grep for `atomic_rmw\|_mem_access_atomic` in `o3/` returns no method calls. `lsq_parent_cl.py:686-697` — `insert_store` has no `is_release` arg. `sq_store_cl.py:1343-1352` — SC failure path sets `completed=True` but fires no `lsq_execute_resp` (no dest result writeback). No `is_acquire` anywhere in `o3/`. |

**Spike gold reference verified** (in `src/cpu/pyo3/riscv-isa-sim/`):
- `MMU::amo` = probe → load → store(f(lhs)) → return old.
- LR = load with `.lr=true` → sets `load_reservation_address`.
- SC = reservation match → store → **always** `yield_load_reservation()` → `WRITE_RD(!have_reservation)`.
- aq/rl are decode-only in Spike (suffix array in `disasm.cc`).
- **All 38 rv64ua dump files confirmed to use NO aq/rl variants** (no `_aq`/`_rl`/`_aqrl` suffixes).

**Reference RMW semantics** (`runtime.py:1258-1324`): operation table
add/swap/xor/or/and/min/max/minu/maxu with W-variant sign-extension for signed
ops (add/min/max). **AMO clears the LR reservation on the cache line**
(`runtime.py:1318-1322`). SC returns True/False and clears reservation on
success (`runtime.py:1249-1253`); per Spike, SC **always** clears the
reservation (even on failure).

---

## 3. Correctness Errors in the Work Breakdown

### ERROR 1 (CRITICAL) — Dispatch `elif` prevents LQ+SQ pair allocation

**Plan claim (L2):** "dispatch_cl.py:818-847: independent `is_load` and
`is_store` handling — both fire for AMO (LQ+SQ pair)."

**Actual code (`dispatch_cl.py:818-847`):**
```python
if is_load:
    lq_idx = s.lsq_insert_load(...)
    iq_req.lq_idx = lq_idx
elif is_store:          # <-- elif, NOT independent if
    sq_idx = s.lsq_insert_store(...)
    iq_req.sq_idx = sq_idx
```

**Impact:** If AMO has both `is_load=True` and `is_store=True` (per D6), only
the `is_load` branch fires. No SQ is allocated. This directly contradicts
ADR 0024 D3 (AMO as LQ+SQ pair) and breaks the entire mechanism.

**Fix:** Change `elif is_store` to `if is_store` (independent), OR add a
dedicated `if is_atomic:` branch that calls both `lsq_insert_load` and
`lsq_insert_store`. The dedicated branch is cleaner and avoids double-counting
on instructions that are genuinely both load and store for other reasons.

### ERROR 2 (CRITICAL) — LR/SC opcode encoding wrong

**Plan claim (L2):** "`_extract_mem_size` (247-277): add opcode 0x2f (AMO:
funct3 2→4B, 3→8B) and verify LR/SC opcodes (0x0f/0x1f → 4/8B)."

**Actual encoding** (from `riscv-tests/env/encoding.h`):
- `MATCH_AMOADD_W = 0x202f` (opcode 0x2f, funct3=2)
- `MATCH_LR_W = 0x1000202f` (opcode 0x2f, funct5=0x2, funct3=2)
- `MATCH_SC_W = 0x1800202f` (opcode 0x2f, funct5=0x3, funct3=2)

**All AMO/LR/SC share opcode 0x2f**, distinguished by funct5 (LR=0x2, SC=0x3,
AMO=0x0/0x4/0x8/0xC/0x10/0x14/0x18/0x1C) and funct3 (2=W/4B, 3=D/8B). There
are no opcodes 0x0f or 0x1f for LR/SC.

**Impact:** The plan's `_extract_mem_size` extension for "LR/SC opcodes
0x0f/0x1f" would never match. LR/SC would still return size 0.

**Fix:** `_extract_mem_size` should handle opcode 0x2f uniformly: funct3=2 →
4 bytes, funct3=3 → 8 bytes, for ALL of AMO/LR/SC. No separate opcode handling
needed.

### ERROR 3 (MEDIUM) — `is_release` SQ field already exists

**Plan claim (L4):** "Entries: LQ `is_acquire`; SQ `is_release` +
`dest_phys_reg` + `amo_data_ready` (sq_store_cl.py:85-108)."

**Actual code (`sq_store_cl.py:89`):** `"is_release": False,` already exists
in the SQ entry dict. The field is initialized but never set to True (because
the parent `insert_store` doesn't forward it), but the field itself is
present.

**Impact:** Low — the plan would just re-add an existing field. But it
indicates the plan didn't fully read the existing SQ entry structure, which
could mask other missed existing infrastructure.

**Fix:** Only `dest_phys_reg` and `amo_data_ready` need adding to the SQ
entry. `is_release` already exists. The real work is wiring the parent
`insert_store` to forward `is_release` (currently absent at
`lsq_parent_cl.py:686-697`).

### ERROR 4 (LOW) — aq/rl bit assignment incomplete in L1

**Plan claim (L1):** "`self.IsAcquire = bool(bits(self.machInst, 26, 26))`."

**Actual bitfields (`bitfields.isa:97-98`):** `AQ <26>`, `RL <25>` — two
distinct bits.

**Impact:** The L1 example only shows IsAcquire from bit 26. IsRelease from
bit 25 is mentioned in D6 ("bits 26/25") but not in the L1 work breakdown.

**Fix:** L1 should explicitly show both:
`self.IsAcquire = bool(bits(self.machInst, 26, 26))` and
`self.IsRelease = bool(bits(self.machInst, 25, 25))`.

---

## 4. Missing Correctness Requirements

### MISSING 1 (CRITICAL) — Forwarding CAM skip for AMO's own SQ entry

**Spec requirement (LSQ_Block_Spec.md:1039, ADR 0024 D3):**
"Forwarding CAM skip: the LQ entry's `is_atomic` flag is checked in the SQ
forwarding CAM (§2.4) to SKIP the AMO's own SQ entry — the LQ needs the OLD
value, not the new value written by the SQ."

**Actual code (`sq_store_cl.py:976-1035` `up_process_forward`):** The
forwarding CAM scans all valid SQ entries with `eff_addr_valid`. There is NO
`is_atomic` skip check.

**Plan coverage:** The plan does NOT mention this forwarding CAM skip
anywhere in L1-L5.

**Impact:** Without the skip, the AMO's own LQ could forward from its own SQ
entry (getting the new value instead of the old value). The plan's D4 (RMW at
LQ completion, then `set_amo_data`) makes this unlikely in practice (the LQ
completes before the SQ data is set), but the spec mandates an explicit skip
for robustness against scheduling reordering and for correctness if the
forwarding CAM runs after `set_amo_data`.

**Fix:** Add `if entry["is_atomic"]: continue` (or skip if the SQ entry's
seqnum matches the LQ's seqnum) in `up_process_forward` at
`sq_store_cl.py:1015-1016`.

### MISSING 2 (CRITICAL) — LR reservation clearing on AMO and SC

**RISC-V spec / Spike semantics:** AMO and SC must clear the LR reservation.
- `runtime.py:1318-1322`: `atomic_rmw` clears `lr_reservation` on the cache
  line after writing.
- `runtime.py:1249-1253`: `store_conditional` clears reservation on success.
- Spike `mmu.h:277-288`: SC **always** calls `yield_load_reservation()` —
  even on failure.

**Actual code:**
- `sq_store_cl.py:1343-1352` (SC failure): sets `completed=True` but does NOT
  call `clear_reservation`.
- SC success path: no explicit `clear_reservation` call found.
- AMO completion: no reservation clearing (AMO doesn't reach LSQ today).
- `clear_reservation` CalleeIfcCL exists (`sq_store_cl.py:808-819`) but is
  only wired to `ll_sc_clear_reservation` (snoop-hit path,
  `lsq_parent_cl.py:158`).

**Plan coverage:** The plan does NOT mention clearing the LR reservation on
AMO or SC. D4 (RMW at LQ completion) computes the new value and routes to SQ
but doesn't mention reservation clearing. The SC result path (D5) mentions
"clear reservation" on success but not on failure.

**Impact:** After an AMO or SC, a subsequent SC would see a stale reservation
and incorrectly succeed. The `rv64ua-p-lrsc` test may or may not catch this
depending on the sequence, but it is a correctness violation per the RISC-V
spec.

**Fix:**
- AMO LQ completion (D4): after computing `new = f(old, rs2, op, size)`, call
  `clear_reservation(tid)` (or `s.sq_store.clear_reservation(tid)` via the
  existing CallerIfcCL).
- SC failure path (`sq_store_cl.py:1343-1352`): add
  `s.clear_reservation(tid)` (internal call, since SQStore owns the
  reservation state).
- SC success path: clear reservation before/after the D-cache write.

### MISSING 3 (MEDIUM) — `MemUopType.AMO` enum value

**Actual code (`iq_issue_ifc.py:13-18`):**
```python
class MemUopType(Enum):
    STA = 1
    STD = 2
    LDA = 3
```

**Plan coverage:** L3 mentions "new `MemUopType.AMO`" in the work breakdown
text but it's not in the "Files touched" list, and the enum definition file
(`iq_issue_ifc.py`) is not listed.

**Impact:** Without the enum value, the 3-way split in `mem_iq_cl.py` can't
distinguish AMO from LDA/STA.

**Fix:** Add `AMO = 4` to `MemUopType` in `iq_issue_ifc.py`. Add
`iq_issue_ifc.py` to Files touched.

---

## 5. Hardware Optimization Opportunities

### OPT 1 (MEDIUM) — Conditional aq/rl barrier scans

**Current:** The plan extends `_is_load_barred`/`_is_store_barred`
(`lsq_parent_cl.py:901-927`) to scan for `is_acquire`/`is_release` entries.
These scans are O(LQ_size) and O(SQ_size) per younger load/store.

**Observation:** The rv64ua suite uses NO aq/rl variants (all 38 dump files
verified). Plain AMO has `is_acquire=False` and `is_release=False`. The
extended scan would add per-entry flag checks on every load/store barrier
query even when no aq/rl AMO exists in the pipeline.

**Optimization:** Add a global counter `state_acquire_count` /
`state_release_count` incremented when an `is_acquire`/`is_release` entry is
inserted and decremented when it completes. The barrier scan short-circuits
to `return False` if the count is 0. This avoids the O(N) scan when no
aq/rl entries exist (the common case for rv64ua).

**Trade-off:** 2 extra counters + increment/decrement logic vs. O(N) scan
saved on every load/store. Worth it if LQ/SQ are large (≥16) and aq/rl is
rare. Low complexity, medium benefit.

### OPT 2 (LOW) — Single combined `fu_complete_lsq_amo` call

**Current (D1):** FUPool fires BOTH `fu_complete_lsq_load(lq_idx, eff_addr,
tid, ...)` and `fu_complete_lsq_store(sq_idx, eff_addr, tid, ...)` for AMO.

**Observation:** Two separate CallerIfcCL calls from FUPool to LSQ per AMO.
Each call carries the same `eff_addr` and `tid`, differing only in the index
(`lq_idx` vs `sq_idx`).

**Optimization:** A single `fu_complete_lsq_amo(lq_idx, sq_idx, eff_addr,
tid, ...)` call that the LSQ splits internally into LQ and SQ completion.

**Trade-off:** Saves one CallerIfcCL call per AMO (minor wiring reduction)
but adds a new interface method. The current two-call approach reuses
existing infrastructure and is simpler to implement. **Not recommended for
this plan** — the reuse benefit outweighs the minor wiring cost. Mentioned
for completeness.

### OPT 3 (LOW) — RMW in FUPool vs LSQ

**Current (D4):** RMW computation (`new = f(old, rs2, op, size)`) happens at
LQ completion in the LSQ.

**Alternative:** Compute RMW in FUPool. But FUPool doesn't have the old
memory value at execute time (only `eff_addr`), so this is not feasible
without a D-cache access in FUPool, which violates the FUPool/LSQ separation.

**Assessment:** D4's placement (RMW at LQ completion) is correct. The ALU
operation in the LSQ is a minor architectural concern (LSQ doing ALU work),
but it's the only feasible placement given the data availability. No
optimization possible here.

---

## 6. Risks / Open Items Assessment

| # | Plan risk | Assessment |
|---|-----------|------------|
| 1 | SC result timing — `lsq_execute_resp(result)` fire point must precede SC retirement | **Valid concern.** The plan's D2/D5 (SC `non_spec=True` + `canWB=1` at execute) is the correct approach. The SC dest (0/1) is produced at writeback-issue, which precedes retirement. The alternative (reservation check at execute + canWB at commit) would deadlock if the SC is at ROB head waiting for canWB but canWB waits for commit. The plan's choice is correct. |
| 2 | `f()` semantics — exact `atomic_rmw` match | **Valid concern.** The LSQ RMW must replicate `runtime.py:1289-1316` exactly: sign-extension for W-variants (add/min/max), unsigned for minu/maxu, and the result must be masked to size before writing. The plan correctly flags this. Implementation must cross-check against `runtime.py:1258-1324`. |
| 3 | AMO uop lifecycle — `fu_real_complete` and `paired_idx` propagation | **Valid concern.** The AMO+STD pair must have correct `paired_idx` propagation (`mem_iq_cl.py:135-145`). The AMO entry (LDA lifecycle) fires `fu_real_complete` at LQ completion; the STD entry deallocates at issue. This needs careful implementation. |
| 4 | aq/rl on LR/SC — LR-aq = load-barrier only, SC-rl = store-barrier only | **Valid but irrelevant for rv64ua.** The 19 tests use no aq/rl variants. The extended barrier scans (D3) handle this correctly via entry flags, but this is untestable with the target suite. |
| 5 | D2-SC decision (grill) — SC keeps `non_spec` + `canWB`-at-execute vs alternative | **Resolved correctly.** The plan's choice (SC non_spec + canWB at execute) avoids the retire deadlock. The alternative (reservation check at execute + canWB at commit) drops SC non_spec but needs a `sc_reserved` latch and deviates from spec §3.3. The plan's default is correct. |

---

## 7. Spec/ADR Consistency

| Spec/ADR | Plan consistency |
|----------|------------------|
| LSQ §3.3 (Load Execute) | Consistent — AMO LQ uses normal load path. |
| LSQ §3.9 (SC and Atomic) | Consistent with D1-D6, BUT §3.9 line 1039 mandates forwarding CAM skip (MISSING 1) and the plan doesn't mention it. |
| LSQ §1.13 (non-spec handling) | Consistent — D2 drops `non_spec` for plain AMO/LR, keeps for SC. |
| LSQ §3.12 (FENCE Ordering) | Consistent — D3 extends the existing barrier scans. |
| ADR 0024 D3 (AMO as LQ+SQ pair) | Consistent with D1, BUT the dispatch `elif` (ERROR 1) would prevent the pair allocation. Must be fixed. |
| ADR 0029 (FENCE via LSQ entries) | Consistent — D3 reuses the same scan mechanism. |
| ADR 0030 (FUPool fires eff_addr directly to LSQ) | Consistent — D1 fires both load and store completion from one eff_addr. |

---

## 8. Summary of Required Plan Revisions

### Must fix before implementation (correctness):

1. **ERROR 1:** Change `elif is_store` to `if is_store` (or dedicated
   `if is_atomic:` branch) in `dispatch_cl.py:838`. Without this, AMO gets no
   SQ entry and the entire mechanism fails.

2. **ERROR 2:** `_extract_mem_size` should handle opcode 0x2f uniformly
   (funct3=2→4B, funct3=3→8B) for ALL AMO/LR/SC. Remove the incorrect
   "0x0f/0x1f" claim.

3. **MISSING 1:** Add forwarding CAM skip for `is_atomic` SQ entries in
   `sq_store_cl.py:up_process_forward` (~line 1015). The AMO's own LQ must
   not forward from its own SQ.

4. **MISSING 2:** Add LR reservation clearing on:
   - AMO LQ completion (after RMW, call `clear_reservation(tid)`).
   - SC failure path (`sq_store_cl.py:1343-1352`, add `clear_reservation`).
   - SC success path (before/after D-cache write).
   Per RISC-V spec and Spike, SC always clears (success and failure); AMO
   always clears.

### Should fix (completeness):

5. **ERROR 3:** Note that `is_release` already exists in SQ entry
   (`sq_store_cl.py:89`). Only `dest_phys_reg` and `amo_data_ready` need
   adding. The real work is wiring the parent `insert_store` to forward
   `is_release`.

6. **ERROR 4:** L1 should explicitly show both `IsAcquire` (bit 26) and
   `IsRelease` (bit 25) assignments.

7. **MISSING 3:** Add `AMO = 4` to `MemUopType` in `iq_issue_ifc.py`. Add
   `iq_issue_ifc.py` to Files touched.

### Optional optimization:

8. **OPT 1:** Add `state_acquire_count`/`state_release_count` counters to
   short-circuit the aq/rl barrier scans when no aq/rl entries exist (common
   case for rv64ua). Medium benefit, low complexity.

---

## 9. Functional Correctness Assessment

With the 4 must-fix revisions above applied, the plan's mechanism should
produce functionally correct results for the 19 `rv64ua-p-*` tests:

- **Plain AMO (18 tests):** LQ reads old value via D-cache → RMW at LQ
  completion → `set_amo_data` to SQ → SQ writes new value at TSO commit.
  Forwarding CAM skip prevents self-forwarding. Reservation cleared. Correct.

- **LR/SC (1 test, `rv64ua-p-lrsc`):** LR sets reservation via existing
  `set_reservation` hook (`lq_core_cl.py:1037-1040`). SC checks reservation
  at writeback (`sq_store_cl.py:1343`), writes 0/1 to dest via
  `lsq_execute_resp`, clears reservation on both success and failure.
  Correct.

- **aq/rl (0 tests in suite):** The barrier scan extension (D3) is
  untestable with the target suite but is consistent with ADR 0029 and the
  existing fence mechanism. Multi-core ordering is a known limitation (single-
  core only, per ADR 0024 D3 consequences).

The plan's verification criteria (19/19 PASS, det=0/det=1, 10 seeds, Spike
gold trace diff) are appropriate. The regression guard (rv64ui 50/50, rv64um
13/13, rv64uc 1/1, block tests) is comprehensive.

---

## 10. Conclusion

The plan is a well-researched, largely correct mechanism spec that properly
diagnoses the 5-layer failure chain and proposes a coherent fix consistent
with the existing ADR set. The four must-fix revisions are concentrated in
specific code locations (dispatch `elif`, forwarding CAM, reservation
clearing) and are straightforward to apply. With those fixes, the plan is
ready for Phase-2 implementation.

The hardware optimization opportunities are minor (conditional aq/rl scans,
combined AMO completion call) and do not affect correctness. The plan's
design decisions D1-D6 are sound; the errors are in the work breakdown's
code-level claims, not in the high-level design.
