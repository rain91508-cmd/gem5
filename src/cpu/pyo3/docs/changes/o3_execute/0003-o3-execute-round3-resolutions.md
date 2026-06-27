# O3 Execute CL Spec — Round 3 Review Resolutions

> **Round:** 3
> **Reviews:** `docs/reviews/o3e_3/*.md` (11 block reviews)
> **Responses:** `docs/reviews/o3e3_response/*.md` (11 sub-agent responses)
> **Prior rounds:** [0001-o3-execute-review-resolutions.md](0001-o3-execute-review-resolutions.md), [0002-o3-execute-round2-resolutions.md](0002-o3-execute-round2-resolutions.md)
> **ADRs created:** 0010 (per-class WritePorts), 0011 (IQ owns iq_to_exec), 0012 (pure compute, trap at Commit), 0013 (full TLBI controller)

---

## 1. Process

1. 11 sub-agents independently investigated reviews for each block (Dispatch, FUPool, IEWControl, IEW, IQ, LSQ, MemDepUnit, PhysRegFile, ReadOperand, Scoreboard, WriteBack).
2. Each agent wrote a structured response to `docs/reviews/o3e3_response/{Block}_Review_Response.md` assessing: (a) cross-block conflict validity + HW-friendliness, (b) other issue validity + deviation justification.
3. Two reviews were **REJECTED as stale** (MemDepUnit — pre-round-2 snapshot, 11/13 already fixed; FUPool — all 12 issues already resolved in round 2).
4. 13 cross-block conflicts consolidated; 7 hard-to-decide issues grilled with the user via grill-with-docs skill.
5. Decisions applied to CL specs.

---

## 2. Hard-to-Decide Issues (User-Arbitrated)

### B — PhysRegFile WritePorts: Per-Class Derived

**Conflict:** PhysRegFile §7 set `WritePorts[*] = WritebackWidth` (uniform). Review flagged this as over-provisioned for classes written by few clusters and under-provisioned for classes written by many.

**Decision:** Per-class derived: `WritePorts[class] = min(WritebackWidth, Σ IssueWidth_c for clusters writing to class)`.

**Cluster → class mapping:**
| Class | Writing Clusters | WritePorts |
|-------|------------------------------|
| IntReg | Int, Branch, Mem | min(WBWidth, IssueWidth_Int + IssueWidth_Branch + IssueWidth_Mem) |
| FloatReg | Float, Mem | min(WBWidth, IssueWidth_Float + IssueWidth_Mem) |
| VecReg | Vector, Mem | min(WBWidth, IssueWidth_Vector + IssueWidth_Mem) |
| CCReg | Int, Float | min(WBWidth, IssueWidth_Int + IssueWidth_Float) (0 for RISC-V) |
| VecElem | Vector | min(WBWidth, IssueWidth_Vector) |
| VecPred | Vector | min(WBWidth, IssueWidth_Vector) |
| Mat | Vector | min(WBWidth, IssueWidth_Vector) |

WriteBack → PhysRegFile interface becomes per-class with a crossbar router.

**ADR:** [0010-per-class-writeports.md](adr/0010-per-class-writeports.md)

---

### C — wbOutstanding Leak Fix (IQ C3)

**Bug:** IQ spec §5.4 skipped `state_wbOutstanding -= 1` for squashed multi-cycle completions (CAM entry cleared by squash, so the `if not entry.valid: continue` path skipped the decrement). This permanently breaks drain detection after any squashed multi-cycle op.

**Root cause:** IQ's seqnum CAM stores only `{cluster_id, cluster_iq_idx}` — not `op_latency`. Once squash clears the CAM entry, the IQ cannot tell whether the completing op was multi-cycle.

**Decision:** Extend WriteBack→IQ `wb_wake_seqnum` interface with a `decr_wb_outstanding` bit (1 if this completion is for a multi-cycle op, i.e., `op_latency > 1`). WriteBack knows `op_latency` from its in-flight table. IQ decrements `state_wbOutstanding` whenever the bit is set, regardless of CAM validity or squash state — matching gem5's unconditional `--wbOutstanding` at `inst_queue.cc:830`.

**Interface change:**
- WriteBack §1.7: add `wb_wake_decr_wb_outstanding[WritebackWidth]` to the `wb_wake_seqnum` CallerIfcCL payload.
- IQ §3.2: extend `wakeDependents(completed_seqnum, decr_wb_outstanding)` CalleeIfcCL.
- IQ §5.4: apply `state_wbOutstanding -= 1` whenever `decr_wb_outstanding` is set, even for invalid CAM entries.

