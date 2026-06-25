# FV CL↔RTL Formal Verification: Gaps Report

**Review Date:** 2026-06-24  
**Scope:** `/home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl`  
**Reference:** RTL-designer skill (Step 7: Verification)

---

## Executive Summary

The `fv_cl_rtl` package implements automated Z3-based formal equivalence checking between PyMTL3 CL and RTL models. The implementation covers the core verification workflow but has several gaps relative to the RTL-designer skill's comprehensive verification requirements.

**Overall Assessment:** Functional but incomplete. The automated prover handles basic state mapping and transition function comparison, but lacks support for advanced verification scenarios required by complex RTL designs.

---

## 1. RTL-Designer Skill Requirements (Step 7: Verification)

The RTL-designer skill specifies a multi-layered verification approach:

### 1.1 Required Verification Layers

| Layer | Purpose | Method |
|-------|---------|--------|
| **Unit-level** | Verify individual modules | Formal equivalence, model checking |
| **Integration-level** | Verify module interactions | Protocol checking, handshake validation |
| **System-level** | Verify end-to-end behavior | Property-based testing, invariant checking |

### 1.2 Required Verification Features

1. **State equivalence checking** — Prove CL and RTL state variables correspond
2. **Transition function equivalence** — Prove next-state logic matches
3. **Interface protocol compliance** — Verify handshake protocols (val/rdy)
4. **Invariant preservation** — Prove safety invariants hold across all states
5. **Liveness properties** — Verify progress guarantees (no deadlock, eventual response)
6. **Parameterized verification** — Support for parameterized designs (e.g., varying associativity, depth)
7. **Counterexample generation** — Produce concrete traces when proofs fail
8. **Incremental verification** — Support for modular verification as design evolves

---

## 2. Current Implementation Status

### 2.1 Implemented Components

| Component | File | Status | Coverage |
|-----------|------|--------|----------|
| **FV Config Schema** | `fv_config.py` | ✅ Complete | Defines FVConfig, StateMapping, InputMapping, ArraySpec |
| **BTB Config** | `btb_fv_config.py` | ✅ Complete | State mappings, array specs, input mappings for BTB |
| **StorageManager Config** | `storage_manager_fv_config.py` | ✅ Complete | Complex state mappings, invariants for StorageManager |
| **Schema Definitions** | `schema.py` | ✅ Complete | FieldSpec, StateSchema for CL/RTL comparison |
| **CL-to-Z3 Translator** | `cl_to_z3.py` | ⚠️ Partial | Handles basic state vars, pending ops; limited update block support |
| **RTL-to-Z3 Translator** | `rtl_to_z3.py` | ⚠️ Partial | Handles registers, combinational logic; limited interface support |
| **Automated Prover** | `prover.py` | ⚠️ Partial | Basic equivalence checking; missing advanced features |

### 2.2 What Works Well

1. **Config-driven approach** — FVConfig files cleanly separate verification metadata from model code
2. **Array flattening** — ArraySpec handles 2D array flattening for Z3 (e.g., BTB entries[set][way])
3. **State mapping** — Explicit CL→RTL variable mappings support structural differences
4. **Pending operation handling** — CL pending mappings correctly model speculative operations
5. **Scalar mappings** — Handles degenerate cases (e.g., num_threads=1 → array to scalar)

---

## 3. Identified Gaps

### 3.1 Critical Gaps (Blocker for Complex Designs)

#### Gap 1: No Interface Protocol Verification

**Problem:** The prover does not verify that RTL interface protocols (val/rdy handshakes) match CL method call semantics.

**Impact:** 
- Cannot detect protocol violations (e.g., RTL asserts `rdy` when CL would block)
- Cannot verify backpressure behavior matches between CL and RTL
- Cannot prove deadlock freedom

**Example:**
```python
# CL model: method blocks when buffer full
def update_method():
    if not s.buffer_full:
        s.buffer.append(data)

# RTL: may not correctly implement backpressure
s.update_req.rdy @= Bits1(1)  # Always ready — violates CL semantics
```

**Required Fix:**
- Add protocol checker that verifies `val`/`rdy` signal correspondence
- Map CL method call guards to RTL `rdy` signals
- Prove: `CL.method.guard ↔ RTL.interface.rdy`

---

#### Gap 2: No Invariant Verification Framework

**Problem:** While `state_invariants` are defined in FVConfig, the prover does not systematically verify that invariants are preserved across all transitions.

