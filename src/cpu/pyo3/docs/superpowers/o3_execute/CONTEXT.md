# O3 Execute CL Model — Review Resolution Context

Glossary of terms sharpened during the O3 execution-subsystem CL spec review resolution (7 blocks: Scoreboard, FUPool, IQ, PhysRegFile, MemDepUnit, IEW, LSQ). Updated 2026-07-09 with WriteBack gap analysis findings.

## Language

### Bypass Decomposition

**Readiness-bypass**:
The Scoreboard's combinational `setReg` flips a readiness bit within the same cycle, enabling same-cycle wakeup→select. This is a small bit-array flip, physically realizable. Owned by the Scoreboard, NOT the PhysRegFile.
_Avoid_: write-bypass, forwarding

**Value-bypass (PhysRegFile SRAM)**:
A combinational write→read path through the PhysRegFile SRAM macro. NOT supported (physically unrealistic for SRAM). The dependent instruction reads the value next cycle, by which time the registered write has committed.
_Avoid_: forwarding, write-through

**WriteBack→ReadOperand value-bypass (pending-write CAM)**:
A small CAM at WriteBack over its `state_completion_buf` (pending-write buffer), queried by ReadOperand before reading the PhysRegFile. If the producing instruction's completion is in WriteBack's pending buffer (not yet committed to PhysRegFile), ReadOperand uses the bypassed value. Required by ADR 0033's FU/LSQ-owned `sb_setReg` timing: FU/LSQ fires `sb_setReg` at cycle N (Scoreboard ready at N), consumer issues at N+1, but WriteBack's `rf_write` commits at N+1 and is visible only at N+2. Without the bypass, the consumer at N+1 reads stale PhysRegFile data. The bypass CAM is a standard hardware O3 design pattern — it is NOT the same as the PhysRegFile SRAM value-bypass (rejected above); the CAM is a separate structure at WriteBack, not a combinational path through the PhysRegFile macro.
_Avoid_: "PhysRegFile SRAM bypass", "combinational write→read through regfile macro"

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

**Violation payload (seqnum + PC + identity anchors)**:
The violation signal carries the **invalidated load's** seqnum and PC (PC for StoreSet SSIT/LFST training), plus `load_rob_idx` (the `rob_find` identity anchor, P1/P7) and `load_sre_id` (the load's SRE epoch, so Commit's SRE cancel test works for this origin — ADR 0042). gem5 passes DynInst pointers (which implicitly carry all of this); CL/RTL must pass explicit fields.
_Avoid_: "violation carries store_seq/store_pc as the squash target" (the younger load is the target), "no sre_id on the violation path" (a missing id hard-errors at Commit)

### Memory Subsystem

**Unified retry**:
The CL model collapses gem5's 5 distinct memory replay/retry paths (Reschedule, Replay, Retry, Block, Defer-translation) into one mechanism with a failure-type field that selects the re-entry point. See ADR 0004.

**Full split (two-fragment)**:
The LSQ models gem5's `SplitDataRequest` mechanism: unaligned accesses spanning two cache lines or pages are split into two fragments, each translated separately, with partial-fault tracking. See ADR 0005.

### Translation & MMU (2026-08-14)

**MMU outside the core**:
The MMU (page-table walker) is NOT part of the core. The core emits per-request, self-contained translation context on the DTLB request; the TB (testbench) emulates the MMU behavior (Sv39 3-level walk + two-stage walk). Core scope is interface-only. See ADR 0039.
_Avoid_: "in-core walker", "core caches translations"

**Per-request VM context**:
The D-side request carries the full translation context per access (size, cur_priv, MPRV/MPP, SUM/MXR, v, force_virt, satp, vsatp, hgatp, HADE) so the MMU is stateless and derives the regime itself. No reprogram events; sfence.vma/hfence are no-ops (the next request sees a mapping change). See ADR 0039.
_Avoid_: "MMU caches CSRs", "reprogram port"

**Fault descriptor**:
The DTLB response's bare `fault:int` is replaced by a descriptor extending `FaultInfo`: fault_code (mcause), fault_addr (mtval), fault_addr2 (mtval2), fault_inst (htinst/mtinst). Flows through set_phys_addr → LSQExecuteRespBundle → FaultInfo → ROB → Commit → cpu_trap. See ADR 0039.
_Avoid_: "fault is just an int", "mtval always 0"

**Store translation-fault trap (F2)**:
A store whose translation faults now fires a fault-carrying `lsq_execute_resp` (mirroring the LQ `fault_complete` path) so the ROB traps — previously the SQ marked the faulted store committed and dropped the fault silently. See ADR 0039.

**Two-stage translation (force_virt)**:
hlv/hsv and V-mode accesses carry `force_virt` (a decode-derived per-instruction attr for funct7 0x30–0x37). The TB walker then does VS-stage (vsatp, GVA→GPA) then G-stage (hgatp, GPA→SPA), each VS PTE fetch itself through G-stage. VS-fail → guest-page-fault mtval2=0; G-fail → mtval2=PTE-GPA>>2. Svadu gates A/D writeback on HADE (menvcfg/henvcfg bit 61). See ADR 0039.
_Avoid_: "single-stage only", "hlv as plain load"

### Scoreboard Shadow

**IQ regScoreboard shadow**:
The IQ maintains its own internal `regScoreboard` (a secondary bit-vector). It is NOT a mirror of the main Scoreboard — it is the IQ's own cache, initialized to 0 (all busy) at reset. The IQ relies on Rename's per-instruction `readySrcIdx[]` for initial readiness; its own shadow scoreboard only catches the Rename→IQ-insert race window (when a producer completes between Rename and IQ insertion). Matches gem5 C++ (`inst_queue.hh:527-533`, `inst_queue.cc:503-510, 1475`).
_Avoid_: "mirror of main Scoreboard", "broadcast from main Scoreboard"

**sb_reset_valid interface (2026-07-09 grilling)**:
The Scoreboard's explicit reset pulse (Spec §1.3, §3.6 — "CPU control pulse; combines with s.reset") is modeled as a CalleeIfcCL (like `ic_squash`), NOT a Wire input port. Parent calls `s.scoreboard.sb_reset_valid()` to pulse; @update_ff commits pending to state and deasserts after the pulse. Consistent with how all other control signals (ic_squash, nonSpecInstReady, fence_complete) are modeled in the CL model.
_Avoid_: "Wire input for sb_reset_valid", "plain int with <<="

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

**Cross-queue age arbiter (eliminated)**:
Not needed. Each of the 5 per-cluster IQs has its own N×N age matrix and independently selects the oldest ready instruction within its queue. No global cross-queue age comparison. (2026-07-09 grilling)

**FUPool completion routing via WriteBack**:
FUPool→WriteBack (result_data[MaxDestRegs] + WBInfo), WriteBack→IQ (`wb_wake_destreg` carrying `dest_phys_reg_flat_indices[] + decr_wb_outstanding`). Single output port from FUPool. IQ uses direct-indexed `dependGraph[flatIndex]` — no CAM. See ADR 0009.
_Avoid_: "fu_complete goes to IQ directly" (gem5 model — rejected for CL)

**Arrayed result interface**:
FUPool's result output is arrayed: `fu_complete_result_data[MaxDestRegs]`, each with valid+data. Single-cycle writeback for all dests. Resolves multi-dest instructions (AMO, branch-with-link). pyisa execute returns a tuple/list of results.

**In-flight tracking (no-CAM)**:
WriteBack is the sink/completion point for in-flight instructions, but does NOT own a per-instruction CAM table. Per-instruction metadata (dest_phys_reg, op_latency, branch info, fault info) is carried on the completion interface via the WBInfo bundle — extracted from the Instruction object by ReadOperand at Phase A, forwarded by FUPool/LSQ on fu_complete/lsq_execute_resp. WriteBack tracks only a per-thread in-flight count (state_in_flight_count[tid]) for drain detection; squash is detected at completion time by comparing seqnum against state_squash_boundary[tid]. Producers signal completion (with WBInfo) and issued (ro_inst_issued — counter increment only, carries {seqnum, tid}); short-circuit cases (pre-exec fault / predicate-false) use a separate direct_complete signal from ReadOperand. IEW Control queries WriteBack for drain status (counter == 0 && pending_wb_queue.empty()). Eliminates the 80-entry CAM described in WriteBack spec §2.1 — all 9 CAM purposes (match-to-dest, lifecycle, op_latency carry, branch metadata, fault forwarding, pinned_writes_remaining, squash handling, drain detection, writeback filter) are avoidable via interface enrichment + counter.
_Avoid_: "in-flight CAM table", "per-instruction state in WriteBack", "CAM walk for drain detection", "CAM key = seqnum"

### WriteBack/ReadOperand Debt Pay-Down (Grilling Session 2026-07-08)

**D1 simplified — phys_reg from Instruction object (2026-07-08 grilling)**:
The DEBT_PAYDOWN_PLAN originally proposed adding `phys_src_regs` + `phys_dest_regs` as new arguments on the `fromIQ[]` interface. Investigation confirmed that Rename writes `inst.phys_src_reg[s]` and `inst.phys_dest_reg[d]` onto the Instruction object at dispatch, and the IQ uses these same fields internally (dependGraph, wakeDependents). The Instruction object reference already flows through `fromIQ[]` to ReadOperand. **Simplified fix:** ReadOperand reads `inst.phys_src_reg[s]` and `inst.phys_dest_reg[d]` directly from the object. No new `fromIQ[]` arguments needed. The D1 interface extension in DEBT_PAYDOWN_PLAN is superseded by this simpler approach.
_Avoid_: "new fromIQ arguments", "phys_src_regs wire", "phys_dest_regs wire", "inst.get_dest_phys_reg(d)" (mock-only pattern)

**D3/D4 combined — FUPool try/except removal + _build_operands extension (2026-07-08 grilling)**:
D4 scoped to ~18 non-Mem categories (LSU_* removed — they route to LSQ, not FUPool). CSR/System categories follow existing IQ spec cluster assignment: CSR_*/VSETVL/FENCE → Int cluster; SYSTEM_PRIV → Branch cluster. D3 removes both the outer `try/except Exception` (line 444) and the inner `try/except ImportError` in `_build_operands` (line 503). With D4 complete, all categories produce valid Operands dataclasses — unhandled paths should fail hard, not silently mask errors. Imports moved to module level (not inside function).
_Avoid_: "try/except in FUPool compute path", "fault_type=0xFF for compute errors", "ImportError catch in _build_operands"

**ADR 0027 — STA/STD store decomposition (2026-07-10 grilling — COMPLETING NOW)**:
Stores are ALWAYS decomposed into STA (address calc via AddressCalcFU) + STD (data delivery to LSQ directly) micro-ops, separate IQ entries, independent issue. No `SplitStoreMicroOps` parameter — STA/STD is the only path (legacy unified `execute_store` removed per 2026-07-10 grilling). Primary benefit: store PA enters LSQ forwarding CAM early, before data is ready. **SQ FSM (single unified path):** `idle → waiting_addr (STA: vaddr+DTLB) → translated (PA valid) → waiting_data (violation scan done, data not yet present) → executed (STD: data arrives, dependents_broadcast + store_executed fire) → committed`. **Dynamic dependency at waiting_data:** When forward_query matches a `waiting_data` store (PA valid, data absent), the SQ sets `dependents[lq_idx]=True` and signals LQ via `found_waiting_data` result field; LQ increments `pending_producers` and stalls. When STD arrives → `executed` → existing C3 `dependents_broadcast` fires → LQ unstalls → re-runs forward_query → finds data. Reuses C3 infrastructure exactly (execute-time registration instead of dispatch-time). Violation scan fires at PA-available (translated→waiting_data); dependents_broadcast + issue_store fire at data-available (waiting_data→executed). See adr/0027-sta-std-store-decomposition.md.
_Avoid_: "SplitStoreMicroOps parameter", "execute_store unified interface", "store_uop=None", "skip waiting_data in forward_query", "forward data=0 for waiting_data store"

**WBInfo bundle (minimal)**:
A structured data bundle carrying ONLY the decode-scope fields WriteBack needs that are NOT already on FUCompleteBundle: {tid, dest_phys_reg[MaxDestRegs], flags, csr_num, csr_write_valid}. Extracted from the Instruction object by ReadOperand at Phase A. Carried alongside the Instruction object on fu_operand/lsq_execute_req. FUPool latches WBInfo at compute-latch and forwards it on fu_complete alongside result_data; LSQ forwards WBInfo on lsq_execute_resp. WriteBack receives WBInfo on completions — no Instruction object dependency, no CAM lookup needed to recover dest_phys_reg. Fields NOT in WBInfo (already on FUCompleteBundle or eliminated): seqnum, dest_count, inst_list_idx (on FUCompleteBundle); op_latency (replaced by decr_wb_outstanding bit on each completion — computed by FUPool at completion as `op_latency > 1`; LSQ and direct_complete always set it to 0); initial_pinned (eliminated per ADR 0006 D6 single-cycle multi-dest writeback). direct_complete bundle carries WBInfo + {seqnum, dest_count, inst_list_idx, result_data, decr_wb_outstanding=0} since it bypasses FUCompleteBundle.
_Avoid_: "Instruction object in WriteBack", "CAM lookup for dest_phys_reg", "re-read decode info at completion", "op_latency in WBInfo"

**direct_complete (short-circuit completion)**:
A CallerIfcCL from ReadOperand to WriteBack for instructions that short-circuit before Phase B compute: pre-execution faults (detected at operand read) and predicate-false instructions. Carries {seqnum, tid, result_data, WBInfo}. WriteBack processes it identically to fu_complete (writes PhysRegFile, sets Scoreboard, wakes IQ). Avoids sending these instructions through FUPool's compute pipeline. ro_inst_issued is still called (counter increment) so drain detection stays accurate. **2026-07-09: WriteBack's CalleeIfcCL consumer is MISSING — tracked as WB-G1 in DEBT_PAYDOWN_PLAN.**
_Avoid_: "short-circuit goes through FUPool", "skip ro_inst_issued for short-circuit"

