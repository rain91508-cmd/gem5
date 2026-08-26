# Plan-set: `-v-` suite cpred (gshare) checkpoint StorageManager leak

**Date:** 2026-08-25
**Phase:** 2 (implement) — GRILLED + AUTHORIZED (2026-08-25)
**Analyzers:** 3 parallel on their own copies — A (ALU, `rv64ui-v-add`), F (FP, `rv64uf-v-fadd`), M (AMO, `rv64ua-v-amoxor_d`). All three independently converged on the SAME root cause (mutual corroboration).
**Grill decisions (2026-08-25, user):**
- **Part 1 — REFINED by user:** the mid-block **mispredict** is marked as an **end-of-block**, so the oldest mispredicted branch becomes a block-end and releases its own hist + checkpoint rows via the normal release path. (User: "the ADR should have already documented this." → doc/ADR amended at merge per the P3 precedent.) NOT the generic "release solely-owned regardless of block-end" formulation.
- **Part 2 — AUTHORIZED:** fold cpred/RAS/iPred checkpoint fullness into `_predict`'s `bpu_hist_full` gate and honor `cpred.lookup_req.rdy`, so a full checkpoint backpressures BAC instead of raising.
- **Merge scope — SINGLE combined implementer** on `sa-vv-cpred-leak-pymtl3`, then one merge (Part 1 → Part 2) + full `-v-` validation.

---

## Cross-fix conflicts

The `-v-` suite is ONE root cause across all instruction classes, but the proposed fix has **two complementary parts** that touch overlapping files. Treat them as a single problem with a **merge order**, not three parallel problems.

| File | Part 1 (release-side) | Part 2 (backpressure) |
|------|----------------------|-----------------------|
| `pymtl3/o3/bpred_unit_cl.py` | `_do_update_step` commit-walk release (`hist_release_head` / ADR-0016 gate) | `_predict` (add cpred/RAS/iPred fullness to `bpu_hist_full` gate) |
| `pymtl3/o3/gshare_cl.py` | (release target `chkpt_release_head` via `_train_req_method`) | honor `cpred.lookup_req.rdy` (`_lookup_req_method` chkpt_alloc) |
| `pymtl3/o3/storage_manager_cl.py` | — (caller-side only) | — (caller-side only) |

**Merge order:** Part 1 (release-side discipline) FIRST, then Part 2 (backpressure), both realized in ONE implementer pass on the shared copy — because Part 1 is the actual leak and Part 2 is the crash-eliminating/robustness companion. Do NOT merge independently in two passes (they share `bpred_unit_cl.py`).

---

## Problem S0 — `-v-` suite: gshare checkpoint SM fills → `StorageManager: no free entries (depth=64)`

### Root cause (all three analyzers, cycle-accurate, confirmed)

The failing SM is **`s.core.frontend.bac.bpu.cpred.chkpt`** — the **gshare conditional-predictor checkpoint StorageManager (depth=64)**. It is allocated a row on **every BTB-hit conditional predict** (`cpred_lookup_req` → `chkpt_alloc`, ADR-0014 §4.4). It is released only via the **commit-walk train** (`cpred_train_req` → `chkpt_release_head`) whose **ADR-0016 end-of-block (target_end) gate suppresses release**, and via **squash_to truncation**, which frees only rows *younger* than the anchor and **keeps the anchor row itself**.

The `-v-` tests run their whole body after a **Sv39 S-mode VM bootstrap whose table-setup / verification loop (`csrw satp`/`csrr satp`/`bne`, `sret` in `vm_boot`) mispredicts every iteration** (the deferred-ADR-0015 mid-block-branch case: the loop-back branch never gets a history/block-end anchor). Every taken mispredict allocates a new checkpoint row; `squash_to` truncates younger rows but permanently keeps each committed mispredicted branch's **anchor row**, and the ADR-0016 `target_end` gate means the commit-walk never issues `chkpt_release_head` for those rows → **monotonic accumulation → 64-entry pool fills**.

