# FUPool Block — Block Specification

> **Revision:** 2026-10-30 spec resync — rewritten to a single normative model per the
> ADR/grilling record (ADR 0025/0027/0028/0030/0031/0033/0034/0040/0042, pyisa ADR
> 0002/0003, o3_execute CONTEXT.md grilling decisions, and the 2026-08/09 plan-set
> rulings). Superseded pre-ADR text (WriteBack CAM, `ro_inst_executed`,
> `fu_or_lsq_done_idx`, down-counter/`unitBusy`/`freeFU` model, eager-free squash) has been
> **removed from the normative body** and indexed in §11. Open items are marked **OPEN-n**
> and collected in §10.

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (datapath):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (control plane):** [IEW_Block_Spec.md](IEW_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md)
> **Sibling specs (shared resources):** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **Architectural ADRs (o3_execute):** [ADR 0002 — registered completion](../superpowers/o3_execute/adr/0002-fupool-registered-completion.md), [ADR 0006 — FUPool owns Phase B compute](../superpowers/o3_execute/adr/0006-fupool-owns-phase-b-compute.md), [ADR 0008 — separated IQ + FU clusters](../superpowers/o3_execute/adr/0008-separated-iq-fu-clusters.md), [ADR 0009 — completion routing via WriteBack](../superpowers/o3_execute/adr/0009-fupool-completion-via-writeback.md), [ADR 0012 — pure compute(), trap at Commit](../superpowers/o3_execute/adr/0012-pure-compute-trap-at-commit.md), [ADR 0014 — completion FIFO in WriteBack](../superpowers/o3_execute/adr/0014-completion-fifo-in-writeback.md), [ADR 0025 — WriteBack no-CAM](../superpowers/o3_execute/adr/0025-writeback-no-cam-interface-enrichment.md), [ADR 0027 — STA/STD decomposition](../superpowers/o3_execute/adr/0027-sta-std-store-decomposition.md), [ADR 0028 — combined IQ-entry wakeup](../superpowers/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md), [ADR 0030 — FUPool fires eff_addr directly to LSQ](../superpowers/o3_execute/adr/0030-fupool-fires-effaddr-directly-to-lsq.md), [ADR 0031 — Branch cluster own FU](../superpowers/o3_execute/adr/0031-branch-cluster-own-fu.md), [ADR 0033 — global IQ id + counter-based wakeup](../superpowers/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md) (incl. P3 Round-4 Amendment), [ADR 0034 — SRE lazy squash](../superpowers/o3_execute/adr/0034-squash-range-entry.md), [ADR 0040 — CSR SFU architecture](../superpowers/o3_execute/adr/0040-csr-sfu-architecture.md), [ADR 0042 — position age-keys](../superpowers/o3_execute/adr/0042-seqnum-age-keys-positions.md)
> **pyisa integration ADRs:** [pyisa ADR 0002 — scope boundary](../superpowers/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), [pyisa ADR 0003 — FU integration mechanism](../superpowers/pyisa_Execute_Adaptation/adr/0003-pyisa-fu-integration-mechanism.md)
> **Grilling record:** [o3_execute/CONTEXT.md](../superpowers/o3_execute/CONTEXT.md) ("Fully pipelined FUs", "Completion overflow FIFO in WriteBack", "Lazy squash (no eager-free)", "In-flight tracking (no-CAM)", "WBInfo bundle", "FUPool computes mispredict", "Single VecBits per dest")
> **gem5 reference:** `src/cpu/o3/fu_pool.hh`, `src/cpu/o3/fu_pool.cc`

The FUPool (Functional Unit Pool) is the **Phase B compute owner** of the O3 execution
datapath. It is a datapath sibling of ReadOperand (Phase A), LSQ (Phase B2), and WriteBack
(Phase C), and a child of the O3 Execution block (ADR 0007). Per ADR 0006 it accepts
operand data + the pyisa Instruction object reference from ReadOperand, calls
**`inst.compute(operands)` directly** (pure `compute()`, ADR 0012), calls the per-category
**`extract_results(category, result)`** function (pyisa ADR 0003), and tracks the op to
completion through a per-FU **shift-register pipeline** (CONTEXT "Fully pipelined FUs").

Key architectural facts (each ruled by the cited record):

- **5 separated clusters** (Int, Float, Branch, Vector, Mem), dedicated FUs, no capability
  matrix, no `claimed[]` mask (ADR 0008).
- **All FUs are fully pipelined shift-registers** of depth `opLatency`; `getUnit`'s free
  condition is `in_flight < opLatency`. There is **no `unitBusy` gate, no non-pipelined
  down-counter, no one-op-per-FU restriction** (CONTEXT "Fully pipelined FUs", 2026-07-05
  grilling). Non-pipelined hardware units (IntDiv, FPDiv) are modeled as accepting one op
  per cycle — a documented CL simplification (see §10 OPEN-5).
- **Lazy squash is primary** (pyisa ADR 0002): the IQ marks instructions squashed at issue
  (`fu_operand.squashed`); squashed ops skip `compute()` and take the Q12 fast-dealloc path
  (ADR 0033 §9 + P3 Round-4). There is **no eager-free and no `squash_match`** (CONTEXT
  "Lazy squash (no eager-free)"). `ic_squash` is a *secondary* force-early-complete /
  mark-squashed mechanism keyed on **allocation positions** (ADR 0033 §12 Q16, ADR 0042).
- **Single completion output** `fu_complete` (FUCompleteBundle) to WriteBack (ADR 0009);
  WriteBack is **no-CAM** — all per-instruction metadata rides on the bundle's `wbinfo`
  (ADR 0025). Completion **overflow buffering lives in WriteBack** (ADR 0014); FUPool fires
  all completions per cycle without internal buffering.
- **FU/LSQ owns IQ deallocation + Scoreboard ready** (ADR 0033 §9/§10): at the completion
  cycle N, FUPool fires `fu_real_complete(cluster_id, iq_local_id)` to the IQ parent
  (deallocate + consumer wakeup broadcast) and `sb_setReg(dest_phys_reg)` to the
  Scoreboard. `rf_write` (PhysRegFile value) stays with WriteBack at N+1.
- **Mem-cluster address calc** (ADR 0027/0030): STA/LDA uops compute `eff_addr` here and
  fire it **directly to the LSQ** (`fu_complete_lsq_load` / `fu_complete_lsq_store`);
  STD bypasses FUPool entirely (ReadOperandMem routes it to the LSQ).
- **FUPool has no interface to the PhysRegFile** (Phase A is ReadOperand, Phase C is
  WriteBack, ADR 0006).

