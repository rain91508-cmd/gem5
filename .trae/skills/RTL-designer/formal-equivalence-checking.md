# Formal Equivalence Checking: PyMTL3 CL vs RTL

A guide for LLMs to prove (or disprove) functional equivalence between a
PyMTL3 CL model and its RTL counterpart using Z3 SMT solving.

## Overview

This guide describes how to mathematically prove that a CL model and an RTL
model produce identical next-states and outputs for **all possible states and
inputs** — not just tested ones. The approach uses Z3's bitvector theory
(`BitVec`), which has identical modular-arithmetic semantics to PyMTL3 `Bits`.

### Two Verification Approaches

| Approach | When to Use | Automation Level |
|----------|------------|-----------------|
| **FV Config-Based (Primary)** | CL→RTL conversion produced an FV config file | Fully automated — `prove_with_config(config)` |
| **Manual Z3 Encoding (Fallback)** | No FV config available, or model is too complex for automation | Manual — hand-write Z3 transition functions |

The **FV config-based approach** is the primary flow. It uses a config file
(produced during CL→RTL conversion) that defines the CL↔RTL state mapping,
array specs, input mappings, and output mappings. The prover reads this config
and runs the Z3 proof automatically, checking both **state transition
equivalence** and **output equivalence** (per ADR-0006).

The **manual Z3 encoding** approach (described in the "Step-by-Step Workflow"
section below) is a fallback for when:
- No FV config file is available
- The automated CL→Z3 or RTL→Z3 translation hits unsupported patterns
- The model has extra RTL pipeline state requiring a refinement mapping

```
Primary Flow (FV Config-Based):
  CL Model → cl_checker --fv-strict → RTL Conversion → FV Config → prove_with_config()
  
Fallback Flow (Manual Z3):
  CL Model → Manual Z3 encoding ─┐
  RTL Model → Manual Z3 encoding ─┤→ Z3 Solver → PROVEN / COUNTEREXAMPLE
```

## Primary Flow: FV Config-Based (Automated)

### Prerequisites

1. **Z3 installed** — `python3 -c "import z3; print(z3.get_version_string())"`
2. **CL model passes `--fv-strict`** — `python -m cl_checker --fv-strict <cl_file>`
3. **RTL model translates to Verilog** — `pymtl3_to_verilog.py` succeeds
4. **FV config file generated** — Produced during CL→RTL conversion

### FV Config File Format

The FV config is a Python file defining a `CONFIG` dict:

```python
CONFIG = {
    "cl_class_path": "o3.btb_cl.BTBCL",
    "rtl_class_path": "o3_rtl.btb_rtl.BTBRTL",
    "params": {"cfg_num_entries": 4, "cfg_assoc": 2, ...},
    "state_mappings": [
        {"cl_name": "entries", "rtl_name": "entries",
         "is_array": True, "array_spec": "entries"},
    ],
    "array_specs": [
        {"cl_name": "entries", "dim1": 2, "dim2": 2,
         "fields": ["valid", "tag", "target", ...],
         "field_widths": {"valid": 0, "tag": 4, "target": 8, ...}},
    ],
    "input_mappings": [
        {"cl_method": "access_req",
         "rtl_signals": {"access_req_val": "req_valid", ...}},
    ],
    "output_mappings": [
        # Combinational read: method return fields ↔ RTL @update wires
        {"cl_method": "access_req",
         "return_fields": ["btb_access_hit", "btb_access_target", ...],
         "rtl_val": "access_resp_val",
         "rtl_rdy": "access_req_rdy",
         "method_args": {"pc": "access_req_pc", "type": "access_req_type", ...}},
        # Void method: only rdy is checked (no return value)
        {"cl_method": "update_req", "rtl_rdy": "update_req_rdy",
         "method_args": {...}},
        {"cl_method": "flush_req", "rtl_rdy": "flush_req_rdy"},
    ],
}
```

**`output_mappings` (ADR-0006):** Each entry maps a CL method's observable
outputs to RTL signals. Outputs are proof **GOALS** (negated and checked by
the solver via `Or(next_diff, output_diff)`), not assumptions. Only `val`
consistency (send-side) remains an assumption.

| Field | Description |
|-------|-------------|
| `cl_method` | Name of the CL method whose outputs are checked |
| `return_fields` | List of CL method return field names (omit for void methods) |
| `rtl_val` | RTL `val` signal name (SendIfcRTL output handshake, module-driven) |
| `rtl_rdy` | RTL `rdy` signal name (module-driven ready, e.g. `recv.rdy`) |
| `method_args` | Maps runtime method args to shared Z3 inputs — string (scalar), dict (struct fields), or int (constant for degenerate params) |

**Three output categories** (all are proof goals unless noted):
1. **Combinational read outputs** — method return values ↔ RTL `@update` wires
2. **SendIfcRTL output handshake** — `val`/`msg` are module-driven (goal)
3. **Status mirrors** — e.g. `alloc_out_valid` mirrors `recv.rdy` (goal)

> **Note:** Consumer-driven `send.rdy` is a free Z3 input — it must NOT appear
> in `output_mappings` (the module does not drive it).

### Running the Proof

The prover checks two kinds of equivalence:
1. **State transition equivalence** — CL and RTL produce the same next-state
2. **Output equivalence** (per ADR-0006) — CL method returns and RTL output
   signals match, and module-driven `val`/`rdy` handshakes match

```python
from fv_cl_rtl.auto.fv_config import FVConfig
from fv_cl_rtl.auto.prover import prove_with_config

config = FVConfig.load('btb_fv_config.py')
result = prove_with_config(config)

print(result.status)      # "proven" | "counterexample" | "unknown" | "error"
print(result.num_goals)   # number of state + output goals checked
```

Or via CLI:
```bash
python -m fv_cl_rtl.auto.prover --config btb_fv_config.py -I src/cpu/pyo3/pymtl3
```

### Expected Output

```
============================================================
Config-Based CL ↔ RTL Formal Equivalence Proof
============================================================
  CL:  o3.btb_cl.BTBCL
  RTL: o3_rtl.btb_rtl.BTBRTL

Step 1: Created 40 shared Z3 state variables
Step 2: Created 19 Z3 input variables
Step 3: Transition function built successfully
Step 4: Setting up equivalence proof (state + output goals)...
Step 5: Running Z3 solver...
  PROVEN: 12 goals — next states and outputs equivalent for all states/inputs.

============================================================
Status: PROVEN (12 goals)
============================================================
```

**Goal count = state goals + output goals.** For example:
- **BTB (12 goals):** state goals for each `entries[i][j].field` and
  `lru[i][j].way`, plus output goals for 8 `access_resp_msg_*` fields,
  `access_resp_val`, `update_req_rdy`, `flush_req_rdy`
- **StorageManager (17 goals):** state goals for `state_data`, `state_nxt_ptr`,
  `state_head`, `state_tail`, `state_count`, `state_free_head`, plus output
  goals for 7 void-method `rdy` signals and 8 combinational read returns
  (`is_empty`, `head`, `tail`, `count`, `get_oldest`, `free_head`,
  `next_ptr`, `depth`)

### Generating the FV Config During CL→RTL Conversion

The FV config is generated as part of the CL→RTL conversion process.
When converting a CL model to RTL, the converter should also produce
an FV config file that captures:

1. **All state variables** — Map each CL state variable to its RTL counterpart
2. **Array specs** — For 2D arrays (e.g., `entries[set][way]`), specify
   dimensions and field layouts
3. **Input mappings** — Map each CL CalleeIfcCL method to RTL input signals
4. **Output mappings** — Map each CL method's return fields and module-driven
   `val`/`rdy` to RTL signals (per ADR-0006). Include `method_args` for any
   method taking runtime arguments. Do NOT map consumer-driven `send.rdy`.
5. **Small parameters** — Use small values (4 entries, 2 ways, 8-bit addr)
   for Z3 tractability

