# MemDepUnit CL Block Spec Review

**Date:** 2026-04-26
**CL Spec:** `src/cpu/pyo3/docs/block_spec_cl/MemDepUnit_Block_Spec.md`
**gem5 Spec:** `src/cpu/pyo3/docs/block_spec_gem5/MemDepUnit_Block_Spec.md`
**Upper-level:** `src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`
**Context:** `src/cpu/pyo3/docs/changes/o3_execute/CONTEXT.md`
**IQ Spec:** `src/cpu/pyo3/docs/block_spec_cl/IQ_Block_Spec.md`
**Reference C++:** `src/cpu/o3/mem_dep_unit.hh`, `src/cpu/o3/mem_dep_unit.cc`, `src/cpu/o3/store_set.hh`, `src/cpu/o3/store_set.cc`

---

## 1. Overall Assessment

The CL spec is **mostly well-structured and covers the majority of gem5 MemDepUnit functionality**. It correctly models the StoreSet predictor (SSIT/LFST), `memDeps` counting dependency wakeup, and basic barrier tracking. The interface design for integration with IQ is sound, and the hardware-friendly SSIT/LFST organization is a positive adaptation from gem5's CAM-based structures.

However, there are **1 critical correctness issue**, **2 high-severity gaps**, and several medium/low issues that should be addressed before implementation proceeds. The most significant problem is the missing `instsToReplay` cleanup during squash, which would cause stale replay entries to persist after squashes.

**Grade: B-** (Functional but needs fixes before implementation)

---

## 2. Issues Found

### 2.1 CRITICAL: Missing `instsToReplay` Cleanup During Squash

**Severity:** Critical (will cause functional bugs - stale replay entries after squash)

**Location:** CL Spec §3.7

**Description:**
The CL spec describes `squash()` functionality and lists cleanup steps for memDepHash, loadBarrierSNs, storeBarrierSNs, htmStarts, htmStops, htmReturns, dependInsts, and completedStores. However, it completely **omits cleanup of `instsToReplay`**.

In gem5 (`mem_dep_unit.cc:525-535`), during squash the code iterates over `instsToReplay` and removes any entries with sequence numbers greater than the squashed instruction.

**Impact:** Without this cleanup, replay entries for squashed instructions will remain in the list indefinitely, causing incorrect replay behavior, dangling references, and potential simulation hangs.

**Suggested Fix:**
Add to §3.7 squash sequence:
```
5. Iterate `instsToReplay`:
   - For each instruction in the list:
     - If instruction.seqnum > squashed_num, remove it from `instsToReplay`
     - If instruction.seqnum <= squashed_num, keep it
```

---

### 2.2 HIGH: Missing `completedStores` Barrier Reset Logic

**Severity:** High (functional incorrectness in barrier ordering)

**Location:** CL Spec §3.7

**Description:**
The CL spec mentions that `completedStores` entries with sequence numbers after the squash are removed during squash. However, it misses an important detail from gem5 (`mem_dep_unit.cc:539-547`): after clearing `completedStores`, if barriers are present, the spec must rebuild `completedStores` to contain all non-squashed completed stores from `memDepHash` that occurred before the barrier.

**Impact:** Without this logic, after a squash when barriers are active, `completedStores` will be incorrectly empty. This can cause loads to incorrectly issue before the barrier when the barrier is still pending, violating memory ordering guarantees.

**Suggested Fix:**
After the completedStores cleanup step in §3.7, add:
```
After clearing completedStores entries for squashed instructions:
- If loadBarrierSNs is non-empty OR storeBarrierSNs is non-empty:
  1. Completely clear completedStores
  2. Walk memDepHash from NEWEST to OLDEST (descending seqnum order):
     - For entries with seqnum <= squashed_num:
       - If entry is completed, add its seqnum to completedStores
       - If entry is NOT completed, BREAK (we've found the youngest uncompleted non-squashed store)
```

---

### 2.3 HIGH: Incomplete Spec for `depPred.squash()` StoreSet Cleanup

**Severity:** High (ambiguous specification will lead to incorrect implementation)

**Location:** CL Spec §3.7, step 6

**Description:**
The CL spec calls `depPred.squash(squashed_num)` as a black-box operation but does not specify what it does internally. In gem5 (`store_set.cc:212-227`), the squash operation:

1. Walks the `storeList` in descending order (newest to oldest)
2. Erases entries with seqnum > squashed_num
3. For each erased entry that had a valid SSID and was the LFST owner (LFST[ssid] == store.seqnum), sets LFST[ssid].valid = 0

**Impact:** Implementors may omit SSIT/LFST cleanup entirely or implement it incorrectly, causing stale LFST entries that point to squashed instructions.

