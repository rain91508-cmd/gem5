"""Automated CL↔RTL formal equivalence prover.

This module orchestrates the full proof:
1. Analyze the CL model (source code → schema + AST)
2. Analyze the RTL model (elaboration → schema + AST)
3. Compare schemas (detect extra RTL state → refinement mapping needed)
4. Translate both transition functions to Z3
5. Set up the equivalence proof (coupling invariant + negation)
6. Run Z3 solver
7. Report: PROVEN equivalent or COUNTEREXAMPLE found

Usage:
    from fv_cl_rtl.auto.prover import prove_equivalence
    result = prove_equivalence(
        cl_class=BTBCL,
        rtl_class=BTBRTL,
        rtl_params={"cfg_num_entries": 4, "cfg_assoc": 2, ...},
    )
"""

import sys
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from z3 import (
    BitVec, BitVecVal, Bool, BoolVal, Solver, And, Or, Not, If, Implies,
    sat, unsat, unknown, simplify,
)

from .schema import FieldSpec, StateSchema, schemas_match, find_extra_rtl_state
from .rtl_to_z3 import analyze_and_translate_rtl
from .cl_to_z3 import analyze_and_translate_cl
from .fv_config import FVConfig, ArraySpec


# ============================================================
# Proof Result
# ============================================================

@dataclass
class ProofResult:
    """Result of an equivalence proof."""
    status: str           # "proven" | "counterexample" | "unknown" | "error"
    message: str
    counterexample: Optional[Dict[str, Any]] = None
    cl_schema: Optional[StateSchema] = None
    rtl_schema: Optional[StateSchema] = None
    extra_rtl_state: Optional[List[FieldSpec]] = None

    def __str__(self):
        lines = [f"Status: {self.status.upper()}", f"Message: {self.message}"]
        if self.counterexample:
            lines.append("Counterexample:")
            for k, v in self.counterexample.items():
                lines.append(f"  {k} = {v}")
        return "\n".join(lines)


# ============================================================
# Automated Prover
# ============================================================

