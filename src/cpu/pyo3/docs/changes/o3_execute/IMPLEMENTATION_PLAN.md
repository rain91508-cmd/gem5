# O3 Execution Subsystem — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `pymtl3-modeling` skill for CL component construction, `test-driven-development` skill for test-first workflow. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the full O3 execution subsystem (11 sub-blocks per `O3_Execution_Spec.md`) as PyMTL3 CL components with spec-aligned interfaces, full TDD coverage, and `cl_checker --fv-strict` compliance (R30 waived).

**Architecture:** Strict bottom-up per-block checkpoints (11 rounds). Each round delivers a working, tested, cl_checker-clean slice before the next block starts. Existing `o3/interfaces/*.py` files audited and refactored in-place to align with post-round-3 specs. D-Cache gets a minimal CL stub with multi-outstanding + OOO return support; DTLB stays as interfaces-only (test-driven).

**Tech Stack:** PyMTL3 (real, v3.1+), pytest, pyisa phase_executor/phase_dataclasses, cl_checker (fv-strict), dataclasses for messages.

**Spec references:**
- Top: `src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`
- Children: `block_spec_cl/{PhysRegFile,Scoreboard,FUPool,MemDepUnit,ReadOperand,WriteBack,LSQ,IQ,Dispatch,IEWControl,IEW}_Block_Spec.md`
- gem5 reference: `block_spec_gem5/*_Block_Spec.md`
- ADRs: `changes/o3_execute/adr/0001..0013-*.md`
- Glossary: `changes/o3_execute/CONTEXT.md`

**Conventions:**
- CL 5-layer pattern (pymtl3-modeling skill): Layer 1 = CalleeIfcCL methods (`pending_*`), Layers 2-4 = `@update_once`, Layer 5 = `@update_ff` (no interface calls).
- Variable prefixes: `pending_*` (Layer 1 writes), `next_*` (Layer 2-4 writes), `state_*` (Layer 5 commits).
- Tests follow `o3-block-tests/BAC/conftest.py` pattern: real pymtl3, dummy `o3` module to bypass full pipeline import, `reset_pymtl3_test_state` autouse fixture (Pitfall 5).
- Mocks on `CalleeIfcCL` use `.method.method = mock_fn` (Pitfall 4).
- Tests checking `_state_*` after `CalleeIfcCL` writes use **two** `sim_tick()` (Pitfall 2).
- `M(callee) < U(update_once)` constraints on every CalleeIfcCL that writes `pending_*` consumed by `@update_once` (Pitfall 1).

---

## Block Ordering (11 rounds, strict bottom-up)

| # | Block | Deps | Spec |
|---|-------|------|------|
| 1 | PhysRegFile | (none) | `PhysRegFile_Block_Spec.md` |
| 2 | Scoreboard | (none — uses PhysRegId only) | `Scoreboard_Block_Spec.md` |
| 3 | FUPool | (pyisa phase_executor) | `FUPool_Block_Spec.md` |
| 4 | MemDepUnit | (none) | `MemDepUnit_Block_Spec.md` |
| 5 | ReadOperand | PhysRegFile, FUPool | `ReadOperand_Block_Spec.md` |
| 6 | WriteBack | PhysRegFile, Scoreboard, FUPool, IQ (wakeDependents caller) | `WriteBack_Block_Spec.md` |
| 7 | LSQ | D-Cache stub, DTLB interfaces | `LSQ_Block_Spec.md` |
| 8 | IQ | MemDepUnit, FUPool, Scoreboard (shadow), WriteBack (wb_wake caller) | `IQ_Block_Spec.md` |
| 9 | Dispatch | IQ, LSQ, IEWControl (ic_* consumer) | `Dispatch_Block_Spec.md` |
| 10 | IEWControl | (control fanout to all) | `IEWControl_Block_Spec.md` |
| 11 | IEW (parent) | All above | `IEW_Block_Spec.md` |

**Per-round deliverables:** (a) refactored interfaces, (b) CL component, (c) pytest suite covering spec §3-§5 functionality, (d) `cl_checker --fv-strict` clean (R30 waivers allowed), (e) cross-spec review note.

---

## File Layout

**CL components** (`src/cpu/pyo3/pymtl3/o3/`):
- `phys_reg_file_cl.py` (refactor existing stub)
- `scoreboard_cl.py` (refactor existing stub)
- `fu_pool_cl.py` (refactor existing stub)
- `mem_dep_unit_cl.py` (refactor existing stub)
- `read_operand_cl.py` (new)
- `writeback_cl.py` (new)
- `lsq_cl.py` (refactor existing stub)
- `iq_cl.py` (refactor existing stub)
- `dispatch_cl.py` (new)
- `iew_control_cl.py` (new)
- `iew_cl.py` (refactor existing stub — parent)
- `dcache_stub_cl.py` (new — test fixture for LSQ)

**Interfaces** (`src/cpu/pyo3/pymtl3/o3/interfaces/`):
- `wb_physreg_ifc.py` (refactor — per-class per-port)
- `wb_scoreboard_ifc.py` (refactor — setReg/unsetReg/getReg/setRegSquash)
- `iq_fu_pool_ifc.py` (refactor — fu_operand, fu_complete)
- `iq_memdep_ifc.py` (refactor)
- `iq_exec_ifc.py` (refactor — iq_to_exec registered bundle)
- `iew_commit_ifc.py` (refactor)
- `iew_iq_ifc.py`, `iew_lsq_ifc.py` (refactor)
- `lsq_dcache_ifc.py` (refactor — multi-outstanding + OOO return)
- `lsq_dtlb_ifc.py` (refactor)
- `iq_scoreboard_ifc.py` (refactor — wakeDependents)
- `dispatch_iq_ifc.py`, `dispatch_lsq_ifc.py`, `dispatch_rename_ifc.py` (new)
- `iewcontrol_broadcast_ifc.py` (new — ic_* signals)
- `read_operand_ifc.py`, `writeback_ifc.py` (new)

**Tests** (`src/cpu/pyo3/pymtl3/o3-block-tests/{Block}/`):
- `conftest.py` (per-block — dummy `o3` module, autouse reset fixture, make_* helpers)
- `test_{block}_cl.py` (per-block — organized by spec section)

---

# ROUND 1: PhysRegFile

**Spec:** `PhysRegFile_Block_Spec.md`
**Files:**
- Modify: `src/cpu/pyo3/pymtl3/o3/phys_reg_file_cl.py`
- Modify: `src/cpu/pyo3/pymtl3/o3/interfaces/wb_physreg_ifc.py`
- Modify: `src/cpu/pyo3/pymtl3/o3/interfaces/types.py` (extend PhysRegId if needed)
- Modify: `src/cpu/pyo3/pymtl3/o3/params.py` (add per-class WritePorts params)
- Test: `src/cpu/pyo3/pymtl3/o3-block-tests/PhysRegFile/conftest.py`
- Test: `src/cpu/pyo3/pymtl3/o3-block-tests/PhysRegFile/test_phys_reg_file_cl.py`
- Test: `src/cpu/pyo3/pymtl3/o3-block-tests/PhysRegFile/pytest.ini`
- Test: `src/cpu/pyo3/pymtl3/o3-block-tests/PhysRegFile/__init__.py`

