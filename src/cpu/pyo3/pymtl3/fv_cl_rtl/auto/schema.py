"""Schema definitions for Z3 state and input encoding.

A Schema describes the structure of a model's state and inputs:
- Field name
- Bit width (for BitVec) or bool flag
- Role: state | input | config

The schema is shared between CL and RTL to enable equivalence checking.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class FieldSpec:
    """Specification of a single state/input field."""
    name: str           # e.g. "e00_valid", "access_pc"
    width: int          # bit width; 0 = Bool
    role: str           # "state" | "input" | "config"
    is_array: bool = False
    array_dims: List[int] = field(default_factory=list)  # e.g. [2, 2] for 2x2
    array_elem_width: int = 0  # width of each element if is_array

    @property
    def is_bool(self) -> bool:
        return self.width == 0

    def z3_var_name(self, prefix: str = "") -> str:
        return f"{prefix}{self.name}"


@dataclass
class StateSchema:
    """Complete schema for a model's state + inputs."""
    name: str                           # model name (e.g. "BTBRTL")
    state_fields: List[FieldSpec]       # persistent state (registers)
    input_fields: List[FieldSpec]       # inputs (per-cycle)
    config_fields: List[FieldSpec]      # compile-time constants
    reset_values: Dict[str, object]     # field name → concrete value at reset

    def all_fields(self) -> List[FieldSpec]:
        return self.state_fields + self.input_fields + self.config_fields

    def state_field_names(self) -> List[str]:
        return [f.name for f in self.state_fields]

    def input_field_names(self) -> List[str]:
        return [f.name for f in self.input_fields]


def schemas_match(cl: StateSchema, rtl: StateSchema) -> bool:
    """Check if CL and RTL schemas have matching state fields.

    For simple equivalence (no extra RTL state), the state fields must
    have the same names and widths. Input fields must also match.
    Config fields are model-specific and don't need to match.
    """
    cl_state = {f.name: f.width for f in cl.state_fields}
    rtl_state = {f.name: f.width for f in rtl.state_fields}

    if set(cl_state.keys()) != set(rtl_state.keys()):
        return False
    for k in cl_state:
        if cl_state[k] != rtl_state[k]:
            return False

    cl_input = {f.name: f.width for f in cl.input_fields}
    rtl_input = {f.name: f.width for f in rtl.input_fields}
    if set(cl_input.keys()) != set(rtl_input.keys()):
        return False
    for k in cl_input:
        if cl_input[k] != rtl_input[k]:
            return False

    return True


def find_extra_rtl_state(cl: StateSchema, rtl: StateSchema) -> List[FieldSpec]:
    """Return RTL state fields not present in CL (pipeline/skid state)."""
    cl_names = {f.name for f in cl.state_fields}
    return [f for f in rtl.state_fields if f.name not in cl_names]
