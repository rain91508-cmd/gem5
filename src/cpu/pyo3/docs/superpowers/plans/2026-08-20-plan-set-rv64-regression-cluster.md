# Plan-set 2026-08-20: rv64*-p-* regression cluster (post-ADR-0016)

Analyzer findings from Phase 1 (2026-08-20). Two analyzers ran in parallel
(`sa-mi-illegal-pymtl3`, `sa-rv64-cluster-pymtl3`). This is the authoritative
input for the grill gate and Phase-2 implementers.

## Cross-fix conflicts (read first)

- **`commit_cl.py` is touched by BOTH Problem 1 (interrupt priority) and
  Problem 2-A (ADR-0016 leak, `rob_set_end_of_bb` emit).** Merge order: run
  Problem 1 first (it is critical + lowest-risk: a faithful spec-ordering
  restoration), then Problem 2-A force-re-copies canonical.
- **`bpred_unit_cl.py` (Problem 2-A) is untouched by Problem 1**, so no
  conflict there; only the shared `commit_cl.py` needs ordering.

---

## Problem 1 — rv64mi-p-illegal: interrupt computed but never TAKEN (CRITICAL)

### Root cause
The interrupt is correctly computed, captured and latched
(`int_valid=True`, `mip=0x2`, `mie=0x2`, `mstatus.MIE=1`), but the commit-walk
never takes it. The interrupted spin-`j` ROB-head (sn=1645, pc=0x800001f8) is
left `is_squashed` (`robhi_status==2`); in `commitInsts()` the squashed-head
bulk-retire (`if head.robhi_status == 2`, commit_cl.py:1098) is coded as the
**first** branch and retires every contiguous squashed head to ROB-empty, while
the interrupt-take is a **later `elif` nested under `if head_valid:`
(commit_cl.py:1078)** — so once the ROB empties, the take is permanently
unreachable → commit sits in `Running` forever → TIMEOUT ~60K.

### Evidence (≤10 lines)
```
[INT_PENDING_HEAD] pc=0x800001f8 sn=1645 status=2 rc=0 canhandle=True ...
cyc=2842 status=0 lastcmt_pc=0x800001f8 nrob=0 int_valid=True
  int_pc=0x800001f8 trap_inf=False mstatus=0xa00000888 mie=0x2 mip=0x2
```

### Affected blocks/functions
`o3/commit_cl.py` — `up_commit` → `commitInsts()` loop: priority between the
squashed-head bulk-retire (now step 6) and the interrupt-take (now step 2),
plus the interrupt-take's nesting under `if head_valid:`.

### Proposed mechanism (functional spec)
Restore `Commit_Block_Spec.md` §3.2 ordering (step 2 = handle pending interrupt
ABOVE step 6 = squashed-head bulk retire) and §3.11 empty-ROB reachability:

- **Priority invariant:** when `interrupt[tid].valid && canHandleInterrupts &&
  !iew_has_stores_to_wb && !committedStores` holds, it takes precedence over the
  squashed-drain and normal `commitHead`. Evaluate the take **before** the
  `robhi_status==2` drain each iteration.
- **Empty-ROB reachability:** evaluate the take at the **outer** commit-walk
  scope (`Running` status), NOT nested behind `if head_valid:`. On an empty ROB,
  `head_valid` is false but a pending interrupt must still be taken; the
  interrupted-PC source = `_state_pc` (self-loop 0x800001f8, matches Spike's
  mepc exactly). Faithful to spec §3.2 step 2 + §3.11 + plan-set Decisions 1-4.
- **Take path itself is correct/unchanged:** cpu_trap → vectored mtvec target
  0x80000404, mcause=SSIP sentinel, trap_squash+redirect, bc_clear_interrupt.

### Validation set
Target `rv64mi-p-illegal` → **exit_code=5 @~1718cy**; all other `rv64mi-p-*`
(breakpoint, csr, ma_addr, ma_fetch, mcsr, pmpaddr, sbreak, scall, misaligned,
zicntr, instret_overflow); `rv64si-p-*` 7/7; Commit 65 + O3Control 45 +
Testbench 100; off-path spot-check `rv64ui-p-add`.

### Spec/ADR ref + flags
- Restores `Commit_Block_Spec.md` §3.2 step 2/step 6, §3.11,
  `2026-08-14-plan-set-ssip-interrupt-delivery.md` Decisions 1-4.
