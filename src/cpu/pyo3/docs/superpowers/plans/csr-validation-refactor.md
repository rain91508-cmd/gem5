# Refactor CSR Legality Check: Use pyisa's `validate_csr_access` Instead of Parallel Whitelist

## Context

The CSR trap fix (already merged to canonical) added a `_LEGAL_CSR_NUMBERS` frozenset whitelist in `phase_executor.py`'s `_extract_csr()` to catch unimplemented CSR accesses (e.g., `mnstatus` 0x744 / Smrnmi). This violates **Trap #5** ("Don't add a parallel mechanism when an existing one already works"): pyisa's `riscv_isa.py` already has `_CSR_INFO` + `validate_csr_access()` for exactly this purpose.

The refactor replaces the parallel whitelist with the existing mechanism, called dynamically from the FUPool using `inst.priv_mode` (read from CSRFileCL at execute time). This gives us:
- Single source of truth for CSR legality (`_CSR_INFO`)
- Dynamic privilege checking (not just existence)
- No duplicated CSR knowledge

## Files to Modify

| File | Change |
|------|--------|
| `pyisa/riscv/riscv_isa.py` | Expand `_CSR_INFO`, add classmethod `validate_csr_access_for_prv`, flip unknown-CSR policy to reject |
| `pyisa/riscv/phase_executor.py` | Remove `_LEGAL_CSR_NUMBERS` whitelist; simplify `_extract_csr` to just propagate |
| `o3/fu_pool_cl.py` | Add CSR legality check between `compute()` and `extract_results()` |
| `o3/read_operand_base_cl.py` | Set `inst.priv_mode` for CSR category (currently only SYSTEM_PRIV) |
| `docs/block_spec_cl/FUPool_Block_Spec.md` | Update §2.4 with CSR legality check note |

All paths under `/home/cp/gem5/src/cpu/pyo3/pymtl3/` (canonical only — do NOT edit `sa-*-pymtl3/` copies).

## Step 1 — Expand `_CSR_INFO` in `riscv_isa.py` (line 185-215)

Merge the `_LEGAL_CSR_NUMBERS` contents into `_CSR_INFO` with proper metadata `(min_priv, read_only, rv32_only, rv64_only, virtual)`. Use dict comprehensions for ranges:

```python
# Add after existing entries (line 214), before the closing }
# Machine read-only ID registers (PRV_M, read-only)
CSR_MVENDORID:  (3, True, False, False, False),   # 0xf11
CSR_MARCHID:    (3, True, False, False, False),   # 0xf12
CSR_MIMPID:     (3, True, False, False, False),   # 0xf13
CSR_MHARTID:    (3, True, False, False, False),   # 0xf14
CSR_MCONFIGPTR: (3, True, False, False, False),   # 0xf15
# mcountinhibit
CSR_MCOUNTINHIBIT: (3, False, False, False, False),  # 0x320
# PMP config (0x3a0-0x3a3) + address (0x3b0-0x3bf)
**{addr: (3, False, False, False, False) for addr in range(0x3a0, 0x3a4)},
**{addr: (3, False, False, False, False) for addr in range(0x3b0, 0x3c0)},
# Performance counters (0xc00-0xc1f = mcycle/mtime/minstret/mhpmcounter3-31)
**{addr: (3, False, False, False, False) for addr in range(0xc00, 0xc20)},
# Perf counter high halves (0xc20-0xc3f — RV32-only, but allow in RV64 for backward-compat)
**{addr: (3, False, False, False, False) for addr in range(0xc20, 0xc40)},
# mhpmevent3-31 (0x323-0x33f)
**{addr: (3, False, False, False, False) for addr in range(0x323, 0x340)},
```

Also add CSR number constants (near line 53-79) for the named CSRs:
```python
CSR_MVENDORID = 0xf11
CSR_MARCHID = 0xf12
CSR_MIMPID = 0xf13
CSR_MHARTID = 0xf14
CSR_MCONFIGPTR = 0xf15
CSR_MCOUNTINHIBIT = 0x320
CSR_MCYCLE = 0xc00
CSR_MTIME = 0xc01
CSR_MINSTRET = 0xc02
```