---

## 1. Interfaces and Signals

FUPool is a **datapath block**: CalleeIfcCL inputs (`fu_operand`, `getUnit`, `freeFU`,
`ic_squash`) and CallerIfcCL outputs (`fu_complete`, `fu_complete_lsq_load`,
`fu_complete_lsq_store`, `fu_real_complete`, `fu_early_complete`, `sb_setReg`). CL 5-layer
pattern: CalleeIfcCL methods capture into `pending_*` (Layer 1); `@update_once` fires
outputs (Layer 4); `@update_ff` commits pipeline state (Layer 5). `@update_ff` runs BEFORE
`@update_once`; no interface calls inside `@update_ff`.

> **Per-cluster replication:** `getUnit_*`/`freeFU_*`/`fu_operand_*` are replicated per
> cluster `c ∈ {Int, Float, Branch, Vector, Mem}`. `fu_complete` is a single bundle port
> fired once per completing FU (up to `NumFUs_c` fires per cluster per cycle — WriteBack's
> ADR 0014 FIFO absorbs the burst).

### 1.1 ReadOperand → FUPool: `fu_operand` (FUOperandReq, CalleeIfcCL)

One request per Execute slot per cluster (see §10 OPEN-6 on current feed width). The
request carries the **pyisa Instruction object reference** plus packaged operands and
identity/routing fields:

| Field | Type | Description |
|-------|------|-------------|
| `valid` | 1 | Request valid |
| `inst` | object | pyisa Instruction object reference (carries `compute()`, `op_class`, `category`, and decode/execute metadata: `pc`, `npc`, `imm`, `pred_target`, `priv_mode`, `csr_num`, `csr_val`, `csr_write_valid`, `mepc`, `sepc`, `mstatus_pre`, `mstatus_fs`, `mstatus_tvm`, `mstatus_tsr`, `misa_c`, `trigger_snapshot`, `tid`, …) |
| `operands_data[MaxSrcRegs]` | int[] | Packaged source-register values from ReadOperand |
| `op_class` | str | Convenience mirror of `inst.op_class` (cluster tagging) |
| `seqnum` | int | Instruction SeqNum (completion payload + trace) |
| `dest_count` | int | Number of valid destination registers |
| `fu_idx` | int | FU index within the cluster (see §10 OPEN-1: allocation not yet wired) |
| `squashed` | 1 | Squashed-bypass flag (pyisa ADR 0002); set at issue by the IQ's lazy squash check |
| `uop_type` | MemUopType | Mem micro-op type (NONE/STA/STD/LDA/AMO/SC) — ADR 0027/0030 routing |
| `lq_idx`, `sq_idx` | int | LQ/SQ entry indices for LSQ firing (ADR 0030) |
| `rob_idx` | int | ROB slot identity (P1; ROB update match key) |
| `alloc_no` | int | Allocation position — **age key** for squash matching (ADR 0042; P7) |
| `sre_id` | int | SRE epoch id (ADR 0034 lazy-squash cancel) |
| `wbinfo` | WBInfo | Per-instruction metadata bundle (§2.4) |

> **Operand model (important):** FUPool does **not** pass `operands_data` raw to
> `compute()`. It builds a **category-typed `Operands` dataclass** (`_build_operands`,
> §3.2) that combines `operands_data` with instruction attributes (`imm`, `pc`, `npc`,
> `csr_val`, `priv_mode`, `mepc`, `sepc`, `mstatus_tsr`, `old_vl`, `old_vtype`,
> `fence_pred/succ`, …) per pyisa ADR 0003's per-category phase signatures.

> **Squashed bypass (pyisa ADR 0002):** when `squashed=1`, FUPool SKIPS
> `inst.compute(operands)` and `extract_results(...)` and takes the Q12 fast-dealloc path
> (§3.3).

### 1.2 FUPool → WriteBack: `fu_complete` (FUCompleteBundle, CallerIfcCL)

Fired at the completion cycle for every non-LDA/STA completion (and for faulted LDA/STA —
§3.4). Fields (see `interfaces/fu_complete_ifc.py` for the authoritative dataclass):

| Field | Description |
|-------|-------------|
| `valid`, `seqnum`, `tid` | Completion valid, SeqNum (diagnostic/trace payload per ADR 0042), thread id |
| `rob_idx`, `alloc_no`, `sre_id` | Identity: ROB slot match key, age key, SRE epoch |
| `squashed` | Squashed-bypass flag; when 1, WriteBack skips `rf_write`/`wb_rob_update`/`wb_fault`/`wb_csr_write` (ADR 0033 §9) |
| `result_data[MaxDestRegs]` | Arrayed per-dest `{valid, data}` (ADR 0006 D6); multi-dest (AMO, branch-with-link) valid per `dest_count` |
| `dest_count` | Number of valid result entries (latched `fu_dest_count`) |
| `eff_addr` | Mem-cluster effective address (also fired to LSQ per §1.3; carried here for fault_addr/misrouting uses) |
| `fault_detect`, `fault_type`, `fault_info` | Operand-dependent fault + category (§3.5); forwarded to ROB FaultInfo → Commit |
| `branch_taken`, `branch_mispredict`, `actual_target` | Branch metadata — **`branch_mispredict` is computed by FUPool** (§3.2, CONTEXT "FUPool computes mispredict"); `actual_target = Result.new_npc` normalized to unsigned 64-bit (M4) |
| `is_branch` | Resolve-event ground truth, set from the **op class** (CondBranch/DirectBranch), not from `branch_taken` (a not-taken conditional carries a zero target) — ADR 0048 P2.2 |
| `uop_type`, `lq_idx`, `sq_idx` | Mem routing (forwarded) |
| `wbinfo` | WBInfo (§2.4) — includes `new_csr_val` (CSR new value for `wb_csr_write`) |
| `trap_updates` | dict — return-from-trap (mret/sret/mnret) CSR/priv update computed per ADR 0040 Mechanism 1 (§3.5); **computed at execute, applied by Commit at ROB head** |
| `decr_wb_outstanding` | **Vestigial** (ADR 0025 remnant; never set/read after ADR 0033) — see §10 OPEN-4 |

> **Don't-care when `squashed=1`:** `result_data`, `eff_addr`, `fault_*`, `branch_*`,
> `actual_target` (WriteBack skips them).

### 1.3 FUPool → LSQ: `fu_complete_lsq_load` / `fu_complete_lsq_store` (CallerIfcCL, ADR 0030)

Mem-cluster completions fire `eff_addr` **directly to the LSQ** alongside nothing else for
the normal path (see §3.4 firing matrix):

