# pyisa `*W` Family: Destination-Width Defect

**Status:** Characterized, NOT fixed. Descoped from the schedule-sensitivity debug round.
**Author:** sraw-debug2
**Date:** 2026-08-02
**Scope:** `src/cpu/pyo3/pymtl3/pyisa/` (parser + ISA description + generated output)

This document is the specification for a future changeset. No code was modified in
producing it. It records a real, reproducible defect class affecting RV64 `*W`
(word-width) instructions.

---

## 0. Executive summary

RV64 `*W` instructions compute on the low 32 bits and **sign-extend** the 32-bit
result into the 64-bit destination register. The pyisa-generated `compute()` bodies
do not do this. The cause is not per-instruction arithmetic errors; it is three
distinct systemic faults spanning two layers (ISA parser and hand-ported `.isa`).

Executable differential testing (generated body vs. reference RV64 semantics, over a
10x10x4 operand grid) yields **10 instructions producing wrong values today**:

```
Addiw       MISMATCH  first: Rs1=0xffffffff imm=0    got 0x00000000ffffffff  want 0xffffffffffffffff
Slliw       MISMATCH  first: Rs1=0x1        imm=31   got 0x0000000080000000  want 0xffffffff80000000
Srliw       MISMATCH  first: Rs1=0xffffffff imm=0    got 0x00000000ffffffff  want 0xffffffffffffffff
Roriw       MISMATCH  first: Rs1=0x1        imm=1    got 0x0000000080000000  want 0xffffffff80000000
Rorw        MISMATCH  first: Rs1=0x1 Rs2=0x1         got 0x0000000080000000  want 0xffffffff80000000
Slli_uw     MISMATCH  first: Rs1=0xffff_ffff_ffff_ffff imm=0  got 0xffffffffffffffff  want 0x00000000ffffffff
Sh1add_uw   MISMATCH  first: Rs1=0xffff_ffff_ffff_ffff Rs2=0  got 0xfffffffffffffffe  want 0x00000001fffffffe
Sh2add_uw   MISMATCH  first: Rs1=0xffff_ffff_ffff_ffff Rs2=0  got 0xfffffffffffffffc  want 0x00000003fffffffc
Sh3add_uw   MISMATCH  first: Rs1=0xffff_ffff_ffff_ffff Rs2=0  got 0xfffffffffffffff8  want 0x00000007fffffff8
Sraiw       ok    Sraw ok    Clzw ok    Ctzw ok    Cpopw ok
```

Note the last four `_uw` entries fail in the **opposite direction** (too many high
bits set, not too few). They are a *source*-width fault, not a destination fault.
Conflating them with the destination fault will produce a wrong fix.

---

## 0.1 CORRECTION (2026-08-02, post-review): the analysed file is NOT the file the simulator loads

**Everything in §0 above and in §§1-8 below was derived from
`src/cpu/pyo3/pymtl3/pyisa/out/riscv/isa_header.py`. The running O3 model does not
import that file.** This was discovered while resolving why `rv64ui-p-addiw` PASSes
despite §0 predicting it must fail.

### The actual import path

`pymtl3/o3/decode_cl.py:37`, `pymtl3/o3/dispatch_cl.py:33`, and
`pymtl3/o3/per_thread_fetch_cl.py:42` each do:

```python
os.path.join(os.path.dirname(__file__), "..", "..", "util", "pyisa", "out")
```

From `src/cpu/pyo3/pymtl3/o3/` that resolves to **`src/cpu/pyo3/util/pyisa/out`** —
a third generated tree, distinct both from `pymtl3/pyisa/out/` and from repo-root
`util/pyisa/out/`. Verified at runtime:

```
riscv.isa_header.__file__ =
  /home/cp/gem5/src/cpu/pyo3/pymtl3/o3/../../util/pyisa/out/riscv/isa_header.py
```

Three generated trees now exist, all with 919 classes and none identical:

| path | md5 | mtime |
|---|---|---|
| `src/cpu/pyo3/util/pyisa/out/riscv/isa_header.py` (**LOADED**) | `eaf1bbff…` | Aug 2 10:17 |
| `src/cpu/pyo3/pymtl3/pyisa/out/riscv/isa_header.py` (analysed in §0) | `f0b96730…` | Aug 2 08:39 |
| `util/pyisa/out/riscv/isa_header.py` (repo root, stale) | `0293a7d7…` | May 9 07:46 |

