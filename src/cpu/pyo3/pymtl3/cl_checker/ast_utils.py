"""AST extraction utilities for the CL static checker.

Provides functions to:
- Discover Component subclasses
- Extract decorated update blocks (@update, @update_ff, @update_once)
- Extract CalleeIfcCL / CallerIfcCL interface declarations
- Extract variable declarations and classify by prefix
- Extract signal reads/writes from function bodies
- Extract add_constraints calls
- Check suppression comments
"""

import ast
import re
from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Dict,
    List,
    Optional,
    Set,
    Tuple,
)

# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class CalleeInfo:
    port_name: str  # e.g. "insert" (no s. prefix)
    method_func_name: str  # name of local function passed as method=
    rdy_func_name: (
        str  # name of rdy function, or "" if lambda, or None if absent
    )
    rdy_is_lambda: bool
    rdy_lambda_node: Optional[ast.Lambda]
    rdy_always_true: bool
    type_arg: str  # Type= argument as string, or "None"
    node: ast.Assign
    line: int
    delegate_name: str = (
        ""  # if method is a lambda delegating to s.func(), the func name
    )


@dataclass
class CallerInfo:
    port_name: str  # e.g. "ftq_to_fetch"
    type_arg: str
    node: ast.Assign
    line: int
    is_connected: bool = False
    is_called: bool = False


@dataclass
class VarInfo:
    name: str  # e.g. "_pending_insert", "_state_ftq_count"
    base_name: str  # without leading underscores
    prefix: str  # "pending" | "next" | "state" | "other"
    is_array: bool
    init_node: ast.expr
    line: int


@dataclass
class ConstraintInfo:
    raw: str  # Raw string representation
    line: int


@dataclass
class ComponentInfo:
    name: str
    node: ast.ClassDef
    file: str

    update_ff_funcs: List[ast.FunctionDef] = field(default_factory=list)
    update_once_funcs: List[ast.FunctionDef] = field(default_factory=list)
    update_funcs: List[ast.FunctionDef] = field(default_factory=list)

    callee_ifcs: Dict[str, CalleeInfo] = field(default_factory=dict)
    caller_ifcs: Dict[str, CallerInfo] = field(default_factory=dict)

    variables: Dict[str, VarInfo] = field(default_factory=dict)
    constraints: List[ConstraintInfo] = field(default_factory=list)

    # Maps local function name -> (FunctionDef, callee port_name or "")
    local_methods: Dict[str, Tuple[ast.FunctionDef, str]] = field(
        default_factory=dict
    )

    # All functions defined in construct() (including undecorated helpers)
    all_construct_funcs: Dict[str, ast.FunctionDef] = field(
        default_factory=dict
    )

    # Sub-component assignments: {attr_name: class_name}
    sub_components: Dict[str, str] = field(default_factory=dict)

    # List of statements in the construct method body
    construct_body: List[ast.stmt] = field(default_factory=list)


# Only these prefixes are recognized for R_VAR
RECOGNIZED_PREFIXES = ("pending_", "next_", "state_", "cfg_", "_cfg_")

# Methods that mutate the receiver (list/dict/set in place).
# Calls of the form s.X[i].<method>(...) or s.X.<method>(...) where <method>
# is in this set count as writes to s.X.
MUTATOR_METHODS = frozenset(
    {
        # list
        "append",
        "extend",
        "insert",
        "remove",
        "pop",
        "clear",
        "sort",
        "reverse",
        # dict
        "update",
        "setdefault",
        "popitem",
        # set
        "add",
        "discard",
    }
)

# Subset of MUTATOR_METHODS that empty the receiver entirely.
# These are treated as "clear writes" (equivalent to assigning None / empty
# collection / initial value) for clear-write filtering in usage maps.
CLEAR_METHODS = frozenset({"clear"})


def _get_s_mutation_base(node: ast.Call) -> Optional[str]:
    """If node is a mutating method call on s.X or s.X[...], return 'X'.

    Handles patterns (any depth, including sub-component state):
      s.X.append(...)              -> "X"
      s.X[i].append(...)           -> "X"
      s.X[i][j].pop(...)           -> "X"
      s.X.y.append(...)             -> "X"  (rare, but still a mutation of s.X.y)
      s.sub.state_X[i].append(...)  -> "state_X"   (sub-component state)
      s.a.b.c.state_X.pop(...)     -> "state_X"   (deep sub-component)

    Returns None if the call is not a mutator on a s.X base.
    """
    if not isinstance(node, ast.Call):
        return None
    if not isinstance(node.func, ast.Attribute):
        return None
    if node.func.attr not in MUTATOR_METHODS:
        return None
    receiver = node.func.value
    # Walk through Subscript chain to reach the base attribute
    if isinstance(receiver, ast.Subscript):
        # Try 2-level first (s.X[i] -> "X"), then fall back to deeper
        # sub-component state chains (s.sub.state_X[i] -> "state_X").
        base = _get_s_subscript_base(receiver)
        if base is not None:
            return base
        return _get_s_sub_state_base(receiver)
    # Direct attribute: s.X.append(...) or s.sub.state_X.append(...)
    if isinstance(receiver, ast.Attribute):
        # Try 2-level first (s.X -> "X"), then deeper sub-component chains.
        base = _get_s_attr_name(receiver)
        if base is not None:
            return base
        return _get_tracked_attr_from_s_chain(receiver)
    return None


def classify_prefix(base_name: str) -> str:
    """Classify a variable's base name (no leading underscores) by prefix.

    Returns: "pending" | "next" | "state" | "other"
    """
    for prefix in RECOGNIZED_PREFIXES:
        if base_name.startswith(prefix):
            return prefix.rstrip("_")
    return "other"


# ---------------------------------------------------------------------------
# Suppression checking
# ---------------------------------------------------------------------------


def is_suppressed(
    source_lines: List[str], line_no: int, rule: str, no_suppress: bool = False
) -> bool:
    """Check if a violation at line_no is suppressed by # cl_check: allow.

    line_no is 1-based. Returns True if suppressed.

    If no_suppress=True, always returns False (waivers are ignored).

    Checks the violation line itself, the previous line, AND up to 5 lines
    below it, so waivers can be placed inline (same line), on the line
    above the declaration (a common convention for multi-statement
    blocks), or on the closing-paren line of a multi-line statement
    (e.g. multi-line constructor calls whose waiver sits on the final
    line).
    """
    if no_suppress:
        return False
    if line_no < 1 or line_no > len(source_lines):
        return False
    # Scan from the line above the violation (line_no - 2 as 0-based index)
    # through up to 5 lines below it. Preserves the existing
    # violation-line + line-above scan while covering multi-line statements.
    start = max(0, line_no - 2)
    end = min(len(source_lines), line_no + 5)
    for candidate in source_lines[start:end]:
        if "# cl_check: allow" in candidate:
            # Check for rule-specific suppression
            match = re.search(r"# cl_check: allow=([A-Za-z0-9_,]+)", candidate)
            if match:
                allowed_rules = match.group(1).split(",")
                if rule in allowed_rules:
                    return True
            else:
                # General "# cl_check: allow" suppresses all rules
                return True
    return False


# ---------------------------------------------------------------------------
# AST helpers
# ---------------------------------------------------------------------------


def _is_attribute_s(node: ast.AST, attr: str) -> bool:
    """Check if node is `s.<attr>`."""
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "s"
        and node.attr == attr
    )


def _get_s_attr_name(node: ast.AST) -> Optional[str]:
    """If node is `s.XXX`, return 'XXX'. Otherwise None."""
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "s"
    ):
        return node.attr
    return None


def _get_s_subscript_base(target: ast.AST) -> Optional[str]:
    """Walk nested Subscript nodes to find the base `s.XXX` attribute.

    Handles `s.entries[i]`, `s.entries[i][j]`, `s.entries[i][j][k]`, etc.
    Returns the attribute name (e.g. "entries") or None.
    """
    current = target
    while isinstance(current, ast.Subscript):
        current = current.value
    return _get_s_attr_name(current)


# Tracked variable prefixes (state_*, pending_*, next_* with optional _ prefix).
# Used for sub-component state write detection (s.<sub>.<state_X>).
_TRACKED_PREFIXES = ("pending_", "next_", "state_")


def _is_tracked_attr_name(name: str) -> bool:
    """Return True if name (without leading _) starts with a tracked prefix."""
    base = name.lstrip("_")
    return any(base.startswith(p) for p in _TRACKED_PREFIXES)


def _get_tracked_attr_from_s_chain(node: ast.AST) -> Optional[str]:
    """If `node` is an attribute chain rooted at `s` that contains a tracked
    attribute, return the tracked attribute name. Otherwise None.

    Supports arbitrary depth (no level limit). The tracked attribute is the
    FIRST attribute in the chain (walking from `s` outward) whose name
    matches a tracked prefix (state_*, pending_*, next_*). Intermediates
    between `s` and the tracked attribute are sub-component attribute names
    and may be any depth.

    Handles (non-exhaustive):
      s.state_X                  -> "state_X"
      s.state_X.field            -> "state_X"
      s.sub.state_X              -> "state_X"
      s.sub.state_X.field        -> "state_X"
      s.a.b.c.d.state_X          -> "state_X"
      s.a.b.c.d.e.f.g.h.i.state_X -> "state_X"   (10+ levels)

    Non-tracked chains (root is not `s`, or no tracked attribute) return None:
      some_var.state_X           -> None (root not `s`)
      s.sub.field                -> None (no tracked attribute in chain)
    """
    if not isinstance(node, ast.Attribute):
        return None
    # Collect attribute names from the outermost Attribute down to the root.
    # Walk: node (Attribute) -> node.value (Attribute or Name) -> ...
    chain = []
    cur: ast.AST = node
    while isinstance(cur, ast.Attribute):
        chain.append(cur.attr)
        cur = cur.value
    # The root must be `s` (ast.Name with id "s"). Anything else (e.g. a
    # local variable, a call result) means this chain is not rooted at `s`.
    if not (isinstance(cur, ast.Name) and cur.id == "s"):
        return None
    # chain is in outermost-first order; reverse to walk s -> outward,
    # matching the textual order (s.attr0.attr1.attr2...).
    chain.reverse()
    # Return the FIRST tracked attribute encountered (closest to `s`).
    # This is the tracked variable; subsequent attributes are fields/sub-fields.
    for attr in chain:
        if _is_tracked_attr_name(attr):
            return attr
    return None


