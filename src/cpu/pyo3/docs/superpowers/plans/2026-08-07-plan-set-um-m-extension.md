# Plan-set — rv64um / M-extension support (Problem 8)

Date: 2026-08-07
Status: **GRILLED + AUTHORIZED (2026-08-07)** — Q0: Approve WITH CHANGES (regen-drift investigation required — COMPLETE, see §Regen resolution); Q1: div-by-zero filed as NON-BLOCKING doc note; Q2: B→A merge order APPROVED but REVISED (both clusters now share ONE regen — see §Plan revision round 1).

## Regen resolution (analyzer-c-regen, 2026-08-07) — drift cause + safe procedure
- **Drift cause:** checked-in `isa_header.py` = `gen_riscv.py` output reformatted by pre-commit hooks `pyupgrade --py38-plus → isort --sp pyproject.toml → black --config pyproject.toml`. Raw regen + hooks = byte-identical (md5-equal). Zero semantic diff (919 class ASTs identical). Sources (parser/gen/main.isa) unchanged since f65434c9a5.
- **Correct runtime path:** `pymtl3/pyisa/out/riscv/` — GIT-TRACKED, the ONLY runtime-loaded canonical location. `src/cpu/pyo3/pyisa/out/riscv/` is UNTRACKED+EMPTY (false target, never written by correct invocations — `gen_riscv.py --out` is CWD-relative; must pass explicit `--out`). Repo-root `/home/cp/gem5/util/pyisa/out/riscv/` is a STALE tracked legacy (2026-05-09, not on any sys.path) — do not touch. `src/cpu/pyo3/util/pyisa/` empty.
- **Regen safety:** 2026-08-02 "RR-bypass race" is SUPERSEDED by f65434c9a5 (2026-08-03 W-ext sext fix = the real model fix). Fresh raw regen passes rv64ui-p-add/addi/sub/sraw/sllw/lw at PERM_SEED 0-3.
- **Safe regen procedure (ONE shared regen, after ALL source edits merged into canonical):**
```
cd /home/cp/gem5/src/cpu/pyo3
python3 pymtl3/pyisa/gen_riscv.py --isa pymtl3/pyisa/riscv/isa/main.isa --out /tmp/regen_m/riscv
pyupgrade --py38-plus /tmp/regen_m/riscv/isa_header.py
isort --sp pyproject.toml /tmp/regen_m/riscv/isa_header.py
black --config pyproject.toml /tmp/regen_m/riscv/isa_header.py
cp /tmp/regen_m/riscv/isa_header.py pymtl3/pyisa/out/riscv/isa_header.py
find pymtl3/pyisa/out -name __pycache__ -type d -exec rm -rf {} +
```
- **Source edit points (confirmed in-tree):** `runtime.py` (Cluster B div/rem L751/774; Cluster A mulh/mulhu/mulhsu near L795); `isa_parser.py` L1055-1092 hardcoded import list (add mulh, mulhu, mulhsu after div, divu, rem, remu); `decoder.isa` L2252-2289 (divw/remw sext 64→32; divuw/remuw fix malformed sext).
- **Post-regen validation set:** rv64ui-p-add addi sub sraw sllw lw sltiu + all 13 rv64um-p-*; sweep PERM_SEED 0-9.

## Cross-fix conflict summary

Both fixes touch `src/cpu/pyo3/pymtl3/pyisa/riscv/runtime.py`:
- **Cluster A** ADDs new functions `mulh/mulhu/mulhsu` (inserted near existing `div/divu/rem/remu`, ~line 795).
- **Cluster B** MODIFIES existing functions `div()` (line 751) and `rem()` (line 774).

**Conflict type:** same-file, disjoint-function → NO line-level conflict. Merge order: apply both, any order. The only shared-file risk is a regen (Cluster A regenerates `out/riscv/isa_header.py` via `gen_riscv.py`; Cluster B does NOT regenerate). Cluster A's regen must happen AFTER both runtime.py changes are in canonical (the generated file imports the helpers at module load, so missing helpers → import-time NameError). Recommended merge order: **Cluster B first (no regen), then Cluster A (add helpers + regen)**.