**Impact:**
- Cannot prove safety properties (e.g., "BTB never returns wrong tag")
- Cannot verify structural invariants (e.g., "free list is always consistent")
- Cannot detect invariant violations that lead to subtle bugs

**Example:**
```python
# Invariant: "All entries in free list are marked invalid"
# Prover does not verify this holds after all operations
```

**Required Fix:**
- Implement invariant checker that verifies: `invariant(s) ∧ transition(s, i) → invariant(s')`
- Support user-defined invariants in FVConfig
- Generate counterexamples when invariants are violated

---

#### Gap 3: No Liveness Property Checking

**Problem:** The prover only checks safety (state equivalence) but not liveness (progress guarantees).

**Impact:**
- Cannot verify "every request eventually gets a response"
- Cannot verify "no deadlock in handshake protocols"
- Cannot verify "fairness" properties (e.g., "all threads eventually make progress")

**Example:**
```python
# Liveness property: "If alloc_req.val is asserted, alloc_resp.val will eventually be asserted"
# Prover cannot verify this
```

**Required Fix:**
- Add liveness property specification language (e.g., LTL subset)
- Implement liveness checker using bounded model checking or k-induction
- Support fairness constraints

---

### 3.2 Major Gaps (Limit Scalability)

#### Gap 4: Limited CL Update Block Translation

**Problem:** `cl_to_z3.py` does not fully support all Python constructs in `@update` and `@update_ff` blocks.

**Impact:**
- Complex CL models with nested loops, conditionals, or function calls fail to translate
- Cannot verify CL models with sophisticated control logic

**Unsupported Constructs:**
- Nested function calls
- Complex list comprehensions
- Dynamic indexing (non-constant indices)
- Exception handling

**Required Fix:**
- Extend AST visitor to handle full Python subset used in PyMTL3
- Add support for user-defined helper functions
- Implement fallback to manual translation for unsupported constructs

---

#### Gap 5: No Pipeline Stage Verification

**Problem:** The prover treats RTL as a single monolithic block; does not verify individual pipeline stages.

**Impact:**
- Cannot verify that pipeline registers correctly capture intermediate values
- Cannot verify that pipeline hazards (RAW/WAR/WAW) are correctly resolved
- Cannot verify that pipeline timing matches CL cycle timing

**Example:**
```python
# CL model: 3-stage pipeline
# Stage 1: compute address
# Stage 2: access memory
# Stage 3: return result

# RTL: may have incorrect pipeline register boundaries
# Prover cannot verify stage-by-stage equivalence
```

**Required Fix:**
- Add pipeline stage annotation in FVConfig
- Implement stage-by-stage equivalence checking
- Verify pipeline register correspondence

---

#### Gap 6: No Counterexample Visualization

**Problem:** When proofs fail, the prover returns "unsat" but does not extract or visualize the counterexample.

**Impact:**
- Debugging failed proofs is difficult
- Cannot understand what input sequence causes the mismatch
- Cannot validate whether the counterexample is a real bug or a modeling error

**Required Fix:**
- Extract counterexample from Z3 model
- Translate counterexample back to CL/RTL signal traces
- Generate waveform or timeline visualization

---

### 3.3 Minor Gaps (Usability Issues)

#### Gap 7: No Incremental Verification Support

**Problem:** The prover re-verifies the entire design from scratch on each run; does not support incremental verification.

**Impact:**
- Slow verification cycles for large designs
- Cannot reuse previous proof results
- Difficult to integrate into CI/CD pipeline

**Required Fix:**
- Cache proof results for unchanged modules
- Support incremental re-verification when only part of the design changes

---

#### Gap 8: No Documentation for FVConfig Schema

**Problem:** The FVConfig schema is not documented; users must read source code to understand how to write configs.

**Impact:**
- Steep learning curve for new users
- Errors in config files are hard to debug
- Inconsistent config styles across modules

**Required Fix:**
- Add comprehensive documentation for FVConfig schema
- Provide example configs for common design patterns
- Add config validation with helpful error messages

---

#### Gap 9: No Support for Parameterized Verification

**Problem:** The prover verifies a single concrete parameter set (e.g., `cfg_assoc=2`); does not support parameterized proofs.

**Impact:**
- Must re-run prover for each parameter combination
- Cannot prove correctness for all possible parameter values
- May miss bugs that only appear for specific parameter values

**Example:**
```python
# Current: verify BTB with cfg_assoc=2, cfg_num_entries=4
# Cannot: verify BTB for all cfg_assoc ∈ [1, 2, 4, 8]
```

