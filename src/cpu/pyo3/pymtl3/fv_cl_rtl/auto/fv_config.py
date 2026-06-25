"""FV Config — formal verification configuration file format.

This config file bridges the gap between CL and RTL models for automated
Z3-based equivalence checking. It is produced during the CL→RTL conversion
process (when the converter understands both models' structure) and consumed
by the automated prover.

The config defines:
1. **Parameters**: Concrete values for small-config proofs
2. **State mapping**: How CL state variables map to RTL state variables
3. **Array specs**: 2D array dimensions and field layouts for flattening
4. **Input mapping**: How CL CalleeIfcCL methods map to RTL input signals
5. **Output mapping**: How CL return values map to RTL output signals
6. **Transition function** (optional): Manual Z3 transition function if auto-translation fails

Usage:
    # Load config
    config = FVConfig.load('btb_fv_config.py')

    # Run proof
    result = prove_with_config(config)
"""

import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class ArraySpec:
    """Specification of a 2D array for Z3 flattening."""
    cl_name: str           # CL variable name (e.g. "entries")
    rtl_name: str          # RTL variable name (e.g. "entries")
    dim1: int              # First dimension (num_sets)
    dim2: int              # Second dimension (assoc)
    fields: List[str]      # Field names (e.g. ["valid", "tag", "target", ...])
    field_widths: Dict[str, int]  # Field name → bit width (0 = Bool)

    def flat_name(self, i: int, j: int, field_name: str) -> str:
        """Generate flat variable name for element (i,j) field."""
        # For 1D arrays represented with dim2=1, omit the degenerate j index
        # so the key matches the 1D-array access style used by both translators.
        if self.dim2 == 1:
            return f"{self.cl_name}_{i}_{field_name}"
        return f"{self.cl_name}_{i}_{j}_{field_name}"


@dataclass
class StateMapping:
    """Mapping between CL and RTL state variables."""
    cl_name: str           # CL variable name
    rtl_name: str          # RTL variable name (may differ)
    width: int             # Bit width (0 = Bool)
    is_array: bool = False
    array_spec: Optional[ArraySpec] = None  # If is_array, the array spec


@dataclass
class InputMapping:
    """Mapping between CL inputs (CalleeIfcCL methods) and RTL input signals."""
    cl_method: str         # CL CalleeIfcCL method name (e.g. "access_req")
    rtl_signals: Dict[str, str]  # RTL signal name → CL field (e.g. {"access_req_val": "req_valid"})


@dataclass
class OutputMapping:
    """Mapping between CL CalleeIfcCL method return values and RTL output signals.

    Used by the output equivalence proof (ADR-0006) to build goals:
      - return_fields:  CL return field → RTL output signal name
        (use "_return" for scalar returns — int/bool)
      - rtl_val:  optional SendIfcRTL.val output name (verified as a goal)
      - rtl_rdy:  optional RecvIfcRTL.rdy output name (the module-driven
        ready on the input side — verified as a goal)

    Consumer-driven `send.rdy` is NOT mapped here — it is a free Z3 input.
    """
    cl_method: str                       # CL CalleeIfcCL method name
    return_fields: Dict[str, str]        # CL return field → RTL signal name
    rtl_val: Optional[str] = None        # SendIfcRTL.val output name (optional)
    rtl_rdy: Optional[str] = None        # RecvIfcRTL.rdy output name (optional)
    # Optional: method_args maps a method parameter name to a shared input
    # variable name.  Used for methods that take runtime arguments (e.g.,
    # get_by_index(idx)).  The named input variable is injected as the
    # method argument when translating the CL method body to Z3.
    method_args: Dict[str, str] = field(default_factory=dict)