**Suggested Fix:**
Expand §3.7 step 6 with explicit StoreSet squash logic:
```
6. Call depPred.squash(squashed_num), which performs:
   a. Walk storeList in DESCENDING order (newest to oldest):
      i. While storeList not empty and storeList.back().seqnum > squashed_num:
         - Get the store's SSID
         - If SSID is valid AND LFST[ssid].valid == 1 AND LFST[ssid].seqnum == store.seqnum:
           * Set LFST[ssid].valid = 0
         - Pop the store from storeList
```

---

### 2.4 MEDIUM: Atomic Routing Deviation from gem5

**Severity:** Medium (design choice with potential functional impact)

**Location:** CL Spec §3.1, §3.2

**Description:**
The CL spec states: "memDeps is NOT set for atomics - they are inserted as non-speculative via insertNonSpec() in IEW dispatch logic." In gem5 C++ (`mem_dep_unit.cc:71-100`), atomic instructions **do** go through `insert()` and get StoreSet IDs, memDeps set, and are additionally marked non-speculative.

**Impact:** Atomics bypassing `insert()` means they don't get SSID assignment or memDeps. This could cause issues if atomics need to wait for older stores (gem5 does this via memDeps) or if StoreSet should learn from atomic PCs.

**Suggested Fix:**
Option A (Recommended - align with gem5): Remove the atomic bypass. Atomics go through `insert()` then are added to `nonSpecInsts`.
Option B (Document deviation): If intentionally different, add an explicit note explaining why it's safe.

---

### 2.5 MEDIUM: Violation Interface Missing Explicit PC Fields

**Severity:** Medium (interface incompleteness, violates CONTEXT.md requirements)

**Location:** CL Spec §1.1, §3.4

**Description:**
The violation recv interface is: `violation_recv: (squash_sn: InstSeqNum, store_sn: InstSeqNum, load_sn: InstSeqNum)`. Per CONTEXT.md §10.2 and gem5 C++ (`mem_dep_unit.cc:278-315`), violation training requires **both store PC and load PC** to call `depPred.violation(store_PC, load_PC)`. Sequence numbers alone are insufficient.

The IQ spec (§2.4) also only sends seqnum-based violation payloads, so this is a cross-block interface gap.

**Impact:** Without PC information, StoreSet training cannot work correctly - the predictor cannot create SSID mappings between violating load and squashing store.

**Suggested Fix:**
Update §1.1 violation_recv to include PCs:
```
| violation_recv | CL | Responder | (store_sn, load_sn, store_pc: Addr, load_pc: Addr) | from IQ |
```
Correspondingly update the IQ spec violation payload to include PC fields.

---

### 2.6 MEDIUM: SSIT/LFST Organization Details Underspecified

**Severity:** Medium (hardware implementation details missing)

**Location:** CL Spec §2.2.1, §2.2.2

**Description:**
The CL spec correctly proposes set-associative SSIT and direct-indexed LFST, but critical hardware parameters are unspecified:
1. SSIT index hash function (gem5 uses `(PC >> 2) ^ tid`)
2. SSIT tag width
3. SSIT associativity
4. SSIT/LFST size (number of entries - should be CPU parameter)
5. SSIT replacement policy
6. LFST index mapping (SSID mod LFST_size?)

**Suggested Fix:**
Add configurable CPU parameters:
```
SSIT Parameters:
- SSIT_SETS (default: 128), SSIT_WAYS (default: 4)
- Index hash: (PC >> 2) XOR tid_bits
- Tag: Upper bits of PC
- Replacement: Pseudo-LRU or random

LFST Parameters:
- LFST_SIZE (default: 256 for 8-bit SSID)
- Index: SSID (direct mapping; mod LFST_SIZE if SSID wider than log2(LFST_SIZE))
```

---

### 2.7 MEDIUM: Missing `dependInsts` Clear After Store Completion

**Severity:** Medium (resource leak in model; stale entries)

**Location:** CL Spec §3.5

**Description:**
When a store completes and wakes dependents via `dependInsts[store_sn]`, the spec doesn't mention clearing the `dependInsts` entry. In gem5 (`mem_dep_unit.cc:221`), `dependInsts.erase(store_sq_num)` is called after waking all dependents.

**Suggested Fix:**
Add to §3.5 step 3:
```
3. After iterating all dependents, CLEAR dependInsts[store_sn] entry.
```

---

### 2.8 LOW: Missing `nonSpecInsts` Cleanup on Complete

**Severity:** Low (resource leak in model)

**Location:** CL Spec §3.6, §3.7