def _get_s_sub_state_base(target: ast.AST) -> Optional[str]:
    """Walk nested Subscript nodes to find the base tracked attribute.

    Like _get_s_subscript_base, but also handles sub-component state access
    patterns of arbitrary depth (e.g. `s.<sub>.<state_X>[...]` or
    `s.<a>.<b>.<c>.<state_X>[...]`). Returns the tracked attribute name
    (e.g. "state_lq") or None.

    Handles (non-exhaustive):
      s.state_X[i]                    -> "state_X"
      s.state_X[i][j]                 -> "state_X"
      s.sub.state_X[i]                -> "state_X"
      s.sub.state_X[i][j]             -> "state_X"
      s.a.b.c.d.state_X[i]            -> "state_X"
      s.a.b.c.d.state_X[i][j]         -> "state_X"
    """
    current = target
    while isinstance(current, ast.Subscript):
        current = current.value
    return _get_tracked_attr_from_s_chain(current)


def _get_call_func_name(node: ast.Call) -> Optional[str]:
    """Get the simple name of a call's function. E.g. s.foo() -> 'foo'."""
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    if isinstance(node.func, ast.Name):
        return node.func.id
    return None


def _get_call_receiver_name(node: ast.Call) -> Optional[str]:
    """For s.foo.bar(), return 'foo'. For s.foo(), return None."""
    if isinstance(node.func, ast.Attribute) and isinstance(
        node.func.value, ast.Attribute
    ):
        inner = node.func.value
        if isinstance(inner.value, ast.Name) and inner.value.id == "s":
            return inner.attr
    return None


def _is_ifc_alias(node: ast.expr) -> bool:
    """Check if RHS is a nested-attribute chain rooted at s — an interface
    alias from a sub-component.

    Detects patterns like:
      s.wb_csr_write = s.write_back.wb_csr_write       # direct port alias
      s.lsq_dtlb_req   = s.lsq.dtlb_req                 # sub-component port
      s.recv           = s.sub.recv                     # callee forwarded
      s.get_pc         = s.control.commit.get_pc       # deep method alias

    These are NOT state variables — they forward a sub-component's interface
    for external wiring.  They should be skipped by R_VAR/R_FV12 but still
    registered in caller_ifcs so R18 can flag internal calls on them.
    """
    if not isinstance(node, ast.Attribute):
        return False
    # Walk the attribute chain; root must be `s`.
    cur = node.value
    while isinstance(cur, ast.Attribute):
        cur = cur.value
    return isinstance(cur, ast.Name) and cur.id == "s"


def _contains_ifc_constructor(node: ast.expr) -> bool:
    """Recursively check if an expression contains CallerIfcCL() or CalleeIfcCL() calls.

    Detects interface arrays such as:
      s.ports = [CallerIfcCL() for _ in range(N)]
      s.ports = [[CallerIfcCL() for _ in range(M)] for _ in range(N)]
      s.ports = [CalleeIfcCL(...)] * N
      s.ports = [CallerIfcCL(), CallerIfcCL()]

    Returns True if the expression (recursively) contains an ifc constructor,
    meaning it should NOT be treated as a regular variable.
    """
    if isinstance(node, ast.Call):
        func_name = _get_call_func_name(node)
        if func_name in ("CallerIfcCL", "CalleeIfcCL"):
            return True
    if isinstance(node, ast.ListComp):
        return _contains_ifc_constructor(node.elt)
    if isinstance(node, ast.GeneratorExp):
        return _contains_ifc_constructor(node.elt)
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(_contains_ifc_constructor(elt) for elt in node.elts)
    if isinstance(node, ast.BinOp):
        # Covers [CallerIfcCL()] * N patterns
        return _contains_ifc_constructor(
            node.left
        ) or _contains_ifc_constructor(node.right)
    if isinstance(node, ast.IfExp):
        return _contains_ifc_constructor(
            node.body
        ) or _contains_ifc_constructor(node.orelse)
    return False


def _extract_ifc_array_info(
    node: ast.expr,
) -> Optional[Tuple[str, Optional[ast.Call]]]:
    """Walk into an interface array expression and return the ifc type + first constructor call.

    Returns ("caller", call_node) or ("callee", call_node) or None.
    The call_node is the first CallerIfcCL()/CalleeIfcCL() AST node found.
    Used to register interface arrays in caller_ifcs/callee_ifcs for R18/R29.
    """
    if isinstance(node, ast.Call):
        func_name = _get_call_func_name(node)
        if func_name == "CallerIfcCL":
            return ("caller", node)
        if func_name == "CalleeIfcCL":
            return ("callee", node)
        return None
    if isinstance(node, ast.ListComp):
        return _extract_ifc_array_info(node.elt)
    if isinstance(node, ast.GeneratorExp):
        return _extract_ifc_array_info(node.elt)
    if isinstance(node, (ast.List, ast.Tuple)):
        for elt in node.elts:
            result = _extract_ifc_array_info(elt)
            if result:
                return result
        return None
    if isinstance(node, ast.BinOp):
        result = _extract_ifc_array_info(node.left)
        if result:
            return result
        return _extract_ifc_array_info(node.right)
    if isinstance(node, ast.IfExp):
        result = _extract_ifc_array_info(node.body)
        if result:
            return result
        return _extract_ifc_array_info(node.orelse)
    return None


def _decorator_names(func_node: ast.FunctionDef) -> Set[str]:
    """Get the set of decorator names on a FunctionDef."""
    names = set()
    for dec in func_node.decorator_list:
        if isinstance(dec, ast.Name):
            names.add(dec.id)
        elif isinstance(dec, ast.Attribute):
            names.add(dec.attr)
    return names


# ---------------------------------------------------------------------------
# Signal access extraction
# ---------------------------------------------------------------------------


@dataclass
class SignalAccess:
    name: str  # attribute name on s (e.g. "pending_insert")
    line: int
    col: int


def extract_writes(body: ast.AST) -> List[SignalAccess]:
    """Extract all s.XXX write targets from an AST body.

    Detects: s.XXX = ..., s.XXX[idx] = ..., s.XXX <<= ..., s.XXX @= ...,
             and mutating method calls like s.X[i].append(...), s.X.pop(...).
    """
    writes = []

    class WriteVisitor(ast.NodeVisitor):
        def visit_Assign(self, node):
            for target in node.targets:
                self._check_target(target, node.lineno, node.col_offset)

        def visit_AugAssign(self, node):
            self._check_target(node.target, node.lineno, node.col_offset)
            self.generic_visit(node)

        def visit_Call(self, node):
            # Detect mutating method calls on s.X or s.X[...]:
            #   s._pending_fq_push_insts[tid].append(inst)
            #   s._pending_pop_count.pop(0)
            base = _get_s_mutation_base(node)
            if base:
                writes.append(SignalAccess(base, node.lineno, node.col_offset))
            self.generic_visit(node)

        def _check_target(self, target, line, col):
            # s.XXX = ...
            attr_name = _get_s_attr_name(target)
            if attr_name:
                writes.append(SignalAccess(attr_name, line, col))
            # s.XXX[idx] = ... or s.XXX[i][j] = ...
            if isinstance(target, ast.Subscript):
                attr_name = _get_s_subscript_base(target)
                if attr_name:
                    writes.append(SignalAccess(attr_name, line, col))
            # s.XXX.y = ... (nested attribute write)
            if isinstance(target, ast.Attribute) and isinstance(
                target.value, ast.Attribute
            ):
                outer = _get_s_attr_name(target.value)
                if outer:
                    writes.append(SignalAccess(outer, line, col))

    WriteVisitor().visit(body)
    return writes


def _is_cleared_value(
    node: ast.expr, init_node: Optional[ast.expr] = None
) -> bool:
    """Check if an AST node represents a cleared value.

    A cleared value is:
    - None or 0 literal
    - Empty collection literal: [], {}, () (semantically "emptied")
    - The construct's initial value (if init_node is provided and matches)
    """
    if isinstance(node, ast.Constant):
        if node.value is None or node.value == 0:
            return True
        # Empty tuple is a Constant in Python 3.8+
        if node.value == ():
            return True
    # Empty list literal: []
    if isinstance(node, ast.List) and not node.elts:
        return True
    # Empty dict literal: {}
    if isinstance(node, ast.Dict) and not node.keys:
        return True
    # Empty tuple literal: () (in older Python AST representations)
    if isinstance(node, ast.Tuple) and not node.elts:
        return True
    if init_node is not None and ast_literal_equal(node, init_node):
        return True
    # Also check against the array element initial value (for subscript writes)
    if init_node is not None:
        elem_init = _extract_array_element_init(init_node)
        if elem_init is not None and ast_literal_equal(node, elem_init):
            return True
    return False