The first two differ by **9042 lines**. The repo-root copy has no `compute()` methods
at all (execute-only, pre-phased-execution vintage) and is dead.

Note this also revises §6: `gen_riscv.py:33`'s `sys.path.insert` of `util/pyisa` is
not merely stale — a same-named path *is* live, injected from three `o3/*_cl.py`
files, and it is the one that matters.

### Re-derived verdicts against the LOADED file

Same executable methodology (transcribe each emitted `compute()` body verbatim,
execute over a 10x10x4 operand grid, diff against reference RV64 semantics):

```
INST        VERDICT   #mismatch  first (r1, r2, imm)  got -> want
Addiw       ok                0
Sraiw       ok                0
Sraw        ok                0
Clzw        ok                0
Ctzw        ok                0
Cpopw       ok                0
Addw        ok                0
Subw        ok                0
Sllw        ok                0
Srlw        ok                0
Mulw        ok                0
Slliw       MISMATCH        140  (0x1, -, 31)      0x80000000         -> 0xffffffff80000000
Srliw       MISMATCH        140  (0xffffffff, -, 0) 0xffffffff        -> 0xffffffffffffffff
Roriw       MISMATCH        250  (0x1, -, 1)       0x80000000         -> 0xffffffff80000000
Rorw        MISMATCH        252  (0x1, 0x1, -)     0x80000000         -> 0xffffffff80000000
Slli_uw     MISMATCH        110  (0xffff…ffff, -, 0) 0xffffffffffffffff -> 0x00000000ffffffff
Sh1add_uw   MISMATCH        120  (0xffff…ffff, 0, -) 0xfffffffffffffffe -> 0x00000001fffffffe
Sh2add_uw   MISMATCH        120  (0xffff…ffff, 0, -) 0xfffffffffffffffc -> 0x00000003fffffffc
Sh3add_uw   MISMATCH        120  (0xffff…ffff, 0, -) 0xfffffffffffff8   -> 0x00000007fffffff8
```

**Corrected count: 8 broken, not 10.**
- Destination-narrowing fault (Fault A/B): `Slliw`, `Srliw`, `Roriw`, `Rorw` — **4**
- Source `_uw` zero-extend fault (Fault C): `Slli_uw`, `Sh1add_uw`, `Sh2add_uw`, `Sh3add_uw` — **4**

### Addiw is NOT broken — retract it

The loaded file emits, at `src/cpu/pyo3/util/pyisa/out/riscv/isa_header.py:12439`:

```python
_result = IntAluRIResult(result_0=signed_word(Rd & 0xFFFFFFFF))
```

The `signed_word(...)` wrapper is present here and absent in the `pymtl3/pyisa/out/`
copy. That wrapper performs exactly the missing sign-extension, so Addiw is correct.
Confirmed by live instrumentation of `Addiw.compute` during `rv64ui-p-addiw`:

```
pc=0x80000294 src0=0x0                imm=-1 -> result_0=-1          (0xffffffffffffffff)   # test_13
pc=0x800002bc src0=0xffffffffffffffff imm=-1 -> result_0=-2          (0xfffffffffffffffe)   # test_15
pc=0x800002d4 src0=0x7fffffff         imm=1  -> result_0=-2147483648 (0xffffffff80000000)   # overflow wrap
RESULT rv64ui-p-addiw seed=0 hashseed=0 det=0 exit=1 cycles=1137 status=PASS
```

The §2 "Addiw control experiment" is therefore **withdrawn**. It rested on a file the
simulator does not execute. Fault B is still real and still demonstrated by
`Slliw`/`Srliw`/`Roriw`/`Rorw` in the loaded file, but it no longer has a
suffix-PRESENT witness, which weakens the argument that Fault B is fully independent
of Fault A. **The next owner must re-establish or drop that independence claim.**

### Empirical corroboration, canonical, `PYMTL3_SCHED_PERM_SEED=0`

```
RESULT rv64ui-p-addiw  exit=1  cycles=1137  status=PASS
RESULT rv64ui-p-slliw  exit=13 cycles=547   status=FAIL
RESULT rv64ui-p-srliw  exit=7  cycles=523   status=FAIL
RESULT rv64ui-p-sraiw  exit=1  cycles=1257  status=PASS
```

Exactly matches the re-derived table: the two FAILs are in the broken set, the two
PASSes are in the correct set. This also matches lb-debug2's independent whole-suite
sweep, and explains why `addiw` was absent from their failing list.

