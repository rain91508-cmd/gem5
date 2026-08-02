# PyO3 CL Model - Project Status

> ## ⚠️ VERIFIED GROUND TRUTH — 2026-08-02 (agent hand-off continuation)
>
> The "PASS (38)" list below (dated 2026-07-29) is **NOT reproducible** from
> `git HEAD`. The 6 uncommitted files the SESSION_HANDOFF marked "unverified /
> abandoned deadlock" actually contained **real fixes**; they are preserved in the
> `sa-*` snapshot copies (`sa-intiq`, `sa-lsq`, `sa-fudisp`, `sa-iqbase`, ...),
> NOT in `sa-jalr` (which == HEAD). Restoring `sa-intiq`'s `o3/` files recovers
> the working state.
>
> **Current verified state** (`sa-intiq` o3/ + sltiu fix + load-order fix +
> jalr npc fix, `--max-cycles 5000`, isolated subprocess per test):
> - **PASS (29):** add, addw, addi, and, andi, auipc, lui, or, ori, simple, sll,
>   sllw, slli, slt, slti, sltiu, sra, srl, srli, sub, subw, xor, xori, ...
> - **FAIL (4):** sh (tohost=19), slliw (tohost=67), sraw (67), srliw (67)
> - **TIMEOUT (21):** beq, bge, bgeu, blt, bltu, fence_i, jal, jalr?, lb, lbu,
>   ld, ld_st, lh, lhu, lw, lwu, ma_data, sb, sd, st_ld, sw
>   (and sh shown under FAIL). Verified: **jalr PASS, sltiu PASS** (both hand-off
>   "pending" items are now FIXED).
>
> **Deadlock confirmation:** lw/jal/beq/sb all **deadlock at 30k cycles** (not
> slowness). Load/branch/jump/store tests hang. Hypothesis: a store-path
> (LSQ/D$/TSO) completion deadlock — most riscv-tests end with a store to
> `tohost`, so a broken store stalls the epilogue of nearly every test. This is
> the dominant remaining blocker.
>
> **Key fixes applied this session:**
> 1. **sltiu (root cause FOUND + FIXED)** — `util/pyisa/out/riscv/isa_header.py`
>    `Sltiu.__init__`: `imm = sext(IMM12(...),12)` left `imm` a *negative* Python
>    int → `(Rs1 & mask) < imm` did a **signed** compare → wrong for negative
>    immediates (`sltiu x0,0,-2048`). Fix: mask after sext →
>    `sext(IMM12(...),12) & 0xFFFFFFFFFFFFFFFF`. VERIFIED: sltiu now PASS.
>    NOTE: edits a *generated* file (Trap #1) — move to pyisa generator
>    (`pymtl3/pyisa/gen_riscv.py`) for durability.
> 2. **Load-order fix re-applied to all 3 sites** (`decode_cl.py`,
>    `dispatch_cl.py`, `per_thread_fetch_cl.py`): insert `util/pyisa/out` on
>    `sys.path` BEFORE `pymtl3` so patched ISA shadows bundled. (Hand-off had it
>    on only 2 of 3.)
> 3. **jalr npc fix preserved** in `fu_pool_cl.py` (`npc = npc_v + 4` when not
>    taken) — VERIFIED: jalr now PASS.
> 4. **Recovered 6 o3/ files from `sa-intiq`** (rename_cl, iew_cl, int_iq_cl,
>    iq_cl, lsq_parent_cl + worker) → passes 12 → 29.
>
> **Conclusion / next step:** The hand-off framing ("3 pending: jalr, sltiu,
> sv39/store") was wrong — jalr + sltiu are FIXED. The real remaining blocker is
> a **store/LSQ completion deadlock** (and W-extension shift bugs slliw/srliw/sraw,
> and W-shift `sh` tohost=19). Investigate `lsq_parent_cl.py` /
> `sq_store_cl.py` store writeback→commit path next.

---

Last updated: 2026-08-01 (session: **moved all completed-task narratives to session_log.md; status.md is now a lean live board. `rv64ui-p-add` seed-31 deadlock RESOLVED (ROB Phase-3 phys-reg leak via `squash_seq`). Remaining open work: store path (sb/sh/sw/sd), jalr, subw, sltiu.**)

> **History moved to [session_log.md](session_log.md).** All completed-task
> narratives (cl_checker fv-strict sweep, R_VAR/R14b/R17 cleanups, the
> rv64ui-p-add nondeterminism + main-cluster constraint fix, sub-agent copy
> feasibility, the 2026-07-29 IQ-seqnum/SRE work, and the seed-31
> resolution) now live there in reverse-chronological order. This file is a
> live status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

## Current Focus

**Ready for next task.** The `rv64ui-p-add` seed-31 deadlock (the last open
item from the nondeterminism investigation) was resolved 2026-08-01 — root
cause was a physical-register leak in the ROB Phase-3 squash-walk free
collection, fixed by adding a `squash_seq` field to `ROBEntry`
(`rob_cl.py`, 5 edits, no constraint changes). See the 2026-08-01
session_log.md entry for full root cause + fix + verification.

**Next candidate work** (pick one): the store-path issues (`sw`/`sd`
deadlock, `sb`/`sh` tohost=5 functional bug, `fence_i` TIMEOUT) are the
highest-impact open items — see Open Issues below. Other open FAILs:
`jalr` (tohost=5), `subw` (tohost=67), `sltiu` (tohost=13).

## Test Status

Run tests in SEPARATE Python processes (or with the `reset_pymtl3_test_state`
fixture) — sharing one process causes state leakage and spurious failures.
Use `run_all_rv64ui_p.sh` (spawns a subprocess per test).

Full rv64ui-p suite run 2026-07-29 (post IQ seqnum filtering + rename/commit
regression fixes + D2 guard removal + D2 setRegSquash spec alignment) with
PYMTL3_SEED=0, PYTHONHASHSEED=0, each test in a separate process (44 tests,
60s timeout each):

### PASS (38)

| Test | Notes |
|------|-------|
| rv64ui-p-addi | |
| rv64ui-p-addiw | W-suffix fix (sext 32) |
| rv64ui-p-add | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-addw | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-sub | |
| rv64ui-p-and | |
| rv64ui-p-andi | |
| rv64ui-p-or | |
| rv64ui-p-ori | |
| rv64ui-p-xor | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-xori | |
| rv64ui-p-slt | |
| rv64ui-p-slti | |
| rv64ui-p-sltu | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-sll | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-slli | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-sllw | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-srl | |
| rv64ui-p-srli | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-srlw | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-sra | |
| rv64ui-p-srai | |
| rv64ui-p-sraw | W-suffix fix (sext 32) |
| rv64ui-p-lui | |
| rv64ui-p-auipc | |
| rv64ui-p-jal | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-beq | **NEW PASS** — was branch path deadlock |
| rv64ui-p-bne | |
| rv64ui-p-blt | **NEW PASS** — was branch resolution bug |
| rv64ui-p-bltu | **NEW PASS** — was branch path deadlock |
| rv64ui-p-bge | **NEW PASS** — was nondeterministic (SEED=0 now works) |
| rv64ui-p-bgeu | **NEW PASS** — was nondeterministic TIMEOUT |
| rv64ui-p-lb | dispatch-loss fix |
| rv64ui-p-lbu | dispatch-loss fix |
| rv64ui-p-lh | **NEW PASS** — was TIMEOUT |
| rv64ui-p-lhu | dispatch-loss fix |
| rv64ui-p-lw | dispatch-loss fix |
| rv64ui-p-lwu | **NEW PASS** — was FAIL tohost=25 |
| rv64ui-p-ld | **NEW PASS** — was TIMEOUT |

### FAIL (4)

| Test | tohost | Notes |
|------|--------|-------|
| rv64ui-p-subw | 67 | Sub-word bug — known |
| rv64ui-p-sltiu | 13 | Immediate SLT unsigned — comparison bug |
| rv64ui-p-jalr | 5 | Target computation bug — known |
| rv64ui-p-sh | 19 | Store half — shifted from tohost=5 after D2 setRegSquash spec alignment (store path already broken) |

### TIMEOUT (4)

| Test | Notes |
|------|-------|
| rv64ui-p-sb | Store byte — shifted from FAIL(5) to TIMEOUT after D2 setRegSquash spec alignment (store path already broken) |
| rv64ui-p-sw | Store word deadlock — producers at gid 13/11 never complete |
| rv64ui-p-sd | Store double deadlock |
| rv64ui-p-fence_i | Depends on store path |

**Key improvement:** The nondeterminism that previously affected 11 tests
(add/addw/subw/sltu/sll/slli/sllw/srli/srlw/bgeu/jal) is GONE — all now
PASS consistently with SEED=0. All branch tests PASS. All load tests PASS.
Only store path issues remain. The D2 setRegSquash workaround has been
removed — code now matches Scoreboard spec §1.1.

### Other tests

| Test | Status | Notes |
|------|--------|-------|
| test_riscv_tests_smoke_add | PASS | |
| test_double_beq_lifo_invalidation | PASS individually; FAIL in TestIntegrationCheckpointRestore suite (state leakage) | Pre-existing, not from LSQ fixes. |
| test_jal_then_beq_uses_correct_checkpoint | PASS individually; FAIL in suite (state leakage) | |
| TestIntegrationCheckpointRestore (5) | 5/5 PASS individually; 3/5 as a group (state leakage) | |
| rename_map unit tests | 27/27 PASS | incl. LIFO invalidation + CAM lookup |

Block-level unit tests (verified 2026-07-30 against HEAD):

| Block | Tests | Notes |
|-------|-------|-------|
| FUPool | 51/51 PASS | incl. ADR0033 squash tests |
| FTQ | 82/82 PASS | |
| Rename | 34/34 PASS | |
| Dispatch | 26/26 PASS | |
| IQ | 132/132 PASS | incl. adr0033 + ADR 0034 SRE; 10 tests updated for producer_mask filter |
| IEW | 111/111 PASS | 6 CSR-wiring failures FIXED 2026-07-23. |
| RenameMap | 27/27 PASS | |
| LQCore | 116/116 PASS | incl. ADR0033 L1/L2 shift reg tests; R14b `next_lq` chain refactor (2026-07-31) |
| SQStore | 111/116 PASS | 5 pre-existing `forward_query` failures (unrelated to R14b work); R14b `next_sq` chain refactor (2026-07-31) |
| LSQParent | 265/265 PASS | +3 tests adjusted for 1-cycle @update_ff commit delay |
| ROB | 59/59 PASS | +`squash_seq` Phase-3 walk fix (2026-08-01) |

Constraint checker:

| Tool | Status | Notes |
|------|--------|-------|
| PendingVarCheckPass | 0 violations | Was 6; final fix in `LQCoreCL.set_pending_producers` + `lsq_parent_cl.py` + 3 LSQParent tests |
| R14b (single-writer `next_*`) | 0 violations / 0 waivers | `next_lq`/`next_sq` split into staged per-writer chain buffers (2026-07-31) |
| R17 (reset assignment) | 0 violations | 15 chain buffers reset in `@update_ff` reset branch (2026-07-31) |

## Recent Changes

Moved to [session_log.md](session_log.md). For the latest session entries,
see the top of that file (reverse chronological order). Most recent:
- 2026-08-01: `rv64ui-p-add` seed-31 deadlock resolved (ROB `squash_seq`).
- 2026-08-01: main FAIL-cluster constraint `U(fu_pool.up_fire_completions) < U(dispatch.up_process)`.
- 2026-07-31: cl_checker fv-strict sweep (0 errors, 21 files fixed), R14b/R17 cleanups, sub-agent copy feasibility.
- 2026-07-30: R_VAR waiver elimination.
- 2026-07-29: IQ seqnum filtering + SRE (ADR 0034) + rename/commit regression fixes.

## Diverge from Spec

Code changes that DIVERGE from the block specs (`docs/block_spec_cl/`) or
ADRs (`docs/superpowers/o3_execute/adr/`). Each entry should eventually be
reconciled: either update the spec to match the code, or fix the code to
match the spec. Verified 2026-07-30 via keyword scan + git diff review.

### ADR 0033 §1 — IQ slot recycling spec gap (1 divergence)

ADR 0033 §1 ([0033-...:41](file:///z:/home/cp/gem5/src/cpu/pyo3/docs/superpowers/o3_execute/adr/0033-global-iq-id-and-bitvector-dependgraph.md#L41))
claims: *"The producer's `consumer_mask` is cleared at deallocation time,
so no stale references exist."* §14 adds NACKed-entry pinning as a second
defense. In practice these invariants are insufficient — stale wakeups
from recycled consumer slots still occur. Two-part mechanism added:

**D1. `producer_mask` (active filter) + `producer_seqnums` (assertion checker)**
- Files: [int_iq_cl.py:85-101](file:///z:/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/int_iq_cl.py#L85-L101), [mem_iq_cl.py:100-103](file:///z:/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/mem_iq_cl.py#L100-L103)
- `producer_mask` (64-bit bitvector, bit k = depends on producer gid k)
  is the **active spec-based filter** that catches stale consumer-slot
  recycling (consumer gid bit left in producer's consumer_mask after
  consumer deallocation). Applied in both `wb_wakeup` AND `wb_nack`
  handlers.
- `producer_seqnums` dict `{producer_gid: expected_seqnum}` is a
  **checking mechanism only** — it does NOT filter. If `producer_mask`
  check passed (legitimate dependency) but seqnum doesn't match, it
  raises `AssertionError` to surface a stale producer-slot wakeup
  (same gid, different instruction instance — spec gap: §1 has no
  defense for this). Applied in both `wb_wakeup` AND `wb_nack` handlers.
- Plumbing: `_fu_real_complete_method`/`_fu_nack_method` broadcast
  seqnum → `iq_cl.py _wakeup_agg_method`/`_nack_agg_method` →
  `up_fanout_wakeup`/`up_fanout_nack` → `_iq_set_dependency_method`
  looks up producer seqnum.

**Verification (2026-07-29):** To confirm passing tests aren't passing
*because* of `producer_mask` filtering masking wrong wakeups, the
`producer_mask` filter was temporarily DISABLED (only seqnum assertion
active). Results:
- 8/8 previously-passing tests still PASS with identical cycle counts
  (addi=1146, and=2170, or=2238, add=2018, beq=1679, bne=1704,
  lw=1228, lb=1174).
- Zero `SEQNUM_MISMATCH` assertion errors fired on any test (passing
  OR failing).
- Conclusion: **the spec's `consumer_mask` clearing invariant is
  holding correctly** — no stale wakeups are occurring. The passing
  is NOT due to `producer_mask` filtering. The `producer_mask` filter
  was re-enabled after verification.
- Store failures (sb/sh/sw/sd) are NOT caused by the IQ wakeup
  mechanism — they're from a different root cause (store execution
  path: STA/STD lifecycle, LSQ store translation, DCache writeback).

### LSQ spec §3.10 — strictly-ordered load mechanism (D2)

**D2. GAP-4B strictly-ordered load polls instead of rescheduling** (design divergence)
- File: [lq_core_cl.py:1599-1611](file:///z:/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lq_core_cl.py#L1599-L1611)
- Code keeps `fsm="translated"`, `eff_addr_valid=True`, polls internally
  until commit head advances.
- Spec: [LSQ_Block_Spec.md:1065](file:///z:/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LSQ_Block_Spec.md#L1065) §3.10
  says clear `eff_addr_valid`, set fsm=idle, notify IQ to re-issue when
  load reaches commit head. [LQCoreCL_SubBlock_Spec.md:634](file:///z:/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LQCoreCL_SubBlock_Spec.md#L634) §5
  lists strictly-ordered load reschedule as OUT OF SCOPE.
- Issue: keeping `eff_addr_valid=True` makes the waiting load visible to
  CAMs/snoops, contradicting spec's "invisible to scans until re-issued."

### SQStore spec §3.8 — broadcast per-cycle bound (D3)

**D3. SQStore `dependents_broadcast` per-cycle cap** (permanent design extension)
- File: [sq_store_cl.py:1037-1100](file:///z:/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/sq_store_cl.py#L1037-L1100)
- Code caps broadcasts per cycle to `cfg_load_ports` via round-robin
  cursor persisted in `@update_ff`.
- Spec: [SQStoreCL_SubBlock_Spec.md:262-274](file:///z:/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/SQStoreCL_SubBlock_Spec.md#L262-L274) §3.8
  iterates `for sq_idx in range(SQSize)` with NO per-cycle bound.
- Why: hardware-realistic — a real SQ cannot broadcast to all entries
  simultaneously. Only delays broadcasts, doesn't change semantics.

## Open Issues / TODOs

### HIGH — Store path: sb/sh functional bug (tohost=5) + sw/sd deadlock

`sb` and `sh` now HALT (was TIMEOUT) but fail with tohost=5 — a
functional bug in the store byte/half path. `sw` and `sd` still
deadlock. The store execution path
(`execute_store_addr` → DTLB → `set_phys_addr` → `up_once_store_translated`
→ `up_once_waiting_data_to_executed` → `up_once_store_execute_resp`)
deadlocks somewhere in sw/sd. `fence_i` also TIMEOUTs (depends on stores).

For sw, debug tracing shows a MemIQ entry (gid=24, seq=410) waiting for
producers at gid 13 and 11 that never complete their `fu_real_complete`.

Needs pipeline trace to find where stores stall — likely a missing
wakeup, an LSQ completion that never fires, or a WriteBack drain that
never observes the store completion.

### MEDIUM — jalr target computation

`rv64ui-p-jalr` FAIL tohost=5. Target computation or link-register
writeback is wrong.

### MEDIUM — subw tohost=67

`rv64ui-p-subw` FAIL tohost=67. Sub-word (32-bit) subtraction bug.

### MEDIUM — sltiu comparison bug

`rv64ui-p-sltiu` FAIL tohost=13. Immediate SLT unsigned comparison
returns wrong result. Likely a sign/zero-extension of the 12-bit
immediate before the unsigned comparison.

### LOW — PendingVarCheckPass false positives (0 remaining)

PendingVarCheckPass now reports **0 violations**. The previous 6 were on
`LQCoreCL.set_pending_producers` writing `state_lq` directly; they were
fixed by converting the method to the standard `pending_*` → `@update_ff`
commit pattern (2026-07-28). The 1-cycle deferral is safe because a newly
inserted load cannot reach `up_once_load_translated` until DTLB translation
completes (>= 1 cycle). Three LSQParent tests were adjusted for the extra
@update_ff commit tick.

The pass still cannot match user-declared M-constraints in sub-components
(GenDAGPass propagates `M(s.x) < U(up_y)` to `U(caller_block) < U(up_y)`,
but the pass can't reverse the propagation). Any future violations should
be treated as real until proven otherwise.

### LOW — PendingVarCheckPass host filtering bug

pymtl3 submodule commit `23ec3ea5` misattributes the reader host for some
same-host violations. This only affects reporting text, not the violation
count. Needs a fix in the pymtl3 submodule, not the o3 model. Low impact
now that the violation count is 0.

### LOW — FENCE / No_OpClass spec compliance

The dispatch-loss fix (2026-07-27) normalized `No_OpClass` routing: it now
correctly targets IntIQ via `_cap_cluster_id` and the dispatch-loss
safety net prevents silent drops. The remaining spec violation: FUPool
spec says IQ should detect `No_OpClass` and skip FU allocation, but
current code routes NoOp through Int IQ (works, but not spec-compliant).
FENCE has `IsNonSpeculative=False` (ISA definition missing the flag).
No test failures from this. Fix when spec compliance is needed.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
- Skill: `pyo3-debug` (Traps #13–#16 cover constraint cycles and
  PendingVarCheckPass workflow).
- Runner: `src/cpu/pyo3/run_pending_var_check.py` — constructs the O3
  model and runs the PendingVarCheckPass with debug logging.
