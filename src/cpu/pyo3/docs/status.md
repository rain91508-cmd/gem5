# PyO3 CL Model - Project Status

> **History moved to [session_log.md](session_log.md).** This file is a live
> status board: Current Focus + Test Status + Open Issues + active
> Diverge-from-Spec entries only.

---

Last updated: 2026-08-20 (session: **check1-analyze — the rv64*-p-* regression cluster analyzed to a CONFIRMED class root cause: `csrwi mnstatus`'s illegal-CSR trap is computed (FUPool `_ok=False`→ft=2) + carried on the bundle + fired via `s.wb_fault`, but LOST in Commit's non-spec-head handling (never released as executed → trap branch commit_cl.py:1265 unreached → commits benign → diverge #38 in rv64mi-p-illegal/csr/breakpoint/ma_fetch). ADR 0016 refuted as the single common cause; several earlier findings retracted this session. Fix NOT landed; both `sa-*` copies canonical-clean. Full trace: Current Focus + 2026-08-20 plan-set.** Prior (check1 validation: repo made runnable via `__init__.py` path + ADR 0016 SMT `bc_commit_end_of_bb` resize) (2026-08-14 review-validation): `review_2026-08-14_last_3days_commits.md` (17 commits 08-11→08-14) validated by 4 parallel read-only sub-agents; response in `docs/reviews/response_2026-08-14_last_3days_commits.md`.** 28 numbered findings: 22 CONFIRMED, 3 CONFIRMED-with-nuance, 3 REFUTED (F2.2/F-S2.2 — transitive U<U chain exists at sq_store_cl.py:2276-2277, stale block name; F-T1.3 — `if req.squashed: return` at fu_pool_cl.py:718 precedes the trigger match, guard would be dead code; F-B6.1 — constraints already added by F1 at lq_core_cl.py:2596-2599). **HF2 (latent constraint non-determinism) is a false positive in both instances — §6 top-priority #2 dropped.** Closure table 12/12 verified (10 RESOLVED closed, F5.3 + BGE_DEBUG genuinely OPEN). HF1 amendment debt (5 instances) stands as the substantive follow-up. All 17 commit verdicts hold. Prior session: **interrupt delivery MERGED — the
`rv64mi-p-illegal` SSIP/interrupt TIMEOUT is fixed.** Plan-set
`2026-08-14-plan-set-ssip-interrupt-delivery.md` (grilled D1-D4: TB
interrupt controller, take at ROB head, bit-63 sentinel, exact mepc).
Merged + verified: interrupt taken after the MIE-enabling `csrsi`, mepc
0x800001f8, mcause `0x8000000000000001`, vectored target 0x80000404 —
matches the Spike gold trace; rv64mi 16/16 + rv64si 7/7 + rv64ui-p-add +
Commit 65/65 + CSRFile 29/29 + Testbench 52/52+48/48 green. `illegal` now
completes ~1718cy but FAILs exit=5 at `bad6` — next blocker is the
**mstatus.TVM/TSR privilege checks** (commented out in pyisa
`standard.isa:504`), a separate plan-set. Prior: system-level/extensions
arc COMPLETE — zicbo + Sv39 VM + hypervisor all PASS, committed.**
5 commits: `c3acdbf405`
zicbo CBO interface, `9610128bb0` Sv39 core↔MMU + TB walker, `c5b6d01801` SQ
squash-walk fix (icache-alias), `dc816456cf` hypervisor two-stage + H CSRs,
`2e89f6fd70` runner adds. **Full sweep ALL GREEN:** 9 arc passes
(napot/zicbo/hypervisor 5/dirty/icache-alias) + all prior rv64si 7/7 +
rv64mi 16/17 (illegal TIMEOUT = known SSIP gap) + user spot-checks PASS;
block tests only 2 pre-existing failures (FUPool fadds, IEW misa). MMU +
cache both OUTSIDE the core — TB emulates, core is interface-only
(grill DECISION 1+2). Interfaces documented: ADR 0039 (MMU) + ADR 0018
(CBO), `e9f0715456`. Prior arcs: rv64mi/rv64si `8ce8f595ad`.)
2026-08-11 (session: **ALL 45 BLOCK-TEST FAILURES + ma_data
FIXED — block tests 100% green; rv64ui 51/51.**) Commit `658e19ed4d`
(cpu: fix block-test failures + ma_data). 27 stale-test fixes (P1 D4 3-tuple,
P2 IEW NaN-box/PRV, P3+P4 LSQParent dispatch-tick + D4 asserts + SC-fail,
P5 BAC/Fetch/SQStore + spec-doc updates) + 2 model fixes (P6 sq_store forward
byte-select; P7 lq_core cancel-at-stall for the ma_data load-to-use race).
**Full regression green (2026-08-11, det=1 seed=0):** block tests 0 failures
across 29 dirs; rv64ui 51/51 (incl. ma_data); um/uc 14/14; ua 19/19 (incl.
lrsc @53825); uf/ud 23/23 FP PASS. **Random-schedule sweep (2026-08-11):**
all 110 rv64 tests × `PYMTL3_SCHED_PERM_SEED` 0-9 = 1100 runs — 1090 PASS +
10 lrsc cap-only TIMEOUTs (PASSes at 60K cap), i.e. effectively 1100/1100
across every random schedule. Prior arc: FP Round 2 (23/23, commits
`9debb2ddf9`→`6ad1a39e75`). Remaining known: rv64mi-p-csr, Zfa
fminm/fmaxm/fcvtmod (untested follow-ups), dynamic frm rounding mode
(rtz-only).
2026-08-09 dispatch never ran — all 5 `sa-fp-*-pymtl3/` copies were
byte-identical to canonical, no plan-set doc exists. Re-dispatched 5
analyzers (fp-ifc, fp-div, fp-fcmp, fp-ldst, fp-move) on the SAME shared
copies. **fp-div returned**: crash is raw `fs1/fs2` Python float division
in generated `Fdiv_s.compute()` — but the zero divisor is SPURIOUS
(`flw` base `a0=0` because `mret`/`auipc a0`/`addi a0` never issue —
`DSP_IQ_FULL cluster=2` upstream operand-delivery stall, shared by
fcmp/ldst). Proposed: wire `f32_div`/`f64_div` IEEE-754 helpers into
`decoder.isa`/`isa_header.py`. Flags: spec silent on fflags accumulation;
task's "fdiv has div-by-zero case" assumption FALSE. Waiting on fp-ifc,
fp-fcmp, fp-ldst, fp-move.)**)

## Current Focus

**P3 (rv64mi-p-illegal) RESOLVED + COMMITTED `d4da141e78` (2026-08-22) — BPU
checkpoint leak + CSR SFU trap path (ADR 0040).**