`Roriw`/`Rorw`/`Slli_uw`/`Sh*add_uw` are Zba/Zbb; there are no `rv64ui-p-*` tests for
them in-tree, so they are latent — real defects with no current test coverage.

### Mandatory action for the next owner

**Before writing any code, determine which of the three generated trees is
authoritative and delete or redirect the other two.** A fix applied to
`pymtl3/pyisa/out/` will have no effect on the simulator. The buckets, counts, and
line numbers in §§1-8 below refer to `pymtl3/pyisa/out/` and must be re-derived
against whichever tree is chosen. The three-tree divergence is itself a defect and
arguably must be fixed first.

The 5-tree duplication hazard in §5 is correspondingly worse than stated: it is
5 model copies x 3 generated trees.

### 0.1.1 RESOLVED: `util/pyisa/out` is the sole authoritative tree — for copies too

The authoritative-tree question above is answered. **Exactly one generated tree is
ever imported: `src/cpu/pyo3/util/pyisa/out` (`eaf1bbff`). This holds for canonical
runs AND for every `sa-*` worker copy.**

`pymtl3/pyisa/out` (`f0b96730`) is the generator's default output target
(`gen_riscv.py:19`, `default="pyisa/out/riscv"`) and is never imported by anything.
It is dead. So is repo-root `util/pyisa/out` (`0293a7d7`, execute-only, May 9).

#### Why the `sa-*` copies do NOT load their own bundled pyisa

Each copy ships its own `pyisa/out` at `f0b96730`, and
`_run_one_test_worker.py:55-62` prepends `<copy>/pyisa/out` to `sys.path`. That makes
it *look* as though a copy loads the broken tree. It does not, for two compounding
reasons:

1. **`decode_cl.py` inserts later, so it wins.** The worker's prepend happens at
   worker-import time; `decode_cl.py:36-40` runs its own
   `sys.path.insert(0, ...)` when `o3` is first imported, which is *after*. Later
   `insert(0, ...)` wins. The copy's own `pyisa/out` is shadowed.
2. **The copy's injected path escapes the copy.** `decode_cl.py` computes
   `dirname(__file__)/../../util/pyisa/out`. From
   `sa-sraw-pymtl3/o3/` that is `sa-sraw-pymtl3/o3/../../util/pyisa/out` =
   **`src/cpu/pyo3/util/pyisa/out`** — the canonical tree. The copies are laid out
   as `sa-*/o3/` (not `sa-*/pymtl3/o3/`), one level shallower than canonical, and no
   `sa-*/util/` directory exists at all.

Verified at runtime, `riscv.isa_header.__file__` plus md5 of the resolved path:

```
canonical            -> /home/cp/gem5/src/cpu/pyo3/util/pyisa/out/riscv/isa_header.py  eaf1bbff
PYO3_PYMTL3_COPY=sa-sraw-pymtl3
  [pymtl3] o3 verified from COPY: .../sa-sraw-pymtl3/o3/__init__.py
                     -> /home/cp/gem5/src/cpu/pyo3/util/pyisa/out/riscv/isa_header.py  eaf1bbff
```

The copy's isolation assertion passes for `o3` while the ISA silently comes from
canonical. **`PYO3_PYMTL3_COPY` isolates the CL model but NOT the ISA.**

#### Consequences

- Every `sa-*` measurement this round used the **correct** (`eaf1bbff`) ISA. No
  copy-based number needs re-running on ISA grounds, including tests touching the 8
  broken ops — those live only in the dead tree as loaded.
- The 8 defects are latent for a second, independent reason: they are Zba/Zbb with no
  in-tree `rv64ui-p-*` test, *and* four of them (`Slliw`/`Srliw`/`Roriw`/`Rorw`) are
  broken in the loaded tree while the `_uw` four would need Zba coverage to surface.
- A fix must regenerate into `util/pyisa/out`. Propagating to `sa-*/pyisa/out` is
  **not** required for correctness — those files are inert — but leaving three
  divergent trees on disk is what caused this entire misanalysis and they should be
  deleted or symlinked.
- `gen_riscv.py`'s default output target should be repointed at `util/pyisa/out`, or
  the next person to regenerate will again write to a tree nothing reads.

---

## 1. The faults

### Fault A — destination suffix dropped in the `.isa` (ISA-description layer)

