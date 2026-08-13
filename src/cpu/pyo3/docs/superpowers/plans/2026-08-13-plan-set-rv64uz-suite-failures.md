# 2026-08-13 Plan-set: rv64uz suite failures — 27 failing + 1 TIMEOUT of 63

**Scope:** All remaining `rv64u*-p-*` Z-suite tests. Baseline sweep (deterministic
PYMTL3_SEED=0): **36 PASS / 13 FAIL (wrong result) / 13 ERROR (exception) /
1 TIMEOUT (ziccid)**. The 13 ERRORs + 13 FAILs group into 5 independent root
causes, all in **pyisa** (`.isa` templates / codegen / fp.py) — **not the OoO
pipeline** — plus 1 architectural SMC-coherence gap (ziccid).

**Cross-fix conflicts (READ FIRST — resolutions from grill gate 2026-08-13):**
- **Conflict A — the unsigned-operand-truncation generator gap** hit by
  `zba-uw` (Bug A), `zbb64-fail` (mech 1), `zbkb-pack` (root cause).
  **GRILL DECISION 1: FIX THE GENERATOR** (add `unsigned_word/half/byte` masks
  in `makeRead`/`makePhasedRead` + helpers in `runtime.py`). Single generic fix
  covers all `_ub/_uh/_uw/_ud` sites; packh/packw need NO template change.
- **Conflict B — `rol`/`ror` share the SAME precedence typo** in `decoder.isa`.
  **GRILL DECISION 2: zbb64-fail OWNS the precedence fix for BOTH rol and ror
  plus ror's missing sext-width; z-codegen skips ror entirely** and fixes the
  other 11 bodies. Single regen.
- **Conflict C — shared `decoder.isa` + `isa_header.py` regen.** All `.isa`
  template fixes + the generator fix require ONE regeneration + ONE canonical
  sync to `util/pyisa/out/riscv`. Problems merge in fixed order; regen runs last.

**GRILL DECISIONS (2026-08-13, user-approved):**
1. Conflict A → **Fix the generator** (unsigned-width masks in makeRead/
   makePhasedRead + helpers). Resolves zba-uw Bug A + zbb64-fail mech 1 +
   zbkb-pack root cause.
2. Conflict B → **zbb64-fail owns rol/ror precedence** + ror sext-width;
   z-codegen skips ror.
3. Problem 5 (zfh) → **Mechanism A: fix `float16_to_bits()` RNE** (single
   converter), not the `_ieee_round` route.
4. Problem 6 (ziccid) → **IMPLEMENT SMC coherence** (store-to-fetch
   invalidation + fence.i fetch-barrier + icache-flush wiring), NOT defer.
   Recorded as ADR 0011 (`o3_core/adr/0011-smc-store-to-fetch-coherence.md`).

**PLAN-GAP REVISION 1 (2026-08-13, pyisa-zfix implementer):**
Faithful `makePhasedRead` mask of ALL widths (incl. `ud`) regressed 3
previously-passing tests: `rv64um-p-div`/`-rem` (M-overflow guard needs signed
INT64_MIN) + `rv64uf-p-fcvt` (fcvt.s.l needs signed Rs1_ud). The OoO phys
regfile stores signed ints; the signed-int contract is load-bearing for div/
rem/fcvt templates. Controlled experiment: `ud` is the ONLY problematic width;
`uw/uh/ub` regress nothing. **USER-APPROVED REVISION (Option A):** mask
`uw/uh/ub` in `makePhasedRead` (NOT `ud`); add template-level
`clz64(Rs1 & 0xFFFFFFFFFFFFFFFF)` / `cpop64(...)` fixes for clz/cpop
(mirroring the srl pattern). `zext_h`/`ror` pass without the ud mask.

**PLAN-GAP REVISION 2 (2026-08-13, pyisa-zfix implementer, user-approved Option A):**
`maxu`/`minu` (ud-typed templates) regressed under Revision 1 — they consume
the ud mask for their unsigned comparison (`max(0,-1)` → 0, expected
`0xffffffffffffffff`). **USER-APPROVED:** extend the same template-level
masking pattern to maxu/minu:
`rvSext(max(Rs1 & 0xFFFFFFFFFFFFFFFF, Rs2 & 0xFFFFFFFFFFFFFFFF))` (minu analog
with min()). Completes 24/24 fix-targets.

## Problem 1: z-codegen — 13 compute() exceptions (ERROR)

**Symptom:** 13 tests crash with exceptions in generated `isa_header.py`
`compute()` bodies during FUPool execution.

