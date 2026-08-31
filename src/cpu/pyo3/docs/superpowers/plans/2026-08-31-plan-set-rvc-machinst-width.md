# Plan-set: rvc test regression — predictor indexing granularity (RVC aliasing)

Date: 2026-08-31
Author: main agent (per pyo3-debug two-phase workflow)
Status: Phase 1 ROUND 2 complete (machInst hypothesis DISPROVEN) — awaiting grill gate before Phase 2 implement

## Revision history

- **R1 (original):** mask machInst to inst_size width in fetch build_inst. Implementer
  proved it a NO-OP (all RVC field decoders read only low16) — does not fix exit 1343.
- **R2 (current, this doc):** predictor-indexing granularity. Root cause is upstream:
  the frontend BTB/predictors index/tag at 4-byte granularity (`cfg_inst_shift=2`),
  so a dead-code wrong-path `c.j` at 0x800021cc trains `BTB[set3/tag0x0087]`, and the
  live `c.nop` at 0x800021ce (same set+tag under shift=2) falsely hits → BAC emits a
  false branch FT `{start=0x800021ce, end=0x800021ce, pred_target=0x800021d2}` (not-taken
  fallthrough `end_pc+4` because trained inst_size=1) → fetch stop-and-jump to
  0x800021d2 = middle of the 4-byte `li t2,0` → reserved → IllegalInstFault → exit 0x53F.

## Cross-fix conflicts

Single problem, single implementer. No file/function collisions with other
in-flight work (all other problems merged+committed at `fd4c325b0d`).

## Problem: rv64uc-p-rvc FAIL (exit 1343 @~1319 cyc) + rv64uc-v-rvc TIMEOUT

Previously PASS@1141 (2026-08-27 sweep, 204/204). Regressed sometime after
2026-08-27; HEAD includes lrsc Revision 7 (`c0098f384b`) but no causal link.
Sharing one fault across `-p-`/`-v-`.

### Root cause (analyzer, gold-trace-first)

The fetch unit's `_extract_inst(pc)` returns the full 32-bit cache word even
when the instruction at `pc` is a 16-bit compressed (RVC) instruction. The upper
16 bits of `DynInst.machInst` then contain neighbor/next bytes. Every consumer
that reads branch/jump/CSR immediates from fixed bit positions of `machInst`
operates on wrong bits: FTQ/pre-decode branch classification (`build_inst`) and
the OoO branch FU's `req.inst.compute()` compute wrong target / `new_npc`.
This first bites at compressed control-flow TEST_CASEs (30–36): a bad `c.j`
target redirects fetch mid-instruction to an invalid encoding → unhandled
illegal-instruction → exit 1343.

### ~~Evidence~~ DISPROVEN (R1)

- Spike: `0x800021ca (0xa011) c.j pc+4 → 0x800021ce`
- CL:    `0x800021ca → committed 0x800021d2` (mid-instruction) → trap → gp=0x53f
- Diag: `[RVC_PYISA_TARGET] pc=0x800021ae machInst=0xa011a011 target=0x800021b2`
  (true c.j is low16 `0xa011`; upper16 are neighbor bytes)
- Exit decode: `0x53f = 0x1f | 0x539` (TESTNUM 31, `other_exception ori 1337`)

### Revised mechanism (R2 — functional spec, NOT code)

Restore the invariant:
> A BTB/predictor hit at a queried PC implies a branch at EXACTLY that
> 2-byte-aligned address; two distinct instruction PCs never alias solely
> because they share a 4-byte word.

**Primary** — make predictor indexing granularity instruction-size-aware:
`instShiftAmt`/`cfg_inst_shift = 1` (2-byte) when misa.C enabled, else 2 —
matching the Fetch spec's existing `minInstSize` decision (GRILL DECISION 3,
2026-08-13). Applies to the BTB and the shared index of gshare/cPred/iPred.

**Secondary (same fix family, recommended)** — record the true `inst_size` /
`branch_type` for compressed branches at training (a 2-byte `c.j` → inst_size=0,
DirectUncond), so a not-taken fallthrough of any 2-byte branch is +2 not +4; the
BTB-miss predict path must not leave inst_size=1 as the default for a 2-byte branch.