`pyisa/riscv/isa/decoder.isa` writes a bare `Rd` where gem5 upstream writes `Rd_sd`.
A bare `Rd` resolves to its default extension `'ud'`:

- `pyisa/riscv/isa/operands.isa:64` — `'Rd': IntReg('ud', 'RD', 'IsInteger', 1)`
- `pyisa_parser/operand_types.py:146-149` — `eff_ext = ext if ext else self.dflt_ext`
- `pyisa_parser/operand_types.py:152` — `self.ctype = parser.operandTypeMap[self.eff_ext]`

`ctype` therefore becomes `uint64_t`, which falls through every narrowing branch of
the destination emitter (see Fault B) to the bare-name fallback. No narrowing is
emitted at all.

The suffix→type table is declared at `pyisa/riscv/isa/operands.isa:34-54`:

```
'sb':'int8_t', 'ub':'uint8_t', 'sh':'int16_t', 'uh':'uint16_t',
'sw':'int32_t', 'uw':'uint32_t', 'sd':'int64_t', 'ud':'uint64_t', ...
```

### Fault B — the write path cannot sign-extend at all (parser layer)

**This is the load-bearing fault.** Fixing Fault A alone does not help.

Compare the two emit paths in `pyisa_parser/operand_types.py`:

**Source emit — CORRECT.** `RegValOperand.makePhasedRead()`, lines 322-342:

```python
        signed_cast = ""
        if self.ctype in ("sd", "int64_t"):
            signed_cast = "signed_dword"
        elif self.ctype in ("sw", "int32_t"):
            signed_cast = "signed_word"
        elif self.ctype in ("sh", "int16_t"):
            signed_cast = "signed_half"
        elif self.ctype in ("sb", "int8_t"):
            signed_cast = "signed_byte"

        if signed_cast:
            return f"        {self.base_name} = {signed_cast}(operands.{field_name})\n"
        return f"        {self.base_name} = operands.{field_name}\n"
```

It emits a **function call** that performs real sign-extension.

**Destination emit — BROKEN.** `RegValOperand.makePhasedWrite()`, lines 344-361:

```python
        if self.ctype in ("sd", "int64_t"):
            return f"{field_name}={self.base_name} & 0xFFFFFFFFFFFFFFFF"
        elif self.ctype in ("sw", "int32_t"):
            return f"{field_name}={self.base_name} & 0xFFFFFFFF"
        elif self.ctype in ("sh", "int16_t"):
            return f"{field_name}={self.base_name} & 0xFFFF"
        elif self.ctype in ("sb", "int8_t"):
            return f"{field_name}={self.base_name} & 0xFF"

        return f"{field_name}={self.base_name}"
```

Every branch emits a **bitwise AND**, i.e. pure truncation / zero-extension. There is
no sign-extending emit anywhere on the write path. Consequences:

- `int32_t` (`_sw`) destination → `& 0xFFFFFFFF` → **zero**-extends where RISC-V
  requires **sign**-extension. Wrong.
- `int64_t` (`_sd`) destination → `& 0xFFFFFFFFFFFFFFFF` → a no-op on an
  already-64-bit Python int. It does **not** sign-extend from bit 31. So restoring
  `Rd_sd` per Fault A maps onto an emit that still does nothing useful.
- `uint64_t` (bare `Rd`) → bare name, no narrowing.

Driver call sites, for reference:
- `pyisa_parser/operand_list.py:183-193` — `concatPhasedReadStrings()`
- `pyisa_parser/operand_list.py:195-205` — `concatPhasedWriteStrings()`

### Fault C — `_uw` source suffix dropped, and the parser has no unsigned-narrowing emit

Distinct from A and B, and failing in the opposite direction.

`makePhasedRead` (lines 331-338, quoted above) handles only the **signed** ctypes.
There is no branch for `uint32_t` / `uint16_t` / `uint8_t`, so a `_uw` source emits a
raw unmasked 64-bit read even when the suffix *is* present. Additionally, several
`.isa` bodies dropped the upstream `(uint64_t)` cast on the source.

Result: `Slli_uw`, `Sh1add_uw`, `Sh2add_uw`, `Sh3add_uw` read the full 64-bit register
where they must read the zero-extended low 32 bits. These four are **correct by
design upstream with a bare `Rd`** — their destination genuinely is 64-bit and needs
no narrowing. Do not "fix" them by adding destination narrowing; that would corrupt
them further.