- `fu_complete_lsq_load(lq_idx, eff_addr, tid, squashed, predicated=False, cluster_id, iq_local_id)` —
  LDA/AMO → `lsq.execute_load`. `cluster_id`/`iq_local_id` replace ADR 0030's original
  `inst_list_idx` argument (ADR 0033 §10: the LSQ fires `fu_real_complete` for LDA at load
  completion).
- `fu_complete_lsq_store(sq_idx, eff_addr, tid, squashed, cluster_id, iq_local_id)` —
  STA/AMO/SC → `lsq.execute_store_addr`.

AMO fires **both** (one eff_addr → LQ old-value read + SQ write). STD never reaches FUPool
(ReadOperandMem routes store data directly to the LSQ). Note: ADR 0030's "fires alongside
the existing `fu_complete`" wording is narrowed by the ADR 0033 §9 memory-uop lifecycle —
for normal LDA/STA the FU completion is the LSQ firing only (the load value returns via
`lsq_execute_resp`; STA has no reg dest); `fu_complete` is fired instead only for
**faulted** LDA/STA (§3.4).

### 1.4 FUPool → IQ parent: `fu_real_complete` / `fu_early_complete` (CallerIfcCL, ADR 0033)

- `fu_real_complete(cluster_id, iq_local_id)` — fired at the completion cycle N for
  non-squashed, non-LDA, non-STA/STD completions; and at the **issue cycle** for
  squashed fast-path ops and STA/STD (dealloc-at-issue, §3.3). The IQ parent deallocates
  the producing entry and broadcasts `consumer_mask & ~acked_mask` wakeup.
- `fu_early_complete(cluster_id, iq_local_id, producer_seqnum)` — speculative early-ack
  (ADR 0033 §12). In the current model it is fired **only** as the Q16 force-early-complete
  on squash boundary match (§3.4.3); the scheduled fixed-latency early-ack
  (`max(issue, issue + opLatency − ISS_LAT)`) is not implemented in FUPool — see §10 OPEN-2.
  `producer_seqnum` is a D4-race defense (stale-slot suppression), not a mask key.

### 1.5 FUPool → Scoreboard: `sb_setReg` (CallerIfcCL, ADR 0033 §10)

`sb_setReg(dest_phys_reg)` fired per destination at the completion cycle N (same cycle as
`fu_real_complete`). Gated `not squashed` (squashed completions suppress `sb_setReg` —
the old phys reg was restored by `setRegSquash`). Skipped for LDA (LSQ owns `sb_setReg` at
load completion) and STA/STD (no dest). The WriteBack→ReadOperand value-bypass
(`bypass_query`) covers the N-signal / N+1-write gap (ADR 0033 §10).

### 1.6 IEW Control → FUPool: `ic_squash` (CalleeIfcCL)

`ic_squash(tid, seqnum, max_seqnum, boundary_pos, max_sn_pos)` — full-pipeline-flush /
squash-range notification. Matching is in the **position domain** (ADR 0042):
`boundary_pos` is the squash boundary instruction's `alloc_no`; in-flight bundles with
`alloc_no > boundary_pos` are wrong-path. `max_sn_pos` bounds the wrong-path window so
recovery-path bundles (fetched after the redirect) survive. The seqnum `max_seqnum`
argument is retained as payload only. Actions per in-flight bundle (§3.4.3):

| Bundle position | Action |
|---|---|
| `alloc_no == boundary_pos` | Fire `fu_early_complete` immediately (Q16 force-ack) |
| `boundary_pos < alloc_no ≤ max_sn_pos` | Mark `squashed=True` + Q12 fast-path `fu_real_complete` buffering (excl. STA/STD/AMO/SC — see §3.3) |
| `alloc_no > max_sn_pos` | Untouched (recovery path) |

> `ic_squash` without `boundary_pos` is a hard error (P7: the seqnum fallback was removed
> by directive). Note: this is a *marking* mechanism — FU computation is not cancelled;
> bundles continue through the pipeline and complete as `squashed=True`.

### 1.7 `getUnit` / `freeFU` (CalleeIfcCL, per cluster) — **status: designed, not wired (OPEN-1)**

`getUnit(op_class) → FUAllocResp{valid, fu_idx, no_capable, busy, op_latency,
actual_latency, pipelined}` is the combinational allocator of §3.1 (free-list scan +
round-robin). **In the current integrated model the IQ does not call it** — issue passes
`fu_idx=0` ("FU allocation deferred", `int_iq_cl.py:1032`) and all instructions of a
cluster execute on FU 0's pipeline. The allocation subsystem (§3.1) is exercised only by
block tests. `freeFU(fu_idx)` is a no-op in the fully-pipelined model. Whether to wire
real FU allocation or formally descope it is **undecided** — see §10 OPEN-1.

### 1.8 Eliminated interfaces (do not implement)

| Interface | Eliminated by | Note |
|---|---|---|
| WriteBack in-flight CAM ("CAM key = seqnum") | ADR 0025 | `wbinfo.dest_phys_reg` rides the bundle |
| `ro_inst_executed` | ADR 0025 | Completion arrival IS the executed signal |
| `fu_or_lsq_done_idx` + `instList` + `completionInstListIdx` | ADR 0028 | IQ entry freed via `fu_real_complete` (ADR 0033 §9) |
| `wb_wake_seqnum` / `wb_wake_destreg` | ADR 0028 → ADR 0033 §10 | Wakeup = `consumer_mask` broadcast at `fu_real_complete` |
| eager-free `squash()`/`squash_match` | pyisa ADR 0002 + CONTEXT "Lazy squash" | Lazy squash is primary |
| `ic_drain` / `fu_drained` | dead-port sweep 2026-10-01 | Drain coordination is IEW-owned |
| `opClass → compute_func` dispatch table | pyisa ADR 0002 | `inst.compute(operands)` is a direct method call |
| `trap_detect` on `fu_complete` | pyisa ADR 0002 (refines ADR 0012) | Replaced by `fault_detect`/`fault_type` + `op_class` at Commit |

---

## 2. Internal Data Structures

### 2.1 Cluster Structure (ADR 0008)