def _extract_array_element_init(node: ast.expr) -> Optional[ast.expr]:
    """Extract the element initial value from an array initializer.

    Handles:
    - [val] * N  → BinOp(List([val]), Mult, ...)  → val
    - [val]      → List([val])                     → val
    - [v1, v2]   → List([v1, v2, ...])             → v1 (first element)
    """
    # [val] * N
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        if (
            isinstance(node.left, (ast.List, ast.Tuple))
            and len(node.left.elts) == 1
        ):
            return node.left.elts[0]
    # [val] or [v1, v2, ...]
    if isinstance(node, (ast.List, ast.Tuple)) and node.elts:
        return node.elts[0]
    return None


def extract_writes_with_values(
    body: ast.AST, initial_values: Optional[Dict[str, ast.expr]] = None
) -> List[Tuple[str, int, bool]]:
    """Extract all s.XXX write targets with a flag indicating if RHS is a cleared value.

    Returns list of (attr_name, line, is_cleared) tuples.
    is_cleared is True if the RHS is None, 0, or matches the variable's initial_value
    from the optional initial_values dict.

    Also detects mutating method calls (s.X[i].append(...), s.X.pop(...), etc.),
    which are always treated as non-cleared writes (the variable is mutated, not reset).

    Alias tracking: recognizes writes through dict/list element aliases, i.e. patterns
    like:
        entry = s.state_X[idx]
        entry["field"] = val      # detected as write to state_X
        entry[i] = val            # detected as write to state_X

    Aliases are local Name -> tracked_var_name mappings. They are created on
    assignments whose RHS is a Subscript or Attribute rooted at s.<tracked_var>,
    and invalidated when the alias is reassigned to a non-tracked RHS. This lets
    R15 catch the common CL model pattern of mutating dict-based state through
    local references, which previously bypassed the check.
    """
    writes = []

    # Determine which tracked prefixes we care about for alias RHS.
    # Aliases are only meaningful for state_* (R15) — but tracking pending_*/next_*
    # aliases too doesn't hurt: they don't violate R15, and the consumer filters by
    # prefix anyway. Match _VAR_PATTERN-equivalent: pending_*, next_*, state_* (with
    # optional leading _).
    _ALIAS_PREFIXES = ("pending_", "next_", "state_")

    def _is_tracked_attr_name(name: str) -> bool:
        """Return True if name (without leading _) starts with a tracked prefix."""
        base = name.lstrip("_")
        return any(base.startswith(p) for p in _ALIAS_PREFIXES)

    def _get_alias_base(node: ast.expr) -> Optional[str]:
        """If `node` is `s.<tracked>` or a Subscript/Attribute chain rooted at
        `s.<tracked>`, return the tracked attribute name. Otherwise None.
        Walks nested Subscript/Attribute so `s.state_X[i]`, `s.state_X[i][j]`,
        `s.state_X.field`, etc. all resolve to `state_X`.

        Also handles 3-level sub-component chains rooted at `s.<sub>.<tracked>`
        (e.g. `s.sq_store.state_sq[idx]` -> "state_sq", `s.lq_core.state_lq[i]`
        -> "state_lq"). This lets R15 catch alias writes through sub-component
        state arrays, e.g.:
            sq_entry = s.sq_store.state_sq[sq_idx]
            sq_entry["dependents"][lq_idx] = True   # write to state_sq
        """
        current = node
        # Peel Subscript wrappers (s.state_X[i] -> s.state_X)
        while isinstance(current, ast.Subscript):
            current = current.value
        # Now `current` is an Attribute chain. Use the module-level helper
        # which handles both 2-level (s.state_X) and 3-level (s.sub.state_X)
        # tracked attribute roots.
        return _get_tracked_attr_from_s_chain(current)

    class WriteVisitor(ast.NodeVisitor):
        def __init__(self):
            # local_var -> tracked_attr_name (e.g. {"entry": "state_lq"})
            self._alias_map: Dict[str, str] = {}

        def visit_Assign(self, node):
            # Track alias: `entry = s.state_X[idx]` or `entry = s.state_X.field`.
            # Visit RHS first (records reads on RHS), then handle targets.
            # NOTE: We do NOT call self.visit(node.value) here because the
            # standalone extract_reads pass handles reads. We only need to
            # detect alias creation, which is done in the target loop below.
            for target in node.targets:
                # Alias creation: target is a Name, RHS is Subscript/Attribute
                # rooted at s.<tracked>.
                if isinstance(target, ast.Name):
                    rhs = node.value
                    if isinstance(rhs, (ast.Subscript, ast.Attribute)):
                        alias_base = _get_alias_base(rhs)
                        if alias_base:
                            self._alias_map[target.id] = alias_base
                        else:
                            # Reassignment to a non-tracked RHS: invalidate
                            # any stale alias to prevent false positives.
                            self._alias_map.pop(target.id, None)
                    else:
                        self._alias_map.pop(target.id, None)
                self._check_target(
                    target, node.lineno, node.col_offset, node.value
                )

        def visit_AugAssign(self, node):
            # e.g. s.pending_x[tid] += 1 (atomic read-modify-write on s.X directly)
            self._check_target(node.target, node.lineno, node.col_offset, None)
            self.generic_visit(node)

        def visit_For(self, node):
            # for x in s.state_X: -> track x as alias to state_X (so
            # subsequent x["field"] = val is detected).
            iter_alias = _get_alias_base(node.iter)
            if iter_alias and isinstance(node.target, ast.Name):
                self._alias_map[node.target.id] = iter_alias
            self.generic_visit(node)

        def visit_Call(self, node):
            # Detect mutating method calls on s.X or s.X[...].
            # .clear() counts as a clear write (is_cleared=True) since it
            # empties the collection (equivalent to reset); other mutators
            # (append, extend, pop, etc.) are non-clear data writes.
            base = _get_s_mutation_base(node)
            if base:
                is_clear = (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr in CLEAR_METHODS
                )
                writes.append((base, node.lineno, is_clear))
            self.generic_visit(node)

        def _check_target(self, target, line, col, value):
            # Direct write: s.XXX = ...
            attr_name = _get_s_attr_name(target)
            if attr_name:
                init_node = (
                    initial_values.get(attr_name) if initial_values else None
                )
                is_cleared = (
                    _is_cleared_value(value, init_node) if value else False
                )
                writes.append((attr_name, line, is_cleared))
            # Direct subscript write: s.XXX[idx] = ... or s.XXX[i][j] = ...
            # Also handles 3-level sub-component state writes:
            #   s.<sub>.<state_X>[idx] = ...     (e.g. s.lq_core.state_lq[i]["f"] = v)
            #   s.<sub>.<state_X>[i][j] = ...    (e.g. s.sq_store.state_sq[i]["d"][j] = v)
            if isinstance(target, ast.Subscript):
                attr_name = _get_s_subscript_base(target)
                if attr_name:
                    init_node = (
                        initial_values.get(attr_name)
                        if initial_values
                        else None
                    )
                    is_cleared = (
                        _is_cleared_value(value, init_node) if value else False
                    )
                    writes.append((attr_name, line, is_cleared))
                else:
                    # 2-level base not found — try 3-level tracked base
                    # (s.<sub>.<state_X>[idx]). This catches direct writes to
                    # sub-component state arrays that the 2-level helper misses.
                    sub_state = _get_s_sub_state_base(target)
                    if sub_state:
                        init_node = (
                            initial_values.get(sub_state)
                            if initial_values
                            else None
                        )
                        is_cleared = (
                            _is_cleared_value(value, init_node)
                            if value
                            else False
                        )
                        writes.append((sub_state, line, is_cleared))
                    else:
                        # Indirect subscript write: alias[i] = ... where alias
                        # maps to a tracked variable.
                        base_node = target
                        while isinstance(base_node, ast.Subscript):
                            base_node = base_node.value
                        if (
                            isinstance(base_node, ast.Name)
                            and base_node.id in self._alias_map
                        ):
                            tracked = self._alias_map[base_node.id]
                            init_node = (
                                initial_values.get(tracked)
                                if initial_values
                                else None
                            )
                            is_cleared = (
                                _is_cleared_value(value, init_node)
                                if value
                                else False
                            )
                            writes.append((tracked, line, is_cleared))
            # Nested attribute write: s.X.y = ... (s.X is the base).
            # Also handles sub-component state field writes of any depth:
            #   s.sub.state_X.field = ...   -> "state_X"
            #   s.a.b.c.state_X.field = ... -> "state_X"
            if isinstance(target, ast.Attribute) and isinstance(
                target.value, ast.Attribute
            ):
                outer = _get_s_attr_name(target.value)
                if outer is None:
                    # 2-level failed — try deeper sub-component state chain.
                    outer = _get_tracked_attr_from_s_chain(target.value)
                if outer:
                    init_node = (
                        initial_values.get(outer) if initial_values else None
                    )
                    is_cleared = (
                        _is_cleared_value(value, init_node) if value else False
                    )
                    writes.append((outer, line, is_cleared))
            # Indirect field write: alias.field = ... where alias maps to a
            # tracked variable (e.g. entry["valid"] = True, where entry is
            # aliased to s.state_lq[idx]). Note: alias.field uses Attribute
            # target while alias[i] uses Subscript target (handled above).
            if isinstance(target, ast.Attribute) and isinstance(
                target.value, ast.Name
            ):
                name = target.value.id
                if name in self._alias_map:
                    tracked = self._alias_map[name]
                    init_node = (
                        initial_values.get(tracked) if initial_values else None
                    )
                    is_cleared = (
                        _is_cleared_value(value, init_node) if value else False
                    )
                    writes.append((tracked, line, is_cleared))

    WriteVisitor().visit(body)
    return writes