**Key spec decisions to honor:**
- §1: thread-agnostic, purely combinational-read / registered-write.
- §2.1: `readReg(phys_reg_id)` CalleeIfcCL, returns `state_*[idx]` combinationally.
- §2.2: `writeReg_<w>(phys_reg_id, value, byte_enable=ALL_ONES)` per-port CalleeIfcCL (positional slot mapping).
- §3.1: per-class SRAM arrays; classes with `NumPhysRegs=0` (CC for RISC-V) NOT instantiated.
- §3.5: `pending_*[cls][w]` sized to `WritePorts[cls]` (ADR 0010 per-class derivation).
- §4.3: `@update_ff` commits `pending_*` → `state_*`, clears valid bits.
- §4.4: reset clears `pending_*.valid`; `state_*` undefined.
- §5.3: NO same-cycle write→read bypass.
- §6.2: canonical ordering `wakeDependents → setReg → rf_write` is caller's responsibility (PhysRegFile only sees `writeReg`).
- §4.3 N-2 invariant: assert no two valid `pending_*[cls]` entries share same `(cls, index)`.

**Per-class WritePorts derivation (ADR 0010):**
```
WritePorts_Int     = min(WBWidth, IssueWidth_Int + IssueWidth_Branch + IssueWidth_Mem)
WritePorts_Float   = min(WBWidth, IssueWidth_Float + IssueWidth_Mem)
WritePorts_Vec     = min(WBWidth, IssueWidth_Vector + IssueWidth_Mem)
WritePorts_VecElem = min(WBWidth, IssueWidth_Vector)
WritePorts_VecPred = min(WBWidth, IssueWidth_Vector)
WritePorts_Mat     = min(WBWidth, IssueWidth_Vector)
WritePorts_CC      = min(WBWidth, IssueWidth_Int + IssueWidth_Float)  # 0 for RISC-V
```

### Task 1.1: Setup test scaffolding

- [ ] **Step 1:** Create `o3-block-tests/PhysRegFile/__init__.py` (empty), `pytest.ini`, `conftest.py` skeleton.

`conftest.py` (initial — extends BAC pattern):
```python
import os, sys, types
import pymtl3

_o3_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

_o3_module = types.ModuleType("o3")
_o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
_o3_module.__package__ = "o3"
sys.modules["o3"] = _o3_module

_o3_interfaces = types.ModuleType("o3.interfaces")
_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import DefaultPassGroup

@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    from pymtl3.dsl.Component import Component
    Component.reset_test_state()

def make_phys_reg_file(**kwargs):
    from o3.phys_reg_file_cl import PhysRegFileCL
    defaults = {}
    defaults.update(kwargs)
    dut = PhysRegFileCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut
```

`pytest.ini`:
```
[pytest]
testpaths = .
python_files = test_*.py
```

- [ ] **Step 2:** Run `pytest o3-block-tests/PhysRegFile/ -v` — expected: no tests collected (scaffold only).

### Task 1.2: Define PhysRegFile interfaces (dataclasses)

**Files:** `o3/interfaces/wb_physreg_ifc.py` (refactor), `o3/interfaces/types.py` (extend PhysRegId).

- [ ] **Step 1 (RED):** Write test `test_physreg_id_class_index_roundtrip` asserting new PhysRegId carries `reg_class`, `index`, `flat_index` and supports `is_always_ready` lookups.

```python
def test_physreg_id_class_index_roundtrip():
    from o3.interfaces.types import PhysRegId, REG_CLASS_INT, REG_CLASS_FLOAT
    pr = PhysRegId(reg_class=REG_CLASS_INT, index=5, flat_index=5)
    assert pr.reg_class == REG_CLASS_INT
    assert pr.index == 5
    assert pr.flat_index == 5
    pr2 = PhysRegId.from_dict(pr.to_dict())
    assert pr2 == pr
```

- [ ] **Step 2:** Run test — expect FAIL (PhysRegId already exists, but the test should pass with current shape; refactor to confirm).

- [ ] **Step 3 (GREEN):** Confirm/refactor `types.py::PhysRegId` to expose `reg_class`, `index`, `flat_index` (already present). Add `REG_CLASS_*` constants (already present).

- [ ] **Step 4:** Define per-class per-port write request dataclasses in `wb_physreg_ifc.py`:

```python
@dataclass
class PhysRegFileWritePort:
    """Per-port write request (Section 2.2). Each writeReg_<w>() call buffers one."""
    valid: bool = False
    phys_reg: PhysRegId = field(default_factory=PhysRegId)
    value: int = 0
    byte_enable: int = (1 << (P.MaxDataWidth // 8)) - 1  # default ALL_ONES

@dataclass
class PhysRegFileReadReq:
    """Single-slot read request (combinational)."""
    phys_reg: PhysRegId = field(default_factory=PhysRegId)

@dataclass
class PhysRegFileReadResp:
    """Single-slot read response (combinational)."""
    value: int = 0
    ready: bool = True  # permanently asserted per §2.1
```

- [ ] **Step 5:** Run tests — expect PASS.

### Task 1.3: Add per-class WritePorts params

**File:** `o3/params.py`.

- [ ] **Step 1 (RED):** Test that params expose per-class WritePorts:

```python
def test_params_per_class_writeports():
    from o3.params import O3Params as P
    assert P.WritePorts_Int == min(P.WritebackWidth, P.IssueWidth_Int + P.IssueWidth_Branch + P.IssueWidth_Mem)
    assert P.WritePorts_CC == 0  # RISC-V default
```

- [ ] **Step 2:** Run — expect FAIL (params missing).

- [ ] **Step 3 (GREEN):** Add to `params.py`:
```python
# ADR 0010: per-class WritePorts derivation
WritebackWidth = 2
IssueWidth_Int = 4
IssueWidth_Float = 2
IssueWidth_Branch = 1
IssueWidth_Vector = 1
IssueWidth_Mem = 2
WritePorts_Int     = min(WritebackWidth, IssueWidth_Int + IssueWidth_Branch + IssueWidth_Mem)
WritePorts_Float   = min(WritebackWidth, IssueWidth_Float + IssueWidth_Mem)
WritePorts_Vec     = min(WritebackWidth, IssueWidth_Vector + IssueWidth_Mem)
WritePorts_VecElem = min(WritebackWidth, IssueWidth_Vector)
WritePorts_VecPred = min(WritebackWidth, IssueWidth_Vector)
WritePorts_Mat     = min(WritebackWidth, IssueWidth_Vector)
WritePorts_CC      = 0  # RISC-V default; override for ARM
# Read ports (per-class)
ReadPorts_Int     = IssueWidth * MaxSrcRegs
ReadPorts_Float    = IssueWidth * MaxSrcRegs
ReadPorts_Vec      = IssueWidth
ReadPorts_VecElem  = IssueWidth
ReadPorts_VecPred  = IssueWidth
ReadPorts_Mat      = IssueWidth
ReadPorts_CC       = IssueWidth
# Data widths
IntDataWidth    = 64
FltDataWidth    = 64
VecDataWidth    = 128
VecElemDataWidth = 64
VecPredDataWidth = 64
MatDataWidth    = 128
CCDataWidth     = 64
MaxDataWidth    = max(IntDataWidth, FltDataWidth, VecDataWidth, VecElemDataWidth, VecPredDataWidth, MatDataWidth, CCDataWidth)
NumPhysVecRegs    = 256
NumPhysVecElemRegs = 32
NumPhysVecPredRegs = 32
NumPhysMatRegs    = 2
```

