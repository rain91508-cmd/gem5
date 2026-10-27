# StoreSetCL — StoreSet Predictor Sub-Block Spec

> **SUPERSEDED (ADR 0043, LSQv2 cutover; was: the StoreSet predictor LSQ sub-block spec).** Replaced by [LSQv2_StoreSetCL_SubBlock_Spec.md](LSQv2_StoreSetCL_SubBlock_Spec.md) — LSQv2 Block §8's disposition row reads "`StoreSetCL_SubBlock_Spec.md` — **deleted** — replaced by LSQv2_StoreSetCL". This file is retained as historical record only — do not implement from it. Authority: [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md).

> **Parent spec:** [LSQ_Block_Spec.md](LSQ_Block_Spec.md) (§1.11, §1.12, §1.13) — **superseded parent**; the live parent is [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md)
> **ADRs:** [ADR 0020 — LSQ owns re-execution](../changes/o3_execute/adr/0020-lsq-owns-re-execution.md) (NEW sub-block), [ADR 0017 — Direct LSQ→MDU StoreSet training](../changes/o3_execute/adr/0017-direct-lsq-mdu-store-set-training.md)
> **CONTEXT.md:** [LSQ 4-component decomposition](../changes/o3_execute/CONTEXT.md), [Dependent-loads bit vector](../changes/o3_execute/CONTEXT.md), [LSQ-owns-re-execution](../changes/o3_execute/CONTEXT.md) (LSQ Round 8)
> **Reference (predictor logic relocated from):** [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §2.1–2.4, §3.1 (insertStore), §3.5 (issue), §3.6 (violation), §3.7 (squash) — the predictor logic is unchanged, just relocated from MDU to StoreSetCL

The StoreSetCL is a **NEW** sub-block of the LSQ added by ADR 0020 (decision 2). It is the 4th LSQ sub-block (alongside DTLBProbeCL, SQStoreCL, LQCoreCL). It owns the StoreSet predictor — a hardware structure that predicts load-store dependencies to avoid memory-ordering violations. The predictor is **queried at dispatch-time** `insert_load`/`insert_store` (combinational SSIT+LFST lookup), **trained directly by LQCoreCL** on violation detection (ADR 0017 — no IQ→MemDepUnit hop), and **squashed internally** on LSQ squash. StoreSetCL is **LSQ-private** (no external consumers) — it has no CallerIfcCL outputs; it is purely reactive (queried by others via CalleeIfcCL).

> **ADR 0020 update (2026-07-06):** this sub-block is NEW. The predictor logic (SSIT/LFST/storeList/clear-counter) is **unchanged** from the prior MemDepUnit implementation — it is **relocated** from the MemDepUnit (a sub-block inside IEW) to StoreSetCL (a sub-block inside the LSQ). This keeps the predictor LSQ-private and eliminates the IQ→MemDepUnit `insert`/`issue`/`violation`/`squash` paths. See "LSQ 4-component decomposition" in CONTEXT.md (LSQ Round 8).

> **ADR 0024 verification (Decision 2 — StoreSetCL as new file + MDU deletion, 2026-07-07):** this spec is confirmed to match ADR 0024 Decision 2. Verification points:
>
> <!-- ADR 0024 -->
> 1. **Predictor-only content:** StoreSetCL contains ONLY the SSIT/LFST/storeList/clear-counter predictor logic (§2). The deprecated MDU's `memDeps`/`dependInsts`/`instsToReplay`/`pendingWakeups`/`iq_wakeup` tracking is **NOT** present — it is deleted per ADR 0020 (LSQ owns re-execution). The MDU's non-spec/barrier logic moves to LSQParentCL (Round 10 "LSQ-owned non-speculative handling (refined)"). The LQ entry's `pending_producers` counter + SQ entry's `dependents` bit vector (defined in [SQStoreCL_SubBlock_Spec.md](SQStoreCL_SubBlock_Spec.md) §2 / [LQCoreCL_SubBlock_Spec.md](LQCoreCL_SubBlock_Spec.md) §2) replace `dependInsts`.
> 2. **Old MemDepUnitCL is DELETED:** `mem_dep_unit_cl.py` is deleted entirely (ADR 0024 Decision 2). The MDU is not wired into any pipeline block (`o3_control_cl.py` has no MDU references; `iew_cl.py` imports the old `LSQCL` stub, not `LSQParentCL`), so deletion is safe. StoreSetCL is created as a new file (`store_set_cl.py`, ~300 lines vs MDU's 600+). See "StoreSetCL (4th LSQ sub-block)" in CONTEXT.md (LSQ Round 10).
> 3. **LSQ-private, 4th sub-block:** StoreSetCL is instantiated in LSQParentCL as the 4th sub-block (alongside DTLBProbeCL, SQStoreCL, LQCoreCL). No external consumers — no CallerIfcCL outputs (§1.5). Confirmed in §1 of this spec.
> 4. **Interface matches ADR 0024 Decision 2:** `check_inst(pc) → (valid, producer_seqnum)` (combinational, §1.1), `violation(store_pc, load_pc)` (§1.2), `issue_store(seqnum)` (§1.3 — note: this spec carries an optional `ssid` arg as an internal-detail refinement; the SSID can also be looked up from the `storeList` CAM keyed by `seqnum`, matching the ADR's `issue_store(seqnum)` signature), `squash(squashed_num, tid)` (§1.4). All confirmed.
> 5. **State machine matches extracted logic:** the SSIT/LFST/storeList/clear-counter state machine (§2, §3.1–3.4) matches the predictor logic extracted from `mem_dep_unit_cl.py` (referenced via [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §2.1–2.4, §3.1, §3.5, §3.6, §3.7). The predictor logic is unchanged — only relocated. Confirmed.

---

## 1. Interfaces

### 1.1 LSQParent → StoreSetCL: Check Inst (CalleeIfcCL)

| Method | Args | Returns | Description |
|--------|------|---------|-------------|
| `check_inst` | `pc: int` | `(valid: bool, producer_seqnum: int)` | Combinational SSIT+LFST lookup, called by LSQParentCL at dispatch-time `insert_load`/`insert_store` (LSQ_Block_Spec.md §1.1). Returns `(True, producer_seqnum)` if a producer store is predicted for this PC; `(False, 0)` otherwise. The LSQ uses `producer_seqnum` to set bit `lq_idx` in the producer SQ entry's `dependents` vector (§1.12) and increment the LQ entry's `pending_producers`. |

> **Combinational (same-cycle):** `check_inst` is a combinational lookup — it reads the SSIT (PC→SSID) and LFST (SSID→seqnum) SRAMs and returns the result in the same cycle the parent calls it. This is critical because `insert_load`/`insert_store` must complete the StoreSet prediction within the dispatch cycle so the `dependents` bit is set before the load reaches the issue stage.

### 1.2 LQCoreCL → StoreSetCL: Violation Training (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `violation` | `store_pc: int, load_pc: int` | Train the SSIT on a memory-ordering violation. Called by LQCoreCL when the violation CAM detects a younger overlapping load at store execute time (ADR 0017 — direct LSQ→predictor training; the prior `mdu_violation` port is renamed/repurposed as `storeset_violation` internal to the LSQ). Updates the SSIT entry for `load_pc` to record `store_pc` as a predicted producer (creates/updates the StoreSet ID — SSID — linking the two PCs). See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §3.6 (violation). |

> **ADR 0017 — direct training:** the violation is trained **directly** by LQCoreCL → StoreSetCL, with no IQ→MemDepUnit hop. This eliminates the prior LSQ→IEW Control→IQ→MemDepUnit `violation` forwarding path for training purposes. The sticky `violation` CallerIfcCL to IEW Control (LSQ_Block_Spec.md §1.4) is **preserved** — it carries the squash payload (seqnum + PC) for IEW Control→Commit squash, independent of the training path.

### 1.3 LSQParent → StoreSetCL: Issue Store (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `issue_store` | `seqnum: int, ssid: int` | Called when a store issues (executes). Updates LFST invalidation tracking — records that the store with `seqnum` (belonging to StoreSet `ssid`) has issued, so the LFST entry for `ssid` can be invalidated when the store commits or is squashed. See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §3.5 (issue). |

> <!-- ADR 0024 --> **ADR 0024 Decision 2 interface alignment:** the ADR lists the interface as `issue_store(seqnum)`. This spec carries an optional `ssid` arg as an internal-detail refinement — the SSID can also be looked up internally from the `storeList` CAM keyed by `seqnum`, in which case the parent calls `issue_store(seqnum)` matching the ADR signature. Either form is conformant; the `ssid` is recoverable from internal state.

### 1.4 LSQParent → StoreSetCL: Squash (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `squash` | `squashed_num: int, tid: int` | Invalidate LFST entries for squashed stores. Called by the LSQ parent on `ic_squash` (LSQ_Block_Spec.md §1.3). Walks the `storeList` CAM and invalidates entries with `seqnum > squashed_num`, clearing the corresponding LFST entries so younger loads do not stall on a squashed store that will never execute. See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §3.7 (squash). |

### 1.5 CallerIfcCL Outputs

StoreSetCL has **no CallerIfcCL outputs** — it is purely reactive (queried by others via CalleeIfcCL). All StoreSet state is internal and LSQ-private; no external block consumes StoreSet outputs directly. The prediction result flows back to the LSQ parent via the `check_inst` return value, and the training/squash flow into StoreSetCL via CalleeIfcCL.

---

## 2. Internal State

| Variable | Type | Description |
|----------|------|-------------|
| `state_ssit[idx]` | SRAM | **StoreSet ID Table (SSIT)** — PC→SSID mapping. Indexed by a hash of the PC; each entry holds a StoreSet ID (SSID) and a valid bit. Identifies which store-set a given load/store PC belongs to. See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §2.1. |
| `state_lfst[ssid]` | SRAM | **Last Fetch Store Table (LFST)** — SSID→seqnum mapping. Each entry holds the seqnum of the last store fetched for that StoreSet and a valid bit. Queried at `check_inst` to return the predicted producer seqnum. See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §2.2. |
| `state_storeList[idx]` | CAM | **Store list** — seqnum→SSID mapping for in-flight stores. CAM keyed by seqnum; each entry holds the store's SSID. Used by `issue_store` (record store issue) and `squash` (invalidate entries younger than `squashed_num`). See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §2.3. |
| `state_clearCounter` | int | **Clear counter** — counts stores issued since the last SSIT clear. When it reaches a threshold (`StoreSetClearThreshold`), the SSIT is cleared (reset) to avoid stale predictions from evicted/old StoreSets. See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §2.4. |

> **SRAM sizing:** SSIT size = `SSITEntries` (power of two, indexed by PC hash); LFST size = `LFSTEntries` (number of distinct SSIDs tracked); `storeList` size = `SQSize` (one entry per in-flight store). Widths: SSID = `log2(LFSTEntries)`, seqnum = `SeqNumWidth`. See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §2.1–2.4 for the sizing formulas — unchanged from the MDU relocation.

> **State mutation discipline:** following the CL 5-layer pattern (LSQ_Block_Spec.md §1), all `state_*` variables are mutated **only** in `@update_ff` (Layer 5). `check_inst` (§1.1) is a combinational read (Layer 2-4 `@update_once`); `violation`/`issue_store`/`squash` (§1.2–1.4) are CalleeIfcCL methods that buffer into `pending_*` (Layer 1) and commit at `@update_ff`. No interface calls are permitted inside `@update_ff`.

---

## 3. Functionalities

### 3.1 `check_inst(pc)` — Dispatch-time Prediction

1. Hash `pc` to index the SSIT: `ssit_idx = hash(pc) & (SSITEntries-1)`
2. Read `state_ssit[ssit_idx]` — if valid, obtain the SSID; if invalid, return `(False, 0)`
3. Read `state_lfst[ssid]` — if valid, obtain the predicted producer seqnum; return `(True, producer_seqnum)`
4. If LFST entry invalid, return `(False, 0)` (no prediction)

> This is the combinational lookup called by LSQParentCL at `insert_load`/`insert_store`. The return value drives the `dependents` bit-vector set on the producer SQ entry (LSQ_Block_Spec.md §1.12). See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §3.1 (insertStore) — the lookup logic is unchanged.

### 3.2 `violation(store_pc, load_pc)` — Train on Violation

1. Hash `load_pc` to index the SSIT: `ssit_idx = hash(load_pc) & (SSITEntries-1)`
2. Hash `store_pc` to index the SSIT: `store_ssit_idx = hash(store_pc) & (SSITEntries-1)`
3. Create or update the StoreSet linking `load_pc` and `store_pc` — assign/lookup a shared SSID
4. Write the SSID into `state_ssit[ssit_idx]` (load's entry) and `state_ssit[store_ssit_idx]` (store's entry)
5. Increment `state_clearCounter`; if it reaches `StoreSetClearThreshold`, clear the SSIT (reset all entries to invalid)

> Called by LQCoreCL on violation detection (ADR 0017 — direct LSQ→predictor training). See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §3.6 (violation) — the training logic is unchanged.

### 3.3 `issue_store(seqnum, ssid)` — Record Store Issue

1. Add `(seqnum, ssid)` to `state_storeList` CAM
2. Update LFST: set `state_lfst[ssid] = seqnum` (this store is now the latest-issued store for this StoreSet)

> Called by the LSQ parent when a store issues (executes). This records the store in the `storeList` so it can be invalidated on squash, and updates the LFST so younger loads predicted against this StoreSet stall on the correct (latest) store seqnum. See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §3.5 (issue) — the logic is unchanged.

### 3.4 `squash(squashed_num, tid)` — Invalidate Squashed Stores

1. Walk `state_storeList` CAM: invalidate entries with `seqnum > squashed_num`
2. For each invalidated entry, clear the corresponding LFST entry (`state_lfst[ssid]` → invalid) so younger loads do not stall on a squashed store
3. Optionally clear SSIT entries if the squash boundary invalidates a whole StoreSet (implementation-defined)

> Called by the LSQ parent on `ic_squash` (LSQ_Block_Spec.md §1.3). See [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md) §3.7 (squash) — the squash logic is unchanged.

---

## 4. Timing

| Operation | Latency |
|-----------|---------|
| `check_inst` | Combinational (same cycle as `insert_load`/`insert_store`) |
| `violation` | 1 cycle (buffered, committed at `@update_ff`) |
| `issue_store` | 1 cycle (buffered, committed at `@update_ff`) |
| `squash` | 1 cycle per batch (walks `storeList` CAM) |

> **`check_inst` is combinational** because the dispatch-time insert must complete the StoreSet prediction within the same cycle so the `dependents` bit is set on the producer SQ entry before the load reaches the issue stage. The SSIT+LFST SRAM reads close in one cycle (small SRAMs, indexed by PC hash). The other methods (`violation`/`issue_store`/`squash`) are not on the critical dispatch path and follow the standard CalleeIfcCL → `pending_*` → `@update_ff` discipline.

---

## 5. Simplifications (TODO)

> **ADR 0020 update (2026-07-06):** the predictor logic is **unchanged** from the prior MemDepUnit implementation — it is relocated, not redesigned. The simplifications below are inherited from the MDU spec and remain as TODOs.

> <!-- ADR 0024 --> **ADR 0024 status (2026-07-07):** per Decision 2, `mem_dep_unit_cl.py` is **deleted entirely** and replaced by `store_set_cl.py` (this sub-block). The MDU's `memDeps`/`dependInsts`/`instsToReplay`/`pendingWakeups`/`iq_wakeup` logic is removed (ADR 0020: LSQ owns re-execution); the dependent-loads mechanism is now the SQ `dependents` bit vector + LQ `pending_producers` counter (see [SQStoreCL_SubBlock_Spec.md](SQStoreCL_SubBlock_Spec.md) §2/§3.8 and [LQCoreCL_SubBlock_Spec.md](LQCoreCL_SubBlock_Spec.md) §2/§3.6). The MDU's non-spec/barrier logic moves to LSQParentCL (Round 10 "LSQ-owned non-speculative handling (refined)"). This spec is verified to match ADR 0024 Decision 2 — see the verification callout at the top of this file.

- SSIT hash function: simple PC-bit-extract hash (no advanced hashing)
- No multi-thread SSIT partitioning (shared SSIT across threads; `tid` is carried but not used for indexing — matches gem5 MDU default)
- `StoreSetClearThreshold` is a fixed parameter (no adaptive clearing)