def extract_reads(body: ast.AST) -> List[SignalAccess]:
    """Extract all s.XXX read accesses from an AST body.

    Excludes write targets (handled by extract_writes).
    """
    reads = []
    # Collect write targets to exclude
    write_names = {(w.name, w.line) for w in extract_writes(body)}

    class ReadVisitor(ast.NodeVisitor):
        def visit_Attribute(self, node):
            attr_name = _get_s_attr_name(node)
            if attr_name:
                # Skip if this is the target of an assignment (handled by extract_writes)
                reads.append(
                    SignalAccess(attr_name, node.lineno, node.col_offset)
                )
            self.generic_visit(node)

    ReadVisitor().visit(body)
    return reads


def extract_calls_on_s(body: ast.AST) -> List[Tuple[str, str, int]]:
    """Extract s.XXX(...) and s.XXX[idx](...) calls from an AST body.

    Returns list of (port_name, full_call_str, line).
    """
    calls = []

    class CallVisitor(ast.NodeVisitor):
        def visit_Call(self, node):
            # s.port_name(...)
            if isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "s"
                ):
                    port = node.func.attr
                    calls.append((port, f"s.{port}(...)", node.lineno))
            # s.port_name[idx](...) — interface array subscript call
            elif isinstance(node.func, ast.Subscript):
                port = _get_s_subscript_base(node.func)
                if port:
                    calls.append((port, f"s.{port}[...](...)", node.lineno))
            self.generic_visit(node)

    CallVisitor().visit(body)
    return calls


def extract_subscript_writes(body: ast.AST) -> List[Tuple[str, int]]:
    """Extract s.XXX[idx] = ... patterns. Returns [(attr_name, line)]."""
    results = []

    class Visitor(ast.NodeVisitor):
        def visit_Assign(self, node):
            for target in node.targets:
                if isinstance(target, ast.Subscript):
                    attr = _get_s_attr_name(target.value)
                    if attr:
                        results.append((attr, node.lineno))
            self.generic_visit(node)

        def visit_AugAssign(self, node):
            if isinstance(node.target, ast.Subscript):
                attr = _get_s_attr_name(node.target.value)
                if attr:
                    results.append((attr, node.lineno))
            self.generic_visit(node)

    Visitor().visit(body)
    return results


# ---------------------------------------------------------------------------
# Call graph traversal for helper functions
# ---------------------------------------------------------------------------


def extract_local_calls(body: ast.AST) -> List[Tuple[str, int]]:
    """Extract calls to local functions defined in construct().

    Returns list of (function_name, line) for simple function calls
    and s.func_name() attribute calls.
    Does not include s.XXX() interface calls (known ifc ports).
    """
    calls = []

    class CallVisitor(ast.NodeVisitor):
        def visit_Call(self, node):
            # Check for simple function call: func_name(...)
            if isinstance(node.func, ast.Name):
                calls.append((node.func.id, node.lineno))
            # Check for s.func_name(...) — common pattern when functions
            # are stored as s._func = _func in construct
            elif isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "s"
                ):
                    calls.append((node.func.attr, node.lineno))
            self.generic_visit(node)

    CallVisitor().visit(body)
    return calls


def extract_all_writes_recursive(
    func_node: ast.AST,
    all_funcs: Dict[str, ast.FunctionDef],
    initial_values: Optional[Dict[str, ast.expr]] = None,
    visited: Optional[Set[str]] = None,
) -> List[Tuple[str, int, bool]]:
    """Extract all s.XXX writes from a function and its called helpers recursively.

    Args:
        func_node: The starting function to analyze
        all_funcs: Dict mapping function names to their AST nodes (from construct)
        initial_values: Optional dict of var_name -> init_node for clear-value detection
        visited: Set of already-visited function names (for cycle detection)

    Returns:
        List of (attr_name, line, is_cleared) tuples for all writes found
    """
    if visited is None:
        visited = set()

    all_writes = []

    def traverse(node: ast.AST, func_name: str):
        """Recursively traverse a function and its called helpers."""
        if func_name in visited:
            return
        visited.add(func_name)

        # Extract writes from this function
        writes = extract_writes_with_values(node, initial_values)
        all_writes.extend(writes)

        # Find and traverse calls to other local functions
        local_calls = extract_local_calls(node)
        for callee_name, _ in local_calls:
            if callee_name in all_funcs:
                traverse(all_funcs[callee_name], callee_name)

    traverse(func_node, getattr(func_node, "name", "<anonymous>"))
    return all_writes


def extract_all_writes_for_functions(
    func_nodes: List[ast.FunctionDef], all_funcs: Dict[str, ast.FunctionDef]
) -> Dict[str, List[Tuple[str, int, bool]]]:
    """Extract all writes from multiple functions (with helper traversal).

    Args:
        func_nodes: List of decorated functions to check
        all_funcs: Dict mapping function names to their AST nodes

    Returns:
        Dict mapping function name to list of (attr_name, line, is_none) writes
    """
    result = {}
    for func_node in func_nodes:
        func_name = func_node.name if hasattr(func_node, "name") else "<anon>"
        visited = set()
        result[func_name] = extract_all_writes_recursive(
            func_node, all_funcs, visited
        )
    return result


def extract_all_calls_recursive(
    func_node: ast.AST,
    all_funcs: Dict[str, ast.FunctionDef],
    visited: Optional[Set[str]] = None,
) -> List[Tuple[str, str, int]]:
    """Extract all s.port(...) calls from a function and its called helpers recursively.

    Args:
        func_node: The starting function to analyze
        all_funcs: Dict mapping function names to their AST nodes (from construct)
        visited: Set of already-visited function names (for cycle detection)

    Returns:
        List of (port_name, full_str, line) tuples for all interface calls found
    """
    if visited is None:
        visited = set()

    all_calls = []

    def traverse(node: ast.AST, func_name: str):
        """Recursively traverse a function and its called helpers."""
        if func_name in visited:
            return
        visited.add(func_name)

        # Extract calls from this function
        calls = extract_calls_on_s(node)
        all_calls.extend(calls)

        # Find and traverse calls to other local functions
        local_calls = extract_local_calls(node)
        for callee_name, _ in local_calls:
            if callee_name in all_funcs:
                traverse(all_funcs[callee_name], callee_name)

    traverse(func_node, getattr(func_node, "name", "<anonymous>"))
    return all_calls


def extract_all_nodes_of_type_recursive(
    func_node: ast.AST,
    all_funcs: Dict[str, ast.FunctionDef],
    node_type: type,
    visited: Optional[Set[str]] = None,
) -> List[Tuple[ast.AST, int]]:
    """Extract all nodes of a specific type from a function and its called helpers.

    Args:
        func_node: The starting function to analyze
        all_funcs: Dict mapping function names to their AST nodes (from construct)
        node_type: The AST node type to extract (e.g., ast.While, ast.For, ast.Call)
        visited: Set of already-visited function names (for cycle detection)

    Returns:
        List of (node, line) tuples for all matching nodes found
    """
    if visited is None:
        visited = set()

    all_nodes = []

    def traverse(node: ast.AST, func_name: str):
        """Recursively traverse a function and its called helpers."""
        if func_name in visited:
            return
        visited.add(func_name)

        # Extract nodes of the specified type from this function
        class NodeCollector(ast.NodeVisitor):
            def generic_visit(self, n):
                if isinstance(n, node_type):
                    all_nodes.append((n, getattr(n, "lineno", 0)))
                super().generic_visit(n)

        NodeCollector().visit(node)

        # Find and traverse calls to other local functions
        local_calls = extract_local_calls(node)
        for callee_name, _ in local_calls:
            if callee_name in all_funcs:
                traverse(all_funcs[callee_name], callee_name)

    traverse(func_node, getattr(func_node, "name", "<anonymous>"))
    return all_nodes


def find_loops_recursive(
    func_node: ast.AST,
    all_funcs: Dict[str, ast.FunctionDef],
    visited: Optional[Set[str]] = None,
) -> List[Tuple[ast.AST, str, int]]:
    """Find all loops (While/For) from a function and its called helpers recursively.

    Returns:
        List of (node, loop_type, line) tuples
    """
    if visited is None:
        visited = set()

    all_loops = []

    def traverse(node: ast.AST, func_name: str):
        if func_name in visited:
            return
        visited.add(func_name)

        class LoopFinder(ast.NodeVisitor):
            def visit_While(self, n):
                all_loops.append((n, "While", n.lineno))
                self.generic_visit(n)

            def visit_For(self, n):
                all_loops.append((n, "For", n.lineno))
                self.generic_visit(n)

        LoopFinder().visit(node)

        local_calls = extract_local_calls(node)
        for callee_name, _ in local_calls:
            if callee_name in all_funcs:
                traverse(all_funcs[callee_name], callee_name)

    traverse(func_node, getattr(func_node, "name", "<anonymous>"))
    return all_loops


def find_all_calls_recursive(
    func_node: ast.AST,
    all_funcs: Dict[str, ast.FunctionDef],
    visited: Optional[Set[str]] = None,
) -> List[Tuple[str, str, int]]:
    """Find all function/method calls from a function and its called helpers recursively.

    Returns:
        List of (func_name, full_str, line) tuples for all function calls
    """
    if visited is None:
        visited = set()

    all_calls = []

    def traverse(node: ast.AST, func_name: str):
        if func_name in visited:
            return
        visited.add(func_name)

        class CallFinder(ast.NodeVisitor):
            def visit_Call(self, n):
                if isinstance(n.func, ast.Name):
                    all_calls.append((n.func.id, n.func.id, n.lineno))
                elif isinstance(n.func, ast.Attribute):
                    # Skip s.attr calls (interface calls)
                    if not (
                        isinstance(n.func.value, ast.Name)
                        and n.func.value.id == "s"
                    ):
                        attr_name = n.func.attr
                        full_str = f"{_get_attr_chain(n.func)}"
                        all_calls.append((attr_name, full_str, n.lineno))
                self.generic_visit(n)

        CallFinder().visit(node)

        local_calls = extract_local_calls(node)
        for callee_name, _ in local_calls:
            if callee_name in all_funcs:
                traverse(all_funcs[callee_name], callee_name)

    traverse(func_node, getattr(func_node, "name", "<anonymous>"))
    return all_calls


