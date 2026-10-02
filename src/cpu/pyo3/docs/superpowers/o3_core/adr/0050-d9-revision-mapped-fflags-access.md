# ADR 0050: D9 Revision — All fflags/fcsr/frm Access Goes Through the Mapped Read/Write Path

**Status: Accepted (user-ruled 2026-09-28, HD-6 grill resolution of
[`2026-09-26-plan-set-multi-normal-commit-impact.md`](../../plans/2026-09-26-plan-set-multi-normal-commit-impact.md)
Revision 3).**

User ruling (quoted verbatim): *"even frcsr read should go through map. so I would
expect the commit write is not necessary. The goal is to correctly using mapped
read write to access fflag"*.

## Supersession

This ADR **supersedes the D9-1 arch-copy consensus** (D9 GRILL CONSENSUS D9-1,
2026-08-10) and the **ADR 0011 extension of 2026-08-12 (grill-approved F2.1,
two-writer slot discipline)**: the `_pending_cmt_write` second pending slot
existed solely to carry Commit's retire-time fflags write into the architectural
copy `_state_csr[tid][0x003]`. With the arch copy retired, the two-writer slot
discipline has no subject and is removed. (Supersession note to be placed on
ADR 0011's extension paragraph when this file is moved into
`docs/superpowers/o3_core/adr/`.)

## Context

Under D9-1 the fflags value existed in TWO stores:

1. The **physical fflags SRAM** `_state_fflags[phys_idx]` (in CSRFileCL, 2R/2W) —
   written out-of-order by WB (`fflags_write_<w>`), read by mapped source reads
   (`read_operand_base_cl.py` REG_CLASS_FFLAGS source → `fflags_read`).
2. The **architectural copy** `_state_csr[tid][0x003]` — written by Commit at
   retirement via `cmt_csr_write` → `csr_file.cmt_write` → the dedicated
   `_pending_cmt_write` pending slot (ADR 0011 extension F2.1), read by
   `csr_read`'s FP view branch (fflags/frm/fcsr masking) and thereby by the
   Commit-side committed-CSR read (`_csr_read_value`, trap generation and
   interrupt eligibility).

The arch copy was originally motivated by rv64uf-p-move test_3 (frcsr readback,
expects 0x34). Post-D9 the fcsr-family CSR execute-time reads are intercepted in
ReadOperandBase (the implicit fflags source is the renamed phys value), so the
execute-time frcsr/frflags/fsflags path no longer goes through the arch copy at
all; the arch copy's only live functional reader was the `csr_read` FP view
branch (trap-time / commit-side reads). The write-side FP fold branches in
CSRFile's `write()` method are unreachable in live paths (WB skips the fcsr
family; the trap-write key table `TRAP_WRITE_KEYS` contains no FP CSRs) and are
left untouched.

## Decision

Eliminate the D9-1 architectural copy entirely; fflags has exactly ONE
functional store — the physical fflags SRAM — and ALL fflags/fcsr/frm reads go
through the mapped read.

1. **Retired the arch-copy commit write chain**, cleanly (no dead code):
   - Commit's `cmt_csr_write(tid, 0x003, robhi_dest_fflags_val)` call (the
     `_has_fflags_dest` D9 block in `commit_cl.py`), its `CallerIfcCL`
     declaration, and the `REG_CLASS_FFLAGS` import it required.
   - The `o3_control_cl.py` alias, the `o3_core_cl.py` `//= ` wiring, and the
     IEW pass-through adapter (`s.call_csr_write` + `_cmt_csr_write_method` +
     `s.cmt_csr_write` CalleeIfcCL in `iew_cl.py`).
   - CSRFile's `cmt_write` CalleeIfcCL, the `_pending_cmt_write` slot (init,
     reset, and its consumer in `up_csr_write`).
   - The cosim readout's `cmt_write` CSR-write spy and its duplicate-suppression
     branch (`o3_testbench/cosim_cl_readout.py` + selftest).
