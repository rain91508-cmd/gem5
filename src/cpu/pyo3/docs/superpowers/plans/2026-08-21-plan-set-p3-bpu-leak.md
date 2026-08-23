# Plan-Set: P3 — rv64mi-p-illegal BPU StorageManager checkpoint leak

**Date:** 2026-08-21
**Analyzer:** analyzer-p3-bpu-leak (run_00011, re-run as analyzer-p3-complete) on
`sa-p3-bpu-leak-pymtl3` (has P1+P2 fixes + `P3_DEBUG` env-gated diagnostics).
**Grill decision (user, 2026-08-21):** O(1) per-predictor `squash_to` reading each
predictor's checkpoint idx from the hist anchor entry; every hist entry records ALL
predictor checkpoint idxs regardless of whether the branch allocated that predictor.
Fix code AND amend the spec after the solution is aligned. Proceed with implementation now.

## ADDENDUM (2026-08-21, after implementer review) — SECOND defect found: SRET/SPP bug + TB trap-handling deviation

**Status:** P3 checkpoint-leak fix IMPLEMENTED + verified effective (deadlock gone, gshare_chkpt stable at free=23; test completes 2816cy). BUT `rv64mi-p-illegal` now fails exit=5 (bad5). Full root-cause + verified trace in the grill record. **User-directed architecture change: ADR 0040 (CSR SFU)** — see
`docs/superpowers/o3_execute/adr/0040-csr-sfu-architecture.md`.

### Root cause (exit=5)
1. `test_tsr`'s `sret` at 0x80000294 executes in S-mode with sstatus.SPP=1.
2. The TB `_cpu_trap_handler` (o3_testbench/o3_core_bare_metal_tb_cl.py:1399-1414)
   restores privilege from **MPP** (bits 12:11) for ALL return-from-trap (fc==0)
   instructions. RISC-V priv §3.1.6.4 requires **SRET → SPP** (bit 8).
3. Model enters U-mode after the sret; bad8 (0x80000298) traps from U-mode;
   bad9's `csrw sepc` (0x800002a8) traps (priv=0 < S) → handler default-fail → tohost=5.
4. pyisa `do_sret()` (runtime.py:1705) implements SPP correctly — the CL never calls it.

### User-grilled architecture (ADR 0040, AUTHORIZED)
- **Dedicated CSR SFU** (Branch cluster, 1 instance): takes IprAccessOp +
  SYSTEM_PRIV (sret/mret/mnret/wfi/ecall) + fence.i; SRET/MRET re-routed from
  IntALU to the CSR SFU; non-spec issue at ROB head (scheduleNonSpec, exists).
- **Per-CSR write ports** on CSRFileCL (dedicated wen/wdata per CSR —
  mstatus/mepc/mcause/mtval/priv/sepc/scause + hypervisor), all committed in
  the SAME @update_ff edge (atomic multi-CSR update). Renamable CSRs (fflags)
  carry the renamed physical CSR number.
- **Per-cluster restricted CSR ports:** Int cluster no CSR access; FP cluster
  fflags/frm/fcsr only; BranchFU no CSR; only the CSR SFU has the full port set.
  Replaces the current universal `csr_read` wiring (iew_cl.py:411-415).
- **Core-owned trap semantics:** the CSR SFU's compute implements SRET (SPP)/
  MRET (MPP)/MNRET/ECALL/EBREAK/WFI/illegal-fault state updates (mirroring pyisa
  do_sret/do_mret), reading/writing CSRFileCL directly.
- **TB = external effects only:** magic-store exit + memory emulation; the
  `_cpu_trap_handler` is deleted; no TB ISA-state mutation.
- **Verified architecture facts:** Branch cluster has ONLY 2 BranchFUs (no
  IntALU — SRET/MRET run on IntALU today, FU_Branch's IntAluOp is a latent
  config fallback); all 5 ReadOperand clusters currently share the universal
  csr_read port (category-gated, not port-limited).

### FINAL DESIGN (user-grilled 2026-08-21, two mechanisms + shared fault entry)

**The CSR SFU and the fault path are TWO DISTINCT mechanisms, both applied at
the ROB head in Commit. The FUPool computes the per-CSR update dict but NEVER
writes CSR state at execute.**

1. **Mechanism 1 — CSR SFU commit update:** when an SFU-routed instruction
   (sret/mret/mnret/ecall/wfi/CSR_*) COMMITS at the ROB head, its pre-computed
   per-CSR update dict (priv/mstatus restore for returns; mcause/mepc for
   ecall/wfi) is applied via `csr_file.trap_write(tid, dict)`. The dict is
   computed at execute (mirroring pyisa do_sret/do_mret) and carried
   FUPool bundle → WB → ROBEntry.
