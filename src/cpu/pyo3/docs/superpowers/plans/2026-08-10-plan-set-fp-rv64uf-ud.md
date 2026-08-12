# 2026-08-10 Plan-set: FP (rv64uf-p-* / rv64ud-p-*) — 5 problems

Goal: pass all 11 rv64uf-p-* + 12 rv64ud-p-* riscv-tests on the PyO3 O3 CL model.
Baseline (det=0, seed=0, 5000 cyc): 0/23 PASS. Phase 1 analyzers completed
2026-08-10 on shared per-problem copies (`sa-fp-*-pymtl3`).

## GRILL CONSENSUS (2026-08-10, user-approved)

| Decision | Verdict |
|----------|---------|
| D1 decode reg-class | ONE shared change (fp-fcmp + fp-ldst) |
| D2 fsgnj fold | Fold into fp-ifc implementer scope |
| D3 fflags accumulation | **Implement now** (own mechanism + ADR) |
| D4 det=0 flake | Defer — known issue, det=1 is official path |
| D5 dead FPU cats | Fold into fp-ifc parser classification |
| D6 ADRs | Record: flw NaN-box, fdiv IEEE-754, FP-CSR aliasing, fflags path |
| D7 merge order | As listed below (serialize decoder.isa regen + decode_cl + TB) |

## Cross-fix conflict summary (grill decisions D1–D7)

| File | fp-ifc | fp-div | fp-fcmp | fp-ldst | fp-move | Resolution |
|------|--------|--------|---------|---------|---------|------------|
| `o3/decode_cl.py` | | | **MECH** (FloatCmpOp dest INT, FloatMem base INT) | **MECH** (FloatMem base INT) | | **D1**: ONE shared decode change |
| `o3/fu_pool_cl.py` | **MECH** (builder contract) | | diag-only | | | fp-ifc owns |
| `pyisa/riscv/phase_dataclasses.py` | **MECH** | | | | | fp-ifc owns |
| `decoder.isa` + gen `isa_header.py` | **MECH** (cat fix) | **MECH** (f32_div/f64_div) | | | | **D2**: fsgnj fold; both regen |
| `o3/csr_file_cl.py` | | | | | **MECH** (FP-CSR aliasing) | fp-move owns (prereq for D3) |
| `o3/read_operand_base_cl.py` | | | diag-only | | **MECH** (PRV relocate) | fp-move owns |
| `o3/lq_core_cl.py` | | | diag-only | **MECH** (load-result fmla) | | fp-ldst owns |
| `o3/sq_store_cl.py` | | | | **MECH** (completed-store break) | | fp-ldst owns |
| `o3/lsq_parent_cl.py` | | | | **MECH** (rdy forward) | | fp-ldst owns |
| `o3_testbench/*tb_cl.py` | | | | **MECH** (resp deferral) | **MECH** (prv_key) | **D7**: both, distinct sites |

## D1 — Shared decode reg-class fix (fp-fcmp + fp-ldst)

**One mechanism, two consumers.** fp-fcmp and fp-ldst independently found the
same root cause: `decode_cl.py::_populate_d_fields` derives every operand's
reg-class from the opClass string prefix (`is_float = op_class_str.startswith("Float")`).

**Proposed mechanism** — restore "each dest/src `RegId.reg_class` equals the
architectural register namespace of that operand":
1. Expose per-operand reg-class from the pyisa reg-spec strings (already emitted
   as `srcRegSpecs`/`destRegSpecs`): extend `decode_srcRegIdx`/`decode_destRegIdx`
   to return `(index, reg_class)` pairs (or add per-field `decode_*RegClass`).
2. `decode_cl._populate_d_fields` builds `RegId(reg_class, index)` from that
   per-operand class. This fixes FloatCmpOp (INT dest), FloatMem ops (INT base),
   and FloatCvtOp (fcvt.s.w INT src/FLOAT dest; fcvt.w.s FLOAT src/INT dest).
3. Keep reg-class-driven read/write routing elsewhere (ReadOperand/WriteBack) —
   it is already correct.

**Spec**: O3_Execution_Spec §4.1 (FPU_COMPARE "1 int dst"; LSU_FLOAT_LOAD
"1 int src (base)"), ReadOperand_Block_Spec §1.2/§3.x.

## D2 — fsgnj-family generation defect (fold into fp-ifc)