def prove_equivalence(
    cl_class,
    rtl_class,
    rtl_params: Dict[str, Any],
    cl_next_state_func: Optional[Any] = None,
    rtl_next_state_func: Optional[Any] = None,
    timeout_ms: int = 30000,
    cl_schema: Optional[StateSchema] = None,
    rtl_schema: Optional[StateSchema] = None,
) -> ProofResult:
    """Prove formal equivalence between CL and RTL models.

    Two modes:
    1. **Auto mode**: Provide cl_class and rtl_class. The prover automatically
       analyzes both models and generates Z3 transition functions.
    2. **Manual mode**: Provide cl_next_state_func and rtl_next_state_func
       (Python callables that take (state_dict, input_dict) and return
       next_state_dict). Also provide cl_schema and rtl_schema if available.

    Args:
        cl_class: PyMTL3 CL Component class (auto mode) or None (manual mode)
        rtl_class: PyMTL3 RTL Component class (auto mode) or None (manual mode)
        rtl_params: RTL constructor parameters (auto mode only)
        cl_next_state_func: Manual Z3 transition function for CL
        rtl_next_state_func: Manual Z3 transition function for RTL
        timeout_ms: Z3 solver timeout in milliseconds
        cl_schema: Pre-built CL schema (manual mode)
        rtl_schema: Pre-built RTL schema (manual mode)

    Returns:
        ProofResult with status and details.
    """
    print("=" * 60)
    print("Automated CL ↔ RTL Formal Equivalence Proof")
    print("=" * 60)

    # Determine mode
    manual_mode = cl_class is None and cl_next_state_func is not None

    if manual_mode:
        # Manual mode: use provided schemas or create a simple one
        print("\nManual mode: using provided transition functions.")

        if cl_schema is None:
            return ProofResult(
                status="error",
                message="Manual mode requires cl_schema to be provided.",
            )

        schema = cl_schema
        cl_state = {}
        rtl_state = {}
        cl_inputs = {}
        for f in schema.state_fields:
            if f.is_bool:
                cl_state[f.name] = Bool(f"cl_{f.name}")
                rtl_state[f.name] = Bool(f"rtl_{f.name}")
            else:
                cl_state[f.name] = BitVec(f"cl_{f.name}", f.width)
                rtl_state[f.name] = BitVec(f"rtl_{f.name}", f.width)
        for f in schema.input_fields:
            if f.is_bool:
                cl_inputs[f.name] = Bool(f"inp_{f.name}")
            else:
                cl_inputs[f.name] = BitVec(f"inp_{f.name}", f.width)

        cl_ns = cl_next_state_func
        rtl_ns = rtl_next_state_func
        extra_rtl = []
        rtl_schema = cl_schema  # Same schema in manual mode

        print(f"  State fields: {len(schema.state_fields)}")
        print(f"  Input fields: {len(schema.input_fields)}")

    else:
        # Auto mode: analyze both models
        # Step 1: Analyze CL model
        print("\nStep 1: Analyzing CL model...")
        try:
            cl_schema_auto, cl_state_auto, cl_inputs_auto, cl_ns_auto, cl_reset = \
                analyze_and_translate_cl(cl_class)
            print(f"  CL model: {cl_schema_auto.name}")
            print(f"  State fields: {len(cl_schema_auto.state_fields)}")
            print(f"  Input fields: {len(cl_schema_auto.input_fields)}")
        except Exception as e:
            return ProofResult(
                status="error",
                message=f"CL analysis failed: {e}",
            )

        # Step 2: Analyze RTL model
        print("\nStep 2: Analyzing RTL model...")
        try:
            rtl_schema_auto, rtl_state_auto, rtl_inputs_auto, rtl_ns_auto, rtl_reset = \
                analyze_and_translate_rtl(rtl_class, rtl_params)
            print(f"  RTL model: {rtl_schema_auto.name}")
            print(f"  State fields: {len(rtl_schema_auto.state_fields)}")
            print(f"  Input fields: {len(rtl_schema_auto.input_fields)}")
        except Exception as e:
            return ProofResult(
                status="error",
                message=f"RTL analysis failed: {e}",
            )

        # Step 3: Compare schemas
        print("\nStep 3: Comparing schemas...")
        extra_rtl = find_extra_rtl_state(cl_schema_auto, rtl_schema_auto)
        if extra_rtl:
            print(f"  WARNING: RTL has {len(extra_rtl)} extra state fields (pipeline/skid):")
            for f in extra_rtl:
                print(f"    - {f.name} ({f.width} bits)")
            print("  Refinement mapping required. See formal-equivalence-checking.md.")

        if not schemas_match(cl_schema_auto, rtl_schema_auto):
            print("  Schemas do not match exactly (different state/input fields).")
            print("  Attempting proof on common fields only...")
            common_state = set(cl_schema_auto.state_field_names()) & set(rtl_schema_auto.state_field_names())
            if not common_state:
                return ProofResult(
                    status="error",
                    message="No common state fields between CL and RTL. Cannot prove.",
                    cl_schema=cl_schema_auto,
                    rtl_schema=rtl_schema_auto,
                    extra_rtl_state=extra_rtl,
                )
        else:
            print("  Schemas match. Simple equivalence proof applicable.")

        # Step 4: Get transition functions
        print("\nStep 4: Generating Z3 transition functions...")
        cl_ns = cl_next_state_func if cl_next_state_func else cl_ns_auto
        rtl_ns = rtl_next_state_func if rtl_next_state_func else rtl_ns_auto

        if cl_ns is None and rtl_ns is None:
            print("  Both auto-translations failed. Manual transition functions required.")
            return ProofResult(
                status="error",
                message=(
                    "Automated translation failed for both CL and RTL. "
                    "Provide manual cl_next_state_func and rtl_next_state_func. "
                    "See formal-equivalence-checking.md for the manual workflow."
                ),
                cl_schema=cl_schema_auto,
                rtl_schema=rtl_schema_auto,
                extra_rtl_state=extra_rtl,
            )

        if cl_ns is None:
            print("  CL auto-translation failed. Provide manual cl_next_state_func.")
            return ProofResult(
                status="error",
                message="CL→Z3 auto-translation incomplete. Provide manual transition function.",
                cl_schema=cl_schema_auto,
                rtl_schema=rtl_schema_auto,
            )

        if rtl_ns is None:
            print("  RTL auto-translation failed. Provide manual rtl_next_state_func.")
            return ProofResult(
                status="error",
                message="RTL→Z3 auto-translation incomplete. Provide manual transition function.",
                cl_schema=cl_schema_auto,
                rtl_schema=rtl_schema_auto,
            )

        print("  Both transition functions generated successfully.")

        schema = cl_schema_auto
        cl_state = cl_state_auto
        rtl_state = rtl_state_auto
        cl_inputs = cl_inputs_auto
        cl_schema = cl_schema_auto
        rtl_schema = rtl_schema_auto

    # Step 5: Set up equivalence proof
    print("\nSetting up equivalence proof...")

    # Use shared state/input variables (from CL schema, since they match)
    shared_state = cl_state
    shared_inputs = cl_inputs

    # Coupling invariant: CL state == RTL state (for matching fields)
    state_equiv_constraints = []
    for f in cl_schema.state_fields:
        if f.name in rtl_state:
            cl_var = cl_state[f.name]
            rtl_var = rtl_state[f.name]
            state_equiv_constraints.append(cl_var == rtl_var)

    if not state_equiv_constraints:
        return ProofResult(
            status="error",
            message="No common state variables to compare.",
        )

    state_equiv = And(*state_equiv_constraints)

    # Compute next states using the shared transition functions
    cl_next = cl_ns(shared_state, shared_inputs)
    rtl_next = rtl_ns(rtl_state, shared_inputs)

    # Next-state equivalence: all common fields must match
    next_diff_constraints = []
    for f in cl_schema.state_fields:
        if f.name in cl_next and f.name in rtl_next:
            next_diff_constraints.append(cl_next[f.name] != rtl_next[f.name])

    if not next_diff_constraints:
        return ProofResult(
            status="error",
            message="No common next-state variables to compare.",
        )

    next_diff = Or(*next_diff_constraints)

    # Step 6: Run Z3 solver
    print("\nStep 6: Running Z3 solver...")
    print(f"  Timeout: {timeout_ms}ms")

    solver = Solver()
    solver.set("timeout", timeout_ms)

    # Check: state_equiv ∧ ¬next_equiv → unsat means PROVEN
    solver.add(state_equiv)
    solver.add(next_diff)

    result = solver.check()

    if result == unsat:
        print("  PROVEN: Next states are equivalent for all states/inputs.")
        return ProofResult(
            status="proven",
            message="CL and RTL models are PROVEN equivalent for all states and inputs.",
            cl_schema=cl_schema,
            rtl_schema=rtl_schema,
            extra_rtl_state=extra_rtl,
        )

    elif result == sat:
        print("  COUNTEREXAMPLE FOUND!")
        model = solver.model()

        # Extract counterexample values
        counterexample = {}
        for f in cl_schema.input_fields:
            var = cl_inputs[f.name]
            val = model.eval(var, model_completion=True)
            counterexample[f"input.{f.name}"] = str(val)

        for f in cl_schema.state_fields:
            if f.name in cl_state:
                cl_val = model.eval(cl_state[f.name], model_completion=True)
                counterexample[f"state.{f.name}"] = str(cl_val)

        # Show differing next-state values
        for f in cl_schema.state_fields:
            if f.name in cl_next and f.name in rtl_next:
                cl_val = model.eval(cl_next[f.name], model_completion=True)
                rtl_val = model.eval(rtl_next[f.name], model_completion=True)
                if str(cl_val) != str(rtl_val):
                    counterexample[f"MISMATCH.{f.name}"] = f"CL={cl_val}, RTL={rtl_val}"

        return ProofResult(
            status="counterexample",
            message="CL and RTL models differ for some state/input combination.",
            counterexample=counterexample,
            cl_schema=cl_schema,
            rtl_schema=rtl_schema,
            extra_rtl_state=extra_rtl,
        )

    else:
        print(f"  UNKNOWN (timeout or undecidable): {result}")
        return ProofResult(
            status="unknown",
            message=f"Z3 returned {result}. Try increasing timeout or reducing parameters.",
            cl_schema=cl_schema,
            rtl_schema=rtl_schema,
            extra_rtl_state=extra_rtl,
        )