---

### F — failure_type in dcache_resp (LSQ 3.3)

**Issue:** LSQ classified dcache_resp failures using `state_cacheBlocked` (a registered signal, 1-cycle lag). Review proposed carrying `failure_type` explicitly in `dcache_resp`.

**Decision:** Add 2-bit `failure_type ∈ {None, Retry, Block}` to `dcache_resp` CalleeIfcCL. D-Cache populates the field; LSQ classifies on it directly. Refines ADR 0004's "failure-type field" concept to a per-response field.

**Cross-block:** D-Cache spec must define this when written.

---

### G — Full TLBI Controller Integration (LSQ 3.6)

**Issue:** LSQ spec references TLBI/stale-translation behavior but defines no interface. ADR 0005 includes TLBI in scope. No peer TLBI controller spec exists.

**Decision:** Full TLBI controller integration in the baseline CL model. Add both `tlbi_inv` (CalleeIfcCL → LSQ) and `tlbi_sync_comp` (CallerIfcCL from LSQ) interfaces. A separate TLBI controller block spec must be written.

**ADR:** [0013-full-tlbi-controller.md](adr/0013-full-tlbi-controller.md)

---

### H — IQ↔ReadOperand Interface: IQ Owns iq_to_exec

**Conflict:** ReadOperand §1.1 claimed ownership of the `iq_to_exec` pipeline register; IQ §3.4 defined a `CallerIfcCL` issue interface that pushes a registered bundle. These contradict each other.

**Decision:** CallerIfcCL, IQ owns the pipeline register. IQ writes the bundle in cycle N via `@update_once`; ReadOperand consumes `fromIQ[]` at cycle N+1 (Execute cycle). ReadOperand §1.1/§2.1 must be updated to consume `fromIQ[]` instead of owning `iq_to_exec`.

**Note:** This adds 1 extra cycle vs gem5 if `issueToExecuteDelay > 1` (gem5's pipeline register is inside the TimeBuffer, so ReadOperand reads it directly; the CL model adds a CallerIfcCL hop). For `issueToExecuteDelay == 1` (the common case), behavior is identical.

**ADR:** [0011-iq-owns-iq-to-exec.md](adr/0011-iq-owns-iq-to-exec.md)

---

### I — All Pure compute(), Trap at Commit

**Issue:** ReadOperand and FUPool specs passed `DynInst`/`monolithic` flag on `fu_operand` interface, implying some ops fall back to `execute(xc)`. Investigation of pyisa framework found dual methods: `compute(operands)` (pure) and `execute(xc, trace_data)` (monolithic). 10 categories used monolithic fallback.

**Decision:** All pure `compute()`, no `DynInst`/`xc` on `fu_operand`. 9 of 10 monolithic-fallback categories are pure-able:
- CSR, FENCE, ZCMP_MV, PSEUDO_OP, VSETVL — pure arithmetic / no-ops
- AMO, LR/SC — LSQ handles Phase B2 memory access
- ZCMP_STACK — LSQ + multi-reg writeback
- VEC_* — vector unit (pure vector arithmetic)

SYSTEM_PRIV (ECALL/MRET/SRET/WFI/trap) cannot be pure (requires CSR write + PC redirect). Handled by: FUPool's compute() returns a trap-detect bit; WriteBack forwards it to IEWControl; Commit executes the trap via ExecContext.

**ADR:** [0012-pure-compute-trap-at-commit.md](adr/0012-pure-compute-trap-at-commit.md)

**Separate task:** Write pyisa requirement spec for implementing pure `compute()` for the 10 categories.

---

### P — ReadOperand C1: rf_read_req Timing (Resolved by H)

**Issue:** ReadOperand §1.1 drove `rf_read_req` from `iq_issue_*` at Issue cycle, but consumed `rf_read_data` alongside `fromIssue[]` at Execute cycle — timing mismatch.

**Resolution (by H):** With IQ owning the pipeline register and ReadOperand consuming `fromIQ[]` at Execute cycle, `rf_read_req` is driven from `fromIQ[]` at Execute cycle. Both request and data are now at Execute cycle — consistent. Matches gem5's behavior (operands read at execute time via ExecContext).

---

## 3. Clear Cross-Block Conflicts (Agent-Agreed)

### CB-1 — PhysRegFile WritebackWidth Ambiguity
**Resolution:** Subsumed by B (per-class WritePorts).

### IEWControl C2 — Mispredict Routing (WriteBack → IEWControl)
**Resolution:** WriteBack must add `wb_mispredict_valid`, `wb_mispredict_inst`, `wb_branch_taken` outputs to IEWControl (IEWControl §1.5 already expects them). Deliberate adaptation per ADRs 0006/0007/0009 — FUPool detects mispredict in Phase B, WriteBack forwards it, IEWControl originates squash.

### IEWControl C3 — SC Signal Direction
**Resolution:** IEWControl's view is correct — `ic_sc_complete` and `ic_sc_fault` are WriteBack → IEWControl (events originate in WriteBack's LL/SC check). WriteBack §1.9 has the direction reversed; must be fixed. The `ic_` prefix is a naming inconsistency (should be `wb_sc_*`), but renaming is deferred to avoid churn.