# ---------------------------------------------------------------------------
# Component extraction
# ---------------------------------------------------------------------------


def extract_components(tree: ast.Module, filepath: str) -> List[ComponentInfo]:
    """Extract all Component subclasses from a module AST."""
    components = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        # Check if class inherits from Component or ComponentLevel6
        is_component = False
        for base in node.bases:
            base_name = None
            if isinstance(base, ast.Name):
                base_name = base.id
            elif isinstance(base, ast.Attribute):
                base_name = base.attr
            if base_name in ("Component", "ComponentLevel6"):
                is_component = True
                break
        if not is_component:
            continue

        comp = ComponentInfo(name=node.name, node=node, file=filepath)
        _extract_from_class(comp, node, filepath)
        components.append(comp)

    return components


def _extract_from_class(
    comp: ComponentInfo, class_node: ast.ClassDef, filepath: str
):
    """Extract all information from a Component class."""
    # Find construct method
    for item in class_node.body:
        if isinstance(item, ast.FunctionDef) and item.name == "construct":
            _extract_from_construct(comp, item, filepath)
            break


def _extract_from_construct(
    comp: ComponentInfo, construct_node: ast.FunctionDef, filepath: str
):
    """Extract all information from the construct() method body."""
    # Store the construct body for rules that need to inspect it (e.g., R30)
    comp.construct_body = list(construct_node.body)

    # First pass: collect all top-level FunctionDefs and their decorators
    func_defs = {}  # name -> FunctionDef
    for stmt in construct_node.body:
        if isinstance(stmt, ast.FunctionDef):
            func_defs[stmt.name] = stmt

    # Store ALL functions (including undecorated helpers) for call graph traversal
    comp.all_construct_funcs = dict(func_defs)

    # Also add class-level methods (outside construct) so rules can traverse
    # into them when called from construct-internal functions.
    for item in comp.node.body:
        if isinstance(item, ast.FunctionDef) and item.name != "construct":
            if item.name not in comp.all_construct_funcs:
                comp.all_construct_funcs[item.name] = item

    # Classify decorated functions
    for name, func_node in func_defs.items():
        decs = _decorator_names(func_node)
        if "update_ff" in decs:
            comp.update_ff_funcs.append(func_node)
        elif "update_once" in decs:
            comp.update_once_funcs.append(func_node)
        elif "update" in decs:
            comp.update_funcs.append(func_node)
        if "non_blocking" in decs:
            # @non_blocking creates a CalleeIfcCL
            _extract_non_blocking(comp, func_node, filepath)

    # Second pass: walk all statements for interface/variable declarations
    for stmt in construct_node.body:
        _extract_statement(comp, stmt, func_defs, filepath)

    # Third pass: find //= connections and caller usage
    _find_connections_and_usage(comp, construct_node)


def _extract_non_blocking(
    comp: ComponentInfo, func_node: ast.FunctionDef, filepath: str
):
    """Extract @non_blocking decorated method as a CalleeIfcCL."""
    # @non_blocking(rdy_func) or @non_blocking(lambda s: ...)
    rdy_always_true = False
    rdy_is_lambda = False
    rdy_lambda_node = None

    for dec in func_node.decorator_list:
        if (
            isinstance(dec, ast.Call)
            and isinstance(dec.func, ast.Name)
            and dec.func.id == "non_blocking"
        ):
            if dec.args:
                rdy_arg = dec.args[0]
                if isinstance(rdy_arg, ast.Lambda):
                    rdy_is_lambda = True
                    rdy_lambda_node = rdy_arg
                    # Check if lambda: True
                    if (
                        isinstance(rdy_arg.body, ast.Constant)
                        and rdy_arg.body.value is True
                    ):
                        rdy_always_true = True

    info = CalleeInfo(
        port_name=func_node.name,
        method_func_name=func_node.name,
        rdy_func_name="",
        rdy_is_lambda=rdy_is_lambda,
        rdy_lambda_node=rdy_lambda_node,
        rdy_always_true=rdy_always_true,
        type_arg="None",
        node=None,
        line=func_node.lineno,
    )
    comp.callee_ifcs[func_node.name] = info
    comp.local_methods[func_node.name] = (func_node, func_node.name)


def _extract_statement(
    comp: ComponentInfo, stmt: ast.stmt, func_defs: dict, filepath: str
):
    """Extract information from a single statement in construct()."""
    # Recurse into if/else and try/except bodies so conditionally-assigned
    # variables register (e.g. s.cfg_* assigned in an if/else block like
    # lq_core_cl.py's cfg_lq_per_thread / sq_store_cl.py's cfg_sq_per_thread).
    if isinstance(stmt, ast.If):
        for child in stmt.body + stmt.orelse:
            _extract_statement(comp, child, func_defs, filepath)
        return
    if isinstance(stmt, ast.Try):
        bodies = list(stmt.body)
        for handler in stmt.handlers:
            bodies.extend(handler.body)
        bodies.extend(stmt.orelse)
        bodies.extend(stmt.finalbody)
        for child in bodies:
            _extract_statement(comp, child, func_defs, filepath)
        return

    # Handle s.XXX = CalleeIfcCL(...) / CallerIfcCL(...)
    if isinstance(stmt, ast.Assign):
        for target in stmt.targets:
            attr_name = _get_s_attr_name(target)
            if attr_name and isinstance(stmt.value, ast.Call):
                call = stmt.value
                func_name = _get_call_func_name(call)
                if func_name == "CalleeIfcCL":
                    _extract_callee_ifc(comp, attr_name, call, stmt, func_defs)
                elif func_name == "CallerIfcCL":
                    _extract_caller_ifc(comp, attr_name, call, stmt)
                elif func_name and func_name[0].isupper():
                    # Sub-component instantiation: s.sub = SomeComponent(...)
                    comp.sub_components[attr_name] = func_name
                else:
                    # Variable declaration: s._var = ...
                    _extract_variable(comp, attr_name, stmt, func_defs)
            elif attr_name:
                # Check for interface arrays first — nested lists/comprehensions
                # containing CallerIfcCL() or CalleeIfcCL() constructors.
                # Register in caller_ifcs/callee_ifcs so R18/R29 can check them,
                # but skip variable registration to avoid false R_VAR/R_FV12.
                if _contains_ifc_constructor(stmt.value):
                    _extract_ifc_array(comp, attr_name, stmt)
                    continue
                # Check for sub-component interface aliases:
                #   s.X = s.sub.port  → forward for external wiring
                # Register as CallerIfcCL (is_connected=True) for R18/R29.
                if _is_ifc_alias(stmt.value):
                    _extract_ifc_alias(comp, attr_name, stmt)
                    continue
                # Could be variable or sub-component without args
                if isinstance(stmt.value, ast.Call):
                    func_name = _get_call_func_name(stmt.value)
                    if func_name and func_name[0].isupper():
                        comp.sub_components[attr_name] = func_name
                    else:
                        _extract_variable(comp, attr_name, stmt, func_defs)
                else:
                    _extract_variable(comp, attr_name, stmt, func_defs)

    # Handle setattr(s, name, CalleeIfcCL/CallerIfcCL)
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
        call = stmt.value
        if (
            isinstance(call.func, ast.Name)
            and call.func.id == "setattr"
            and len(call.args) >= 3
        ):
            # setattr(s, f"name_{i}", CallerIfcCL(...))
            if isinstance(call.args[0], ast.Name) and call.args[0].id == "s":
                value = call.args[2]
                if isinstance(value, ast.Call):
                    func_name = _get_call_func_name(value)
                    if func_name == "CalleeIfcCL":
                        # Dynamic CalleeIfcCL - record with a synthetic name
                        pass  # TODO: handle dynamic ports
                    elif func_name == "CallerIfcCL":
                        # Dynamic CallerIfcCL
                        type_arg = _extract_keyword(value, "Type")
                        # We can't resolve the dynamic name statically,
                        # but we can record the pattern
                        pass

    # Handle s.add_constraints(...)
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
        call = stmt.value
        if isinstance(call.func, ast.Attribute):
            attr = _get_s_attr_name(call.func)
            if attr == "add_constraints":
                comp.constraints.append(
                    ConstraintInfo(
                        raw=ast.dump(call),
                        line=call.lineno,
                    )
                )


