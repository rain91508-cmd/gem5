# ADR 0036 (o3_execute): flw NaN-Boxing at the Load-Result Boundary

## Status: Implemented (2026-08-10)

## Motivation

`rv64uf-p-ldst` / `rv64ud-p-ldst` require RISC-V NaN-boxing semantics for
32-bit float loads. No spec/ADR stated the load-width/NaN-boxing behavior of
`flw` on a FLEN=64 register file. The block spec was silent; the plan-set
(D6) directed adopting the RISC-V standard + Spike gold (`flw f1` with payload
`0x40000000` → register `0xffffffff40000000`) and recording it as an ADR at the
LQ load-result boundary.

## Decision

`LQCoreCL._finalize_load_data` applies the RISC-V unpriv §NaN-boxing rule
(FLEN=64): a 32-bit float load (`size==4` with a FLOAT destination) writes the
loaded low 32 bits and ORs the high 32 bits with `0xFFFFFFFF00000000`. This is
the load side of the NaN-box convention; the register-read side (a 32-bit FP
read of a 64-bit reg whose high 32 ≠ `0xffffffff` → canonical qNaN) is
recorded in [ADR 0038](0038-fp-csr-aliasing-and-prv-key.md) (D8) and mirrored
at the FUPool operand boundary.

**Amendment (2026-11-23, P10 Zfh h-boxing):** the rule is width-generalized —
a 16-bit float load (`flh`, `size==2` with a FLOAT destination) writes the
loaded low 16 bits and ORs the high 48 bits with `0xFFFFFFFFFFFF0000`
(RISC-V unpriv FLEN=64 Zfh NaN-boxing; Spike gold `flh → 0xffffffffffff_xxxx`).
Same boundary, same mechanism; read-side mirror width-generalized in ADR 0038
D8. Ref: plan-set 2026-11-23-plan-set-ci-run-44614833754-zfh-hbox.md.

## Why

- RISC-V unpriv spec (FLEN=64): 32-bit float values in 64-bit registers are
  NaN-boxed as `0xffffffff_xxxxxxxx`.
- Spike gold confirms: `flw f1 → 0xffffffff40000000`.
- Without it, a subsequent 32-bit FP read would see a non-canonical high 32
  and (per D8) collapse the value to canonical qNaN — wrong data.

## Alternatives considered

- **No NaN-box at load, rely on canonical-qNaN collapse downstream** —
  rejected: a legitimately-loaded 32-bit value must survive, not collapse.
- **Unbox at read** (the D8 mirror) — adopted for the register-read side, but
  the load side must still produce the NaN-boxed form so the value is correct
  as stored and as forwarded.

## Spec impact

None (the block spec was silent). This ADR is the record. Related: ADR 0038
(FP-CSR aliasing + PRV key), D8 register-read NaN-box (FUPool).