2. **Mapped reads replace the arch copy**: `csr_read`'s FP view branch now
   reads the COMMITTED fflags value via the arch map.
   - New combinational `CalleeIfcCL` on `RenameMapCL`:
     `fflags_arch_read(tid) -> flat_index` — returns the flat index of
     `arch_map[tid][REG_CLASS_FFLAGS][0]`, i.e. the phys reg the ARCH map (not
     the speculative map) points to. Pure read of committed state: no pending
     buffer, no constraint (callee methods run in the `@update_once` phase,
     after `up_rename_map`'s `@update_ff` has committed the arch map; a
     commit's `commit_set_req` buffered at cycle N lands in the arch map at
     cycle N+1's `@update_ff` — the same visibility the retired
     `_pending_cmt_write` chain had).
   - New `CallerIfcCL` `fflags_arch_read` on CSRFileCL, wired in `o3_core_cl.py`
     (`s.iew.csr_file.fflags_arch_read //=
     s.control.rename.rename_map.fflags_arch_read`). The FP view branch of
     CSRFile's `read()` converts the flat index to a phys index
     (`- P.FlatIndexBase_FFlags`) and returns `_state_fflags[phys_idx]`,
     masked per view (fflags 0x1F / frm 0x7 / fcsr 0xFF), exactly as before.
     Unwired (standalone CSRFile block tests) it falls back to phys 0 — the
     reset arch mapping.

## Why the mapped read is semantically exact

Renaming guarantees a committed physical register is never overwritten by
younger instructions: a younger fflags dest gets a FRESH phys reg from the free
list (mapped/committed regs are not free), and the OLD phys reg is freed only
at the commit of the renaming instruction — at which point the arch map moves
to the new phys. Therefore, at any time, the phys reg the ARCH map points to
holds exactly the architecturally committed fflags value, and WB's
out-of-order writes to *other* (speculative) phys regs can never corrupt it.
Mapped read ≡ arch copy, without the second store or the commit-time writer.

## Wiring choice (least invasive)

A combinational method-port pull (CSRFile reads from rename_map on demand)
rather than a pushed index (rename_map writing a CSRFile state field per
commit): zero new `@update_ff` state, zero new pending buffers, zero new
constraints, one CalleeIfcCL + one CallerIfcCL + one `//=`. It reuses the
existing "committed-state combinational read" idiom (same shape as
`csr_read`/`read_vm_context`) and cannot drift out of sync with the arch map
because it IS the arch map.

## What does NOT change

- The physical fflags SRAM `_state_fflags[phys_idx]` (2R/2W) and WB's
  out-of-order writes to it.
- Mapped source reads (`read_operand_base_cl.py` REG_CLASS_FFLAGS source →
  `fflags_read`, including the fcsr-family CSR execute-time intercept).
- The rename-map commit of the fflags dest via `commit_set_req` (it is what
  keeps the arch map pointing at the committed phys reg — the exactness
  argument above).
- Decode's fflags src/dest injection (D9, `decode_cl.py`).
- CSRFile's `write()`-side FP fold branches (unreachable in live paths; no
  caller can pass FP CSR numbers: WB skips the fcsr family, `TRAP_WRITE_KEYS`
  has none).

## Validation (det=1, `PYMTL3_DETERMINISTIC_SCHED=1`, `PYTHONHASHSEED=1`, copy
`sa-d9mapfflags-pymtl3` off canonical `1504d6ebbd`)

- **Target**: rv64uf-p-move (test_3 frcsr readback, the original arch-copy fix
  target) — PASS. Full rv64uf-p-* set (11 ELFs) + rv64mi-p-csr — PASS, cycle
  deltas vs pristine canonical per-test recorded in the implementer report
  (correctness is the gate; small cycle shifts on fcsr-using tests are expected
  and permitted).
- **Block suites**: CSRFile (30 passed, incl. the rewritten
  `TestMappedFflagsRead`), Commit (70 passed), Rename+IEW — failure list
  byte-identical to pristine canonical (pre-existing P8-CAM failures; no new
  failures).
- HD-6 is independent of commit widening (plan Revision 3 implementation
  ordering note): the retired arch write simply stops being per-batch once
  multi-commit lands; no fflags stop condition remains to re-introduce.