**ro_inst_executed (eliminated per ADR 0025)**:
Explicitly removed by ADR 0025 (§"9-Purpose Avoidability Analysis", purpose #2). Not a gap — completion arrival IS the executed signal. The LSQ controls when `lsq_execute_resp` fires (strictly-ordered loads wait for commit-head), the FUPool fires `fu_complete` only when compute is done. No separate "executed" tracking is needed.
_Avoid_: "ro_inst_executed missing from WriteBack" (it's intentional), "writeback filter", "!isExecuted entry retained in queue"

**Pending WB queue (no-CAM, pop-time squash)**:
Bounded FIFO queue (depth `WritebackWidth × 2`) decoupling completion arrival (write side) from Phase C processing (read side). Queue element = completion bundle (FUCompleteBundle/lsq_execute_resp/direct_complete + WBInfo + decr_wb_outstanding bit). Unified queue (all completion types in one FIFO). Squash handling: push ALL completions (including squashed); on `ic_squash` arrival, just update `state_squash_boundary[tid]` (O(1), NO queue walk); at pop time (Phase C), check `seqnum > state_squash_boundary[tid]` — if squashed, skip rf_write/sb_setReg but STILL call `wb_wake_seqnum` (wakeup chain). Deviates from spec §2.2/§3.7 which stores `isSquashed`/`squashed_from_fu` per entry and "clears entries" on ic_squash — the no-CAM design filters at pop, not clears at push. Conservative queue sizing absorbs squashed entries occupying slots until popped.
**Boundary clearing (2026-07-09 grilling):** `state_squash_boundary[tid]` is auto-cleared to 0 when `state_in_flight_count[tid] == 0` AND the pending WB queue is empty for that tid. Reuses existing drain detection — no new Commit→WriteBack signal needed. Self-timed: the boundary stays active exactly until all in-flight completions (including squashed ones) have drained through Phase C. After clearing, new completions from the redirected PC (with higher seqnums) are correctly treated as not-squashed. **Backpressure strategy (2026-07-09):** FUPool side uses IQ `wbOutstanding` counter (sufficient — IQ controls issue rate). LSQ side uses `rdy()` deassert on `lsq_execute_resp` (IQ cannot predict LSQ completion burst). Currently missing — tracked as WB-G2.
_Avoid_: "queue walk on ic_squash", "isSquashed field in queue element", "squashed_from_fu field", "clear entries at push time"

**ro_inst_issued (stripped to tid only — 2026-07-09)**:
A CalleeIfcCL from ReadOperand → WriteBack that increments `state_in_flight_count[tid]`. Per ADR 0025, carries ONLY `tid` — the `seqnum` and `flags` fields are vestiges of the CAM-based design (no in-flight table to key, no writeback filter to route). The minimal signal is just the thread ID (or a bare pulse for default `MaxThreads=1`).
_Avoid_: "ro_inst_issued_seqnum", "ro_inst_issued_flags", "in-flight table entry creation"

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
A peer block (`TlbiControllerCL` — implementing 2026-07-10 grilling) that receives TLBI requests from Commit (SFENCE.VMA detection), broadcasts `tlbi_inv` (CalleeIfcCL → LSQ) to invalidate stale translations, and consumes `tlbi_sync_comp` (CallerIfcCL from LSQ) as a sync barrier before signaling completion to Commit. The LSQ sets `has_stale_translation=1` on entries for the target thread and re-translates them (full flush — no addr-range filtering per project constraints). Full integration in the baseline CL model — not deferred. See ADR 0013.
_Avoid_: "Commit drives LSQ tlbi_inv directly", "TLBI controller deferred", "addr-range filter for TLBI"

### IQ Architecture (2026-07-09 Grilling)

**Combined IQ entry (ADR 0028)**:
Each IQ entry IS the instList entry — no separate data structures. The entry holds: `{inst (Instruction object), tid, phys_src_reg[], phys_dest_reg[], src_ready[], dependents_bitvector}`. At dispatch, the Instruction object is stored in the entry. At issue, the object reference is passed to ReadOperand on the IQIssueReq bundle and the IQ entry is deallocated immediately — no lifecycle tracking after issue. Eliminates: `fu_or_lsq_done_idx`, `instList` as separate array, `inst_list_idx` on issue bundle, seqnum CAM. See ADR 0028.
_Avoid_: "instList separate from IQ entry", "fu_or_lsq_done_idx", "inst_list_idx in issue bundle"

**Per-queue age arbiter (no cross-queue)**:
Each of the 5 per-cluster IQs independently selects the oldest ready instruction within its own queue using its own N×N age matrix. No global cross-queue age comparison needed.
_Avoid_: "cross-queue age arbiter", "5-way compare", "global listOrder"

**Direct-indexed wakeup (no CAM)**:
`wb_wake_destreg(dest_phys_reg_flat_indices[], decr_wb_outstanding)` from WriteBack. IQ iterates `dest_phys_reg_flat_indices[]`, does `dependGraph[flatIndex]` O(1) lookup to find all dependents, marks them source-ready. No seqnum CAM, no associative search. WriteBack knows dest regs from WBInfo (ReadOperand extracted them from the Instruction object at Phase A).
_Avoid_: "IQ CAM", "associative wakeup search", "seqnum CAM"

**N×N age matrix (per-cluster)**:
Per-cluster N×N age matrix for arbitration. Each cluster IQ has its own matrix. The matrix is updated at allocation (newest entry sets its row younger than all existing). No seqnum-based age comparison.
_Avoid_: "seqnum compare for age", "global age matrix"

**Lazy squash (issue-time detection)**:
On squash from IEWControl, IQ stores `squash_boundary[tid]` (per-thread). Does NOT walk entries or clear dependGraph. At issue time: reads `inst.tid` + `inst.seqNum` from the Instruction object in the IQ entry, compares against `squash_boundary[tid]`. If squashed, sets `squashed=true` on the IQIssueReq. Entry deallocated normally at issue — no CAM cleanup, no entry walk. **Capacity safety (2026-07-09 grilling):** The squashed-bypass wakeup chain ensures all squashed entries eventually drain — a squashed producer still fires `fu_complete(squashed=True)` → WriteBack still calls `wb_wake_destreg` → dependent is woken → selected → freed. Multi-hop chains unwind over a few cycles (one FU latency per hop). No eager-free or force-ready walk needed. Must be verified by a test exercising a multi-hop squashed dependency chain (producer + dependent both squashed, dependent's sources unready at squash time).
_Avoid_: "squash walks IQ entries", "squash clears dependGraph", "eager free on squash", "force-ready squashed entries"

**Squashed bypass**:
Squashed instructions are issued with `squashed=true`. FUPool skips `compute()` but still sends `fu_complete(squashed=true)` → WriteBack. WriteBack skips PhysRegFile/Scoreboard/CSR but still sends `wb_wake_destreg`. Dependents are woken (they may also be squashed), wbOutstanding decremented if multi-cycle. IQ entry already freed at issue — no back-callback needed.
_Avoid_: "skip wakeDependents for squashed", "skip wb_wake for squashed"

### IQ Round 8 Decisions (Grilling 2026-07-09)

**Per-cluster IQ sizing**:
5 separate params: `IQSize_Int`, `IQSize_Float`, `IQSize_Branch`, `IQSize_Vector`, `IQSize_Mem`. Defaults derived from `IQSize=64` with typical ratios. Each cluster's N×N age matrix scales with its own size.

**Per-cluster execution resources (future)**:
ReadOperand must also be decomposed into 5 per-cluster instances. FUPoolCL and ReadOperandCL are sibling blocks to IQ (not sub-components). IQ calls FUPool's `getUnit_<cluster>` for FU allocation and issues to ReadOperand[cluster]. Scope: deferred to future rounds (ReadOperand decomposition).

**Multiple issues per cluster per cycle**:
Each cluster IQ can issue up to `cfg_issue_width` instructions per cycle. The N×N age matrix selects the oldest N ready instructions. Multiple `IQIssueReq` bundles sent to ReadOperand per cycle.

**MemIQ STA/STD/LDA splitting (ADR 0027)**:
At dispatch, MemIQ receives a store instruction and internally creates STA + STD entries (same seqnum, different micro-op types). Each issues independently. STA/LDA compute eff_addr via Mem FUPool's AddressCalcFU. STD delivers data to LSQ. Loads produce LDA for address calc.
_Avoid_: "Rename pre-splits memory ops", "MemIQ sees unified store"

**Cluster routing (op_class → cluster)**:
Dispatch sends `IQDispatchReq` to IQ parent. Parent routes to cluster IQ by `op_class`. Canonical mapping: `params.py O3Params.get_cluster_for_opclass()` — IntAluOp/IntMultOp/IntDivOp → IntIQ; CondBranchOp/DirectBranchOp → BranchIQ (ADR 0031); Float*Op → FloatIQ; SimdAddOp → VectorIQ; MemReadOp/MemWriteOp/FloatMem*Op/LSU_* → MemIQ; No_OpClass → NoNeedFU(-1). **Note (2026-07-13):** The IQ parent's `_ROUTE_PREFIXES` table uses category strings (INT_ALU, BRANCH, etc.) for prefix matching, but Dispatch currently passes `""` due to a key-mismatch bug between Rename's `"ri_inst_op_class"` and Dispatch's `"op_class"` — all instructions default-route to IntIQ until fixed.

**IQ parent ⇔ siblings**:
IQCL parent composes 5 sub-IQ clusters. Sibling blocks: FUPoolCL (5 sub-clusters, instantiated separately), ReadOperandCL (single, future per-cluster decomposition), LSQParentCL. IQCL wires `wb_wake_destreg` CalleeIfcCL (broadcast to all 5 clusters for dependGraph wakeup) and `iq_issue` CallerIfcCL (aggregated issue to ReadOperand).

### ReadOperand/FUPool Decomposition (Grilling 2026-07-09)

**FUPool stays unified**:
FUPoolCL already has 5 internal sub-clusters with per-cluster `getUnit_<cluster>` methods. No file-level decomposition needed. FUPool remains a sibling block to IQ/ReadOperand.

**ReadOperand → 5 per-cluster instances (Round 8b)**:
Base `ReadOperandBaseCL` with shared logic (read PhysRegFile, build operands, handoff to FUPool). 5 subclasses: `ReadOperandIntCL`, `ReadOperandFloatCL`, `ReadOperandBranchCL`, `ReadOperandVectorCL`, `ReadOperandMemCL`. Mem subclass has special STA/LDA/STD routing per `uop_type` enum on `IQIssueReq`.

**Mem routing (B: independent paths)**:
ReadOperand sends STA/LDA to Mem FUPool's AddressCalcFU. FUPool directly sends `fu_complete` with eff_addr to WriteBack. LSQ independently receives store/load execute requests. No eff_addr callback from FUPool back to ReadOperand.

**`IQIssueReq.uop_type`**:
Added `uop_type: MemUopType | None` enum field (`NONE`, `STA`, `STD`, `LDA`). MemIQ sets it during STA/STD/LDA splitting. ReadOperandMemCL uses it for routing decisions.

**IEW parent wiring (Round 8c)**:
Compose IQCL parent + 5 ReadOperand instances + FUPoolCL + LSQParentCL. Wire per-cluster issue → operand read → compute/mem access pipeline.

**Round split**:
- Round 8: IQ (5 clusters + parent) ✅ Done
- Round 8b: ReadOperand decomposition (5 classes from base)
- Round 8c: IEW parent wiring (compose all siblings)
- Round 9: Dispatch (per-thread FIFO + FSM, round-robin interleaving)
- Round 10: IEWControl — MERGED into IEWCL (only 4 functions remain after ADR 0020/0024)
- Round 11: IEW parent stub → FULL — IEWCL composes all 8 sibling blocks + merged IEWControl logic (ic_squash fan-out, drain query, backward bus)
_Avoid_: "unified ReadOperand", "FUPool file-level decomposition", "eff_addr callback to ReadOperand"

### FUPool Round 3 (Grilling Session 2026-07-05)

**Fault vs Trap (refined)**:
Operand-dependent faults (misaligned EA, divide-by-zero, illegal SRET from U-mode) are detected by pyisa `compute()` and returned as `fault_detect: bool` + `fault_type: int` in the Result dataclass. Unconditional traps (ECALL/MRET/SRET/WFI) are NOT detected by `compute()` — the trap TYPE comes from `op_class` (read by Commit directly from the Instruction object, NOT a Bits wire on `fu_complete`). The prior ADR 0012 `trap_detect`/`trap_type`/`trap_cause` fields are REMOVED from `ExtractedResult` and `SystemPrivResult` (pyisa ADR 0002 refinement). Illegal SRET from U-mode is classified as a `fault_detect` with a new `fault_type` value (FAULT_ILLEGAL_SRET), NOT a trap.
_Avoid_: "trap_detect on fu_complete", "trap_detect in ExtractedResult", "SystemPrivResult.trap_detect"

**FUPool computes mispredict**:
pyisa `compute()` returns `branch_taken: bool` and `new_npc: int` in `BranchResult` (pure compute, no prediction access). FUPool's Branch cluster reads the predicted target/taken from the Instruction object metadata (set by BPU at Fetch/Decode) and compares actual vs. predicted to set `branch_mispredict`. This keeps `compute()` pure (no prediction metadata in Operands) and puts the comparison in the FU (spec §3.2).
_Avoid_: "compute() returns branch_mispredict", "prediction in Operands dataclass"

**Single VecBits per dest (no LMUL>1)**:
Each vector instruction produces a single `vec_result: VecBits` (VLEN-wide) written to a single physical vector register (`dest_vals[0] = vec_result.value`). LMUL > 1 (architectural vector register group spanning multiple physical registers) is NOT supported in the CL model — it would require either decoder-level micro-op splitting or a list-of-VecBits Result type. Documented as a known limitation. Sufficient for the default VLEN=128 config where most ops are LMUL=1. A separate requirements file for LMUL uop splitting is deferred to a future round.
_Avoid_: "LMUL>1 in FUPool CL", "list-of-VecBits Result"

**Fully pipelined FUs (no busy gate)**:
All FUs are modeled as fully pipelined: every FU is a shift-register of depth `opLatency`, can accept a new op every cycle, and completes `opLatency` cycles after compute-latch. There is no `unitBusy` gate on the FU datapath — a non-pipelined FU (like IntDiv) is treated as pipelined (can accept a new divide every cycle). This is a CL modeling simplification; real hardware would gate non-pipelined FUs. The `getUnit` allocator uses `in_flight < pipeline_depth` as the free condition (allows up to `opLatency` ops in flight per FU, one per stage).
_Avoid_: "non-pipelined down-counter", "unitBusy gate on FU datapath", "one op per FU"

**Completion overflow FIFO in WriteBack (not FUPool)**:
FUPool fires all completions per cycle (up to NumFUs_c per cluster) without internal buffering. WriteBack owns the completion overflow buffer (absorbs burst completions exceeding `WritebackWidth` per cycle, drains at `WritebackWidth` per cycle). This keeps FUPool focused on computation and pushes bandwidth management to WriteBack. The IQ's `wbOutstanding` counter prevents WriteBack buffer overflow by limiting in-flight multi-cycle completions. This decision supersedes the spec §1.2 note "overflow completions are buffered internally" — the buffer is in WriteBack, not FUPool.
_Avoid_: "completion FIFO in FUPool", "FUPool stalls shift-register on overflow"

**Instruction object via ReadOperand dereference**:
The IQ has a unified instList (per-cluster) storing Instruction objects. The `instList_idx` is carried as a Bits wire on `fu_operand`. ReadOperand dereferences the instList_idx (via `IQ.get_inst(instList_idx)` CalleeIfcCL or shared list access) and passes the Instruction object itself to FUPool via the `fu_operand` CalleeIfcCL method argument (Python object reference). FUPool stores the object reference and calls `inst.compute(operands)` directly. This keeps FUPool decoupled from the IQ (no back-reference needed). The Instruction object carries decode-scope metadata + the `compute()` method.
_Avoid_: "FUPool calls IQ.get_inst()", "instList_idx serialized to Bits in FUPool"

**Lazy squash in FUPool (no eager-free)**:
FUPool does NOT implement eager-free squash (no `squash_match`, no `squash()` CalleeIfcCL, no `ic_squash` input, no per-stage seqnum comparison in @update_ff). Squashed instructions carry the `squashed=true` flag from compute-latch through the shift-register to `fu_complete_squashed`. WriteBack filters squashed completions (skips PhysRegFile write, still calls wakeDependents). This is the lazy squash approach — simpler FUPool but wasted computation and WriteBack traffic for squashed instructions. The IQ's lazy squash check (issue-time) already set `squashed=true` at compute-latch.
_Avoid_: "ic_squash input to FUPool", "eager-free FU pipeline", "squash_match"

### LSQ Round 7 (Grilling Session 2026-07-05)

**Physical-address dependency checking**:
The LSQ performs ALL load-store dependency checking (store-to-load forwarding CAM and memory-ordering violation CAM) using PHYSICAL addresses, obtained AFTER DTLB translation completes. The `eff_addr_valid` bit gates participation — no entry enters any CAM/violation scan until `phys_addr` is valid. This is a deliberate deviation from gem5's C++ which uses virtual addresses (`effAddr = getVaddr()`) — a simulation simplification that works only because gem5 does not model virtual-address aliasing. A hardware implementation using virtual addresses for forwarding would produce incorrect results under aliasing (two different VAs mapping to the same PA).
_Avoid_: "virtual-address forwarding", "effAddr for CAM comparison", "pre-translation dependency check"

**VIPT speculative L1 load (parallel DTLB + L1 probe)**:
The LSQ sends a speculative L1 D-Cache probe using the VIRTUAL address (virtually-indexed) IN PARALLEL with the DTLB translation request. The L1 is physically-tagged (VIPT): the L1 tag comparison needs the PA, which arrives from the DTLB the next cycle (on hit) or after a page walk (on miss). If the DTLB hits in 1 cycle: PA is sent to the L1 for tag comparison → L1 hit returns data (load latency = DTLB_CYCLES, L1 access overlapped with translation); L1 miss → second PA-based request to L2 (can refill L1). If the DTLB misses: the speculative L1 probe fails (no PA for tag comparison), and the LSQ re-issues the load to L1 with PA after the TLB returns. Two separate D-Cache interfaces: `dcache_va_probe` (VA + late PA for tag, no refill) and `dcache_pa_req` (PA, can refill, can bypass L1 if va_probe already returned miss).
_Avoid_: "sequential DTLB then L1", "virtual-address tag check", "single D-Cache interface for speculative + normal"

**LSQ 3-component decomposition**:
The LSQ is decomposed into 3 PyMTL3 Components with bidirectional CalleeIfcCL for cross-component scans: (1) **DTLBProbeCL** — DTLB translation + VIPT speculative L1 probe (self-contained, manages in-flight translations and L1 va_probe/pa_req); (2) **SQStoreCL** — SQ entries + forwarding CAM (CalleeIfcCL `forward_query` called by LQ) + store buffer + commit-writeback + violation trigger (CallerIfcCL `violation_check` calls LQ); (3) **LQCoreCL** — LQ entries + D-Cache response + violation detector (CalleeIfcCL `violation_check` called by SQ) + forwarding trigger (CallerIfcCL `forward_query` calls SQ). Internal arbitration in LQ/SQ selects which entry gets to call the cross-component interface when multiple entries contend. The bidirectional CalleeIfcCL calls are combinational (same cycle). Parent LSQ wires the 3 components + manages LQ/SQ allocation.
_Avoid_: "single LSQ component", "forwarding CAM in LQ", "violation detector in SQ"

**Load-on-load violation**:
A memory-ordering violation where an older load completes AFTER a younger load to the same address, and a snoop/invalidation from another hart modified the cache line between the two loads. The older load returns stale data while the younger load returns fresh data. Detected by scanning younger LQ entries when a load completes: if a younger load to the same address already completed and the cache line was snoop-marked, a violation is signaled. Gated by `LSQCheckLoads` parameter (default True). Relevant for RVWMO (RISC-V Weak Memory Ordering).
_Avoid_: "store-load violation for loads", "load ordering by program order"

**CBO-as-store (cache maintenance operation)**:
Cache maintenance operations (CBO.ZERO, CBO.CLEAN, CBO.FLUSH) are treated as stores in the LSQ: they allocate an SQ entry, write to the D-Cache at commit, and participate in the store writeback pipeline. They differ from regular stores in that they (1) are excluded from the forwarding CAM (no data to forward), (2) carry a `cbo_type` flag on the `dcache_store_write` interface so the D-Cache can distinguish CLEAN/FLUSH/ZERO, (3) do not trigger violation scans. The SQ entry carries a `cache_maintenance` flag to distinguish them from regular stores.
_Avoid_: "CBO as load", "CBO bypasses SQ"

**FENCE predecessor/successor ordering**:
FENCE instructions in the LSQ are treated as barriers that must wait for all older loads/stores of matching types (predecessor set) to complete before allowing younger loads/stores of matching types (successor set) to execute. The FENCE predecessor/successor sets are decoded from the instruction's `fence_pred`/`fence_succ` fields (from the pyisa Instruction object). The LSQ tracks in-flight loads/stores by type and gates younger memory ops behind the FENCE until all matching older ops complete. **Per ADR 0029 (2026-07-10 grilling):** FENCE allocates dummy LQ/SQ entries with `is_fence_load`/`is_fence_store` flags — a full FENCE (`fence rw,rw`) allocates TWO entries (one LQ + one SQ). `is_load_barred(seqnum)` scans prior LQ entries for `is_fence_load=True`; `is_store_barred(seqnum)` scans prior SQ entries for `is_fence_store=True`. `fence_complete(seqnum)` marks the fence entry `completed=True` (early barrier release); the entry is physically freed at commit-head pop. Eliminates the old `state_loadBarrierSNs`/`state_storeBarrierSNs` Python `set()` design (CL-checker R_FV12/R24/R23 violations).
_Avoid_: "FENCE tracked in separate barrier SN sets", "state_loadBarrierSNs", "state_storeBarrierSNs", "insert_fence CalleeIfcCL", "FENCE ignored in LSQ", "_make_barrier_sns"

**Strictly-ordered load reschedule**:
A strictly-ordered load (MMIO, device memory, `_io` flag) must not execute until it reaches the commit head. When DTLB translation completes, a strictly-ordered load checks if it is at the commit head (via a `commit_head_seqnum` signal from Commit). If not at the head, it clears `eff_addr_valid` and reschedules (retries next cycle). This prevents speculative execution of I/O loads that may have side effects. The `strictly_ordered` flag on the LQ entry gates this behavior.
_Avoid_: "speculative I/O load", "MMIO load without commit check"

### LSQ Round 8 (Grilling Session 2026-07-06)

**Dispatch-time LSQ allocation**:
LQ/SQ entries are allocated at INSTRUCTION DISPATCH (per spec §1.1, gem5 `iew.cc:1015`), NOT at execute time. The dispatch-time `insert_load`/`insert_store` CalleeIfcCL interfaces reserve the entry, capture PC + seqnum + tid, and perform StoreSet prediction (SSIT/LFST lookup). The execute-time `execute_load`/`execute_store` interfaces (spec §1.2) receive the dispatch-allocated `lq_idx`/`sq_idx` echoed back from the DynInst and only trigger DTLB/D-Cache access — they do NOT allocate. The current CL implementation deviates by skipping the dispatch-time insert (conflating dispatch+execute into `execute_load`); this is a spec violation to be fixed.
_Avoid_: "allocate LQ at execute time", "execute_load allocates the entry", "LSQ sees the instruction first at execute"

**LSQ-owns-re-execution**:
Architectural model where the LSQ detects ALL memory-instruction stall/retry/block/unblock conditions and re-triggers load execution directly within the LSQ — the IQ is NOT in the re-execution loop. The IQ's role for memory instructions is narrowed to: (1) source-operand readiness tracking (issue decision), (2) first-issue trigger via `execute_load`/`execute_store`. **Entry release timing (narrowed per ADR 0033):** The original "release at first-issue" claim applies only to **STA/STD** uops (store-address / store-data — no phys-reg dest, bypass WriteBack per ADR 0030). For **LDA** (load-address uop, which produces a phys reg), the IQ entry survives until WriteBack so its `consumer_mask` can be read for wakeup broadcast (ADR 0033 §9 "Memory-Op Entry Lifecycle"). Once first-issue happens for STA/STD, the IQ releases the entry; the LSQ owns all subsequent re-execution state. Eliminates MDU's per-instruction tracking (memDeps, dependInsts, instsToReplay, pendingWakeups, iq_wakeup) and the 5 LSQ→IQ feedback paths (reschedule/replay/retry/block/defer — see `0017-lsq-iq-reschedule-conditions-report.md`). Supersedes "Unified retry" (ADR 0004) — there is no retry feedback to the IQ at all. The LQ entry itself is the replay slot (fields: `stalled`, `stalling_store_seq`, `pending_resp`, `resp_data`, `eff_addr_valid` transitions per spec §2.1).
_Avoid_: "LSQ reschedules to IQ", "IQ re-issues memory inst on cache miss", "MemDepUnit per-inst tracking", "all memory-uop IQ entries released at first-issue" (only STA/STD — LDA stays until WriteBack per ADR 0033)

**LSQ 4-component decomposition** (supersedes "LSQ 3-component decomposition"):
The LSQ is decomposed into 4 PyMTL3 Components: (1) **DTLBProbeCL** — DTLB translation + VIPT speculative L1 probe; (2) **SQStoreCL** — SQ entries + forwarding CAM + store buffer + commit-writeback + violation trigger; (3) **LQCoreCL** — LQ entries + D-Cache response + violation detector + forwarding trigger; (4) **StoreSetCL** — StoreSet predictor (SSIT/LFST/storeList/clear-counter), queried at dispatch-time `insert_load`/`insert_store`, trained directly by LQCoreCL on violation (ADR 0017), squashed internally on LSQ squash. StoreSetCL is LSQ-private (no external consumers). Bidirectional CalleeIfcCL for cross-component scans (forward_query, violation_check) unchanged.
_Avoid_: "MDU as separate block", "IQ queries StoreSet", "predictor outside LSQ"

**Dependent-loads bit vector**:
Each SQ entry carries a `dependents` bit vector of width `LQSize` — bit `i` set means LQ entry `i` is predicted to depend on this store (predicted at dispatch via StoreSetCL). At dispatch-time `insert_load`, if StoreSetCL predicts a producer store, the LSQ sets bit `lq_idx` in the producer's SQ entry's `dependents` vector. When the store's data + PA become valid (SQ FSM reaches `executed` state — ready to forward), SQ broadcasts its `dependents` bit vector; each LQ entry with its bit set clears the bit and decrements its `pending_producers` counter. When `pending_producers` reaches 0 (and `regs_ready` from first-issue), the LQ entry un-stalls and executes. Replaces MDU's `dependInsts[idx][]` list-of-`{seqnum, slot_idx}` pairs. Advantages: no list management (append/iterate/free), O(1) broadcast (AND-match), natural LQ-indexed addressing. Sizing: `LQSize` bits per SQ entry (e.g., 32 bits = 4 bytes per SQ entry × `SQSize=32` = 128 bytes total — modest). Multiple producers: LQ entry's bit set in multiple SQ entries; `pending_producers` counter tracks how many are still in-flight.
_Avoid_: "dependents list", "dependInsts array", "LQ polls SQ", "seqnum-based dependent lookup"

**LSQ-owned non-speculative handling**:
Non-speculative memory instructions (atomics, load-acquire, store-release, FENCE) are owned entirely by the LSQ — no IQ→MDU path. (1) **FENCE**: LSQ holds `loadBarrierSNs`/`storeBarrierSNs` CAMs (moved from MDU). At dispatch-time `insert_load`/`insert_store`, if inst is a barrier, LSQ adds its seqnum to the appropriate set; younger memory ops of matching type gate on the set. FENCE does NOT allocate an LQ/SQ entry. When FENCE reaches commit, Commit sends `fence_complete(seqnum)` to LSQ → LSQ removes from set → younger ops unblock. (2) **Atomics / load-acquire / store-release**: SQ entry carries `non_spec=True` flag; LSQ does NOT execute until Commit sends `nonSpecInstReady(seqnum)` (new Commit→LSQ direct CalleeIfcCL, replaces IQ→MDU path). (3) **Strictly-ordered loads (MMIO)**: unchanged — LQ entry `strictly_ordered` flag, reschedules until at commit head. Eliminates MDU's `insertNonSpec`/`insertBarrier`/`nonSpecInstReady`/`loadBarrierSNs`/`storeBarrierSNs` entirely.
_Avoid_: "IQ→MDU nonSpecInstReady", "MDU barrier SN sets", "non-spec inst tracked in IQ"

### LSQ Round 9 (Grilling Session 2026-07-06 — Gap Resolution)

**TLBI stale re-translation**:
On TLBI invalidation (`tlbi_inv(tid)`), the LSQ marks all in-flight LQ/SQ entries for `tid` as stale (full flush — no addr-range filtering, matching gem5's `startStaleTranslationFlush`). Re-translation is **eager** — sub-blocks actively scan for `has_stale_translation=1` entries each cycle and re-issue DTLB immediately. The stale flag is cleared only after the D-Cache response arrives (full re-execution: DTLB → D-Cache → clear), matching gem5's `_hasStaleTranslation = false` in `recvTimingResp`. Only entries with `eff_addr_valid && !completed` are marked stale (translation started, not yet D-Cache-responded). Sub-blocks (LQCoreCL/SQStoreCL) own the stale flag, scan logic, and re-translation requests via their own `translate_req` CallerIfcCL. Parent keeps `parent_translate_req` for initial translation only. Sync barrier (`tlbi_sync_comp`) asserts when both LQ and SQ report no stale entries for `tid`.
_Avoid_: "lazy TLBI re-translation", "parent scans for stale entries", "TLBI addr-range filter"

**Snoop ReExec (LSQ-owns)**:
On D-Cache snoop invalidation, the LSQ re-executes matching in-flight loads by clearing `completed` and re-issuing `dcache_load_pa_req` with the **existing** PA — NO DTLB re-trigger (snoop invalidates the cache line, not the translation). Under TSO, all younger same-tid loads are force-squashed (clear `completed`, re-issue). LL/SC reservation cleared on `is_lr` match. **Committed loads are NOT snooped** — they have already been popped from the LQ by `commit_loads`; a snoop arriving after commit is a normal coherence event, not a violation (the load globally ordered before the snoop-triggering store). Differs from gem5's pipeline-level `ReExec` fault which re-executes the entire instruction including DTLB — the LSQ-owns-re-execution model is more efficient.
_Avoid_: "re-trigger DTLB on snoop", "squash committed load on snoop", "pipeline-level ReExec fault"

**Split D-Cache access (page-boundary)**:
A memory access crossing a 4KB page boundary is split into two fragments, each with a separate PA and separate D-Cache request. Split granularity is **page boundary only** — within a page, the D-Cache handles cache-line splits internally (not an LSQ concern). D-Cache response routing reuses the DTLB tag scheme — see "Bit-field tag scheme" below. **No forwarding for split** — split loads skip the SQ CAM forward_query entirely (both fragments go to D-Cache); split stores are marked non-forwardable (subsequent loads skip them in SQ CAM). Violation/snoop CAM scans are **per-fragment**: split stores call `violation_check` twice (once per fragment); split loads are checked against both frag0 and frag1 PAs in the snoop scan. Multi-cycle scan is an RTL optimization hint (1 cycle aligned-only, 2 cycles split, 4 cycles split-vs-split).
_Avoid_: "cache-line split in LSQ", "per-fragment forwarding", "split load forward_query"

**Bit-field tag scheme**:
LSQ D-Cache and DTLB response tags use a bit-field encoding (supersedes the prior additive offset scheme). Tag layout: `[is_sq:1][is_frag1:1][idx:N]` where `N = ceil(log2(max(LQSize, SQSize)))`. For the default config (LQSize=SQSize=32, N=5): LQ frag0 = `0b00_XXXXX` (0-31), LQ frag1 = `0b01_XXXXX` (32-63), SQ frag0 = `0b10_XXXXX` (64-95), SQ frag1 = `0b11_XXXXX` (96-127). Total tag space = `4 * max(LQSize, SQSize)` = 128. Decoding: `idx = tag & ((1<<N)-1)`, `is_frag1 = (tag >> N) & 1`, `is_sq = (tag >> (N+1)) & 1`. Applied uniformly to DTLB `translate_req`/`translate_result` and D-Cache `dcache_load_pa_req`/`dcache_store_pa_req`/`dcache_resp`. Cleaner than the prior additive scheme (`frag0 = idx`, `frag1 = idx + LQSize + SQSize`, `SQ frag0 = idx + LQSize`, `SQ frag1 = idx + LQSize + LQSize + SQSize`) because routing is pure bit extraction, no arithmetic. Requires LQSize and SQSize to be powers of two (already true: both are 32).
_Avoid_: "additive tag offset", "frag1_tag = idx + LQSize + SQSize"

### LSQ Round 10 (Grilling Session 2026-07-07 — Gap Report Resolution)

**Dispatch-time LSQ allocation (refined)**:
LQ/SQ entries are allocated at dispatch via `insert_load(seqnum, tid, pc, strictly_ordered=False)` / `insert_store(seqnum, tid, pc, is_atomic=False, is_sc=False, mem_size=0)` CalleeIfcCL methods on LSQParentCL. These methods return the allocated `lq_idx`/`sq_idx` COMBINATIONALLY (computed from current `state_lq_alloc[tid]`/`state_sq_alloc[tid]` tail pointer); the actual tail increment is committed by `@update_ff`. The returned index is stored in the DynInst by IEW and passed to `execute_load`/`execute_store` at execute time. Execute-time methods take `lq_idx`/`sq_idx` and skip allocation — they only trigger DTLB/D-Cache access. The execute-time signature is `execute_load(lq_idx, vaddr, size, tid, is_lr=False, inst_list_idx=0, squashed=False)` and `execute_store(sq_idx, vaddr, size, data, tid, inst_list_idx=0, squashed=False)`.
_Avoid_: "execute_load allocates the entry", "insert_load returns void", "inst_list_idx at dispatch time"

**StoreSetCL (4th LSQ sub-block)**:
StoreSetCL is created as a new file `store_set_cl.py` containing ONLY the SSIT/LFST/storeList/clear-counter predictor logic (extracted from the deprecated MemDepUnitCL). The old `mem_dep_unit_cl.py` is deleted entirely — its memDeps/dependInsts/instsToReplay/pendingWakeups/iq_wakeup logic is removed (ADR 0020: LSQ owns re-execution), and its non-spec/barrier logic moves to LSQParentCL. StoreSetCL is LSQ-private (no external consumers), queried at dispatch-time `insert_load`/`insert_store` via combinational `check_inst(pc) → (valid, producer_seqnum)`, trained directly by LQCoreCL on violation, squashed internally on LSQ squash.
_Avoid_: "MDU as separate block", "StoreSetCL outside LSQ", "keep mem_dep_unit_cl.py"

**Dependent-loads broadcast (refined)**:
Each SQ entry carries a `dependents` bit vector of width `LQSize` (global LQ index space). At dispatch-time `insert_load`, if StoreSetCL predicts a producer store, the LSQ sets bit `lq_idx` in the producer SQ entry's `dependents`. When the SQ entry's FSM reaches `executed` (data+PA valid), SQStoreCL broadcasts its `dependents` bit vector via a CallerIfcCL to LQCoreCL. Each LQ entry with its bit set decrements its `pending_producers` counter; when `pending_producers` reaches 0, the LQ entry un-stalls and triggers DTLB. The LQ entry reuses the existing `stalled` field (shared with partial-forwarding stall). Multi-producer: LQ entry's bit set in multiple SQ entries; `pending_producers` counter tracks how many are still in-flight.
_Avoid_: "LQ polls SQ", "dependents list", "seqnum-based dependent lookup"

**LSQ-owned non-speculative handling (refined)**:
Full non-speculative handling in LSQParentCL: (1) `nonSpecInstReady(seqnum)` CalleeIfcCL — Commit signals an atomic/acquire/release is ready; LSQ clears `non_spec` stall on SQ entry. (2) `fence_complete(seqnum)` CalleeIfcCL — Commit signals a FENCE has reached commit; LSQ removes seqnum from `loadBarrierSNs`/`storeBarrierSNs` CAMs. (3) FENCE does NOT allocate an LQ/SQ entry — tracked only in barrier SN sets. (4) SQ entry carries `non_spec=True` flag for atomics/acquire/release. (5) Barrier SN sets gate younger memory ops behind FENCE. FENCE predecessor/successor sets decoded from `fence_pred`/`fence_succ` fields.
_Avoid_: "IQ→MDU nonSpecInstReady", "FENCE as LQ/SQ entry", "non-spec tracked in IQ"

**Squashed-bypass path**:
When the IQ issues a memory instruction with `squashed=True` (detected at issue time per lazy squash), the LSQ skips ALL memory access (DTLB, CAM, D-Cache, AMO RMW, LR/SC) and short-circuits to completion: sends `execute_resp(squashed=True)` to WriteBack and `fu_or_lsq_done_idx(inst_list_idx)` to IQ. The `squashed` flag is carried on the execute-time interface. This keeps the wakeup chain alive and prevents instList leaks (pyisa ADR 0002).
_Avoid_: "squashed memory inst goes through DTLB", "skip fu_or_lsq_done_idx for squashed"

**fu_or_lsq_done_idx at every completion**:
The LSQ calls `fu_or_lsq_done_idx(inst_list_idx)` after EVERY memory access completion: forwarded loads, D-Cache responses, store execute, AMO execute, split-load merges, predicated-false, and squashed-bypass. The `inst_list_idx` is carried from the execute-time request (stored on the LQ/SQ entry). Without this, the IQ's instList leaks memory instruction entries.
_Avoid_: "fu_or_lsq_done_idx only for loads", "skip done_idx for squashed"

**AMO as LQ+SQ pair**:
AMO instructions (AMOADD, AMOSWAP, LR/SC, etc.) allocate BOTH an LQ entry (for the read/old value) AND an SQ entry (for the write/new value) at dispatch. The LQ entry reads the old value via the normal load path (`dcache_resp` → `lsq_execute_resp`). The SQ entry writes the new value via the normal store path. The LQ entry is marked `is_atomic` to prevent forwarding from its own SQ entry (it needs the OLD value, not the new value). The SQ entry's `non_spec` flag gates execution until commit (atomicity). No dual-response needed — two separate entries, two separate responses. Simplification: atomicity is enforced by LSQ TSO ordering (SQ doesn't commit until LQ completes); multi-core atomicity requires D-Cache AMO support (future work).
_Avoid_: "AMO dual response", "AMO as store-only with old value", "AMO forwards from own SQ"

**Per-port execute pending arrays**:
`pending_exec_load` and `pending_exec_store` are per-port arrays indexed `[0..LoadPorts-1]` / `[0..StorePorts-1]` (LoadPorts=4, StorePorts=2). The IQ may issue up to `LoadPorts`/`StorePorts` memory ops per cycle. The `rdy()` guard checks all slots; the first free slot accepts. `up_process` iterates all non-None slots. Enables full multi-issue throughput.
_Avoid_: "single-entry execute pending", "1 load + 1 store per cycle"

**Store backpressure via rdy() (no NACK)**:
The LSQ handles D-Cache backpressure via the CL `rdy()` guard — NOT via NACK responses. Before sending a store to the D-Cache, the LSQ checks `dcache_store_pa_req.rdy()`. If not ready, the LSQ sets `state_isStoreBlocked[tid]=True` and retries next cycle (does NOT advance WBIt). When `rdy()` returns True, the store is sent and WBIt advances. No `dcache_req_retry` CallerIfcCL is needed (CL interfaces use rdy, not NACK). The `state_isStoreBlocked` register tracks the blocked state per thread.
_Avoid_: "dcache_req_retry", "NAK from D-Cache", "store lost on backpressure"

**STA/STD Store Decomposition (ADR 0027)**:
Store instructions can be decomposed into STA (store address) and STD (store data) micro-ops, gated by `SplitStoreMicroOps=False` (default: unified). When enabled, STA delivers `vaddr` to the LSQ via `execute_store_addr`, STD delivers `data` via `execute_store_data`. The SQ entry FSM gains `waiting_addr` and `waiting_data` states. The violation scan fires at PA-available (waiting_data), but dependents_broadcast + store_executed fire at data-available (executed). The forward CAM at `waiting_data` registers dynamic dependencies (using C3's `pending_producers`/`dependents`/`broadcast`) instead of skipping — this prevents loads from reading stale D-Cache data when a true dependency exists but wasn't predicted by StoreSet. The `store_uop` field on `pending_exec_store_slots` (None/FULL, ADDR, DATA) distinguishes split vs unified execution at processing time.
_Avoid_: "STA/STD always", "execute_store removed", "waiting_data skipped in CAM"

### WriteBack Debt Pay-Down (Grilling Session 2026-07-09)

**CSR write path (WB-G4)**:
WriteBack spec §1.10 defines `wb_csr_write` CallerIfcCL → separate CSR file at Phase C (not deferred to Commit). WBInfo carries `csr_num` and `csr_write_valid` (extracted from Instruction object by ReadOperand at Phase A). WriteBack must assert `wb_csr_write` when `csr_write_valid` is true and the completion passes squash/fault filters. PhysRegFile does NOT store MiscReg/CSR (§1, §2.3 — those live in a separate ThreadContext CSR file). Currently unimplemented: no `wb_csr_write` CallerIfcCL in `write_back_cl.py`, no CSR file component in `o3/`.
**Non-speculative CSR handling (2026-07-09 grilling):** Most CSRs are NOT renamed (they are architectural state, not in the PhysRegFile). CSR update instructions (CSRRW, CSRRS, ECALL/MRET/SRET/WFI) are treated as NON-SPECULATIVE — they block in the IQ until Commit signals they are at the commit head (reuse the `nonSpecInstReady(seqnum)` CalleeIfcCL mechanism designed for atomics/load-acquire/store-release per "LSQ-owned non-speculative handling"). Once signaled, the instruction issues → ReadOperand → FUPool/direct_complete → WriteBack → `wb_csr_write`. Since the instruction is at commit head, there is no speculation risk — the CSR write at WriteBack is "safe." No commit-time CSR update path is needed. For rare renamed CSRs (future enhancement), speculative update at WriteBack via the renamed physical CSR register is also valid. The commit_cl.py comment suggesting "update CSR state at commit" is misleading and should be removed — the gap is NOT a missing commit-time CSR path, but rather (a) IQ must block CSR instructions until `nonSpecInstReady`, and (b) WriteBack's `wb_csr_write` handles the actual write.
_Avoid_: "CSR write at Commit", "MiscReg in PhysRegFile", "wb_rob_update carries CSR data", "commit-time CSR interface", "speculative CSR write for non-renamed CSRs"

**wb_rob_update result_data eliminated (2026-07-09)**:
ADR 0001 moved PhysRegFile writes to Phase C (writeback). Results are already committed to the PhysRegFile by the time the ROB sees the instruction. At commit, the ROB marks instructions complete and frees the previous physical register via FreeList — it does NOT write results to an architectural register file. `wb_rob_update_result` in WriteBack spec §1.8 is a gem5-ism (gem5 writes results at commit time). The CL model's `wb_rob_update` needs only: `seqnum`, `set_completed`, `fault`, `branch_taken`, `branch_mispredict`, `dest_phys_reg`, `effective_addr`. No `result_data`.
_Avoid_: "ROB stores execution results", "commit-time architectural write", "result_data in wb_rob_update"

**LSQ→WriteBack backpressure (WB-G2)**:
IQ `wbOutstanding` counter is sufficient backpressure for FUPool completions (IQ controls issue rate per op_latency). But IQ cannot predict LSQ completion rate — LSQ controls memory-access timing independently. WriteBack MUST implement real `rdy()` backpressure on `lsq_execute_resp` to prevent LSQ overflow. `fu_complete.rdy()` can remain `True` (IQ wbOutstanding gate is sufficient).
_Avoid_: "uniform rdy() for all completion sources", "wbOutstanding gates LSQ too"

**wb_wake_destreg (WriteBack→IQ wakeup, ADR 0028)**:
WriteBack→IQ wakeup signal carrying `(dest_phys_reg_flat_indices[], decr_wb_outstanding)`. WriteBack extracts `dest_phys_reg[]` from WBInfo (populated by ReadOperand at Phase A). IQ iterates `dest_phys_reg_flat_indices[]`, does direct-indexed `dependGraph[flatIndex]` lookups to find all dependents, marks them source-ready. No seqnum lookup needed in IQ. Supersedes `wb_wake_seqnum`. See ADR 0028.
_Avoid_: "wb_wake_seqnum", "seqnum for IQ wakeup", "IQ CAM for producer lookup"

**decr_wb_outstanding**:
FUCompleteBundle carries `decr_wb_outstanding: bool` (computed by FUPool as `op_latency > 1`; LSQ and direct_complete always 0). Forwarded to IQ on `wb_wake_destreg`. IQ decrements its `state_wbOutstanding` drain counter when this bit is set, regardless of squash state (matches gem5's unconditional --wbOutstanding). See ADR 0028.

### Dispatch (Round 9, Grilling 2026-07-09)

**Per-thread FIFO + round-robin**:
Rename sends one thread's bundle per cycle via `rename_to_iew` CalleeIfcCL (RenameToIEWReq dict). Dispatch buffers into per-thread FIFOs (depth = renameWidth). Round-robin selects up to `dispatchWidth` instructions across threads for interleaved dispatch. Each selected instruction: check-before-insert (IQ + LSQ space atomicity). If either full, `rdy()` deassert on that thread → Rename stalls.

**Per-thread FSM (4 states)**:
Running → receives from Rename, dispatches to IQ/LSQ. Blocked → IQ or LSQ full for this thread, `rdy()` False. Squashing → `ic_squash` received, walk FIFO discarding entries seqnum > boundary. Idle → thread not active.

**No skid buffer**:
Rename backpressure via `rdy()` deassert. Simpler than spec's skid buffer (gem5 C++ artifact). Rename cannot advance when Dispatch is blocked.

**Decode info from rename_to_iew dict**:
`ri_insts[]` carries all renamed instruction metadata (tid, pc, op_class, phys_src_reg, phys_dest_reg, readySrcIdx, flags: IsLoad/IsStore/IsAtomic/IsSC/IsBarrier). Dispatch reads from dict to construct IQDispatchReq and LSQ insert args.
_Avoid_: "skid buffer", "5-state FSM", "sortInsts", "Unblocking state"

**LSQ index capture (G5)**:
Dispatch receives LSQ's `insert_load`/`insert_store` methods as plain Python callables (`cfg_lsq_insert_load/store`). Calls them directly to capture the returned `lq_idx`/`sq_idx`, populates `IQDispatchReq.lq_idx/sq_idx`. MemIQ stores these on entries and forwards them on `IQIssueReq` to ReadOperandMemCL for STA/STD/LDA routing.
_Avoid_: "cfg_lsq component reference", "CallerIfcCL for LSQ return value"

### Per-Cluster Port Pattern (G3/G4 Resolution, 2026-07-09)

**Fan-out (1→5: PhysRegFile read_reg)**:
PhysRegFile exposes 5 identical `read_reg_<cluster>` CalleeIfcCLs (int/float/branch/vector/mem), each wrapping the same combinational read. IEWCL wires each ReadOperand's `rf_read` to the matching port.

**Fan-in (5→1: WriteBack ro_inst_issued)**:
WriteBack exposes 5 identical `ro_inst_issued_<cluster>` CalleeIfcCLs, each doing the same counter increment. IEWCL wires each ReadOperand's `ro_inst_issued` to the matching port.

**Cross-hierarchy method passing (G5)**:
PyMTL3 forbids sub-components holding sibling component references. Workaround: pass individual CalleeIfcCL `.method` as plain callables. IEWCL passes `lsq.insert_load.method` and `lsq.insert_store.method` to Dispatch. Dispatch calls them directly, capturing return values without hierarchy violations. **Backpressure propagation (2026-07-09 grilling):** Pass `.rdy` as a separate callable alongside `.method` — e.g., `cfg_lsq_insert_load=s.lsq.insert_load.method, cfg_lsq_insert_load_rdy=s.lsq.insert_load.rdy`. Dispatch checks `cfg_lsq_insert_load_rdy()` before calling the method; if False, Dispatch FSM enters Blocked state for that thread. Same pattern for `insert_store`. Minimal extension of G5 — one extra cfg param per LSQ method.

### Final Architecture & Rounds Summary (2026-07-09)

**Test status: 100/100 passing across 5 test suites.**

| Round | Block | Tests | Status |
|-------|-------|-------|--------|
| 1 | PhysRegFile | 27 | ✅ |
| 2 | Scoreboard | 28 | ✅ |
| 3 | FUPool | 29 | ✅ |
| 4 | MemDepUnit | — | DELETED (ADR 0024) |
| 5 | ReadOperand | 63 | ✅ |
| 6 | WriteBack | 70 | ✅ (4 gaps fixed) |
| 7 | LSQ | 467 | ✅ (19 gaps resolved) |
| 8 | IQ (5 sub-clusters) | 10 + 3 MemIQ | ✅ |
| 8b | ReadOperand decomposition | 7 | ✅ |
| 9 | Dispatch | 10 | ✅ |
| 8c | IEW parent wiring | — | ✅ (8 blocks composed) |
| 10/11 | IEWControl merged + IEW full | — | ✅ |

**IEWCL composes:** PhysRegFile + Dispatch + IQ(5) + ReadOperand(5) + FUPool + WriteBack + LSQ + merged IEWControl (ic_squash fan-out).
_Avoid_: "IEWControl as separate block", "remaining rounds", "unimplemented blocks"

### IEW E2E Test Coverage Grilling (2026-07-12)

**Pure E2E test bar (lenient)**:
Tests drive the IEW parent exclusively through external CalleeIfcCL inputs (`rename_to_iew`, `bc_iew_squash`, and the 7 Commit/external->LSQ pass-through inputs) and assert primarily on external CallerIfcCL outputs (`wb_rf_write`, `wb_rob_update`, `wb_sb_setReg`, `wb_fault`, `wb_csr_write`, `iew_to_commit`, `lsq_dtlb_req`, `lsq_dcache_*`). Pragmatic setup is allowed (e.g., pre-loading `phys_reg_file.state_int[N]` with source values). Peeking at sub-block state for supplementary assertions is allowed (e.g., `dut.write_back.pending_squash_boundary[tid]`), but the PRIMARY assertion must be on an external output. Internal stimulus injection (e.g., `dut.write_back.fu_complete(bundle)`, `dut.lsq.execute_load(...)`) disqualifies a test from the "pure E2E" tier - those tests are kept as a separate "gray-box" tier.
_Avoid_: "pure E2E must not peek at sub-block state", "gray-box tests must be deleted"

**FUPool fires eff_addr directly to LSQ (NOT through WriteBack)**:
When FUPool's Mem-cluster AddressCalcFU computes `eff_addr` for STA/LDA micro-ops, FUPool fires TWO new CallerIfcCLs: `fu_complete_lsq_load` (for LDA -> LSQ.execute_load) and `fu_complete_lsq_store` (for STA -> LSQ.execute_store_addr). These fire ALONGSIDE the existing `fu_complete` (which still goes to WriteBack for PhysRegFile write + ROB update). The eff_addr path is direct FUPool->LSQ, NOT routed through WriteBack - WriteBack's job is PhysRegFile writes + ROB/IQ signaling, not LSQ execute triggering. Requires adding `lq_idx`/`sq_idx`/`uop_type` fields to `FUOperandReq` and `FUCompleteBundle` (ReadOperand sets them from `IQIssueReq`, FUPool copies them through). See ADR 0030.
_Avoid_: "eff_addr through WriteBack", "WriteBack triggers LSQ execute", "single unified CallerIfcCL for load+store eff_addr"

**7 Commit/external->LSQ pass-through aliases**:
IEWCL exports 7 simple aliases for LSQ CalleeIfcCL inputs that were previously missing: `s.commit_stores = s.lsq.commit_stores`, `s.commit_loads`, `s.nonSpecInstReady`, `s.fence_complete`, `s.violation_ack`, `s.tlbi_inv`, `s.snoop_inv`. Pattern is a direct alias (not a re-declared CalleeIfcCL) - the sub-block's port is exposed at parent level so external callers connect directly. Same pattern as existing `s.wb_csr_write = s.write_back.wb_csr_write`.
_Avoid_: "re-declare CalleeIfcCL at parent", "wrapper method for pass-through"

**Branch cluster own FU (ADR 0031 — IMPLEMENTED 2026-07-12)**:
pyisa decoder now assigns `opClass = "CondBranchOp"` for BEQ/BNE/etc and `opClass = "DirectBranchOp"` for JAL/JALR. `FU_Branch` has 2 BranchFUs supporting `[CondBranchOp, DirectBranchOp, IntAluOp]`. The `category = "BRANCH"` field (used by `extract_results` to dispatch to `_extract_branch`) is unchanged - it already correctly extracts `branch_taken`/`actual_target`. **Note (2026-07-13): IQ routing bug discovered** — Dispatch reads `inst_dict["op_class"]` (string key) but Rename emits `"ri_inst_op_class"` (int key). This key mismatch causes all pyisa instructions to get `op_class = ""` and default-route to IntIQ, so the multi-cluster routing is not yet exercised in practice. Fix pending.
_Avoid_: "branches share IntAluOp with Int ALU", "Branch cluster 0 FUs by design"

**direct_complete fire (IMPLEMENTED 2026-07-12)**:
The `direct_complete` CallerIfcCL is declared on ReadOperandBaseCL, wired for ro_mem, and the WriteBack consumer exists. ReadOperand's `up_process` now fires it for three cases: (1) `fu_idx == NoNeedFU` (no FU needed - NOPs), (2) `inst.fault is not None` (pre-execution fault detected at operand read), (3) `not inst.readPredicate()` (predicate-false). NOT for squashed instructions (those go through FUPool with `squashed=True`).
_Avoid_: "direct_complete for squashed instructions", "remove direct_complete wiring"

**SRET-from-U-mode fault (IMPLEMENTED 2026-07-12)**:
SRET's `compute()` now checks `operands.priv_mode == 0` (U-mode) and sets `fault_detect=True` + `fault_type=1` (FAULT_ILLEGAL_SRET) on `SystemPrivResult`. The fault flows through FUPool -> fu_complete -> WriteBack -> wb_fault. Pure E2E test `TestE2EPureSRETFault` drives SRET via `rename_to_iew` and asserts `wb_fault` fires.
_Avoid_: "synthetic faulting instruction for testability", "fault_detect=True on IntAluRRResult"

**wb_mispredict CallerIfcCL REMOVED — G5 callable only (2026-07-13 grilling fix)**:
The legacy `wb_mispredict` CallerIfcCL on WriteBackCL was REMOVED on 2026-07-13. Root cause: ADR 0020/0024 merged IEWControl into IEWCL (no separate block), and R28+R29 specified that IEWCL intercepts the mispredict event via a G5 `cfg_wb_mispredict_handler` callable passed into WriteBackCL at construct time. The original CallerIfcCL was kept on WriteBackCL for "spec compliance" (spec §1.9 still listed it), but IEWCL never wired it — only the G5 callable was consumed. Result: a dead CallerIfcCL that fired into a no-op mock in every test. The 2026-07-13 grilling session (strict bar for pure E2E) flagged 4 tests that stubbed `dut.write_back.wb_mispredict.method = lambda *a, **kw: None` to prevent NoneType crashes — those stubs disqualified the tests from the pure E2E tier. Fix: (1) removed the `s.wb_mispredict = CallerIfcCL()` declaration and the `s.wb_mispredict(...)` call from WriteBackCL; (2) kept the `_invoke_mispredict_handler(...)` G5 callable path; (3) updated WriteBack spec §1.9, §3.2 step 5, §5.1, §7 to reflect "IEWCL consumes via G5 callable, no CallerIfcCL"; (4) removed stubs from 4 IEW tests (TestE2EMispredictToCommit × 2, _capture_iew_to_commit helper used by TestE2EPureMispredictToCommit × 3, TestE2EPureSRETFault × 1); (5) updated WriteBack conftest + 4 WriteBack unit tests to use `cfg_wb_mispredict_handler=` kwarg instead of stubbing the removed port. Functional content of the three legacy signals (`wb_mispredict_valid`, `wb_mispredict_inst`, `wb_branch_taken`) is preserved — it flows as four positional args `(seqnum, tid, actual_target, branch_taken)` to the G5 callable. The 4 previously-disqualified IEW tests now qualify as pure E2E under the strict bar.
_Avoid_: "wb_mispredict CallerIfcCL", "stub dut.write_back.wb_mispredict.method", "wb_mispredict_valid / wb_mispredict_inst / wb_branch_taken as separate CallerIfcCL outputs"

### IEW Comprehensive Coverage Grilling (2026-07-13)

**ro_inst_executed + fu_or_lsq_done_idx — dead producers, NOT wiring gaps**:
Both signals were intentionally ELIMINATED by ADR 0025 (ro_inst_executed) and ADR 0028 (fu_or_lsq_done_idx). The CONSUMERS (WriteBack, IQ) were correctly updated — `write_back_cl.py` does NOT consume `ro_inst_executed`, `iq_cl.py` does NOT consume `fu_or_lsq_done_idx`. BUT the PRODUCERS (`fu_pool_cl.py` lines 757/775/782/789/796/802, `lsq_parent_cl.py` lines 205/991/1008/1094/1375/1393) still declare and fire both as `CallerIfcCL` outputs — they fire into no-op mocks in `conftest.py`. These are DEAD PRODUCERS that should be REMOVED, not wired through IEWCL. Removing them eliminates the conftest mocks and aligns the producers with ADR 0025/0028.
_Avoid_: "wire ro_inst_executed through IEWCL", "wire fu_or_lsq_done_idx through IEWCL", "production memory leak from missing fu_or_lsq_done_idx wiring" (the IQ entry is freed at issue time per ADR 0028, not at completion)

**LSQ-owns-re-execution supersedes ic_retry**:
ADR 0020/0024 + LSQ-owns-re-execution eliminated the `ic_retry` mechanism from IEWControl spec §3.5. The LSQ detects ALL memory-instruction stall/retry/block/unblock conditions and re-triggers load execution directly within the LSQ — the IQ is NOT in the re-execution loop. F11 (strictly-ordered load replay) and F12 (cache_unblocked retry release) are testable E2E through IEWCL's existing LSQ external interfaces (commit_stores for commit-head, dcache_resp with failure_type=Block, snoop_inv for reservation clear) — NO new wiring needed. The IEWControl spec §3.5 (unified retry) is STALE.
_Avoid_: "ic_retry wire", "IEWControl routes retry", "F11/F12 blocked on retry wiring"

**SC control (ic_sc_complete, ic_sc_fault) — obsolete**:
The `ic_sc_complete` / `ic_sc_fault` / `ic_sc_retry_ack` signals from IEWControl spec §1.4 are OBSOLETE. SC failure is handled entirely in SQStoreCL (line 952-960): on SC with invalid reservation, the SQ fast-completes WITHOUT a D-Cache write. F8 (SC failure path) is testable E2E through `lsq_dcache_store_pa_req` (must NOT fire on SC failure) — NO new wiring needed. The IEWControl spec §1.4 is STALE.
_Avoid_: "wire ic_sc_complete", "SC retry coordination", "ic_sc_retry_ack"

**Drain-complete exposure — CalleeIfcCL (BPU pattern)**:
IEWCL exposes `drain_complete` CalleeIfcCL (combinational query returning bool) — matches the BPU pattern (`bpred_unit_cl.py` line 351 `s.drain_complete_req = CalleeIfcCL(...)`), NOT the Fetch `is_drained()` method pattern. Rationale: CalleeIfcCL is wireable via `//=` in `o3_core_cl.py` for future integration with `o3_control_cl.py`, whereas a Python method requires direct call. IEWCL's `drain_complete` aggregates: `lsq.state_drain_done AND fu_pool.fu_drained.method() AND write_back.drain_complete.method() AND dispatch.drain_complete.method()`. Sub-blocks needing new `drain_complete` CalleeIfcCL: WriteBack (True when in-flight count == 0 AND pending WB queue empty), Dispatch (True when skid empty AND status in {Idle, Blocked}). LSQ already has `state_drain_done` field; FUPool already has `fu_drained` CalleeIfcCL.
_Avoid_: "is_drained() method on IEWCL", "iew_drain_complete field in BackwardCtrlBus", "drain status via backward bus"

**stalls_drain → ic_drain broadcast — full aggregation per spec §3.4**:
IEWCL receives `stalls_drain[tid]` via CalleeIfcCL input, buffers in `pending_ic_drain[tid]`, broadcasts `ic_drain[tid]` to sub-blocks via 6 CallerIfcCL ports (`ic_drain_dispatch`, `ic_drain_iq`, `ic_drain_fu_pool`, `ic_drain_lsq`, `ic_drain_read_operand`, `ic_drain_write_back`) wired to sub-block `ic_drain` CalleeIfcCL inputs (LSQ and ReadOperand already have `ic_drain`; Dispatch, IQ, FUPool, WriteBack need to add it). Per spec §3.4, IEWCL holds `ic_drain` asserted until ALL sub-blocks report drained (full aggregation), even if `stalls_drain` deasserts early. Note: `stalls_drain` is currently NEVER produced True in the codebase — the drain infrastructure is a skeleton. Tests must manually set `stalls_drain=True` via the CalleeIfcCL (one-time setup, allowed per E2E test bar).
_Avoid_: "simple mirror of stalls_drain", "ic_drain deasserts when stalls_drain deasserts"

**Backward bus aggregation — fan-in CallerIfcCL pattern (2026-07-13 grilling)**:
IEWCL aggregates the backward bus via the standard PyMTL3 fan-in pattern: each sub-block fires its own CallerIfcCL output with its contribution to the backward bus, IEWCL has matching CalleeIfcCL inputs (one per sub-block) wired via `//=`, and IEWCL's `@update_once` reads from `pending_*` buffers, merges into a single `BackwardCtrlBus`, and fires its own `backward_ctrl_out` CallerIfcCL every cycle. Sub-block CallerIfcCL outputs: `iq.bc_contribution` (carrying `bc_free_iq_entries[tid]`, `bc_used_iq[tid]`), `lsq.bc_contribution` (carrying `bc_free_lq_entries[tid]`, `bc_free_sq_entries[tid]`, `bc_iew_has_stores_to_wb[tid]`), `dispatch.bc_contribution` (carrying `bc_iew_block[tid]`, `bc_iew_unblock[tid]`). Level signals — sub-blocks fire every cycle with current state, last-fired value is implicitly sticky via pending_* capture. Matches `o3_control_cl.py` (lines 343-374) consumer expectation: `iew_bus` is a single `BackwardCtrlBus` payload. Sub-blocks need new CallerIfcCL outputs (LSQ already has plain state fields `state_free_lq_entries`/`state_free_sq_entries`/`state_has_stores_to_wb`; IQ needs new `state_free_iq_entries` field + CallerIfcCL output; Dispatch needs new `iew_block`/`iew_unblock` CallerIfcCL output).
_Avoid_: "direct sub-block field read in parent", "CalleeIfcCL combinational query for backward bus", "fire backward bus only on change"

### ADR 0033 — Global IQ ID + bit-vector dependGraph (Grilling 2026-07-17)

**Global IQ ID**:
A unique contiguous identifier for an IQ entry across all 5 per-cluster IQs. Encoded as `cluster_base + local_index` where cluster_base is the starting global ID for the cluster (Int=0, Mem=24, Branch=36, Float=44, Vector=56). Total ID space = 64 (sum of all cluster IQ sizes). Recycled when an entry is deallocated: a new instruction dispatched to the same local index reuses the same global ID. The producer's `consumer_mask` (see below) is cleared at deallocation so no stale references exist. Replaces indexing dependency tracking by physical register flat index.
_Avoid_: "phys-reg-indexed dependGraph", "per-cluster local IQ ID used as wakeup key" (must be global)

**Consumer mask**:
A 64-bit bit-vector co-located on each producer IQ entry. Bit `k` set means "the instruction at IQ entry with global IQ ID `k` is a consumer of this producer." Set by Dispatch (routed intra-cluster or via IQ parent for cross-cluster). Read by the producing cluster (after FU/LSQ fires `fu_real_complete` — see §10) to broadcast the wakeup via the internal `_wb_wakeup` call. Collapses the previous per-cluster `dependGraph[phys_reg_flat_index]` list-of-consumers structure into the producer's own IQ entry — eliminates variable-length Python lists (un-synthesizable) and uses identical storage (64 × 64 bits = 4 Kbits) with lower management complexity.
_Avoid_: "dependGraph as separate per-cluster structure", "list-of-consumers per phys reg", "phys-reg-indexed dependGraph", "WriteBack reads consumer_mask" (FU/LSQ fires `fu_real_complete`, producing cluster reads it)

**Pending source count**:
A per-consumer IQ entry counter tracking the number of **distinct producers** the consumer is still waiting on (NOT the number of source slots — see producer deduplication). Initialized at Dispatch to the number of distinct producers after dedup across source slots. Decremented on each producer's wakeup broadcast (early-ack, re-ack, or real-complete). Incremented on NACK (undo). When it reaches 0 AND `issued=False`, the entry is ready and enqueued for issue. Width: `ceil(log2(MaxSrcRegs+1))` bits (3 bits for `MaxSrcRegs=4`) — must hold any value in `[0, MaxSrcRegs]` without truncation.
_Avoid_: "2-bit counter" (truncates when MaxSrcRegs=4), "per-source-slot dependGraph", "counter tracks source slots not producers"

**Producer deduplication (at Dispatch)**:
When a consumer has multiple source operands produced by the **same** producer (e.g., producer P0 has two dest regs, consumer reads both), the consumer's `pending_src_count` MUST count P0 once, not once-per-source-slot. Otherwise P0's single WriteBack only decrements the counter once, leaving the counter permanently > 0 → deadlock. Dispatch MUST dedup producers across source slots before initializing `pending_src_count`; the `consumer_mask` bit for a (producer, consumer) pair is set exactly once regardless of how many source slots that producer satisfies.
_Avoid_: "counter counts source slots", "set consumer_mask bit per source slot"

**Early-complete-ack (speculative wakeup)**:
A signal fired by FU/LSQ **before** actual value writeback, allowing consumers to issue speculatively and hide the wakeup-to-ReadOperand latency. Loads speculate on cache hit; fixed-latency FUs fire early-ack at `issue + op_latency - lead` (reliable, no NACK possible). **`lead = ISS_LAT` (issue-to-ReadOperand latency, default 1) for ALL producers** (Q14) — aligns the consumer's counter-decrement arrival with its ReadOperand phase. Early-ack is enabled for ALL fixed-latency FUs, including `op_latency=1` ALUs (early-ack at `issue`, real-complete at `issue + 1` — saves 1 cycle; acked_mask state machine is shared with the load path anyway). The producing IQ entry's `consumer_mask` is broadcast with the ack; each consumer bit set decrements its `pending_src_count`. An instruction fires its own early-complete-ack **only after it reaches FU/LSQ** (passes ReadOperand) — an instruction dropped at ReadOperand due to upstream NACK never sends its own ack, preventing multi-level chain deadlocks.
_Avoid_: "early-ack fires before ReadOperand" (only after — prevents chain deadlocks), "fixed-latency FU NACK" (impossible — result always correct), "lead is a free parameter" (lead = ISS_LAT, derived from pipeline timing), "early-ack only for op_latency >= 2" (enabled for all FUs including ALU)

**NACK bus (speculation undo)**:
The companion signal to early-complete-ack, fired by loads when a cache miss is detected after an early-ack. The NACK broadcasts the **same mask snapshot used for the corresponding ack** (`last_ack_mask`), NOT the producer's current `consumer_mask` — new consumers added during ack → NACK were never acked and must not be NACKed. Each consumer bit set in the NACK **increments** `pending_src_count` (undo), clears the bit in `acked_mask`. Ack and NACK for the same producer are mutually exclusive per cycle.
_Avoid_: "NACK uses current consumer_mask" (must be the ack snapshot), "NACK new consumers added after ack"

**Acked mask / last_ack mask**:
Two per-producer IQ entry fields used to make speculative wakeup idempotent across ack/NACK/re-ack/real-complete. `acked_mask`: consumers that have already been acked (and not yet NACKed). `last_ack_mask`: snapshot of the mask used for the most recent ack — serves as the NACK mask. Real-complete (always fires, both loads and fixed-latency FUs) re-broadcasts to `current consumer_mask & ~acked_mask` — consumers added after the original ack that were never acked. This breaks the "new consumer after early-ack" deadlock: without real-complete re-broadcast, a consumer dispatched during ack → real-complete would never have its counter decremented.
_Avoid_: "real-complete is silent" (must re-broadcast to un-acked consumers), "NACK mask = current mask" (must be the corresponding ack snapshot)

**Two-stage speculation (L1 + L2)**:
Loads perform two sequential speculation stages. L1 speculation fires early-ack at `issue + L1_LAT - ISS_LAT` (before L1 hit/miss known); if VA probe returns L1 miss, NACK fires. L2 speculation fires early-ack at `T_tlb + L2_LAT - ISS_LAT` (before L2 hit/miss known); only entered after L1 NACK. L2 speculation is sound because `L2_LAT >= L1_LAT` (parameterized invariant). L1 hit cancels the L2 access and L2 shift register entry. L1 NACK keeps L2 in flight. L2 NACK fires if L2 miss detected; load waits for memory refill.
_Avoid_: "single-stage speculation only" (two stages maximize speculation benefit), "L2 speculation fires before L1 NACK" (L2_LAT >= L1_LAT ensures L2 ack arrives after L1 NACK), "L1 hit also fires L2 ack" (L1 hit cancels L2)

**Speculation shift register (latency-info pipeline)**:
The early-ack timing mechanism — a shift register (NOT a global cycle counter) per speculation stage, mirroring hardware implementation. L1 shift register: depth = `L1_LAT - ISS_LAT`, pushed at `T_issue`, pops at `T_issue + L1_LAT - ISS_LAT` → fires `fu_early_complete`. L2 shift register: depth = `L2_LAT - ISS_LAT`, pushed at `T_tlb` (when TLB returns PA), pops at `T_tlb + L2_LAT - ISS_LAT` → fires `fu_early_complete`. Entry payload is `(cluster_id, iq_local_id)` only — NO mask (IQ owns `consumer_mask` exclusively; mask snapshot is captured at IQ side on ack arrival). Fire-and-release: shift register slot releases immediately when its entry pops; LQ entry state tracks speculation lifecycle.
_Avoid_: "global cycle counter + per-entry issue_cycle" (rejected — not HW-realistic), "shift register stores mask" (IQ owns mask exclusively — single source of truth), "shift register holds entry until NACK resolves" (state tracks lifecycle — shift register is latency-line only)

**Force-early-complete on squash**:
When a load is squashed mid-speculation, lazy squash (pyisa ADR 0002) requires the squashed instruction to still complete so its dependents' `pending_src_count` can be decremented — otherwise younger non-squashed dependents deadlock waiting for a producer that will never write back. The squash event triggers an immediate `fu_early_complete` (bypasses shift register timing). Three cases: (a) L1 ack already fired — suppress future NACK, mark "force_success"; (b) L1 ack not yet fired — fire force-ack immediately, mark shift register entry "force_success" (silent pop); (c) in L2 speculation — fire force-ack for L2 stage, cancel pending L2 shift register entry. The IQ's `acked_mask` state machine is idempotent, so re-ack on squash is a no-op if the bit is already set. Cascades through dependents: unblocking a squashed producer lets its dependents issue, where they detect their own squash and fire their own force-ack + `fu_real_complete` fast path (per §9 Q12). FUPool side: squashed FUs also fire force-ack immediately (no NACK path, no speculation stages — simplifies the FU side).
_Avoid_: "squash cancels speculation" (lazy squash REQUIRES completion to unblock dependents), "squash force-ack waits for shift register pop" (immediate — bypasses timing), "force-ack needs separate IQ state machine path" (acked_mask is already idempotent — same path handles it), "FU computation is cancelled on squash" (CL model lets FU complete and discards result)

**IQ entry lifecycle (ADR 0033)**:
"Allocate at Dispatch, deallocate at `fu_real_complete` (FU/LSQ → IQ)." Differs from ADR 0028's "deallocate at issue" — the producer's IQ entry survives issue so its `consumer_mask` is readable for wakeup broadcast. Exception: STA/STD uops (no phys-reg dest, bypass WriteBack per ADR 0030) deallocate at issue — their `consumer_mask` is statically zero so no consumer can depend on them. LDA (load-address, produces phys reg) stays until the LSQ fires `fu_real_complete` (parallel to `lsq_execute_resp` → WriteBack for PhysRegFile write). Squashed instructions stay in the IQ and issue as NOPs (lazy squash, pyisa ADR 0002) so their `consumer_mask & ~acked_mask` is still broadcast before deallocation; under Q12 they fire `fu_real_complete` immediately at issue (fast path, see "Squashed instruction completion" below).
_Avoid_: "deallocate at issue" (only for STA/STD), "deallocate at WriteBack" (FU/LSQ fires `fu_real_complete`, not WriteBack), "squashed entries freed eagerly" (lazy squash required — see ADR 0033 Dependencies)

**Intra-dispatch-batch shadow**:
A per-batch map `phys_reg_flat → global_id` maintained by Dispatch within a single `@update_once` cycle. Resolves the same-cycle dispatch race: when producer D and consumer C are dispatched in the same batch, D's `setProducer` is buffered in `@update_ff` and not yet visible to C's `getProducer`. Dispatch records D's `global_id` in the shadow map after D's IQ entry is allocated; `_resolve_producer(flat)` checks the shadow first, falls back to `Scoreboard.getProducer(flat)` on miss. Cleared at the end of each Dispatch cycle.
_Avoid_: "Scoreboard sees setProducer same cycle" (it doesn't — `@update_ff` commits it next cycle)

**FU/LSQ-owned completion (ADR 0033 §10)**:
FU/LSQ fires `fu_real_complete(cluster_id, iq_local_id)` directly to the IQ parent at completion cycle N (deallocate + wakeup broadcast), AND fires `sb_setReg` directly to the Scoreboard at cycle N (mark dest reg ready). WriteBack does NOT fire `wb_complete` (removed — IQ entry already deallocated by `fu_real_complete`) and does NOT fire `sb_setReg` (moved to FU/LSQ). WriteBack's role is narrowed to: `rf_write` (PhysRegFile, committed at N+1), `wb_rob_update`, `wb_fault`, `wb_csr_write`. Motivation: IQ is per-cluster, FU/LSQ is per-cluster — intra-cluster wiring for deallocate + ready update, avoiding cross-cluster wires from centralized WriteBack. Requires the WriteBack→ReadOperand value-bypass (pending-write CAM) to resolve the 1-cycle value-bypass hazard (see above).
_Avoid_: "WriteBack fires wb_complete", "WriteBack fires sb_setReg" (both moved to FU/LSQ per ADR 0033), "wb_complete" (removed — replaced by fu_real_complete)

**Squashed instruction completion (ADR 0033 §9 Q12 + Q13)**:
For squashed instructions (lazy squash per pyisa ADR 0002 — squashed entries still issue as NOPs), the FUPool detects `squashed=True` on the `IQIssueReq`, skips `compute()`, and fires `fu_real_complete` IMMEDIATELY at issue (cycle `issue`, NOT `issue + op_latency`). This is the "fast deallocation path" — speeds up IQ capacity recovery under heavy squash (chain of squashed producers + consumers drains in `issue_rate` cycles per layer, not `issue_rate × op_latency`). `sb_setReg` is SUPPRESSED for squashed completions: squashed instructions don't write their dest phys reg (the OLD phys reg was already restored by `setRegSquash` at squash time, the NEW phys reg returns to FreeList). Firing `sb_setReg` would erroneously mark the stale NEW phys reg as ready. The wakeup broadcast (`consumer_mask & ~acked_mask`) is NOT suppressed — dependents still need their counter decrement. WriteBack does NOT fire `wb_rob_update` for squashed completions — the ROB learns squash from its own `rob_squash` walk (`rob_cl.py:1069-1070` sets `is_squashed=True` + `can_commit=True`), and silently drops `wb_rob_update` for already-squashed entries (`rob_cl.py:1102`). `rf_write`, `wb_fault`, `wb_csr_write` are all skipped (no value, no fault, no CSR effect for squashed). The `bypass_query` CAM is not populated for squashed completions (no value to bypass). For NACKed + squashed consumers: the entry stays pinned (counter > 0) until re-ack; when re-ack arrives and counter reaches 0, the squashed consumer issues as NOP and fires `fu_real_complete` immediately (the fast path applies just as for non-NACKed squashed consumers). **LDA exception (Q13):** For squashed LDAs (load-address uops), the fast path is owned by the **LSQ** (not FUPool) because per §9 Memory-Op Entry Lifecycle the LSQ owns `fu_real_complete` for all LDAs. FUPool still calls `fu_complete_lsq_load(squashed=True)` to hand off (per LSQ spec §3.11 — `execute_load` accepts a `squashed` flag); LSQ sets `squashed=True` on LQ entry, skips D-Cache/DTLB access, skips `execute_resp`'s PhysRegFile path, and fires `fu_real_complete` immediately on receipt (same cycle). Net: squashed LDA's IQ entry deallocates 1 cycle after issue (LSQ processing latency), vs. 0 cycles for non-mem squashed (FUPool fast path). The 1-cycle cost is unavoidable — FUPool firing `fu_real_complete` for squashed LDAs would break the "LSQ owns LDA deallocate" invariant.
_Avoid_: "squashed instructions wait op_latency before fu_real_complete" (immediate at issue), "sb_setReg fires for squashed" (suppressed — would mark stale NEW phys reg ready), "squashed instructions skip wakeup broadcast" (must still broadcast `consumer_mask & ~acked_mask`), "wb_rob_update carries squashed flag per-slot" (no such field — ROB learns squash via its own walk, not from WB), "FUPool fires fu_real_complete for squashed LDAs" (LSQ owns LDA deallocate — LSQ fires it), "squashed LDAs bypass the LSQ" (LSQ still receives execute_load(squashed=True) for LQ entry cleanup + fu_real_complete)

### Seqnum Age-Key Removal (ADR 0042, 2026-09-26)

**SRE cancel test (Design A′, Commit)**:
The IEW-squash age guard is no longer `ic_squash_seqnum <= rob_youngest_seqnum`. The report carries the requesting instruction's SRE id (`ic_mispredict_inst[0].ic_misp_sre_id` on the branch path, `ic_squash_sre_id[tid]` on the memory-violation path), and Commit reads the ROB's combinational `rob_sre_query` and **indexes that one SRE** (4:1 lookup, not a scan/CAM): reject iff `state == SQUASHING and req_pos > boundary_pos`. `sre_id < 0` is a hard error (no seqnum fall-back). The retired seqnum compare is a raising checker only; `rob_youngest_seqnum` is checker/diagnostic-only.
_Avoid_: "commit scans the SRE list (CAM)", "seqnum boundary still gates the squash", "-1 means epoch 0"

**SQ allocation snapshot (`sq_snap` / `sq_alloc`, Design B)**:
The store→load violation age key. Each LQ entry stores `sq_snap` (the SQ's monotone per-thread allocation counter `state_sq_alloc_count` at the load's dispatch, +1 for a same-cycle older pending store); each SQ entry stores `sq_alloc` (its own allocation index). A load is younger than the scanning store iff `load.sq_snap > store.sq_alloc` (`d_sq >= 1`). Oldest-wins is `min(sq_snap)` over overlapping candidates (not a positional first-match). HW shape: 6-bit half-range compare, modulus `2·SQSize`. The seqnum compare is a raising checker.
_Avoid_: "seqnum age compare is functional", "first match in ring order is oldest", "reuse `youngest_older_store_sq_idx`"

**Derived commit hold (`sq_oldest_unscanned`, Design B)**:
The per-LQ-entry `youngest_older_store_sq_idx` pointer, its `-1` sentinel, and `clear_youngest_pointer`'s LQ-wide equality scan are **deleted**. The SQ publishes a per-thread `sq_oldest_unscanned` (oldest live store with `eff_addr_valid == 0`; an ACTIVE ADR-0041 barrier placeholder counts, a DISABLED one is transparent) via `oldest_unscanned_update`; the LQ pop gate holds a load iff `state_sq_oldest_unscanned[tid] >= 0 and < load.sq_snap`. The hold is derived, not cached state.
_Avoid_: "load holds a youngest-older-store pointer", "clear_youngest_pointer broadcast", "per-entry checked bit"

**Dispatch slot (`dispatch_slot`, Design C)**:
Dispatch passes `dispatch_slot=view_idx` (within-bundle index) on both `insert_load`/`insert_store`. Same-cycle load/store age is `store_slot < load_slot` (plain `<`). A genuine same-cycle pair with either slot `< 0` is a hard error. Sufficient because the LSQ accepts at most one load + one store per cycle per thread (Dispatch §1.3 M1). The same-cycle seqnum compare is a raising checker.
_Avoid_: "same-cycle order by seqnum", "slot defaults to 0", "slot key needs a wrap rule"

### LSQv2 gather/scatter: cflow & PSQ re-architecture (2026-10-04 grill session)

**Cflow (coalesced flow)** → StoreUnit §3.1a; LoadUnit §3.1a.

**PSQ free-list + dispatch worst-case reservation + STA-time release** → PSQ §3.0.
~~numLsElem~~

**PSQ ORB (over-reserve buffer)** → PSQ §3.6.

**Vector-uop age via VSQ id + pre-computed age matrix** → VSQ §3.4.

**Uniform line+bitmap forwarding key (cflow-era PSQ)** → PSQ §3.3.

**Intra-uop match guard (uniform, three sites)** → PSQ §3.3; RAW §3.3.

**Cflow drain order (VSQ-ordered, K beats)** → PSQ §3.5.
~~retires/frees~~

**ORB as physical parking with not-yet-issued visibility** → PSQ §3.6; PSQ §3.8.

**NSQ is vector-only (scalar stalls dispatch)** → Parent §3.6.
~~scalar stores need 1 credit~~
**SUPERSEDED (ADR §15 R4):**

**PSQ-ORB full bidirectional swap (frontier carries all)** → PSQ §3.6.

**D-1 ruling (vector uop → ROB identity)** → Block §0; VSQ §3.2.

**VLD-NSQ: WITHDRAWN (superseded by the load-side redesign, same session)**:
The earlier VLD-NSQ ruling is withdrawn: the load side needs no NSQ and no ORB at all. In the ruled load-side model, the LRQ itself is the metering structure — LRQ-full stalls cflow GENERATION at the source (see LRQ as the load's PSQ+ORB), so there is nothing to park and no dispatch stall. Vector-load dispatch backpressure = VLQ full (per-uop, small) or MergeBuffer full only.
_Avoid_: reviving a VLD-side NSQ or load-side ORB; stalling vector-load dispatch on LRQ fullness (generation-side stall only).

**Vector unaligned: unsupported (raise)** → LoadUnit §3.1; StoreUnit §3.1.
~~The UnalignQueue serves SCALAR cross-page stores only.~~
**SUPERSEDED by ADR §15 R4:**

**Vector-store LFST entries (CSR-gated)** → StoreSetCL §3.1.
~~A custom CSR register controls whether vector stores get LFST entries (default TBD at parameterization)~~

**VLQ is per-uop (mirrors the VSQ)** → VLQ §3.1.

**LRQ as the load's PSQ+ORB (per-cflow physical structure)** → LRQ §3.1.

**Scalar loads are uniform cflows** → LRQ §3.1; LoadUnit §3.1a.

**Vector loads mirror the store commit rules (R1-R3)** → MergeBuffer §3.2; VLQ §3.3.

**MDP/ordering gates are per-uop** → LoadUnit §3.3.

**nsLsElem / psLsElem** → Block §2.

**Squash is uop-granular; vstart three-case semantics** → Block §0; Parent §3.2.

**STD routing under cflows (uop-granular STD, per-cflow delivery)** → StoreUnit §3.3; PSQ §3.2.

**VSQ-only barrier placeholder (supersedes ADR 0041's PSQ-slot shape for pure placeholders)** → VSQ §3.6.

**VSQ-id ordering frontiers (re-key; fixes C-5/F-7 and dissolves A-4)** → Parent §3.4; PSQ §3.8.
~~The three ordering frontiers~~

**AMO-DRAIN at scope AMO+LR+SC (under VSQ-id frontiers)** → Block §6.3; LoadUnit §3.9.

**aq/rl retention package (§10 G-5/G-6/C-12/C-11 ruled)** → VSQ §3.6; Block §6.5.

**TLBI under cflows: stale-on-entry + epoch (closes A-20, SG-1/2/3, HD-4/HD-5)** → Block §6.7; LRQ §3.6; PSQ §3.9.

**Violation register: class-pending bits (HD-1b; fixes A-21)** → Parent §3.5.

**Addressed CBOs are real PSQ entries (A-12/HD-3 closed)** → PSQ §3.5.

**Scalar misaligned: in-line native, cross-line = TWO ordinary cflows (v1 paddr2 superseded; the UnalignQueue is DELETED by ADR §15 R4)** → StoreUnit §3.6.
~~CROSSING a 64B line boundary = ONE entry + a second address parked in the UnalignQueue (XS shape): the entry carries the low-side line's bytes/address, the UQ entry the high-side PA, drain issues both sides in order.~~
**SUPERSEDED (ADR §15 R4):**

**Store admission: credit edge + NSQ slack (closes A-6)** → Parent §3.1 #2.
~~Scalar stores need 1 credit~~
**SUPERSEDED (ADR §15 R4):**

**Cflow translate Nack: entry-driven retry (closes B-7)** → PSQ §3.9.

**fu_early_complete: entry-deduped compensation (closes SG-6)** → LoadUnit §3.8; LRQ §3.7.

**Credit-metered sizing constraint set (closes B-11 + D-6 remnant)** → Block §2.6.

**Parent status publication table (completes the frontiers; closes the F-7 residuals)** → Parent §3.4.
~~three~~
~~tlb_walk_done as an epoch/event pulse that re-arms all stale entries' re-translation (Q30's machinery; XS's replay_all shape)~~
**SUPERSEDED (ADR §14 G-7, ratified at §17 `g-P4`):**

**MergeBuffer exec-context call (normative, ratified)** → MergeBuffer §1.1.

**Per-uop create_vec_load (E4b under R1-load, ratified)** → MergeBuffer §3.2.

**sq_snap is pre-own-reserve (R1 ruling, 2026-10-05)** → VSQ §3.3a.

**PSQCredits is owned by the PSQ (R2 ruling)** → PSQ §3.0.

**LRQ entries allocate at generation (R3 ruling)** → LRQ §3.1.

**VSQ retire vs free/dealloc are two events (R4 ruling)** → VSQ §3.2.

**Gate-2 coined symbols (added 2026-10-05 — the ADR says terms are recorded here).**

**BankAddrW** → Block §2.1.
**BytePresentW** → Block §2.1.
**VStdEntries** → Block §2.
**VecUopEntries** → Block §2 deletion record (ADR §20 DELETES the parameter; the VectorLSQ table is now `ls_insts[]`).
**NSQSize** → Block §2.
**ORBSize** → Block §2.
**FlowIssueRate** → Block §2.2.
~~retired with the flow loops~~

**Retire vs free (VSQ), PSQCredits ownership, sq_snap pre-own-reserve, LRQ generation allocation**: see the four R1–R4 records above (2026-10-05).

**Visibility hold = RAW registration on the visibility condition (R5 ruling, 2026-10-05)** → LRQ §3.2a; RAW §3.1.

**Store retire requires PSQ-residency + check-complete (R1 AMENDMENT, 2026-10-05)** → PSQ §3.4; VSQ §3.2.

**SEGMENT with nf=0 is a hard-raise (R6 ruling)** → VectorLSQ §3.1.

**ORB cflows cannot drain; promotion is the only path (liveness invariant, 2026-10-05)** → PSQ §3.5.

**Closure-review rulings §14 G-1…§14 G-13 (2026-10-06, ADR 0043 §14 — the five closure reviews' architect queue).** *`G-n` ids are the §14 closure-review batch; the lower-case `g-n` ids are the `[g-*]` grill's and are the live ones (ADR §20's standing rule). `§20 G-10` is superseded by §15 R1 + §20 M2; `§14 G-13` by §15 R4.*

**§20 G-1 third RAW fire site** → PSQ §3.9.
**§14 G-2 g-5 5th frozen extension** → Block §3.1.
**§14 G-3 `retire_ready_frontier`** → Parent §3.4.
**§14 G-4 RAR owns its registration lifetime** → RAR §3.3.
~~LRQ's `rar_reg` is a back-reference.~~
**SUPERSEDED by ADR §17 `g-L13`:**
**§14 G-5 I16 sites = match-site-only** → PSQ §3.3; RAW §3.3.
**§14 G-6 nuke = squash + refetch** → Parent §3.2.
**§14 G-7 `tlb_walk_done` splits** → Parent §3.4.
**§14 G-8 `promoted()` folds into visibility** → LRQ §3.2.
**§14 G-9 ORB data-only entry: no new credit decrement** → PSQ §3.0.
**§14 G-10 cancel return** → PSQ §3.7.
~~VSQ sums `nsLsElem` and carries it on `redirect_clean`~~
**SUPERSEDED by ADR §15 R1:**
**§14 G-11 load uop-record frees at `execute_vec_load` accept.** → VectorLSQ §3.2.
**§14 G-12 vector ordering marks ride the Q-5′ dispatch-latched pending table** → Parent §3.7.
**§14 G-13 cross-line high side = a pipeline half** → StoreUnit §3.6.
~~(high-side Nack retries via `xhold` + the StoreUnit's own `translate_req`); the UnalignQueue holds only the post-success high-side PA.~~
**SUPERSEDED by ADR §15 R4:**

---

### LSQv2 grill pass (ADR 0043 §16–§19, 2026-10-06) — the terms the grill introduced

**`data_ready_frontier` (the FIFTH VSQ-id frontier)** → Parent §3.4; LRQ §3.2.

**`reader_guard` (PSQ-internal)** → PSQ §3.6.

**`uop_drained(tid, vsq_id)` (the PSQ → VSQ row)** → PSQ §3.5; VSQ §3.2.

**The W-row discipline (the verification unit for this spec set)** → Parent §1.2b.

**`bc_free_sq_entries` under credit metering (ADR §19 `g-7`)** → Parent §3.4.

**`barrier_processed`'s setter (ADR §19 `g-10`)** → Parent §3.2; VSQ §3.6.

### LSQv2 six-review grill (ADR 0043 §20, 2026-10-07) — the terms this round introduced

**`sta_done` (the pre-STA vacuity fix — ADR §20 M1)** → PSQ §3.8.

**`reserve_credits` keyed by `vsq_id` (ADR §20 M2)** → PSQ §3.0.

**The VSQ FREE/DEALLOC step's TWO triggers (ADR §20 M3)** → VSQ §3.2.

**The uop shape rides the vector execute ports (ADR §20 M4)** → Block §3.5.

**`is_frag1` as the cross-line line index (ADR §20 M5)** → Block §2.1; StoreUnit §3.1.

**`write_addr` is a per-cflow call (ADR §20 M6)** → PSQ §3.1.
**Supersedes an inference, not just a bound:** `PSQ:122` claimed "§14 G-2's ruling lists g-5a among the flags it closes, so chunking is out, the single wide call is the interface". ADR §14 G-2 rules only the **beat width** (`StoreToDCacheReq` gains the `VLENB` data field + bank map; "one cflow **beat** rides one call" = the *dcache* call) and says nothing about `write_addr`'s granularity. A flag-closure was read as a mechanism ruling.
_Avoid_: calling `write_addr` once per uop with the whole `slots` set; treating `storeAddrPorts` as a completion bound.

**The `W4a`/`W4b` split (ADR §20, reconciled)** → Parent §1.2b.

**`ORBSize` — size from §17, rationale from §2 (ADR §20)** → Block §2.2.

**The per-ruling delivery unit (ADR §20's process ruling)**:
A ruling is delivered as a **per-ruling checklist** — each ruling names the files it must appear in — not as a per-file wave. Evidence: the "§8 register says OPEN while the file's own body says RULED" class was **diagnosed in wave 2**, remedied in wave 3 by another per-file pass, and **recurred at ~21 sites one generation later**. A per-file wave guarantees only that every file was read by someone. Two mechanical gates precede any further "closed" claim: **(i)** a **live-open-flag census** keyed on *semantic status under a surviving flag-id* — not on struck-identifier spellings, which is why every prior sweep missed this class; **(ii)** the **W-row seam matrix** (producer → consumer: does the payload agree, does the row exist), the unit that has caught every cross-file defect in this set. The in-spec `grep = 0 / verified` attestations are **deleted, not re-certified** — 4 of 7 were false and 2 were unachievable (the token's only occurrence sitting inside the sentence asserting its absence).
_Avoid_: auditing per file; certifying cleanliness with in-spec greps; claiming "closed" from a body-only read.

### LSQv2 five-review grill (ADR 0043 §20, 2026-10-08) — the terms this round introduced

**`psLsElem_latched` (ADR §20 G-1, the partial-allocation cancel)** → PSQ §3.7.

**`drained` carries `sta_done` (ADR §20 G-2)** → PSQ §3.8.

**`sta_done` clears at the ADMISSION edge (ADR §20 G-3)** → VSQ §7.

**The `(rob_idx, uop_idx)` squash key (ADR §20 G-4)** → Parent §3.2.

**The LSQ→IQ interface (ADR §20 G-5)** → Parent §1.2b; Block §3.5.

**The DTLBProbeCL E2 addendum (ADR §20 G-6)** → DTLBProbeCL §3.1.

**§20 G-7 / G-8 — ReadOperand's vector operand set and WriteBack's `create_vec_load` sink each get an OWNER and a BLOCKING BATCH** → status.md (owner/batch registration) · ReadOperand §3.5 · WriteBack §3. Owner/batch: the dedicated external-spec authoring pass, before Batch-1 (blocking).

**`tlb_hint` and the store TLB transaction table (ADR §20 G-11 / G-11a)** → DTLBProbeCL §2; PSQ §2.

**The zero-participation STORE uop (ADR §20 G-12)** → StoreUnit §3.1a; PSQ §3.8.

**`vl`/`vstart` are instruction-level (ADR §20 G-13)** → Block §3.5.

**`state_free_mask` / `free_width` is a DRAIN RATE (ADR §20 G-14)** → LQSupport §3.5.


**`create_vec_load.squashed` covers both skips (ADR §20 G-15)** → MergeBuffer §3.2.

**A TLB transaction's identity outlives the kill (ADR §20 G-16)** → PSQ §2; LRQ §3.5.

**The age key is an `(n+2)`-bit serial number, and a stale target is never compared (ADR §20 G-18)** → VSQ §3.3b; Block §0.

**The transaction table's edge and its home (ADR §20 G-19)** → PSQ §1.1; PSQ §2.

**The delivery unit, restated (this round's own lesson)**:
A ruling's `Homes:` clause must name **consumers**, not sections, and must be checked **row by row** inside each named section. Four of this round's own `Homes:` clauses were wrong on first drafting — a section cited where the text lives elsewhere, an order subset out of a 14-row table, a formula restatement list that stopped at the cflow-former and left a dangling citation at its own source.
_Avoid_: routing a fix by ruling name; enumerate the readers first and verify from the consumer side after.

### LSQv2 four-review grill (ADR 0043 §20, 2026-10-09) — the terms this round introduced

**The clear-at-admission doctrine (ADR §20 G-23)** → Block §0.

**`asserts:` — the ruling's applied form (ADR §20 G-24)** → Block §7.

**The standing age-exchange swap (ADR §20 G-25)** → PSQ §3.6.

**The drain cursor's skip rule (ADR §20 G-26)** → PSQ §3.5.

**The running credit balance (ADR §20 G-27)** → Parent §3.1 #2; PSQ §3.0.

**Post-take head priority (ADR §20 G-28)** → Parent §3.6.

**The DTLB keys its state by routing, not by identity (ADR §20 G-29)** → DTLBProbeCL §2.

**The epoch advances at the TLBI mark, not at walk-drain (ADR §20 G-30)** → Parent §3.4; DTLBProbeCL §3.4.

**The Nacked slot keeps its pre-translation fields; `line_idx` is deleted (ADR §20 G-31)** → PSQ §3.1.

**Squash-on-TLBI is rejected: the trigger has no order position (ADR §11, recorded)**:
`tlbi_inv` is **not** a CMO instruction — CMOs are `cbo.*` — but a **core-external** invalidation arriving as a snooped packet flagged `isTlbiExtSync()` (gem5 `LSQ::recvTimingSnoopReq`), carrying a transaction id. So "cancel everything **younger**" is undefined: the causing instruction is not in this core's ROB. And the mark is the **stronger** primitive — it reaches a store whose instruction has retired but which has not yet drained (`entry.valid() && entry.hasRequest()`), an entry a squash could not cancel and must not let write to a now-invalid PA. The fence-completion condition is already specified as `tlbi_sync_comp` (ADR 0021 C3.6 = gem5's `TLBI_EXT_SYNC_COMP` reply).
_Avoid_: proposing squash as a fix for the stale path without an order position for the trigger — and note B9's defect is closed by `§20 G-30`, not by this.

**A faulting vector store clips at the producer *and* at the retry (ADR §20 G-32)** → StoreUnit §3.1a; PSQ §3.9.

**The load side gets its own age-key width (ADR §20 G-33)** → Block §2; RAR §3.3.

**`kill_real_complete` gets the identity it was always missing (ADR §20 G-34)** → LRQ §1.1; LRQ §1.3.

**Per-cflow partial writeback; the first arrival initialises the rest (ADR §20 G-35)** → MergeBuffer §3.1; VLQ §2.

**REGISTERED OPEN — load beat attribution, NOT RULED (§20 G-35's dependency):** a bank-conflict split makes two cflows of one uop share one line, hence the same `(idx, is_frag1)` D-Cache tag; `LoadDCacheResp` carries no bank key and no cflow id, and `MB:83`'s filter is per **uop**. A wrong beat can therefore be placed under correct element lanes **silently**. §20 G-35's partial writeback does **not** close it — it relocates the ambiguity from the MB scatter to the VRF write port. Owner: architect. Blocking. Candidates: at most one outstanding request per `(uop, line)`; or the bank key echoed on the response (a frozen v1 port).

**RAW's store check bypasses the CAM's write latency (ADR §20 G-36)** → RAW §3.3.

**RAR splits allocation width from query width (ADR §20 G-37)** → RAR §3.1; RAR §3.4.

**A squash boundary is a ROB slot; the ROB names the range (ADR §20 G-38)** → Block §6.6; Parent §3.2.

**REGISTERED OPEN — eager cancel vs mark-and-drain (independent of §20 G-38):** `cancel_after` and `redirect_clean` free eagerly, and the eager clear is what `§20 G-3`/`§20 G-16`/`§20 G-18` were built to survive. The **ROB already does the alternative** — `Commit:59`'s `rob_retire_squashed_only` marks and bulk-drains over cycles — so mark-and-drain is the set's own house style, and it would likely *reduce* the live-reference pressure that has produced three review rounds of defects. It is **not ruled** because it costs: every one of the five VSQ-id frontiers needs a "skip squashed" term (an un-freed marked entry is still `allocated` and would hold them — the F1-A wedge class), and the PSQ needs a **free-without-drain** arm, since a squashed store cflow must be discarded and never issued a beat. Both shapes need §20 G-38's boundary keys, so the mapping ruling stands either way.

**§20 G-5's dispatch echo gains its producer — ADR 0033 is integrated (ADR §20 G-39)** → Block §3.5; Parent §1.2b.

**The redirect source is not an LSQ concern (ADR §20 G-40)** → Block §0.

### LSQv2 post-commit audit counts (grill record, 2026-10-11 / 2026-10-14)

**Audit counts:** `cc583ea9d5` (2026-10-11 audit-fix round) — the two post-commit audits found **12 coherence breaks** (coherence audit) and a coverage audit of **7 ADDRESSED · 16 PARTIAL · 12 UNADDRESSED**; `004886cdf8` (2026-10-14 audit-repair round) — **18 findings (9 coherence + 9 coverage)**, all repaired. Full prose lives in `status.md` (2026-10-11 / 2026-10-15 entries); the counts are recorded here so they do not live only in commit messages.

### LSQv2 F6 grill (ADR 0043 §20, 2026-10-16) — the terms this round introduced

**§20 G-50 — `free_store` listener on the VSQ FREE/DEALLOC edge; Parent order 8b fires for squashed pre-STA uops too** → PSQ §1.1; VSQ §3.2; Parent §1.2b.

**§20 G-51 — LoadUnit parks at s3 until its RAR slot is valid** → LoadUnit §3.4; RAR §2/§3.

**§20 G-52 — multi-call NOT allowed; `write_addr`/`alloc_tlb_txn` multi-interface, `fu_real_complete` consolidated `vec[W]`** → PSQ §1.1/§1.3/§2; StoreUnit §1.2/§3.2; Block §3.1.

**§20 G-53 — `set_can_wb` per-cycle number ≥ store retire number per cycle; per-entry retired recording stays open** → VSQ §1.2; PSQ §1.1.

**§20 G-54 — `uop_drained` bound = PSQ pop rate, one vec call up to N `vsq_id`s** → PSQ §3.5; VSQ §3.2.

**§20 G-55 — `reserve_credits` bound = draw rate, one vec call up to 2 (`vsq_id`, `nsLsElem`) pairs** → PSQ §1.1/§3.0.

**§20 G-56 — vector-pattern principle: one call/cycle, fixed-width vec with valid bits, never a variable-length list** → Block §0.

**§20 G-57 — commit load/store retire numbers are configurable; commit width unchanged** → Commit §6.1; Block §2.

### Sbuffer / Write-Merge-Buffer Grilling (2026-11-06)

**Sbuffer (write merge buffer)**:
The L1D-owned intake structure that absorbs stores at the L1D store port, merges same-cacheline stores into one cacheline-sized write in program order (later-wins per overlapping byte), and drains free-order across lines to PL2. It is the freshest-write view: loads, probes, and the TB `peek_line` read through it via byte-level overlay. Reference model: XiangShan Sbuffer (LSQ spec §6.7). Decision record: `superpowers/plans/2026-11-06-plan-set-sbuffer-write-merge-buffer.md`.
_Avoid_: "cacheline size write merge buffer" (use Sbuffer), "PL2 Sbuffer" (ownership is L1D since 2026-11-06; the old §10 note said PL2 — superseded), "store buffer" (that name belongs to the SQStore/WriteBack pending structures and to XiangShan's differently-placed buffer)

**Absorb-completion**:
`StoreDCacheResp` fires when the Sbuffer accepts the store (accept + FIFO transit). It certifies absorption and program-order merge, NOT presence in the cache arrays or PL2. Durability for fences is "Sbuffer empty" (`has_stores_to_wb`). Supersedes the old "uniform completion = PL2 merge" (P1) guarantee.
_Avoid_: "store completes at PL2 merge" (pre-2026-11-06 semantics), "resp ⇒ written into dcache/pl2"

**Masked cacheline write (drain write)**:
The Sbuffer→PL2 drain unit: `{line_addr, 512-bit data, 64-bit byte mask}`. `mask == all` is a full-line overwrite (generalized ZERO form: install dirty, no memory fetch); a partial mask byte-merges (fetch-merging one STORE-class MSHR if PL2 lacks the line). Fire-and-forget: no per-drain response.
_Avoid_: "cacheline write" alone (ambiguous with the writeback — the writeback is a different, memory-bound 64B write), "store request" for this unit

**Byte-level overlay (freshest-view forwarding)**:
The read semantics of the write path: array line content overlaid with the Sbuffer entry's masked bytes (buffer wins where masked, arrays fill the rest — words may be half/half). Not a hit-priority mux. Applied to load-hit extraction, load-miss response relay, VAProbe words, and `peek_line`. WAR-safety rests on the retire-gated PSQ drain (buffered stores are older than every unresponded load).
_Avoid_: "Sbuffer hit takes priority" (it is a per-byte merge, not a word-level priority)

**ORDERED entry**:
An Sbuffer entry (barrier/release store) marked to drain only when it is the oldest live entry — the successor of the `resp_frontier` barrier gate, which provably weakened once absorb-completion landed (resp no longer proves drain). Preserves "release store cannot become visible before the older stores it covers" under free cross-line drain.
_Avoid_: "barrier waits for drain-all" (only the marked line waits for older lines; other lines drain freely)