**Description:**
The spec mentions `nonSpecInsts` set but doesn't specify when entries are removed. In gem5 (`mem_dep_unit.cc:185-186`), entries are erased on completion.

**Suggested Fix:**
Add to §3.6: when a non-speculative instruction completes, remove it from `nonSpecInsts`.

---

### 2.9 LOW: HTM Command Spec Contradictory and Over-specified

**Severity:** Low

**Location:** CL Spec §2.2.4, §3.3

**Description:**
1. The spec tracks HTM_CMD_CANCEL and HTM_CMD_COMMIT which don't have special MDU handling in gem5.
2. The comment "Barrier tracking is NOT implemented for these" contradicts §3.3 which implements barrier-like tracking for htmStarts/htmStops/htmReturns.

**Suggested Fix:**
Remove CANCEL/COMMIT from the enum (or note they have no special handling), and fix the contradictory comment.

---

### 2.10 LOW: `instsToReplay` Lifecycle Underspecified

**Severity:** Low

**Location:** CL Spec §2.2.7

**Description:**
The spec lists `instsToReplay` but doesn't describe when instructions are added (by LSQ when load needs replay), when they're removed (consumed by IEW for replay), or the full lifecycle.

**Suggested Fix:**
Add a brief note explaining populator (LSQ), consumer (IEW), and cleanup conditions.

---

### 2.11 LOW: Typos

**Severity:** Low

**Location:** CL Spec §2.2.4, §3.3

**Description:**
"post-barrer" should be "post-barrier" in multiple places.

---

### 2.12 INFO: `wbPortExcResult` Interface Appears Unused

**Severity:** Info

**Location:** CL Spec §1.1

**Description:**
`wbPortExcResult: (seqnum: InstSeqNum)` from WriteBack is listed but no §3 functionality describes it.

**Suggested Fix:**
Document its purpose or remove it.

---

### 2.13 INFO: IQ→MDU mdu_wakeup Interface Mismatch

**Severity:** Info

**Location:** CL Spec §1.1 vs IQ Spec §1.1

**Description:**
IQ sends `(squash_sn, mem_dep_ready, producer, fu_type)` on mdu_wakeup_resp, but MDU's mdu_wakeup receives only `(squash_sn)`. Extra fields are ignored but interfaces should match exactly.

---

## 3. Coverage Analysis

| Feature | CL Spec | Status |
|---------|---------|--------|
| SSIT | §2.2.1 | ✓ Covered |
| LFST | §2.2.2 | ✓ Covered |
| MemDepEntry | §2.2.3 | ✓ Covered |
| Barrier tracking (loadBarrierSNs, storeBarrierSNs) | §2.2.4 | ✓ Covered |
| memDeps counter | §2.2.3, §3.1 | ✓ Covered |
| dependInsts | §2.2.5, §3.5 | ⚠ Missing clear (§2.7) |
| completedStores | §2.2.5, §3.5 | ⚠ Missing barrier rebuild (§2.2) |
| nonSpecInsts | §2.2.5 | ⚠ Missing removal on complete (§2.8) |
| instsToReplay | §2.2.7 | ⚠ Missing squash cleanup (§2.1) |
| HTM tracking | §2.2.4, §3.3 | ⚠ Over-specified (§2.9) |
| StoreSet ID at dispatch | §3.1 | ⚠ Atomics deviate (§2.4) |
| LFST update for stores | §3.1 | ✓ Covered |
| memDeps increment | §3.1 | ✓ Covered |
| Wakeup on store complete | §3.5 | ✓ Covered |
| Barrier stalling | §3.3 | ✓ Covered |
| Violation SSIT/LFST training | §3.4 | ⚠ Missing PCs (§2.5) |
| Squash handling | §3.7 | ⚠ Multiple gaps (§2.1, §2.2, §2.3) |
| insertNonSpec | §3.2 | ✓ Covered |
| complete() | §3.6 | ✓ Covered |
| mdu_wakeup_valid to IQ | §1.1, §4.2 | ✓ Consistent with IQ spec |
| mem_deps_ready in IQ | IQ spec | ✓ Consistent |

---

## 4. Correctness Verification

| Mechanism | CL Spec | Status |
|-----------|---------|--------|
| StoreSet ID assignment (SSIT/LFST) | §3.1 | ✓ Correct |
| memDeps increment on SSID match | §3.1 | ✓ Correct |
| Store completion wakeup | §3.5 | ⚠ Missing dependInsts clear (§2.7) |
| Barrier insertion/stall | §3.3 | ✓ Correct |
| Blocked load issue after barrier complete | §3.3, §3.5 | ✓ Correct |
| Violation training (PC-based) | §3.4 | ⚠ Missing PCs (§2.5) |
| Squash (memDepHash, barriers, LFST, replay) | §3.7 | ⚠ §2.1, §2.2, §2.3 |
| nonSpecInsts lifecycle | §3.2 | ⚠ §2.8 |

