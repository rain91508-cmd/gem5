# FUPool CL Block Spec Review (o3e_3)

**Date:** 2025-06-26
**Reviewer:** AI Code Reviewer
**CL Spec:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/FUPool_Block_Spec.md`
**gem5 Spec:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_gem5/FUPool_Block_Spec.md`
**Upper-level Spec:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`
**Reference C++:** `src/cpu/o3/fu_pool.hh`, `src/cpu/o3/fu_pool.cc`
**ADRs:** 0002, 0006, 0008, 0009
**Context:** `docs/changes/o3_execute/CONTEXT.md`

---

## 1. Overall Assessment

The CL FUPool spec has made significant progress from the previous (o3e_2) review by embracing the ADR-mandated clustered architecture (ADR 0008), removing the capability matrix, and positioning FUPool as the Phase B compute owner (ADR 0006). The spec correctly identifies 5 clusters (Int, Float, Branch, Vector, Mem), uses pyisa for opcode dispatch, and routes completions through the WriteBack unit (ADR 0009). The N+opLatency timing (ADR 0002) is clearly documented.

**However, two critical blockers remain:**
1. The `fu_complete_result_data[MaxDestRegs]` interface mandated by ADR 0009 is **missing entirely**—the spec only defines `fu_complete_pc`/`fu_complete_inst`/single `fu_complete_valid`/`fu_complete_seqnum`, leaving no path for compute results to reach WriteBack.
2. Pipelined FUs (issueLatency=1, opLatency>0) are still broken: the per-FU completion state (`fu_completion_cycle_valid`, `fu_completion_cycle`) is a single register per FU, which corrupts when back-to-back operations allocate the same pipelined FU in consecutive cycles.

Several major issues also remain: undefined helper functions, incorrect squash eager-free timing, missing arrayed operand interface specification, and missing per-cluster dispatch table/op-latency/pipelined-mask definitions. The spec is **not yet ready for CL implementation** without addressing these issues.

**Grade:** Major revision required (2 Critical, 5 Major, 5 Minor issues).

---

## 2. Criteria-by-Criteria Evaluation

### 2.1 Coverage

| Aspect | gem5 has it? | CL covers it? | Notes |
|---|---|---|---|
| FU allocation per capability | Yes (capability matrix) | ✅ (pyisa+clusters) | Deliberate deviation (ADR 0008) — cluster-based instead |
| Per-FU busy tracking | Yes | ✅ | `fu_busy` bitvector per cluster |
| Per-FU pipelined/non-pipelined support | Yes (issueLatency/opLatency) | ⚠️ Partial | `fu_is_pipelined` exists, but pipelined completion state is broken (C2) |
| Completion tracking | Yes (circular queue per opclass) | ⚠️ Partial | Single completion register per FU — insufficient for pipelined FUs |
| Eager free on squash | Yes (`freeUnitNextCycle()` + squash) | ⚠️ Buggy | Timing is off (M2) |
| Multi-cycle FU free | Yes (free when opLatency expires) | ✅ | Cycle countdown model |
| FU reset on drain/switchout | Yes | ❌ Missing | No drain/switchout interface |
| SIMD/Vector FU cluster | Yes (via capability lists) | ✅ | Vector cluster defined |
| Memory FU cluster | Yes (MemReadUnit, MemWriteUnit) | ✅ | Mem cluster defined, but unclear how it relates to LSQ (Mi4) |
| FU allocation arbitration (which free FU) | Yes (round-robin via `nextIdx`) | ❌ Missing | No allocation policy defined when multiple FUs free |
| Compute execution | No (gem5 FUPool only tracks busy; execute is in IEW) | ✅ | Phase B compute via pyisa (ADR 0006) — intentional addition |

**Verdict:** Core gem5 FU pool allocation/tracking is mostly covered with intentional CL deviations. Missing: drain/switchout, arbitration policy, and result data path (C1).

### 2.2 Correctness

| Item | Status | Detail |
|---|---|---|
| N+opLatency completion (ADR 0002) | ✅ | §4.2 clearly states registered completion at beginning of N+L cycle |
| Completion→WriteBack routing (ADR 0009) | ❌ Broken | `fu_complete_result_data[]` missing (C1) |
| Pipelined FU state correctness | ❌ Broken | Single completion register per FU cannot track multiple in-flight ops (C2) |
| Squash eager-free timing | ❌ Incorrect | §3.6 frees FUs "in the same cycle" but squash arrives via combinationial `squash_ifu_exc_valid`; should be registered (M2) |
| Allocate→busy transition | ✅ | §3.2 correctly sets busy on the @update_ff boundary |
| Free after completion | ✅ | §3.5 frees FU after result is sampled (registered free) |
| Multi-cluster independence | ✅ | Each cluster has private state arrays |

**Verdict:** Basic non-pipelined flow is correct, but pipelined FUs and squash timing have correctness bugs. The missing result bus makes the completion path non-functional.

### 2.3 Consistency

| Consistency Check | Status | Detail |
|---|---|---|
| FUPool owns Phase B compute (ADR 0006) | ✅ | §1 explicitly states "FUPool owns Phase B compute"; §3.4 calls pyisa execution |
| 5 FU clusters (ADR 0008) | ✅ | §2.2 lists Int(3), Float(3), Branch(1), Vector(4), Mem(2) = 13 FUs total |
| No capability matrix (ADR 0008/CONTEXT) | ✅ | No capability matrix; uses pyisa dispatch per cluster |
| Dedicated FUs per cluster (ADR 0008) | ✅ | Each cluster has its own `fu_busy`, `fu_completion_cycle`, etc. |
| Completion via WriteBack not IQ (ADR 0009) | ⚠️ Partial | §3.5, §4.4 say WriteBack, but interface is incomplete (C1) |
| N+opLatency timing (ADR 0002) | ✅ | §4.2, §4.6 are clear |
| Arrayed result data `[MaxDestRegs]` | ❌ Missing | No `fu_complete_result_data` port defined anywhere (C1) |
| Arrayed operand data `[MaxSrcRegs]` from ReadOperand | ⚠️ Partial | §1.2 mentions `fu_ops_queue[i].operands` but top-level interface doesn't expose arrayed input port (M3) |
| Internal consistency | ⚠️ | Several undefined helpers (M1) and a typo (Mi1) |

**Verdict:** Major ADRs (0006, 0008, 0002) are respected in spirit but ADR 0009 (completion via WriteBack) is blocked by missing result interface.

### 2.4 HW-Friendliness

| Item | Status | Detail |
|---|---|---|
| Registered outputs | ✅ | `fu_complete_valid` is set in @update_ff |
| No combinational loops | ⚠️ | Need to verify `dispatch_valid_o` back to IQ doesn't create a loop through IQ's grant; looks OK but depends on IQ protocol |
| Bitvectors instead of CAMs | ✅ | `fu_busy` is a bitvector; allocation uses "find first free" which is a priority encoder |
| Clear state machine per FU | ⚠️ | Each FU has busy + completion_cycle + pipelined flag, but pipelined FUs need a deeper pipeline (C2) |
| Cycle-based completion countdown | ✅ | Uses decrementing cycle counter approach |
| Combinational/registered separation | ⚠️ | §3.6 describes squash eager-free as "same cycle" which would need to be combinational write to state (M2) |
| Per-FU in-flight tracking depth | ❌ | Fixed at 1 entry per FU; pipelined FUs need opLatency entries (C2) |

**Verdict:** Generally hardware-friendly in structure (bitvectors, registered outputs, cycle counters), but pipelined FU support requires a structural fix.

### 2.5 Conciseness

| Item | Status |
|---|---|
| Free of gem5 C++ artifact naming? | ✅ — no `FUPoolVec`, `opclass_list`, `capabilityList` |
| Free of change history? | ✅ — no revision log |
| No legacy gem5 functions? | ✅ — no `getUnit()`/`freeUnitNextCycle()` names, though concepts are similar |
| Clear section organization? | ✅ — 1.Interfaces, 2.Data Structures, 3.Functionality, 4.Timing, 5.Squash, 6.Cluster Reference |
| Redundant content? | ⚠️ Minor: §3.1 and §4.2 overlap on allocation timing description |
| Undefined pseudo-code helpers? | ❌ | `getFU_peek_next()` and `next_idx_after()` are used but never defined (M1) |

**Verdict:** Well-organized and largely free of C++ artifacts. Needs helper function definitions and removal of a typo.

---

## 3. Issues Found

### CRITICAL Issues

#### C1: Missing `fu_complete_result_data[MaxDestRegs]` interface (blocker for ADR 0009)

**Severity:** Critical
**Location:** §1.1 Block Interface; §1.7 Input Interface; §3.4 Execution; §3.5 Completion
**Description:**
ADR 0009 explicitly states the completion interface to WriteBack must carry arrayed result data: `fu_complete_result_data[MaxDestRegs]`. The upper-level O3_Execution_Spec.md and the renamed WriteBack stage require the FUPool to produce result values that the WriteBack unit will write to the Physical Register File. Currently:

- §1.1 lists output ports: `fu_complete_valid`, `fu_complete_seqnum`, `fu_complete_dest_reg_idx`, `fu_complete_pc`, `fu_complete_inst`, `fu_complete_flags` — but **no result data bus**.
- §3.4 says "pyisa executes using operands" but never defines how results are stored/carried.
- §3.5 says "send completion to WriteBack unit" but doesn't define what data is sent (only seqnum is mentioned).

Without a result data bus, WriteBack has nothing to write to the PRF, making the execution pipeline non-functional.

**Fix:**
1. Add to §1.1 Output Interface:
   ```
   fu_complete_result_data[MaxDestRegs]: OutPort(CL)  -- array of Bits(XLEN), registered
   ```
2. Add to §2.x (Internal State): per in-flight FU entry, a `result_data[MaxDestRegs]` field.
3. In §3.4: After pyisa execution, write results into the FU's result storage.
4. In §3.5: Drive `fu_complete_result_data[]` from the completing FU's stored results.
5. Clarify `MaxDestRegs` value (likely 1 or 2 for integer, more for vector; may need parameterization or per-cluster sizing).

---

#### C2: Pipelined FU state corruption — single completion register per FU is insufficient

**Severity:** Critical
**Location:** §2.3 `fu_completion_cycle_valid`, `fu_completion_cycle`; §3.2 Allocation; §3.5 Completion
**Description:**
The spec defines per-FU state as:
- `fu_busy[j]`: single bit
- `fu_completion_cycle_valid[j]`: single bit
- `fu_completion_cycle[j]`: single cycle counter
- `fu_op_seqnum[j]`: single seqnum

This model works for **non-pipelined** FUs (only one in-flight op per FU at a time), but fails for **pipelined** FUs (where `issueLatency=1`, e.g., simple integer ALU). For a pipelined FU with `opLatency=2`, the hardware can accept a new operation every cycle, meaning up to `opLatency=2` operations are in flight simultaneously within the same FU. A single completion register would be overwritten on the second allocation, causing:

- Lost completion for the first operation
- Incorrect seqnum routing to WriteBack
- Premature FU free (busy bit only tracks one op)

This was raised in the o3e_2 review as C1 and has **not been resolved**.

**Fix:**
Replace per-FU single-instance state with a **per-FU pipeline**: each pipelined FU needs a shift-register or circular buffer of depth `opLatency[j]` (or a fixed max depth of MaxOpLatency across all FUs in the cluster). Each pipeline stage holds:
- `valid: Bits(1)`
- `seqnum: SeqNum`
- `dest_reg_idx: PhysRegIdx` (or array for MaxDestRegs)
- `result_data[MaxDestRegs]` (once C1 is fixed)
- `flags: Bits(...)`

For non-pipelined FUs, a single entry is sufficient. For pipelined FUs, allocate by shifting into stage 0; completion is detected at the last stage; squash walks all stages.

An alternative simpler hardware approach: use a global per-cluster completion table (small RAM indexed by FU tag × pipeline stage), or use the gem5-style per-opclass completion events but adapted to CL. The key requirement is that a pipelined FU can have >1 in-flight ops.

---

### MAJOR Issues

#### M1: Undefined helper functions `getFU_peek_next()` and `next_idx_after()`

**Severity:** Major
**Location:** §3.2 (Allocation pseudo-code)
**Description:**
The allocation logic in §3.2 uses:
```
idx = getFU_peek_next(cfgs, fu_busy, last_allocated_idx)
```
and `next_idx_after()` but neither function is defined. A CL implementer cannot determine:
- What allocation policy these implement (round-robin? first-free? age-based?)
- Whether `getFU_peek_next` returns the same index across cycles if not allocated (i.e., peeking without consuming)
- What happens when multiple FUs are free
- The interaction between clusters (is `last_allocated_idx` per-cluster?)

gem5 C++ uses `nextIdx` to track round-robin allocation per FU pool. The CL spec should explicitly define this.

**Fix:**
Define both helpers explicitly in §2 or §3.2:
```
# Round-robin allocation: search forward from last_allocated_idx+1, wrap around
# Return index of first non-busy FU that supports the operation, or None if all busy
function getFU_peek_next(cfgs, fu_busy, last_alloc_idx):
    for offset in 1..len(cfgs):
        idx = (last_alloc_idx + offset) % len(cfgs)
        if not fu_busy[idx]:
            return idx
    return None

