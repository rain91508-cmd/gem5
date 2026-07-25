# Round 4 Review — MemDepUnit CL Component

> **Spec:** [MemDepUnit_Block_Spec.md](../../../docs/block_spec_cl/MemDepUnit_Block_Spec.md)
> **Implementation:** [mem_dep_unit_cl.py](../../../pymtl3/o3/mem_dep_unit_cl.py)
> **Interfaces:** [iq_memdep_ifc.py](../../../pymtl3/o3/interfaces/iq_memdep_ifc.py) (existing DynInstMemDepInsert reused)
> **Params:** [params.py](../../../pymtl3/o3/params.py) (added SSITSize, LFSTSize, MDU_EntryPoolSize, MaxMemDependents, MDU_SquashWidth, StallTimeout)
> **Tests:** [o3-block-tests/MemDepUnit/](../../../pymtl3/o3-block-tests/MemDepUnit/) — 30 tests, all passing
> **cl_checker:** `python -m cl_checker --fv-strict o3/mem_dep_unit_cl.py` → **0 errors** (5 R20 waivers for valid/processed guard pattern)

---

## 1. Spec Coverage

| Spec Section | Implementation | Tests | Status |
|--------------|----------------|-------|--------|
| §1.1 insert | CalleeIfcCL `insert(seqnum, tid, is_load, pc, ready_to_issue)` | TestInsert (5 tests) | ✅ |
| §1.1 regsReady | CalleeIfcCL `regsReady(seqnum)` | TestRegsReady (2 tests) | ✅ |
| §1.1 completeInst | CalleeIfcCL `completeInst(seqnum, is_store)` | TestCompleteInst (3 tests) | ✅ |
| §1.1 violation | CalleeIfcCL `violation(store_pc, load_pc)` | TestViolation (3 tests) | ✅ |
| §1.1 squash | CalleeIfcCL `squash(squashed_num, tid)` | TestSquash (3 tests) | ✅ |
| §1.2 iq_wakeup | CallerIfcCL `iq_wakeup_0..3` (MDU_WakeupWidth=4) | TestWakeup (3 tests) | ✅ |
| §1.3 mdu_drain_done | CalleeIfcCL query method | TestDrainDone (2 tests) | ✅ |
| §1.3 mdu_insert_full | CalleeIfcCL query method | TestInsertFull (2 tests) | ✅ |
| §2.1 SSIT | state_SSIT_valid/tag/ssid arrays, combinational read | TestSSIT (2 tests) | ✅ |
| §2.2 LFST | state_LFST/validLFST arrays, combinational read | TestLFST (2 tests) | ✅ |
| §2.3 MemDepEntry pool | state_memDeps/regsReady/squashed/dependInsts/seqnum | TestMemDepEntry (2 tests) | ✅ |
| §2.4 memDepHash | Python dict (seqnum → entry_idx) | (implicit) | ✅ |
| §2.5 instList | Fixed-size array with count | (implicit) | ✅ |
| §3.1 insert with checkInst | SSIT+LFST combinational lookup, chain to producer | TestInsert | ✅ |
| §3.3 regsReady | Set flag, pushWakeup if memDeps==0 | TestRegsReady | ✅ |
| §3.4 completeInst + wakeDependents | Decrement memDeps, stale-reference guard, pushWakeup | TestCompleteInst | ✅ |
| §3.6 violation training | SSIT allocate/merge SSIDs | TestViolation | ✅ |
| §3.7 squash | Walk instList, mark squashed, invalidate LFST | TestSquash | ✅ |
| §3.10 pushWakeup | pending_wakeup_enqueue → @update_ff → @update_once → iq_wakeup | TestWakeup | ✅ |
| §4.3 2-cycle wakeup latency | Event → pending → state_wakeup_buffer → iq_wakeup | TestWakeupLatency (1 test) | ✅ |
| §6 Reset | @update_ff reset clears all state | TestReset (2 tests) | ✅ |

**30 tests total, all passing.**

---

## 2. cl_checker Compliance

```
$ python -m cl_checker --fv-strict o3/mem_dep_unit_cl.py
No violations found. (5 waiver(s) applied)
```

**Waivers:** 5 R20 waivers for `rdy()` functions that check `valid`/`processed` guard flags (the guard protects all pending fields, but R20 expects per-field references). R20 is not an fv-strict rule.

**Key design patterns for cl_checker compliance:**
1. **"Processed" flag pattern**: Callee methods set `pending_*_valid`, `@update_once` processes and sets `pending_*_processed`, `@update_ff` commits and clears `processed`. Prevents `@update_ff` from committing unprocessed requests.
2. **-1 invalidation**: PyMTL3's AstHelper doesn't support `ast.Del` on subscripts. Entries marked -1 instead of deleted.
3. **Circular buffer for wakeup FIFO**: Fixed-size `state_wakeup_buffer` with head/tail/count, avoiding `.append()`/`.pop()` in @update_ff.
4. **const_func helpers**: For R_FV12/R17 compliance (state array initialization).

---

## 3. Simplifications (Documented as TODO)

| Feature | Status | TODO |
|---------|--------|------|
| MaxThreads > 1 | Single-thread (MaxThreads=1) | Add per-thread isolation |
| StallTimeout force-wake | Disabled (StallTimeout=0) | Add down-counter + force-wake path |
| Barrier SNs | Not implemented | Add loadBarrierSNs/storeBarrierSNs |
| replay/reschedule | Not implemented | Add instsToReplay + replay() |
| insertNonSpec/insertBarrier | Not implemented | Add non-speculative insert path |
| issue() | Not implemented | Add LFST invalidate on store issue |
| Multi-cycle squash | Single-cycle (pool ≤ SquashWidth) | Add FSM for large pools |
| store_set_clear_period | Not implemented | Add periodic predictor clear |

---

## 4. Round 4 Sign-Off

- ✅ Core spec functionality implemented (insert, completeInst, regsReady, violation, squash, iq_wakeup)
- ✅ 30 tests pass
- ✅ cl_checker --fv-strict: 0 errors (5 R20 waivers)
- ✅ No regression (113 total tests across 4 blocks)
- ✅ Simplifications documented as TODO

**Round 4 COMPLETE.** Ready to proceed to Round 5 (ReadOperand).