| Cluster | OpClasses | Dedicated FUs (params.py) |
|---------|-----------|---------------------------|
| Int | IntAlu, IntMult, IntDiv | IntALU ×4 (lat 1, pipelined), IntMult ×1 (lat 3), IntDiv ×1 (lat 20) |
| Float | FloatAdd/Cmp/Cvt/Misc, FloatMult/MultAcc, FloatDiv/Sqrt | FPAdd ×2 (lat 4), FPMult ×1 (lat 4), FPDiv ×1 (lat 12) |
| Branch | CondBranch, DirectBranch, IprAccess, SYSTEM_PRIV_ROUTE, SYSTEM_FENCE_I, CSR_* | BranchFU ×2 (lat 1), CsrSFU ×1 (lat 1) — ADR 0031 + ADR 0040 |
| Vector | VecALU/VecMult (SimdAdd placeholder) | VecALU ×2 (lat 1), VecMult ×1 (lat 4) |
| Mem | MemRead/MemWrite/FloatMemRead/FloatMemWrite + LSU_* categories | AddressCalcFU ×5 (lat 1) = LoadPorts(3) + storeAddrPorts(2) |

- Branches/jumps own their FU in the Branch cluster via decoder opClass split
  (CondBranchOp/DirectBranchOp, ADR 0031).
- The **CSR SFU** (ADR 0040) is the only FU that touches the CSR space; it accepts
  IprAccess (ECALL/EBREAK/CSRR*/WFI), SYSTEM_PRIV returns (MRET/SRET/MNRET), fence.i and
  the CSR_* pyisa categories.
- Memory ops compute **address only** here (Phase B); the access itself is LSQ Phase B2.
- No FU sharing across clusters (ADR 0008 trade-off: simpler arbitration, area cost).

### 2.2 Per-FU Shift-Register Pipeline (CONTEXT "Fully pipelined FUs")

Each FU `fu` owns a shift-register `state_pipeline[cluster][fu][0..MaxOpLatency-1]`; each
stage holds one `FUCompleteBundle` (`valid=False` = empty). Only stages `0..opLatency-1`
of that FU are meaningful.

- **Compute-latch insert:** `pending_compute[cluster][fu]` (Layer 1 capture from
  `fu_operand`) is shifted into stage 0 by `@update_ff`.
- **Advance:** all stages shift one position per cycle; when the tail stage
  (`opLatency-1`) is valid it is swapped into `state_complete[cluster][fu]` and
  `in_flight[fu] -= 1`.
- **Completion hold:** `state_complete[cluster][fu]` is the registered completion slot read
  by `@update_once` (`up_fire_completions`) to fire the §1.2–§1.5 outputs. The
  `pending_complete_fired` flag (set at fire, consumed at the next edge) recycles the slot
  before the next tail swap (R15 pattern) — this admits back-to-back completions.
- **`in_flight[cluster][fu]`** = number of valid pipeline entries; the allocation free
  condition is `in_flight < opLatency` (§3.1).
- **`state_rr_ptr[cluster]`** — round-robin allocation pointer (advanced per allocation).

> The full completion payload (§1.2 fields) lives **per pipeline stage**, so the FU
> itself is the completion state — there is no separate counter/seqnum register set
> (supersession: §11 item 5). Per-cluster field gating (e.g. `eff_addr` only in Mem,
> branch metadata only in Branch) is recommended for RTL area; squash-compare truncation
> guidance is in §4.3.

### 2.3 Allocation State (per cluster) — see §10 OPEN-1

`capabilityList[opClass]`, `maxOpLatencies[opClass]`, per-FU supported-opclass lists and
per-FU `opLatency`/`pipelined` metadata (construction-time constants, §8.2). The
round-robin free-list scan design is in §3.1.

### 2.4 WBInfo Bundle (ADR 0025 + CONTEXT)

`{tid, dest_phys_reg[MaxDestRegs], flags, csr_num, csr_write_valid, cluster_id,
iq_local_id, new_csr_val}` — decode-scope fields WriteBack needs, extracted from the
Instruction object by ReadOperand at Phase A and forwarded by FUPool on `fu_complete`.
`new_csr_val` is written by FUPool (the computed new CSR value for `wb_csr_write`).
No Instruction object reaches WriteBack; no CAM lookup is needed.

### 2.5 Pending Buffers (Layer 1 → Layer 5)

| Buffer | Written by | Consumed by |
|---|---|---|
| `pending_compute[cluster][fu]` | `fu_operand` | `@update_ff` pipeline insert |
| `pending_fast_path_completes[]` + count | `fu_operand` (squashed/STA/STD) and `ic_squash` | `@update_ff` commit → `state_fast_path_completes` → `up_fire_completions` fires `fu_real_complete` (R24: fixed-size pre-allocated buffer, no `.append`) |

The fast-path buffer is registered (pending → state at the edge) to break the same-cycle
`fu_operand → up_fire_completions` dependency (`M(fu_complete) < M(bypass_query)` in
WriteBack stays satisfiable).

---

## 3. Functionalities

### 3.1 FU Allocation — `getUnit` (per cluster) — designed behavior; see §10 OPEN-1

```
def getUnit(op_class) -> resp:                    # combinational CalleeIfcCL
    if no FU in this cluster supports op_class:
        return { no_capable: 1 }
    freeMask = supportedMask[op_class] & (in_flight[fu] < opLatency[fu]) & ~already_selected
    fu = round_robin_priority_encode(freeMask)    # per-slot masking for same-cycle multi-issue
    if fu is None: return { busy: 1 }
    return { fu_idx: fu, op_latency: maxOpLatencies[op_class],
             actual_latency: opLatency[fu], pipelined: True }
```

The allocator is combinational (same-cycle return); persistent state (`in_flight`,
`state_rr_ptr`) advances at the edge. Per-slot masking (`already_selected` = FUs picked by
earlier issue slots this cycle) requires the IQ to call `getUnit` in issue-slot order.
Allocation is decoupled from compute: `getUnit` at issue (cycle N), `fu_operand` at
Execute (N+D), pipeline insert at the (N+D) edge.

### 3.2 Phase B Compute — `fu_operand` (per cluster)

On `fu_operand` (Execute cycle), per request:

