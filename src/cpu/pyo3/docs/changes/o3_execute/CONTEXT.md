# O3 Execute CL Model — Review Resolution Context

Glossary of terms sharpened during the O3 execution-subsystem CL spec review resolution (7 blocks: Scoreboard, FUPool, IQ, PhysRegFile, MemDepUnit, IEW, LSQ).

## Language

### Bypass Decomposition

**Readiness-bypass**:
The Scoreboard's combinational `setReg` flips a readiness bit within the same cycle, enabling same-cycle wakeup→select. This is a small bit-array flip, physically realizable. Owned by the Scoreboard, NOT the PhysRegFile.
_Avoid_: write-bypass, forwarding

**Value-bypass**:
A combinational write→read path through the PhysRegFile SRAM macro. NOT supported (physically unrealistic for SRAM) and NOT needed — the dependent instruction reads the value next cycle, by which time the registered write has committed.
_Avoid_: forwarding, write-through

### Timing Conventions

**Phase C writeback**:
The CL convention of placing `rf_write` (PhysRegFile write) in Phase C (writeback), not Phase B (execute) as gem5 does. Functionally equivalent (value available next cycle either way) and more HW-friendly (consolidates regfile write-port usage to one phase). See ADR 0001.

**N+opLatency completion**:
FUPool's registered completion model: issue at cycle N, `fu_complete` fires at cycle N+opLatency. Deviates from gem5's event-scheduled N+opLatency-1 (a C++ artifact). See ADR 0002.

**Registered-select IQ model**:
The IQ's 2-cycle wakeup→issue hop: wakeup at cycle N (scoreboard bit flips), select at N+1, issue at N+1 or N+2. Parameterized by `IQ_WAKE_SELECT_CYCLES`.

### Violation Handshake

**Sticky+ack violation**:
The LSQ→IEW `lsq_store_violation` signal is held sticky until IEW asserts `violation_ack`. Deviates from gem5's atomic read+clear (one-shot) but is more HW-friendly (explicit handshake, no lost-signal race). See ADR 0003.

**Violation payload (seqnum + PC)**:
The violation signal carries both seqnum (for squash boundary) and PC (for StoreSet SSIT/LFST training). gem5 passes DynInst pointers (which implicitly carry both); CL/RTL must pass explicit fields.

### Memory Subsystem

**Unified retry**:
The CL model collapses gem5's 5 distinct memory replay/retry paths (Reschedule, Replay, Retry, Block, Defer-translation) into one mechanism with a failure-type field that selects the re-entry point. See ADR 0004.

**Full split (two-fragment)**:
The LSQ models gem5's `SplitDataRequest` mechanism: unaligned accesses spanning two cache lines or pages are split into two fragments, each translated separately, with partial-fault tracking. See ADR 0005.

### Scoreboard Shadow

**IQ regScoreboard shadow**:
The IQ maintains its own internal `regScoreboard` (a secondary bit-vector). It is NOT a mirror of the main Scoreboard — it is the IQ's own cache, initialized to 0 (all busy) at reset. The IQ relies on Rename's per-instruction `readySrcIdx[]` for initial readiness; its own shadow scoreboard only catches the Rename→IQ-insert race window (when a producer completes between Rename and IQ insertion). Matches gem5 C++ (`inst_queue.hh:527-533`, `inst_queue.cc:503-510, 1475`).
_Avoid_: "mirror of main Scoreboard", "broadcast from main Scoreboard"

### Round-2 Architectural Terms

**FUPool as compute core**:
FUPool owns Phase B compute (not just allocation + timing). Accepts operand data + opClass from ReadOperand, executes via pyisa dispatch table (opClass → execute function), produces arrayed result data at N+opLatency. FUPool owns Phase B only — Phase A (operand read) in ReadOperand, Phase C (writeback) in WriteBack. See ADR 0006.
_Avoid_: "FUPool is pure allocation", "IEW calls inst->execute()"

**IEW control/datapath split**:
IEW is the control plane (instruction lifecycle + pipeline control): Dispatch + IQ (+MemDepUnit) + IEW Control. Datapath blocks are siblings: ReadOperand, FUPool, LSQ, WriteBack. Shared resources are siblings: Scoreboard, PhysRegFile. All inside O3 Execution block. See ADR 0007.
_Avoid_: "IEW owns IQ/FUPool/LSQ as children" (gem5 C++ ownership model — rejected for CL)

**Separated IQ + FU clusters**:
5 per-type clusters (Int, Float, Branch, Vector, Mem), each with own IQ + dedicated FUs. Cross-queue age arbiter selects globally-oldest across all clusters for multi-issue. No `claimed[]` mask (clusters are independent). Major deviation from gem5's unified IQ + unified FUPool. See ADR 0008.
_Avoid_: "unified IQ", "capability matrix" (gem5 model — rejected for CL)