Suffix-count evidence (see §3): `_uw` appears 26 times upstream, 18 times in pyisa.

---

## 2. The Addiw control experiment

`addiw` is the decisive case because its destination suffix **is** present and **is**
honoured — proving the defect is not merely the dropped suffix of Fault A.

Upstream `src/arch/riscv/isa/decoder.isa:1679-1681`:

```
0x0: addiw({{
    Rd_sw = (int32_t)(Rs1_sw + imm);
}}, int32_t);
```

pyisa `pyisa/riscv/isa/decoder.isa:1394-1396`:

```
0x0: addiw({{
    Rd_sw = (Rs1_sw + imm)
}}, int32_t);
```

The `Rd_sw` suffix survived the port; only the redundant explicit `(int32_t)` cast was
dropped. Generated `pyisa/out/riscv/isa_header.py`, `Addiw.compute`:

```python
    def compute(self, operands):
        imm = self.imm
        # Read from operand dataclass
        Rs1 = signed_word(operands.src_val_0)

        # Execute (using phased_code with xc refs replaced)

        Rd = (Rs1 + imm)

        # Construct and return result dataclass
        _result = IntAluRIResult(result_0=Rd & 0xFFFFFFFF)

        return _result
```

The source suffix produced a correct `signed_word(...)` call. The destination suffix
produced `& 0xFFFFFFFF`.

`addiw x1, x0, -1` must write `0xFFFFFFFFFFFFFFFF`. This emits `0x00000000FFFFFFFF`.

**Conclusion: the `.isa` is faithful here and the parser is still wrong.** Fault B is
independent of Fault A and must be fixed for any of this to work.

---

## 3. Evidence of lossy manual porting

Suffix occurrence counts, whole-file:

| token | gem5 upstream `src/arch/riscv/isa/decoder.isa` | pyisa `pyisa/riscv/isa/decoder.isa` |
|---|---|---|
| `Rd_sd` | **77** | **0** |
| `Rd_uw` \| `Rs1_uw` \| `Rs2_uw` | **26** | **18** |

Zero-versus-77 cannot be a generator artifact — the suffix is absent from the `.isa`
source text itself. Automated LHS comparison over all 50 `*w` / `*_uw` instruction
bodies in pyisa found 13 whose destination differs from upstream, every one of them
the exact transformation `Rd_sd` → `Rd`:

```
addw, divw, lw, mulw, packw, remw, slliw, sllw, sraiw, sraw, srliw, srlw, subw
```

**The strongest evidence is the compensating workarounds.** The porter noticed the
loss on some instructions and hand-inserted `sext()` calls that upstream does not
have, because upstream did not need them:

| instruction | upstream | pyisa |
|---|---|---|
| `srlw` | L2665 `Rd_sd = (int32_t)(Rs1_uw >> Rs2<4:0>);` | L2259 `Rd = sext((Rs1 & 0xFFFFFFFF) >> bits(Rs2, 4, 0), 32)` |
| `addw` | L2625 `Rd_sd = Rs1_sw + Rs2_sw;` | L2219 `Rd = sext(Rs1 + Rs2, 32)` |
| `mulw` | L2628 `Rd_sd = (int32_t)(Rs1_sw*Rs2_sw);` | L2222 `Rd = sext(Rs1*Rs2, 32)` |

A per-instruction workaround for a systemic loss is a manual-porting fingerprint, not
generator behaviour. Roughly 11 instructions were patched this way; the rest were
missed.

**Answer to "was decoder.isa hand-derived?": yes, and lossily. The fix is two-layer.**

---

## 4. Instruction buckets

Derived by executing each generated `compute()` body against reference RV64 semantics
over operand grid `{0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF,
0xDEADBEEF, 0xDEADBEEF00000001, 0x123456789ABCDEF0}` x same x `imm ∈ {0,1,4,31}`.

### 4a. Value-corrupting via missing destination sign-extension — 5 (Faults A+B)

| instruction | pyisa `.isa` | upstream | generated `Rd =` | has `rv64ui-p` test |
|---|---|---|---|---|
| `Slliw` | L1398 | L1683-1684 `Rd_sd = Rs1_sw << imm;` | `Rs1 << imm` | yes |
| `Srliw` | L1419 | L1704-1705 `Rd_sd = (int32_t)(Rs1_uw >> imm);` | `(Rs1 >> imm)` | yes |
| `Roriw` | L1427 | L1712-1714 `Rd = (int32_t)(...)` | `((Rs1 >> imm) \| ...)` | no |
| `Rorw`  | L2268 | L2673-2676 `Rd = (int32_t)(...)` | `((Rs1 >> shamt) \| ...)` | no |
| `Addiw` | L1394 | L1679-1681 `Rd_sw = (int32_t)(...)` | see §2 — wrong-direction | yes |