## Cluster A — `mulh mulhsu mulhu divuw remuw` (5 ERROR tests)

### Root cause (two distinct bugs)
- **Bug 1 (mulh/mulhsu/mulhu):** `NameError: name 'mulh' is not defined` raised in generated `Mulh.compute()` (`pyisa/out/riscv/isa_header.py:18394`), called from `o3/fu_pool_cl.py:586`. The helpers `mulh/mulhu/mulhsu` do NOT exist in `pyisa/riscv/runtime.py` (which defines only `div/divu/rem/remu` at lines 751-794). The generated `isa_header.py` import block is produced from a **hardcoded list** in `isa_parser.py` (~lines 1055-1092) that imports `div, divu, rem, remu` but NOT `mulh/mulhu/mulhsu`. `decoder.isa` source bodies (`{{ Rd = mulh(Rs1, Rs2) }}`) are correct.
- **Bug 2 (divuw/remuw):** `TypeError: sext() missing 1 required positional argument: 'width'` raised at `isa_header.py:20889` (Divuw.compute). Generated body is `Rd = sext(divu(Rs1, Rs2, 32))` — malformed 1-arg `sext()` call. SOURCE bug in `decoder.isa` lines 2266-2268 and 2287-2289: `sext(divu(Rs1, Rs2, 32))` / `sext(remu(Rs1, Rs2, 32))` missing the `, 32` width arg. `divu/remu` exist and ARE imported.

### Evidence
```
File ".../o3/fu_pool_cl.py", line 586, in method
    result = req.inst.compute(operands)
File ".../pyisa/out/riscv/isa_header.py", line 18394, in compute
    Rd = mulh(Rs1, Rs2)
NameError: name 'mulh' is not defined
```
All 5 reproduced via `pyo3_run_one.py rv64um-p-{mulh,mulhsu,mulhu,divuw,remuw}` (EXC + status=ERROR). Baseline confirmed: `mul/mulw/divu/remu` PASS, `rv64ui-p-add` PASS.