fp-ifc FLAG 2. The entire `fsgnj` family (`decoder.isa:2437-2490`) is
mis-generated: `# flags: pass` (no `IsFloating`), `numSrcRegs=0`,
`category='INT_ALU_RR'`, impure `compute()` (`fs1 = xc.get_float_reg(...)`),
empty `IntAluRRResult`. After the fp-ifc builder fix it crashes `ud-p-move` /
`ud-p-structural` with `NameError: name 'xc' is not defined`, and blocks
`recoding` once the ldst fix lands.

**Proposed mechanism** — regenerate the fsgnj family with the parser's
`*_bits` variable pattern (pure compute, `IsFloating`, correct src/dst reg-specs,
a real Fpu/Int result class). Decision: fold into fp-ifc's implementer scope
(same `decoder.isa`/`gen_riscv.py`/`isa_parser.py` layer).

**D2 CLARIFICATION (in-spec, 2026-08-10, REVISED after Spike-gold validation)** —
The implementer validated all 9 fsgnj-family `compute()` bodies against Spike
gold + the `move.S` `TEST_FSGNJS` macro (17 unit cases): the **s-family (6/6)
and h-family (5/5) are CORRECT as-is**; the **d-family is inverted** (sign from
fs1, magnitude from fs2 — the opposite of the spec). The RISC-V unpriv §8.4
rule is: **sign comes from rs2, magnitude from rs1** (verified: `fsgnj.s`
test_11 rs1=0/rs2=1 → sign 1; `fsgnjn.s` test_20 → sign 1; `fsgnjx.s` test_31
→ XOR=1). Fix ONLY the three d-family bodies in `decoder.isa`:
- `fsgnj_d`:  `Fd = (fs2 & 0x8000000000000000) | (fs1 & 0x7FFFFFFFFFFFFFFF)`
- `fsgnjn_d`: `Fd = ((~fs2) & 0x8000000000000000) | (fs1 & 0x7FFFFFFFFFFFFFFF)`
- `fsgnjx_d`: `Fd = ((fs1^fs2) & 0x8000000000000000) | (fs1 & 0x7FFFFFFFFFFFFFFF)`
The s/h bodies are already spec-correct — do NOT touch them. Regenerate
`isa_header.py` after. (First-pass clarification was backwards — superseded.)

## fp-ifc — FpuRIOperands interface TypeError (19 tests)

**Root cause** — `fu_pool_cl.py::_build_operands` FPU cluster passes
`imm=getattr(inst,"imm",0)` into `FpuRIOperands` (no such field) — copy-paste
from `INT_ALU_RI`. Latent siblings: `FPU_FCVT_LD` passes `src_val_0=` into
`FpuFcvtLdOperands(float_val, int_val)` (TypeError); `FPU_FMVP_DX` drops the
dataclass's `src_val_1`.

**Affected** — `o3/fu_pool_cl.py` (`_build_operands` FPU branch);
`pyisa/riscv/phase_dataclasses.py` (`FpuFcvtLdOperands` field alignment);
coherence layer (`isa_parser.py` `_determine_category`/`_get_result_class` +
regen `isa_header.py`).

**Proposed mechanism** — restore "every FPU category's operand dataclass
accepts exactly the fields the builder passes":
1. **Builder↔dataclass contract**: `_build_operands` mirrors the reference
   `_read_fpu_*` constructors in `phase_executor.py`: FPU_RI → `FpuRIOperands(src_val_0)`
   (imm dropped); FPU_FMVP_DX → pass `src_val_0/1`; FPU_FCVT_LD → use the
   dataclass's actual fields (rename `float_val/int_val` → `src_val_0/1`).
2. **Parser↔category contract** (coherence, spec §4.1): `_determine_category`
   classifies FP classes by (src-count, src-reg-class, dst-reg-class) so the
   spec's fine-grained categories become live: feq/flt/fle → FPU_COMPARE;
   fclass/fmv.x.*/fcvt.w.*/fcvt.l.* → FPU_FLOAT_TO_INT; fmv.*.x/fcvt.*.w/l →
   FPU_INT_TO_FLOAT; fli → FPU_FLI. Regen `isa_header.py`. This also fixes the
   non-CL `execute_phased` path (`_write_float_1d` writing feq's int result to
   float regfile). Preserve regClass-driven routing.