2. **Mechanism 2 — fault-taken update:** speculative faults are recorded at the
   ROB, but **only the OLDEST NON-SQUASHED faulted instruction's fault info is
   saved — one shared per-thread fault slot**. When that instruction reaches the
   ROB head, Commit takes the fault and applies its per-CSR update dict
   (mcause/mepc/mtval/priv — computed at execute from fault_info + pc, carried
   the same way). A younger fault never overwrites the oldest; a squashed
   faulted entry is skipped (the next-oldest non-squashed fault survives).
3. **Carry path:** `FUCompleteBundle.trap_updates` (new dict field) →
   `wb_rob_update_trap_updates` → `ROBEntry.trap_updates` (or the shared
   per-thread fault slot for M2). Commit applies at the head only.
4. **FUPool:** computes `_updates` dicts for BOTH the SFU ops (M1) and any
   faulted instruction (M2), sets `bundle.trap_updates`, and never calls
   trap_write. The existing `bundle.fault_detect/fault_type/actual_target` flow
   (Commit's redirect + squash) is unchanged.
5. **ROB shared fault entry:** the ROB keeps the oldest non-squashed faulted
   entry's info per thread (seqnum + fault + trap_updates), replacing the
   per-entry-fault-only storage for the TAKE decision (per-entry fault may stay
   for the squash-walk bookkeeping, but the TAKE uses the shared oldest slot).
6. **Squashed/wrong-path:** a squashed faulted entry never reaches the head →
   its dict never applies. A wrong-path fault is recorded (if it's the oldest
   non-squashed at the time) but if squashed before commit, the slot is
   released to the next-oldest non-squashed fault.

**This supersedes the earlier execute-time trap_write** (which corrupted state
for speculative non-SFU faults like the c.unimp). The TB handler is already
stubbed to no-mutation (returns redirect only).

### Cross-fix conflicts (updated)
- **ADR 0040 / CSR SFU touches:** params.py (FU config), dispatch_cl.py
  (SYSTEM_PRIV → branch cluster), iew_cl.py (RO/FU wiring, csr_read per-cluster
  restriction), fu_pool_cl.py (SYSTEM_PRIV operand path), read_operand_base_cl.py
  (CSR pre-reads), write_back_cl.py (csr_write routing), csr_file_cl.py (per-CSR
  ports), commit_cl.py (drop TB cpu_trap), o3_testbench (delete handler).
- **Conflicts:** `commit_cl.py` also touched by P1 (landed) + pending 2-A
  (fence_i) — sequence CSR SFU after P1/P2/P3 merge. `fu_pool_cl.py` touched by
  P2 (landed) — CSR SFU builds on it. `read_operand_base_cl.py` touched by P2 —
  same. No overlap with bpred_unit_cl.py/gshare_cl.py/storage_manager_cl.py
  (P3's landed fix).

---

## Problem P3 — rv64mi-p-illegal deadlock: gshare checkpoint SM leak on trap-squash (CONFIRMED)

- **P3 touches `o3/bpred_unit_cl.py` (+ `o3/gshare_cl.py` / `o3/storage_manager_cl.py` as
  release targets, and the hist-entry field creation in `bpred_unit_cl.py` / its types).**
  Disjoint from all landed fixes: P1 (`commit_cl.py`), P2 (`read_operand_base_cl.py`,
  `fu_pool_cl.py`, `pyisa/out/`, `standard.isa`), auipc (`per_thread_fetch_cl.py`),
  rvc (`decode_cl.py`). **No overlap → run now, parallel-safe.**
- **Pending Problem 2-A (fence_i ADR-0016 hist leak)** touches `commit_cl.py`
  (`rob_set_end_of_bb` emit) + the ADR-0016 hist release — NOT `bpred_unit_cl.py`
  hist-entry fields. **No file overlap with P3.** 2-A stays a separate grill/implement
  (per handover), sequenced after P3 lands.
- **INTRA-P3 note (implementer must keep consistent):** the "always record all
  predictor idxs" change ALSO affects the **commit-walk release** path (same hist
  fields read by `bc_commit_*`). Keep the 1:1 invariant: each checkpoint row is
  released EXACTLY once — by its allocating branch's commit, or by a bulk-squash
  truncation. Do NOT let non-allocating entries' inherited idxs double-free.

---

## Problem P3 — rv64mi-p-illegal deadlock: gshare checkpoint SM leak on trap-squash (CONFIRMED)

### Root cause

The bulk squash-to path (`_do_squash` type 0/1 → `_bulk_squash_to`) frees the
`hist_buf` rows younger than the anchor via `hist_squash_to`, but never releases the
**gshare checkpoint rows** (`condBbIdx`) referenced by those freed hist entries back to
the gshare checkpoint StorageManager's free list. After ~4 traps' worth of wrong-path
`cpred_lookup` allocations, the `gshare_chkpt` SM (depth=64) fills →
`RuntimeError: StorageManager: no free entries (depth=64)` → rename stalls → deadlock.
Same leak family as ADR-0014 (`no free entries, depth=64` on rv64uf-v-fadd) and
ADR-0015 Plan-Gap 3.

### Evidence (from `P3_DEBUG` occupancy + squash prints, copy)

```
[P3-SM] depth=64 free=64 head=[-1]      <- ipred ckpt (empty)
[P3-SM] depth=64 free=0  head=[5]       <- gshare_chkpt  (FULL — the leaking SM)
[P3-SM] depth=64 free=15 head=[21]      <- hist_buf      (rows freed fine)
[P3-SM] depth=64 free=64 head=[-1]      <- ras_chkpt     (empty)
[P3] _do_squash BULK tid=0 bb_idx=51 type=1 condBbIdx=63 rasBbIdx=-1
[P3] _do_squash BULK tid=0 bb_idx=52 type=1 condBbIdx=62 rasBbIdx=-1
EXC RuntimeError: StorageManager: no free entries (depth=64)
RESULT rv64mi-p-illegal seed=42 hashseed=0 det=1 exit=None cycles=-1 status=ERROR
```

BULK squashes run with valid anchors (`bb_idx=51/52`, `condBbIdx=63/62 >= 0`) — NOT an
early-return/no-release path. `hist_buf` stays `free=15` (bulk squash frees hist rows
correctly) while `gshare_chkpt` stays `free=0`: the anchor's own checkpoint is restored
via `cpred_squash_to_req(condBbIdx)`, but the checkpoints of the freed younger hist rows
are never pushed to the gshare free list.

### Affected block(s)/functions

- `o3/bpred_unit_cl.py`: `_bulk_squash_to` (the missing release site), hist-entry
  creation (record-all-idxs), commit-walk release consistency.
- `o3/gshare_cl.py` / `o3/ras_cl.py` / `o3/ipred_cl.py` (or equivalent): `squash_to`
  semantics for a recorded INVALID idx (must truncate the whole checkpoint SM).
- `o3/storage_manager_cl.py`: free-list `squash_to`/release (existing O(1) chain
  append is correct — caller-side fix only).

### Proposed mechanism (AUTHORIZED — user-grilled 2026-08-21; implementer realizes ONCE, translation-only)

**Invariant restored:** *a hist-buffer squash-to truncates each sub-predictor's
checkpoint list to the anchor's recorded checkpoint idx — O(1) per predictor — and every
hist entry carries a valid recorded idx for ALL predictors, allocated or not.*

1. **Record-all-idxs (hist-entry design change):** every hist_buf entry records
   `condBbIdx`, `rasBbIdx`, `indBbIdx` = the CURRENT checkpoint index of each
   sub-predictor at entry-allocation time, **regardless of whether that branch
   allocated the predictor**. A branch that allocates records its NEW checkpoint idx;
   a non-allocating entry (or a branch that doesn't touch that predictor) inherits the
   current head idx. Fields are never "-1" for a predictor whose SM is non-empty;
   INVALID (-1) only when the predictor's checkpoint SM is empty at alloc time.
   Consequence: multiple hist entries may share the same recorded idx — the checkpoint
   row is OWNED by the newest allocating instruction at-or-before that entry.

2. **O(1) per-predictor squash_to (bulk squash):** `_bulk_squash_to(tid, bb_idx)`
   reads the anchor entry's three recorded idxs and issues exactly one
   `cpred_squash_to_req(condBbIdx)` / `ras_squash_to_req(rasBbIdx)` /
   `ipred_squash_to_req(indBbIdx)` per predictor (when the idx is valid). Each is an
   O(1) free-list truncate on the checkpoint SM: keeps the anchor's snapshot, frees
   ALL checkpoints younger than it (exactly the freed hist chain's checkpoints, 1:1 in
   program order — ADR-0014 discipline). Constant work (3 calls) per bulk squash —
   HW-friendly, no unbounded loops.
   - **Edge (INVALID idx):** when the anchor's recorded idx for a predictor is
     INVALID (SM was empty at anchor-alloc), squash_to(INVALID) must truncate the
     WHOLE checkpoint SM (free all younger checkpoints). Verify/implement the
     INVALID → truncate-all semantics in the sub-predictor `squash_to`; do NOT treat
     it as a no-op (that would re-leak).
   - **Placeholder (type=2):** its `condBbIdx` is a clone of the anchor's — the
     checkpoint row is owned by the anchor; bulk squash / commit-walk release it
     once. With record-all-idxs the placeholder simply inherits the current head like
     any other entry. No double-free.
   - **Commit-walk consistency:** the `bc_commit_*` release path reads the SAME hist
     fields. With always-valid idxs, release must fire only for the ALLOCATING entry
     (or be idempotent per row) so an inherited idx shared by N entries is not
     released N times. Each checkpoint row released exactly once total (commit of its
     allocating branch, or squash truncation).

3. **Buffering (SAME-CYCLE rule):** all new release calls are CalleeIfcCL method
   calls from the existing `@update_once` squash path, committed by the
   sub-predictor/StorageManager `@update_ff` (ADR 0004 pending-op pattern). No new
   same-cycle read-after-write, no new `U<U` cross-cycle constraints. Do NOT put the
   per-predictor squash loop in `@update_ff`.

### Repro recipe + validation test set

```bash
cd /home/chenpeng/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=$PWD/sa-p3-bpu-leak-pymtl3
export PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SCHED_PERM_SEED=0 PYTHONHASHSEED=0
python3 tools/sched_bisect/pyo3_run_one.py rv64mi-p-illegal --max-cycles 60000
# pre-fix: status=ERROR, "StorageManager: no free entries (depth=64)" ~trap 4 (6.5s)
# post-fix: PASS (exit=1) — all 6 traps handled, ends in j pc-0x10 spin + write_tohost gp=1
# (matches spike-traces/rv64mi-p-illegal.trace tail)
```

Validation set (must all PASS after fix):
- Target: `rv64mi-p-illegal` → PASS (exit=1).
- Regression: `rv64ui-p-auipc`, `rv64uc-p-rvc`, `rv64ui-p-jal`, `rv64ui-p-add`,
  `rv64si-p-dirty` (leak-prone; must not regress).
- CSR/system: rv64mi (`rv64mi-p-ma_fetch` — currently TIMEOUT, re-check as P3b),
  rv64si/rv64ui CSR+system tests using mret/sret/ecall/wfi.
- Block tests: BPredUnit, StorageManager, Fetch, Decode (`o3-block-tests/`).
- Sanity via existing `P3_DEBUG=1` occupancy print: after fix, `gshare_chkpt` free
  count must RISE on every bulk squash, matching `hist_buf`.

### Spec/ADR ref + flags

- Specs: `docs/block_spec_cl/BPredUnit_Block_Spec.md` §3.3/§3.4 (squash type 0/1),
  §2.1 hist_buf entry fields (`condHistIdx`/`rasHistIdx`), §2.3 checkpoint SRAMs
  "indexed by the same bb_idx", §3.6 placeholder clone;
  `docs/block_spec_cl/Frontend_Block_Spec.md` §2.2 (StorageManager squash_to
  "discards all entries younger than bb_idx"), §3.5.2 `squashBpuHistories` ("restore
  all 4 BPU sub-predictor SRAMs to pre-FTQ state"), §3.5.3 corrective squash.
- **SPEC-GAP (user-approved fix + amend):** the specs describe *restoring* the anchor
  checkpoint but are SILENT on releasing the checkpoints of freed younger hist entries;
  and §2.1 does not state that every entry records all predictor checkpoint idxs.
  Amend: "the background FSM frees entries from oldest_anchor+1 to old tail **and
  releases each freed entry's sub-predictor checkpoint rows**" + record-all-idxs
  sentence. Amendment made by main agent at merge (canonical docs), after the aligned
  solution lands.
- ADRs: `superpowers/storage_manager_free_list/0001` (O(1) free-list append — reuse
  for checkpoint SMs), `superpowers/cl_model_checklist_review/adr/0004` (pending-buffer
  all), `superpowers/o3_core/adr/0014` (1:1 hist↔checkpoint discipline; same leak
  signature), `0015` (Proposed; PG-3 same signature), `0016` (commit-walk side, not
  this squash side).
- **Flags:** spec-gap (above, user-directed); hard-decision RESOLVED at grill (O(1)
  per-predictor squash chosen over per-row release); HW-friendly (all O(1) SM ops,
  pending-buffered, bounded).
