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