### Affected source files (NOT generated out/)
1. `pyisa/riscv/runtime.py` — ADD `mulh`, `mulhu`, `mulhsu` helpers (next to div/divu/rem/remu).
2. `pyisa/pyisa_parser/isa_parser.py` (~line 1070-1071) — ADD `mulh, mulhu, mulhsu` to the hardcoded M-extension import list.
3. `pyisa/riscv/isa/decoder.isa` (lines 2266-2268, 2287-2289) — fix divuw/remuw bodies: `sext(divu(Rs1, Rs2, 32), 32)` and `sext(remu(Rs1, Rs2, 32), 32)`.
4. Regeneration REQUIRED: `python3 pyisa/gen_riscv.py` rewrites `out/riscv/isa_header.py`. Do NOT hand-edit generated output (Trap #1). Load path verified at runtime: `<copy>/pyisa/out/riscv/isa_header.py`. NO `util/pyisa` deploy copy exists on this Linux checkout (canonical `util/pyisa` is empty) — nothing to sync.

### Proposed mechanism (functional spec)
Add RISC-V-correct upper-half multiply helpers to `runtime.py`, matching Spike gold traces (all three verified against generated gold):
- `mulh(a,b) = (signed64(a) * signed64(b)) >> 64 & mask64`
- `mulhu(a,b) = (unsigned64(a) * unsigned64(b)) >> 64 & mask64`
- `mulhsu(a,b) = (signed64(a) * unsigned64(b)) >> 64 & mask64`

For divuw/remuw: fix `decoder.isa` `sext(...)` calls by adding the `, 32` width arg. `divu/remu(a,b,32)` already produce the correct 32-bit value; only the wrapper is broken.

Rationale: runtime.py is the established pattern for M-extension helpers (div/divu/rem/remu already live there, imported via the same hardcoded list); minimal-change and matches gem5/Spike. Alternative (inline expressions in decoder.isa) would diverge from the existing div/divu pattern and is unnecessary.

### Repro + validation set
```
export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-um-clusterA-mulh-pymtl3
python3 tools/sched_bisect/pyo3_run_one.py rv64um-p-mulh --max-cycles 20000   # + mulhsu mulhu divuw remuw
```
Must pass after fix: 5 cluster-A tests (ERROR→PASS). Must keep passing: `mul mulw divu remu`, `rv64ui-p-add` (and full rv64ui-p-* where feasible).

### Spec/ADR refs + flags
- `docs/superpowers/pyisa_Execute_Adaptation/adr/0001-per-category-dataclass-extension.md`, `0002-pyisa-scope-boundary.md` — value semantics belong in pyisa runtime. Consistent, no gap.
- No spec gap flagged. The `decoder.isa` sext bug is a source typo, not a spec gap.

## Cluster B — `div divw rem remw` (4 FAIL exit=7)

### Root cause
`pyisa/riscv/runtime.py` `div()` uses Python floor division (`a // b`) and `rem()` uses floor-based `%`. RISC-V signed division/remainder TRUNCATE TOWARD ZERO. For negative operands results differ: `div(-20,6)` → model `-4` vs RISC-V `-3`; `rem(-20,6)` → model `4` vs RISC-V `-2`; `rem(20,-6)` → model `-4` vs RISC-V `2`. **NOT** a decode/FU-routing bug: decode legality + IntDivOp/INT_ALU_RR routing proven correct by `divu`/`remu` passing (identical opClass). **exit=7 is NOT an illegal-inst trap** — it is the harness test-failure encoding `(test_num << 1) | 1` = test_num 3 = the first negative-operand case in ALL four tests.

### Evidence
```
core 0: 0x800001b4 seq=512
core 0: 0 0x800001b4 x14 0xfffffffffffffffc  (a4=P193)   <- div(-20,6) = -4  WRONG
core 0: 0x800001b8 seq=513
core 0: 0 0x800001b8 x7 0xfffffffffffffffd  (t2=P194)    <- expected -3
core 0: 0x800001bc seq=514                                <- bne taken -> fail
...
core 0: 0 0x800002ac x3 0x0000000000000007  (gp=P230)    <- tohost = (3<<1)|1 = 7
# HALTED cyc=517 exit=7
```
Spike gold trace PASSES (tohost=1). Bug is definitively in the CL model's compute semantics.

### Affected files
- `pymtl3/pyisa/riscv/runtime.py` → `div(a,b)` (line 751) and `rem(a,b)` (line 774). ONLY these two. Fixing them fixes divw/remw too (generated `compute()` does `signed_word()` → `div()`/`rem()` → `sext()`).
- NOT implicated (verified): decode_cl.py, dispatch_cl.py, fu_pool_cl.py `_build_operands`, decoder.py decode_opClass.
- `runtime.py` is a SOURCE file — no pyisa regen required.

### Proposed mechanism (functional spec)
Restore RISC-V truncation invariant `a = q*b + r` with `q = trunc(a/b)` (toward zero) and `r` carrying the sign of the dividend:
- `div(a,b)`: keep special cases `b==0 → -1`, `(a==INT64_MIN and b==-1) → a`; else `q = abs(a)//abs(b)`; negate if `(a<0) != (b<0)`.
- `rem(a,b)`: keep special cases `b==0 → a`, `(a==INT64_MIN and b==-1) → 0`; else compute truncating `q` and return `a - q*b`.

### Repro + validation set
```
export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-um-clusterB-div-pymtl3
python3 tools/sched_bisect/pyo3_run_one.py rv64um-p-div --max-cycles 20000   # + divw rem remw
```
Must pass after fix: `rv64um-p-div divw rem remw` (exit=1). Must keep passing: `rv64um-p-divu remu mul mulw`. Regression neighbors: `rv64ui-p-add`, `rv64ui-p-sub`. Sweep `PYMTL3_SCHED_PERM_SEED=0..9` for schedule-independence (Trap #13 discipline).

### PLAN REVISION round 1 (2026-08-07) — divw overflow gap, IN-SPEC EXTENSION (analyzer-b-div re-dispatch)
Implementer-b-div reported a plan gap: div/rem/remw/divu/remu/mul/mulw PASS but **divw FAILS exit=15** = test_num 7 = `divw(INT32_MIN, -1)`. Root cause (verified): `div()` only special-cases INT64_MIN/-1; for a=-2^31,b=-1 it returns +2^31 (0x80000000), and generated `Divw.compute` does `sext(div(Rs1,Rs2), 64)` which sign-extends from bit 63 (no wrap) → WRONG (0x0000000080000000); RISC-V DIVW wraps the 32-bit quotient → 0xFFFFFFFF80000000.
**REVISED MECHANISM (authorized in-spec extension):** change the two W-variant bodies in `decoder.isa` to sext-from-32 (matches existing `addw/subw/sllw` convention, hardware-faithful):
- divw (lines 2252-2254): `Rd = sext(div(Rs1_sw, Rs2_sw), 32)`
- remw (lines 2280-2282): `Rd = sext(rem(Rs1_sw, Rs2_sw), 32)`
`sext(x,32)` masks+sign-extends (wraps 2^31 → -2^31). remw currently passes only because |rem|<2^31 makes sext(x,64) identity; change for spec-fidelity + uniformity (identical behavior). NO width-param Option B needed; NO INT32_MIN special-case in div() (Option C rejected — breaks RV64 div semantics).
**Cluster A OVERLAP (verified):** divuw/remuw bodies are in the SAME decoder.isa section (2266-2268, 2287-2289) with the SAME fix pattern (`sext(divu(Rs1,Rs2,32), 32)`). All FOUR W-variants become `sext(<helper>(...), 32)` — ONE shared regen pass. **REVISES merge-order assumption "Cluster B no regen"** (was plan line 12/76): Cluster B now also touches decoder.isa + regen. Regen must run ONCE after BOTH runtime.py changes (div/rem truncation + mulh/mulhu/mulhsu) AND all decoder.isa W-variant edits are in canonical, and is GATED on analyzer-c-regen's drift report.

### Spec/ADR refs + flags
- **FLAG (spec conflict):** `docs/block_spec_cl/FUPool_Block_Spec.md` lines 83/84/95/270/305/326 list "divide-by-zero" as an operand-dependent fault detected by `compute()` and forwarded via `fault_detect`/`fault_type`. RISC-V defines div-by-zero as NON-trapping (returns -1 / dividend). The model currently matches RISC-V (no fault raised) — if an implementer follows the spec literally, div-by-zero would trap incorrectly. Spec text is a mis-statement carried from ADR 0012/0002. **Recommendation:** correct the spec to exclude div-by-zero from `fault_detect`, or document that div-by-zero is architecturally silent. Non-blocking for this fix (the model already behaves correctly); do as a doc note.
- `docs/superpowers/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md` (Accepted) — div/rem value semantics are source-operand-dependent, belong in pyisa runtime. No gap.
- **FLAG (status.md correction):** `docs/status.md` described Cluster B as "FAIL exit=7 illegal-inst trap" and hypothesized decode legality / FUPool routing. DISPROVEN — no illegal instruction is raised; exit=7 is the harness test-failure encoding, and the model's trap execution is the harness's own ecall after the fail path, handled correctly. Fix the status.md wording when merging.

## Merge order
1. Cluster B (runtime.py div/rem — no regen).
2. Cluster A (runtime.py add mulh/mulhu/mulhsu + isa_parser.py import list + decoder.isa sext fix + regen gen_riscv.py).
3. Post-merge: verify all 13 rv64um tests + rv64ui-p-* on canonical; then PERM_SEED sweep 0-9.

## Grill decisions needed from user
1. Approve Cluster A mechanism (runtime.py helpers + hardcoded import list + decoder.isa sext fix + regen). [RECOMMEND: APPROVE]
2. Approve Cluster B mechanism (truncation-toward-zero div/rem in runtime.py). [RECOMMEND: APPROVE]
3. Spec-doc note: FUPool_Block_Spec div-by-zero fault language → correct to "architecturally silent". [RECOMMEND: file as doc note, non-blocking]
4. Merge order B→A as above. [RECOMMEND: APPROVE]
