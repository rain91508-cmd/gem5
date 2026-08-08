# Plan-set — rv64uc / C-extension (Problem 9)

Date: 2026-08-07
Status: **GRILLED + AUTHORIZED (2026-08-07, Option A) + IMPLEMENTED + VERIFIED.**

## Cross-fix conflict summary

Single problem (rv64uc), single mechanism, single implementer. No parallel
conflicts. The mechanism touches the frontend (fetch/BAC/BPU), commit/ROB,
dispatch (mem_size), and pyisa (C.ADDW-family W-variant wrap). pyisa changes
are one SOURCE edit (decoder.isa) + ONE shared regen.

## Phase-1 root cause

The C extension was ~80% built but **disabled in the frontend**:

| Layer | State |
|-------|-------|
| pyisa decode | **DONE** — 53 `C_*` classes (full RV64C+Zcb/Zcd), per-field decoders handle QUADRANT 0/1/2, `branch_target()` on compressed branches, `MemReadOp/MemWriteOp` for c.lw/c.ld/c.sw/c.sd |
| decode_cl | **DONE** — compressed branch-target extraction (`_extract_c_j_imm`/`_extract_c_bnez_imm`), `corrected_pc = pc + fd_inst_size` |
| inst_size plumbing | **DONE** — `fd_inst_size → dr_inst_size → ri_inst_size → dispatch npc`; BTB `inst_size` field; Fetch Block Spec **§2.5 already mandates** 16-bit support |
| fetch | **GAP** — `_cfg_inst_size = P.InstSizeBytes = 4` fixed slice/PC-advance; line-boundary merge register never assembled; shadow-PC misattribution for prefetched lines |
| BAC | **GAP** — `cfg_min_inst_size=4` (BTB scan step + not-taken fallthrough `end_pc+4`) |
| commit/ROB | **GAP** — `commit_new_pc = robhi_pc + 4`; ROB stores no inst_size |
| BPU/BTB | **GAP** — `btb_update_inst_size=4` hardcoded at 2 commit-time sites |
| mem_size/is_signed | **GAP** — `_extract_mem_size`/`_extract_is_signed` only handled 32-bit opcodes → compressed loads got size=0 |
| pyisa W-variants | **GAP** — C.ADDW/C.SUBW/C.ADDIW computed 64-bit (no `sext(...,32)` wrap) |
| FUPool | **GAP** — `INT_ALU_CM_MV` (C.MV) category unhandled; phase_executor `_extract_int_alu_cm_mv` wrongly read `result_1` |
| test harness | **GAP** — fixed `exit_addr=0x80001000` misses rv64uc-p-rvc's tohost at 0x80003000 (`.skip 4094` shifts the data section) |

Baseline symptom: `rv64uc-p-rvc` TIMEOUT (20000 cyc). Spike gold trace
(`spike-install/bin/spike --isa=rv64gc`) = 11638 retired instructions, PASS
(tohost=1). NOTE: Spike traps on the preamble's `csrwi mnstatus,8` (illegal in
rv64gc); the CL model no-ops it — both converge at 0x800000e4 (pre-existing
divergence, Problem 1 follow-up; benign).

## Mechanism (authorized: Option A — native 2/4-byte fetch, unconditional)

1. **Fetch** — per-instruction size from the halfword's low 2 bits
   (`2 if (hw & 0x3) != 0x3 else 4`); thread through `next_pc`, `byte_off`,
   merge decision, `fd_inst_size`. 16-bit insts never span a 64B line; the
   merge path is entered only for 32-bit insts at byte offset 62. Assemble
   the merge value ([active tail | shadow head]); attribute the shadow PC
   from the icache response's actual line address (not `align(_pending_pc)`).
2. **BAC** — `cfg_min_inst_size` 4→2; not-taken fallthrough uses the BTB
   entry's `inst_size` (0→+2, 1→+4).
3. **Commit/ROB** — add `robhi_inst_size` (from `ri_inst_size`); use
   `pc + robhi_inst_size` at both commit PC sites.
4. **BPU/BTB** — record the branch's actual inst_size in the history entry
   (predict-time BTB resp; placeholder via decode's `dec_bpu_inst_size`);
   use it at the two commit-time `btb_update_inst_size` sites.
5. **dispatch/decode** — `_extract_mem_size`/`_extract_is_signed` compressed
   quadrant/COPCODE handling (Q0/Q2 COPCODE 2,3,6,7 → 4/8 bytes; compressed
   integer loads sign-extend).
6. **pyisa SOURCE** — `decoder.isa`: c_addiw `sext(Rc1+imm,32)`,
   c_subw `sext(Rp1_sd-Rp2_sw,32)`, c_addw `sext(Rp1_sd+Rp2_sw,32)` + ONE
   regen (`gen_riscv.py`, then pyupgrade/isort/black with the repo's
   pyproject.toml `line-length=79`).
7. **FUPool** — `INT_ALU_CM_MV` category → `IntAluRROperands`;
   phase_executor `_extract_int_alu_cm_mv` → `dest_vals=[result_0]`.
8. **test harness** — `O3CoreBareMetalTbCL.load_elf` auto-detects the ELF's
   `tohost` symbol and overrides `exit_addr` (test-infra only; no semantics).

## Verification (canonical, post-merge)

- rv64uc-p-rvc: PASS det=0 (1614 cyc), det=1 (1605 cyc), **10/10
  PYMTL3_SCHED_PERM_SEED 0–9** (max-cycles 20000).
- rv64ui-p-* regression: 49/49 PASS (fence_i TIMEOUT @5000 cyc is
  PRE-EXISTING — PASSes at 6463 cyc with max-cycles 20000; confirmed via
  git stash on HEAD).
- rv64um-p-*: 13/13 PASS.
- Block tests: Fetch 185/1 pre-existing, BAC 95/1 pre-existing, Commit 65/65,
  BPredUnit 93/93, Decode 105/105, FUPool 51/51, Rename 84/84, Dispatch 47/47,
  O3Control 45/45, IEW 112/112, ReadOperand 48/48.

## Merge order

Single implementer; merged as one unit. 13 files changed (+163/−38).
Copy `sa-rvc-pymtl3/` deleted after verified merge.