### IEWControl C9 / IEW 1.1 — has_stores_to_wb
**Resolution:** Out of scope for WriteBack. `has_stores_to_wb` is LSQ → Commit direct (store writeback datapath bypasses WriteBack per gem5 `iew.cc:593-618`).

### IQ H1 — IQ↔MemDepUnit Interface (DynInst vs Field Bundles)
**Resolution:** MemDepUnit spec is more HW-friendly (explicit field bundles). IQ must conform — replace `DynInst` pass-through with `{seqnum, tid, pc, isStore, isLoad, isAtomic, isBarrier, isSpeculative}` field bundle on the IQ→MDU interface.

### IQ M1 — Parent Spec regScoreboard Init Contradiction
**Resolution:** Parent `O3_Execution_Spec.md` §2.2 L133 contradicts IQ spec. Fix parent spec to match IQ: `regScoreboard` initialized to 0 (all busy) at reset, per gem5 `inst_queue.hh:527-533`.

### LSQ C-LSQ-1 — LSQ Placement vs ADR 0007
**Resolution:** Parent `O3_Execution_Spec.md` §1.2/§1.4 places LSQ inside IEW (gem5 C++ ownership). ADR 0007 makes LSQ a sibling. Fix parent spec to match ADR 0007.

### IEW 3.2 — ic_squash vs bc_iew_squash (Dispatch Skid Clear)
**Resolution:** Dispatch's design is gem5-faithful — `bc_iew_squash` drives skid clear directly (per `iew.cc:727-738`). IEWControl's `ic_squash` broadcast drives the other sub-blocks (IQ, LSQ, FUPool, ReadOperand, WriteBack) but NOT Dispatch's skid clear. Update IEW overview §2.5 and IEWControl §1.3/§3.3 to remove Dispatch from `ic_squash` consumer list.