def _extract_callee_ifc(
    comp: ComponentInfo,
    port_name: str,
    call: ast.Call,
    assign: ast.Assign,
    func_defs: dict,
):
    """Extract CalleeIfcCL declaration details."""
    method_name = ""
    rdy_func_name = None
    rdy_is_lambda = False
    rdy_lambda_node = None
    rdy_always_true = False
    type_arg = "None"
    delegate_name = ""

    for kw in call.keywords:
        if kw.arg == "method":
            if isinstance(kw.value, ast.Name):
                method_name = kw.value.id
            elif isinstance(kw.value, ast.Attribute):
                # method=s.method_name (bound method reference)
                # Extract the attribute name: s.recv_method -> recv_method
                method_name = kw.value.attr
            elif isinstance(kw.value, ast.Lambda):
                # Inline lambda method
                method_name = f"<lambda@{kw.value.lineno}>"
                rdy_is_lambda = True
                # Detect lambda delegation: lambda args: s.func(args) or
                # lambda args: func(args).  Store the delegate name for
                # write-tracking rules (R_VAR) to trace through without
                # registering the delegate as a local_method (which would
                # trigger R32 external-call checks on its internal calls).
                if isinstance(kw.value.body, ast.Call):
                    _call = kw.value.body
                    if isinstance(_call.func, ast.Name):
                        delegate_name = _call.func.id
                    elif (
                        isinstance(_call.func, ast.Attribute)
                        and isinstance(_call.func.value, ast.Name)
                        and _call.func.value.id == "s"
                    ):
                        delegate_name = _call.func.attr
        elif kw.arg == "rdy":
            if isinstance(kw.value, ast.Name):
                rdy_func_name = kw.value.id
                rdy_is_lambda = False
            elif isinstance(kw.value, ast.Lambda):
                rdy_is_lambda = True
                rdy_lambda_node = kw.value
                # Check if lambda: True
                if (
                    isinstance(kw.value.body, ast.Constant)
                    and kw.value.body.value is True
                ):
                    rdy_always_true = True
        elif kw.arg == "Type":
            if isinstance(kw.value, ast.Name):
                type_arg = kw.value.id
            elif isinstance(kw.value, ast.Constant):
                type_arg = str(kw.value.value)

    info = CalleeInfo(
        port_name=port_name,
        method_func_name=method_name,
        rdy_func_name=rdy_func_name or "",
        rdy_is_lambda=rdy_is_lambda,
        rdy_lambda_node=rdy_lambda_node,
        rdy_always_true=rdy_always_true,
        type_arg=type_arg,
        node=assign,
        line=assign.lineno,
        delegate_name=delegate_name,
    )
    comp.callee_ifcs[port_name] = info

    # Register the method function
    if method_name in func_defs:
        comp.local_methods[method_name] = (func_defs[method_name], port_name)
    # Also register the rdy function if it's a named function
    if rdy_func_name and rdy_func_name in func_defs:
        comp.local_methods[rdy_func_name] = (func_defs[rdy_func_name], "")


def _extract_caller_ifc(
    comp: ComponentInfo, port_name: str, call: ast.Call, assign: ast.Assign
):
    """Extract CallerIfcCL declaration details."""
    type_arg = "None"
    for kw in call.keywords:
        if kw.arg == "Type":
            if isinstance(kw.value, ast.Name):
                type_arg = kw.value.id
            elif isinstance(kw.value, ast.Constant):
                type_arg = str(kw.value.value)

    info = CallerInfo(
        port_name=port_name,
        type_arg=type_arg,
        node=assign,
        line=assign.lineno,
    )
    comp.caller_ifcs[port_name] = info


def _extract_ifc_array(
    comp: ComponentInfo, attr_name: str, assign: ast.Assign
):
    """Register an interface array (list-comp of CallerIfcCL/CalleeIfcCL) for R18/R29.

    Unlike _extract_caller_ifc / _extract_callee_ifc which handle direct
    s.X = CallerIfcCL() patterns, this handles nested arrays:
      s.ports = [[CallerIfcCL() for ...] for ...]
      s.ports = [CalleeIfcCL(...)] * N
    """
    ifc_info = _extract_ifc_array_info(assign.value)
    if not ifc_info:
        return
    ifc_type, first_call = ifc_info
    type_arg = _extract_keyword(first_call, "Type") if first_call else "None"

    if ifc_type == "caller":
        comp.caller_ifcs[attr_name] = CallerInfo(
            port_name=attr_name,
            type_arg=type_arg or "None",
            node=assign,
            line=assign.lineno,
        )
    elif ifc_type == "callee":
        method_name = (
            _extract_keyword(first_call, "method") if first_call else ""
        )
        rdy_func_name = (
            _extract_keyword(first_call, "rdy") if first_call else None
        )
        comp.callee_ifcs[attr_name] = CalleeInfo(
            port_name=attr_name,
            method_func_name=method_name or "",
            rdy_func_name=rdy_func_name or "",
            rdy_is_lambda=False,
            rdy_lambda_node=None,
            rdy_always_true=False,
            type_arg=type_arg or "None",
            node=assign,
            line=assign.lineno,
        )


def _extract_ifc_alias(
    comp: ComponentInfo, attr_name: str, assign: ast.Assign
):
    """Register a sub-component interface alias for R18/R29 checking.

    Detects: s.X = s.sub_component.port_name

    These are NOT state variables — they forward a sub-component's
    interface port for external wiring.  Registered as CallerIfcCL
    with is_connected=True so:
    - R_VAR / R_FV12 skip them (not in comp.variables)
    - R18 flags them if called internally (s.X(...) inside this component)
    - R29 does NOT flag them as unused (is_connected=True)
    """
    comp.caller_ifcs[attr_name] = CallerInfo(
        port_name=attr_name,
        type_arg="None",
        node=assign,
        line=assign.lineno,
        is_connected=True,  # alias exists for external connection
    )


def _extract_variable(
    comp: ComponentInfo,
    attr_name: str,
    assign: ast.Assign,
    func_defs: dict = None,
):
    """Extract a variable declaration s.XXX = ..."""
    # Skip if already registered as interface or sub-component
    if attr_name in comp.callee_ifcs or attr_name in comp.caller_ifcs:
        return
    # Skip interface arrays — nested lists/comprehensions containing
    # CallerIfcCL() or CalleeIfcCL() constructors (e.g. rf_write ports).
    # These are not state variables and should not be checked by R_VAR
    # or R_FV12.
    if _contains_ifc_constructor(assign.value):
        return
    # Skip sub-component interface aliases: s.X = s.sub.port
    if _is_ifc_alias(assign.value):
        return
    if attr_name in comp.sub_components:
        return
    # Skip function references (s.method_name = CalleeIfcCL(method=func_name))
    # where the RHS is a Name referring to a local function
    if isinstance(assign.value, ast.Name):
        rhs_name = assign.value.id
        if rhs_name in comp.local_methods:
            return
        # Check if the RHS name is a function defined in construct
        if func_defs and rhs_name in func_defs:
            return
        # Skip assignments that reference decorated functions (update blocks)
        if rhs_name.startswith("up_"):
            return
    # Skip if the value is a CalleeIfcCL/CallerIfcCL constructor (already handled)
    if isinstance(assign.value, ast.Call):
        func_name = _get_call_func_name(assign.value)
        if func_name in (
            "CalleeIfcCL",
            "CallerIfcCL",
            "RecvIfcRTL",
            "SendIfcRTL",
            "InPort",
            "OutPort",
            "Wire",
        ):
            return
    # Skip names without leading underscore that look like interface ports.
    # Public attributes initialized with non-interface constructors are likely
    # state variables (e.g., s.free_head = 0).  Register them so R_VAR can
    # flag missing prefixes.  Interface/Wire constructors are already filtered
    # above, so any remaining public attribute is worth checking.
    if not attr_name.startswith("_"):
        # Check if the RHS is a Call to something that looks like an interface
        # constructor we might have missed (e.g. user-defined port types).
        # If so, skip it.
        if isinstance(assign.value, ast.Call):
            func_name = _get_call_func_name(assign.value)
            if func_name and func_name[0].isupper():
                # Component instantiation — skip
                return
        # Fall through: register public attribute for R_VAR checking

    # Strip leading underscores for base_name
    base_name = attr_name.lstrip("_")
    prefix = classify_prefix(base_name)

    # Check if initialized with a list (array)
    is_array = isinstance(assign.value, ast.List)

    comp.variables[attr_name] = VarInfo(
        name=attr_name,
        base_name=base_name,
        prefix=prefix,
        is_array=is_array,
        init_node=assign.value,
        line=assign.lineno,
    )


def _extract_keyword(call: ast.Call, keyword: str) -> Optional[str]:
    """Extract a keyword argument value as string."""
    for kw in call.keywords:
        if kw.arg == keyword:
            if isinstance(kw.value, ast.Name):
                return kw.value.id
            elif isinstance(kw.value, ast.Constant):
                return str(kw.value.value)
    return None


def _find_connections_and_usage(
    comp: ComponentInfo, construct_node: ast.FunctionDef
):
    """Find //= and connect() connections, and CallerIfcCL call usage."""
    source = ast.dump(construct_node)

    def _is_s_attr(node: ast.AST) -> bool:
        return (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "s"
        )

    def _mark_connected(attr: str):
        if attr in comp.caller_ifcs:
            comp.caller_ifcs[attr].is_connected = True

    class UsageVisitor(ast.NodeVisitor):
        def visit_Call(self, node):
            # s.port_name(...) — caller call
            if isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "s"
                ):
                    port = node.func.attr
                    if port in comp.caller_ifcs:
                        comp.caller_ifcs[port].is_called = True
            # s.port_name[idx](...) — interface array subscript call
            elif isinstance(node.func, ast.Subscript):
                port = _get_s_subscript_base(node.func)
                if port and port in comp.caller_ifcs:
                    comp.caller_ifcs[port].is_called = True

            # s.connect(s.parent, ...) — connect connection
            if isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "s"
                ):
                    if node.func.attr in ("connect", "connect_extra"):
                        for arg in node.args:
                            # Pattern 1: //= inside connect_extra(string)
                            if isinstance(arg, ast.Constant) and isinstance(
                                arg.value, str
                            ):
                                import re

                                for m in re.finditer(
                                    r"s\.(\w+)\s*//=\s*", arg.value
                                ):
                                    _mark_connected(m.group(1))
                            # Pattern 2: s.port (plain attribute)
                            elif _is_s_attr(arg):
                                _mark_connected(arg.attr)
                            # Pattern 3: s.port //= ... (augassign — FloorDiv)
                            elif isinstance(arg, ast.AugAssign) and isinstance(
                                arg.op, ast.FloorDiv
                            ):
                                attr = _get_s_attr_name(arg.target)
                                if attr:
                                    _mark_connected(attr)
            self.generic_visit(node)

        def visit_AugAssign(self, node):
            # s.port_name //= ...  (FloorDiv in AST)
            if isinstance(node.op, ast.FloorDiv):
                attr = _get_s_attr_name(node.target)
                if attr:
                    _mark_connected(attr)
            self.generic_visit(node)

    UsageVisitor().visit(construct_node)