### Evidence (R2, quoted ≤10 lines)

- CL commit log: `... 0x800021ca seq=1003 → 0x800021d2 seq=1005 → # HALTED exit=1343`
- Spike gold: `0x800021ca c.j → 0x800021ce c.nop → 0x800021d0 li t2,0 → 0x800021d4 bne`
- `[RVC_BAC_BTB] scan=0x800021ce hit=True tgt=0x800022c4 isz=1` — aliased hit
- `[RVC_BTB_UPD2] pc=0x800021cc tgt=0x800022c4 type=4 uncond=False isz=1` — wrong-path
  c.j (dead code, resolves to fail) trained the entry
- `index(0x800021cc)==index(0x800021ce)==3`, `tag==0x0087` (both `>>2`) — the aliasing

### Spec-gap flag (needs grill consensus)

BPredUnit_Block_Spec §7 `instShiftAmt = 2` ("PC shift for predictor indexing,
2 for RISC-V 4-byte inst") is 4-byte-only; RVC support was added without
updating it. The Fetch spec §2.5 GRILL DECISION 3 already made minInstSize
misa.C-aware, but the predictor parameter was not reconciled. Options:
(a) misa.C-aware (1 if C, else 2) — recommended, matches minInstSize pattern;
(b) always 1 (2-byte granularity is valid for both C=0 and C=1 since all fetch
PCs are 2-byte aligned); (c) keep 2 (no fix — test stays broken).

### Hard-decision flags (minor)

- Scope of the inst_shift change: BTB-only vs all predictors (gshare/cPred/iPred
  share `cfg_inst_shift=2`).
- Whether the secondary training fix (inst_size/branch_type for compressed) is
  in-scope this round or deferred.

## Grill gate — decisions adopted (user skipped interactive grill; recommended consensus adopted)

- **Q1 inst_shift value:** **misa.C-aware 1/2** — instShiftAmt=1 when misa.C set,
  else 2. Matches Fetch spec §2.5 GRILL DECISION 3; keeps C=0 (4-byte-only) mode
  bit-identical to today (zero regression risk on the 204 `-p-` suite). Requires
  wiring misa.C into bpred_unit (currently absent) — implementer picks the
  existing codebase pattern (dynamic read like Fetch's `_read_misa_c`, or a
  reset-time config param) as a translation decision, and must report which.
- **Q2 scope:** **all predictors** — change the shared `cfg_inst_shift`
  (bpred_unit_cl.py:221) consumed by BTB + cpred (gshare/bimodal/tage) + ipred
  together, so no predictor aliases at 4-byte granularity.
- **Q3 training fix:** **include this round** — record true inst_size/branch_type
  for compressed branches at training (2-byte c.j → inst_size=0/DirectUncond) so a
  not-taken fallthrough is +2 not +4 and the miss-predict path does not default
  2-byte branches to inst_size=1.

**Fallback note (implementer may report as a translation simplification, not a
mechanism change):** if dynamic misa.C wiring into bpred_unit risks a new
interface/constraint-cycle, `cfg_inst_shift=1` unconditionally is an acceptable
in-spec simplification — all model test ISA configs have misa.C=1, so the two are
equivalent for every current test; the C=0 indexing difference is perf-only and
still correct. Report which was implemented.

### Validation set (R2)

- `rv64uc-p-rvc` exit 0 (pass); CL commit log matches Spike: `0x800021ca c.j →
  0x800021ce c.nop → 0x800021d0 li → 0x800021d4 bne`
- `rv64uc-v-rvc` completes within the 200K `-v-` cap
- Regression: `rv64ui-p-add`, `rv64ui-p-lui` (4-byte-only, mask/shift must be no-ops
  there) + BPredUnit/Fetch/BAC/FTQ block tests (inst_shift change touches fixtures).

### Spec/ADR ref (R2)

Restores BPredUnit_Block_Spec §7 `instShiftAmt` reconciled with Fetch_Block_Spec
§2.5 GRILL DECISION 3 (minInstSize misa.C-aware); relies on Fetch §3.3 uniform
stop-and-jump (fetch is blameless — it faithfully follows the FTQ). **Spec-gap
flagged** (instShiftAmt not updated for RVC) — resolved via grill below.