@dataclass
class FVConfig:
    """Formal verification configuration.

    This config is the product of the CL→RTL conversion process.
    It captures everything the automated prover needs to align the two models.
    """
    # Model class paths
    cl_class_path: str           # e.g. "o3.btb_cl.BTBCL"
    rtl_class_path: str          # e.g. "o3_rtl.btb_rtl.BTBRTL"

    # Concrete parameters for small-config proof
    params: Dict[str, Any]       # e.g. {"cfg_num_entries": 4, "cfg_assoc": 2, ...}

    # State mappings (CL variable → RTL variable)
    state_mappings: List[StateMapping]

    # Array specs for 2D array flattening
    array_specs: List[ArraySpec]

    # Input mappings (CL method → RTL signals)
    input_mappings: List[InputMapping]

    # Output mappings (CL method return values → RTL output signals)
    # Used by the output equivalence proof (ADR-0006).
    output_mappings: List[OutputMapping] = field(default_factory=list)

    # Z3 solver timeout (ms)
    timeout_ms: int = 30000

    # Optional: manual transition function path
    # If provided, used instead of auto-translation
    transition_func_path: Optional[str] = None

    # Optional: extra RTL state (pipeline registers not in CL)
    extra_rtl_state: List[str] = field(default_factory=list)

    # Optional: explicit input field widths (field_name → bit width, 0 = Bool)
    # If provided, used instead of heuristic name-based width inference
    input_widths: Dict[str, int] = field(default_factory=dict)

    # Optional: pending variable → input mappings
    # Each entry maps a CL pending variable name to:
    #   valid_input: the input Z3 var name for "is not None" checks
    #   fields: dict of CL dataclass field → input Z3 var name
    # Example:
    #   "_pending_update": {
    #       "valid_input": "update_val",
    #       "fields": {"btb_update_pc": "update_pc", ...}
    #   }
    pending_mappings: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Optional: CL array subscript → scalar state variable mapping
    # For per-thread arrays with degenerate thread count (e.g., num_threads=1)
    # Maps CL array name → {concrete_index: scalar_state_name}
    # Example: {"_state_head": {0: "head"}, "_state_tail": {0: "tail"}}
    scalar_mappings: Dict[str, Dict[int, str]] = field(default_factory=dict)

    # Optional: module-specific state invariants (constraints) to apply to
    # the pre-state. Each entry is a dict with at least a "type" key;
    # the prover dispatches to a registered invariant builder.
    # Example: {"type": "lru"} or {"type": "storage_manager"}
    state_invariants: List[Dict[str, Any]] = field(default_factory=list)

    # Optional: redundant RTL state invariants (ADR-0008).
    # Each entry declares a redundant RTL flag and its defining function
    # over shared state, verified as a proof GOAL (negated), not an
    # antecedent.  Catches stale dirty bits, full/empty summaries, and
    # valid aggregates that the base equivalence check would otherwise miss.
    # Schema:
    #   {
    #     "rtl_signal": "valid_dirty",        # name in rtl_next_state
    #     "defining_expr": "any_valid",       # registered builder name
    #     "array": "_state_entries",          # for array-based builders
    #     "field": "valid",                   # field name within array element
    #     "constant": 4,                      # for count_eq / range_eq
    #     "description": "valid_dirty == any(entries[i].valid)"
    #   }
    redundant_state_invariants: List[Dict[str, Any]] = field(default_factory=list)

    # Optional: lift CL `assert` statements into Z3 constraints (ADR-0007).
    # When True (default), CL asserts are translated to Z3 with context-
    # dependent semantics:
    #   - @update_ff asserts → transition-preservation GOALS (verified)
    #   - @update_once/callee asserts → state-invariant ANTECEDENTS (assumed)
    # When False, asserts are silently ignored (pre-ADR-0007 behavior).
    # Set to False for CL models with asserts that reference unsupported
    # constructs (the translator will warn on each skipped assert).
    lift_cl_asserts: bool = True

    @classmethod
    def from_dict(cls, d: dict) -> "FVConfig":
        """Create FVConfig from a dictionary (e.g. from a Python config file)."""
        state_mappings = [
            StateMapping(**sm) for sm in d.get("state_mappings", [])
        ]
        array_specs = [
            ArraySpec(**aspec) for aspec in d.get("array_specs", [])
        ]
        input_mappings = [
            InputMapping(**im) for im in d.get("input_mappings", [])
        ]
        output_mappings = [
            OutputMapping(**om) for om in d.get("output_mappings", [])
        ]
        return cls(
            cl_class_path=d["cl_class_path"],
            rtl_class_path=d["rtl_class_path"],
            params=d.get("params", {}),
            state_mappings=state_mappings,
            array_specs=array_specs,
            input_mappings=input_mappings,
            output_mappings=output_mappings,
            timeout_ms=d.get("timeout_ms", 30000),
            transition_func_path=d.get("transition_func_path"),
            extra_rtl_state=d.get("extra_rtl_state", []),
            input_widths=d.get("input_widths", {}),
            pending_mappings=d.get("pending_mappings", {}),
            scalar_mappings=d.get("scalar_mappings", {}),
            state_invariants=d.get("state_invariants", []),
            redundant_state_invariants=d.get("redundant_state_invariants", []),
            lift_cl_asserts=d.get("lift_cl_asserts", True),
        )

    @classmethod
    def load(cls, filepath: str) -> "FVConfig":
        """Load FVConfig from a Python config file.

        The config file should define a CONFIG dict with the required fields.
        """
        filepath = os.path.abspath(filepath)
        spec = importlib.util.spec_from_file_location("fv_config", filepath)
        mod = importlib.util.module_from_spec(spec)
        mod.__file__ = filepath
        spec.loader.exec_module(mod)

        if not hasattr(mod, "CONFIG"):
            raise ValueError(f"Config file {filepath} must define a CONFIG dict")

        return cls.from_dict(mod.CONFIG)

    def get_shared_state_names(self) -> List[str]:
        """Get the list of state variable names shared between CL and RTL.

        For arrays, returns the flat variable names (e.g. "entries_0_0_valid").
        For scalars, returns the variable name directly.
        """
        names = []
        # Build a name → ArraySpec lookup so state_mappings can reference
        # array specs by name (the config-file format stores the name as a
        # string, not an ArraySpec instance).
        aspec_by_name = {a.cl_name: a for a in self.array_specs}
        aspec_by_name.update({a.rtl_name: a for a in self.array_specs})
        for sm in self.state_mappings:
            if sm.is_array and sm.array_spec:
                aspec = aspec_by_name.get(sm.array_spec)
                if aspec is None:
                    raise ValueError(
                        f"Array spec '{sm.array_spec}' referenced by state "
                        f"mapping '{sm.cl_name}' not found in config.array_specs"
                    )
                for i in range(aspec.dim1):
                    for j in range(aspec.dim2):
                        for field_name in aspec.fields:
                            names.append(aspec.flat_name(i, j, field_name))
            else:
                names.append(sm.cl_name)
        return names

    def get_array_spec_dict(self) -> Dict[str, Tuple[int, int, List[str]]]:
        """Get array specs in the format expected by CLToZ3Visitor.
        
        Includes both cl_name and rtl_name as keys so both CL and RTL
        translators can look up arrays by their respective variable names.
        """
        result = {}
        for aspec in self.array_specs:
            result[aspec.cl_name] = (aspec.dim1, aspec.dim2, aspec.fields)
            if aspec.rtl_name != aspec.cl_name:
                result[aspec.rtl_name] = (aspec.dim1, aspec.dim2, aspec.fields)
        return result

    def get_field_widths(self) -> Dict[str, int]:
        """Get field widths for all array fields."""
        widths = {}
        for aspec in self.array_specs:
            widths.update(aspec.field_widths)
        return widths