The P3 BPU StorageManager checkpoint leak is FIXED (user-grilled O(1)
per-predictor squash_to + record-all-idxs; `_bulk_squash_to` truncates each
checkpoint list from the anchor's recorded idxs; INVALID → whole-SM clear).
**rv64mi-p-illegal now PASSES (exit=1, 2706cy)** — was ERROR-deadlock
(gshare_chkpt full after ~4 traps), then exit=5 (SRET/SPP bug).

The second defect (exit=5 at bad5) was root-caused to the TB `_cpu_trap_handler`
restoring privilege from MPP instead of SPP for SRET (RISC-V priv §3.1.6.4).
Per the user-grilled architecture, a **dedicated CSR SFU** (ADR 0040,
`docs/superpowers/o3_execute/adr/0040-csr-sfu-architecture.md`) now owns the
trap/return ISA-state updates in the core: SYSTEM_PRIV/CSR_*/fence.i route to
the Branch cluster's CsrSFU (SRET/MRET re-routed from IntALU); CSRFileCL gains
a per-CSR `trap_write` port (atomic multi-CSR commit); the FUPool computes
per-CSR dicts carried bundle→WB→ROB and applied at the ROB head only
(Mechanism 1 — SFU commit update with SPP/MPP; Mechanism 2 — fault-taken
update via a shared oldest-non-squashed per-thread fault slot). The TB is
reduced to external effects only.

**Verified on canonical:** rv64mi-p-illegal PASS (2706cy); rv64ui-p-auipc/
rv64uc-p-rvc/rv64ui-p-jal/rv64ui-p-add/rv64mi-p-csr PASS; rv64si-p-icache-alias
PASS (1854cy); BPredUnit/CSRFile/Commit/ReadOperand/ROB/Dispatch/IQ/WriteBack
block tests PASS (FUPool fadds + IEW misa failures pre-existing; IEW
dedicated-fus test updated for NumFUs_Branch 2→3).

**Known residuals (documented, separate tasks):**
- **rv64si-p-dirty exit=9** (test-4): store-page-fault-retry store-forward
  race (sfence.vma/PTE-visibility class) — exposed by the trap-timing change;
  a memory-subsystem issue, NOT the CSR SFU. Needs a dedicated session.
- **rv64mi-p-ma_fetch TIMEOUT** (pre-existing P3b).
- Pending grills: fence_i ADR-0016 hist leak (2-A); si-p-dirty/icache-alias
  wrong-value (2-D) — partially superseded by the above.

**PENDING grill (separate):** fence_i ADR-0016 hist leak (2-A, per-row free
redesign) + si-p-dirty/icache-alias wrong-value (2-D).

**rv64*-p-* regression cluster — analyzed to a CONFIRMED class root cause; the
surgical fix is NOT yet landed. Both working copies are canonical-clean
(2026-08-20).**

The regression sweep at HEAD `315855be9e` surfaced broad failures (rv64ui
48/51 auipc+fence_i+ld_st, rv64ua 6/19 AMO TIMEOUTs, rv64uc rvc FAIL, rv64mi
illegal/ma_fetch TIMEOUT + breakpoint FAIL, rv64si dirty+icache-alias FAIL).
Phase-1 analyzers ran; ADR 0016 was REFUTED as the single common cause; the
cluster splits into distinct causes.

**P1 (rv64mi-p-illegal) — class root cause FULLY traced (verified on a clean
canonical copy; all env-gated probes restored):**
- All four `rv64mi-p-*` (illegal, csr, breakpoint, ma_fetch) diverge from Spike
  at instruction #38: `csrwi mnstatus,8` (0x800000e4). Spike raises
  `trap_illegal_instruction epc=0x800000e4`; pyisa correctly rejects it
  (`validate_csr_access_for_prv(0x744)`→`ok=False, 'CSR 0x744 not implemented'`).
- The illegal fault IS computed and propagated through the CL fully: FUPool
  `_ok=False`→`fault_detect=True` (ft=2) → bundle `fd=True ft=2 cat=CSR` → main
  WriteBack loop (dc=0) → **`s.wb_fault(...)` fires** (verified via `[WB_FIRE]`).
- The loss is in **Commit handling of the fault for a NON-SPEC (not-executed,
  `can_commit=False`) head**: seq=236/e4 is never released as executed, so
  Commit's trap branch (`elif head.robhi_fault.fault_valid`, commit_cl.py:1265)
  is never reached for it → the `wb_fault` never becomes a trap → the mnstatus
  commits benign (not a trap) → diverge #38.
- Earlier findings RETRACTED this session: the "exit=5 was a pass" framing
  (exit==1 is the ONLY riscv-tests pass) and the "stuck `iew_has_stores`" theory
  (that was a probe artifact of the incidental interrupt hoist, since reverted).

**Fix point (narrowed, NOT implemented):** Commit must recognize the illegal
fault on a non-spec head and trap it (route the non-spec release AND the pending
fault together), instead of waiting for the CSR to execute. This requires a
dedicated implementer pass with regression safety. Both `sa-*` copies are
source-identical to canonical (0 model diffs); `status.md` + the plan-set doc
record the full trace.

**P2 broad-cluster (unstarted):** ADR 0016 hist over-hold leak (grill pending),
auipc wedge, ld_st/AMO sched nondet, si-p-dirty/icache-alias wrong-value.

## Previous Focus (prior era)

**rv64vv arc (173 `rv64*-v-*` Sv39 VM variants) — R1-R5 COMMITTED `66762e6ef5`; not-taken BTB + placeholder-both scheme (3 fixes) implemented cleanly on fresh master copy (217 block tests, si-p-dirty PASS, no regressions); fadd/rvc 0x41 root-caused as OoO rename-map squash-restore register loss (x11/a1 in the memcmp loop) — analyzer pinning the RenameCL squash-restore fix (2026-08-18).**
**MERGED (21 files, copy → canonical, byte-identical, verified on canonical):** the full R1-R5
fix set is in canonical. **Canonical verification:** rv64ui-v-add PASS @35316 (was TIMEOUT),
rv64ui-p-add PASS @2221, si-dirty @1851, si-icache-alias @2072, ssvnapot @1291 — all PASS;
block tests all green (Dispatch 47, ReadOperand 48, WriteBack 89, ROB 59, Fetch 186, BPredUnit
93, BAC 96, Decode 105, Rename 84, Commit 65, FTQ 130, StorageManager 28, FrontEnd 72, IEW
111/1 pre-existing). **Fix set (R1-R5):** R1 P3a-yields (per_thread_fetch), R2 dispatch fault
stamp, R3a ReadOperand PC-as-fault-addr, R3b per-cluster direct_complete wiring, R4 allocated-
page fetch policy (TB), R5 3-part bpred (bpu_squash_resp→ROB writeback + cfg_update_btb_at_
squash + gshare-counter-at-squash). **R3b constraint note:** the M<M edges (dc_<c> < bq_<c>) were
the cycle — the five bypass_query_<c> ports SHARE one `_bypass_query_method`, so an M<M edge fans
out to ALL clusters (SCC → UpblkCyclicError). Resolved with U-only edges (M<U(up_process)).
**DECISION (user): commit correctness + raise the -v- cap; defer mid-block bpred as a TODO.**
`run_all_rv64vv.sh` added (VV_CYCLES=60000 cap, lrsc precedent — the evict/memcmp loop runs
~35K cyc due to the mid-block-branch bpred gap). **Full 173-test `-v-` sweep (2026-08-16):**
**partial result — the integer/Sv39 subset PASSES (ui-v-add @35316, ui-v-simple, um-v-mul
all PASS) but the FP (`rv64uf-v-*` 11, `rv64ud-v-*` 12), AMO (`rv64ua-v-*` 19), and
`rv64uc-v-rvc` `-v-` variants FAIL/TIMEOUT/ERROR with the SAME 0x41 assert
(72339069014638657 = "Assertion failed:") or TIMEOUT at 60K.** **Confirmed PRE-EXISTING**:
the pristine baseline `sa-pristine-baseline-pymtl3` also fails rv64uf-v-fadd (TIMEOUT) — NOT
a regression from R1-R5. The R1-R5 merge enabled ~130+ of the 173 (ui 54 + um 13 + uz 63 +
si/svnapot) but the FP/AMO/rvc `-v-` demand-paging path is a SEPARATE pre-existing issue
(the 0x41 handle_fault assert in their evict/copy code). **Second arc needed for full 173.**
Mid-block-branch bpred (0x8000205c bgeu ×149, 0x80002964 jal ra ×69, 0x80002078 jal x0
×66) = **DEFERRED TODO** (user: "normally there should not be a
mid-block branch — fetch/decode should insert a placeholder; need further investigation").
Plan-set `2026-08-14-plan-set-rv64vv-suite.md`.
**Prior focus:** rv64si-p-dirty FIXED `43c05331c1` → session_log.md.
**Phase 1 + grill:** root cause = fetch-FSM livelock (`delayed_commit` stuck True; P3a
fires on stale committed `TrapPending` same-cycle so P6 never clears dc). P3a-yields
implemented. **Round-1 gap:** fetch-fault NOP (`machInst=0`) re-decoded as C_addi4spn,
executes, fc=2 overwrites ROB fc=12 → terminate(841); dispatch never stamps inst.fault.
Re-grill: stamp-ri_inst_fault + PC-as-fault-addr. **Round-2 gap:** `ReadOperandIntCL.
direct_complete` unwired; natural wire hits UpblkCyclicError (WB single shared callee,
M<M constraints). Re-grill round-3: wire ro_int.direct_complete + per-cluster
direct_complete callee ports. **Round-3 result: wiring works** (crash gone, block tests
green, demand-paging happens) **but two NEW mechanisms needed. Round-4 analyzer pinned
BOTH to ONE root cause:** the TB icache responder's `_is_addr_loaded` heuristic
misfaults pages allocated in `s.pages` but outside `loaded_ranges`. (1) v-add's
demand-paged page 0x80060a00 → forced fault=12 → handle_fault assert → exit 0x41;
(2) p-add's end-of-text page 0x800006c0 (past text end, page allocated) → genuine
ri_inst_fault=12 → dispatch stamp short-circuits → livelock. Fence-drain NOT needed
(fence already waits for store→TB visibility by construction); fd vs ri fault values are
IDENTICAL (12). **RE-GRILL approved Option 1 (allocated-page policy) + confirmed fence
handshake redundant.** **ROUND-4 IMPLEMENTER: SUCCESS.** `rv64ui-v-add` PASS @36669 (was
FAIL 0x41/TIMEOUT), `rv64ui-p-add` PASS @2224, all regressions + 100 block tests green.
**RESIDUAL throughput gap: bpred/BTB analyzer (2026-08-15) found the sign-extension is a
RED HERRING — the BTB is NEVER trained for any address/mode.** The `bb_idx`
(basic-block-history anchor) plumbing is dead end-to-end: `build_inst` never sets
`fd_inst_bb_idx`, FTQ never propagates bb_idx to non-branch entries, Decode sends
`dec_bpu_bb_idx=0`, the placeholder squash is dropped, Commit never sends
`bc_commit_bb_idx`. Evidence: a full v-add run has **0 BTB_UPDATE, 0 BTB_COMMIT, 0 BTB
hits in 177K accesses**; both the S-mode loop AND the M-mode `memset` loop mispredict
every iteration. **Why it never broke correctness:** a BTB miss → predict not-taken →
mispredict-squash on the taken branch → same architectural result, just ~40-60 cyc/taken
branch. `-p-` tests pass (one-time branches); `-v-` is the first tight back-edge loop.
**RE-GRILL approved restoring the bb_idx flow (perf fix, benefits all loop-heavy
S-mode/hypervisor code):** FTQ propagates bb_idx to non-branch entries; `build_inst`
sets `fd_inst_bb_idx` from `pt_ftq_bb_idx`; Decode→BAC carries a valid anchor (placeholder
squash inserts a hist_buf entry); ROB stores bb_idx + Commit emits `bc_commit_bb_idx`
(update walk targets a real bb_idx); `_do_update_step`→`btb_update_req` trains the BTB.
Implementer in flight on `sa-rv64vv-bootstrap-pymtl3`. Plan-set
`2026-08-14-plan-set-rv64vv-suite.md`. Prior focus (rv64si-p-dirty
FIXED `43c05331c1`) resolved → session_log.md.
(physical 0x80002a00 + 0x80000000). The STALL_TRACE fetch PC shows 0x80002a00
(physical) — a high-bit-drop redirect suspicion. No Spike gold trace for `-v-`
(this Spike build traps on `csrwi mnstatus,8`/H absent). Two parallel analyzers
dispatched on `sa-rv64vv-bootstrap-pymtl3`: (A) bootstrap redirect/sret→S-mode
sepc value; (B) Sv39 S-mode fetch-translation path (superpage walk, spurious
icache_resp_fault). **Next: grill gate on the merged mechanism, then Phase 2.**
Prior focus (rv64si-p-dirty FIXED `43c05331c1`) resolved → full record in
session_log.md.

**rv64mi 16/17 + rv64si 5/7 PASS — privileged arc COMPLETE + committed
`8ce8f595ad` (2026-08-13).** Two-phase arc (plan-set
`docs/superpowers/plans/2026-08-13-plan-set-rv64mi-si-trap-privilege.md`) for
the rv64mi/rv64si trap/privilege failures: 6 analyzers + MRET double-squash
analyzer, 3 grill decisions (full MCONTROL, defer Sv39 VM, fetch-misalign
trap) + MRET trap-only. **Verified 67 PASS / 2 expected-FAIL (dirty/
icache-alias, Sv39 VM deferred) / 1 expected-TIMEOUT (illegal SSIP interrupt
gap) / 0 ERROR on canonical.** Fixes: MCONTROL breakpoints, misa.C WARL +
fetch-misalign trap, IllegalInstFault fault-flags + dispatch re-decode guard +
MRET trap-only (double-squash double-free), sstatus↔mstatus alias, sepc
0x141 + medeleg + WFI no-op, sfence_vma no-op. Remaining known gaps:
`rv64mi-p-illegal` needs SSIP interrupt delivery (vectored-interrupts test);
`rv64si-p-dirty`/`-icache-alias` need Sv39 VM. Prior: rv64uz `9b9ca838c3`.

**rv64uz suite 62/63 PASS — arc COMPLETE + committed `9b9ca838c3` (2026-08-13).**
Two-phase analyze→grill→implement for the 27 remaining rv64u*-p-* failures +
1 TIMEOUT. Root causes were ALL pyisa (not OoO) + one architectural gap:
(1) `.isa` bodies ported from gem5 C++ with translation errors; (2) generator
dropped unsigned-operand width truncation; (3) f16 converter truncated mantissa
instead of RNE; (4) no store-to-fetch SMC coherence. 3 implementers, 2 plan-gap
revisions (ud-mask exclusion for div/rem/fcvt; maxu/minu template masks).
**Verified 47/47 on canonical; committed `9b9ca838c3`.** The only non-privileged
rv64u* tests now un-passed are none — all rv64uz* physical suites green. Next:
privileged rv64mi/rv64si/system suites + remaining -v- variants. Plan-set:
`docs/superpowers/plans/2026-08-13-plan-set-rv64uz-suite-failures.md`; ADR 0011
(store-to-fetch coherence). Prior: rv64mi-p-csr PASS `16a4d2ec8a`.

**rv64mi-p-csr PASS — 7-fix cascade COMPLETE + committed `16a4d2ec8a` (2026-08-13).**
The last known riscv-test failure (exit=37 = TESTNUM 18) is FIXED. Fixing it
exposed a layered cascade of pre-existing CSR/trap-path bugs; all 7 fixes
grilled + implemented via the two-phase flow on `sa-csr-mi-pymtl3`, merged to
canonical, verified, and committed:
1. mstatus UXL/SXL WARL write-side masking (test 18) — csr_file_cl.py.
2. FP FS=off illegal-instruction trap (test 13) — FUPool mstatus_fs check.
3. CSR serialize-after (test 12) — decode_cl fd_inst_serialize_after.
4. Store-fault routing to WB (test 13) — faulted STA bundles → fu_complete.
5. MRET true-NOP exclusion (test 13 trap return) — decode_cl fd_inst_is_return.
6. CSR read-only write trap (test 14) — is_write from csr_write_valid +
   _CSR_INFO read_only fixes (counters, misa WARL).
7. tb priv key (test 15) — prv_key = MISCREG_PRV_KEY (0x80000001).
**Verified on canonical:** rv64mi-p-csr exit=1 PASS; rv64mi siblings 6/6
(mcsr/ma_addr/scall/sbreak/ld-misaligned/zicntr); FP 23/23; rv64ui 47/47;
CSRFile 14 / LQCore 118 / LSQParent 265 / Testbench 52. Plan-set:
`docs/superpowers/plans/2026-08-12-plan-set-rv64mi-p-csr-uxl.md`. Prior arc
committed: FP-ISA review follow-ups (`e57d28ef38`, `7e013385ab`).
Plan-set: `docs/superpowers/plans/2026-08-12-plan-set-fp-review-followups.md`.

**✅ RESOLVED — rv64ui ISA Testbench integration TIMEOUT — FIXED + VERIFIED (2026-08-11).**
Root cause (bisected, `iq_cl.py` alone): P2 `_dispatch_method` dropped the
`-1 → Int` cluster normalization — NoOp/No_OpClass gets `cluster_id=-1`,
`iq_dispatch_fanout[-1]` aliases the MEM IQ → mem-IQ entry leaks → deadlock.
Fix (grill G1/G2/G3, committed): **Part A** NoOp/No_OpClass → Cluster_Int in
`_dispatch_method`; **Part B** unsupported-op sentinel → illegal-instruction
fault at FUPool (disambiguating legal fences from illegal encodings sharing
No_OpClass); **Part C** true-NOP elimination at decode (no rename/ROB/IQ,
user-directed Option B). Verified on canonical: `rv64ui-p-add` **PASS@1857**
(was TIMEOUT@20000), all 5 neighbors PASS, rv64ui-p-* suite 47/48 (one
pre-existing auipc failure below), block tests for changed files all PASS
(IQ 132 / Decode 105 / Rename 84 / FUPool 51 / Dispatch 47 / WriteBack 89 /
ROB 59 / Commit 65), broad regression LQCore 116 / LSQParent 265 / SQStore 117
/ BPredUnit 93 PASS. Plan:
`docs/superpowers/plans/2026-08-11-plan-set-iq-stall-regression.md`.

**✅ RESOLVED — rv64ui-p-auipc tohost=3 — FIXED + VERIFIED (2026-08-12, commit
`ec99747948`).** Pre-existing bug surfaced by the iq-stall fix (which
un-deadlocked the auipc ELF's fence/nop). Schedule-manifested but
logic-rooted (intra-`@update_ff` race): commit Step 6 "silently retire
squashed heads" sent `rob_retire_count=8`; the ROB retire loop popped ALL
contiguous `can_commit` entries incl. non-squashed (redirected fence + `li
gp,1`) that became `can_commit` same-cycle via WB — discarded with no commit
accounting, so the later ecall trap's register restore copied stale `x3=3` and
the tohost store read gp=3. Fix (grill Option B `squashed_only`): the
squashed-head drain is qualified `squashed_only`; ROB retire loops `break` at
the first non-`is_squashed` entry. Non-squashed entries retire only via
commit's per-instruction path (count=1) with full accounting. Verified:
auipc PASS under pytest-default + det=1 + PERM_SEED 0-9; 8 neighbors PASS;
Commit 65 / ROB 59 / IEW 111+1 (the 1 = known pre-existing fence test);
broad regression green. Plan:
`docs/superpowers/plans/2026-08-12-plan-set-auipc-squashed-retire.md`.

**✅ RESOLVED — rv64ui-p-ma_data exit=245 — FIXED + VERIFIED (2026-08-12, commit
`975bf0dd03`).** Surfaced by the full rv64 sweep (FAIL under every schedule,
tohost=245 = case #122 of ma_data.S). Bisection exonerated the iq-stall Part C
(true-NOP elimination — reverting it alone doesn't fix ma_data); the regression
is a latent load-to-use race exposed when `a7706c1d1c` (Part A) un-deadlocked
the P2 rewrite. Root cause: the P1 "+1 cycle" change moved `push_l2_spec` into
a pending buffer applied by `@update_ff`; when a load stalls on a store dep in
the SAME cycle its push is buffered, the P7 cancel-at-stall scans only the
committed shift-register and misses the pending push → entry pops later →
stale `fu_early_complete` wakes a dependent bne to stale data (t3=0x48 vs
0x4b). Fix (grill G1): `_cancel_shift_speculation` now also invalidates a
matching `pending_push_l1/l2_spec` (idempotent across committed + pending), +
`M(push_l1/l2_spec) < U(up_once_load_translated)`. Verified: ma_data PASS@8203
(was FAIL@7309) det=1 seeds 0/3/7/9/42 + PERM_SEED; 10 neighbors PASS; LQCore
116 / LSQParent 265 / SQStore 117 / Decode 105 / IQ 132; cl_check clean; full
rv64ui 54/54. Part C kept (orthogonal). **Full re-sweep (1100 runs, 110 ×
PERM_SEED 0-9): 1100 PASS with ONLY the lrsc 20K-cap TIMEOUT (genuine
throughput, PASSes at 60K; rvc deadlock FIXED 2026-08-12 commit `a4300c1878`)
— **ma_data 10/10 + rvc 10/10 PASS, 0 FAIL/ERROR.** Plan:
`docs/superpowers/plans/2026-08-12-plan-set-ma-data-l2-spec-race.md`.

**✅ RESOLVED — rv64uc-p-rvc deadlock — FIXED + VERIFIED (2026-08-12, commit
`a4300c1878`).** Timeout characterization (plan
`docs/superpowers/plans/2026-08-12-plan-set-timeout-characterization.md`):
rvc was a genuine FREEZE (TIMEOUT at 20K AND 100K; a ~1600-cycle test), a
latent bug exposed by the iq-stall Part C. LSQParentCL `insert_load` applied a
same-cycle-store `sq_head += 1` without checking store age; Part C aligned
dispatch so a load and a YOUNGER store dispatch same-cycle → the load's forward
scan included the younger store → stalled on it → ld→addi→sd→ld circular →
full-ROB deadlock. Fix: `sq_head += 1` only when
`pending_insert_store_seqnum < pending_insert_load_seqnum` (store OLDER than
load). Verified: rvc PASS@877 (was TIMEOUT) det=0 + 10/10 PERM_SEED; 11 rv64ui
neighbors; LSQParent 265 / LQCore 116 / SQStore 117; cl_check clean. **lrsc
confirmed genuine throughput** (PASS@~53.8K at 60K cap; no fix — runner's
`LRSC_CYCLES=60000` already handles it).
/ BPredUnit 93 PASS. Plan:
`docs/superpowers/plans/2026-08-11-plan-set-iq-stall-regression.md`.
**Two PRE-EXISTING failures surfaced (verified identical without the fix,
separate issues):** `rv64ui-p-auipc` (tohost=3 under pytest default schedule;
passes det=1; pre-fix it HUNG) and IEW
`test_fence_complete_clears_lq_sq_fence_entries`. Pre-commit style-checker
auto-fixes still unstaged (formatting-only) + stray `IEW/test_probe.py`.

## Test Status

Run tests in SEPARATE Python processes (or `reset_pymtl3_test_state`
fixture) — one shared process leaks state. Block tests need
`PYTHONPATH="src/cpu/pyo3/pymtl3:src/cpu/pyo3/pymtl3/pyisa/out"`.

Scheduling: `det=1` (`PYMTL3_DETERMINISTIC_SCHED=1`) is the deterministic
repro standard; `det=0` (default) is `id()`-based/path-dependent (Trap #19).
Both are clean for the suites below.

| Suite | Status | Notes |
|-------|--------|-------|
| rv64ui-p-* (51) | **48/51 REGRESSED (2026-08-20)** | Auipc + fence_i FAIL (200K cycle-stall, `did not halt` — reproduce in BOTH standalone runner and Testbench block harness), ld_st TIMEOUT; the other 48 PASS. Was 51/51 at `658e19ed4d` (2026-08-11). **auipc + fence_i are genuine regressions, not caps** (stall at 200K). |
| rv64um-p-* (13) | 13/13 PASS | Problem 8 (M-extension). PASS det=1 + all PERM_SEED 0-9. |
| **ALL rv64 (110 tests) × PERM_SEED 0-9** | **1100/1100 PASS** | **Random-schedule sweep (2026-08-11).** Every `rv64*-p-*` ELF (50 ui + 4 extras incl. ma_data + 13 um + 1 uc + 19 ua + 11 uf + 12 ud = 110) × `PYMTL3_SCHED_PERM_SEED` 0-9 = 1100 runs, process-isolated. **1090 PASS + 10 TIMEOUT — all 10 TIMEOUTs are `rv64ua-p-lrsc` at the 20K sweep cap only** (genuinely needs ~53.8K cyc; PASSes under random seeds at the 60K cap). So effectively **all 110 tests pass under every random schedule**. Tool: `tools/sched_bisect/sweep_all_rv64.sh`, log `/tmp/rv64_sweep.out`. |
| rv64um-p-* (13) | 13/13 PASS | Problem 8 (M-extension). PASS det=1 + all PERM_SEED 0-9. |
| rv64uc-p-* (1) | **0/1 REGRESSED (2026-08-20)** | rvc FAIL exit=71 (was PASS@877/870). 2026-08-08 regression + 2026-08-12 deadlock had both been fixed; now failing again at this HEAD. Root causes: (1) 2026-08-08 — A-extension dispatch OR'd pyisa `IsLoad`/`IsStore` class attrs into memory classification (each C-store allocated a bogus LQ entry, drained the 32-entry LQ, deadlocked); (2) 2026-08-12 — same-cycle-store `sq_head += 1` applied without store age (younger store in the forward scan → ld→addi→sd→ld circular → full-ROB deadlock), exposed by iq-stall Part C. Fixes: dispatch classifies from rename-carried flags; `sq_head += 1` only for an older store. See `docs/superpowers/plans/2026-08-08-plan-set-rvc-regression-fix.md` + `2026-08-12-plan-set-timeout-characterization.md`. |
| rv64ua-p-* (19) | **19/19 PASS @60K (re-verified 2026-08-21)** | The prior "13 AMO TIMEOUT @20K" does NOT reproduce at HEAD (all AMOs PASS ~830-895cy, exit=1; 130/130 sweep + PERM_SEED 0-9 all PASS). Resolved-by-re-verification. `lrsc` is the sole 20K-cap known-slow (needs ~53.8K, PASSes @60K). |
| rv64uf-p-* (11) | 11/11 PASS | **FP feature COMPLETE (2026-08-10).** Re-verified det=1 seed=0: all 11 PASS (fadd 616cy, fclass 549, fcmp 691, fcvt 587, fcvt_w 1075, fdiv 582, fmadd 683, fmin 757, ldst 447, move 785, recoding 501). Baseline 2026-08-09 was 0/11 (TypeError/FAIL/ERROR). D4 implementation (`c7b5e8759f`) user-approved 2026-08-12 (F3.2 record). |
| rv64ud-p-* (12) | 12/12 PASS | **FP feature COMPLETE (2026-08-10).** Re-verified det=1 seed=0: all 12 PASS (fadd 616, fclass 521, fcmp 691, fcvt 686, fcvt_w 1198, fdiv 559, fmadd 683, fmin 757, ldst 512, move 1972, recoding 519, structural 1021). Baseline 2026-08-09 was 0/12. |
| rv64uz-p-* (62) | 62/62 PASS | **Z-suite COMPLETE (2026-08-13, commit `9b9ca838c3`).** All rv64uz* physical suites green (zba 8, zbb 24, zbc 3, zbkb 4, zbkx 2, zbs 8, zfh 11, zicond 2) + ziccid. Baseline 2026-08-13 was 36/63. Root causes all pyisa (gen/body fixes, f16 RNE) + SMC coherence. Excluded: ziccid -v- variant. |
| rv64mi-p-* (17) | **16/17 (2026-08-22)** | **illegal PASS (2706cy)** — BPU checkpoint leak + CSR SFU trap path fixed (`d4da141e78`); ma_fetch TIMEOUT (pre-existing P3b); breakpoint was FAIL exit=1341 at the 2026-08-20 baseline (re-check). |
| rv64si-p-* (7) | **6/7 (2026-08-22)** | **icache-alias PASS (1854cy)** (mstatus enter-M RMW fix); **dirty FAIL exit=9** (store-page-fault-retry store-forward race — documented, separate task); csr/sbreak/scall/wfi/ma_fetch PASS. |
| rv64ssvnapot-p-* (1) | **1/1 PASS** | **COMPLETE (2026-08-14, commit `9610128bb0`).** Sv39 core↔MMU interface + TB walker (NAPOT-as-reserved, MPRV/MPP/S SUM). MMU outside core, TB emulates. |
| rv64mzicbo-p-* (1) | **1/1 PASS** | **COMPLETE (2026-08-14, commit `c3acdbf405`).** All 4 CBO ops (inval/clean/flush/zero) via core→cache interface + TB emulation (ZERO zeros 64B). ADR 0018 renumbered. |
| hypervisor-p-* + hypervisor-svadu (5) | **5/5 PASS** | **COMPLETE (2026-08-14, commit `dc816456cf`).** Two-stage MMU (VS via vsatp → G via hgatp) + H CSRs + guest-page-fault encoding (mtval2/mtinst) + Svadu HADE A/D + medeleg. |

### Block-level unit tests (canonical, PYMTL3_SEED=0)

**Total: ALL PASS — 0 failures across 29 dirs** (per-block, run
directory-by-directory because cross-dir conftest collisions break
whole-tree collection). Re-verified 2026-08-11 det=1 seed=0 after the
`658e19ed4d` fix set. The prior 45 failures (re-audited 2026-08-10) were:
27 stale-test expectations (D4 `fu_early_complete` 3-tuple ×5, IEW
NaN-box/PRV-key ×4, LSQParent dispatch-tick stimulus + D4 asserts + SC-fail
×32, BAC/Fetch/SQStore ×4) and 2 model fixes (P6 sq_store forward
byte-select; P7 lq_core cancel-at-stall). Constraint checker
(PendingVarCheckPass, R14b, R17): 0 violations. Separate Testbench dir:
**98/100 PASS (2026-08-20)** — fails = rv64ui-p-auipc + rv64ui-p-fence_i
(200K cycle-stall; matched by the standalone ui suite — genuine regressions).

| Block | Pass/Total | Notes |
|-------|------------|-------|
| BAC | 96/96 | buffered-resteer behavior (a66287a5) |
| BPredUnit | 93/93 | |
| Commit | 65/65 | |
| CSRFile | 11/11 | |
| Decode | 105/105 | |
| Dispatch | 47/47 | backpressure (R24) fixed |
| DTLBProbe | 29/29 | |
| Fetch | 97/97 | TrapPending eligible (10aeb168) |
| FrontEnd | 72/72 | squash-forward fixed |
| FTQ | 130/130 | |
| FUPool | 51/51 | D4 3-tuple asserts updated |
| ICache | 53/53 | |
| IEW | 112/112 | NaN-box stimulus + MISCREG_PRV_KEY (D8/D9) |
| IQ | 132/132 | incl. ADR0033 + ADR 0034 SRE |
| LQCore | 116/116 | D4 3-tuple asserts; P7 cancel-at-stall |
| LSQParent | 265/265 | dispatch-tick stimulus (D1); D4 asserts; SC-fail; ring-wrap fixed |
| O3Control | 45/45 | |
| PhysRegFile | 27/27 | |
| ReadOperand | 48/48 | |
| ReadOperandInt | 14/14 | |
| ReadOperandMem | 6/6 | |
| Rename | 84/84 | incl. RenameMap |
| ROB | 59/59 | +squash_seq Phase-3 walk fix |
| Scoreboard | 54/54 | |
| SQStore | 117/117 | data_valid SC path (ADR 0027) |
| StorageManager | 28/28 | |
| StoreSet | 19/19 | ADR 0035 LFST redesign |
| TlbiController | 11/11 | |
| WriteBack | 89/89 | +wrong-path prescan fix |
| Testbench | 100/100 | Re-verified 2026-08-10: 100 collected / 100 passed (10 integration + 49 bare-metal tb + 1 smoke + 40 parametrized rv64ui riscv-tests) |

## Planned next tasks — remaining rv64 suites (2026-08-13)

Decoder-support investigation (2026-08-13, against `riscv.decoder` decoding real
words from the riscv-tests `.dump` files) showed the pyisa **decoder** already
handles most of these — the work is verifying OoO **execution** (pipeline +
registers) and fixing whatever falls out, suite by suite, under the
analyze→grill→implement flow. Planned order: user-mode suites first (they
exercise the existing Int/Float clusters), then privileged (rv64mi/rv64si)
which need trap/M-mode validation, then system-level (hypervisor, svnapot).

| Suite | Tests (p/v) | Decoder status (2026-08-13) | Notes |
|-------|-------------|------------------------------|-------|
| rv64uzbb (Zbb) | 24+24 | ✅ **DONE 2026-08-13** (`9b9ca838c3`) | pyisa gen/body fixes |
| rv64uzba (Zba) | 8+8 | ✅ **DONE 2026-08-13** | gen unsigned-width + add_uw |
| rv64uzbs (Zbs) | 8+8 | ✅ **DONE 2026-08-13** | pyisa body fixes |
| rv64uzbkb (Zbkb) | 4+4 | ✅ **DONE 2026-08-13** | pack/bits + gen fix |
| rv64uzbkx (Zbkx) | 2+2 | ✅ **DONE 2026-08-13** | was already PASS |
| rv64uzbc (Zbc) | 3+3 | ✅ **DONE 2026-08-13** | was already PASS |
| rv64uzicond | 2+2 | ✅ **DONE 2026-08-13** | was already PASS |
| rv64uzfh (Zfh) | 11+11 | ✅ **DONE 2026-08-13** (`float16_to_bits` RNE) | `fcvt_h_l`/`fcvt_h_lu` not in suite |
| rv64uziccid | 1+1 | ✅ **DONE 2026-08-13** (ADR 0011 SMC coherence) | was TIMEOUT; not a CSR test — SMC eventuality |
| rv64mi | 17+0 | ✅ **16/17** (illegal = SSIP TIMEOUT) | privileged; `illegal` needs SSIP interrupt delivery |
| rv64mi | 17+0 | ✅ **interrupt MERGED 2026-08-14** | `illegal` no longer TIMEOUTs; **next: TVM/TSR privilege checks in pyisa `standard.isa`** (commented out) |
| rv64si | 7+0 | ✅ **7/7 DONE 2026-08-14** | privileged; Sv39 VM + SQ squash-walk fix |
| rv64ssvnapot | 1+0 | ✅ **DONE 2026-08-14** (`9610128bb0`) | Sv39 MMU interface + TB walker |
| rv64mzicbo | 1+0 | ✅ **DONE 2026-08-14** (`c3acdbf405`) | CBO core→cache interface + TB emulation |
| rv64up | 0 | — | empty dir in this tree |
| hypervisor | 3+0 | ✅ **3/3 DONE 2026-08-14** (`dc816456cf`) | two-stage MMU + H CSRs |
| hypervisor-svadu | 2+0 | ✅ **2/2 DONE 2026-08-14** | Svadu HADE-gated A/D writeback |

Explicitly **excluded**: RVK crypto (Zk\*, `rv64uzbkb`-adjacent AES/SHA) — no
riscv-tests suite exists, out of scope per user. **Vector (OP-V `0x57`) is
structurally unsupported** (decodable, but generated classes carry
`numSrcRegs=0/numDestRegs=0/srcRegSpecs=[]` → OoO rename/scoreboard get no
registers → not executable); no `rv64uv` suites exist in this tree, so it stays
off the board. (Zfa `fminm/fmaxm/fcvtmod` remain under the existing
"remaining known" note — decoder has them, untested.)

## Diverge from Spec

Code changes that DIVERGE from the block specs or ADRs.

### ADR 0033 §1 - IQ slot recycling spec gap (D1)

`producer_mask` (active filter) + `producer_seqnums` (assertion checker) in
`int_iq_cl.py` / `mem_iq_cl.py`. Verified 2026-07-29: disabling the filter
still yields 8/8 PASS + zero SEQNUM_MISMATCH → `consumer_mask` clearing
invariant holds. NOTE: DEFECT A (`paired_idx` STA→STD wakeup) was REFUTED
as the sh deadlock cause by the 2026-08-05 analyzers — the real root cause
was mnstatus (Problem 1) + StoreSet stale-prediction (Problem 2) + LQ ring
mis-management (Problem 3); all three now COMMITTED (session_log.md).

### LSQ spec §3.10 - strictly-ordered load (D2)

`lq_core_cl.py:1599-1611` polls instead of rescheduling. Spec says
clear+reissue. Keeps `eff_addr_valid=True` (visible to CAMs).

### SQStore spec §3.8 - broadcast per-cycle bound (D3)

`sq_store_cl.py:1037-1100` caps broadcasts to `cfg_load_ports` per cycle.
Spec iterates unbounded. Hardware-realistic; semantics unchanged.

### LQCore spec §3.3/§3.4 - violation_check full-range scan (D4, Problem 3 Part B)

`lq_core_cl.py` `up_once_violation_process` scans the FULL per-thread LQ
range with `valid`/`tid` guards instead of the spec's `[head, tail)`
bounded walk (Spec §3.4 Stage C). Defensive hardening (matches the §3.7
snoop pattern): correct regardless of ring head/tail state. Per-entry
overlap/seqnum/TSO logic unchanged; only the iteration schedule changed.
Spec-clarification: the spec is implicitly clear (head = oldest load) but
explicitly silent on `commit_loads` skipping invalid head entries;
recommend adding one sentence to §1.3/§2 stating `commit_loads` skips
invalid (squashed) head entries to hold "head = oldest VALID load."

## Open Issues / TODOs

- **[OPEN][CRITICAL] — REGRESSION CLUSTER at HEAD `315855be9e` (2026-08-20, validation session `check1`):** a full sweep surfaced MANY suite divergences vs the previously-documented green state. NOT root-caused yet; must route through the analyze→grill→implement flow (main goal: scope priority, then one analyzer per problem). Tests affected:
  - rv64ui: **auipc + fence_i** FAIL (200K stall — reproduce in standalone + Testbench block harness), **ld_st** TIMEOUT. (Was 51/51.)
  - rv64ua: **13 AMO ops** TIMEOUT (amoadd_d/w, amomax\*, amomin\*, amoor\*, amoxor_d). (Was 19/19.)
  - rv64uc: **rvc** FAIL exit=71. (Was 1/1.)
  - rv64mi: **illegal TIMEOUT** (see separate CRITICAL entry), **ma_fetch TIMEOUT**, **breakpoint FAIL exit=1341**. (Was 16/17.)
  - rv64si: **dirty** + **icache-alias** FAIL exit=1339. (Was 7/7.)
  All suspected to cluster after the ADR 0016 `end_of_bb` merge (top commit), but unconfirmed. The two working-tree fixes (path + o3_control) are behavior-neutral for single-thread suites and do NOT explain these.
- **[OPEN] — Mid-block-branch bpred gap (2026-08-16):** the round-5 bpred mechanism
  (bpu_squash_resp→ROB writeback + cfg_update_btb_at_squash + gshare-counter-at-squash)
  trains FT-exit branches (BTB_UPDATE 0→170, memcmp loop mispredicts 365→1), but
  mid-block branches that are never FT-exits (0x8000205c bgeu, 0x80002964 jal ra,
  0x80002078 jal x0 in the v-add evict/copy path) get no hist placeholder and stay
  mispredicted → rv64ui-v-add still needs ~38K cyc. **User observation (2026-08-16):
  "normally there should NOT be a mid-block branch — fetch or decode SHOULD insert a
  placeholder for it. Need further investigation."** Investigate whether the FTQ/Fetch
  block-boundary logic is missing these branches' FT-exit (they should be exits) or a
  mid-block-branch placeholder mechanism is genuinely absent. Pure-perf; the -v- suite
  passes at a raised cap meanwhile.
- **RESOLVED — Spec/ADR amendment debt paydown (2026-08-14, commit `1cc6f10cab`):** the `review_2026-08-14` HF1 finding (5 instances, all CONFIRMED at HEAD) paid down in one doc commit: F-S2.1 (SQStore §2/§3.2 + LQCore §3.2 — `fault_info` + `force_virt` fields + extended `set_phys_addr` signature, broadened beyond the review's fault_info-only), F-B1.1 (SQStore §2/§3.10 `is_squashed`), F-B3.1 (ADR 0033 §12 pending-buffer cancel-clear + cancel-at-stall), F-B4.1 (Commit §3.2 `squashed_only` bulk-drain), F-B5.1 (new ADR 0012 true-NOP elimination + Decode §3.2 pointer). Plus docstring fixes: F-T3.1 (`_next_*`/`_pending_*` in `per_thread_fetch_cl.py`, both sites) and F1.1 (`VMContext` bit 60 → 61).
- **[OPEN][CRITICAL] — rv64mi-p-illegal TIMEOUT at HEAD — root-caused as the
  `csrwi mnstatus` illegal-trap class bug (2026-08-20):** WAS mis-framed as an
  interrupt-delivery regression, but direct tracing (gold-trace #38 + env-gated
  probes) shows the true first cause is BEFORE any interrupt: at instruction #38
  the model commits `csrwi mnstatus,8` benign instead of trapping it (Spike
  raises `trap_illegal_instruction epc=0x800000e4`; pyisa rejects 0x744). On
  clean canonical HEAD the model then deadlocks (~60K TIMEOUT, exit=None, stuck
  near 0x1f4 after enabling interrupts). The 2026-08-14 interrupt-delivery
  merge (SSIP take, D1-D4) is INCIDENTAL to this — it fixes a later signal that
  the setup CSR bug already derailed. The illegal/CSR/breakpoint/ma_fetch
  failures are ONE class (see the other OPEN CRITICAL `csrwi mnstatus` entry);
  the surgical fix belongs in Commit's non-spec-head fault handling, NOT the
  interrupt path. Remainder (TVM/TSR checks commented out in pyisa
  `standard.isa:504`) remains a separate stretch goal.
- **RESOLVED — Sv39 VM deferral (2026-08-14):** GRILL DECISION 2 (2026-08-13)
  deferred full Sv39 VM. RESOLVED by the system-level arc: `9610128bb0`
  (Sv39 core↔MMU interface + TB walker) unblocked rv64ssvnapot-p-napot +
  rv64si-p-dirty + rv64si-p-icache-alias; `dc816456cf` (two-stage + H CSRs)
  added hypervisor. MMU + cache live OUTSIDE the core (TB emulates); core is
  interface-only. **Interface contract documented in ADR 0039** (`e9f0715456`,
  supersedes ADR 0012 identity-TLB section; CONTEXT.md + DTLBProbeCL/LSQ
  block specs updated).
- **NEW — LQ squash-walk latent (2026-08-14):** the SQ squash-walk fix
  (`c5b6d01801`) noted the LQ squash walk in `lsq_parent_cl.py` uses the SAME
  break-on-head pattern (and LQCoreCL shares the holes strategy) — a latent
  same-class issue for loads, not exercised by any current test. Worth a
  future mechanism decision.
- **RESOLVED — rv64si-p-dirty schedule-flaky observation (2026-08-14, commit `43c05331c1`):** fixed via the analyze→grill→implement flow. Two root causes: (1) the TB walker read PTEs from TB memory, bypassing the core's SQ (store-buffer window invisible to younger walks → FAIL exit=9); (2) a `DTLBProbeCL` single-slot `pending_result_*` data-loss — a same-cycle L1 probe result overwrote the DTLB fault (→ TIMEOUT). Fix: TB store-forwarding probe + icache_resp rdy-guard + trap-first constraint + DTLB fault-priority defer. Verified on canonical: 20/20 natural-schedule PASS, 14/14 seeds, 7/7 regression, 511/511 block tests.
- **RESOLVED — rv64ui ISA Testbench integration TIMEOUT (2026-08-11):** caused
  by the P2 `iq_cl.py` rewrite dropping the `-1 → Int` cluster normalization
  (`iq_dispatch_fanout[-1]` aliased the MEM IQ → mem-IQ entry leaked →
  deadlock). Fixed + verified + committed: Part A (NoOp/No_OpClass→Int), Part
  B (illegal-op sentinel→fault at FUPool), Part C (true-NOP elimination at
  decode, no ROB slot). `rv64ui-p-add` PASS@1857, neighbors PASS, block tests
  for changed files all PASS, no regressions. Plan:
  `docs/superpowers/plans/2026-08-11-plan-set-iq-stall-regression.md`.
  Pre-commit style-checker auto-fixes unstaged (formatting-only) +
  `IEW/test_probe.py` stray to remove.

- **RESOLVED — rv64ui-p-auipc pre-existing failure (2026-08-12):** was
  `tohost=3` under the pytest default schedule (PASSED det=1/PERM_SEED).
  Fixed + verified + committed `ec99747948` (squashed-head drain `squashed_only`
  qualifier — never consumes non-squashed `can_commit` entries). auipc now
  PASSES under pytest-default + det=1 + PERM_SEED 0-9.
- **NEW — IEW test_fence_complete_clears_lq_sq_fence_entries pre-existing
  failure (2026-08-11):** fails identically with and without the iq-stall fix.
  Independent of the regression arc; needs its own diagnosis.

- **RESOLVED — sNaN-NV completeness for float→float fcvt (F5.3, 2026-08-14, commit `559a88d330`):** `float_to_bits_cvt` now sets NV (0x10) when the SOURCE bits encode an sNaN (RISC-V §8.4; detection reads source bits because host widening quiets the f32/f16 signaling bit), via a shared `is_signaling_nan_bits` helper; the 6 float→float fcvt bodies pass `(Fs1_bits, src_sew, dest_sew)` and OR the returned flags. Verified 18/18 pyisa matrix + 6/6 fcvt ELFs + 6/6 broader FP. Plan: `2026-08-14-plan-f53-snan-nv-fcvt.md`. Adjacent tracked separately: NX-on-inexact-narrowing, Zfa `fround`/`froundnx` NV.

- **RESOLVED — rv64uc-p-rvc REGRESSION (2026-08-08):** fixed in
  `dispatch_cl.py` (memory classification from rename-carried flags only;
  pyisa consulted only for 0x2F AMO/LR/SC details). rvc PASS@1605/1617,
  all suites green. See Test Status rv64uc row + the regression-fix plan.

- **RESOLVED — rv64ua-p-lrsc (2026-08-08): merged + 19/19 PASS.** The lrsc
  TIMEOUT was a **4-layer pre-existing deadlock chain**, NOT slowness: (1)
  FAILed SC wedged the SQ head; (2) SC reservation check raced execution
  (phys_addr=0 spurious FAIL); (3) LDA-lifecycle mem-IQ slots leaked on
  squash (wrong-path SCs + executed-then-squashed loads/AMOs — incl. a
  ghost-identity bug that regressed rv64ui-p-sd); (4) squashed SC/STD
  wakeups. Merged fix set (4 files): sq_store_cl Fix A (FAILed SC →
  store_complete batch-pop), Fix B (SC check gated on eff_addr_valid &&
  data_valid), Fix 4 (SQ insert resets identity); lq_core_cl Fix 4 (LQ
  insert resets identity); lsq_parent_cl Fix 1 (SC bypass fires
  fu_real_complete), Fix 2 (squash-walk fires for executed-not-completed
  LDA), Fix 3 (execute-path complement); mem_iq_cl buffer 8→12. **lrsc now
  PASS@53,820 (det0) / @53,827 (det1)** — the 20K-cap TIMEOUT is genuine
  throughput (1024 serialized non-spec SC iterations). New runner
  `run_all_rv64ua_p.sh` raises lrsc's cap to 60000. Full regression green:
  rv64ua 19/19, rv64ui 50/50, rv64um 13/13, rv64uc 1/1, block tests.
  Plan: `docs/superpowers/plans/2026-08-08-plan-set-lrsc-deadlock-fix.md`.

- **[OPEN][CRITICAL] — `csrwi mnstatus` illegal-CSR trap lost in Commit
  non-spec-head handling (2026-08-20, supersedes the old LOW item):** the
  FUPool `validate_csr_access_for_prv(0x744)` legality check DOES reject the
  CSR with a runtime `fault_detect`/`fault_type=2` (an illegal-instruction
  trap), and the fault propagates through the bundle to `s.wb_fault(...)`
  (all verified by env-gated probes). The loss is in **Commit**: the fault sits
  on a NON-SPEC (not-executed, `can_commit=False`) ROB head (seq=236/e4), which
  is never released as executed, so Commit's trap branch
  (`elif head.robhi_fault.fault_valid`, commit_cl.py:1265) is never reached →
  the mnstatus commits benign instead of trapping → diverge #38. Fix point:
  Commit must recognize the illegal fault on a non-spec head and trap it
  (route the non-spec release AND the pending fault together). NOT implemented;
  both `sa-*` copies canonical-clean, full trace in the 2026-08-20 plan-set.

- **LOW — PendingVarCheckPass host filtering bug:** pymtl3 submodule
  `23ec3ea5` misattributes reader host for some same-host violations
  (text only, count=0). Fix in pymtl3 submodule.

- **LOW — FENCE / No_OpClass spec compliance:** NoOp routes through Int IQ
  (not spec-compliant). FENCE `IsNonSpeculative=False` (ISA flag missing).
  No test failures.

## Reference

- Historical session-by-session log: [session_log.md](session_log.md)
  (reverse chronological).
- Defect docs: `docs/reviews/defect_a_store_head_deadlock.md`,
  `docs/reviews/sw-trap-semantics-residual.md`.
- Handover: `docs/handover.md`.
- Skill: `pyo3-debug`. Runners: `run_all_rv64ui_p.sh`,
  `tools/sched_bisect/pyo3_run_one.py`, `pymtl3/o3-block-tests/` (pytest).