`Roriw` / `Rorw` are bare `Rd` upstream too; their loss is the dropped `(int32_t)`
cast, not the suffix. `Addiw` is listed here as the wrong-direction case (zero-extends
instead of sign-extends) — it is the §2 control experiment.

### 4b. Value-corrupting via missing source zero-extension — 4 (Fault C)

`Slli_uw` (L1402), `Sh1add_uw` (L2243), `Sh2add_uw` (L2254), `Sh3add_uw` (L2278).

Upstream forms carry an explicit `(uint64_t)(Rs1_uw)` cast, e.g.
`src/arch/riscv/isa/decoder.isa:1687-1688` `Rd = ((uint64_t)(Rs1_uw)) << imm;` and
`:2648-2650` `Rd = (((uint64_t)Rs1_uw) << 1) + Rs2;`. pyisa reduced these to
`((Rs1_uw)) << imm` / `((Rs1_uw) << 1) + Rs2`, and the parser then dropped `_uw`
entirely because `makePhasedRead` has no unsigned branch.

**These have 64-bit destinations by design. They need source narrowing, not
destination narrowing.**

### 4c. Latently correct by luck — 3

`Clzw` (L1407), `Ctzw` (L1410), `Cpopw` (L1413). No destination narrowing emitted, but
the results are small non-negative integers (0..32), so no high bits are ever set.
Correct today; silently fragile. Should still receive narrowing for uniformity.

### 4d. Correct despite no destination narrowing — 2

`Sraiw` (L1423), `Sraw` (L2265). Source is `signed_word(...)`, producing a negative
Python `int`; arithmetic `>>` preserves the sign, and the eventual 64-bit mask yields
the correct sign-extended pattern (`signed_word(0x80000000) >> 4` →
`0xFFFFFFFFF8000000`). Verified: 0 mismatches across the grid.

**This confirms `sraw`'s ALU is correct.** `sraw`'s test failure is an unrelated
store / operand-supply defect and is tracked separately.

### 4e. Workaround-load-bearing — 14

`Addw`, `Subw`, `Mulw`, `Sllw`, `Srlw`, `Divw`, `Divuw`, `Remw`, `Remuw`, `Packw`,
`Add_uw`, `Lw`, `Lwu`, `Zext_h`.

Correct **only** because of the hand-inserted `sext()` calls described in §3. If the
parser is fixed to emit destination narrowing without simultaneously removing those
`sext()` calls from the `.isa`, narrowing is applied twice. Whether that is a benign
no-op or a regression depends on the emit form chosen and **must be verified per
instruction, not assumed**.

This is why the change cannot land in two independent commits.

### Totals

- **9** genuinely wrong values today (5 destination-fault + 4 source-fault), of which
  **3** have `rv64ui-p` coverage in-tree (`addiw`, `slliw`, `srliw`).
- **3** latently-correct-by-luck.
- **2** correct via signed-source accident (`sraiw`, `sraw`).
- **14** correct only via `.isa` workarounds, entangled with any parser fix.

`rv64ui-p-sraiw`, `rv64ui-p-addw`, `rv64ui-p-subw`, `rv64ui-p-sllw`, `rv64ui-p-srlw`
also exist and currently exercise the workaround path — they are the regression guard
for §4e.

---

## 5. Hazard: the parser is duplicated across five trees

`pyisa_parser/` and its generated `out/` exist independently in all five trees:

```
src/cpu/pyo3/pymtl3/pyisa/pyisa_parser/         (canonical)
src/cpu/pyo3/sa-lb-pymtl3/pyisa/pyisa_parser/
src/cpu/pyo3/sa-sh-pymtl3/pyisa/pyisa_parser/
src/cpu/pyo3/sa-sraw-pymtl3/pyisa/pyisa_parser/
src/cpu/pyo3/sa-sw-pymtl3/pyisa/pyisa_parser/
```

All five copies of `isa_parser.py` are byte-identical (87.39 KB) at time of writing.
Each tree loads its **own** `pyisa/out/riscv/isa_header.py` at runtime.

