# ADR 0060 — mstatus.FS-Dirty ownership: Commit detects, CSRFile applies

**Status:** Implemented (2026-11-19, grill Q4 full package — plan-set
`2026-11-18-plan-set-ci-run-44198909122-f1-f4-cosim.md` §P4/F3)

## Context

The FS→Dirty architectural side-effect of FP-state writes (pyisa FL
`updateFPUStatus(…, set_dirty=True)`, called only in the generated `execute()`
path the O3 `compute()` path replaces) was never ported: no pipeline point wrote
`mstatus.FS` on any FP-state write, so after FP use CL storage kept FS=Initial/SD=0
while Spike stores FS=Dirty/SD=1 (finding F3, cosim `csr300` one-sided-write
mismatch on rv64uf-p-fmadd). The spec set was SILENT on FS-Dirty ownership
(spec gap): FUPool §3.5 had only the FS=Off trap row; MMU §1.13 defined SD=f(FS)
but no owner; Commit §3.2/HD-6 ("no commit-time MiscReg/CSR write") conflicted
with a Commit-side apply unless a side-port was specced; no CSRFile_Block_Spec
exists. The dhry2 grill G1–G3 (2026-11-17) constrained only SD derive/storage/
MPP, explicitly leaving FS-Dirty separate. Ownership is ADR-threshold
(architectural-state owner decision, hard-to-reverse) — hence this ADR.

## Decision

**Trigger (Commit, retire-time):** per RETIRING instruction, `fpWen ‖ fflagsWen`
= a dest in REG_CLASS_FLOAT (flw/fld, FMA, fadd, fcvt, fsgnj, fmv.w.x, …) OR
REG_CLASS_FFLAGS (the D9 implicit fflags dest: flag-raising FP ops AND
fcsr-family CSR ops 0x001/0x002/0x003). Non-triggering: fsw/fsd (stores),
fmv.x.w/fclass (no FP-state write), non-FP ops. Only retiring batches set the
trigger — fault/interrupt/squashed arms never do (F2 no-commit discipline).

**Application (CSRFile, via Commit→CSRFile `fp_dirty` side-port):** Commit ORs the
predicate over the retiring batch and fires `fp_dirty(tid)` in the batch's own
retire tick (rdy-gated; pending-buffer → `@update_ff`, pymtl3-modeling
discipline); CSRFile applies RMW `legalize_mstatus_storage(cur, cur | FS_DIRTY)`
(0x6000 — SD derive-at-write comes free, dhry2 G2), AFTER trap_write/WB writes
at the landing edge, with a `tcsr_gen` bump (TRANS superset-safe). Software
writes to mstatus remain free to re-clean FS (WARL); squashed FP ops never
dirty FS. The value lands in the retiring instruction's own cosim record
(same-tick fire — a deferred fire lands in the NEXT record and M11 settles on
stale state).

**Same-tick invariant:** a batch `[older FP op, faulting head]` must not let the
head-time exception-dict builder (`_build_head_trap_dict`, reads committed
0x300) miss the same-tick dirty and clobber FS — the dict build folds the
batch's pending FP-dirty (one-cycle `_fp_dirty_req` latch) into its 0x300 entry
before the dict is consumed. Explicit mstatus writes and mret dicts are already
safe (CSR ops serialize at ROB head).

**FS=Off access rule extension (Spike `float_csr_t::verify_permissions`
parity):** fcsr/fflags/frm CSR ACCESSES (read or write) with FS=Off raise
illegal-instruction, reusing the ReadOperand `mstatus_fs` stamp; the existing
FP-op FS=Off trap is unchanged (FUPool §3.5 rows).

## Consequences

- cosim rv64uf-p-fmadd GREEN; D22 seed set 5/5 GREEN (the F1–F4 arc's final
  gate). rv64uf-rv64ud ELF sweeps green; rv64mi-p-csr fsw-FS-off trap unchanged.
- Commit §3.2/HD-6's "no commit-time CSR write" is preserved in letter: Commit
  never writes CSR state; it only RAISES a same-tick side-port request and folds
  the pending effect into the head-time dict it is already specced to build.
- The missing storage-level mstatus WARL row in FUPool_Block_Spec (dhry2 OPEN
  doc debt) is unchanged; this ADR is the FS-Dirty/SD ownership authority.
- HW-unfriendly: no — per-commit-slot dirty_fs OR → fixed mstatus.FS
  write-enable (XiangShan `io.csr.dirty_fs` shape).