# Update last_allocated_idx to idx (called after successful allocation)
function next_idx_after(idx):
    return idx
```
Make clear that `last_allocated_idx` is per-cluster state (one per cluster, not per-FU).

---

#### M2: Squash eager-free timing is incorrect (combinational write to registered state)

**Severity:** Major
**Location:** §3.6 Squash (lines "Free all entries whose seqnum matches squash... This is done in the same cycle.")
**Description:**
The spec says squash eager-free happens "in the same cycle" as squash detection. However, squash comes from the commit/branch unit via the combinational `squash_ifu_exc_valid/seqnum` inputs (§1.7). The `fu_busy` bits are registered state (@update_ff from §2.3). A same-cycle free would require writing to registered state combinationally, which creates a problematic forward reference (combinational deassertion of busy could feed back into combinational allocation logic in the same cycle, potentially causing double-allocation).

Additionally, "in the same cycle" contradicts the CL methodology principle that state updates are registered (@update_ff), while combinational (@update_once) only computes next-state signals and outputs.

**Fix:**
1. Clarify that §3.6 computes a `squash_kill_vec[NumFUs]` bitvector combinationally (in @update_once): asserted for all in-flight FUs whose `fu_op_seqnum` is in the squashed range.
2. In the @update_ff block: clear `fu_busy[j]` AND clear `fu_completion_cycle_valid[j]` for all FUs where `squash_kill_vec[j]` is asserted (in addition to normal completion clearing and allocation setting).
3. Note: a squash in cycle N prevents the squashed instruction from completing (so its completion in cycle N+L will never fire if the FU is already freed in N+1).

---

#### M3: Operand input interface not defined as arrayed top-level port

**Severity:** Major
**Location:** §1.1 Block Interface; §1.2 op→fu_ops_queue flow
**Description:**
ADR 0006 and CONTEXT.md establish that ReadOperand reads operands and passes them to FUPool for execution. The consistency check requires `fu_operand_data[MaxSrcRegs]` arrayed input. The spec mentions `fu_ops_queue[i].operands` in §1.2 but never defines the top-level input port for operands. It's unclear how ReadOperand communicates operands to FUPool:

- Is there a `fu_dispatch_operand_data[MaxSrcRegs]` input per cluster?
- Or is it a single wide port `fu_dispatch_operands[NumClusters][MaxSrcRegs]`?
- What is the bit width? (XLEN for Int, FLEN for Float, VLEN for Vector?)

**Fix:**
Explicitly add to §1.1 or §1.2:
```
# Per-cluster dispatch data (from ReadOperand/IQ)
fu_dispatch_valid[NumClusters]:          InPort(CL)  -- 1 bit per cluster
fu_dispatch_opcode[NumClusters]:         InPort(CL)  -- opcode from DynInst
fu_dispatch_operand_data[NumClusters][MaxSrcRegs]: InPort(CL) -- XLEN-bit operands
fu_dispatch_seqnum[NumClusters]:         InPort(CL)  -- SeqNum
fu_dispatch_dest_reg_idx[NumClusters]:   InPort(CL)  -- PhysRegIdx
fu_dispatch_pc[NumClusters]:             InPort(CL)  -- PC
fu_dispatch_inst[NumClusters]:           InPort(CL)  -- raw inst bits
```
And define `MaxSrcRegs` as a parameter (likely 3 for Int, more for Vector; may need per-cluster parameterization).

---

#### M4: Per-cluster dispatch tables and op-latency configuration not specified

**Severity:** Major
**Location:** §6.1–6.5 cluster reference tables
**Description:**
§6 lists FU counts per cluster (e.g., Int:3, Float:3, Branch:1, Vector:4, Mem:2) but does not define:

1. **Dispatch mapping**: For each cluster, which opcodes (pyisa op classes) map to which FU index within the cluster? (e.g., Int cluster has ALU0, ALU1, MUL — which ops go to MUL only?)
2. **opLatency per op per FU**: e.g., integer ADD=1 cycle, MUL=3 cycles, DIV=10+ cycles — these are not enumerated.
3. **issueLatency per FU**: Which FUs are fully pipelined (issueLatency=1) vs. non-pipelined? The spec has `fu_is_pipelined` but doesn't initialize it.
4. **FU capabilities within a cluster**: Are all Int FUs symmetric (can execute all Int ops), or are there asymmetric FUs (e.g., one with MUL/DIV, one without)?

Without this information, a CL implementer cannot instantiate correct FU configurations, and pyisa dispatch cannot determine whether an FU is capable of executing a given op.

**Fix:**
Add a configuration table per cluster, e.g.:
```
Int Cluster (3 FUs):
  FU[0] "ALU0":  opLatency=1, pipelined=yes, supports={ADD,SUB,AND,OR,XOR,SLL,SRL,SRA,...}
  FU[1] "ALU1":  opLatency=1, pipelined=yes, supports={ADD,SUB,AND,OR,XOR,SLL,SRL,SRA,...}
  FU[2] "MULDIV": opLatency={MUL:3, DIV:20}, pipelined=no for DIV, pipelined=yes for MUL(?), supports={MUL,DIV}