3. **D2 fold**: fsgnj family regeneration (see D2).

**Spec** — O3_Execution_Spec §4.1/§4.3; ReadOperand_Block_Spec §1.7 (FPU_RI =
1 float src, no imm); ADR 0008 (Float cluster), ADR 0010 (FloatReg write ports),
pyisa ADR 0002 (pure compute).

**Validation** — 16 TypeError tests (fadd/fclass/fcvt/fcvt_w/fmadd/fmin/recoding
×uf/ud, structural ud, move ud) go ERROR → run-to-completion; regressions
rv64ui/um/uc stay green.

## fp-div — fdiv ZeroDivisionError

**Root cause** — raw Python `fs1 / fs2` in generated `Fdiv_s.compute()`:
`float32_to_bits(fs1 / fs2)` raises on `fs2 == 0.0`. **The zero divisor in THIS
test is spurious** (task assumption "fdiv includes div-by-zero case" is FALSE —
verified: 3 normal cases only): the flw base `a0=0` because `mret`/`auipc a0`/
`addi a0` appear stuck (DSP_IQ_FULL) in the pre-fix run; the fdiv divides 0/0.

**Affected** — `pyisa/riscv/isa/decoder.isa` (fdiv_s/d bodies) + regen
`isa_header.py`; `pyisa/riscv/fp.py` (`f32_div`/`f64_div` helpers, dead code);
`isa_parser.py` import template.

**Proposed mechanism** — restore IEEE-754 division invariant (div-by-zero →
±Inf, 0/0 → canonical NaN, never raise): wire `f32_div(f32(Fs1_bits), f32(Fs2_bits))`
(and f64/f16) into the `.isa` fdiv bodies, regen `isa_header.py`. Helper must
derive sign from raw sign bits (`f32_div(1.0,-0.0)==0xff800000`, current bug),
pass denormals, RNE rounding, and (D3) produce IEEE-754 exception flags.

**Flags** — B1 upstream operand-delivery stall (DSP_IQ_FULL) is a residual risk
— re-verify after D1+D3 land (fcmp/ldst pass deterministically without it, so
likely masked by the reg-class + fp-ifc bugs). Downstream blocker = fp-ifc.

**Validation** — no ZeroDivisionError on rv64uf/ud-p-fdiv; unit: `f32_div(1,-0)`
= `0xff800000`, `f32_div(0,0)` = `0x7fc00000`; regression green.

## fp-fcmp — rv64uf/ud-p-fcmp FAIL exit=5

**Root cause** — D1 decode reg-class misclassification (FloatCmpOp dest INT,
FloatMem base INT). Compare compute itself is IEEE-correct (NaN→0, ±0 equal,
denormal/inf bit-exact).

**Affected** — `decode_cl.py` (D1); **D3** (fflags NV); FLAG 2 race.

**Proposed mechanism** — D1 (shared). Then **D3** for tests 10-16 (see D3).
**FLAG 2** — pre-existing MEM→FLOAT load wakeup race (compare issues with
`all_srcs_ready=True` while producer-load data not yet visible; LSU L1/L2
speculation shift regs appear never pushed; `FloatIQCL.cfg_num_phys_regs` skips
float regs ≥256). Needs its own analysis — defer (D4).

**Spec** — O3_Execution_Spec §4.1; ReadOperand §3.x.

**Validation** — rv64uf/ud-p-fcmp PASS after D1+D3; regressions green.

## fp-ldst — rv64uf/ud-p-ldst FAIL exit=5

**Root cause** — D1 decode reg-class (float mem base → INT). Three secondary
bugs exposed once decode fixed: (a) SQ forward CAM never skips a COMPLETED
normal store → partial-overlap load livelocks on one-shot store_complete_notify;
(b) `lsq_parent_cl.dcache_load_resp.rdy=lambda: True` while child LQ's dcache_resp
is single-slot → two same-cycle responses overwrite, dropping a completion;
(c) flw results zero-extended instead of NaN-boxed.

**Affected** — `decode_cl.py` (D1); `lq_core_cl.py` (`_finalize_load_data` —
sext/zext + flw NaN-box at all 4 load-result sites); `sq_store_cl.py`
(forward_query break on completed non-atomic store); `lsq_parent_cl.py` (rdy
forward); `o3_testbench/*tb_cl.py` (defer un-accepted resp).