**Rules:**
- Width 0 = Bool; other values = BitVec(width)
- `dim1` and `dim2` must be derivable from `params` (e.g., `dim1 = cfg_num_entries // cfg_assoc`)
- `fields` must match the CL dataclass fields exactly
- `field_widths` must match the RTL BitStruct field widths
- Include `extra_rtl_state` for any RTL-only pipeline registers
- `method_args` takes three forms: string (scalar shared input), dict
  (struct field → shared input name), or int (constant for degenerate params,
  e.g. `tid: 0` when `cfg_num_threads=1`)
- If the CL state uses an `EntryType` dataclass, provide `cfg_entry_factory()`
  returning a fresh all-zero entry dict (must match RTL's `EntryType(0)` reset)

### When the Primary Flow Fails

| Failure Mode | Cause | Solution |
|-------------|-------|----------|
| `cl_checker --fv-strict` fails | CL model has Z3-incompatible patterns | Fix violations (range bounds, while loops, comprehensions, etc.) |
| `pymtl3_to_verilog.py` fails | RTL not synthesizable | Fix RTLIR errors (MultiWriter, If(), slice bounds) |
| Z3 returns `unknown` | Model too complex for Z3 timeout | Reduce parameters, increase timeout, or use manual approach |
| Z3 returns `counterexample` | CL and RTL actually differ | Fix the bug in CL or RTL, then re-run |
| FV config missing fields | Incomplete config | Regenerate config with all state/input/output mappings |
| Counterexample on an output goal | CL method return or RTL `val`/`rdy` mismatch | Check the offending `output_mappings` entry; verify combinational `@update` logic and `rdy` derivation in RTL |
| Sort mismatch (`BitVec + ArithRef`) | Mixing Z3 `BitVec` with Python `int` in arithmetic | Wrap constants with `BitVecVal(n, width)`; ensure all operands are `BitVec` of the same width |
| Missing `output_mappings` in config | Outputs not verified — only state equivalence proven | Add `output_mappings` for every observable output (method returns + module-driven `val`/`rdy`) |
| `send.rdy` mapped in `output_mappings` | Consumer-driven ready treated as a goal | Remove it — `send.rdy` is a free input the module does not drive |
| Missing `method_args` for parameterized method | Z3 cannot call the CL method (missing runtime args) | Add `method_args` (string/dict/int per the schema) for each method taking args |

If the primary flow cannot be made to work, fall back to the **Manual Z3
Encoding** approach described in the "Step-by-Step Workflow" section below.

### Non-Goals (Out of Scope)

The FV tool verifies **one-step safety equivalence** only. The following are
explicitly out of scope:

- **Liveness / deadlock freedom** — Z3 is an SMT solver, not a model checker. It proves one-step state/output/rdy equivalence, not temporal properties like "the BTB always eventually accepts a request" or "every `alloc` eventually returns a valid index." Liveness verification requires IC3/PDR or bounded model checking with induction — a different tool category. For liveness, use simulation-based checks (the `block_testplan/` directory contains test plans) as a complementary approach. Do not attempt to add liveness to `prove_with_config()` without a separate ADR.
- **Pipeline register internal correctness** — Pipeline registers (extra RTL state with no CL counterpart) are excluded by `common_keys` intersection (ADR-0002). Their correctness is inferred from shared-state matching. Exception: redundant flags (functionally derived, not delayed) are verified via `redundant_state_invariants` (ADR-0008).
- **CL model correctness vs. an external spec** — The CL model is the golden reference. If the CL is wrong, the proof is meaningless (ADR-0002 "Negative" consequence). CL-internal correctness properties can be expressed via CL `assert` statements (lifted per ADR-0007) or `state_invariants` (ADR-0001).
- **Multi-cycle input protocols** — The current `InputMapping` assumes single-cycle val/rdy. A request that takes 2 cycles to assert is not modeled.
- **Parameterized verification across array sizes** — The config fixes one parameterization. Verifying `cfg_assoc ∈ {2,4,8}` requires three separate proof runs.
- **Compositional / hierarchical verification** — Each `prove_with_config` call covers one module. No assume-guarantee reasoning across module boundaries.

### Design Rationale (ADRs)

The FV tool's design is documented in six accepted ADRs (plus two new ones from this review). When making edge-case decisions, consult the ADR for the rationale:

| ADR | Decision | When to Consult |
|-----|----------|-----------------|
| [ADR-0001](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0001-declarative-state-invariants.md) | Invariants are declarative in FVConfig (not hand-written Z3) | Adding a new invariant pattern; deciding antecedent vs. goal |
| [ADR-0002](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0002-pipeline-verification-no-new-machinery.md) | Pipeline verification needs no new machinery (`common_keys` auto-excludes extra RTL state) | Handling pipeline registers, skid buffers; understanding the redundant-flag exception (ADR-0008) |
| [ADR-0003](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0003-handshake-equivalence.md) | (Superseded by ADR-0006) Originally placed rdy in antecedent | Historical context only — do not follow this design |
| [ADR-0004](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0004-runnable-counterexample-tests.md) | Counterexamples produce runnable Python tests | Implementing counterexample generation; understanding the "directly settable state" limitation |
| [ADR-0005](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0005-cl-translator-builtins.md) | Which CL builtins are translatable to Z3 | Adding new builtins; understanding `NotImplementedError` paths |
| [ADR-0006](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0006-output-verification-as-goal.md) | Output/rdy equivalence are proof goals, not assumptions | Adding output mappings; understanding the proof structure |
| [ADR-0007](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0007-cl-assert-lifting.md) | CL asserts are lifted with context-dependent semantics | Writing CL asserts; understanding antecedent vs. goal semantics |
| [ADR-0008](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0008-redundant-state-invariants.md) | Redundant RTL flags are verified as proof goals | Adding `redundant_state_invariants`; understanding the ADR-0002 exception |

---

## Fallback Flow: Manual Z3 Encoding

Use this approach when the FV config-based flow is not available or fails.
This requires manually writing Z3 transition functions for both CL and RTL
models.

### Overview

```
                    Z3 SMT Solver
                         |
         ┌───────────────┼───────────────┐
         ▼                               ▼
   CL Transition                   RTL Transition
   Function (Z3)                   Function (Z3)
         │                               │
         ▼                               ▼
   CL Next State                   RTL Next State
         │                               │
         └───────────┬───────────────────┘
                     ▼
            Equivalence Check:
            ∀ state, input.
              CL_next == RTL_next ∧ CL_out == RTL_out
                     │
           ┌─────────┴─────────┐
           ▼                   ▼
        unsat                sat
     (PROVEN equiv)     (counterexample found)
```

## Prerequisites

1. **Z3 installed** — `python3 -c "import z3; print(z3.get_version_string())"`
2. **RTL model translates to Verilog** — Run `pymtl3_to_verilog.py` first to
   catch synthesizability issues before attempting formal verification.
3. **CL and RTL share the same effective behavior** — Same operations, same
   priority ordering, same state invariants. The RTL is a faithful conversion
   of the CL per the RTL-designer skill.

## The Wrapper Concept

There are **two levels** of "wrapper", serving different verification approaches:

### Level 1: Shared Z3 Encoding (for Z3 formal verification)

**No actual Python wrapper class is needed.** The Z3 prover does not run the
CL or RTL Python code — it encodes the *transition function* directly as Z3
constraints. The "wrapper" here is the shared Z3 state encoding: both CL and
RTL state variables map to the same Z3 `BitVec`/`Bool` variables.

The only requirement is that the CL and RTL have **mappable state**:

1. **Accept the same inputs** (same bit widths, same field semantics)
2. **Produce the same outputs** (same response fields)
3. **Have mappable state** (every CL state variable maps to an RTL register)

The Z3 prover encodes the transition function once (shared logic), and the
equivalence proof checks that applying this function to two copies of the
state (CL and RTL) produces identical next-states. Since PyMTL3 `Bits` and
Z3 `BitVec` have identical modular arithmetic, this encoding is faithful.

### Level 2: CL Wrapper Class (for co-simulation and CrossHair)

When using **co-simulation** or **CrossHair's `diff_behavior`**, you need an
actual Python class that wraps the CL model and exposes the same Bits-typed
methods as the RTL model. This allows driving both models with identical
`Bits`-typed inputs and comparing `Bits`-typed outputs.

```python
# CL Wrapper — adapts CL dataclass interface to RTL Bits interface
class BTBCLWrapper:
    """Wraps BTBCL to expose Bits-typed methods matching BTBRTL."""

    def __init__(self, cl_model, EntryBits, ReqBits, RespBits, **params):
        self.cl = cl_model
        self.EntryBits = EntryBits
        self.ReqBits = ReqBits
        self.RespBits = RespBits
        # ... apply passes, sim_reset ...

    def access(self, req: ReqBits) -> RespBits:
        """Convert Bits request → CL dataclass, call CL, convert back."""
        cl_req = BTBAccessReq(
            btb_access_pc=int(req.pc),
            btb_access_type=int(req.branch_type),
            # ...
        )
        cl_resp = self.cl.access_req(cl_req)
        # Convert CL dataclass response → Bits response
        return self.RespBits(
            hit=Bits1(int(cl_resp.btb_access_hit)),
            target=mk_bits(self.addr_bits)(cl_resp.btb_access_target),
            # ...
        )

    def update(self, req: ReqBits):
        """Convert Bits request → CL dataclass, call CL."""
        cl_req = BTBUpdateReq(
            btb_update_pc=int(req.pc),
            btb_update_target=int(req.target),
            # ...
        )
        self.cl.update_req(cl_req)

    def flush(self):
        self.cl.flush_req()

    def tick(self):
        self.cl.sim_tick()
```

**When to create a CL wrapper class:**

| Verification Method | CL Wrapper Needed? | Why |
|---------------------|:------------------:|-----|
| Z3 formal proof | No | Z3 encodes transition function directly; doesn't run Python code |
| Co-simulation | **Yes** | Both models must accept identical Bits-typed inputs and produce comparable Bits-typed outputs |
| CrossHair `diff_behavior` | **Yes** | CrossHair compares two Python functions with matching signatures; wrapper normalizes CL↔RTL interface |
| Bounded exhaustive testing | **Yes** | Test harness drives both models with the same operation sequence |

### Shared BitStruct Definitions (the interface contract)

Regardless of verification method, define shared BitStructs that describe the
interface contract between CL and RTL. These serve as the type definitions
for the RTL model and as the conversion targets for the CL wrapper:

```python
# Shared BitStructs — the interface contract
from pymtl3 import *

@bitstruct
class EntryBits:
    valid: Bits1
    tag:   Bits4
    target: Bits8
    # ...

@bitstruct
class AccessReqBits:
    req_valid: Bits1
    pc: Bits8
    # ...

# RTL model uses these natively.
# CL wrapper converts to/from these at the interface boundary.
# Z3 prover encodes state fields matching these (as BitVec/Bool).
```

## Step-by-Step Workflow

### Step 1: Verify RTL Synthesizability

Before formal verification, ensure the RTL model can be translated to Verilog.
This catches common RTLIR issues early.

```bash
python3 pymtl3_to_verilog.py o3_rtl.btb_rtl BTBRTL \
    -I src/cpu/pyo3/pymtl3 \
    --params "cfg_num_entries=4,cfg_assoc=2,..."
```

If translation fails, fix the RTL first (see "Common RTL Pitfalls" below).
Do not attempt formal verification on non-synthesizable RTL.

### Step 2: Define the Parameter Configuration

Choose **small parameters** for Z3 tractability. Z3 must reason about all
possible states × all possible inputs, so the state space must be manageable.

```python
# Good for Z3 (small state space)
NUM_ENTRIES = 4    # 2 sets × 2 ways
TAG_BITS = 4
ADDR_BITS = 8

# Too large for Z3 (will timeout)
NUM_ENTRIES = 64
TAG_BITS = 64
ADDR_BITS = 64
```

**Rule of thumb:** Total state bits ≤ ~100 for Z3 to complete in <30 seconds.
Total = (entries × fields_per_entry) + lru + control flags.

### Step 3: Encode State as Z3 Variables

Map every CL/RTL state element to Z3 variables. Use:
- **`Bool`** for 1-bit flags (valid, is_call, etc.) — avoids sort-mismatch errors
- **`BitVec`** for multi-bit data (tag, target, count, way indices)

```python
from z3 import BitVec, Bool, BitVecVal, BoolVal

def mk_state(prefix):
    st = {}
    for s in range(NUM_SETS):
        for w in range(ASSOC):
            p = f"{prefix}_e{s}{w}"
            st[f"e{s}{w}_valid"] = Bool(f"{p}_v")        # Bool for flags
            st[f"e{s}{w}_tag"] = BitVec(p + "_t", TAG_BITS)  # BitVec for data
            st[f"e{s}{w}_target"] = BitVec(p + "_tgt", ADDR_BITS)
            # ...
    return st
```

**Critical:** Do NOT use `BitVec(1)` for boolean flags and then combine with
`&`/`|` and Z3 `==` comparisons — this causes sort-mismatch errors. Use `Bool`
for all 1-bit control signals.

### Step 4: Encode Inputs as Z3 Variables

```python
def mk_inputs(prefix):
    inp = {}
    inp["flush_val"] = Bool(f"{prefix}_fv")
    inp["update_val"] = Bool(f"{prefix}_uv")
    inp["update_pc"] = BitVec(f"{prefix}_upc", ADDR_BITS)
    inp["access_val"] = Bool(f"{prefix}_av")
    inp["access_pc"] = BitVec(f"{prefix}_apc", ADDR_BITS)
    # ...
    return inp
```

### Step 5: Encode the Transition Function

Encode the **effective transition** (`state + input → next_state`) as Z3
constraints. This is the core of the proof.

Key principles:
1. **Default to current state**: `ns[k] = state[k]` for all keys
2. **Conditional overrides**: Use Z3 `If(condition, new_value, current_value)`
3. **Priority ordering**: flush > update > access (match CL/RTL priority)
4. **Shared logic**: If CL and RTL implement the same algorithm, the transition
   function is identical — this IS the proof that they're equivalent.

```python
def next_state(state, inp):
    ns = {}
    # 1. Default: next state = current state
    for k, v in state.items():
        ns[k] = v

    # 2. Compute priorities
    do_flush = inp["flush_val"]
    do_update = And(inp["update_val"], Not(do_flush))
    do_access = And(inp["access_val"], Not(do_flush), Not(do_update))

    # 3. Apply flush (highest priority)
    for s in range(NUM_SETS):
        for w in range(ASSOC):
            ns[f"e{s}{w}_valid"] = If(do_flush, BoolVal(False),
                                       ns[f"e{s}{w}_valid"])

    # 4. Apply update (second priority)
    for s in range(NUM_SETS):
        is_this_set = (upd_set == BitVecVal(s, SET_BITS))
        found, match_way = find_way_in_set(state, s, upd_tag)
        target_way = If(found, match_way, state[f"lru{s}_{ASSOC-1}"])

        for w in range(ASSOC):
            is_target = (target_way == BitVecVal(w, WAY_BITS))
            write = And(do_update, is_this_set, is_target)
            ns[f"e{s}{w}_valid"] = If(write, BoolVal(True),
                                       ns[f"e{s}{w}_valid"])
            ns[f"e{s}{w}_tag"] = If(write, upd_tag, ns[f"e{s}{w}_tag"])
            # ...

    # 5. Apply access MRU (lowest priority)
    # ...
    return ns
```

### Step 6: Encode the Output Function

Encode the combinational output (e.g., access response) as Z3 constraints.
This is separate from the state transition.

```python
def compute_access_output(state, inp):
    acc_set = compute_set_idx(inp["access_pc"])
    acc_tag = compute_tag(inp["access_pc"])

    hit = BoolVal(False)
    hit_target = BitVecVal(0, ADDR_BITS)
    # ...

    for s in range(NUM_SETS):
        is_this_set = (acc_set == BitVecVal(s, SET_BITS))
        for w in range(ASSOC):
            way_hit = And(state[f"e{s}{w}_valid"],
                          state[f"e{s}{w}_tag"] == acc_tag)
            take = And(is_this_set, way_hit)
            hit = Or(hit, take)
            hit_target = If(take, state[f"e{s}{w}_target"], hit_target)
            # ...

    return {"hit": And(inp["access_val"], hit), "target": hit_target, ...}
```

### Step 7: Run the Equivalence Proof

```python
def prove_equivalence():
    solver = Solver()
    solver.set("timeout", 30000)  # 30 second timeout

    cl_state = mk_state("cl")
    rtl_state = mk_state("rtl")
    inp = mk_inputs("inp")

    # Coupling invariant: CL state == RTL state
    state_equiv = And(*[cl_state[k] == rtl_state[k] for k in cl_state])

    # Compute next states (using the shared transition function)
    cl_ns = next_state(cl_state, inp)
    rtl_ns = next_state(rtl_state, inp)

    # Check: can next states differ?
    next_diff = Or(*[cl_ns[k] != rtl_ns[k] for k in cl_ns])

    solver.push()
    solver.add(state_equiv)
    solver.add(next_diff)

    result = solver.check()
    if result == unsat:
        print("PROVEN: Next states are equivalent for all states/inputs.")
    elif result == sat:
        m = solver.model()
        print("COUNTEREXAMPLE FOUND:")
        # Print the failing state and input
        # ...
    solver.pop()
```

### Step 8: Verify with Bug Injection

To confirm the prover can detect real bugs, inject a deliberate bug and verify
Z3 finds a counterexample.

```python
def prove_with_injected_bug():
    # Buggy CL: uses lru[0] (MRU) instead of lru[ASSOC-1] (LRU) for eviction
    lru_way_bug = cl_state[f"lru{s}_{0}"]  # BUG: position 0
    target_way = If(found, match_way, lru_way_bug)
    # ... rest of transition ...

    # Check: does buggy CL differ from correct RTL?
    # Z3 should return sat with a concrete counterexample
```

## Z3 ↔ PyMTL3 Bits Compatibility

PyMTL3 `Bits` and Z3 `BitVec` have **identical modular arithmetic semantics**:

| Operation | PyMTL3 Bits | Z3 BitVec | Match? |
|-----------|-------------|-----------|:------:|
| Addition (modular) | `Bits8(200) + Bits8(100) = 44` | `BitVecVal(200,8) + BitVecVal(100,8) = 44` | ✓ |
| Bitwise AND/OR/XOR | `Bits8(0xF0) & Bits8(0x0F) = 0` | Same | ✓ |
| Comparison | `Bits8(5) < Bits8(10) = True` | Same | ✓ |
| Shift | `Bits8(0x80) >> 4 = 0x08` | `LShR` (logical) matches | ✓ |
| Overflow | Raises `ValueError` | Wraps silently | ✓* |

\* With bit-width-constrained inputs (the assumption stated in the task),
overflow never occurs, so the difference is irrelevant.

**Key mapping:**
- PyMTL3 `entry.valid & (entry.tag == tag)` → Z3 `And(state["valid"], state["tag"] == tag)`
- PyMTL3 `s.lru[set][-1]` (LRU way) → Z3 `state[f"lru{set}_{ASSOC-1}"]`
- PyMTL3 `if/elif/else` with `@=`/`<<=` → Z3 `If(condition, then, else)`

## Common Z3 Pitfalls

### 1. Sort Mismatch: Bool vs BitVec(1)

**Problem:** Mixing `BitVec(1)` with `Bool` in `&`/`|`/`If()`.

```python
# WRONG — sort mismatch
valid = BitVec("v", 1)  # BitVec(1)
tag_match = (tag == my_tag)  # Bool
match = valid & tag_match  # ERROR: sort mismatch

# CORRECT — use Bool for flags
valid = Bool("v")  # Bool
tag_match = (tag == my_tag)  # Bool
match = And(valid, tag_match)  # OK
```

**Rule:** Use `Bool` for all 1-bit control signals. Use `BitVec` only for
multi-bit data. This matches PyMTL3's semantics where `Bits1` is used for
flags but Z3's `Bool` is cleaner for boolean logic.

### 2. If() vs if/elif/else

In Z3, `If(cond, then, else)` is an **expression**, not a statement. In
PyMTL3 RTL, `if/elif/else` are **Python statements** that assign with `@=`/`<<=`.

**Z3 (transition function):**
```python
ns["valid"] = If(do_write, BoolVal(True), ns["valid"])
```

**PyMTL3 RTL (@update_ff):**
```python
if do_write:
    s.valid <<= Bits1(1)
```

Do not confuse these. The Z3 prover encodes the transition as Z3 expressions;
the RTL model uses Python control flow.

### 3. Symbolic Array Indexing

Z3 cannot use a symbolic `BitVec` as a Python dict/list index. For small
arrays, unroll into explicit per-element MUX:

```python
# WRONG — can't index with symbolic BitVec
way = target_way  # BitVec
ns[f"entry{way}"] = new_entry  # ERROR

# CORRECT — unroll into per-element If
for w in range(ASSOC):
    is_target = (target_way == BitVecVal(w, WAY_BITS))
    ns[f"entry{w}"] = If(is_target, new_entry, ns[f"entry{w}"])
```

### 4. Timeout Handling

Z3 may return `unknown` on large state spaces. Mitigation:
- Reduce parameters (fewer entries, fewer bits)
- Increase timeout: `solver.set("timeout", 60000)`
- Split the proof: prove individual operations separately

## Handling Extra RTL States (Pipelining, Skid Buffers, Etc.)

When the RTL model has **extra internal states** not present in the CL model
(e.g., pipeline registers, skid buffers, valid flags for timing), the simple
approach of `state_equiv = And(*[cl[k] == rtl[k] for k in cl])` **fails**
because the state spaces don't match.

This is the classic **refinement** problem in formal verification: the RTL is
an implementation that refines the CL specification, with extra microarchitectural
state for timing.

### The Problem

```
CL State:                    RTL State (pipelined):
  entries[set][way]            entries[set][way]      ← shared (architectural)
  lru[set][pos]                lru[set][pos]           ← shared (architectural)
                               resp_pipe_reg          ← RTL-only (pipeline)
                               resp_pipe_valid        ← RTL-only (pipeline)
                               update_pipe_reg        ← RTL-only (pipeline)
```

The coupling invariant `cl_state == rtl_state` cannot be written — they have
different fields. Z3 would report a trivial counterexample where the
pipeline registers hold arbitrary values.

### Solution: Refinement Mapping

Define an **abstraction function** that projects RTL state to CL-comparable
state, discarding the extra pipeline registers:

```python
def abstract_rtl_state(rtl_state):
    """Project RTL state to CL-comparable architectural state.
    Discards pipeline registers, skid buffers, and other timing-only state."""
    cl_compatible = {}
    for k in ["entries", "lru"]:  # architectural state only
        cl_compatible[k] = rtl_state[k]
    return cl_compatible
```

The proof structure changes from:

```
PROVE:  cl_state == rtl_state  →  cl_next == rtl_next
```

to:

```
PROVE:  abstract(cl_state) == abstract(rtl_state)  →
        abstract(cl_next) == abstract(rtl_next)
```

### Three Cases of Extra RTL State

#### Case 1: Pipeline registers on output path (latency mismatch)

**Example:** RTL registers the access response for timing, so the response
appears 1 cycle later than in the CL model.

```
CL:  access(pc) → resp (same cycle)
RTL: access(pc) → pipeline_reg → resp (next cycle)
```

**Solution: Output alignment via delay unrolling.** Compare CL's output at
cycle N with RTL's output at cycle N+1.

```python
def prove_with_output_pipeline():
    # CL produces output immediately
    cl_out = compute_access_output(cl_state, inp)

    # RTL produces output from PREVIOUS cycle's pipeline register
    # (the pipeline reg holds last cycle's combinational result)
    rtl_out = rtl_state["resp_pipe_reg"]  # registered output

    # The RTL's NEW pipeline register content (for next cycle) = this cycle's
    # combinational result
    rtl_pipe_next = compute_access_output_rtl(rtl_state, inp)

    # Proof: CL output this cycle == RTL pipeline register content
    #        (because RTL pipeline reg was loaded last cycle with equivalent input)
    out_diff = Or(*[cl_out[k] != rtl_out[k] for k in cl_out])

    # Coupling invariant:
    #   abstract(cl_state) == abstract(rtl_state)
    #   AND cl_out_prev == rtl_pipe_reg   (output alignment)
    state_and_output_equiv = And(
        abstract(cl_state) == abstract(rtl_state),
        And(*[cl_out_prev[k] == rtl_state[f"resp_pipe_{k}"] for k in cl_out_prev]),
    )

    solver.add(state_and_output_equiv)
    solver.add(next_diff)  # abstract(cl_next) != abstract(rtl_next)
    # ... check unsat ...
```

#### Case 2: Pipeline registers on input/state path (multi-cycle commit)

**Example:** RTL buffers update requests in a pipeline register, committing
to architectural state 1 cycle later than the CL model.

```
CL:  update(req) → entries modified (same cycle, via @update_ff)
RTL: update(req) → update_pipe_reg → entries modified (next cycle)
```

**Solution: Multi-step unrolling.** Unroll the RTL transition function N
times (where N = pipeline depth) and compare the architectural state after
N RTL cycles with 1 CL step.

```python
def prove_with_state_pipeline(rtl_pipe_depth=2):
    # CL: one step
    cl_ns = cl_next_state(cl_state, inp)

    # RTL: unroll N steps (pipeline must drain)
    rtl_state_n = rtl_state
    for i in range(rtl_pipe_depth):
        rtl_state_n = rtl_next_state(rtl_state_n, inp if i == 0 else no_op_input)

    # Compare architectural (abstracted) state
    next_diff = Or(*[
        abstract(cl_ns)[k] != abstract(rtl_state_n)[k]
        for k in cl_ns if k in architectural_state
    ])
    # ... check unsat ...
```

**Key constraint:** During the N unrolled cycles, no new conflicting
operations can arrive (or they must be accounted for). This is typically
proven under a "no new input" assumption, or with explicit stall logic.

#### Case 3: Extra valid/bubble flags (no latency change)

**Example:** RTL adds `head_valid` flag that the CL doesn't have, but the
behavior through the interface is identical.

```
CL:  entries[0] is valid iff entries[0].valid == True
RTL: entries[0] is valid iff (entries[0].valid AND head_valid) == True
```

**Solution: Invariant-based abstraction.** Define an invariant that
constrains the extra RTL state, then prove equivalence under that invariant.

```python
def rtl_invariant(rtl_state):
    """Invariant constraining RTL-only state."""
    # head_valid is redundant: it's always consistent with entries[0].valid
    return rtl_state["head_valid"] == rtl_state["e00_valid"]

def prove_with_invariant():
    state_equiv = And(
        abstract(cl_state) == abstract(rtl_state),
        rtl_invariant(rtl_state),  # constrain extra RTL state
    )
    # ... rest of proof ...
```

### Decision Flowchart

```
Does RTL have extra state vs CL?
│
├── NO → Use simple approach (this guide's main workflow)
│         state_equiv = cl_state == rtl_state
│
└── YES → What kind of extra state?
    │
    ├── Output pipeline registers (latency on response)
    │   → Output alignment: compare CL cycle N output with RTL cycle N+k output
    │
    ├── Input/state pipeline registers (multi-cycle commit)
    │   → Multi-step unrolling: unroll RTL N times, compare architectural state
    │
    ├── Redundant flags (no behavior change)
    │   → Invariant-based: add invariant constraining extra state
    │
    └── Skid buffers / FIFOs (buffering for timing)
        → Combination: abstraction function + invariant + output alignment
```

### Practical Guidance

1. **Identify the pipeline depth.** How many cycles does the RTL take to
   produce the same result as one CL step? This is the unrolling factor.

2. **Define the abstraction function.** Which RTL state fields are
   "architectural" (map to CL state) and which are "microarchitectural"
   (pipeline/skid/timing-only)?

3. **Define the coupling invariant.** Beyond `abstract(cl) == abstract(rtl)`,
   what relationships must hold between CL and RTL states? (e.g., "RTL
   pipeline register holds the response CL would have produced last cycle")

4. **Handle back-to-back operations carefully.** If the RTL pipeline is
   depth N, can a new operation arrive while the previous is still in flight?
   If yes, the proof must account for overlapping operations (much harder).
   If no (stall-based), the proof is simpler.

5. **Start without pipeline, then add it.** First prove equivalence for
   a non-pipelined RTL (or a config where pipeline depth = 0). Then add
   the pipeline and prove the refinement holds. This isolates pipeline
   bugs from logic bugs.

### Example: BTB with 1-Cycle Response Pipeline

```python
# RTL adds a response pipeline register for timing
# CL returns access response immediately
# RTL returns access response 1 cycle later

def mk_rtl_state_with_pipe(prefix):
    st = mk_state(prefix)  # architectural state (same as CL)
    # Extra RTL-only state:
    st["resp_pipe_hit"] = Bool(f"{prefix}_rp_hit")
    st["resp_pipe_target"] = BitVec(f"{prefix}_rp_tgt", ADDR_BITS)
    # ... other response fields ...
    return st

def abstract_rtl(rtl_state):
    """Project RTL state to CL-comparable architectural state."""
    return {k: v for k, v in rtl_state.items() if not k.startswith("resp_pipe_")}

def prove_with_response_pipeline():
    cl_state = mk_state("cl")
    rtl_state = mk_rtl_state_with_pipe("rtl")
    inp = mk_inputs("inp")

    # Coupling invariant:
    #   1. Architectural states match
    #   2. RTL pipeline holds what CL would output (alignment)
    cl_out = compute_access_output(cl_state, inp)

    state_equiv = And(
        And(*[abstract_rtl(cl_state)[k] == abstract_rtl(rtl_state)[k]
              for k in cl_state if not k.startswith("resp_pipe_")]),
        # Pipeline alignment: RTL's registered output = CL's current output
        # (This is the invariant maintained across cycles)
    )

    # RTL next state: architectural update + pipeline register load
    rtl_ns = rtl_next_state_with_pipe(rtl_state, inp)
    cl_ns = cl_next_state(cl_state, inp)

    # Prove: architectural next-states match
    arch_next_diff = Or(*[
        abstract_rtl(cl_ns)[k] != abstract_rtl(rtl_ns)[k]
        for k in cl_ns if not k.startswith("resp_pipe_")
    ])

    solver.add(state_equiv)
    solver.add(arch_next_diff)
    # ... check unsat ...
```

**Important:** The coupling invariant for pipelined models is more complex
and may require **inductive proof** — proving that if the invariant holds
at cycle N, it also holds at cycle N+1. This is a standard technique in
formal verification called "invariant strengthening."

## State Invariants: Pruning Unreachable Counterexamples

Z3's one-step equivalence check quantifies over **all** states and inputs
that satisfy the coupling invariant.  If the invariant is too weak, Z3 may
produce counterexamples that violate obvious structural properties of the
model.  The most common example is an LRU replacement list: by construction
it is always a permutation of `0 .. assoc-1`, but the bare `state_equiv`
does not say so.  Z3 can then pick an impossible state such as
`lru = [1, 1]` and report a mismatch that would never occur in real
hardware.

### The LRU Permutation Invariant Pattern

For any state array whose elements are always a permutation of way indices,
assert the invariant on the pre-state:

```python
from z3 import And, ULT, UGE

def lru_permutation_invariant(state, num_sets, assoc):
    """Assert each LRU set is a permutation of 0..assoc-1."""
    constraints = []
    for s in range(num_sets):
        ways = [state[f"lru_{s}_{p}"] for p in range(assoc)]
        # Each element is in bounds
        for w in ways:
            constraints.append(UGE(w, 0))
            constraints.append(ULT(w, assoc))
        # Pairwise distinct
        for i in range(assoc):
            for j in range(i + 1, assoc):
                constraints.append(ways[i] != ways[j])
    return And(*constraints)
```

The invariant is **not** a property being proved; it is an assumption that
prunes unreachable states from the search.  It is valid only when:

1. The reset state satisfies it.
2. Every update to the array preserves it.

This is exactly what `cl_checker` rule **R_FV10** enforces:

- The array must be reset-initialized to a permutation (`list(range(assoc))`,
  `[i for i in range(assoc)]`, or `[0, 1, ..., assoc-1]`).
- The array may only be written inside helpers whose name contains
  `_mru_update` or `_lru_update`.
- `@update_ff` must not write the array directly (except in the reset
  branch).

When these conventions hold, the prover can automatically add the
permutation invariant and the proof is restricted to reachable states.

### In the Config-Based Prover

The BTB prover implements this automatically for any `array_spec` whose CL
name is `lru`:

```python
def _build_lru_invariant(state_vars, config):
    cfg_assoc = config.params.get("cfg_assoc", 2)
    if cfg_assoc <= 1:
        return BoolVal(True)

    constraints = []
    for aspec in config.array_specs:
        if aspec.cl_name != "lru":
            continue
        for i in range(aspec.dim1):
            positions = []
            for j in range(aspec.dim2):
                var = state_vars[aspec.flat_name(i, j, "way")]
                positions.append(var)
                constraints.append(UGE(var, BitVecVal(0, var.size())))
                constraints.append(ULT(var, BitVecVal(cfg_assoc, var.size())))
            for a_idx, a_var in enumerate(positions):
                for b_var in positions[a_idx + 1:]:
                    constraints.append(a_var != b_var)
    return And(*constraints)
```

It is added to the solver assumptions alongside `state_equiv`:

```python
state_equiv = And(*[cl_state[k] == rtl_state[k] for k in shared_state])
lru_invariant = _build_lru_invariant(shared_state, config)

solver.add(state_equiv)
solver.add(lru_invariant)
solver.add(next_diff)
```

### When to Add Your Own Invariant

Add a state invariant whenever the model has structural properties that are
preserved by every transition but are not implied by `state_equiv`:

| Structure | Invariant | Why Needed |
|-----------|-----------|------------|
| LRU/MRU list | Permutation of way indices | Prevents duplicate/out-of-range entries |
| FIFO head/tail | `0 <= head < depth`, `0 <= tail < depth`, size monotonic | Prevents out-of-bounds pointers |
| One-hot state | Exactly one bit set | Prevents invalid FSM encodings |
| Valid/allocated bitmap | Count matches occupancy | Prevents inconsistent buffer states |

**Rule of thumb:** If you can write an assertion that is true at reset and
preserved by every update, but Z3 does not know it, add it as a coupling
invariant.  This dramatically reduces false counterexamples and proof time.

### Limitations

Adding invariants changes the theorem from
"equivalent for all states" to "equivalent for all states satisfying the
invariant".  This is sound only if the invariant is truly inductive:

- It must hold in the reset state.
- Every transition of both CL and RTL must preserve it.

If the invariant is too strong (excludes reachable states), the proof may
miss real bugs.  If it is too weak, Z3 keeps returning spurious
counterexamples.  The `cl_checker` rules help by mechanically checking the
conventions that make common invariants inductive.

## Automation: Can the Z3 Flow Be Automated for Any CL/RTL Pair?

**Short answer:** The RTL side can be **fully automated**. The CL side requires
either a manually-written transition function or a structured CL model
convention. Full zero-intervention automation for arbitrary CL models is not
practical.

### What Can Be Automated

| Component | Automatable? | How |
|-----------|:------------:|-----|
| RTL state extraction | **Yes** | PyMTL3 elaboration exposes all `Wire`/`InPort`/`OutPort` with types |
| RTL transition function → Z3 | **Yes** | PyMTL3's `BehavioralRTLIR` already parses `@update`/`@update_ff` into AST nodes (`If`, `For`, `Assign`, `BinOp`, `Compare`, `Concat`, `ZeroExt`, `SignExt`, `Truncate`) that map 1:1 to Z3 operations |
| Input/output schema | **Yes** | `RecvIfcRTL`/`SendIfcRTL` interfaces define the I/O types automatically |
| Z3 boilerplate | **Yes** | State variables, input variables, solver setup, proof structure — all mechanical |
| Reset state extraction | **Yes** | Instantiate model, `sim_reset()`, read all signal values |
| Extra RTL state detection | **Yes** | Compare CL state schema vs RTL state schema; fields only in RTL = pipeline/skid state |
| CL transition function → Z3 | **Partial** | See below |

### RTLIR → Z3 Translation (Fully Automatable)

PyMTL3's `BehavioralRTLIR` AST has nodes that map directly to Z3:

| RTLIR Node | Z3 Equivalent |
|-----------|---------------|
| `If(cond, body, orelse)` | `If(cond_z3, then_z3, else_z3)` |
| `For(var, start, end, step, body)` | Python `for` loop (unrolled at elaboration time) |
| `Assign(targets, value, blocking)` | `ns[target] = value_z3` (`<<=` → next-state, `@=` → current-state wire) |
| `BinOp(left, op, right)` | `left_z3 + right_z3` (op: `+`, `-`, `*`, `&`, `\|`, `^`, `<<`, `>>`) |
| `Compare(left, op, right)` | `left_z3 == right_z3` (op: `==`, `!=`, `<`, `>`, `<=`, `>=`) |
| `Concat(values)` | `Z3 Concat(*values)` |
| `ZeroExt(nbits, value)` | `Z3 ZeroExt(nbits, value)` |
| `SignExt(nbits, value)` | `Z3 SignExt(nbits, value)` |
| `Truncate(nbits, value)` | `Z3 Extract(nbits-1, 0, value)` |
| `Number(value)` | `BitVecVal(value, width)` |
| `Attribute(value, attr)` | Field access on BitStruct (mapped to Z3 `Extract`) |
| `UnaryOp(op, operand)` | `~operand_z3` (op: `~`) |

A visitor class traversing the RTLIR AST can automatically generate the Z3
transition function. This is the **most valuable automation target** because
it eliminates the most error-prone manual step.

### CL Side: Why It's Harder

CL models use arbitrary Python that cannot be mechanically translated to Z3:

| CL Pattern | Why It's Hard for Z3 |
|-----------|---------------------|
| `CalleeIfcCL` methods with Python logic | Arbitrary Python — no RTLIR equivalent |
| Python `list`/`dict` state | Must be unrolled to individual Z3 variables |
| Python `@dataclass` state | Must be decomposed field-by-field to Z3 BitVec/Bool |
| Pending buffer pattern (`pending_*` → `next_*` → `state_*`) | The "effective transition" spans multiple update blocks and requires understanding the 5-layer timing |
| `@update_once` with method calls | Cross-component calls have no direct Z3 representation |
| Python control flow (`while`, `break`, exceptions) | Not synthesizable; no RTLIR parsing |

### Proposed Automation Architecture

```
┌─────────────────────────────────────────────────────────────┐
│          FV_CL_RTL Auto-Prover (Semi-Automated)              │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  1. RTL Analyzer (fully automated)                          │
│     ┌─────────────┐    ┌──────────────┐    ┌────────────┐  │
│     │ Elaborate   │───▶│ Extract      │───▶│ RTLIR→Z3   │  │
│     │ RTL model   │    │ state schema │    │ transition │  │
│     └─────────────┘    └──────────────┘    └─────┬──────┘  │
│                                                │           │
│  2. CL Analyzer (semi-automated)               ▼           │
│     ┌─────────────┐    ┌──────────────┐    ┌────────────┐  │
│     │ Instantiate │───▶│ Extract      │───▶│ Require    │  │
│     │ CL model    │    │ state schema │    │ transition │  │
│     └─────────────┘    └──────────────┘    │ function   │  │
│                                              └─────┬──────┘  │
│                                                    │         │
│  3. Prover Generator (fully automated)             ▼         │
│     ┌──────────────────────────────────────────────────┐   │
│     │ Compare state schemas:                           │   │
│     │   - If match → simple proof (state_equiv)        │   │
│     │   - If RTL has extra → prompt for abstraction    │   │
│     │ Generate Z3 boilerplate (vars, solver, proof)    │   │
│     │ Run proof                                         │   │
│     └──────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### Three Levels of Automation

#### Level 1: Prover Skeleton Generator (easiest, most practical)

Generate a prover Python file with:
- Auto-extracted state variables (from both CL and RTL)
- Auto-extracted input variables (from interfaces)
- Auto-extracted reset state (from `sim_reset()`)
- Boilerplate solver setup and proof structure
- **Placeholder** for the transition function: `def next_state(state, inp): # TODO`

The user fills in the transition function (which mirrors the CL/RTL logic).
This eliminates 80% of the boilerplate while keeping the 20% that requires
human understanding.

```bash
# Usage:
python3 generate_prover.py --cl o3.btb_cl.BTBCL --rtl o3_rtl.btb_rtl.BTBRTL \
    --params "cfg_num_entries=4,cfg_assoc=2,..." \
    -o btb_proof.py
```

#### Level 2: RTL-Automated + CL-Manual (medium effort)

Automatically translate the RTL `@update`/`@update_ff` blocks to Z3 via
RTLIR visitor. The CL transition function is still manually written but
the RTL side is fully automated.

```python
# Auto-generated by RTLIR→Z3 translator:
def rtl_next_state_auto(state, inp):
    """Auto-generated from BTBRTL @update/@update_ff blocks."""
    ns = {k: v for k, v in state.items()}
    # Translated from up_access_resp:
    for set_idx in range(NUM_SETS):
        for way in range(ASSOC):
            entry = state[f"e{set_idx}{way}"]
            is_hit = And(entry["valid"], entry["tag"] == inp["access_tag"])
            # ... auto-translated logic ...
    return ns

# Manually written (or extracted from CL model):
def cl_next_state(state, inp):
    """Manual encoding of BTBCL effective transition."""
    # ... same logic, manually written ...
    pass
```

#### Level 3: Full Automation (hardest, requires CL convention)

Require CL models to export a **pure transition function** that can be
mechanically translated to Z3:

```python
class BTBCL(Component):
    def construct(s, ...):
        # ... normal CL model ...

        # REQUIRED: export pure transition function for formal verification
        @staticmethod
        def fv_transition(state_dict, input_dict):
            """Pure function: state + input → next_state.
            No PyMTL3 framework calls, no method invocations.
            Only uses: dict access, int/bool arithmetic, if/else, for range.
            """
            ns = dict(state_dict)
            if input_dict["flush_val"]:
                for s in range(ns["num_sets"]):
                    for w in range(ns["assoc"]):
                        ns[f"e{s}{w}_valid"] = False
            # ...
            return ns
```

This function can be:
1. **Manually written** by the CL model author (simplest, most reliable)
2. **Auto-extracted** from the CL model's `@update_ff` block if it follows
   the 5-layer pattern strictly (harder, but possible)
3. **Validated** by co-simulation: run both `fv_transition()` and the actual
   CL model on random inputs and verify they produce the same state

### Recommendation

**Start with Level 1** (prover skeleton generator). This gives the most value
for the least effort:

1. Auto-extract state/input schemas from both models
2. Auto-extract reset state via `sim_reset()`
3. Auto-detect state mismatch (extra RTL state)
4. Generate boilerplate Z3 proof structure
5. User fills in the transition function (which is mechanical — it mirrors
   the CL/RTL logic that the user already wrote)

**Then progress to Level 2** (RTLIR→Z3 translator) for the RTL side, which
eliminates the most error-prone manual encoding step.

**Level 3** (full automation) is a research goal — it requires either a CL
modeling convention (pure `fv_transition` function) or sophisticated symbolic
execution of Python code.

### Enabling CL Automation via cl_checker Rules

The existing `cl_checker` already enforces many constraints that make CL
models **partially Z3-convertible**. By adding a small set of new rules
(gated behind a `--fv-strict` flag), we can make CL models **fully
Z3-convertible** — enabling Level 3 automation.

#### What Existing Rules Already Help

| Rule | What It Enforces | Z3 Benefit |
|------|-----------------|------------|
| **R05/R21** | No `while` loops | All loops are bounded → Z3 can unroll |
| **R22** | No recursion | No stack needed → Z3 can inline |
| **R23** | All loops use `for i in range(N)` | Bounded iteration → Z3 unrollable |
| **R24** | No `.append()`/`.extend()`/`.insert()` | No dynamic growth → fixed-size arrays |
| **R14** | Each `state_*` in exactly one `@update_ff` | Single writer → clear transition function owner |
| **R14a** | Each `pending_*` in exactly one callee | Single writer → clear input buffer owner |
| **R14b** | Each `next_*` in exactly one `@update_once` | Single writer → clear intermediate owner |
| **R15** | No `state_*` mutation outside `@update_ff` | State updates are centralized → transition function is self-contained |
| **R16** | No interface calls in `@update_ff` | `@update_ff` is pure → no cross-component dependencies in transition |
| **R17** | All `state_*` has explicit reset | Reset state is known → Z3 has concrete initial state |
| **R19** | CalleeIfcCL methods only write `pending_*` | Interface methods are simple buffers → easy to encode as Z3 inputs |
| **R_VAR** | Variables must have `pending_`/`next_`/`state_` prefix | Automatic variable classification → Z3 knows role of each variable |

#### Gaps That Prevent Full Z3 Automation

| Gap | Current Behavior | Z3 Impact | Proposed Rule |
|-----|-----------------|-----------|---------------|
| **`while` loops not flagged by R23** | R23 only checks `For` nodes; `while` slips through | Z3 cannot unroll unbounded loops | **R_FV01**: `--fv-strict` also flags `while` in all contexts (R21 should catch this but has gaps) |
| **`range(variable)` accepted** | R23 doesn't verify bound is a compile-time constant | Z3 needs static trip count for unrolling | **R_FV02**: `--fv-strict` requires `range(N)` where N is a `cfg_` parameter or integer literal |
| **`list.pop()` is warning only** | R24 allows queue shrinking | Variable-length structures unrepresentable in Z3 | **R_FV03**: `--fv-strict` upgrades `.pop()` to error |
| **List/dict comprehensions invisible** | R24 only checks method calls, not comprehensions | `[f(x) for x in s.buf]` creates variable-length list | **R_FV04**: `--fv-strict` flags comprehensions in update blocks |
| **`next_` writes in callee are warning** | R19 allows `next_` writes in CalleeIfcCL methods | Breaks single-writer assumption for Z3 | **R_FV05**: `--fv-strict` upgrades `next_` writes in callee to error |
| **`cfg_` mutability never verified** | No rule checks that `cfg_` vars are never written in update blocks | Z3 treats `cfg_` as symbolic constant; mutation breaks this | **R_FV06**: `--fv-strict` verifies `cfg_` vars are never assigned in `@update`/`@update_ff`/`@update_once`/callee |
| **State arrays may be empty-initialized** | R24 prevents growth but `s._state_buf = []` is allowed | Z3 needs fixed-size arrays with known dimensions | **R_FV07**: `--fv-strict` requires state arrays to be pre-allocated with explicit size: `[None] * N` or `[Type() for _ in range(N)]` |
| **Helper functions in @update_ff** | R16 prevents interface calls but not internal helper calls | Z3 translator inlines pure helpers; impure helpers are forbidden by R_FV08 | **R_FV08**: `--fv-strict` checks each helper called from `@update_ff` for purity. **Two paths:** (a) plain helper *functions* — no writes to `s.*`, no interface calls, no dynamic alloc, no while/recursion; (b) `s.method()` helpers called from `@update_ff` (the "factored-out transition logic" pattern) — state writes (`s.*=`) ARE allowed, but interface calls/dynamic alloc/while/recursion are still forbidden. Pure helpers are auto-inlined by the Z3 translator. |
| **Permutation arrays (LRU) not tracked** | No rule ensures LRU lists stay permutations | Z3 sees unreachable duplicate states (`lru = [1,1]`) and returns false counterexamples | **R_FV10**: `--fv-strict` requires permutation arrays (e.g. `lru`) to be initialized as `0..N-1` and updated only through `_mru_update`/`_lru_update` helpers. The prover then asserts the permutation invariant. |
| **Z3 `If()` calls in CL source** | No rule forbids SMT-level `If()` in CL models | CL models must use Python `if/elif/else` (lowered to `z3.If` by the visitor); calling `If()` directly bypasses the lowering | **R_FV09**: `--fv-strict` forbids `z3.If()` function calls in CL models. (Note: suppression-ignoring is handled separately — when `fv_strict=True`, the `CLChecker` orchestrator makes ALL FV rules non-waivable, regardless of `# cl_check: allow` comments. R_FV09 itself only checks for `If()` calls.) |
| **State array dimensions not constant** | R_FV07 requires pre-allocation but doesn't verify dimensions are compile-time constants | Z3 needs static array dimensions for flattening | **R_FV11**: `--fv-strict` requires state array dimensions to be compile-time constants (`cfg_` params or integer literals). Variable dimensions would make Z3 array flattening impossible. |
| **Construct-time init not constant** | No rule verifies that construct-time initial values are constant expressions | Z3 needs to know the reset value of each state element; non-constant init (e.g., reading a file, calling a factory) is unrepresentable | **R_FV12**: `--fv-strict` requires construct-time initial values to be constant expressions. Supports a `# cl_check: const_func` annotation for factory functions that return constant values (e.g., `EntryType(0)`). |

#### Proposed `--fv-strict` Mode

```bash
# Check if a CL model is Z3-convertible:
python -m cl_checker --fv-strict o3/btb_cl.py
```

When `--fv-strict` is enabled, the checker runs all existing rules PLUS the
new FV rules. A model that passes `--fv-strict` is guaranteed to have:

1. **All loops bounded by compile-time constants** (R_FV01, R_FV02)
2. **No variable-length data structures** (R_FV03, R_FV04, R_FV07)
3. **Single-writer for all variables** (R14/R14a/R14b + R_FV05)
4. **No mutable config** (R_FV06)
5. **Pure @update_ff helpers** (R16 + R_FV08) — plain helpers are read-only; `s.method()` factored-transition helpers may write `s.*` but cannot call interfaces or allocate
6. **Permutation arrays maintained invariants** (R_FV10)
7. **No Z3 `If()` calls in CL source** (R_FV09) — CL models must use Python `if/elif/else`; all FV rules are non-waivable when `fv_strict=True` (suppressions ignored at the orchestrator level)
8. **Constant array dimensions** (R_FV11) — state array sizes must be `cfg_` params or integer literals
9. **Constant construct-time initialization** (R_FV12) — initial values must be constant expressions (factory functions allowed with `# cl_check: const_func` annotation)

Such a model can be **mechanically translated to Z3** by:

1. **Classifying variables** by prefix (`cfg_` → symbolic constant, `state_` → state register, `pending_` → input, `next_` → intermediate)
2. **Unrolling all loops** (bounded by compile-time constants)
3. **Inlining the single @update_ff block** as the transition function
4. **Inlining callee methods** as input-to-pending assignments
5. **Inlining @update_once blocks** as pending-to-next processing

#### Z3 Converter for fv-strict CL Models

With `--fv-strict` compliance, the CL→Z3 converter becomes straightforward:

```python
def cl_to_z3(cl_model_ast):
    """Convert a fv-strict-compliant CL model to Z3 transition function.

    Steps:
    1. Extract variable declarations from construct() — classify by prefix
    2. Create Z3 variables: BitVec for data, Bool for flags
    3. Translate @update_ff body to Z3 (it's pure, bounded, no helpers)
    4. Translate CalleeIfcCL methods to Z3 input-to-pending assignments
    5. Translate @update_once to Z3 pending-to-next processing
    6. Compose: input → pending → next → state (the effective transition)
    """
    # Step 1: Classify variables
    state_vars = {v for v in vars if v.prefix == "state"}
    pending_vars = {v for v in vars if v.prefix == "pending"}
    next_vars = {v for v in vars if v.prefix == "next"}
    cfg_vars = {v for v in vars if v.prefix == "cfg"}

    # Step 2: Create Z3 variables
    z3_state = {v.name: mk_z3_var(v) for v in state_vars}
    z3_input = {v.name: mk_z3_var(v) for v in pending_vars}  # inputs = pending
    # cfg_vars become Z3 constants (not symbolic — concrete values)

    # Step 3: Translate @update_ff (the transition function)
    # Since the model is fv-strict, the @update_ff body uses only:
    #   - if/elif/else → Z3 If()
    #   - for i in range(N) → Python for loop (N is constant)
    #   - assignments → Z3 ns[var] = expr
    #   - arithmetic/bitwise → Z3 +, -, &, |, ^, ~, <<, >>
    #   - comparisons → Z3 ==, !=, <, >, <=, >=
    z3_next_state = translate_update_ff(update_ff_ast, z3_state, z3_input)

    return z3_state, z3_input, z3_next_state
```

#### Summary: Automation Roadmap

```
Current state:
  RTL → Z3:  Automatable (via RTLIR visitor)
  CL  → Z3:  Manual (arbitrary Python)

With --fv-strict:
  RTL → Z3:  Automatable (via RTLIR visitor)
  CL  → Z3:  Automatable (via AST visitor on fv-strict-compliant code)

Result: Full automation (Level 3) becomes achievable for fv-strict models.
```

## Limitations and Mitigations

| Limitation | Mitigation |
|-----------|------------|
| Z3 only proves for small configs | Use small config for proof + co-simulation for large configs |
| Must manually encode transition function | The encoding mirrors the CL/RTL logic 1:1 — it's mechanical |
| Z3 may timeout on complex models | Split proof per-operation (prove insert alone, then pop, etc.) |
| Unreachable states included in proof | Add state invariants as constraints to prune unreachable states |
| Timing differences (CL 2-tick vs RTL 1-tick) | Encode the "effective transition" — what happens after both models settle |
| **RTL has extra pipeline/skid state vs CL** | **Use refinement mapping** — see "Handling Extra RTL States" section above. Define abstraction function, coupling invariant, and output alignment. |
| **RTL pipeline depth > 1** | **Multi-step unrolling** — unroll RTL N times to match one CL step. Constrain no conflicting operations during drain. |
| **Overlapping operations in pipeline** | Prove under stall assumption (no new op while pipeline drains) or model full handshake protocol in Z3 |

## File Structure

```
fv_cl_rtl/
├── btb_proof.py           # Z3 prover for BTB CL vs RTL
├── ftq_proof.py           # (future) Z3 prover for FTQ
└── ...                    # One prover per component
```

Each prover file should:
1. Define parameters (small for Z3)
2. Define `mk_state()`, `mk_inputs()`, `reset_state()`
3. Define `next_state()` — the shared transition function
4. Define `compute_access_output()` — the combinational output
5. Define `prove_equivalence()` — the main proof
6. Define `prove_with_injected_bug()` — bug detection validation
7. `if __name__ == "__main__":` runs both

## Expected Output

A successful proof looks like:

```
============================================================
BTB CL ↔ RTL Formal Equivalence Proof
============================================================
Config: 4 entries, 2 ways, 2 sets
  tag_bits=4, addr_bits=8, inst_shift=2

Step 1: Checking next-state equivalence...
  PROVEN: Next states are equivalent for all states/inputs.
Step 2: Checking output (access response) equivalence...
  PROVEN: Access outputs are equivalent for all states/inputs.

============================================================
RESULT: CL and RTL models are PROVEN equivalent
  (for all reachable states and all valid inputs)
============================================================
```

A bug detection looks like:

```
Bug Injection Test: CL uses MRU (pos 0) instead of LRU for eviction
  BUG DETECTED! Counterexample found:
    update_val=True, update_pc=12
    MISMATCH e10_valid: CL(bug)=False, RTL(correct)=True
    MISMATCH lru1_0: CL(bug)=1, RTL(correct)=0
```