- [ ] **Step 4:** Run — expect PASS.

### Task 1.4: Implement PhysRegFileCL — read path (combinational)

- [ ] **Step 1 (RED):** Write test `test_read_returns_zero_after_reset`:

```python
def test_read_returns_zero_after_reset(make_phys_reg_file):
    from o3.interfaces.types import PhysRegId, REG_CLASS_INT
    dut = make_phys_reg_file()
    val = dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=0))
    assert val == 0  # state_* undefined but Python list init = 0
```

- [ ] **Step 2:** Run — expect FAIL (no `read_reg` method).

- [ ] **Step 3 (GREEN):** Implement `phys_reg_file_cl.py`:
```python
import os, sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path: sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *
from .params import O3Params as P
from .interfaces.types import PhysRegId, REG_CLASS_INT, REG_CLASS_FLOAT, REG_CLASS_VEC, REG_CLASS_VEC_ELEM, REG_CLASS_VEC_PRED, REG_CLASS_MAT, REG_CLASS_CC

class PhysRegFileCL(Component):
    """Physical Register File CL (Spec: PhysRegFile_Block_Spec.md).

    Per-class SRAM arrays. Combinational read, registered write (no bypass).
    Thread-agnostic. CC class omitted when NumPhysCCRegs == 0 (RISC-V).
    """
    def construct(s,
                 cfg_num_int_regs=P.NumPhysIntRegs,
                 cfg_num_float_regs=P.NumPhysFloatRegs,
                 cfg_num_vec_regs=P.NumPhysVecRegs,
                 cfg_num_vecelem_regs=P.NumPhysVecElemRegs,
                 cfg_num_vecpred_regs=P.NumPhysVecPredRegs,
                 cfg_num_mat_regs=P.NumPhysMatRegs,
                 cfg_num_cc_regs=P.NumPhysCCRegs,
                 cfg_write_ports_int=P.WritePorts_Int,
                 cfg_write_ports_float=P.WritePorts_Float,
                 cfg_write_ports_vec=P.WritePorts_Vec,
                 cfg_write_ports_vecelem=P.WritePorts_VecElem,
                 cfg_write_ports_vecpred=P.WritePorts_VecPred,
                 cfg_write_ports_mat=P.WritePorts_Mat,
                 cfg_write_ports_cc=P.WritePorts_CC):
        # Per-class sizes
        s.num_int = cfg_num_int_regs
        s.num_float = cfg_num_float_regs
        s.num_vec = cfg_num_vec_regs
        s.num_vecelem = cfg_num_vecelem_regs
        s.num_vecpred = cfg_num_vecpred_regs
        s.num_mat = cfg_num_mat_regs
        s.num_cc = cfg_num_cc_regs
        s.write_ports_int = cfg_write_ports_int
        # ... (store all per-class write_ports)
        s.write_ports_cc = cfg_write_ports_cc

        # Layer 5: state_* SRAM arrays (Python lists)
        s.state_int = [0] * s.num_int
        s.state_float = [0] * s.num_float
        s.state_vec = [0] * s.num_vec
        s.state_vecelem = [0] * s.num_vecelem
        s.state_vecpred = [0] * s.num_vecpred
        s.state_mat = [0] * s.num_mat
        if s.num_cc > 0:
            s.state_cc = [0] * s.num_cc

        # Layer 1: pending_* buffers per class per port
        # Each entry: {valid, index, data, byte_enable}
        s.pending_int = [{"valid": False, "index": 0, "data": 0, "be": 0}
                         for _ in range(s.write_ports_int)]
        # ... (same for float, vec, vecelem, vecpred, mat, cc)

        # Layer 1: readReg combinational CalleeIfcCL
        def read_reg_method(phys_reg):
            cls = phys_reg.reg_class
            idx = phys_reg.index
            if cls == REG_CLASS_INT:    return s.state_int[idx]
            if cls == REG_CLASS_FLOAT:  return s.state_float[idx]
            if cls == REG_CLASS_VEC:    return s.state_vec[idx]
            if cls == REG_CLASS_VEC_ELEM: return s.state_vecelem[idx]
            if cls == REG_CLASS_VEC_PRED: return s.state_vecpred[idx]
            if cls == REG_CLASS_MAT:   return s.state_mat[idx]
            if cls == REG_CLASS_CC and s.num_cc > 0: return s.state_cc[idx]
            return 0  # defensive (§2.1)

        def read_reg_rdy():
            return True  # permanently asserted per §2.1

        s.read_reg = CalleeIfcCL(method=read_reg_method, rdy=read_reg_rdy)

        # Layer 1: writeReg_<w> per-class per-port CalleeIfcCL methods
        # Generated dynamically; each buffers into pending_*[cls][w]
        def _make_write_method(cls_name, port_idx):
            def method(phys_reg, value, byte_enable=None):
                if byte_enable is None:
                    byte_enable = (1 << (P.MaxDataWidth // 8)) - 1
                buf = getattr(s, f"pending_{cls_name}")[port_idx]
                buf["valid"] = True
                buf["index"] = phys_reg.index
                buf["data"] = value
                buf["be"] = byte_enable
            return method

        def _make_write_rdy():
            return True
        # Per-class per-port writeReg methods (named writeReg_int_0, writeReg_int_1, ...)
        for cls_name, nports in [("int", s.write_ports_int),
                                 ("float", s.write_ports_float),
                                 ("vec", s.write_ports_vec),
                                 ("vecelem", s.write_ports_vecelem),
                                 ("vecpred", s.write_ports_vecpred),
                                 ("mat", s.write_ports_mat),
                                 ("cc", s.write_ports_cc)]:
            for w in range(nports):
                setattr(s, f"writeReg_{cls_name}_{w}",
                        CalleeIfcCL(method=_make_write_method(cls_name, w),
                                    rdy=_make_write_rdy))

        # Layer 5: @update_ff — commit pending_* → state_*
        @update_ff
        def up_commit():
            if s.reset:
                # Clear all pending valid bits (§4.4); state_* undefined
                for cls_name in ["int","float","vec","vecelem","vecpred","mat","cc"]:
                    buf_list = getattr(s, f"pending_{cls_name}", [])
                    for entry in buf_list:
                        entry["valid"] = False
            else:
                # N-2 invariant assertion: no two valid entries share same index per class
                for cls_name in ["int","float","vec","vecelem","vecpred","mat","cc"]:
                    buf_list = getattr(s, f"pending_{cls_name}", [])
                    seen = set()
                    for entry in buf_list:
                        if entry["valid"]:
                            assert entry["index"] not in seen, \
                                f"PhysRegFile: duplicate write to {cls_name}[{entry['index']}]"
                            seen.add(entry["index"])
                    # Commit
                    state_arr = getattr(s, f"state_{cls_name}")
                    for entry in buf_list:
                        if entry["valid"]:
                            # Wide-class byte_enable merge omitted for CL scalar simplicity;
                            # full-width write for scalar classes (spec §4.3).
                            state_arr[entry["index"]] = entry["data"]
                            entry["valid"] = False  # clear (Layer 5 clears)
```