**Proposed mechanism** — D1 + restore float load/store data-path invariant:
base src always class 0; load-result final value = sext/zext(loaded_bits, size,
is_signed) then, for size=4 FLOAT dest, OR high 32 bits with `0xFFFFFFFF00000000`
(NaN-box, FLEN=64); completed-store break; one-response-per-cycle (child rdy
forwarded + TB defers).

**Flags** — FLAG det=0 flakiness: pre-existing latent load→branch stale-operand
race (canonical copy exhibits same 7-8/15 flake; `M(dcache_resp) < U(up_process)`
creates a constraint cycle with TB's @update_once responder). Defer (D4) —
deterministic scheduling (official path) is 100% green.

**Validation** — rv64uf/ud-p-ldst PASS (455/516 cyc, seeds 0-5 det=1); full
rv64ui suite green.

## fp-move — rv64uf-p-move FAIL exit=7

**Root cause** — test_num 3 is `frcsr a0` (expect 0x34); the `fscsr` in test_2
stored raw rs1 (0x1234). `CSRFileCL` has NO FP-CSR field semantics — fcsr/fflags/
frm (0x001/0x002/0x003) stored/read as opaque values, no 8-bit masking, no
aliasing. Also a **keyspace collision**: MISCREG_PRV lives at dict key `1`,
which is ALSO the fflags CSR number `0x001`.

**Affected** — `o3/csr_file_cl.py` (_read/_write + reset dict);
`o3/read_operand_base_cl.py` (2 `csr_read(tid,1)` MISCREG_PRV sites);
`o3_testbench/*tb_cl.py` (trap handler prv_key).

**Proposed mechanism** — restore RISC-V unpriv spec §11.5 FP-CSR field
semantics:
1. **Aliased composite**: fflags(0x001), frm(0x002), fcsr(0x003) = three views
   of ONE 8-bit FP status reg (`fcsr = frm[7:5]|fflags[4:0]`), canonical storage
   at key `0x003`. read/write apply the width mask + field merge.
2. **Keyspace de-collision**: relocate MISCREG_PRV to `MISCREG_PRV_KEY =
   0x80000001` (out of 12-bit CSR space); update all 3 consumers. Key 3 freed for
   fcsr (mepc uses standard 0x341).
3. Single pending slot preserved (ADR 0011).

**Spec** — RISC-V unpriv §11.5; ADR 0011 (silent on FP-CSR + keyspace → amend).

**Validation** — rv64uf-p-move exit=7 eliminated (test_2-4 correct; then hits
fp-ifc TypeError — expected); CSRFile 11/11 + WriteBack 89/89 block tests green;
regressions green.

## D3 — FP exception-flag (fflags) accumulation [HARD DECISION]

fp-div + fp-fcmp both flag: the spec/ADR set is SILENT on how IEEE-754 flags
reach `fcsr.fflags`. Blocks: fcmp tests 10-16 (`feq.s sNaNf,0` → `fsflags`=0x10),
fdiv's fflags assertions (gold `c1_fflags 0x1`). To fully pass fcmp+fdiv, the
compute must produce flags AND they must OR-accrue into fcsr.

**Proposed mechanism (recommended)** — implement now:
1. Result dataclasses for FPU ops gain a `flags` field (NV/DZ/OF/UF/NX per IEEE).
   The `f32_div`/`f64_div` helpers (fp-div) and the compare `compute()` (fcmp:
   set NV for NaN/sNaN inputs) populate it.
2. `ExtractedResult` carries flags → `fu_complete` → WriteBack → CSRFile
   `fflags` (0x001) OR-accrual via the fp-move aliased write path.
Cross-block interface change; needs an ADR.

**Recommended**: IMPLEMENT. Deferring leaves fcmp/fdiv at FAIL regardless of D1+D2.

## D4 — det=0 nondeterminism (load→branch race) [DEFER → IMPLEMENTED]

Pre-existing latent race (fp-ldst FLAG). Deterministic scheduling is the
project's official test path and is 100% green. `M(dcache_resp) < U(up_process)`
creates a constraint cycle (TB responder). **Original recommendation**: file as
known issue, do NOT fix in this task.

**REVISED 2026-08-10 (user-approved): IMPLEMENTED.** The D4 fix was
implemented and committed as `c7b5e8759f` (cancel L1/L2 shift speculation on
load completion). Approval recorded here per the F3.2 review finding
(`docs/reviews/review_2026-08-11-fp-isa-support.md`); the original deferral
("do NOT fix in this task") was lifted by the user when fcmp was blocked by the
race. Mechanism: 4 cancel sites + seqnum-payload shift-slot suppression (see
ADR 0033 §12 Q15 amendment).

## D5 — FPU_FMVP_DX / FPU_FCVT_LD / FPU_FLI scaffolding [fold]

Half-finished categories (dataclasses + builder exist, no `_read_*`/`_write_*`/
`_get_result_class`, never parser-assigned). Fold into fp-ifc's parser
classification (Layer 2) — fmv/fcvt → FLOAT_TO_INT / INT_TO_FLOAT; fli stays
FPU_FLI + add spec entry.

## D6 — flw NaN-boxing [ADOPT]

No spec/ADR states flw load-width/NaN-boxing semantics. Mechanism implements
RISC-V standard + Spike gold (`flw f1 → 0xffffffff40000000`). **Recommended**:
adopt; add an ADR recording it at the LQ load-result boundary.

## D8 — 32-bit float register-read NaN-boxing [NEW MECHANISM — GRILL]

**Found during canonical merge verification (2026-08-10).** `rv64uf-p-move` now
PASSES (exit=1, 672cyc) after the uimm fix; `rv64ud-p-move` FAILs at exit=81
(test_num 40 = `TEST_FSGNJS(40, qNaNf, 0x7ffffffe12345678, 0)`).

**Root cause** — RISC-V NaN-boxing gap for 32-bit float REGISTER reads. The
test loads `0x7ffffffe12345678` into a double reg via `fmv.d.x`, then
`fsgnj.s` reads it as a single. RISC-V unpriv spec (FLEN=64): a 32-bit single
read from a 64-bit float reg whose high 32 bits ≠ `0xffffffff` must return the
**canonical qNaN `0x7fc00000`**. The model reads the raw low 32 (`0x12345678`)
with no check → wrong fsgnj.s result.

**Affected — REVISED to the FU layer (per user grill).** Not in the operand-read
block (that does routing, not data processing — CL block discipline). The
NaN-box conversion belongs in the **FUPool** `_build_operands` FPU branch
(`o3/fu_pool_cl.py`, the `FPU_RR`/`FPU_RI`/`FPU_COMPARE`/`FPU_FMA` builders),
which has `inst` and knows each FPU op's operand width. Mechanism:
1. In `_build_operands`, for FPU categories, apply a `_nan_box_fp_operand(val,
   is_32bit)` helper: if the op reads 32-bit singles (width derived from the
   instruction class, e.g. `Fsgnj_s`/`Fmv_w_x`/`feq.s`-family → 32-bit), then
   `if (val >> 32) != 0xffffffff: val = 0x7fc00000` (canonical qNaN) else
   `val = val & 0xffffffff`. Pass the canonical-32-bit value into the operand
   dataclass.
2. This mirrors the established load-result pattern (`_finalize_load_data` in
   `lq_core_cl.py` — same canonical-qNaN rule, load side). The register-read
   side (D8) and load side (fp-ldst) then agree.
3. Width source of truth: the instruction class suffix (`_s`/`_d`/`_h`) or the
   pyisa `FLOAT32`/`FLOAT64` reg width — whichever the FUPool already has access
   to (investigate during implementation; the operative invariant is "a 32-bit
   FP read from a 64-bit reg whose high32 != 0xffffffff yields canonical qNaN").

**Spec** — RISC-V unpriv spec §NaN-boxing (FLEN=64): 32-bit float values in
64-bit regs are NaN-boxed as `0xffffffff_xxxxxxxx`; reading a single with a
non-`0xffffffff` high 32 → canonical qNaN.

**GRILL VERDICT (2026-08-10)**: IMPLEMENT at the FUPool FU layer (approved).
FUPool `_build_operands` FPU branch gets the `_nan_box_fp_operand` helper
(32-bit FP op: high32≠0xffffffff → canonical qNaN, else low-32).

## D9 — fflags as a RENAMABLE register [NEW ARCHITECTURE — GRILL]

**User-directed (2026-08-10).** The D4 implementer found fcmp's final blocker is
a WAR-ordering hazard on `fcsr.fflags` (younger feq.s OR-accrues NV into the
single non-renamed CSRFile location before the older non-spec fsflags reads it).
User rejected the band-aid (serialize/commit-time write) and directed the
architecturally-correct solution: make fflags a RENAMABLE architectural
register mirroring int/float (rename-map, free-list, checkpoints, CSRFile as
arch backing, operand read, IQ dependency tracking).

**Analyzer proposal (sa-fflags-rename-pymtl3, complete):**
1. **New dedicated `REG_CLASS_FFLAGS = 7`** (MISC renumbered to 8). 8-bit
   COMPOSITE (fcsr = frm[7:5]|fflags[4:0]) not 5-bit — keeps fcsr/fflags/frm
   aliasing coherent + fixes stale-frm reads. 64 physical regs (`state_fflags`
   SRAM in PhysRegFileCL), 2 write ports (float + branch cluster completions).
   Dedicated class over fold-into-int: two feq.s completing in one cycle = 4
   int writes vs WritePorts_Int=2 → silent write drop. Cost: 8th-class ripple.
2. **Implicit src+dest injection at decode** (`decode_cl._populate_d_fields`):
   flag-raising FPU opClasses (FloatAdd/Cmp/Cvt/Div/Mult/MultAcc/Sqrt — NOT
   Misc=fsgnj/fmv/fclass) + fcsr-family CSR ops (csr_num ∈ {0x001,0x002,0x003})
   get implicit source `(FFLAGS,0)` appended + implicit dest `(FFLAGS,0)` as
   dest[1]. No `decoder.isa` regen for the injection (only the fcsr-family CSR
   compute field-merge touches the .isa).
3. **Rename/free-list/ROB/checkpoint: NO new logic** — the per-class config
   lists in rename_map/free_list/rename extend to 8 classes; squash/checkpoint/
   commit loops are dest-index-generic. `allocated_new[1]` gates everything.
4. **CSRFile stays the arch store; commit writes it**: add `dest_fflags_val`
   to ROBEntry (populated by WB's wb_rob_update, mirrors dest_misc_reg_val);
   Commit fires `cmt_csr_write(tid, 0x003, val)` → CSRFile.write. Rollback is
   free (CSRFile only holds committed values).
5. **OR-accrual moves from WriteBack→CSRFile to FUPool→physical fflags dest**:
   `result_data[1] = od[fflags_src] | (flags & 0x1F)`; the D3 `bundle.fp_flags`
   → WB OR path is removed. fcsr-family CSR ops: `result_data[1] = new_csr_val`.
6. **ReadOperand**: fcsr-family ops set `inst.csr_val = operands[fflags_src]`
   (renamed) instead of `csr_read(tid, csr_num)`; other CSRs unchanged.
7. **IQ: no new cluster/code** — dependencies are flat-index-based; FPU ops
   track fflags in the float IQ, CSR ops in the branch IQ.
8. **Spec gap (STOP-gated)**: "renamable CSR/FP-status register" is undefined
   in O3_Control_Spec §2.2 / ReadOperand §1.7 / O3_Execution_Spec §4.1 →
   requires a NEW ADR + spec amendments (hard-to-reverse architectural decision).
9. **Scope**: ~16 files, ~250-300 lines. No changes to iq_cl.py, scoreboard
   methods, csr_file read/write core, checkpoint logic.
10. **Separate scopes (NOT this change)**: fadd/fdiv/fmadd flag-completeness
    (compute never sets NX), fmin Python-min-NaN semantics, det=0 flake.

**D9 GRILL CONSENSUS (2026-08-10, user-approved):**
- D9-1: dedicated `REG_CLASS_FFLAGS`; **physical fflags SRAM lives in
  CSRFileCL** with **2 read + 2 write ports** matching FP-completion bandwidth;
  both `NumPhysFFlagsRegs` (default 64) and the port count are **pymtl3
  parameters** derived from the FP FU count / WritebackWidth. Not PhysRegFileCL
  (avoids the pipeline-wide read/write port fan-out — HW cost).
- D9-2: rename the **8-bit fcsr composite** (frm|fflags), not 5-bit.
- D9-3: OR-accrual **at FUPool** (result_data[1] = od[fflags_src] | flags&0x1F);
  D3 bundle.fp_flags → WB OR removed.
- D9-4: fcsr-family CSR ops stay **non-speculative**.
- D9-5: **write ADR + amend specs** (o3_control 'fflags-renamable-register',
  O3_Control_Spec §2.2/§2.3, ReadOperand §1.7, O3_Execution_Spec §4.1).

## Round 2 — remaining 12 failures (3 analyzers complete, validated)

### R2-A — fp-arith-flags (fadd×2 exit=7, fmadd×2 exit=7, fdiv×2 exit=11)
Arithmetic FPU compute (fadd/fsub/fmul/fsqrt/fmadd) never sets IEEE flags; fsqrt
crashes on negative input (math.sqrt ValueError). Mechanism: upgrade
`f32_add/sub/mul/mulAdd` + new `f32_sqrt` in fp.py to `_FpResult(bits,flags)`
(NX = exact-rational ≠ rounded; UF = inexact ∧ |exact|<min_normal; OF = rounds-
to-Inf; NV = NaN/invalid); FMA single-fused-rounding via `_round_frac`; wire
into decoder.isa (fdiv pattern), regen. Validated: all failing cases + 100k-
random fuzz 0 mismatches. (flag-completeness, RISC-V §8.4.)

### R2-B — fp-fmin (fmin×2 exit=11)
Python `min`/`max` violates §8.4: NaN-first propagates NaN (must return the
other operand); no NV on sNaN; signed-zero wrong. Mechanism: bit-level
`f32_min`/`f64_min`/`f16_min` helpers (NaN → other operand / canonical NaN +
NV on sNaN; both-zero → fmin −0 / fmax +0; sign-magnitude order), wire into
decoder.isa, regen. Validated 22/22 Spike gold. (fminm/fmaxm Zfa = follow-up.)

### R2-C — fp-cvt (ud-fcvt exit=21, ud-fcvt_w exit=5, uf-fcvt_w/fclass ERROR)
4 bugs: (1) `'I' format` struct crash — FPU_FLOAT_TO_INT builder misses the D8
`_nan_box_fp_operand` read-side; fclass has dead crashing `bits_to_float32`.
(2) `_fp_inst_result_is_32bit` misreads fcvt dest width from the trailing `_s`
(src format, not dest) → clobbers fcvt.d.s 64-bit result. (3) fcvt.w.d missing
RV64 sign-ext, wrong negative-overflow saturation, `intrvSext` undefined,
`fcvt_l_d` `Rd=Rd` generation corruption (numSrcRegs=2/FPU_COMPARE), no flags.
(4) non-canonical NaN in float→float fcvt. Mechanism: `f_to_int_rtz` +
`float_to_bits_cvt` helpers in fp.py, rewrite 13 float→int + 6 float→float
fcvt bodies + remove `Rd=Rd` + fclass dead line in decoder.isa, fix the 2
fu_pool_cl D8-implementation defects. **All 4 tests PASS in copy.** (fcvt
rtz-only; frm support = follow-up.)

**R2 GRILL CONSENSUS (2026-08-10, user-approved):**
- No IEEE soft-float lib usable (softfloat/numpy/mpmath absent; PyPI softfloat a
  heavy C dep, wrong fit). Extend the in-repo fp.py exact-Fraction pattern
  (already in f32_div) — no new dependency.
- R2-A+B: implement together as one IEEE-helper-family mechanism (arith flags
  + fmin bit-level).
- R2-C: implement as one mechanism (helpers + decoder.isa + the 2 fu_pool_cl
  D8-defect fixes).
- A+B and C both touch fp.py + decoder.isa + regen → serialize; C
  force-re-copies canonical after A+B lands.

## D7 — Merge order

1. fp-ifc (incl. D2 fsgnj, D5 scaffolding) — unblocks 19 tests' crash.
2. fp-div (IEEE helper) — can land with fp-ifc (independent files except the
   shared `decoder.isa`/`isa_header.py` regen → serialize).
3. fp-move (CSR aliasing + PRV relocate) — prereq for D3.
4. D1 decode (fp-fcmp + fp-ldst shared) — one merged change.
5. fp-ldst LQ/SQ/TB fixes (depends on D1 being in).
6. fp-fcmp residual + D3 fflags accumulation.
Conflict pairs: decoder.isa regen (fp-ifc→fp-div), decode_cl (single change),
TB file (fp-ldst deferral + fp-move prv_key — distinct sites, both merge),
read_operand_base (fp-move only real).