```
1. bundle = pending_compute[cluster][fu_idx]; clear stale branch metadata
2. if squashed:                                    # Q12 fast path (§3.3) and RETURN
       latch identity fields, squashed=True, dest_count=0;
       buffer fu_real_complete fast-path (excl. STA/STD/AMO/SC); return
3. operands = _build_operands(inst, operands_data)  # category-typed Operands (pyisa ADR 0003)
4. try: result = inst.compute(operands)             # pure compute, ADR 0012
   except IllegalInstFault: result = <fault result, FAULT_TYPE_ILLEGAL_INSTRUCTION>
5. Post-compute legality/trap refinements (§3.5):
   - FS=off trap; CSR legality (is_write = inst.csr_write_valid); TVM gating
   - ADR 0040 trap_updates for return-from-trap (mret/sret/mnret)
6. extracted = extract_results(category, result)     # pyisa ADR 0003
   - actual_target &= (2^64-1)                       # M4 unsigned PC normalization
   - MRET + misa.C==0: actual_target &= ~0x2         # IALIGN mepc[1] mask
   - ma_fetch: target 2-mod-4 with misa.C==0 → fault (FAULT_TYPE_MISALIGNED_FETCH)
7. Arrayed packaging: result_data[d] = {valid: d<dest_count, data: dest_vals[d]}
   - NaN-boxing (write side, by DEST FORMAT — D8 width-generalized 2026-11-23):
     16-bit half float dests |= 0xFFFFFFFFFFFF0000 (Zfh); 32-bit single float
     dests |= 0xFFFFFFFF00000000; 64-bit double dests untouched
   - fflags dest population + OR-accrual (D9); wbinfo.new_csr_val (+ misa.C WARL guard)
8. branch_mispredict = (actual_target != inst.pred_target)   # FUPool computes (CONTEXT)
   - suppressed when fault_detect (trap owns the redirect) or trigger match
9. Trigger match (§3.5): MCONTROL/MCONTROL6 execute/load/store breakpoints
10. bundle population: identity (rob_idx/alloc_no/sre_id/wbinfo/tid), uop_type/lq/sq
```

> **Mispredict comparison** uses `inst.pred_target` (BPU predicted target via FTQ →
> dispatch), masked to unsigned 64-bit; predicted-not-taken carries `PC+4`. The guard
> "only for ops that produce a control-flow result" prevents non-branch zero-target
> results from spurious mispredicts. `is_branch` is set from the op class (ADR 0048 P2.2),
> not from `branch_taken`.

### 3.3 Squashed Bypass + Q12 Fast Dealloc (pyisa ADR 0002; ADR 0033 §9 + P3 Round-4)

When `fu_operand.squashed=1` (IQ lazy squash check) the compute is skipped and the
instruction takes the **fast deallocation path**: `fu_real_complete(cluster_id,
iq_local_id)` is buffered at the issue cycle (via `pending_fast_path_completes`) instead of
waiting `op_latency`. No `sb_setReg`, no WriteBack bundle, no LSQ interaction.

| Squashed uop | Fast-path `fu_real_complete` | Notes |
|---|---|---|
| Non-mem | yes (at issue) | Q12 base |
| LDA | **yes (at issue)** | Q12-for-LDA (P3 Round-4 drain invariant: an IQ slot is freed only by a `fu_real_complete` for an ISSUED entry); NO `fu_complete_lsq_load` |
| STA / STD | n/a — **deallocated at issue in the IQ** | No phys-reg dest ⇒ `consumer_mask` statically zero (ADR 0033 §9); excluded from the FUPool fast path to avoid stale dealloc on slot reuse (Fix B) |
| AMO / SC | excluded from FUPool fast path | LSQ-owned lifecycle (LQ completion fires `fu_real_complete`) |

`ic_squash`-marked bundles (§3.4.3) follow the same table.

### 3.4 Completion — `up_fire_completions` (`@update_once`) firing matrix

For each `state_complete[cluster][fu].valid`, fire in the completion cycle N (per ADR
0033 §10: `fu_real_complete` + `sb_setReg` at N; WriteBack `rf_write` at N+1):

| Bundle | `fu_complete` (WB) | LSQ firing | `fu_real_complete` | `sb_setReg` |
|---|---|---|---|---|
| non-mem, not squashed | yes | — | yes | yes (per dest) |
| non-mem, squashed | yes (WB drops everything but bookkeeping) | — | (already at issue) | suppressed |
| LDA normal | no | `fu_complete_lsq_load` | **LSQ-owned** (at load completion) | **LSQ-owned** |
| LDA faulted (trigger/FS/…) | yes (fault routing) | no | yes (replicated here) | yes |
| LDA squashed | no | no (Q12-for-LDA) | (already at issue) | suppressed |
| STA normal | no | `fu_complete_lsq_store` | (dealloc-at-issue) | — (no dest) |
| STA faulted | yes (fault routing; store never commits) | no | (dealloc-at-issue) | — |
| AMO | no | `fu_complete_lsq_load` **and** `fu_complete_lsq_store` | LSQ-owned | LSQ-owned |
| SC | no | `fu_complete_lsq_store` | LSQ-owned (SC write dep) | LSQ-owned |
| STD | bypasses FUPool entirely (ReadOperandMem → LSQ) | — | (dealloc-at-issue) | — |

### 3.5 Execute-Time Legality / Trap Refinements (plan-set rulings)

All of the following mutate the compute `Result` fault fields **before** extraction; the
fault flows FUPool → WriteBack (`wb_fault`) → ROB FaultInfo → Commit (mcause=2 unless
noted). Unconditional traps (ECALL/MRET/SRET/WFI) are **not** `fault_detect` — their trap
type comes from `op_class`, read by Commit (pyisa ADR 0002).