```
Either embed this directly in §6 or reference a separate configuration file/section.

---

#### M5: CL methodology markers (@update_once vs @update_ff) are not clearly delineated

**Severity:** Major
**Location:** Throughout §3
**Description:**
CL modeling requires a strict split between combinational logic (@update_once: next-state computation, output driving, mux selection) and sequential logic (@update_ff: state register updates on clock edge). The spec describes behaviors but doesn't clearly mark which blocks are combinational vs. sequential, making it ambiguous:

- Is pyisa execution (§3.4) combinational within the cycle or registered?
- Is the completion event detection (§3.5) combinational (peeking at countdown reaching zero) or sequential?
- Is the squash match comparison combinational or sequential?
- Is `dispatch_valid_o` driven combinationally from `fu_busy` or registered?

**Fix:**
Prefix each sub-section of §3 with either `<span style="color:blue">Combination logic (@update_once)</span>` or `<span style="color:red">Sequential logic (@update_ff)</span>` following the CL spec convention used in other blocks (e.g., PhysRegFile spec).

---

### MINOR Issues

#### Mi1: Typo: "configration" → "configuration"

**Severity:** Minor
**Location:** §2.4: "CFUConfiguration(cfu_configration)"
**Fix:** Change to `cfu_configuration` or just `cfu_cfg`.

---

#### Mi2: Comment in code block incorrectly references LSQ

**Severity:** Minor
**Location:** §3.5 Completion, code comment: `// Notify IQ/LSQ via WriteBack (ADR 0009): set fu_complete_valid=1`
**Description:** The comment says "Notify IQ/LSQ" but ADR 0009 explicitly says completion does NOT go directly to IQ — it goes to WriteBack. The mention of "IQ" is leftover from pre-ADR-0009 thinking.
**Fix:** Change comment to: `// Send completion to WriteBack unit (ADR 0009): set fu_complete_valid=1`