- **FLAG — code-vs-spec priority divergence (NOT a design change):** code puts
  squashed-drain first + nests take under `if head_valid:`; spec puts interrupt
  first + makes it empty-ROB-reachable. Mechanism is a faithful restoration, so
  no design decision needed — but confirm at grill. Open verification: empty-ROB
  interrupted-PC source (`_state_pc`) is architecturally exact (plan-set D4).

---

## Problem 2 — rv64-* broad cluster: SEVERAL distinct causes

### Root cause — ADR 0016 is CONFIRMED as a contributor but REFUTED as the
single common cause. The decisive evidence: forcing the ADR-0016 gate wide-open
does NOT clear the failures — only the fence_i leak flips TIMEOUT↔crash. The
cluster splits into four distinct findings:

### 2-A. ADR-0016 hist over-hold leak — `rv64ui-p-fence_i`
**Spec gap / hard decision — needs grill.** The gated head-advance
(`hist_release_head` at bpred_unit_cl.py:1162) is gated by the single
per-walk flag `_next_update_fsm_target_end` (up_bpu_comb ~666-678), which
reflects only whether the *final walk target* is a block-end, yet gates
releasing *each intermediate head*. A mid-block shared row correctly holds,
but the K older loop/committed rows also in the same walk must still drain —
they don't, so hist rows never drain → `StorageManager: no free entries` at
det=0 / TIMEOUT at det=1. This is the **opposite** bug from the one ADR-0016
was designed to fix. The per-walk single flag cannot both hold the shared
block-end row and drain the rest → **requires a per-row free predicate (a
design change), per pyo3-debug iron rule I report up, no patch.**
- Affected: bpred_unit_cl.py (`_do_update_step`, `up_bpu_comb`,
  `hist_release_head`), commit_cl.py (`rob_set_end_of_bb` ~939, emit ~1502),
  bac_cl.py (tgt_end wiring ~551-560).
- Validation: fence_i PASS (no TIMEOUT, no `no free entries`) + no regression
  of `rv64uf-v-fadd`, `rv64ui-v-beq`/`jal`/`add`, BPredUnit 34/34,
  `rv64ua-p-amoadd_w`.
- **FLAG — HW-UNFRIENDLY guard risk:** a per-row free predicate computed in a
  linked-list walk reads many rows/commit (combinational pressure in RTL).
  Preserve a cheap per-row bit, not a per-head reshape scan.

### 2-B. `rv64ui-p-auipc` pure wedge — squash/replay livelock (NON-ADR)
TIMEOUT under BOTH schedulers; never leaks, never completes. Wedges `test_2`
(li gp,2), committing the same seq repeatedly (seq 3538-3541 same pc). Likely
commit/squash refetch loop — possibly the `0xffffffffffe0xxxx` PC-sign-extension
defect (status.md logs as a separate pre-existing issue) or CSR/trace skew.
**NOT root-caused in this analyzer; needs a dedicated analyzer.**

### 2-C. `rv64ui-p-ld_st` + AMO TIMEOUTs non-repro — constraint nondeterminism
ld_st TIMEOUT at det=1 but PASS at det=0 (seed 42); AMO TIMEOUTs from the sweep
do NOT reproduce (amoadd_w PASSes 889cy here). Missing-constraint nondeterminism
signature (CL discipline; per pymtl3-modeling). **Needs a SCHED_BISECT round,
separate from the hist gate.**

### 2-D. `rv64si-p-dirty` (exit=1339) + `icache-alias` (exit=7) — wrong-value
**non-leak, pre-existing trap** (documented at HEAD as baseline-identical, NOT
the ADR-0016 mechanism). Clean tohost with wrong committed value.

### Recommended sequencing (for grill)
1. **Problem 1 (illegal)** — fix now; critical, low-risk, faithful restoration.
2. **Problem 2-A (ADR-0016 leak)** — grill on the per-row free redesign
   (hard decision / design change). This + Problem 1's commit_cl.py conflict
   resolves by running P1 first.
3. **Problem 2-B (auipc)** and **2-C (sch*nondet)** — dispatch fresh dedicated
   analyzers after 1 & 2-A land; they are independent of the hist gate.
4. **Problem 2-D (si-p-dirty/icache-alias)** — separate pre-existing ticket;
   defer or scope independently.

## Analyzer copies
- Problem 1: `sa-mi-illegal-pymtl3` (ill legal diagnostics reverted to
  source-identical canonical per report).
- Problem 2: `sa-rv64-cluster-pymtl3` (left source-identical to canonical,
  all diagnostic edits reverted).