# ---------------------------------------------------------------------------
# Reset branch extraction
# ---------------------------------------------------------------------------


def extract_reset_branches(
    func_node: ast.FunctionDef,
) -> Tuple[Set[str], Set[str]]:
    """Extract variable names written in reset vs else branches of @update_ff.

    Returns (reset_vars, else_vars) where each is a set of attr names.
    """
    reset_vars = set()
    else_vars = set()

    for stmt in func_node.body:
        if isinstance(stmt, ast.If):
            # Check if this is `if s.reset:`
            if _is_attribute_s(stmt.test, "reset"):
                # Collect writes from the reset branch
                for var in extract_writes(stmt):
                    reset_vars.add(var.name)
                # Collect writes from the else branch
                if stmt.orelse:
                    # orelse is a list of stmts — wrap in ast.Module for visiting
                    for else_stmt in stmt.orelse:
                        for var in extract_writes(else_stmt):
                            else_vars.add(var.name)
            else:
                # Not a reset if — collect all writes
                for var in extract_writes(stmt):
                    else_vars.add(var.name)
        else:
            # Non-if statement in @update_ff body
            for var in extract_writes(stmt):
                else_vars.add(var.name)

    return reset_vars, else_vars


# ---------------------------------------------------------------------------
# Lambda body analysis
# ---------------------------------------------------------------------------


def lambda_references_var(lambda_node: ast.Lambda, var_name: str) -> bool:
    """Check if a lambda body references s.<var_name>."""
    found = False

    class Visitor(ast.NodeVisitor):
        nonlocal found

        def visit_Attribute(self, node):
            nonlocal found
            attr = _get_s_attr_name(node)
            if attr == var_name or attr == f"_{var_name}":
                found = True
            self.generic_visit(node)

    Visitor().visit(lambda_node)
    return found


def func_references_var(
    func_node: ast.FunctionDef,
    var_name: str,
    all_funcs: Optional[Dict[str, ast.FunctionDef]] = None,
    visited: Optional[Set[str]] = None,
) -> bool:
    """Check if a function body references s.<var_name>.

    If all_funcs is provided, also checks called helper functions recursively.
    """
    if all_funcs is None:
        all_funcs = {}
    if visited is None:
        visited = set()

    found = False

    class Visitor(ast.NodeVisitor):
        nonlocal found

        def visit_Attribute(self, node):
            nonlocal found
            attr = _get_s_attr_name(node)
            if attr == var_name or attr == f"_{var_name}":
                found = True
            self.generic_visit(node)

        def visit_Call(self, node):
            nonlocal found
            # Follow calls to local functions
            if isinstance(node.func, ast.Name):
                callee_name = node.func.id
                if callee_name in all_funcs and callee_name not in visited:
                    visited.add(callee_name)
                    callee_node = all_funcs[callee_name]
                    if func_references_var(
                        callee_node, var_name, all_funcs, visited
                    ):
                        found = True
            elif isinstance(node.func, ast.Attribute):
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "s"
                ):
                    callee_name = node.func.attr
                    if callee_name in all_funcs and callee_name not in visited:
                        visited.add(callee_name)
                        callee_node = all_funcs[callee_name]
                        if func_references_var(
                            callee_node, var_name, all_funcs, visited
                        ):
                            found = True
            self.generic_visit(node)

    Visitor().visit(func_node)
    return found


# ---------------------------------------------------------------------------
# While / For loop detection
# ---------------------------------------------------------------------------


def contains_while(node: ast.AST) -> List[int]:
    """Return line numbers of all While nodes in the AST."""
    lines = []

    class Visitor(ast.NodeVisitor):
        def visit_While(self, node):
            lines.append(node.lineno)
            self.generic_visit(node)

    Visitor().visit(node)
    return lines


def contains_non_range_for(node: ast.AST) -> List[Tuple[int, str]]:
    """Return (line, iter_desc) for For loops that don't iterate over range()."""
    results = []

    class Visitor(ast.NodeVisitor):
        def visit_For(self, node):
            # Check if iterator is range(...)
            is_range = False
            if isinstance(node.iter, ast.Call):
                func_name = _get_call_func_name(node.iter)
                if func_name == "range":
                    is_range = True

            if not is_range:
                # Describe the iterator
                iter_desc = ast.dump(node.iter)
                if isinstance(node.iter, ast.Name):
                    iter_desc = node.iter.id
                elif isinstance(node.iter, ast.Attribute):
                    attr = _get_s_attr_name(node.iter)
                    if attr:
                        iter_desc = f"s.{attr}"
                elif isinstance(node.iter, ast.Call):
                    func_name = _get_call_func_name(node.iter)
                    if func_name:
                        iter_desc = f"{func_name}()"
                results.append((node.lineno, iter_desc))

            self.generic_visit(node)

    Visitor().visit(node)
    return results


# ---------------------------------------------------------------------------
# AST literal comparison
# ---------------------------------------------------------------------------


def _normalized_dump(node: ast.AST) -> str:
    """Structural dump of an expression: field names and line/col noise dropped."""
    return ast.dump(node, annotate_fields=False, include_attributes=False)


def ast_literal_equal(node_a: ast.expr, node_b: ast.expr) -> bool:
    """Compare two AST expression nodes for literal value equality.

    Handles:
    - Structurally identical expressions of ANY node type (ListComp,
      GeneratorExp, ...) — equal normalised dumps short-circuit to equal
    - Constants (int, bool, None, str)
    - Lists/tuples of literals (recursive)
    - Name references (must match exactly)
    - UnaryOp (-N)
    """
    if type(node_a) != type(node_b):
        return False

    # Two copies of the same expression are the same value even when the
    # node type has no literal case below — e.g. the ITLB's
    # `[_ITLBEntry() for _ in range(cfg_itlb_size)]` written once in construct
    # and once in the reset branch.
    if _normalized_dump(node_a) == _normalized_dump(node_b):
        return True

    if isinstance(node_a, ast.Constant):
        return (
            isinstance(node_b, ast.Constant) and node_a.value == node_b.value
        )

    if isinstance(node_a, ast.List):
        return (
            isinstance(node_b, ast.List)
            and len(node_a.elts) == len(node_b.elts)
            and all(
                ast_literal_equal(a, b)
                for a, b in zip(node_a.elts, node_b.elts)
            )
        )

    if isinstance(node_a, ast.Tuple):
        return (
            isinstance(node_b, ast.Tuple)
            and len(node_a.elts) == len(node_b.elts)
            and all(
                ast_literal_equal(a, b)
                for a, b in zip(node_a.elts, node_b.elts)
            )
        )

    if isinstance(node_a, ast.Name):
        return isinstance(node_b, ast.Name) and node_a.id == node_b.id

    if isinstance(node_a, ast.Attribute):
        return (
            isinstance(node_b, ast.Attribute)
            and node_a.attr == node_b.attr
            and ast_literal_equal(node_a.value, node_b.value)
        )

    if isinstance(node_a, ast.UnaryOp):
        if isinstance(node_a.op, ast.USub):
            return (
                isinstance(node_b, ast.UnaryOp)
                and isinstance(node_b.op, ast.USub)
                and ast_literal_equal(node_a.operand, node_b.operand)
            )
        if isinstance(node_a.op, ast.Not):
            return (
                isinstance(node_b, ast.UnaryOp)
                and isinstance(node_b.op, ast.Not)
                and ast_literal_equal(node_a.operand, node_b.operand)
            )

    # BinOp/Call support lets reset expressions like `[None] * (cfg_n // cfg_a)`
    # or helper calls (`_make_state_entries()`) match their construct initializers.
    if isinstance(node_a, ast.BinOp):
        return (
            isinstance(node_b, ast.BinOp)
            and type(node_a.op) == type(node_b.op)
            and ast_literal_equal(node_a.left, node_b.left)
            and ast_literal_equal(node_a.right, node_b.right)
        )

    if isinstance(node_a, ast.Call):
        return (
            isinstance(node_b, ast.Call)
            and ast_literal_equal(node_a.func, node_b.func)
            and len(node_a.args) == len(node_b.args)
            and all(
                ast_literal_equal(a, b)
                for a, b in zip(node_a.args, node_b.args)
            )
            and len(node_a.keywords) == len(node_b.keywords)
            and all(
                ka.arg == kb.arg and ast_literal_equal(ka.value, kb.value)
                for ka, kb in zip(node_a.keywords, node_b.keywords)
            )
        )

    return False


# ---------------------------------------------------------------------------
# Reset / non-reset write extraction
# ---------------------------------------------------------------------------


def extract_reset_writes_values(
    func_node: ast.FunctionDef,
) -> List[Tuple[str, int, ast.expr]]:
    """Extract variable names and their RHS from @update_ff's 'if s.reset:' branch.

    Returns list of (attr_name, line, rhs_node) for writes in the reset branch.
    Used by R17 to verify reset values match construct initial values.
    """
    writes = []

    for stmt in func_node.body:
        if isinstance(stmt, ast.If) and _is_attribute_s(stmt.test, "reset"):
            # Collect all assignments from the reset branch
            for inner in ast.walk(stmt):
                if isinstance(inner, ast.Assign):
                    for target in inner.targets:
                        attr_name = _get_s_attr_name(target)
                        if attr_name:
                            writes.append(
                                (attr_name, inner.lineno, inner.value)
                            )
                        if isinstance(target, ast.Subscript):
                            attr_name = _get_s_subscript_base(target)
                            if attr_name:
                                writes.append(
                                    (attr_name, inner.lineno, inner.value)
                                )

    return writes