**Root cause:** Zbb/Zbs/Zbkb bodies in `decoder.isa` ported from gem5 C++ with
translation errors, copied verbatim by codegen into both `execute()` and
`compute()`: `sext(x)` missing mandatory `width` arg (ror/rori, bset/bclr/binv
+ immediate variants), nonexistent `maxrvSext`/`minrvSext` (max/min; maxu/minu
actually throw the sext-width TypeError), `pack` spurious 4th `bits()` arg + C++
integer `/` becoming Python float division.

**Mechanism (recommended):** fix the 13 `.isa` template bodies only (Trap #1).
Codegen does not mangle; runtime must NOT gain `maxrvSext`/`minrvSext` (would
mask the port error, diverge from gem5 canonical). Regenerate via copy-aware
`gen_riscv.py` (honors PYO3_PYMTL3_COPY).
- max L2178, min L2120 → `rvSext(max/min(Rs1_sd,Rs2_sd))`
- maxu L2202, minu L2153 → `rvSext(max/min(Rs1,Rs2))`
- ror L2163, rori L1330 → `rvSext(...)` + precedence fix (see Conflict B)
- bset/bclr/binv + bseti/bclri/binvi → `sext(x)` → `rvSext(x)`
- pack L2114-2117 → `rvSext`, `bits(x,hi,lo)` (drop `,64`), `xlen//2`

**Validation:** 13 ERRORs → PASS; rv64ui 47/47; passing zbb siblings stay green.

**Flags:** (1) status.md "codegen bug" phrasing imprecise — it's a pyisa-source
translation bug; (2) RV64-centric fix (`rvSext` xlen=64) consistent with port.

## Problem 2: zba-uw — 5 `_uw` wrong results

**Symptom:** `add_uw`, `sh1add_uw`, `sh2add_uw`, `sh3add_uw`, `slli_uw` FAIL
(exit=13/15). Non-`_uw` variants PASS.

**Root cause — TWO bugs (both pyisa):**
- **Bug A (generator):** `makeRead`/`makePhasedRead` drop unsigned-operand
  truncation (`Rs1_uw` reads full 64-bit, C++ would zext32).
- **Bug B (template):** `add_uw` uses `sext(Rs1_uw + Rs2, 32)` — RISC-V ADD.UW
  is full-width (zero-extends only rs1 source, never truncates sum).

**Mechanism (recommended, ties to Conflict A):**
- Bug A: add `unsigned_word/half/byte` helpers to `runtime.py`; extend
  `makeRead` AND `makePhasedRead` to wrap `uw/uh/ub` reads. Generic fix.
- Bug B: `add_uw` template → `Rd = Rs1_uw + Rs2`.

**Validation:** 5 `_uw` PASS + `sh1add/sh2add/sh3add` regression.

## Problem 3: zbb64-fail — 4 Zbb 64-bit wrong results

**Symptom:** `clz`, `cpop`, `zext_h`, `rol` FAIL (exit=11/11/11/7); W-variants
(clzw/cpopw/rolw/rorw/roriw) PASS.

**Root cause:** SAME generator gap as Problem 2 Bug A — `makePhasedRead` drops
unsigned-width masks for `ud/uw/uh/ub`; CL passes raw negative Python ints when
bit 63 set. PLUS the rol/ror precedence typo (Conflict B). Clz compute
`clz64(Rs1)` gets `-0x8000` instead of `0xffffffffffff8000`; zext_h decodes as
Packw (packw with rs2=0) whose `_uh` masks dropped; rol keeps low bits.

**Mechanism (recommended):** (1) same generator fix as Problem 2 Bug A
(Conflict A — ONE generator fix covers both); (2) parenthesize rol/ror
mask-then-shift `((Rs1 & 0xFFFFFFFFFFFFFFFF) >> …)` + add ror's `, 64` to
`sext`; (3) regen.

**Validation:** clz/cpop/zext_h/rol PASS + W-variants + andn/orn/xnor regression.

**Flags:** CL Phase-A operand read must preserve the FL `get_int_reg`
unsigned-64 contract — spec-gap candidate worth a one-line ADR note under
`superpowers/pyisa_Execute_Adaptation/`.

## Problem 4: zbkb-pack — packh/packw wrong results

**Symptom:** `packh`, `packw` FAIL (exit=5). (64-bit `pack` crashes with the
`bits()` TypeError — that's Problem 1, not here.)

**Root cause:** SAME generator gap (unsigned `_ub`/`_uh` truncation dropped) —
`packh` emits `(Rs2 << 8) | Rs1` vs spec `((Rs2 & 0xFF) << 8) | (Rs1 & 0xFF)`;
`packw` similar with `_uh`.

**Mechanism (GRILL DECISION 1: generator fix, NOT the template option):** The
`makeRead`/`makePhasedRead` unsigned-width-mask fix (Problem 2 Bug A) covers
packh/packw's `_ub`/`_uh` operands automatically. **No template change needed
for packh/packw.** (The analyzer's template-only mechanism is superseded.)

**Validation:** packh/packw PASS + rv64uzbb/uzba/uzbs/uzbkx/uzbc/uzicond
regression + the W-ext tests the precedent touched (srlw/sraw/rorw/rolw).

## Problem 5: zfh-half — fadd/fdiv 1-ULP-low wrong results

**Symptom:** `fadd`, `fdiv` FAIL (exit=7/5). Other 9 Zfh PASS.

**Root cause:** `float16_to_bits()` in `pyisa/riscv/fp.py` (L1626-1651)
converts host-double → f16 by TRUNCATING the low 13 mantissa bits instead of
RNE. fmadd passes because `_fma_bits` uses the correct exact-Fraction
`_ieee_round` path.

**Mechanism — HARD DECISION (grill):**
- **A (recommended):** fix `float16_to_bits()` to be correctly rounded (RNE
  ties-to-even) — single point, minimal, restores ADR 0037's "single RNE
  rounding step" + F4.2 "host double exact for f16" invariant.
- **B:** route f16 arithmetic through the existing exact-Fraction `_ieee_round`
  (like `_fma_bits`) — more ADR-0037-strict, more invasive (touches
  `_arith2_bits`/`_f16_div_bits`).

**Validation:** fadd/fdiv PASS + 9 passing Zfh regression (RNE is a no-op for
exactly-representable values) + optionally rv64uf/ud.

**Flags (secondary, separate track):** CL executes `csrwi mnstatus, 8` without
trapping; Spike (no Smstateen) traps illegal_instruction. Pre-existing, benign
for all 11 Zfh tests (shared preamble), but a real model-vs-Spike divergence.

## Problem 6: ziccid-timeout — SMC coherence gap (NOT a CSR test)

**Symptom:** `rv64uziccid-p-ziccid` TIMEOUT (infinite loop, pegs CPU).

**Root cause — MISDIAGNOSIS CORRECTED:** The test is a **self-modifying-code
(SMC) eventuality test**, not a CSR read. It stores a new instruction into its
own code and spins waiting for fetch to observe it. The model has **no
store-to-fetch coherence**: fetch buffer invalidated only on mispredict/trap
squash, never on store or `fence.i` (a NOP in FUPool). Stale instruction served
forever → a0 stays 0 → infinite loop. No CSR 0xCC0 exists; test never reads a
CSR. A `0x00000000` word also causes a compressed-misalignment cascade.

**Mechanism (GRILL DECISION 4: IMPLEMENT — user chose B over defer):**
1. Invalidate the per-thread fetch buffer line on any committed store to that
   line (conservative: any store → invalidate all fetch/merge buffers).
2. Make `fence.i` a full fetch-barrier (invalidate all fetch/merge buffers).
3. Wire the icache-flush interface from commit/LSQ to fetch
   (`ICache_Block_Spec` §3.8 flush interface, currently unused).
Recorded as **ADR 0011** (`o3_core/adr/0011-smc-store-to-fetch-coherence.md`).

**Validation:** test terminates exit=1 + rv64ui-p-add + rv64mi-p-csr + full
rv64ui-p-* regression. This is the LAST problem to merge (fetch-critical-path
change).

## Recommended merge order (per Conflict C + grill decisions)

1. **Problem 2 (zba-uw) + Problem 3 (zbb64-fail) generator fix** — the
   `makeRead`/`makePhasedRead` unsigned-width masks + `runtime.py` helpers
   (GRILL DECISION 1). Also fixes Problem 4 (packh/packw) with no template
   change.
2. **Problem 3 (zbb64-fail) rol/ror precedence** — parenthesize mask-then-shift
   for BOTH rol and ror + ror's `, 64` sext-width (GRILL DECISION 2).
3. **Problem 1 (z-codegen)** — the 11 remaining `.isa` template bodies (max/
   min/maxu/minu/bset/bclr/binv + imm variants, pack's bits/xlen) — SKIPS ror.
4. **Single regen** via copy-aware `gen_riscv.py`; sync `pymtl3/pyisa/out/riscv`
   → `util/pyisa/out/riscv`.
5. **Problem 5 (zfh-half)** — `float16_to_bits()` RNE in `fp.py` (independent
   file, any order; GRILL DECISION 3).
6. **Problem 6 (ziccid SMC)** — implement store-to-fetch coherence
   (GRILL DECISION 4 + ADR 0011). LAST — fetch-critical-path change.