## Step 2 — Add `FAULT_TYPE_ILLEGAL_INSTRUCTION` class constant in `riscv_isa.py`

Near the privilege constants (line 24-30):
```python
FAULT_TYPE_ILLEGAL_INSTRUCTION = 2  # mcause code for illegal instruction
```

## Step 3 — Refactor `validate_csr_access` in `riscv_isa.py` (line 217-254)

Add a **classmethod** that takes `current_prv` as a parameter (no ISA instance needed) and returns a **3-tuple** `(success, error_message, min_priv)`. **Flip the unknown-CSR policy to reject.**

```python
@classmethod
def validate_csr_access_for_prv(cls, csr, is_write, current_prv, rv_type=1):
    """Validate CSR access for a given privilege level (no instance needed).

    Returns (success, error_message, min_priv).
    Unknown CSRs are REJECTED (matches Spike --isa=rv64gc).
    """
    if csr not in cls._CSR_INFO:
        return (False, f"CSR 0x{csr:03x} not implemented", None)
    min_priv, read_only, rv32_only, rv64_only, virtual = cls._CSR_INFO[csr]
    if current_prv < min_priv:
        return (False, f"CSR 0x{csr:03x} requires privilege {min_priv}", min_priv)
    if is_write and read_only:
        return (False, f"CSR 0x{csr:03x} is read-only", min_priv)
    if rv32_only and rv_type != cls.RV32:
        return (False, f"CSR 0x{csr:03x} is RV32-only", min_priv)
    if rv64_only and rv_type != cls.RV64:
        return (False, f"CSR 0x{csr:03x} is RV64-only", min_priv)
    return (True, None, min_priv)
```

Keep the instance method as a thin wrapper:
```python
def validate_csr_access(self, csr, is_write):
    current_prv = self._csrs.get(self.MISCREG_PRV, self.PRV_M)
    return self.validate_csr_access_for_prv(csr, is_write, current_prv, self.rv_type)
```

## Step 4 — Update `read_csr_validated` / `write_csr_validated` callers (line 256-286)

Change 2-tuple unpacking to 3-tuple (drop `min_priv`):
```python
success, error, _min_priv = self.validate_csr_access(csr, is_write=False)
# ... and similarly for write_csr_validated
```

These are the **only two callers** (verified by grep). Both are in `riscv_isa.py`. They're used by `runtime.py:1198,1202` (the `xc.read_csr`/`xc.write_csr` path), which is **never called in the O3 pipeline** (FUPool bypasses `xc.read_csr`).

## Step 5 — Set `inst.priv_mode` for CSR category in `read_operand_base_cl.py` (line 255-264)

Add one line to the existing CSR branch:
```python
if inst is not None and getattr(inst, "category", "") == "CSR":
    if s.csr_read.method is not None:
        _tid = getattr(inst, "tid", 0)
        raw_mach = (...)
        _csr_num = (raw_mach >> 20) & 0xFFF
        inst.csr_val = s.csr_read(_tid, _csr_num)
        inst.priv_mode = s.csr_read(_tid, 1)  # ADD THIS LINE
```

This adds one CSRFile read per CSR instruction (MISCREG_PRV=1), same pattern as the SYSTEM_PRIV branch at line 243.

## Step 6 — Add CSR legality check in `fu_pool_cl.py` (between line 568 and 573)

**6a. Import** `RiscvISA` at module level (near line 46):
```python
from pyisa.riscv.riscv_isa import RiscvISA
```

**6b. Inject check** between `result = req.inst.compute(operands)` and `extracted = _extract_results(category, result)`:

```python
result = req.inst.compute(operands)

# CSR legality check (FUPool §2.4 / Commit §3.6): use pyisa's existing
# validate_csr_access mechanism instead of a parallel whitelist (Trap #5).
# is_write=False because the model sets csr_write_valid=True for ALL CSR
# instructions (even CSRR reads); passing is_write=True would false-trap
# on reads of read-only CSRs (mhartid, misa).
category = getattr(req.inst, "category", None)
if category == "CSR" or (category and category.startswith("CSR_")):
    _csr_num = getattr(req.inst, "csr_num", 0) or getattr(result, "csr_num", 0)
    _priv = getattr(req.inst, "priv_mode", RiscvISA.PRV_M)
    _ok, _err, _min_priv = RiscvISA.validate_csr_access_for_prv(
        _csr_num, is_write=False, current_prv=_priv, rv_type=RiscvISA.RV64
    )
    if not _ok:
        result.fault_detect = True
        result.fault_type = RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION

# Extract results (existing code)
if _extract_results is not None:
    extracted = _extract_results(category, result)
```

**Note**: `result` is a mutable `CsrResult` dataclass (no `frozen=True`), so mutation works. `inst.csr_num` is set by `compute()` (isa_header.py:52165: `self.csr_num = bits(self.machInst, 31, 20)`).

## Step 7 — Remove `_LEGAL_CSR_NUMBERS` whitelist from `phase_executor.py`

- Delete `_LEGAL_CSR_NUMBERS` frozenset (line 1025-1058) and comment block (line 1006-1024)
- Delete `_FAULT_TYPE_ILLEGAL_INSTRUCTION` module constant (line 1062) — now on `RiscvISA`
- Simplify `_extract_csr` (line 1065-1091) to just propagate:

```python
def _extract_csr(result):
    # CSR legality (unimplemented CSRs, privilege violations) is checked in
    # the FUPool dispatch via RiscvISA.validate_csr_access_for_prv — see
    # fu_pool_cl.py and FUPool_Block_Spec.md §2.4. The fault flags are set
    # on the CsrResult before this extractor runs; we just propagate them.
    return ExtractedResult(
        dest_vals=[result.result_0],
        new_csr_val=result.new_csr_val,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )
```

**Ordering constraint**: Step 6 MUST land before Step 7, otherwise the `mnstatus` trap regresses.

## Step 8 — Update `FUPool_Block_Spec.md` §2.4

Add a note that CSR legality is checked via `RiscvISA.validate_csr_access_for_prv` in the FUPool dispatch (after compute, before extract), using `inst.priv_mode` from ReadOperandCL. Document the `is_write=False` rationale.

## Step 9 — Tests

**9a. FUPool block test** — add to `o3-block-tests/FUPool/test_fu_pool_cl.py`:
- Drive `csrwi mnstatus, 0` (CSR 0x744) → assert `fault_detect=True, fault_type=2`
- Drive `csrr mhartid` (CSR 0xf14) → assert `fault_detect=False`

**9b. ReadOperand block test** — extend to assert `inst.priv_mode` is set for CSR category.

**9c. Full rv64ui-p regression** — expect 42 PASS / 4 TIMEOUT / 1 FAIL (no regression):
- `rv64ui-p-fence_i` — still TIMEOUT at ~0x800001c8 (mnstatus trap still fires)
- `rv64ui-p-add` — still PASS (`csrr mhartid` at reset works, mhartid now in `_CSR_INFO`)

## Verification

```bash
cd /home/cp/gem5/src/cpu/pyo3

# Block tests (CSR-relevant dirs)
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/FUPool/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/CSRFile/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/ReadOperand/ -x -q
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest pymtl3/o3-block-tests/Commit/ -x -q

# fence_i gold-trace check (mnstatus trap at 0x800000e0)
PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 tools/diag/commit_log.py --test rv64ui-p-fence_i --max-cycles 5000 2>&1 | tail -5

# Full rv64ui-p regression
PYMTL3_SEED=0 bash tools/sched_bisect/run_all_rv64ui_p.sh
```
