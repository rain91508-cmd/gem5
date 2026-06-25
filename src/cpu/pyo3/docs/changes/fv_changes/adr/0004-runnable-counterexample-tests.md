# ADR-0004: Runnable Test Case Counterexamples

**Date:** 2026-06-24
**Status:** Accepted

## Context

When the Z3 prover finds a counterexample (`solver.check() == sat`), it currently extracts raw Z3 model values as strings:

```python
counterexample[f"input.{k}"] = str(val)
counterexample[f"state.{k}"] = f"CL={cl_val}, RTL={rtl_val}"
counterexample[f"MISMATCH.{k}"] = f"CL={cl_val}, RTL={rtl_val}"
```

This is sufficient for simple debugging but requires the developer to manually decode BitVec values, reconstruct the input scenario, and write a test harness to reproduce the issue.

## Decision

Counterexample extraction will produce a **runnable Python test case** that reproduces the mismatch. The generated test will:

1. Import the CL and RTL model classes
2. Instantiate both models with the FVConfig parameters
3. Set initial state to the counterexample's pre-state values
4. Apply the counterexample's input values
5. Run `sim_tick()` on both models
6. Assert that the mismatched fields match (the assertion will fail, demonstrating the bug)

### Generated Test Format

```python
# Auto-generated counterexample test — CL↔RTL mismatch
# Source: btb_fv_config.py
# Mismatched fields: entries_0_0_valid, entries_0_0_tag

from o3.btb_cl import BTBCL
from o3_rtl.btb_rtl import BTBRTL
from pymtl3 import *

def test_counterexample():
    # Model parameters
    params = {"cfg_num_entries": 4, "cfg_assoc": 2, "cfg_tag_bits": 4}

    # Instantiate models
    cl = BTBCL()
    cl.elaborate()
    cl.apply(DefaultPassGroup())

    rtl = BTBRTL(**params)
    rtl.elaborate()
    rtl.apply(DefaultPassGroup())

    # Set initial state (from counterexample)
    # CL state
    cl.entries[0][0].valid = False   # counterexample: CL=False, RTL=True
    cl.entries[0][0].tag = 0x3
    # ... all state fields ...

    # RTL state
    rtl.entries[0][0].valid @= True
    rtl.entries[0][0].tag @= 0x3
    # ... all state fields ...

    # Apply inputs
    rtl.access_req_val @= True
    rtl.access_req_pc @= 0x1A
    # ... all input fields ...

    # Advance one cycle
    cl.sim_tick()
    rtl.sim_tick()

    # Assert equivalence (these will fail, showing the mismatch)
    assert cl.entries[0][0].valid == rtl.entries[0][0].valid, \
        f"MISMATCH entries_0_0_valid: CL={cl.entries[0][0].valid}, RTL={rtl.entries[0][0].valid}"
    assert cl.entries[0][0].tag == rtl.entries[0][0].tag, \
        f"MISMATCH entries_0_0_tag: CL={cl.entries[0][0].tag}, RTL={rtl.entries[0][0].tag}"
```

### Implementation

1. Add a `_generate_counterexample_test()` function in `prover.py` that takes the Z3 model and FVConfig and produces the test source
2. The function decodes Z3 values: `Bool` → `True`/`False`, `BitVec` → hex integer
3. The function uses `ArraySpec` to reconstruct array element access patterns (e.g., `entries[i][j].field`)
4. The generated test is written to a file (e.g., `counterexample_test.py`) and printed to stdout
5. The existing raw counterexample dict is preserved for programmatic consumption

## Consequences

- **Positive**: Developers can immediately run the test to reproduce the mismatch, without manual reconstruction.
- **Positive**: The generated test serves as a regression test once the bug is fixed.
- **Positive**: The test is self-documenting — it shows exactly what inputs and state produce the mismatch.
- **Negative**: The generated test may not be directly runnable if the CL model's state is not directly settable (e.g., computed properties, private attributes). This is a limitation of the CL model's Python API, not the counterexample generator. The raw counterexample dict remains available as fallback.
- **Negative**: For models with large state (hundreds of fields), the generated test will be verbose. A `--compact` flag could elide fields that match.

### Limitation: Directly-Settable State Requirement

The generated test sets CL state via direct attribute assignment (e.g., `cl.entries[0][0].valid = False`) and RTL state via `@=` (e.g., `rtl.entries[0][0].valid @= True`). This requires:

1. **CL state attributes are settable** — not computed properties, not read-only descriptors. CL models that derive state from other state (e.g., `count = len(entries)`) cannot be directly set.
2. **RTL state signals are assignable** — the RTL model must expose its state registers as assignable signals (standard PyMTL3 RTL pattern via `@=`).

If either condition fails, the generated test will raise an `AttributeError` or `TypeError` at runtime. In this case, the user falls back to the raw counterexample dict (preserved as comments in the test file) and manually reconstructs the state-setting logic. The test generator detects common failure patterns (e.g., `property` objects, `@cached_property`) and emits a warning comment, but does not attempt to work around them — the CL model's API design is the user's responsibility.