**Required Fix:**
- Support symbolic parameters in FVConfig
- Implement parameterized proof strategies (e.g., induction on parameter values)

---

## 4. Recommendations

### 4.1 Priority 1 (Immediate)

1. **Implement interface protocol verification** (Gap 1)
   - Critical for correctness of handshake-based designs
   - Relatively straightforward to add to existing prover

2. **Add invariant verification framework** (Gap 2)
   - Essential for proving safety properties
   - Builds on existing state equivalence checking

3. **Improve counterexample extraction** (Gap 6)
   - High impact on debugging productivity
   - Leverage Z3's built-in model extraction

### 4.2 Priority 2 (Short-term)

4. **Extend CL translator** (Gap 4)
   - Support more Python constructs
   - Reduce manual translation effort

5. **Add pipeline stage verification** (Gap 5)
   - Critical for pipelined designs
   - Requires pipeline annotation in FVConfig

### 4.3 Priority 3 (Long-term)

6. **Implement liveness checking** (Gap 3)
   - Requires significant new infrastructure
   - May need to integrate external model checker

7. **Add parameterized verification** (Gap 9)
   - Research-level feature
   - May not be feasible for all designs

---

## 5. Conclusion

The `fv_cl_rtl` package provides a solid foundation for automated CL↔RTL equivalence checking. The config-driven approach and array flattening support are well-designed. However, the implementation lacks several critical features required by the RTL-designer skill's verification methodology:

- **Missing:** Interface protocol verification, invariant checking, liveness properties
- **Partial:** CL/RTL translation (limited Python construct support)
- **Present:** State equivalence checking, array handling, pending operation modeling

**Recommendation:** Prioritize Gap 1 (interface protocol verification) and Gap 2 (invariant checking) to bring the implementation in line with RTL-designer skill requirements. These two features are essential for verifying complex RTL designs with handshake-based interfaces and safety-critical invariants.

---

## Appendix: File-by-File Review

### A.1 `fv_config.py`

**Strengths:**
- Clean dataclass design
- Comprehensive field coverage (state mappings, array specs, input mappings, pending mappings)
- Support for scalar mappings (degenerate cases)

**Weaknesses:**
- No validation of config consistency (e.g., all CL state vars must be mapped)
- No documentation for field semantics

**Recommendation:** Add config validation and comprehensive docstrings.

---

### A.2 `btb_fv_config.py`

**Strengths:**
- Correctly maps 2D arrays (entries[set][way])
- Handles LRU state mapping
- Specifies input widths explicitly

**Weaknesses:**
- No interface protocol mappings
- No invariants specified (e.g., "LRU order is consistent")

**Recommendation:** Add interface mappings and BTB-specific invariants.

---

### A.3 `storage_manager_fv_config.py`

**Strengths:**
- Handles complex linked-list state (head, tail, next pointers)
- Supports mode-specific invariants (BPU vs FTQ mode)

**Weaknesses:**
- No verification of linked-list integrity invariants
- No protocol mappings for val/rdy interfaces

**Recommendation:** Add linked-list integrity invariants and protocol mappings.

---

### A.4 `cl_to_z3.py`

**Strengths:**
- Handles basic state variables and pending operations
- Supports update block translation

**Weaknesses:**
- Limited Python construct support (no nested functions, complex comprehensions)
- No support for user-defined helper functions

**Recommendation:** Extend AST visitor to handle more Python constructs.

---

### A.5 `rtl_to_z3.py`

**Strengths:**
- Handles registers and combinational logic
- Supports interface signal translation

**Weaknesses:**
- Limited support for complex interface protocols
- No support for parameterized modules

**Recommendation:** Add support for interface protocol verification and parameterized modules.

---

### A.6 `prover.py`

**Strengths:**
- Clean separation of concerns (model analysis, translation, solving)
- Support for config-driven verification

**Weaknesses:**
- No interface protocol checking
- No invariant verification
- No liveness checking
- No counterexample extraction

**Recommendation:** Implement Priority 1 gaps (interface protocol, invariants, counterexamples).

---

### A.7 `schema.py`

**Strengths:**
- Clean FieldSpec and StateSchema definitions
- Supports schema comparison

**Weaknesses:**
- No support for interface schema (val/rdy signals)
- No support for pipeline stage schema

**Recommendation:** Extend schema to include interface and pipeline stage information.