- [ ] **Step 4:** Run test — expect PASS.

### Task 1.5: Test write → next-cycle read visibility (no bypass)

- [ ] **Step 1 (RED):**
```python
def test_write_visible_next_cycle_not_same_cycle(make_phys_reg_file):
    from o3.interfaces.types import PhysRegId, REG_CLASS_INT
    dut = make_phys_reg_file()
    # Initial read = 0
    assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=10)) == 0
    # Write 0xDEAD at cycle N
    dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=10), 0xDEAD)
    # Same-cycle read still returns 0 (no bypass — §5.3)
    assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=10)) == 0
    # Tick — pending_* commits to state_*
    dut.sim_tick()
    # Next-cycle read returns new value
    assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=10)) == 0xDEAD
```

- [ ] **Step 2:** Run — expect FAIL (initially may pass if write directly mutates state — fix to buffer-only).

- [ ] **Step 3 (GREEN):** Confirm implementation buffers to `pending_*` only (no direct state mutation). Run — PASS.

### Task 1.6: Test multi-port write same cycle

- [ ] **Step 1 (RED):**
```python
def test_multi_port_write_same_cycle(make_phys_reg_file):
    from o3.interfaces.types import PhysRegId, REG_CLASS_INT
    dut = make_phys_reg_file()
    dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=1), 0x11)
    dut.writeReg_int_1(PhysRegId(reg_class=REG_CLASS_INT, index=2), 0x22)
    dut.sim_tick()
    assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=1)) == 0x11
    assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=2)) == 0x22
```

- [ ] **Step 2:** Run — FAIL (need write_ports_int >= 2; check default).

- [ ] **Step 3 (GREEN):** Confirm `WritePorts_Int >= 2` (default = min(2, 4+1+2) = 2 ✓). Run — PASS.

### Task 1.7: Test duplicate-index assertion

- [ ] **Step 1 (RED):**
```python
def test_duplicate_index_assertion(make_phys_reg_file):
    import pytest
    from o3.interfaces.types import PhysRegId, REG_CLASS_INT
    dut = make_phys_reg_file()
    dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=5), 0xAA)
    dut.writeReg_int_1(PhysRegId(reg_class=REG_CLASS_INT, index=5), 0xBB)
    with pytest.raises(AssertionError):
        dut.sim_tick()
```

- [ ] **Step 2:** Run — FAIL (no assertion). 
- [ ] **Step 3 (GREEN):** Confirm assertion in `up_commit` (already added in Task 1.4). Run — PASS.

### Task 1.8: Test per-class isolation

- [ ] **Step 1 (RED):** Test that int write doesn't affect float, vec, etc.
```python
def test_per_class_isolation(make_phys_reg_file):
    from o3.interfaces.types import PhysRegId, REG_CLASS_INT, REG_CLASS_FLOAT
    dut = make_phys_reg_file()
    dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=3), 0xCAFE)
    dut.writeReg_float_0(PhysRegId(reg_class=REG_CLASS_FLOAT, index=3), 0xBEEF)
    dut.sim_tick()
    assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=3)) == 0xCAFE
    assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_FLOAT, index=3)) == 0xBEEF
```
- [ ] **Step 2-3:** Run, fix, PASS.

### Task 1.9: Test CC class omitted when NumPhysCCRegs=0

- [ ] **Step 1 (RED):**
```python
def test_cc_class_omitted_when_zero(make_phys_reg_file):
    import pytest
    dut = make_phys_reg_file(cfg_num_cc_regs=0)
    # No writeReg_cc_* methods should exist
    assert not hasattr(dut, "writeReg_cc_0")
    # Reading CC class returns 0 (defensive)
    from o3.interfaces.types import PhysRegId, REG_CLASS_CC
    val = dut.read_reg(PhysRegId(reg_class=REG_CLASS_CC, index=0))
    assert val == 0
```
- [ ] **Step 2-3:** Run, fix, PASS.

### Task 1.10: Test reset clears pending_*

- [ ] **Step 1 (RED):**
```python
def test_reset_clears_pending(make_phys_reg_file):
    from o3.interfaces.types import PhysRegId, REG_CLASS_INT
    dut = make_phys_reg_file()
    dut.writeReg_int_0(PhysRegId(reg_class=REG_CLASS_INT, index=10), 0xDEAD)
    dut.sim_reset()  # mid-cycle reset
    dut.sim_tick()
    # Pending was cleared, so no write occurred
    assert dut.read_reg(PhysRegId(reg_class=REG_CLASS_INT, index=10)) == 0
```
- [ ] **Step 2-3:** Run, fix, PASS.

### Task 1.11: cl_checker compliance

- [ ] **Step 1:** Run `python -m cl_checker src/cpu/pyo3/pymtl3/o3/phys_reg_file_cl.py --fv-strict`.
- [ ] **Step 2:** Fix any violations (R15 state-outside-ff, R19 callee-only-pending, R_VAR prefix, etc.).
- [ ] **Step 3:** Re-run until clean. R30 waivers OK if needed (sub-component interface exposure).

### Task 1.12: Commit Round 1

- [ ] **Step 1:** Run full test suite: `pytest o3-block-tests/PhysRegFile/ -v`.
- [ ] **Step 2:** Cross-spec review note (write to `docs/changes/o3_execute/ROUND1_REVIEW.md`):
  - All §2 interfaces implemented? (read, write per-port)
  - §3.1 per-class SRAM arrays? Yes
  - §3.5 pending_* layout? Yes
  - §4 functionalities (read, write, commit, reset)? Yes
  - §5 timing (0-cycle read, 1-cycle write, no bypass)? Yes
  - §7 params (per-class WritePorts)? Yes
- [ ] **Step 3:** Commit. (Only when user explicitly asks.)

---

# ROUND 2: Scoreboard

**Spec:** `Scoreboard_Block_Spec.md`
**Files:**
- Modify: `o3/scoreboard_cl.py`
- Modify: `o3/interfaces/wb_scoreboard_ifc.py`
- Modify: `o3/interfaces/rename_scoreboard_ifc.py`, `rename_scoreboard_vec_ifc.py` (audit)
- Test: `o3-block-tests/Scoreboard/{conftest.py,test_scoreboard_cl.py,pytest.ini,__init__.py}`

**Key spec decisions:**
- §1.1: `unsetReg`, `setReg`, `setRegSquash` CalleeIfcCL (registered commit, pending_*).
- §1.2: `getReg` combinational (returns `state_* | sq_bypass) & ~unset_bypass`).
- §2.1: flat bit-vector `state_regScoreBoard[NumPhysRegs]`, init all-1.
- §2.2: positional pending slots (`pending_unset[MaxRenameWidth×MaxDestRegs]`, `pending_wb_set[wbWidth×MaxDestRegs]`, `pending_sq_set[SquashWidth×MaxDestRegs]`).
- §2.3: `is_always_ready[NumPhysRegs]` LUT (misc regs default true).
- §3.4: `getReg` consults `pending_sq_set` and `pending_unset` (same-cycle bypass) but NOT `pending_wb_set`.
- §4.4: same-cycle squash + intra-group RAW bypass.