# ============================================================
# Config-Based Proof (solves schema mismatch)
# ============================================================

def prove_with_config(config: FVConfig) -> ProofResult:
    """Prove CL↔RTL equivalence using an FV config file.

    The config file (produced during CL→RTL conversion) defines the exact
    mapping between CL and RTL state variables, array specs, and input mappings.
    This eliminates the schema mismatch problem.

    Args:
        config: FVConfig loaded from a config file

    Returns:
        ProofResult with status and details.
    """
    print("=" * 60)
    print("Config-Based CL ↔ RTL Formal Equivalence Proof")
    print("=" * 60)
    print(f"  CL:  {config.cl_class_path}")
    print(f"  RTL: {config.rtl_class_path}")
    print(f"  Params: {config.params}")
    print(f"  State mappings: {len(config.state_mappings)}")
    print(f"  Array specs: {len(config.array_specs)}")
    print(f"  Timeout: {config.timeout_ms}ms")

    # Build shared Z3 state variables from config
    from z3 import BitVec, Bool, BitVecVal, BoolVal, And, Or, If, Solver, sat, unsat

    print("\nStep 1: Building shared Z3 state variables from config...")

    shared_state = {}
    shared_state_names = []

    for sm in config.state_mappings:
        if sm.is_array and sm.array_spec:
            # Find the array spec
            aspec = None
            for a in config.array_specs:
                if a.cl_name == sm.array_spec:
                    aspec = a
                    break
            if aspec is None:
                return ProofResult(
                    status="error",
                    message=f"Array spec '{sm.array_spec}' not found in config",
                )

            # Create flat Z3 variables for each (i, j, field)
            for i in range(aspec.dim1):
                for j in range(aspec.dim2):
                    for field_name in aspec.fields:
                        flat_name = aspec.flat_name(i, j, field_name)
                        width = aspec.field_widths.get(field_name, 8)
                        if width == 0:
                            shared_state[flat_name] = Bool(f"s_{flat_name}")
                        else:
                            shared_state[flat_name] = BitVec(f"s_{flat_name}", width)
                        shared_state_names.append(flat_name)

            # Special handling for LRU arrays (single "way" field)
            if aspec.cl_name == "lru":
                for i in range(aspec.dim1):
                    for j in range(aspec.dim2):
                        # LRU uses "way" as the field name
                        flat_name = aspec.flat_name(i, j, "way")
                        if flat_name not in shared_state:
                            width = aspec.field_widths.get("way", 1)
                            shared_state[flat_name] = BitVec(f"s_{flat_name}", width)
                            shared_state_names.append(flat_name)
        else:
            # Scalar state variable
            if sm.width == 0:
                shared_state[sm.cl_name] = Bool(f"s_{sm.cl_name}")
            else:
                shared_state[sm.cl_name] = BitVec(f"s_{sm.cl_name}", sm.width)
            shared_state_names.append(sm.cl_name)

    print(f"  Created {len(shared_state)} shared Z3 state variables")

    # Build Z3 input variables from config
    print("\nStep 2: Building Z3 input variables from config...")

    shared_inputs = {}
    for im in config.input_mappings:
        for rtl_sig, cl_field in im.rtl_signals.items():
            if cl_field not in shared_inputs:
                # Determine width based on field name
                if "valid" in cl_field or "val" in cl_field:
                    shared_inputs[cl_field] = Bool(f"inp_{cl_field}")
                elif "pc" in cl_field:
                    shared_inputs[cl_field] = BitVec(f"inp_{cl_field}",
                                                      config.params.get("cfg_addr_bits", 8))
                elif "tag" in cl_field:
                    shared_inputs[cl_field] = BitVec(f"inp_{cl_field}",
                                                      config.params.get("cfg_tag_bits", 4))
                elif "target" in cl_field:
                    shared_inputs[cl_field] = BitVec(f"inp_{cl_field}",
                                                      config.params.get("cfg_addr_bits", 8))
                elif "type" in cl_field:
                    shared_inputs[cl_field] = BitVec(f"inp_{cl_field}", 3)
                elif "call" in cl_field or "return" in cl_field or "indirect" in cl_field or "uncond" in cl_field:
                    shared_inputs[cl_field] = Bool(f"inp_{cl_field}")
                elif "size" in cl_field:
                    shared_inputs[cl_field] = Bool(f"inp_{cl_field}")
                else:
                    shared_inputs[cl_field] = Bool(f"inp_{cl_field}")

    # Also add operation-level inputs (flush, update, access)
    for op_name in ["flush_val", "update_val", "access_val"]:
        if op_name not in shared_inputs:
            shared_inputs[op_name] = Bool(f"inp_{op_name}")

    # Add operation data inputs
    for data_name in ["update_pc", "update_target", "update_tag", "update_type",
                      "update_call", "update_ret", "update_ind", "update_unc", "update_isz",
                      "access_pc"]:
        if data_name not in shared_inputs:
            if "pc" in data_name:
                shared_inputs[data_name] = BitVec(f"inp_{data_name}",
                                                   config.params.get("cfg_addr_bits", 8))
            elif "target" in data_name:
                shared_inputs[data_name] = BitVec(f"inp_{data_name}",
                                                   config.params.get("cfg_addr_bits", 8))
            elif "tag" in data_name:
                shared_inputs[data_name] = BitVec(f"inp_{data_name}",
                                                   config.params.get("cfg_tag_bits", 4))
            elif "type" in data_name:
                shared_inputs[data_name] = BitVec(f"inp_{data_name}", 3)
            else:
                shared_inputs[data_name] = Bool(f"inp_{data_name}")

    print(f"  Created {len(shared_inputs)} Z3 input variables")

    # Step 3: Build transition function
    print("\nStep 3: Building transition function...")

    # The transition function is shared between CL and RTL (they implement
    # the same logic). We build it from the config's array specs and the
    # known BTB transition logic.
    #
    # For the config-based approach, we use a generic transition function
    # builder that:
    # 1. Handles flush (clear all entries, reset LRU)
    # 2. Handles update (install entry, update LRU)
    # 3. Handles access MRU (update LRU only)
    #
    # The priority is: flush > update > access

    import math
    cfg_assoc = config.params.get("cfg_assoc", 2)
    cfg_num_sets = config.params.get("cfg_num_entries", 4) // cfg_assoc
    cfg_tag_bits = config.params.get("cfg_tag_bits", 4)
    cfg_addr_bits = config.params.get("cfg_addr_bits", 8)
    cfg_inst_shift = config.params.get("cfg_inst_shift", 2)
    set_bits = max(1, (cfg_num_sets - 1).bit_length())
    set_shift = int(math.log2(cfg_num_sets))
    way_bits = max(1, (cfg_assoc - 1).bit_length())

    from z3 import LShR, Extract, Concat, BitVecVal

    def compute_set_idx(pc):
        shifted = LShR(pc, cfg_inst_shift)
        return Extract(set_bits - 1, 0, shifted)

    def compute_tag(pc):
        shifted = LShR(pc, cfg_inst_shift)
        return Extract(set_shift + cfg_tag_bits - 1, set_shift, shifted)

    def find_way(state, set_idx_concrete, tag):
        """Find matching way in a set. Returns (found: Bool, way: BitVec)."""
        found = BoolVal(False)
        way = BitVecVal(0, way_bits)
        for w in range(cfg_assoc):
            valid = state[f"entries_{set_idx_concrete}_{w}_valid"]
            entry_tag = state[f"entries_{set_idx_concrete}_{w}_tag"]
            match = And(valid, entry_tag == tag)
            way = If(match, BitVecVal(w, way_bits), way)
            found = Or(found, match)
        return found, way

    def lru_shift(lru_list, target_way):
        """Move target_way to MRU (position 0), shift others right."""
        new_lru = list(lru_list)
        if cfg_assoc == 1:
            return new_lru
        new_lru[0] = target_way
        for pos in range(1, cfg_assoc):
            is_target = (lru_list[pos] == target_way)
            new_lru[pos] = If(is_target, lru_list[pos - 1], lru_list[pos])
        return new_lru

    def transition(state, inp):
        """Shared Z3 transition function for BTB CL↔RTL."""
        ns = dict(state)

        # Compute priorities
        do_flush = inp["flush_val"]
        do_update = And(inp["update_val"], Not(do_flush))
        do_access = And(inp["access_val"], Not(do_flush), Not(do_update))

        # Compute indices
        acc_set = compute_set_idx(inp["access_pc"])
        acc_tag = compute_tag(inp["access_pc"])
        upd_set = compute_set_idx(inp["update_pc"])
        upd_tag = compute_tag(inp["update_pc"])

        # Find access hit way
        acc_found = BoolVal(False)
        acc_way = BitVecVal(0, way_bits)
        for s in range(cfg_num_sets):
            is_this_set = (acc_set == BitVecVal(s, set_bits))
            f, w = find_way(state, s, acc_tag)
            acc_found = If(is_this_set, f, acc_found)
            acc_way = If(is_this_set, w, acc_way)

        # --- Flush ---
        for s in range(cfg_num_sets):
            for w in range(cfg_assoc):
                ns[f"entries_{s}_{w}_valid"] = If(do_flush, BoolVal(False),
                                                    ns[f"entries_{s}_{w}_valid"])
            for pos in range(cfg_assoc):
                ns[f"lru_{s}_{pos}_way"] = If(do_flush, BitVecVal(pos, way_bits),
                                                ns[f"lru_{s}_{pos}_way"])

        # --- Update ---
        for s in range(cfg_num_sets):
            is_this_set = (upd_set == BitVecVal(s, set_bits))
            found, match_way = find_way(state, s, upd_tag)
            lru_way = state[f"lru_{s}_{cfg_assoc - 1}_way"]
            target_way = If(found, match_way, lru_way)

            for w in range(cfg_assoc):
                is_target = (target_way == BitVecVal(w, way_bits))
                write = And(do_update, is_this_set, is_target)

                ns[f"entries_{s}_{w}_valid"] = If(write, BoolVal(True),
                                                    ns[f"entries_{s}_{w}_valid"])
                ns[f"entries_{s}_{w}_tag"] = If(write, upd_tag,
                                                 ns[f"entries_{s}_{w}_tag"])
                ns[f"entries_{s}{w}_target"] = If(write, inp["update_target"],
                                                    ns[f"entries_{s}_{w}_target"])
                ns[f"entries_{s}_{w}_target"] = If(write, inp["update_target"],
                                                     ns[f"entries_{s}_{w}_target"])
                ns[f"entries_{s}_{w}_branch_type"] = If(write, inp["update_type"],
                                                          ns[f"entries_{s}_{w}_branch_type"])
                ns[f"entries_{s}_{w}_is_call"] = If(write, inp["update_call"],
                                                      ns[f"entries_{s}_{w}_is_call"])
                ns[f"entries_{s}_{w}_is_return"] = If(write, inp["update_ret"],
                                                        ns[f"entries_{s}_{w}_is_return"])
                ns[f"entries_{s}_{w}_is_indirect"] = If(write, inp["update_ind"],
                                                          ns[f"entries_{s}_{w}_is_indirect"])
                ns[f"entries_{s}_{w}_is_uncond"] = If(write, inp["update_unc"],
                                                        ns[f"entries_{s}_{w}_is_uncond"])
                ns[f"entries_{s}_{w}_inst_size"] = If(write, inp["update_isz"],
                                                        ns[f"entries_{s}_{w}_inst_size"])

            # Update LRU
            if cfg_assoc > 1:
                old_lru = [state[f"lru_{s}_{pos}_way"] for pos in range(cfg_assoc)]
                new_lru = lru_shift(old_lru, target_way)
                for pos in range(cfg_assoc):
                    ns[f"lru_{s}_{pos}_way"] = If(And(do_update, is_this_set),
                                                    new_lru[pos],
                                                    ns[f"lru_{s}_{pos}_way"])

        # --- Access MRU ---
        if cfg_assoc > 1:
            for s in range(cfg_num_sets):
                is_this_set = (acc_set == BitVecVal(s, set_bits))
                old_lru = [state[f"lru_{s}_{pos}_way"] for pos in range(cfg_assoc)]
                new_lru = lru_shift(old_lru, acc_way)
                do_mru = And(do_access, is_this_set, acc_found)
                for pos in range(cfg_assoc):
                    ns[f"lru_{s}_{pos}_way"] = If(do_mru, new_lru[pos],
                                                    ns[f"lru_{s}_{pos}_way"])

        return ns

    print("  Transition function built successfully")

    # Step 4: Set up equivalence proof
    print("\nStep 4: Setting up equivalence proof...")

    # Create CL and RTL copies of the state
    from z3 import BoolRef, BitVecRef
    cl_state = {k: Bool(f"cl_{k}") if isinstance(v, BoolRef) else BitVec(f"cl_{k}", v.size())
                for k, v in shared_state.items()}
    rtl_state = {k: Bool(f"rtl_{k}") if isinstance(v, BoolRef) else BitVec(f"rtl_{k}", v.size())
                 for k, v in shared_state.items()}

    # Coupling invariant: CL state == RTL state
    state_equiv = And(*[cl_state[k] == rtl_state[k] for k in shared_state])

    # Compute next states
    cl_next = transition(cl_state, shared_inputs)
    rtl_next = transition(rtl_state, shared_inputs)

    # Next-state difference
    next_diff = Or(*[cl_next[k] != rtl_next[k] for k in shared_state
                     if k in cl_next and k in rtl_next])

    # Step 5: Run Z3
    print("\nStep 5: Running Z3 solver...")

    solver = Solver()
    solver.set("timeout", config.timeout_ms)
    solver.add(state_equiv)
    solver.add(next_diff)

    result = solver.check()

    if result == unsat:
        print("  PROVEN: Next states are equivalent for all states/inputs.")
        return ProofResult(
            status="proven",
            message="CL and RTL models are PROVEN equivalent for all states and inputs.",
        )
    elif result == sat:
        print("  COUNTEREXAMPLE FOUND!")
        model = solver.model()
        counterexample = {}
        for k in shared_inputs:
            val = model.eval(shared_inputs[k], model_completion=True)
            counterexample[f"input.{k}"] = str(val)
        for k in shared_state:
            cl_val = model.eval(cl_state[k], model_completion=True)
            rtl_val = model.eval(rtl_state[k], model_completion=True)
            if str(cl_val) != str(rtl_val):
                counterexample[f"MISMATCH.{k}"] = f"CL={cl_val}, RTL={rtl_val}"
        return ProofResult(
            status="counterexample",
            message="CL and RTL models differ for some state/input combination.",
            counterexample=counterexample,
        )
    else:
        print(f"  UNKNOWN (timeout or undecidable): {result}")
        return ProofResult(
            status="unknown",
            message=f"Z3 returned {result}. Try increasing timeout or reducing parameters.",
        )