Secondary aggravator (Amy/M FP): `_predict` gates on `hist_is_full()` (hist_buf) but calls `cpred_lookup_req` **without honoring `cpred.lookup_req.rdy` (= `not chkpt.is_full()`)**, so the cpred checkpoint SM has **no backpressure** and its `chkpt_alloc` **raises fatally** — whereas hist_buf's `hist_alloc` is try/except'd (`bpu_hist_full` graceful fallback). This is why the failure is a hard ERROR (crash), and why the AMO class is schedule-dependent (PASS det=1 / ERROR det=0: under some orders releases keep up marginally, under others they lag).

**This REFUTES `docs/status.md`'s "page-table walk memory traffic overflows the 64-entry pool" attribution** — the filling pool is the BPU checkpoint SM (ADR-0014/0015/0016 family), not a memory/page-walk structure.

### Evidence (all three primaries)

```
# A (rv64ui-v-add): release STOPS after VM bootstrap; allocs continue
total chkpt.alloc: 531 (last @cyc 29730)   total chkpt.release_head: 91 (LAST @cyc 7944)
total chkpt.squash_to: 538   RELEASE by band >10000 = 0   ALLOC by band >10000 = 15
# F (rv64uf-v-fadd): commit-walk release nearly absent; squash dominates
[VV-SM-NOFREE] s.core.frontend.bac.bpu.cpred.chkpt depth=64 free=0 head=9 tail=63
  alloc=2226 release=245 squash=11309 clear=123   <- gshare_cl.py _lookup_req_method chkpt_alloc raises
# M (rv64ua-v-amoxor_d): schedule-dependent; ungated alloc
[VV-SM-NOFREE] s.core.frontend.bac.bpu.cpred.chkpt depth=64 free=0 head0=19
  FAIL seeds 0,1,3,4,5,6,7,9,10,14,16,18; PASS seeds 2,8,11 @~43498
```

### Affected block(s)/functions

- `pymtl3/o3/bpred_unit_cl.py` — `_do_update_step()` commit-walk release (`hist_release_head`, gated by `_next_update_fsm_target_end` ~line 1114-1126); `_predict` (hist_is_full gate ~796, cpred_lookup_req ~835); `_bulk_squash_to` (~1266).
- `pymtl3/o3/gshare_cl.py` — `_lookup_req_method` → `chkpt_alloc` (~198); `_train_req_method` → `chkpt_release_head` (~250). `cpred.lookup_req.rdy` already exists (~321) but is unhonored.
- `pymtl3/o3/storage_manager_cl.py` — `alloc_method._raise_no_free` (~1025) — the fatal raise; caller-side fix only, no change here needed.

### Proposed mechanism (functional spec — authorize before implement)

**Invariant restored (ADR-0014 §4.2/§4.4):** *every gshare checkpoint row is released exactly once — by its owning branch's commit-walk `chkpt_release_head`, or by a bulk-squash truncation. A predictor's checkpoint SM is never driven to exhaustion without backpressure.*

**Part 1 — Release-side discipline: mark the mid-block mispredict as an end-of-block (AUTHORIZED, user-refined).** A corrective-squash boundary (the mispredicted branch) is an *implicit* basic-block boundary. When a hist entry is corrected by a mispredict squash (the oldest mispredicted branch), **mark it as an end-of-block** so the existing `_do_update_step` commit-walk release path treats it as a block-end and, on commit, releases its **own** hist row (`hist_release_head`) and per-predictor checkpoint rows (`chkpt_release_head`, ADR-0014 1:1). Concretely: in `BPredUnit`, record the block-end/mispredict marker on the mispredicted branch's hist entry (or the commit-walk state) at the corrective squash, and gate the release on it — the oldest mispredict's own BAC/hist/checkpoint entries are then freed instead of accumulating. The ADR-0016 hold otherwise stays intact for genuinely shared/in-flight rows. Keep `squash_to` anchor semantics (truncate younger, keep anchor); now the owning mispredict's commit releases the anchor.

**Part 2 — Backpressure / no-fatal-raise (AUTHORIZED).** Fold the cpred checkpoint SM fullness into the predict stall: extend the `_predict` `bpu_hist_full` gate to ALSO honor `cpred.lookup_req.rdy()` (`not chkpt.is_full()`), symmetric with RAS/iPred checkpoint SMs. So a full cpred checkpoint backpressures BAC (stall) instead of raising — mirroring hist_buf's graceful path, making the leak fail-soft (correct stall) instead of a hard RuntimeError, and removing the schedule-order sensitivity. ADR-0014 §4.2 already syncs all sub-predictor SRAMs at the same index; this extends the documented fullness gate to the checkpoint SMs.