---

#### Mi3: Seqnum squash match definition incomplete

**Severity:** Minor
**Location:** §3.6: "matches the squashed seqnum range"
**Description:**
The spec doesn't define what "matches the squashed seqnum range" means precisely. In gem5 O3, squash is defined by a `squash_seqnum` and a `squash_branch`: instructions younger than (i.e., seqnum > squash_seqnum after the branch) are squashed. The exact comparison (greater-than vs. equals) should be specified.
**Fix:** Add: "An FU is squashed if `squash_ifu_exc_valid && fu_op_seqnum[j] >= squash_ifu_exc_seqnum` (younger than or equal to the squashing branch), following the standard O3 seqnum ordering."

---

#### Mi4: Mem cluster FUs and their relationship to LSQ is unclear

**Severity:** Minor
**Location:** §2.2 cluster list, §6.5 Mem cluster
**Description:**
The Mem cluster has 2 FUs ("MemAGU0", "MemAGU1"? — they're not named). It's unclear what these FUs do:
- Do they execute the AGU (address generation) only, and then send the op to LSQ for the actual memory access?
- Do they execute full load/store ops including the memory access (which would overlap with LSQ functionality)?
- How does completion timing work for memory ops where latency is variable (cache hit vs. miss)?
- ADR 0006 says FUPool owns Phase B compute; for memory ops, Phase B = address generation? Or does it include waiting for memory?

**Fix:** Add a short note in §6.5 clarifying that Mem FUs perform address generation (Phase B compute) and then hand off to LSQ for data access, with completion signaling only after the LSQ returns data. Or clarify the alternative. Also name the 2 Mem FUs.

---

#### Mi5: Dispatch-to-FU token passing / tag protocol not defined

**Severity:** Minor
**Location:** §1.2, §3.2
**Description:**
When IQ selects an instruction for execution and sends `inst_execute_valid` to FUPool, and FUPool allocates an FU, how does IQ know which FU was allocated? Does IQ need to track FU index for any downstream purpose, or is the op fully owned by FUPool post-dispatch until completion? This matters for backpressure: if FUPool asserts `dispatch_valid_o=1` (busy) to IQ, does IQ buffer the op or does FUPool have an internal `fu_ops_queue` per cluster (mentioned in §1.2)?

**Fix:**
1. Confirm whether `fu_ops_queue` per cluster exists (it's mentioned in §1.2 but not defined in §2 Internal Data Structures).
2. If it exists, define its depth, behavior on full/empty, and interaction with backpressure.
3. Clarify whether IQ needs to know the allocated FU index or if FUPool fully owns ops post-dispatch (the latter is cleaner per ADR 0006/0008).

---

## 4. Summary Table

| ID | Severity | Description |
|---|---|---|
| C1 | Critical | Missing `fu_complete_result_data[MaxDestRegs]` interface (ADR 0009 violation) |
| C2 | Critical | Pipelined FU completion state is a single register; cannot handle back-to-back allocation |
| M1 | Major | Undefined helper functions `getFU_peek_next()`/`next_idx_after()` |
| M2 | Major | Squash eager-free timing incorrect (same-cycle combinational write to @update_ff state) |
| M3 | Major | Operand input arrayed port `fu_operand_data[MaxSrcRegs]` not defined at top level |
| M4 | Major | Per-cluster dispatch tables and op-latency/pipelined configuration missing |
| M5 | Major | @update_once vs @update_ff separation not marked throughout §3 |
| Mi1 | Minor | Typo: "configration" |
| Mi2 | Minor | Code comment incorrectly references "Notify IQ/LSQ" |
| Mi3 | Minor | Seqnum squash match comparison operator not defined |
| Mi4 | Minor | Mem cluster FU purpose and LSQ interaction unclear |
| Mi5 | Minor | Dispatch backpressure protocol / fu_ops_queue definition incomplete |

---

## 5. Recommended Priorities for Fixing

1. **Fix C1**: Add result data interface and internal storage — this unblocks WriteBack integration.
2. **Fix C2**: Redesign pipelined FU tracking with per-FU pipeline stages/shift-registers; this is the most invasive structural change.
3. **Fix M1, M3, M4**: Define missing interfaces, helpers, and FU configuration tables — these are spec completeness issues.
4. **Fix M2, M5**: Correct timing semantics and mark @update_once/@update_ff domains — essential for correct CL implementation.
5. **Fix Mi1–Mi5**: Cleanup items.

---

## 6. Positive Aspects

- Successfully implements the ADR 0008 clustered architecture with no capability matrix
- Clear separation of 5 clusters with named FU counts
- Phase B compute ownership (ADR 0006) is consistently reflected
- N+opLatency registered completion (ADR 0002) is well articulated in §4.2
- pyisa dispatch approach avoids hardcoding op mappings
- Clean removal of gem5 C++ artifacts (no capabilityList, FUPoolVec typedefs, circular queue template references)
- Good use of bitvectors for `fu_busy` which is hardware-friendly
- Cluster reference section (§6) provides a good starting point for configuration