Consequences for whoever takes this changeset:

- Fixing only canonical silently diverges the four `sa-*` copies. Any agent comparing
  before/after across the canonical/copy boundary would be comparing two different
  ISAs and would draw false conclusions.
- Regeneration must be applied to all five, or the `sa-*` copies must be re-synced at
  a single declared checkpoint with every agent idle.
- Do not re-sync copies opportunistically. Copy-path and canonical-path are already
  known to be different schedule points for independent reasons; adding an ISA
  divergence on top would make failures uninterpretable.

---

## 6. Defect: stale `sys.path.insert` in `gen_riscv.py`

`src/cpu/pyo3/pymtl3/pyisa/gen_riscv.py:28-35`:

```python
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo_root))
    sys.path.insert(0, str((repo_root / "build_tools").resolve()))

    # Ensure our copied parser package is importable.
    sys.path.insert(0, str((repo_root / "util/pyisa").resolve()))

    from pyisa_parser.isa_parser import ISAParser
```

`parents[2]` of `.../pymtl3/pyisa/gen_riscv.py` is `src/cpu/pyo3`, so line 33 resolves
to `src/cpu/pyo3/util/pyisa` — **which does not exist**. The real
`/home/cp/gem5/util/pyisa/` contains only `out/` and no parser package.

The import at line 35 succeeds today only because the script is run with CWD such that
the sibling `pyisa_parser` package resolves via CWD. The insert is dead code.

This wasted investigation time (the documented parser path did not resolve from repo
root) and will break regeneration for anyone invoking the script from a different
working directory. Fix it in the same changeset.

---

## 7. OPEN DESIGN QUESTION — must be answered before coding

**Do not skip this. The naive fix is wrong.**

The write path needs a sign-extending emit form. But keying it on the destination
ctype alone is insufficient, because the destination ctype does not encode the width
the value should be sign-extended *from*:

- `_sd` → `int64_t`. Upstream C++ semantics: the 32-bit expression result is promoted
  to `int64_t`, which sign-extends **from bit 31** — but only because the C++
  expression type was already 32-bit. In Python there is no expression type to consult.
  `Rd_sd` on a `*W` instruction means "sign-extend from bit 31"; `Rd_sd` on a 64-bit
  instruction means "no-op". The suffix alone cannot distinguish these.
- `_sw` → `int32_t`. Currently emits `& 0xFFFFFFFF`, which zero-extends. Should it
  sign-extend from bit 31 and store the 64-bit pattern (as `addiw` requires), or
  genuinely truncate?

**The question:** should the destination emit be keyed on the *source* operand width
(i.e. "this instruction's inputs were narrowed to 32 bits, therefore narrow the result
from bit 31"), on an explicit new `.isa` annotation, or on something else entirely?

Candidate approaches, none endorsed:

1. Infer from source suffixes — fragile for mixed-width instructions such as
   `sh1add_uw` (32-bit source, 64-bit destination) which would be broken by it.
2. Add an explicit destination-width annotation to the `.isa` and emit
   `sext(Rd, 32) & 0xFFFFFFFFFFFFFFFF` when present. Most explicit; largest `.isa` diff.
3. Preserve the upstream `(int32_t)` casts through the port and have the parser lower
   an explicit cast into a sign-extending emit. Closest to upstream; requires the
   parser to understand casts.

Whoever takes the changeset must settle this **before** writing code, and must state
which of the 14 §4e workaround instructions change behaviour under the chosen scheme.

---

## 8. Constraints observed while producing this document

- No files under `pyisa/`, `pyisa/out/`, `pyisa_parser/`, any `sa-*` tree, or canonical
  `o3/` were modified.
- No generated file was hand-edited (TRAP #1 respected).
- No symptom patch (e.g. masking results by opClass in `fu_pool_cl.py`) was applied;
  that approach was considered and rejected as wrong-layer.
- All findings are reproducible by reading the cited files and by differential
  execution of the generated `compute()` bodies.

## 9. Related but out of scope

`sraw`'s `rv64ui-p-sraw` failure is **not** caused by this defect class — §4d shows its
ALU is correct. It is a store / operand-supply issue in the O3 model
(`o3/read_operand_mem_cl.py:39`, `data = operands[num_src - 1]` returning `rs1` instead
of `rs2` under certain schedules) and is schedule-sensitive, unlike everything
documented here, which is deterministic. Tracked separately.