Both parts are O(1), pending-buffered (ADR 0004), no new cross-cycle `U<U` constraints, no new unbounded loops — HW-friendly.

### Repro recipe + validation test set

```bash
cd /home/chenpeng/gem5/src/cpu/pyo3
export PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=0 PYTHONHASHSEED=0
python3 tools/sched_bisect/pyo3_run_one.py rv64ui-v-add --max-cycles 60000   # pre-fix: ERROR "no free"
```
Validation: target `rv64ui-v-add`, `rv64uf-v-fadd`, `rv64ua-v-amoxor_d` and the `-v-` suite ERROR subset (`rv64um-v-*`, `rv64uc-v-*`, `rv64ua-v-*` amoxor/max/min/lrsc, `rv64uf/ud-v-*`) → PASS at det=1 and across `PYMTL3_SCHED_PERM_SEED=0..11`. Regression: `rv64ui-p-add`, `rv64si-p-dirty` (ADR-0016's original target — MUST not regress), `rv64ssvnapot-p-napot`, `-p-`/`-si-` neighbors. Block tests: BPredUnit, gshare, StorageManager, Fetch/Decode/Frontend (`o3-block-tests/`). Sanity via `VV_DEBUG=1`: `cpred.chkpt` free must not reach 0 and commit-walk `release` count must rise.

### Spec/ADR ref + flags

- Restores **ADR 0014** (1:1 hist↔checkpoint, each row freed once) and the "all SRAMs synchronized at the same index" lockstep; reconciles the **ADR 0016** end-of-bb hold with 1:1 release; touches the **ADR 0015** deferred mid-block-branch placeholder territory (but Part 1 avoids needing the full placeholder mechanism by freeing the commit of a solely-owned row).
- Specs: `BPredUnit_Block_Spec.md` §2.1 (hist fields), §2.3 (checkpoint SRAMs "indexed by same bb_idx"), §3.3/§3.4 (squash type 0/1), §3.6 (placeholder clone), §5.2.1 (history-full predict rejection); `Frontend_Block_Spec.md` §2.2.2 (StorageManager alloc/squash/free), §3.5.2 (`squashBpuHistories`).
- **FLAG — spec-gap (hard-decision, report UP):** neither the spec nor ADR 0016 defines how a **deferred mid-block loop branch** (the ADR-0015 §Q4 TODO, never-resolved case) releases its committed checkpoint row. ADR 0016 (Status: Accepted) specifies release on `target_end`, which this loop branch never reaches as an FT-exit. Part 1 resolves this by freeing solely-owned committed rows regardless of `target_end`; an alternative is to implement the full ADR-0015 mid-block anchor (bigger, previously deferred). **The grill must choose Part 1 vs full-ADR-0015 anchor.**
- **FLAG — spec-gap:** `BPredUnit_Block_Spec` §5.2.1 requires rejecting predict on `hist_buf` full but is **silent on the cpred checkpoint SM full condition**; Part 2 amends the fullness gate to cover it. Recommend a one-line spec amendment (predict_req_ready extended to all BPU storage SMs).
- **FLAG — HW-friendly:** both parts O(1)/bounded/pending-buffered. No unbounded loops, no polling-vs-scheduling issue.

---

## Out of scope / deferred

- **fence_i hist over-hold (2-A), MCE producer wiring (G-D), mid-block-branch placeholder (ADR-0015 §Q4)** — separate tracked TODOs in `status.md`; Part 1 is deliberately scoped to NOT require the full ADR-0015 placeholder (it frees via commit of solely-owned rows instead). If the user prefers the full placeholder mechanism, that changes scope to a larger merger with 2-A; otherwise it stays deferred.
- **Pure `-v-` throughput** (evict→memcmp mispredict ~40-60 cyc/iter) — the mid-block-branch bpred gap is a performance TODO, not this correctness leak; `VV_CYCLES=60000` cap stays.
