# Placeholder Allocation for BTB Correction

## Why This Document Exists

During testing of the CL model's BPU training flow, we discovered that the
BTB can never receive its first entry for a branch through the normal
external-interface pipeline. This document explains why, and how gem5's C++
code solves the problem via the `updatePreDecode` / `branchPlaceholder`
mechanism.

---

## 1. The Chicken-and-Egg Problem

The BTB starts empty. To get a BTB hit during BAC's fetch target generation,
a BTB entry must already exist. But to create a BTB entry through the normal
commit flow (`_do_update`), a `hist_buf` entry must exist with
`actuallyTaken=True`. And to create a `hist_buf` entry, `bpu_predict_req`
must be called. But BAC only calls `bpu_predict_req` on a **BTB hit**.

```
BTB empty → BAC scan misses branch → no bpu_predict_req call
→ no hist_buf entry → _do_update has nothing to iterate
→ no BTB update → BTB stays empty
```

This cycle can never be broken through the BAC's `generateFetchTargets` path
alone.

---

## 2. gem5's Solution: `updatePreDecode` + `branchPlaceholder`

gem5 solves this with a **second entry point** for prediction that does not
depend on a BTB hit: the pre-decode reconciliation path.

### 2.1 The Flow

```
Cycle N:   BAC scans BTB at PC=0x1000 → BTB miss
           BAC emits non-branch FTQ entry (no bpu_predict_req call)

Cycle N+1: Fetch accesses I-cache, gets instruction bytes
           Pre-decoder discovers: "this is a branch instruction!"
           Calls updatePreDecode() to reconcile

           updatePreDecode detects: FTQ entry has no BPU history
           → Case 4: BTB-miss branch

           Calls bpu->predict(pc, seqnum, tid) directly
           → BTB lookup: miss (fast, already checked)
           → cPred lookup: allocates checkpoint (condHistIdx)
           → RAS/iPred: skipped (not call/return/indirect)
           → Returns not-taken, fallthrough target
           → Allocates hist_buf entry at bb_idx

           Calls insertPredictorHistory(tid, hist)
           → Inserts hist_buf entry in program order

Cycle N+K: Branch executes, resolves as TAKEN with target=0x2000
           Corrective squash called with correct target

           _do_squash updates hist_buf entry:
             actuallyTaken = True
             (target carried in squash request, not stored in hist_buf)

           If updateBTBAtSquash=True:
             updateBTB() called → btb->update(pc=0x1000, target=0x2000)
             → BTB entry installed!

Cycle N+K+1: BAC scans BTB at PC=0x1000 → BTB HIT!
             → Proper prediction made
```

### 2.2 Key Insight: Two Paths to `predict()`

| Path | Trigger | BTB State | hist_buf Entry |
|------|---------|-----------|----------------|
| `generateFetchTargets` | BTB scan in BAC | Must HIT | Allocated by `bpu_predict_req` |
| `updatePreDecode` | Pre-decoder discovers branch | Can MISS | Allocated by direct `predict()` call |

The `updatePreDecode` path is the **only way to create a hist_buf entry for a
BTB-miss branch**. Without it, the BTB can never learn about new branches.

---

## 3. The hist_buf Entry Structure