**Test scenarios (TDD):**
1. After reset, all bits = 1 (ready).
2. `unsetReg` makes bit 0 next cycle (no same-cycle effect on `getReg` other than bypass).
3. `setReg` makes bit 1 next cycle.
4. `getReg` same-cycle returns `state | sq_bypass) & ~unset_bypass`.
5. `isAlwaysReady` short-circuits all ops (misc regs).
6. `setRegSquash` same-cycle bypass in `getReg`.
7. Intra-group RAW: earlier `unsetReg` makes `getReg` return 0 same cycle.
8. Reset pulse sets all bits to 1.
9. Multi-slot positional indexing works.
10. cl_checker --fv-strict clean.

*(Detailed TDD steps below.)*

---

## Round 2 — Detailed TDD Tasks

### Task 2.0: Audit + Decide Interface Decomposition

**Decision:** Replace existing scalar `RenameScoreboardUnsetReq/SetReq/QueryReq/QueryResp` (in `rename_scoreboard_ifc.py`) and the WB-side `WBToScoreboardReq` (in `wb_scoreboard_ifc.py`) with per-slot dataclasses aligned to spec §1.1/§1.2/§2.2.

Per spec §2.2, slots are positional: `slot = i * MaxDestRegs + d`. The CL model exposes one CalleeIfcCL method per (caller, slot) — matching PhysRegFile's per-port pattern. The vectorized dataclasses in `rename_scoreboard_vec_ifc.py` are kept as the caller-side bundle (used by Rename block later); the Scoreboard itself consumes per-slot CalleeIfcCL calls.

**Per-slot CalleeIfcCL method count:**
- `unsetReg_<i>_<d>`: MaxRenameWidth × MaxDestRegs = 8 × 2 = 16 methods
- `setReg_<w>_<d>`: WritebackWidth × MaxDestRegs = 2 × 2 = 4 methods
- `setRegSquash_<s>_<d>`: SquashWidth × MaxDestRegs = 8 × 2 = 16 methods
- `getReg_<i>_<s>`: MaxRenameWidth × MaxSrcRegs = 8 × 4 = 32 methods (returns `ready: bool`)

Total: 68 CalleeIfcCL methods (positional, fixed mapping to pending slots).

**Files:**
- Create: `o3/scoreboard_cl.py`
- Refactor: `o3/interfaces/wb_scoreboard_ifc.py` (per-slot dataclass)
- Refactor: `o3/interfaces/rename_scoreboard_ifc.py` (per-slot dataclasses: unset, getReg req/resp, setRegSquash)
- Keep: `o3/interfaces/rename_scoreboard_vec_ifc.py` (caller-side bundle; not consumed by SB CL itself)
- Test: `o3-block-tests/Scoreboard/{__init__.py,pytest.ini,conftest.py,test_scoreboard_cl.py}`

---

### Task 2.1: Refactor `wb_scoreboard_ifc.py` — Per-Slot SetReq Dataclass

**Files:**
- Modify: `o3/interfaces/wb_scoreboard_ifc.py`

- [ ] **Step 1: Write the failing test** (in a new temp test or inline in the eventual test file)

```python
def test_wb_scoreboard_set_req_dataclass():
    from o3.interfaces.wb_scoreboard_ifc import SBSetReq
    from o3.interfaces.types import PhysRegId, REG_CLASS_INT
    req = SBSetReq(phys_reg=PhysRegId(reg_class=REG_CLASS_INT, index=5, flat_index=5))
    assert req.valid is True  # default valid when phys_reg provided
    assert req.phys_reg.index == 5
    d = req.to_dict()
    req2 = SBSetReq.from_dict(d)
    assert req2.phys_reg.index == 5
```

