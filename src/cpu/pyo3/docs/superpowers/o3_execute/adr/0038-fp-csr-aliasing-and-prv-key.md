# ADR 0038 (o3_execute): FP-CSR Aliasing (fcsr/fflags/frm) and MISCREG_PRV Key Relocation

## Status: Implemented (2026-08-10, extended by D9 2026-08-10)

## Motivation

`rv64uf-p-move` failed (exit=7, test_num 3 = `frcsr a0`, expecting `0x34`)
because `CSRFileCL` had NO FP-CSR field semantics: `fcsr`/`fflags`/`frm`
(0x001/0x002/0x003) were stored/read as opaque values with no width masking
and no aliasing. Additionally, a **keyspace collision**: `MISCREG_PRV` lived
at dict key `1`, which is ALSO the FP CSR `fflags` (0x001) — reading the
privilege mode and reading fflags collided.

## Decision

1. **Aliased composite (RISC-V unpriv §11.5):** `fflags(0x001)`, `frm(0x002)`,
   `fcsr(0x003)` are three views of ONE 8-bit FP status register
   (`fcsr = frm[7:5] | fflags[4:0]`). Canonical storage at key `0x003`
   (`_state_csr[tid][0x003]`). Reads apply the width mask; writes field-merge
   into the composite (`csr_file_cl.py`).
2. **Keyspace de-collision:** `MISCREG_PRV` relocated to `MISCREG_PRV_KEY =
   0x80000001` — a value that can never be a standard CSR number (CSR space is
   12-bit; 0x80000001 is out of range). All consumers updated:
   `read_operand_base_cl.py` (2 privilege-read sites) and the trap-handler
   testbench. Key 3 is freed for fcsr (mepc uses the standard 0x341).
3. **Single pending slot preserved** (ADR 0011).

## D9 extension (2026-08-10)

With fflags as a renamable register class (ADR 0007, D9), the aliasing is
augmented: the **physical fflags SRAM** (`_state_fflags[phys_idx]`, 64 entries
× 8-bit composite) lives in CSRFileCL with 2R+2W ports; the architectural
(committed) value remains at `_state_csr[tid][0x003]`, written by Commit's
`cmt_csr_write` at retire. The decode-time implicit (FFLAGS,0) src+dest
injection (ADR 0007 step 1) means fcsr-family CSR ops read the renamed
physical value at ReadOperand, not the architectural CSR (see ReadOperand spec
§1.7 amendment). The 8-bit composite keeps the fcsr/fflags/frm aliasing
coherent and fixes stale-frm reads (D9-2).

## Why

- RISC-V unpriv §11.5 defines the three CSRs as views of one register; an
  opaque store/read breaks `frcsr`/`fscsr`/`fsflags` semantics.
- The key-1 collision is a latent mis-read of the privilege mode whenever
  `fflags` was accessed.
- Relocating PRV out of the 12-bit CSR space is clean and low-cost (3
  consumers).

## Alternatives considered

- **Separate storage keys for fflags/frm/fcsr with field merge on read** —
  rejected: the aliased-composite-at-0x003 form is simpler and matches the
  D9 physical-fflags SRAM (which stores the composite).

## Spec impact

ReadOperand §1.7 + O3_Execution §4.1 amended for the D9 fcsr-family path (ADR
0007 D9-5). Related: ADR 0036 (flw NaN-box), ADR 0037 (IEEE-754 helpers).

## D8 amendment (2026-11-23, P10 Zfh h-boxing)

D8's register-read NaN-box unbox is width-generalized: a 16-bit (Zfh) FP read
of a 64-bit reg whose upper 48 bits ≠ `0xffffffffffff` yields the canonical
h-NaN `0x7E00` (Spike `defaultNaNF16UI`), mirroring the 32-bit rule; the write
side (FUPool result packaging + ADR 0036 load boundary) is width-generalized
the same way. Ref: plan-set
2026-11-23-plan-set-ci-run-44614833754-zfh-hbox.md.