| Rule | Semantics | Ruling |
|---|---|---|
| Illegal-instruction conversion | `compute()` may raise `IllegalInstFault` (reserved encodings, e.g. c.unimp→C_addi4spn); converted to a fault result (mcause=2) | plan-set mi-illegal (2026-08) |
| Decoder `unknown` sentinel | no-`compute` inst with `mnemonic=='unknown'` → illegal fault | plan-set Part B |
| FS=off trap | any FP op with `mstatus.FS==OFF` → illegal (RISC-V unpriv §8.1) | plan-set 2026-08-12 FS-trap gap |
| CSR legality | `RiscvISA.validate_csr_access_for_prv(csr_num, is_write=inst.csr_write_valid, current_prv=inst.priv_mode, rv_type=RV64)`; failure → illegal. `inst.csr_write_valid` carries the **exact** funct3/rs1 write semantics (Csrrw/Csrrwi always; Csrrs/Csrrc only when RS1≠0) — set by pyisa `CSROp` format (`standard.isa`) | 2026-08-05 refinement (Trap #5: no parallel whitelist) |
| TVM gating | S-mode + `mstatus.TVM=1`: `sfence.vma` and satp (0x180) access → illegal | plan-set 2026-08-21 bad5 |
| fcsr-family FS=Off trap (F3, 2026-11-19) | fcsr/fflags/frm CSR accesses (0x001/0x002/0x003, read or write) with `mstatus.FS==OFF` → illegal-instruction (Spike `float_csr_t::verify_permissions` parity), reusing the ReadOperand `mstatus_fs` stamp. The FP-op FS=Off row above is unchanged. | ADR 0060 (grill Q4 full package) |
| TSR gating | S-mode + `mstatus.TSR=1`: SRET → illegal (raised inside pyisa `Sret.compute`) | plan-set 2026-08-21 bad5 |
| Trigger match | MCONTROL/MCONTROL6 triggers (action=breakpoint, mode-gated by m/s/u): execute trigger vs `inst.pc`; load/store trigger vs `eff_addr` gated by uop_type (LDA/AMO→load, STA/SC→store). On match: `fault_type=BREAKPOINT` (3) and **branch metadata cleared** (trap owns the redirect) | plan-set 2026-08-13 GRILL DECISION 1 |
| IALIGN mepc[1] mask | MRET with `misa.C==0`: `actual_target &= ~0x2` (priv §3.1.6.4) | plan-set 2026-08-13 mi-mafetch SECONDARY |
| ma_fetch fault | control-flow target 2-mod-4 with `misa.C==0` → `FAULT_TYPE_MISALIGNED_FETCH` (mcause=0, mtval=target) | plan-set 2026-08-13 mi-mafetch GRILL DECISION 3 |
| C-9 misaligned-atomic fault (F4, 2026-11-19) | misaligned **AMO/SC/LR** effective address (`eff_addr % size != 0`, detected in pyisa atomic `compute()`, ADR 0002) → `fault_type=5` (LR, load access fault) / `7` (SC/AMO, store/AMO access fault), mtval=EA (F1 class table). Fault routing only — NO `fu_complete_lsq_*` (the access never reaches the memory system; no partial effect). **Scalar misaligned ld/st do NOT fault** — the ADR-0005/0043 split-and-execute profile is preserved (grill Q1=B); the cosim gold is `rv64gc_zicclsm` (ADR 0013 D20 amendment). Cause numbers per the zicclsm gold: without Zicclsm the same accesses raise 4/6. | plan-set 2026-11-18 grill Q1=B + P5 rulings |
| Return-from-trap state dict | mret/sret/mnret: FUPool **computes** `bundle.trap_updates = {PRV_KEY: new_prv, 0x300: new_mstatus}` (mirror pyisa `do_mret`/`do_sret`; mstatus_pre snapshot from ReadOperand); Commit **applies** at ROB head. Exceptions: no `trap_updates` — the dict is built at Commit head-time from FaultInfo | ADR 0040 Mechanism 1+2 final design (2026-08-21) + plan-set 2026-08-24 head-time trap generator |
| NaN-boxing (D8, width-generalized 2026-11-23) | FP-register reads unbox by FORMAT: 16-bit read of a badly-boxed reg → canonical h-NaN `0x7E00`; 32-bit single read → canonical qNaN on bad box; float-dest writes re-box by dest format: 16-bit `\|= 0xFFFFFFFFFFFF0000`, 32-bit `\|= 0xFFFFFFFF00000000`, 64-bit untouched | plan-set 2026-08-10 fp (D8); plan-set 2026-11-23 zfh-hbox (P10); load side ADR 0036 |
| fflags dest (D9) | fflags dest populated at FUPool: `od[fflags_src] | (flags & 0x1F)`; fcsr-family CSR ops write `new_csr_val & 0xFF`; forwarded to ROB retire record (no CSRFile commit write) | plan-set 2026-08-10 fp (D9); ADR 0050 (d9-revision) |
| int→FP convert flags (P11, 2026-11-23) | the pyisa compute bodies raise IEEE flags via golden helper `int_to_float_cvt` (ADR 0037 exact-Fraction single-rounding): NX ⟺ rounded result ≠ i; f16 overflow (judged AFTER rounding; disposition per the effective rounding mode — RNE/RMM ±inf, RTZ ±max-finite, RDN +max-finite/-inf, RUP +inf/-max-finite, OF\|NX in every overflow case; the RNE row of that table: \|i\| ≥ 65520 → OF\|NX + ±inf, 65505–65519 → NX only) → OF\|NX; f32/f64 never overflow on int inputs; never NV/UF/DZ. Applies to `fcvt.{s,d,h}.{w,wu,l,lu}` under every rounding mode (effective mode: the instruction's static rm, else the frm CSR value). `fmv.*`/`fli.*` raise nothing. FP→FP narrowing flags covered (exact core emits OF/UF/NX per the effective rounding mode); vector fflags accrual = recorded OPEN gap | plan-set 2026-11-23 zfh-hbox (P11); ADR 0037 helper policy |
| misa.C WARL | write clearing misa.C (0x301 bit 2) is ignored **wholesale — the ENTIRE csr write is discarded** (whole-write-ignore, `legalize_misa_storage`; the old OR-C-back form is retired) when `inst.npc % 4 != 0` | plan-set 2026-08-13 mi-mafetch PRIMARY; P16 2026-11-24 code-conformance fix |
| CSR WARL legalization (P16/P17, 2026-11-24) | storage-resident write-time legalization (the `legalize_mstatus_storage` precedent; raw-storage compare contract) for **misa(0x301)** seed `0x800000000014112F` (B ⇔ zba+zbb+zbs under the D20 gold ISA) + dependency legalization D→F/Q→D/V→D + writable letters MABFDQCHV∩max_isa; **medeleg(0x302)** delegable mask `0xF8B3FE` (misa.C set) / `0xF8B3FF` (misa.C clear), incl. the H delegable set {10,20-23} (Spike `hypervisor_exceptions`, OR-ed in whenever H is enabled -- the model implements H), bit0 writable only when misa.C==0; **pmpaddr0-15(0x3B0+)** 54-bit mask `0x3FFFFFFFFFFFFF` + pmpcfg.L/next-L-TOR/mseccfg.RLB lock rule; **mip(0x344)** resulting `(old&~0x222)\|(val&0x222)` (shared with the 0x144 sip fold). Legalizers live in `csr_file_cl.py`, applied at every write site + reset seed | plan-set 2026-11-24-plan-set-ci-run-45311573966-p16-p20.md; ADR 0011 storage-resident precedent |

> **Divide-by-zero is NOT a fault** (RISC-V M-extension is non-trapping: div-by-zero →
> −1/all-ones, rem-by-zero → dividend). `fault_detect` covers misaligned EA, illegal
> instruction/CSR/SRET, TVM/TSR/FS traps, triggers, ma_fetch — never div-by-zero
> (plan-set 2026-08-07 Problem 8).

### 3.6 Squash — `ic_squash` (position domain, ADR 0033 §12 Q16 + ADR 0042)

See §1.6 for the contract. Implementation walks all in-flight bundles
(`pending_compute` + `state_complete` + `state_pipeline` stages across 5 clusters),
compares `(tid, alloc_no)` against `(boundary_pos, max_sn_pos)`, fires `fu_early_complete`
for the boundary instruction and marks wrong-path bundles `squashed=True` (which enables
their Q12 fast-path dealloc via `up_fire_completions`). FU computation is **not** cancelled
(CL simplification — the op completes as squashed and its result is dropped). Bundle
marking persists through the shift-register swaps, so a marked bundle completes
`squashed=True` and WriteBack drops it.

---

## 4. Timing

### 4.1 Completion timing contract (ADR 0002)

`fu_complete` fires at cycle **N + opLatency**, where N is the **compute-latch cycle**
(when `fu_operand` arrives). This holds **uniformly for all latencies including
`opLatency == 1`** (1-cycle ops complete at N+1 through the registered `state_complete`
slot; this supersedes the earlier "1-cycle fires combinationally at N" statement — see
§11 item 8). Relationship to gem5 (`FUCompletion` at `clockEdge(opLatency−1)` from issue):
the CL fires one cycle later because the compute-latch commits at the next edge; the shift
is transparent as long as consumers treat `fu_complete` as authoritative. The
issue→execute gap (`issueToExecuteDelay`) is upstream and does not affect this count.

### 4.2 Event timeline

| Event | Cycle |
|---|---|
| `getUnit` allocation (if wired — OPEN-1) | N (Issue), combinational |
| `fu_operand` + compute + `pending_compute` capture | N (Execute) |
| pipeline insert (stage 0), `in_flight+1` | edge N→N+1 |
| stage shifts | each edge |
| tail → `state_complete`, `in_flight−1` | edge (N+opLatency−1)→(N+opLatency) |
| `fu_complete` + `fu_real_complete` + `sb_setReg` (+ LSQ firing) | N+opLatency |
| WriteBack `rf_write` | N+opLatency+1 |
| Q12 fast path (`fu_real_complete` for squashed/STA/STD) | issue cycle, fired the cycle after the registered buffer commit |

### 4.3 Squash timing

`ic_squash` marks bundles in the same cycle it is called (method body); the Q12
`fu_real_complete` buffer commits at the next edge and fires one cycle later. Squash
matching is `(tid, alloc_no)` — small-int position compares, not full-width seqnum
compares (ADR 0042). For RTL translation of the in-flight walk (all bundles × clusters),
apply the earlier scalability guidance: for `NumFUs_c > 16` use a 2-cycle squash (register
the match vector first) or truncated compare tags.

---

## 5. Major Data Flow (single cycle-accurate path)

```
IQ select (issue): sq-check -> squashed flag, dealloc STA/STD here (ADR 0033 §9)
  -> iq_issue(inst, fu_idx, squashed, rob_idx, alloc_no, sre_id) -> ReadOperand [N+1..N+D]
ReadOperand Phase A: rf_read (+ WriteBack bypass_query), package operands, WBInfo
  -> fu_operand(req)                                    [N+D]
FUPool: typed operands -> compute -> extract -> post-compute legality/trap block
  -> bundle into pending_compute[fu]                      [N+D]
  (squashed -> Q12 fast-path buffer, return)
@update_ff: insert pipeline stage 0                       [edge N+D -> N+D+1]
... shift ...
tail -> state_complete                                    [edge -> N+D+opLatency]
up_fire_completions:                                     [N+D+opLatency]
  fu_complete(bundle)               -> WriteBack (rf_write at +1, wb_fault, wb_rob_update)
  fu_complete_lsq_load/store(...)   -> LSQ (Mem uops)
  fu_real_complete(cluster, local)  -> IQ parent (deallocate + consumer wakeup)
  sb_setReg(dest_phys_reg)          -> Scoreboard
```

---

## 6. Cluster → Register-Class Write Mapping (ADR 0010)

FUPool produces arrayed `result_data[MaxDestRegs]` per completion; WriteBack applies the
per-class write routing: IntReg ← Int/Branch/Mem; FloatReg ← Float/Mem; VecReg ←
Vector/Mem; CCReg ← Int/Float (0 for RISC-V); VecElem/VecPred/Mat ← Vector. (See ADR
0010 for the `WritePorts` derivation.) Single `VecBits` per dest; LMUL>1 is a documented
model limitation (CONTEXT "Single VecBits per dest").

---

## 7. Pipeline-Entry Lifecycle

No explicit FSM register. Per FU pipeline entry:

```
(stage invalid) --compute-latch insert--> IN-FLIGHT (shifts each cycle)
IN-FLIGHT --tail swap--> COMPLETE-HOLD (state_complete) --fire + recycle--> (stage invalid)
IN-FLIGHT --ic_squash mark--> IN-FLIGHT(squashed) --tail swap--> COMPLETE-HOLD(squashed) --fire--> (recycled)
```

`in_flight[fu]` counts IN-FLIGHT entries (bounded by `opLatency[fu]` under the §3.1
allocator; currently 1 insert/cycle/cycle-cluster feed — OPEN-6). Squash never removes
entries; it marks them.

---

## 8. Design Parameters (current model)

| Parameter | Default (params.py) | Description |
|---|---|---|
| `NumClusters` | 5 | Int, Float, Branch, Vector, Mem |
| `NumFUs_c` | Int=6, Float=4, Branch=3, Vector=3, Mem=5 | Σ `FUDesc.count` per cluster |
| `MaxOpLatency` | max FU latency (IntDiv=20) | Pipeline depth sizing; `LatencyWidth = ceil(log2(MaxOpLatency+1))` |
| `IssueWidth` | 8 (global); Int=4, Float=2, Branch=1, Vector=1, Mem=NumFUs_Mem=5 | per-cluster issue widths |
| `MaxSrcRegs` / `MaxDestRegs` | compile-time (3–4 / 2–4) | operand / arrayed-result sizing |
| `MaxThreads` | 1 | SMT threads (SMT squash caveat: `ic_squash` is full-flush only — per-thread squashes must not use it) |
| `issueToExecuteDelay` | 1 | Issue→Execute register gap |

**Per-FU config entry:** `(name, supported_opClasses, opLatency, pipelined, count)`.
`pipelined` is documentary only — all FUs are fully pipelined in the model (CONTEXT).

### 8.1 Reset values

`state_pipeline_*` (all stages invalid), `state_complete_*` (empty),
`pending_complete_fired_*` (False), `pending_compute_*` (empty), `state_in_flight_*` (0),
`state_rr_ptr_*` (0), `pending_fast_path_completes`/`state_fast_path_completes` + counts
(empty/0), `pending_alloc`-style slot buffers (none — allocation is combinational). All
`pending_*` invalid at `s.reset`.

### 8.2 Construction

Per-cluster FU expansion from the FU config tables (one pipeline per FU instance,
per-FU latency list, per-FU supported-opclass lists); `capabilityList`/`maxOpLatencies`
derived; `_RESULT_EXTRACTOR_DISPATCH` imported from `pyisa.riscv.phase_executor`
(module-level, not constructed per cluster).

---

## 9. CL Modeling Conventions

| Concern | Convention |
|---|---|
| `fu_operand`, `ic_squash`, `getUnit`, `freeFU` | CalleeIfcCL (Layer 1 capture → pending) |
| `fu_complete`, `fu_complete_lsq_*`, `fu_real_complete`, `fu_early_complete`, `sb_setReg` | CallerIfcCL fired in `@update_once` (Layer 4) |
| `up_fire_completions` | `@update_once` — reads `state_complete`/`state_fast_path_completes`, fires all outputs, sets `pending_complete_fired` |
| `up_shift` | `@update_ff` — pipeline shift/insert/tail-swap, in-flight counts, fast-path buffer commit, fired-flag recycle, RR advance; reset branch rebuilds all state via the same const helpers (R17) |
| Constraints | `M(ic_squash) < U(up_fire_completions)` (+ rdy) — squash marks must be visible before fires. `state_fast_path_completes` being *registered* breaks the `fu_operand → up_fire` same-cycle dependency |
| Checker discipline | all `@update_ff` loops bounded by `cfg_*` constants; no `getattr` in `@update_ff`; no interface calls in `@update_ff`; fixed-size pre-allocated buffers with counts (no `.append`/`len()` bounds) |

---

## 10. Open Issues / Undecided Items

| ID | Item | Status |
|---|---|---|
| **OPEN-1** | **FU allocation not wired (C1).** The IQ issues `fu_idx=0` ("FU allocation deferred"); `getUnit`/`freeFU`/free-list/RR are dead on the real path; FU-pool parallelism (e.g. 4 IntALUs) is unmodeled and the `in_flight < opLatency` bound is unenforced. Currently safe because each cluster's ReadOperand feeds ≤1 op/cycle (single in-transit slot) — a wider Execute feed would collide on `pending_compute[fu=0]`. Undecided: wire real allocation (pass `getUnit`'s `fu_idx` through issue→ReadOperand→fu_operand) or formally descope §3.1 and document FU-index-agnostic execution. **No ADR rules this; needs a grill decision.** | OPEN |
| **OPEN-2** | **Fixed-latency scheduled early-ack not implemented.** ADR 0033 §12 specifies `fu_early_complete` at `max(issue, issue+opLatency−ISS_LAT)` for fixed-latency FUs; the model fires early-complete **only** as the Q16 squash force-ack. ADR 0033 is still `Status: Draft` — promote/adjust the ADR or implement the scheduled ack. | OPEN |
| **OPEN-3** | ADR 0033 is `Draft` yet is the implemented basis of §1.4/§1.5/§3.3/§3.4 (incl. its P3 Round-4 Amendment). Needs formal promotion. | OPEN |
| **OPEN-4** | `FUCompleteBundle.decr_wb_outstanding` (ADR 0025 remnant) is never set or read — vestigial; remove or implement. | OPEN (minor) |
| **OPEN-5** | Non-pipelined FUs (IntDiv lat 20, FPDiv lat 12) are modeled fully-pipelined (accept 1 op/cycle). Ruled as a CL simplification (CONTEXT "Fully pipelined FUs") but **overstates throughput** vs real non-pipelined hardware; if RTL fidelity matters, gate `in_flight` to 1 for `pipelined=False` FUs. | OPEN (accepted limitation) |
| **OPEN-6** | Execute feed width: each cluster's ReadOperand holds a single in-transit `IQIssueReq`, so FUPool receives ≤1 `fu_operand` per cluster per cycle even though `IssueWidth_Int=4`. Performance-fidelity limitation, not a correctness bug. | OPEN (accepted limitation) |

---

## 11. Superseded-Model Index (history — not normative)

The following earlier models are **removed from this spec**; kept here only as pointers:

1. **WriteBack in-flight CAM** ("WriteBack CAMs its in-flight table, CAM key = seqnum") —
   eliminated by ADR 0025 (no-CAM; WBInfo carries `dest_phys_reg`).
2. **`ro_inst_executed`** interface — eliminated by ADR 0025 (completion arrival IS the
   executed signal).
3. **`fu_or_lsq_done_idx` + `instList` + `completionInstListIdx`** — eliminated by ADR
   0028; IQ entries live until `fu_real_complete` (ADR 0033 §9).
4. **`wb_wake_seqnum` → `wb_wake_destreg`** wakeup path — superseded by ADR 0033 §10
   (`fu_real_complete` + `consumer_mask` broadcast; `sb_setReg` direct to Scoreboard).
5. **Non-pipelined down-counter + `unitBusy` + `freeFU`/`unitsToBeFreed` end-of-cycle free +
   `completionCounter`/`completionActive`/`completionSeqNum`/`completionResult`
   register set + per-FU FSM (FREE/ALLOCATED/DEFERRED_FREE/EXECUTING)** — superseded by
   the fully-pipelined shift-register model (CONTEXT "Fully pipelined FUs", 2026-07-05).
6. **Eager-free squash (`squash()` CalleeIfcCL, `squash_match`, seqnum
   `completionSeqNum > ic_squash_seqnum` compare, `flush_younger`, `unitsToBeFreed`
   filter)** — superseded by lazy squash (pyisa ADR 0002) + position-domain `ic_squash`
   mark/force-ack (ADR 0033 §12 Q16, ADR 0042).
7. **`opClass → compute_func` dispatch table** — superseded by direct
   `inst.compute(operands)` (pyisa ADR 0002).
8. **"1-cycle ops fire `fu_complete` combinationally at the compute-latch cycle"** —
   superseded by the uniform `N + opLatency` contract (§4.1); 1-cycle ops complete at
   N+1 via the registered `state_complete` slot.
9. **`fu_complete_trap_detect` / `Result.trap_detect`** — superseded by
   `fault_detect`/`fault_type` + `op_class`-at-Commit (pyisa ADR 0002 refining ADR 0012).
10. **`ic_drain`/`fu_drained`** — removed (dead-port sweep 2026-10-01).