### IEWControl C7 — bc_iew_squash_seqnum
**Resolution:** Add `bc_iew_squash_seqnum[MaxThreads]` to IEWControl §1.2 backward-bus input (Commit's `doneSeqNum`). Used to broadcast `ic_squash_seqnum` to IQ/LSQ/FUPool. Matches gem5 `iew.cc:446`.

---

## 4. Internal Fixes by Block

### Scoreboard (1 Medium INVALID, 6 Low/Nit VALID)
- No changes for the INVALID Medium (review wrong about rename-vs-iew tick ordering — `rename.tick()` at `cpu.cc:386` runs BEFORE `iew.tick()` at `cpu.cc:388`).
- 6 Low/Nit fixes: documentation clarifications.

### PhysRegFile (6 issues VALID)
- Apply per-class WritePorts (decision B).
- CB-1 subsumed by B.

### MemDepUnit (REJECT — stale review)
- 11/13 already fixed in round 2. 2 fabricated C++ citations. No changes.

### FUPool (REJECT — all already resolved)
- All 12 issues already resolved in round 2. 1 optional minor addition: `fu_drained` output bit.

### LSQ (1 CRITICAL, 1 HIGH, 3 cross-block)
- **CRITICAL:** DTLB translation continuation path missing — spec clears `pending_exec_load/store` without saving execute args. Fix: add `Translated` FSM state to save args across DTLB translation.
- **HIGH:** Violation-scan guard bug — `not le.possible_load_violation` should be `not le.strictly_ordered` per `lsq_unit.cc:539`.
- Apply failure_type (decision F).
- Apply TLBI interfaces (decision G).

### IEW (5 internal, 1 cross-block)
- 5 internal fixes (documentation/clarification).
- ic_squash conflict resolved (Dispatch gem5-faithful).

### IQ (4 Critical, 3 cross-block)
- **C1:** Cross-queue arbiter `cluster_skip` over-skips — fix to per-(cluster, op_class) skip mask.
- **C2:** `pop_oldest` on FUPool — remove; use local `peek_idx` advance.
- **C3:** wbOutstanding leak — fix with decr bit (decision C).
- **C4:** IQ entries never freed — add free-list recycling in commit/squash.
- Apply MDU field bundles (IQ H1).
- Apply per-class WritePorts cross-reference (decision B).

### IEWControl (20 VALID, 3 PARTIALLY VALID, 4 HIGH blockers)
- **C1:** Violation payload missing 3 fields + no IQ forwarding — add `ic_violation_*` outputs to IQ.
- **C2:** Mispredict signals from WriteBack — add inputs (decision IEWControl C2).
- **CR1:** Squash boundary is LOAD seqnum not store — fix `issue_squash` boundary.
- **CR2:** cacheUnblocked source is LSQ not D-Cache — fix signal source.
- Apply ic_squash fix (IEW 3.2).
- Apply bc_iew_squash_seqnum (IEWControl C7).
- Fix SC signal direction (IEWControl C3).

### Dispatch (13 issues VALID, 2 Critical)
- **C1:** Pop-before-dispatch — fix to peek-then-pop per `iew.cc:901/1089`.
- **C2:** Atomics missing from SQ accounting — fix to `isStore() || isAtomic()` per `iew.cc:459-461`.
- Concurs with IEW on ic_squash conflict.

### ReadOperand (1 Critical, 2 cross-block)
- **C1:** rf_read_req timing — resolved by H (drive from `fromIQ[]` at Execute cycle).
- Apply IQ↔ReadOperand interface (decision H).
- Apply pure compute (decision I — no DynInst on fu_operand).

### WriteBack (3 HIGH, 6 MEDIUM, 4 LOW — all VALID)
- **H1:** Add `wb_mispredict_*` outputs to IEWControl (IEWControl C2).
- **H2:** Add branch metadata on `fu_complete` (FUPool must produce it).
- **H3:** Fix writeback filter — always advance, gate only wake/setReg per `iew.cc:1387,1398,1405`.
- Apply per-class WritePorts (decision B).
- Apply wb_wake_seqnum decr bit (decision C).

---

## 5. Spec Files Affected

| Spec | Changes |
|------|---------|
| PhysRegFile_Block_Spec.md | Per-class WritePorts (B); §7 derivation table |
| WriteBack_Block_Spec.md | Per-class write interface (B); wb_mispredict_* outputs (IEWControl C2); wb_wake_decr_wb_outstanding (C); branch metadata on fu_complete (H2); writeback filter fix (H3) |
| IQ_Block_Spec.md | C1 per-(cluster,op_class) skip; C2 remove pop_oldest; C3 wbOutstanding decr bit; C4 entry recycling; MDU field bundles; wakeDependents interface extension |
| ReadOperand_Block_Spec.md | Consume fromIQ[] (H); rf_read_req from fromIQ[] (P/C1); no DynInst on fu_operand (I); NoNeedFU handling |
| FUPool_Block_Spec.md | Optional fu_drained bit; branch metadata on fu_complete; pure compute interface (I) |
| IEWControl_Block_Spec.md | C1 violation payload + IQ forwarding; C2 mispredict inputs; CR1 squash boundary; CR2 cacheUnblocked source; ic_squash fix; bc_iew_squash_seqnum; SC direction fix |
| IEW_Block_Spec.md | ic_squash fix (§2.5); 5 internal clarifications |
| Dispatch_Block_Spec.md | C1 peek-then-pop; C2 atomics in SQ accounting; ic_squash confirmation |
| LSQ_Block_Spec.md | CRITICAL DTLB continuation; HIGH violation-scan guard; failure_type (F); TLBI interfaces (G) |
| Scoreboard_Block_Spec.md | 6 Low/Nit documentation fixes |
| O3_Execution_Spec.md | regScoreboard init (IQ M1); LSQ placement (C-LSQ-1); NoNop accuracy |
| MemDepUnit_Block_Spec.md | No changes (stale review) |

---

## 6. New ADRs

| ADR | Title | Decision |
|-----|-------|----------|
| 0010 | Per-class WritePorts | `WritePorts[class] = min(WritebackWidth, Σ IssueWidth_c)` per-class derived |
| 0011 | IQ owns iq_to_exec | CallerIfcCL issue interface; IQ owns pipeline register; ReadOperand consumes fromIQ[] |
| 0012 | Pure compute, trap at Commit | All FU ops use compute(operands); SYSTEM_PRIV trap-detect bit → Commit |
| 0013 | Full TLBI controller | Full TLBI integration in baseline; tlbi_inv + tlbi_sync_comp interfaces; peer spec needed |