# ---------------------------------------------------------------------------
# Construct initializer validation (R_FV12)
# ---------------------------------------------------------------------------


def extract_const_funcs(
    comp: ComponentInfo, source_lines: List[str]
) -> Set[str]:
    """Return the construct-local functions marked `# cl_check: const_func`.

    The marker sits on the line immediately above the `def`, declaring the
    helper a pure constant factory.  R_FV12 verifies that contract (no writes
    to s.*, no interface calls, returns a value); the other rules treat a call
    to such a helper as a constant / pure expression.
    """
    const_funcs: Set[str] = set()
    for stmt in comp.construct_body:
        if not isinstance(stmt, ast.FunctionDef):
            continue
        marker_line = stmt.lineno - 2  # 1-based line numbering: -2 = line above
        if 0 <= marker_line < len(source_lines):
            if "# cl_check: const_func" in source_lines[marker_line]:
                const_funcs.add(stmt.name)
    return const_funcs


def is_valid_initializer(
    node: ast.expr,
    cfg_params: Set[str],
    const_funcs: Optional[Set[str]] = None,
) -> bool:
    """Check if an AST node is a valid construct initializer.

    Valid initializers (fv-strict):
    - Literal constants (int, bool, None, str, float)
    - cfg_ parameter names (plain Name references)
    - Lists/tuples where all elements are valid
    - Unary ops (-N, not X) on valid operands
    - Binary ops (+, -, <<, *, etc.) on valid operands
    - s.XXX references where XXX is NOT a pending_/next_/state_ variable
      (i.e. class constants like s.INVALID are allowed)
    - Calls to @const-decorated factory functions (if const_funcs provided)

    Invalid:
    - Method/function calls (unless @const)
    - References to mutable state variables (s._pending_*, s._next_*, s._state_*)
    """
    if const_funcs is None:
        const_funcs = set()

    # Constant literal
    if isinstance(node, ast.Constant):
        return True

    # cfg parameter name
    if isinstance(node, ast.Name):
        return node.id in cfg_params

    # List/Tuple — all elements must be valid
    if isinstance(node, (ast.List, ast.Tuple)):
        return all(
            is_valid_initializer(elt, cfg_params, const_funcs)
            for elt in node.elts
        )

    # UnaryOp: -N, not X
    if isinstance(node, ast.UnaryOp):
        return is_valid_initializer(node.operand, cfg_params, const_funcs)

    # BinOp: arithmetic on valid operands (covers [val]*N, 1<<n, cfg-1, etc.)
    if isinstance(node, ast.BinOp):
        return is_valid_initializer(
            node.left, cfg_params, const_funcs
        ) and is_valid_initializer(node.right, cfg_params, const_funcs)

    # s.XXX — allow if NOT a mutable tracked variable
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "s"
    ):
        base = node.attr.lstrip("_")
        if (
            base.startswith("pending_")
            or base.startswith("next_")
            or base.startswith("state_")
        ):
            return False  # mutable variable
        return True  # class constant (s.INVALID, s.MAX_ENTRIES, etc.)

    # Module-level constant attribute references like FetchStatus.Idle,
    # _ICacheBufState.Free, BranchType.NoBranch — these are IntEnum or
    # class constants imported at module level. Treat as valid constants
    # (the value is fixed at import time and never mutated).
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        return True  # module-level Enum/class constant reference

    # Call to a @const-decorated function: treat as constant factory
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in const_funcs

    # Everything else is invalid
    return False


def extract_non_reset_writes(
    func_node: ast.FunctionDef,
    initial_values: Optional[Dict[str, ast.expr]] = None,
) -> List[Tuple[str, int, bool]]:
    """Extract writes from @update_ff excluding the 'if s.reset:' branch.

    Returns list of (attr_name, line, is_cleared) tuples from:
    - else branch of 'if s.reset:'
    - Any statements outside 'if s.reset:'

    is_cleared takes initial_values into account if provided.
    """
    writes = []

    for stmt in func_node.body:
        if isinstance(stmt, ast.If):
            if _is_attribute_s(stmt.test, "reset"):
                if stmt.orelse:
                    for else_stmt in stmt.orelse:
                        writes.extend(
                            extract_writes_with_values(
                                else_stmt, initial_values
                            )
                        )
            else:
                writes.extend(extract_writes_with_values(stmt, initial_values))
        else:
            writes.extend(extract_writes_with_values(stmt, initial_values))

    return writes


def extract_all_non_reset_writes_recursive(
    func_node: ast.AST,
    all_funcs: Dict[str, ast.FunctionDef],
    initial_values: Optional[Dict[str, ast.expr]] = None,
    visited: Optional[Set[str]] = None,
) -> List[Tuple[str, int, bool]]:
    """Extract all s.XXX writes from @update_ff (excluding reset) and helpers.

    Like extract_all_writes_recursive but skips 'if s.reset:' branches.
    Used by _build_usage_map for @update_ff write tracking.
    """
    if visited is None:
        visited = set()

    all_writes = []

    def traverse(node: ast.AST, func_name: str):
        if func_name in visited:
            return
        visited.add(func_name)

        if isinstance(node, ast.FunctionDef):
            writes = extract_non_reset_writes(node, initial_values)
        else:
            writes = extract_writes_with_values(node, initial_values)
        all_writes.extend(writes)

        local_calls = extract_local_calls(node)
        for callee_name, _ in local_calls:
            if callee_name in all_funcs:
                traverse(all_funcs[callee_name], callee_name)

    traverse(func_node, getattr(func_node, "name", "<anonymous>"))
    return all_writes


# ---------------------------------------------------------------------------
# Name collision detection
# ---------------------------------------------------------------------------


def detect_name_collisions(
    variables: Dict[str, VarInfo],
) -> List[Tuple[str, str, int]]:
    """Detect variable pairs that differ only by a leading underscore.

    Returns list of (name1, name2, line) where name1 and name2 collide.
    """
    collisions = []
    seen_base = {}

    for name, info in variables.items():
        base = info.base_name
        if base in seen_base:
            prev_name, prev_line = seen_base[base]
            collisions.append((prev_name, name, prev_line))
        else:
            seen_base[base] = (name, info.line)

    return collisions


# ---------------------------------------------------------------------------
# Extended clear-value check
# ---------------------------------------------------------------------------


def is_cleared_or_initial(
    node: ast.expr, init_node: Optional[ast.expr]
) -> bool:
    """Check if an AST value node represents a cleared or initial value.

    Returns True if the RHS is:
    - None or 0 literal
    - Equal to the construct's initial value (if provided)
    """
    if _is_cleared_value(node):
        return True
    if init_node is not None and ast_literal_equal(node, init_node):
        return True
    return False


# ---------------------------------------------------------------------------
# Recursion detection
# ---------------------------------------------------------------------------


def detect_recursion(
    func_defs: Dict[str, ast.FunctionDef],
) -> List[Tuple[str, str, int]]:
    """Detect recursive calls among local functions.

    Returns [(caller, callee, line)] for each recursive call found.
    """
    # Build call graph
    calls = {}  # func_name -> set of (called_name, line)
    for name, func_node in func_defs.items():
        called = set()

        class CallVisitor(ast.NodeVisitor):
            def visit_Call(self, node):
                if (
                    isinstance(node.func, ast.Name)
                    and node.func.id in func_defs
                ):
                    called.add((node.func.id, node.lineno))
                self.generic_visit(node)

        CallVisitor().visit(func_node)
        calls[name] = called

    # Detect direct recursion
    results = []
    for name, called_set in calls.items():
        for called_name, line in called_set:
            if called_name == name:
                results.append((name, called_name, line))

    # Detect indirect recursion (cycles in call graph)
    def find_cycles(start, current, visited, path):
        if current in visited:
            # Found a cycle
            cycle_start = path.index(current) if current in path else -1
            if cycle_start >= 0:
                return True
            return False
        visited.add(current)
        path.append(current)
        for next_name, _ in calls.get(current, set()):
            if next_name == start and len(path) > 1:
                results.append((start, next_name, 0))
            elif find_cycles(start, next_name, visited, path):
                return True
        path.pop()
        return False

    for name in func_defs:
        find_cycles(name, name, set(), [])

    return results


# ---------------------------------------------------------------------------
# Dynamic allocation detection
# ---------------------------------------------------------------------------


def extract_dynamic_allocations(node: ast.AST) -> List[Tuple[str, str, int]]:
    """Detect dynamic list/dict operations.

    Returns [(method, target_desc, line)].
    """
    results = []

    class Visitor(ast.NodeVisitor):
        def visit_Call(self, node):
            # s.list.append(...), s.list.extend(...), s.list.insert(...)
            if isinstance(node.func, ast.Attribute):
                method = node.func.attr
                if method in ("append", "extend", "insert"):
                    target = _get_s_attr_name(node.func.value)
                    if target:
                        results.append((method, f"s.{target}", node.lineno))
                    elif isinstance(node.func.value, ast.Attribute):
                        inner = _get_s_attr_name(node.func.value)
                        if inner:
                            results.append((method, f"s.{inner}", node.lineno))

                # list.pop(0) — O(N)
                if method == "pop":
                    if node.args:
                        first_arg = node.args[0]
                        if (
                            isinstance(first_arg, ast.Constant)
                            and first_arg.value == 0
                        ):
                            target = _get_s_attr_name(node.func.value)
                            if target:
                                results.append(
                                    ("pop(0)", f"s.{target}", node.lineno)
                                )

            self.generic_visit(node)

        def visit_Subscript(self, node):
            # dict[key] = val — detected via Assign target
            pass  # Handled in extract_writes

    Visitor().visit(node)
    return results
