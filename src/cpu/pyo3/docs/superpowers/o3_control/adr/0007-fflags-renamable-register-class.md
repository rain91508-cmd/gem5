# ADR 0007 (o3_control): fflags as a Renamable Register Class (D9)

## Status: Accepted

## Motivation

`rv64uf/ud-p-fcmp` fails (exit=19) on the final blocker: a **WAR-ordering
hazard on `fcsr.fflags`**. A younger `feq.s` OR-accrues NV into the single
non-renamed CSRFile `fflags` location before the older non-speculative
`fsflags` reads it. The band-aid (serialize at commit, or write fflags only
at commit) was rejected by the user; the architecturally-correct fix is to
give fflags the **full OOO register treatment** — rename-map, free-list,
checkpoints, scoreboard, operand read, IQ dependency tracking — with the
CSRFile acting as the architectural (commit) backing store.

## Design (D9 GRILL CONSENSUS, 2026-08-10)

- **D9-1** — New dedicated `REG_CLASS_FFLAGS = 7` (MISC renumbered to 8).
  The **physical fflags SRAM lives in CSRFileCL** with **2 read + 2 write
  ports** matching FP-completion bandwidth (`WritebackWidth` / FP FU
  count), both pymtl3 parameters. NOT PhysRegFileCL (avoids the
  pipeline-wide port fan-out — HW cost).
- **D9-2** — Rename the **8-bit fcsr composite** (`frm[7:5] | fflags[4:0]`),
  not 5-bit — keeps fcsr/fflags/frm aliasing coherent and fixes stale-frm
  reads.
- **D9-3** — OR-accrual **at the FUPool**: `result_data[fflags_dest] =
  od[fflags_src] | (flags & 0x1F)`; the old D3 `bundle.fp_flags` → WB
  `_fp_flags_or` OR-accrual path is removed.
- **D9-4** — fcsr-family CSR ops stay **non-speculative**
  (IsNonSpeculative / IsSerializeAfter unchanged).
- **D9-5** — This ADR + spec amendments (O3_Control_Spec §2.2/§2.3,
  ReadOperand_Block_Spec §1.7, O3_Execution_Spec §4.1).

## Mechanism

1. **Implicit src+dest injection at decode** (`decode_cl._populate_d_fields`):
   flag-raising FPU opClasses (FloatAdd/Cmp/Cvt/Div/Mult/MultAcc/Sqrt — NOT
   FloatMisc=fsgnj/fmv/fclass) and fcsr-family CSR ops (csr_num ∈
   {0x001,0x002,0x003}) get an implicit source `(FFLAGS,0)` appended after
   the ISA sources AND an implicit dest `(FFLAGS,0)` as dest[1]. When
   rd==x0 zeroes num_dests, the fflags dest is compacted into dest[0].
   The instruction's flat reg lists are re-assigned after injection.
2. **Rename/free-list/ROB/checkpoint: no new logic** — the per-class
   config lists in rename_map/free_list/rename extend to 8 classes; squash
   walk, checkpoint save/restore, commit setEntry, `allocated_new[d]` are
   dest-index-generic. Free-list init includes the new class.
3. **CSRFile stays the arch store; commit writes it** — `dest_fflags_val`
   added to ROBEntry (populated by WB's wb_rob_update); Commit fires
   `cmt_csr_write(tid, 0x003, dest_fflags_val)` → CSRFile.write at retire.
   Rollback is free (CSRFile only holds committed values).
4. **ReadOperand** — fcsr-family ops set `inst.csr_val =
   operands[fflags_src]` (the renamed phys value) instead of
   `csr_read(tid, csr_num)`; other CSRs unchanged.
5. **WriteBack** — the fflags dest writes to the CSRFile fflags SRAM via
   the new 2R+2W ports; fcsr-family CSR ops SKIP `wb_csr_write` (their
   value flows through the physical chain → commit).
6. **Compute field-merge** — the fcsr-family `decoder.isa` bodies apply the
   8-bit mask + field merge in `new_csr_val` (moved from CSRFile.write);
   `isa_header.py` regenerated. This is the ONE generated-code touch.

## D9-ripple translation fixes (found during implementation)

The two-dest instruction shape introduced by D9 exposed two latent
single-slot assumptions in the commit/RenameMap path:

1. **Commit's `cmt_map_old_phys_reg[d]` index** — the RenameMap
   `commit_set_req` is single-slot and always returns the old phys at
   index 0, but Commit read it at index `d` (dest index). Before D9 no
   instruction had 2 dests, so d=1 was never exercised; with the fflags
   dest, the fflags old phys was silently lost → fflags free-list drain →
   rename stall → deadlock. Fixed: read `[0]`.
2. **RenameMap `commit_set_req` single-slot rdy** — the second dest's
   setEntry was blocked by `rdy()` after the first. Fixed: `_pending_commit`
   became a small list (up to MaxDestRegs) processed by @update_ff in order.

## Validation

- `rv64uf/ud-p-fcmp` PASS deterministically (exit=1, det=1, seeds 0-9).
- Regression (move/ldst/recoding/structural/fclass/fcvt + rv64ui/um) green.
- Block tests: CSRFile/WriteBack/Rename/ROB/ReadOperand/Scoreboard green
  (conftest class lists extended to 8 classes).
- fadd/fdiv/fmadd/fmin unchanged or improved (fdiv reaches fsqrt-NX test_5,
  a separate D3-fflags-completeness scope).

## Spec amendments

- O3_Control_Spec §2.2/§2.3: add the FFlags class row (arch regs
  `NumArchFFlagsRegs`=1; phys regs `NumPhysFFlagsRegs`=64; 2R+2W SRAM in
  CSRFileCL).
- ReadOperand_Block_Spec §1.7: fcsr-family CSR ops read the renamed fflags
  phys value instead of the CSRFile; fflags-class sources read the CSRFile
  fflags SRAM read port.
- O3_Execution_Spec §4.1: flag-raising FPU opClasses write the implicit
  fflags dest; the fflags OR-accrual happens at FUPool completion.