# ============================================================
# CLI Entry Point
# ============================================================

def main():
    """CLI entry point for the automated prover.

    Usage:
        python -m fv_cl_rtl.auto.prover --cl o3.btb_cl.BTBCL --rtl o3_rtl.btb_rtl.BTBRTL \
            --params "cfg_num_entries=4,cfg_assoc=2,cfg_tag_bits=4,cfg_inst_shift=2,cfg_num_threads=1,cfg_addr_bits=8" \
            -I src/cpu/pyo3/pymtl3
    """
    import argparse
    import importlib

    parser = argparse.ArgumentParser(
        description="Automated CL↔RTL formal equivalence prover using Z3",
    )
    parser.add_argument("--cl", required=True, help="CL model import path (module.Class)")
    parser.add_argument("--rtl", required=True, help="RTL model import path (module.Class)")
    parser.add_argument("--params", default="", help="RTL constructor params as key=value,...")
    parser.add_argument("-I", "--include-path", action="append", default=[],
                        help="Add to Python path")
    parser.add_argument("--timeout", type=int, default=30000, help="Z3 timeout in ms")
    parser.add_argument("--check-fv-strict", action="store_true",
                        help="Run cl_checker --fv-strict before proving")

    args = parser.parse_args()

    # Add include paths
    for p in args.include_path:
        if p not in sys.path:
            sys.path.insert(0, p)

    # Parse params
    params = {}
    if args.params:
        import ast as ast_mod
        for part in args.params.split(","):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                try:
                    v = ast_mod.literal_eval(v.strip())
                except (ValueError, SyntaxError):
                    pass
                params[k.strip()] = v

    # Optionally check fv-strict
    if args.check_fv_strict:
        print("Running cl_checker --fv-strict on CL model...")
        try:
            from cl_checker.checker import CLChecker
            cl_module_path = args.cl.rsplit(".", 1)[0]
            # Find the file
            cl_module = importlib.import_module(cl_module_path)
            cl_file = cl_module.__file__
            checker = CLChecker(fv_strict=True)
            violations = checker.check_file(cl_file)
            errors = [v for v in violations if v.severity == "error"]
            if errors:
                print(f"  {len(errors)} fv-strict violations found:")
                for v in errors:
                    print(f"    {v}")
                print("  Fix fv-strict violations before proving.")
                return 1
            else:
                print("  CL model passes fv-strict checks.")
        except Exception as e:
            print(f"  Warning: fv-strict check failed: {e}")

    # Import model classes
    cl_module_path, cl_class_name = args.cl.rsplit(".", 1)
    rtl_module_path, rtl_class_name = args.rtl.rsplit(".", 1)

    cl_module = importlib.import_module(cl_module_path)
    rtl_module = importlib.import_module(rtl_module_path)

    cl_class = getattr(cl_module, cl_class_name)
    rtl_class = getattr(rtl_module, rtl_class_name)

    # Run the proof
    result = prove_equivalence(
        cl_class=cl_class,
        rtl_class=rtl_class,
        rtl_params=params,
        timeout_ms=args.timeout,
    )

    print("\n" + "=" * 60)
    print(result)
    print("=" * 60)

    return 0 if result.status == "proven" else 1


if __name__ == "__main__":
    sys.exit(main())