- [ ] **Step 2:** Run → FAIL (SBSetReq doesn't exist).

- [ ] **Step 3:** Implement `SBSetReq` dataclass in `wb_scoreboard_ifc.py`:

```python
@dataclass
class SBSetReq:
    """Per-slot Writeback → Scoreboard set request (Spec §1.1, §2.2).

    One slot per (wb_slot, dest_idx); positional slot = wb_slot*MaxDestRegs + dest_idx.
    """
    valid: bool = True
    phys_reg: PhysRegId = field(default_factory=PhysRegId)
    # to_dict / from_dict ...
```

- [ ] **Step 4:** Run → PASS.

---

### Task 2.2: Refactor `rename_scoreboard_ifc.py` — Per-Slot Dataclasses

**Files:**
- Modify: `o3/interfaces/rename_scoreboard_ifc.py`

- [ ] **Step 1:** Write failing tests for `SBUnsetReq`, `SBQueryReq`, `SBQueryResp`, `SBSetSquashReq` per-slot dataclasses.

- [ ] **Step 2:** Run → FAIL.

- [ ] **Step 3:** Implement per-slot dataclasses (each with `valid`, `phys_reg`, `to_dict`/`from_dict`):
  - `SBUnsetReq` (Rename → SB unset, MaxRenameWidth×MaxDestRegs slots)
  - `SBQueryReq` (Rename → SB query, MaxRenameWidth×MaxSrcRegs slots)
  - `SBQueryResp` (SB → Rename response: `ready: bool`)
  - `SBSetSquashReq` (Rename → SB squash-set, SquashWidth×MaxDestRegs slots)

- [ ] **Step 4:** Run → PASS.

---

### Task 2.3: Test Infrastructure (`conftest.py`, `pytest.ini`, `__init__.py`)

**Files:**
- Create: `o3-block-tests/Scoreboard/__init__.py` (empty)
- Create: `o3-block-tests/Scoreboard/pytest.ini`
- Create: `o3-block-tests/Scoreboard/conftest.py`

- [ ] **Step 1:** Copy `pytest.ini` from PhysRegFile test dir.
- [ ] **Step 2:** Create `conftest.py` with dummy `o3`/`o3.interfaces` modules + `reset_pymtl3_test_state` autouse fixture + `make_scoreboard(**kwargs)` plain helper.
- [ ] **Step 3:** Verify `from conftest import make_scoreboard` works (write a placeholder test, run, expect ImportError on `ScoreboardCL` — that's the right failure for the next task).

---

### Task 2.4: Test — Reset Initializes All Bits to 1 (Spec §3.6, §2.1)

- [ ] **Step 1: Write failing test**

```python
class TestReset:
    def test_after_reset_all_bits_ready(self):
        """Spec §2.1, §3.6: reset → state_regScoreBoard[e] = 1 for all e."""
        dut = make_scoreboard()
        for e in range(dut.cfg_num_phys_regs):
            assert dut.state_reg_scoreboard[e] == 1, f"bit {e} not 1 after reset"
```

- [ ] **Step 2:** Run → FAIL (no ScoreboardCL).

- [ ] **Step 3:** Create `o3/scoreboard_cl.py` with stub `ScoreboardCL` class — construct declares `state_reg_scoreboard` list of 1's (all renameable classes), `pending_*` empty lists, no methods yet.

- [ ] **Step 4:** Run → PASS.

---

### Task 2.5: Test — `unsetReg` Marks Bit 0 Next Cycle (Spec §3.1, §4.3)

- [ ] **Step 1: Write failing test**

```python
class TestUnsetReg:
    def test_unset_visible_next_cycle_not_same_cycle(self):
        """Spec §3.1, §4.3: unsetReg cycle N → state=0 at N+1."""
        dut = make_scoreboard()
        # Cycle N: call unsetReg_0_0(phys_reg=flat_index=10)
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        # Same cycle: state still 1
        assert dut.state_reg_scoreboard[10] == 1
        dut.sim_tick()
        # Cycle N+1: state = 0
        assert dut.state_reg_scoreboard[10] == 0
```

- [ ] **Step 2:** Run → FAIL (no `unsetReg_0_0` method).

- [ ] **Step 3:** Implement `unsetReg_<i>_<d>` per-slot CalleeIfcCL methods (closure factory + setattr loop). Each buffers to `pending_unset[i*MaxDestRegs + d] = {valid:1, idx:phys_reg.flat_index}`. Add `@update_ff up_commit` that commits pending_unset → state=0 and clears pending.valid.

- [ ] **Step 4:** Run → PASS.

---

### Task 2.6: Test — `setReg` Marks Bit 1 Next Cycle (Spec §3.2, §4.3)

- [ ] **Step 1: Write failing test**

```python
class TestSetReg:
    def test_set_visible_next_cycle(self):
        """Spec §3.2, §4.3: setReg cycle N → state=1 at N+1."""
        dut = make_scoreboard()
        # Manually set bit 10 to 0 first (via unsetReg + tick)
        dut.unsetReg_0_0(PhysRegId(..., flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0
        # Cycle N: setReg_0_0(phys_reg=flat_index=10)
        dut.setReg_0_0(PhysRegId(..., flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 1
```

- [ ] **Step 2:** Run → FAIL (no `setReg_0_0`).

- [ ] **Step 3:** Implement `setReg_<w>_<d>` per-slot methods buffering to `pending_wb_set`. Update `up_commit` to also commit pending_wb_set → state=1 (priority: wb < unset per §4.5; actually priority is squash > unset > wb — wb is lowest).

- [ ] **Step 4:** Run → PASS.

---

### Task 2.7: Test — `setRegSquash` Same-Cycle Bypass in `getReg` (Spec §3.3, §3.4, §4.4)

- [ ] **Step 1: Write failing test**

```python
class TestSetRegSquashBypass:
    def test_squash_set_same_cycle_getReg_bypass(self):
        """Spec §3.3, §3.4, §4.4: setRegSquash cycle N → getReg cycle N returns 1 (bypass)."""
        dut = make_scoreboard()
        # First mark bit 10 busy
        dut.unsetReg_0_0(PhysRegId(..., flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0
        # Cycle N: setRegSquash + getReg same cycle
        dut.setRegSquash_0_0(PhysRegId(..., flat_index=10))
        ready = dut.getReg_0_0(PhysRegId(..., flat_index=10))
        assert ready == 1  # sq_bypass
        dut.sim_tick()
        # Cycle N+1: state committed to 1
        assert dut.state_reg_scoreboard[10] == 1
```

- [ ] **Step 2:** Run → FAIL (no `setRegSquash_0_0` / `getReg_0_0`).

- [ ] **Step 3:** Implement `setRegSquash_<s>_<d>` (buffers to `pending_sq_set`) and `getReg_<i>_<s>` (combinational; returns `(state[idx] | sq_bypass) & ~unset_bypass`). Add constraints `M(setRegSquash_*) < M(getReg_*)` and `M(unsetReg_*) < M(getReg_*)`.

- [ ] **Step 4:** Run → PASS.

---

### Task 2.8: Test — Intra-Group RAW Bypass (Spec §4.4)

- [ ] **Step 1: Write failing test**

```python
class TestIntraGroupRAW:
    def test_earlier_unset_makes_getReg_return_0_same_cycle(self):
        """Spec §4.4: earlier unsetReg in same cycle → getReg returns 0 (bypass)."""
        dut = make_scoreboard()
        # bit 10 is initially 1 (ready)
        # Cycle N: unsetReg_0_0 then getReg_1_0 (different slot) for same phys_reg
        dut.unsetReg_0_0(PhysRegId(..., flat_index=10))
        ready = dut.getReg_0_0(PhysRegId(..., flat_index=10))
        assert ready == 0  # unset_bypass
```

- [ ] **Step 2:** Run → should already PASS if getReg bypass is implemented correctly. If FAIL, fix constraint ordering.

- [ ] **Step 3:** Verify constraint `M(unsetReg_0_0) < M(getReg_0_0)` is present.

- [ ] **Step 4:** Run → PASS.

---

### Task 2.9: Test — `getReg` Does NOT Bypass `pending_wb_set` (Spec §3.4)

- [ ] **Step 1: Write failing test**

```python
class TestNoWBBypass:
    def test_getReg_does_not_see_wb_set_same_cycle(self):
        """Spec §3.4: setReg cycle N → getReg cycle N returns state (no wb bypass)."""
        dut = make_scoreboard()
        # Mark bit 10 busy
        dut.unsetReg_0_0(PhysRegId(..., flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0
        # Cycle N: setReg + getReg same cycle
        dut.setReg_0_0(PhysRegId(..., flat_index=10))
        ready = dut.getReg_0_0(PhysRegId(..., flat_index=10))
        assert ready == 0  # NO wb bypass — state still 0
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 1
```

- [ ] **Step 2:** Run → should PASS (no wb bypass in getReg). If FAIL, remove wb bypass from getReg.

- [ ] **Step 3:** Verify.

---

### Task 2.10: Test — `isAlwaysReady` Short-Circuit (Spec §2.3, §1.4)

- [ ] **Step 1: Write failing test**

```python
class TestIsAlwaysReady:
    def test_misc_reg_always_ready(self):
        """Spec §2.3: misc regs have isAlwaysReady=True; all ops short-circuit."""
        dut = make_scoreboard()
        # Misc regs start after renameable classes in flat index
        misc_base = dut.cfg_misc_base  # flatIndex where Misc begins
        # unsetReg should be no-op
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_MISC, index=0, flat_index=misc_base))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[misc_base] == 1  # still ready
        # getReg returns 1
        ready = dut.getReg_0_0(PhysRegId(reg_class=REG_CLASS_MISC, index=0, flat_index=misc_base))
        assert ready == 1
```

- [ ] **Step 2:** Run → FAIL (no `cfg_misc_base` / `is_always_ready` LUT).

- [ ] **Step 3:** Implement `is_always_ready` list (True for misc flat indices, False otherwise). Add `cfg_misc_base` config. In `unsetReg`/`setReg`/`setRegSquash`/`getReg`, check `is_always_ready[idx]` and short-circuit.

- [ ] **Step 4:** Run → PASS.

---

### Task 2.11: Test — Write-Port Priority (Spec §3.5, §4.5)

- [ ] **Step 1: Write failing test**

```python
class TestWritePortPriority:
    def test_squash_overrides_unset(self):
        """Spec §4.5: priority squash > unset. Both same cycle → state=1."""
        dut = make_scoreboard()
        dut.unsetReg_0_0(PhysRegId(..., flat_index=10))
        dut.setRegSquash_0_0(PhysRegId(..., flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 1  # squash wins

    def test_unset_overrides_wb(self):
        """Spec §4.5: priority unset > wb. Both same cycle → state=0."""
        dut = make_scoreboard()
        # First make bit 10 = 0
        dut.unsetReg_0_0(PhysRegId(..., flat_index=10))
        dut.sim_tick()
        # Now simultaneously unset (no-op since already 0, but priority) and wb set
        dut.unsetReg_1_0(PhysRegId(..., flat_index=10))  # different slot
        dut.setReg_0_0(PhysRegId(..., flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0  # unset wins
```

- [ ] **Step 2:** Run → FAIL or partially passing.

- [ ] **Step 3:** Update `up_commit` to implement priority: for each entry e, check `sq_hit` first (state=1), then `unset_hit` (state=0), then `wb_hit` (state=1), else retain.

- [ ] **Step 4:** Run → PASS.

---

### Task 2.12: Test — Reset Clears Pending (Spec §3.6)

- [ ] **Step 1: Write failing test**

```python
class TestResetClearsPending:
    def test_reset_clears_all_pending(self):
        """Spec §3.6: reset clears all pending_* slots to invalid."""
        dut = make_scoreboard()
        dut.unsetReg_0_0(PhysRegId(..., flat_index=10))
        dut.setReg_0_0(PhysRegId(..., flat_index=20))
        dut.setRegSquash_0_0(PhysRegId(..., flat_index=30))
        # Now reset (sim_reset re-asserts reset)
        dut.sim_reset()
        for slot in dut.pending_unset:
            assert slot.valid is False
        for slot in dut.pending_wb_set:
            assert slot.valid is False
        for slot in dut.pending_sq_set:
            assert slot.valid is False
        for e in range(dut.cfg_num_phys_regs):
            assert dut.state_reg_scoreboard[e] == 1
```

- [ ] **Step 2:** Run → FAIL (reset branch doesn't clear pending).

- [ ] **Step 3:** Add `if s.reset:` branch in `up_commit` that re-inits `state_reg_scoreboard` (all 1) and all `pending_*` (all invalid). Use const_func helpers for R_FV12 compliance.

- [ ] **Step 4:** Run → PASS.

---

### Task 2.13: Test — Multi-Slot Positional Indexing (Spec §2.2)

- [ ] **Step 1: Write failing test**

```python
class TestMultiSlotPositional:
    def test_each_unset_slot_writes_unique_pending_entry(self):
        """Spec §2.2: slot = i*MaxDestRegs + d; each slot maps to distinct pending entry."""
        dut = make_scoreboard()
        dut.unsetReg_0_0(PhysRegId(..., flat_index=10))
        dut.unsetReg_0_1(PhysRegId(..., flat_index=11))
        dut.unsetReg_1_0(PhysRegId(..., flat_index=12))
        # Check pending_unset slots
        assert dut.pending_unset[0*2 + 0].valid is True
        assert dut.pending_unset[0*2 + 0].idx == 10
        assert dut.pending_unset[0*2 + 1].valid is True
        assert dut.pending_unset[0*2 + 1].idx == 11
        assert dut.pending_unset[1*2 + 0].valid is True
        assert dut.pending_unset[1*2 + 0].idx == 12
```

- [ ] **Step 2:** Run → should PASS if positional indexing implemented correctly.

- [ ] **Step 3:** Verify all (i, d) combinations map correctly.

- [ ] **Step 4:** Run → PASS.

---

### Task 2.14: Test — Multiple Reads Same Cycle (Spec §1.2)

- [ ] **Step 1: Write failing test**

```python
class TestMultipleReads:
    def test_multiple_getReg_calls_same_cycle(self):
        """Spec §1.2: MaxRenameWidth × MaxSrcRegs read ports; each independent."""
        dut = make_scoreboard()
        dut.unsetReg_0_0(PhysRegId(..., flat_index=10))
        dut.sim_tick()
        # Multiple getReg calls same cycle
        r0 = dut.getReg_0_0(PhysRegId(..., flat_index=10))  # busy
        r1 = dut.getReg_0_1(PhysRegId(..., flat_index=11))  # ready (never unset)
        r2 = dut.getReg_1_0(PhysRegId(..., flat_index=10))  # busy
        assert r0 == 0
        assert r1 == 1
        assert r2 == 0
```

- [ ] **Step 2:** Run → should PASS.

- [ ] **Step 3:** Verify.

---

### Task 2.15: cl_checker --fv-strict Compliance

- [ ] **Step 1:** Run `python -m cl_checker --fv-strict o3/scoreboard_cl.py`.
- [ ] **Step 2:** Fix any violations (R15, R17, R19, R_VAR, R_FV02, R_FV04, R_FV07, R_FV08, R_FV12).
- [ ] **Step 3:** Re-run until clean. R30 waivers OK if needed.

---

### Task 2.16: Round 2 Cross-Spec Review Note

- [ ] **Step 1:** Run full test suite: `pytest o3-block-tests/Scoreboard/ -v`.
- [ ] **Step 2:** Write `docs/changes/o3_execute/ROUND2_REVIEW.md` with spec coverage matrix, cl_checker status, deviations, cross-block deps.
- [ ] **Step 3:** Commit (only when user explicitly asks).

---

# ROUNDS 3-11 (High-Level — Detailed TDD Per Round)

**Round 3 — FUPool** (ADR 0006, 0008, 0009, 0010, 0012):
- 5 cluster FUPools (Int, Float, Branch, Vector, Mem) per ADR 0008.
- Each cluster: dedicated FUs, pyisa dispatch table (opClass → compute()).
- `fu_operand` CallerIfcCL (per ADR 0012: no DynInst, only operands + op_class + dest_reg_ids + seqnum + tid).
- `fu_complete` per ADR 0009: routed via WriteBack (seqnum + result_data[MaxDestRegs] + trap_detect).
- N+opLatency registered completion (ADR 0002).
- Per-FU busy vector, completion counters, per-op-class round-robin queues.
- pyisa `compute(operands)` integration via phase_dataclasses.

**Round 4 — MemDepUnit** (StoreSet predictor):
- SSIT + LFST tables, MemDepEntry per dispatched mem inst.
- `mdu_req` CalleeIfcCL (insert, query, violation, store-complete).
- `mdu_wakeup_to_iq` CallerIfcCL.
- Per-thread barrier tracking.
- ADR 0013: TLBI controller interface (deferred — interface only).

**Round 5 — ReadOperand** (ADR 0011):
- Consumes `fromIQ[]` (registered bundle from IQ's iq_to_exec pipeline register).
- Per-slot operand read via `phys_reg_file.read_reg` (Phase A).
- `fu_operand` CallerIfcCL → FUPool.
- `lsq_execute_req` CallerIfcCL → LSQ (for mem ops).
- No `DynInst`/`ExecContext` on fu_operand (ADR 0012).
- Squashed bypass: forward `squashed=true` flag from `fromIQ[]`.

**Round 6 — WriteBack** (ADR 0009, 0010):
- `fu_complete` CalleeIfcCL consumer (from FUPool, with seqnum + result_data[MaxDestRegs] + trap_detect).
- `lsq_execute_resp` CalleeIfcCL consumer (from LSQ).
- `wb_rf_write` per-class CallerIfcCL → PhysRegFile (per ADR 0010 crossbar).
- `wb_sb_req` CallerIfcCL → Scoreboard (setReg).
- `wb_wake_seqnum` CallerIfcCL → IQ (wakeDependents + decr_wb_outstanding bit per round-3 C).
- `wb_rob_update` CallerIfcCL → ROB.
- In-flight table (seqnum CAM), pinned-writes counter.
- Canonical Phase C ordering: `wakeDependents → setReg → rf_write → wb_rob_update`.
- Squashed bypass: skip PhysRegFile/Scoreboard/IEWControl signaling, still call wakeDependents.

**Round 7 — LSQ** (ADR 0003, 0004, 0005, 0013):
- Per-thread LQ + SQ.
- `lsq_dispatch` CalleeIfcCL (insert_load, insert_store).
- `lsq_execute` CalleeIfcCL (executeLoad, executeStore — Phase B2 address calc + D-Cache access).
- `lsq_commit` CalleeIfcCL (store commit, drain SQ).
- `lsq_dcache_req`/`lsq_dcache_resp` CallerIfcCL/CalleeIfcCL (multi-outstanding + OOO return).
- `lsq_dtlb_req`/`lsq_dtlb_resp` (interfaces only — test-driven).
- `lsq_snoop` CalleeIfcCL (store forwarding, violation detection).
- `lsq_execute_resp` CallerIfcCL → WriteBack.
- `lsq_store_violation` sticky+ack handshake (ADR 0003).
- Unified retry with `failure_type ∈ {None, Retry, Block}` (ADR 0004, round-3 F).
- Full split two-fragment unaligned support (ADR 0005).
- TLBI interface (`tlbi_inv`, `tlbi_sync_comp`) per ADR 0013.
- D-Cache stub: `dcache_stub_cl.py` with multi-outstanding + OOO return support.

**Round 8 — IQ** (ADR 0008, 0011, round-3 C):
- 5 per-cluster IQs (Int, Float, Branch, Vector, Mem) per ADR 0008.
- Cross-queue age arbiter (5-way age compare).
- Direct-indexed dependency graph (`dependGraph[phys_reg_flatIndex]`) — no CAM.
- N×N per-cluster age matrix.
- regScoreboard shadow (init 0, updated by wakeDependents).
- `iq_dispatch` CalleeIfcCL (insert, insertNonSpec, insertBarrier, recordProducer).
- `iq_issue` CallerIfcCL → ReadOperand (iq_to_exec registered bundle, ADR 0011).
- `wakeDependents` CalleeIfcCL (from WriteBack, with `decr_wb_outstanding` bit per round-3 C).
- `wbOutstanding` drain counter (multi-cycle ops only).
- Lazy squash (issue-time detection via `squash_boundary[tid]`).
- MemDepUnit as grandchild.

**Round 9 — Dispatch**:
- Skid buffer (per-thread FIFO, depth `(renameToIEWDelay+1)×renameWidth`).
- 5-state per-thread FSM (Running, Blocked, Unblocking, Squashing, Idle).
- `rename_to_iew` CalleeIfcCL.
- `iq_insert_*` / `lsq_insert_*` CallerIfcCL (atomicity check-before-insert).
- `iew_block`/`iew_unblock`/`bc_dispatched*` combinational outputs.
- Multi-cycle squash walk at `SquashWidth` entries/cycle (M2).
- `dispatchOne` returns Status enum (OK/STALLED/SQUASHED) — caller controls pop + FSM.
- `bc_iew_squash` direct drive of skid clear (NOT `ic_squash`).
- `ic_drain` consumption.

**Round 10 — IEWControl**:
- `ic_squash`/`ic_drain` broadcasts to IQ, LSQ, FUPool, ReadOperand, WriteBack (NOT Dispatch skid).
- `fetchRedirect[tid]` state.
- Unified retry state (ADR 0004).
- SC control (WriteBack datapath + IEWControl control coordination).
- Backward-bus aggregation (`bc_free_iq_entries`, `bc_free_lq_entries`, `bc_free_sq_entries`).
- `iew_to_commit` CallerIfcCL (squash, redirect, mispredict, violation, trap_detect).
- Drain coordination (queries WriteBack for in-flight, FUPool for busy FUs, LSQ for in-flight stores).

**Round 11 — IEW parent**:
- Compose Dispatch + IQ + IEWControl as children.
- Wire datapath siblings (ReadOperand, FUPool, LSQ, WriteBack) — these are NOT children per ADR 0007.
- Wire shared siblings (Scoreboard, PhysRegFile).
- Cross-block interface glue.
- Integration tests: dispatch→issue→execute→writeback happy path; squash; drain; violation.

---

## Cross-Cutting Concerns

**Test infrastructure (per block):**
- `conftest.py` follows BAC pattern (real pymtl3, dummy `o3` module, autouse `reset_pymtl3_test_state`).
- `make_<block>(**kwargs)` helper.
- Tests organized by spec section (TestConstruction, TestInterfaces, TestFunctionality_<Section>, TestTiming, TestReset).
- Two `sim_tick()` calls when checking `_state_*` after CalleeIfcCL writes (Pitfall 2).
- `M(callee) < U(update_once)` constraints in CL (Pitfall 1).

**cl_checker compliance:**
- After each block: `python -m cl_checker src/cpu/pyo3/pymtl3/o3/<block>_cl.py --fv-strict`.
- R30 (sub-component interface exposure) waivers allowed via `# cl_check: allow R30` comment.
- All other rules MUST pass without waiver.

**Iterative review:**
- After each round: write `ROUND{N}_REVIEW.md` cross-checking spec sections against implementation.
- Found gaps → update this plan + implement gaps → re-review.
- Continue until no gaps.

---

## Self-Review Checklist

- [ ] Every spec section (§1-§8) for each block has at least one test.
- [ ] Every `CalleeIfcCL` has `rdy()` (R27).
- [ ] Every `CalleeIfcCL` method writes only `pending_*` (R19).
- [ ] Every `@update_ff` block has explicit reset (R17).
- [ ] No interface calls inside `@update_ff` (R16).
- [ ] No state mutation outside `@update_ff` (R15).
- [ ] No `while` loops (R05, R21).
- [ ] Variable prefixes: `pending_*`, `next_*`, `state_*` (R_VAR).
- [ ] All message types are `@dataclass` (R28).
- [ ] Cross-component calls use CalleeIfcCL/CallerIfcCL (R26).
- [ ] All sub-component CalleeIfcCL ports are exposed or R30-waived.