---

## 5. Consistency Verification

### 5.1 With O3_Execution_Spec.md

| Requirement | Status | Notes |
|-------------|--------|-------|
| MDU as IQ child (ADR 0007) | ✓ Pass | §1.2 |
| Phased A/B/C model | ✓ Pass | §4 |
| LSQ → MDU complete | ✓ Pass | §1.1 lsq_complete |
| MDU → IQ wakeup | ✓ Pass | §1.1 mdu_wakeup |
| Violation (sticky+ack) | ⚠ Issue | Missing PCs per CONTEXT.md |
| Barrier handling | ✓ Pass | §3.3 |

### 5.2 With IQ_Block_Spec.md

| Signal | Match? | Notes |
|--------|--------|-------|
| mdu_wakeup_resp → mdu_wakeup | ⚠ Mismatch | IQ sends extra fields (§2.13) |
| mdu_wakeup_valid/wakeup_mem_dep | ✓ Match | - |
| violation_send → violation_recv | ⚠ Both lack PCs | §2.5 |

### 5.3 With ADRs/CONTEXT

| Document | Status | Notes |
|----------|--------|-------|
| ADR 0007 (IQ child) | ✓ Aligned | - |
| CONTEXT.md §10.2 (violation PC info) | ⚠ Issue | §2.5 |
| CONTEXT.md §10.4 (unified retry via mdu_wakeup) | ✓ Aligned | - |
| ADR 0005/0006 (phased execution) | ✓ Aligned | - |

---

## 6. Hardware-Friendliness Assessment

| Structure | gem5 | CL Proposal | HW-Friendly? | Notes |
|-----------|------|-------------|--------------|-------|
| SSIT | hash_map (CAM) | Set-associative tagged table | ✓ Yes | Needs params (§2.6) |
| LFST | hash_map | Direct-indexed | ✓ Yes | Needs size param |
| memDepHash | hash_map | CAM (seqnum-indexed) | ⚠ CL-ok | Fold into IQ entries for RTL |
| dependInsts | hash_map<seqnum,vec> | Reverse dep list | ⚠ CL-ok | Use IQ wakeup network in RTL |
| Barrier SN sets | set | Small sets/CAM | ✓ Yes | Trivial size |
| completedStores | list | Ordered list | ⚠ CL-ok | Small |
| nonSpecInsts | set | Small set/bit-vec | ✓ Yes | Small |
| instsToReplay | list | Small queue | ✓ Yes | Limited depth |
| HTM sets | set | Small sets | ✓ Yes | Very small |

**Overall:** Good. The spec correctly identifies key RAM-based adaptations. Remaining CAM structures are either acceptable for CL or trivially small.

---

## 7. Conciseness Assessment

| Aspect | Assessment |
|--------|------------|
| Legacy functions | ✓ Clean - no legacy functions |
| Change history | ✓ Clean - no embedded history |
| Redundancy | ⚠ §2.2.4 contradicts §3.3 (barrier tracking) |
| Clarity | ✓ Good - well-organized, phasing table helpful |
| Naming | ✓ Consistent with upper-level specs |
| Unused interfaces | ⚠ wbPortExcResult (§2.12) |

---

## 8. Required Fixes (Priority Order)

### Must Fix (Correctness)
1. **§2.1 [CRITICAL]** Add `instsToReplay` cleanup to squash()
2. **§2.2 [HIGH]** Add completedStores barrier rebuild logic to squash()
3. **§2.3 [HIGH]** Specify depPred.squash() internal logic
4. **§2.5 [MEDIUM]** Add store_pc/load_pc to violation_recv (coordinate with IQ spec)

### Should Fix (Completeness)
5. **§2.4 [MEDIUM]** Resolve atomic routing (align with gem5 or document deviation)
6. **§2.6 [MEDIUM]** Specify SSIT/LFST hardware parameters
7. **§2.7 [MEDIUM]** Add dependInsts clear after store wakeup
8. **§2.8 [LOW]** Add nonSpecInsts removal on completion

### Nice to Fix (Clarity)
9. **§2.9 [LOW]** Fix HTM over-specification and contradiction
10. **§2.10 [LOW]** Document instsToReplay lifecycle
11. **§2.11 [LOW]** Fix "barrer" → "barrier" typos
12. **§2.12 [INFO]** Document or remove wbPortExcResult
13. **§2.13 [INFO]** Align IQ→MDU mdu_wakeup interface fields