The `hist_buf` entry stores the metadata needed for later commit training and
squash recovery. In the CL model, it is allocated during `_complete_prediction`
([bpred_unit_cl.py:570-588](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py#L570-L588)):

```python
data = {
    "valid": True,
    "type": branch_type,       # BranchType enum (DirectCond, Return, etc.)
    "call": is_call,           # Is this a call instruction?
    "uncond": is_uncond,       # Is this unconditional?
    "mispredict": False,       # Set to True on corrective squash
    "condBbIdx": cond_bb_idx,  # Conditional predictor checkpoint index
    "rasBbIdx": ras_hist_idx,  # RAS checkpoint index (-1 if not call/return)
    "indBbIdx": ind_hist_idx,  # Indirect predictor checkpoint index (-1 if not indirect)
    "pc": pc,                  # Branch PC
    "inst_size": btb_inst_size,# Instruction size (1=32-bit, 0=16-bit)
    "actuallyTaken": pred_taken,  # Predicted direction (overwritten on squash)
}
```

### 3.1 What hist_buf Does NOT Store

The `target` field is **not** stored in `hist_buf`. This is intentional:

| Field | Where Stored | Why |
|-------|-------------|-----|
| `target` | ROB entry (gem5) / squash request (CL model) | The target is only needed at commit/squash time for BTB update. It arrives via the execution result, not from the predictor. |

The BTB update at [bpred_unit_cl.py:753-777](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py#L753-L777) uses `btb_update_target=0` because the
hist_buf doesn't have the target. In gem5, the correct target comes from the
ROB entry or the squash signal, not from the hist_buf.

---

## 4. The `_do_update` Flow (Commit-Time Training)

When a commit signal arrives with `bc_commit_bb_idx`, BAC calls
`bpu_update_req`, which buffers the request. In `@update_ff`,
`_do_update` walks the hist_buf linked list:

```
_do_update(req):
    tid = req.bpu_update_tid
    bb_idx = req.bpu_update_bb_idx

    for each entry in hist_buf from head to tail:
        if entry["condBbIdx"] >= 0:
            cpred.train_req(entry["pc"], entry["actuallyTaken"], ...)

        if entry["rasBbIdx"] >= 0:
            ras.commit_req(...)

        if entry["indBbIdx"] >= 0:
            ipred.commit_req(...)

        if entry["actuallyTaken"] and not updateBTBAtSquash:
            btb.update_req(pc=entry["pc"], ...)
            # NOTE: target=0 (not stored in hist_buf)

        hist_buf.release_head(tid)

        if curr == bb_idx:
            break   # Stop at the commit boundary
```

### 4.1 The `actuallyTaken` Gate

The condition `entry["actuallyTaken"] and not s.updateBTBAtSquash` at
[bpred_unit_cl.py:736](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py#L736)
controls whether the BTB is updated at commit time:

- **`actuallyTaken=True`**: Branch was taken → has a target → update BTB
- **`actuallyTaken=False`**: Branch was not taken → no target → skip BTB update

For a BTB-miss branch that was later resolved as taken, the `actuallyTaken`
field is updated by the corrective squash at
[bpred_unit_cl.py:860](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py#L860):
```python
entry["actuallyTaken"] = req.bpu_squash_taken
```

This is why the placeholder hist_buf entry is essential: without it, there is
no entry for the squash to update, and no entry for `_do_update` to find at
commit time.

---

## 5. Two BTB Update Policies

### 5.1 Commit-Time Update (`updateBTBAtSquash=False`, default in CL model)

```
predict → execute → commit → _do_update → btb.update_req()
```

- **Pros**: No wrong-path pollution (only committed branches update BTB)
- **Cons**: Delayed training (branch must commit first)
- **Requires**: hist_buf entry with `actuallyTaken=True`

### 5.2 Squash-Time Update (`updateBTBAtSquash=True`, gem5 default)

```
predict → execute → squash → _do_squash → btb.update_req()
```

At [bpred_unit_cl.py:897](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py#L897):
```python
if req.bpu_squash_taken and s.updateBTBAtSquash:
    s.btb.update_req(
        btb_update_target=req.bpu_squash_target,  # Correct target!
        ...
    )
```

- **Pros**: Earlier training (branch is learned at squash, not commit)
- **Cons**: Potential BTB pollution from wrong-path branches
- **Key advantage**: The squash request carries the **correct target**
  (`req.bpu_squash_target`), so the BTB entry is installed with the real
  target — unlike the commit path which uses `target=0`

---

## 6. Gap in the CL Model

The CL model's BAC ([bac_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bac_cl.py))
does **not** implement `updatePreDecode`. When the BTB misses during
`generateFetchTargets`, BAC emits a non-branch FTQ entry without calling
`bpu_predict_req`. No hist_buf entry is created.

This means:

1. **No hist_buf entry exists** for the BTB-miss branch
2. **`_do_update` has nothing to iterate** when commit arrives
3. **BTB can never be updated** through the normal commit flow
4. **The chicken-and-egg cycle cannot be broken** without direct state
   mutation or `updateBTBAtSquash=True`

### 6.1 Workarounds for Testing

**Workaround A: `updateBTBAtSquash=True`** — The decode squash path at
[bpred_unit_cl.py:897](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py#L897)
updates the BTB directly from the squash request (which carries the correct
target). This bypasses the need for a hist_buf entry entirely. However, the
CL model's default is `updateBTBAtSquash=False`.

**Workaround B: Direct state mutation** — Pre-populate the BTB and gshare
counters by writing directly to their internal data structures. This is what
the existing `TestBPUTrainingAndPrediction` test does. It is acceptable for
unit testing but does not exercise the real pipeline flow.

### 6.2 Proper Fix

The proper fix is to implement `updatePreDecode` in the CL model's BAC,
matching gem5's behavior:

1. When the pre-decoder (Fetch) discovers a branch that BAC missed (BTB miss),
   call `bpu_predict_req` directly with the branch PC and type
2. This allocates a hist_buf entry (via `_complete_prediction`)
3. The hist_buf entry is linked into the per-thread linked list
4. When the branch resolves, the squash updates `actuallyTaken` in the entry
5. At commit time, `_do_update` finds the entry and calls `btb.update_req()`

This fix is tracked separately and requires changes to both BACCL and the
Fetch/Decode integration.