**Cross-queue age arbiter**:
Selects globally-oldest across all 5 cluster IQs up to IssueWidth per cycle. 5-way age compare (peek each cluster's oldest, select youngest seqNum). Replaces gem5's global `listOrder`.

**FUPool completion routing via WriteBack**:
FUPool→WriteBack (seqnum + result_data[MaxDestRegs]), WriteBack→IQ (seqnum for wakeDependents). Single output port from FUPool. WriteBack CAMs its in-flight table (small); IQ reuses existing dependency-graph CAM. See ADR 0009.
_Avoid_: "fu_complete goes to IQ directly" (gem5 model — rejected for CL)

**Arrayed result interface**:
FUPool's result output is arrayed: `fu_complete_result_data[MaxDestRegs]`, each with valid+data. Single-cycle writeback for all dests. Resolves multi-dest instructions (AMO, branch-with-link). pyisa execute returns a tuple/list of results.

**In-flight tracking**:
Per-instruction state (issued / executed / completed) owned by WriteBack (the sink/completion point). Producers (ReadOperand, FUPool, LSQ) signal issued/executed to WriteBack. IEW Control queries WriteBack for drain/squash status.

### Round-3 Terms

**wbOutstanding**:
IQ drain-detection counter tracking in-flight multi-cycle FU completions. Incremented at issue only for multi-cycle ops (`op_latency > 1`); decremented unconditionally at every multi-cycle completion (matching gem5 `inst_queue.cc:830`). Used in the drain check: `drained = dependGraph.empty() && instsToExecute.empty() && wbOutstanding == 0`. The WriteBack→IQ `wb_wake_seqnum` interface carries a `decr_wb_outstanding` bit so the IQ can decrement even for squashed entries whose CAM was cleared. See round-3 changes document.
_Avoid_: "wbOutstanding is a wakeup counter" (it is a drain counter, not a wakeup mechanism)

**Per-class WritePorts**:
PhysRegFile write ports are derived per-class: `WritePorts[class] = min(WritebackWidth, Σ IssueWidth_c for clusters writing to class)`. Cluster→class mapping: IntReg ← {Int, Branch, Mem}; FloatReg ← {Float, Mem}; VecReg ← {Vector, Mem}; CCReg ← {Int, Float} (0 for RISC-V); VecElem/VecPred ← {Vector}; Mat ← {Vector}. Replaces the round-2 uniform `WritePorts[*] = WritebackWidth`. WriteBack→PhysRegFile interface is per-class with a crossbar router. See ADR 0010.
_Avoid_: "uniform WritebackWidth for all classes", "single write-port count"

**iq_to_exec pipeline register**:
The registered bundle carrying issued instructions from the IQ to ReadOperand (gem5's `issueToExecQueue`, `iew.hh:322`, depth `issueToExecuteDelay`). IQ owns and writes the register at cycle N via `@update_once`; ReadOperand consumes `fromIQ[]` at cycle N+1 (Execute cycle). ReadOperand no longer owns this register. The `CallerIfcCL` issue interface on IQ pushes the bundle; ReadOperand's `fromIQ[]` is the registered output. See ADR 0011.
_Avoid_: "ReadOperand owns iq_to_exec", "wire-based issue interface"

**Pure compute model**:
All FU operations use pyisa's pure `compute(operands)` method — no `ExecContext`, no `DynInst` passed on the `fu_operand` interface. 9 of 10 monolithic-fallback categories (CSR, FENCE, ZCMP_MV, PSEUDO_OP, VSETVL, AMO, LR/SC, ZCMP_STACK, VEC_*) are pure-able with side effects handled in existing blocks (LSQ for memory, WriteBack for multi-reg WB). SYSTEM_PRIV (ECALL/MRET/SRET/WFI/trap) traps at Commit via a trap-detect bit carried on the completion interface. See ADR 0012.
_Avoid_: "execute(xc) for CSR/AMO/...", "DynInst on fu_operand"

**failure_type in dcache_resp**:
The LSQ's `dcache_resp` CalleeIfcCL carries a 2-bit `failure_type ∈ {None, Retry, Block}` field. `Retry` = port contention / transient NAK; `Block` = cache globally blocked. The D-Cache model populates the field; the LSQ classifies on it directly instead of reading the global `state_cacheBlocked` register. Refines ADR 0004's "failure-type field" concept to a per-response field.

**TLBI controller**:
A peer block (to be specified) that drives `tlbi_inv` (CalleeIfcCL → LSQ) to invalidate stale translations and consumes `tlbi_sync_comp` (CallerIfcCL from LSQ) as a sync barrier. The LSQ sets `has_stale_translation=1` on entries in the invalidated range and re-translates them. Full integration in the baseline CL model — not deferred. See ADR 0013.
