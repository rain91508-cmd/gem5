# CL Static Checker — Implementation Specification

A Python AST-based static checker for PyMTL3 CL (cycle-level) modeling code.
Detects common violations of the CL 5-layer design pattern and coding discipline rules.

## Architecture

```
cl_checker/
├── __init__.py          # Package init, public API
├── spec.md              # This file
├── checker.py           # Main entry: CLChecker class, orchestration
├── ast_utils.py         # AST helpers: decorator detection, s.* access, etc.
├── rules/
│   ├── __init__.py
│   ├── r05_no_while.py              # R05: No while loops in @update/@update_ff
│   ├── r14_single_writer_state.py   # R14: Each state var updated in exactly one @update_ff
│   ├── r14a_single_writer_pending.py # R14a: Each pending var updated in exactly one callee method
│   ├── r14b_single_writer_next.py   # R14b: Each next var updated in exactly one @update_once
│   ├── r15_no_state_outside_ff.py   # R15: No state mutation outside @update_ff
│   ├── r16_no_ifc_in_ff.py          # R16: @update_ff must not contain interface calls
│   ├── r17_explicit_reset.py        # R17: All state has explicit reset value
│   ├── r18_ifc_call_location.py     # R18: Interface calls only in @update_once; no CallerIfcCL in callee
│   ├── r19_callee_only_pending.py   # R19: CalleeIfcCL methods only write pending_*
│   ├── r20_rdy_checks_pending.py    # R20: rdy() guard checks pending buffer availability
│   ├── r21_no_while_all.py          # R21: No while loops anywhere in construct
│   ├── r22_no_recursion.py          # R22: No recursive algorithms
│   ├── r23_range_only.py            # R23: All loops use for i in range(N)
│   ├── r24_no_dyn_alloc.py          # R24: No dynamically growing lists/dicts
│   ├── r26_use_ifc_ports.py         # R26: Cross-component calls use CalleeIfcCL/CallerIfcCL
│   ├── r27_rdy_required.py          # R27: All interfaces have rdy() methods
│   ├── r28_dataclass_types.py       # R28: All message types use @dataclass
│   ├── r29_no_unused_ports.py       # R29: No unused CallerIfcCL/CalleeIfcCL ports
│   ├── r37_callback_warn.py         # R37: Callback patterns flagged (warning only)
│   └── r_var_prefix.py              # R_VAR: Variables must have pending_/next_/state_ prefix
└── violations.py        # Violation dataclass, severity levels
```

---

## Core Data Structures

### Violation

```python
@dataclass
class Violation:
    rule: str              # e.g. "R15"
    severity: str          # "error" | "warning"
    message: str           # Human-readable description
    file: str              # Source file path
    line: int              # Line number
    col: int               # Column offset
    context: str = ""      # Surrounding code snippet (optional)
```

### ComponentInfo (extracted per Component subclass)

```python
@dataclass
class ComponentInfo:
    name: str
    node: ast.ClassDef
    file: str

    # Decorated functions
    update_ff_funcs: List[ast.FunctionDef]     # @update_ff
    update_once_funcs: List[ast.FunctionDef]   # @update_once
    update_funcs: List[ast.FunctionDef]        # @update

    # CalleeIfcCL declarations: {port_name: CalleeInfo}
    callee_ifcs: Dict[str, CalleeInfo]
    # CallerIfcCL declarations: {port_name: CallerInfo}
    caller_ifcs: Dict[str, CallerInfo]

    # Variable declarations found in construct(): {var_name: VarInfo}
    variables: Dict[str, VarInfo]

    # add_constraints calls
    constraints: List[ConstraintInfo]

    # Method bodies defined in construct() (CalleeIfcCL method= functions)
    # Maps local function name → (FunctionDef, CalleeInfo that uses it)
    local_methods: Dict[str, Tuple[ast.FunctionDef, str]]
```

### CalleeInfo

```python
@dataclass
class CalleeInfo:
    port_name: str           # e.g. "s.insert"
    method_func_name: str    # name of the local function passed as method=
    rdy_func_name: str       # name of rdy function, or "" if lambda, or None if absent
    rdy_is_lambda: bool      # True if rdy=lambda:...
    rdy_lambda_node: ast.Lambda  # The lambda AST if rdy is a lambda
    rdy_always_true: bool    # True if rdy=lambda: True
    type_arg: str            # Type= argument, or "None"
    node: ast.Assign         # The assignment node
```

### CallerInfo

```python
@dataclass
class CallerInfo:
    port_name: str           # e.g. "s.ftq_to_fetch"
    type_arg: str            # Type= argument
    node: ast.Assign         # The assignment node
    is_connected: bool       # True if //= found for this port
    is_called: bool          # True if s.port_name(...) found
```

### VarInfo

```python
@dataclass
class VarInfo:
    name: str                # e.g. "_pending_insert", "_state_ftq_count"
    base_name: str           # name without leading underscores: "pending_insert", "state_ftq_count"
    prefix: str              # "pending" | "next" | "state" | "other"
    is_array: bool           # True if initialized with [...]
    init_node: ast.expr      # The initializer expression
    line: int
```

---

## Phase 1: AST Extraction (ast_utils.py)

### 1.1 Component Discovery

Walk the module AST. For each `class X(Component)` or `class X(ComponentLevel6)`:

- Extract the class name and `ClassDef` node
- Find the `construct(s, ...)` method definition
- Within `construct`, identify all decorated inner functions

### 1.2 Decorator Classification

For each `FunctionDef` inside `construct`:

| Decorator | Category |
|-----------|----------|
| `@update_ff` | `update_ff_funcs` |
| `@update_once` | `update_once_funcs` |
| `@update` | `update_funcs` |
| `@non_blocking` | Special: creates CalleeIfcCL (not used in this codebase but supported) |

### 1.3 Interface Port Discovery

Scan `construct` body for assignments matching:

**CalleeIfcCL:**
```python
s.XXX = CalleeIfcCL(method=func, rdy=func_or_lambda, Type=ClassOrNone)
```

Extract from the `CalleeIfcCL(...)` keyword arguments:
- `method=`: function name (string) or lambda
- `rdy=`: function name, lambda, or absent
- `Type=`: class name or `None`

**CallerIfcCL:**
```python
s.XXX = CallerIfcCL(Type=ClassOrNone)
```

Extract `Type=` argument.

**Dynamic ports via setattr:**
```python
setattr(s, f"pt_tick_{i}", CallerIfcCL(Type=...))
```
Detect `setattr` calls where the value is `CalleeIfcCL(...)` or `CallerIfcCL(...)`.

### 1.4 Variable Discovery

Scan `construct` body for `s.XXX = ...` assignments that are NOT interface ports.
Classify by prefix — **only these exact prefixes are recognized**:

| Pattern | Prefix |
|---------|--------|
| `s._pending_*` or `s.pending_*` | `pending` |
| `s._next_*` or `s.next_*` | `next` |
| `s._state_*` or `s.state_*` | `state` |
| Everything else with `s._*` | `other` (flagged by R_VAR) |

**No automatic recognition of abbreviated prefixes** (`_pa_`, `_pi_`, `_ps_`, etc.).
These must be renamed to `_pending_*` or suppressed with `# cl_check: allow`.

### 1.5 Signal Access Extraction

For any function body, extract all `s.XXX` reads and writes:

- **Write**: `s.XXX = ...`, `s.XXX <<= ...`, `s.XXX @= ...`, `s.XXX[idx] = ...`
- **Read**: any other `s.XXX` attribute access

Return sets: `{(attr_name, line, col)}` for reads and writes separately.

### 1.6 Constraint Extraction

Find `s.add_constraints(...)` calls. Parse each constraint expression:
- `M(s.XXX)` → method constraint
- `U(func_name)` → update block constraint
- `M(s.XXX) < U(func_name)` → ordering constraint

---

## Phase 2: Rule Implementations

### R05: No while loops in @update / @update_ff

**Scope**: `@update` and `@update_ff` function bodies only
**Check**: Walk AST for `While` nodes inside these decorated functions
**Rationale**: `while` loops with variable termination are not synthesizable.
In RTL, only bounded `for i in range(N)` loops are allowed.
**Severity**: error

```
R05: 'while' loop found in @update_ff (up_seq, line X).
     While loops are not allowed in @update/@update_ff — not synthesizable.
     Use 'for i in range(N)' with compile-time constant N.
```

### R14: Each state var updated in exactly one @update_ff

**Scope**: All `@update_ff` function bodies
**Check**:
1. Collect all `s._state_*` / `s.state_*` write targets from each `@update_ff`
2. If the same variable is written in two different `@update_ff` blocks → error
3. If a `state_*` variable is never written in any `@update_ff` → warning (may be a constant)

**Implementation**:
- For each `@update_ff` block, extract write set: `{var_name}`
- Union across blocks; flag intersections
- Also check: is a `state_*` var written in `@update` or `@update_once`? (overlaps with R15)

**Severity**: error

```
R14: State variable 's._state_ftq_count' is written in multiple @update_ff blocks:
     - up_ftq (line X)
     - up_ftq_extra (line Y)
     Each state variable must be updated in exactly one @update_ff block.
```

### R14a: Each pending var updated in exactly one callee method

**Scope**: All CalleeIfcCL method function bodies
**Check**:
1. Collect all `s._pending_*` / `s.pending_*` write targets from each CalleeIfcCL method
2. If the same `pending_*` variable is written in two different CalleeIfcCL methods → error
3. If a `pending_*` variable is never written in any CalleeIfcCL method → warning
   (may be written by @update_once Layer 4, which is valid per the 5-layer model)

**Implementation**:
- For each CalleeIfcCL method function, extract write set: `{var_name}`
- Union across methods; flag intersections
- Cross-reference with `@update_once` writes: if a `pending_*` is only written
  in `@update_once` (Layer 4 producer pattern), that's OK — only flag if two
  different CalleeIfcCL methods write the same `pending_*`

**Severity**: error

```
R14a: Pending variable 's._pending_insert' is written in multiple CalleeIfcCL methods:
      - insert (line X)
      - insert_alt (line Y)
      Each pending variable must be updated in exactly one CalleeIfcCL method.
```

### R14b: Each next var updated in exactly one @update_once

**Scope**: All `@update_once` function bodies
**Check**:
1. Collect all `s._next_*` / `s.next_*` write targets from each `@update_once`
2. If the same `next_*` variable is written in two different `@update_once` blocks → error
3. If a `next_*` variable is never written in any `@update_once` → warning
   (may be unused or written elsewhere incorrectly)

**Implementation**:
- For each `@update_once` block, extract write set: `{var_name}`
- Union across blocks; flag intersections

**Severity**: error

```
R14b: Next variable 's._next_val' is written in multiple @update_once blocks:
      - up_process (line X)
      - up_forward (line Y)
      Each next variable must be updated in exactly one @update_once block.
```

### R15: No state mutation outside @update_ff

**Scope**: `@update_once`, `@update`, and CalleeIfcCL method bodies
**Check**:
1. For each non-`@update_ff` function, extract write targets on `s._*` attributes
2. Classify each write target by prefix (pending/next/state/other)
3. If a `state_*` or `other`-prefix variable is written → error
4. `pending_*` and `next_*` writes are allowed (they are buffers, not persistent state)

**Exception handling**: Some codebases have intentional violations (e.g., ftq_cl.py
writes `_ftq_count` in `@update_once`). Support a `# cl_check: allow` comment
on the violating line to suppress.

**Severity**: error (suppressible with `# cl_check: allow`)

```
R15: State variable 's._state_ftq_count' is written in @update_once (up_ftq_sm, line X).
     Persistent state must only be modified in @update_ff.
     If this is intentional, add '# cl_check: allow' comment.
```

### R16: @update_ff must not contain interface calls

**Scope**: `@update_ff` function bodies
**Check**: Walk AST for `Call` nodes where the function is a known CallerIfcCL port:
- `s.send(...)`, `s.ftq_to_fetch(...)`, etc.
- Any `s.XXX(...)` where `XXX` is in `caller_ifcs` dict

Also flag indirect calls through CalleeIfcCL:
- `s.recv.rdy()` is a read (allowed)
- `s.recv(msg)` is a method call on a CalleeIfcCL (forbidden in @update_ff)

**Severity**: error

```
R16: Interface call 's.ftq_to_fetch(...)' found in @update_ff (up_state, line X).
     @update_ff must not call CallerIfcCL or CalleeIfcCL methods.
     Move the call to an @update_once block.
```

### R17: All state has explicit reset value

**Scope**: `@update_ff` function bodies
**Check**:
1. Extract the `if s.reset:` branch from each `@update_ff`
2. Collect all `s._*` write targets in the reset branch → `reset_vars`
3. Collect all `s._*` write targets in the else branch → `else_vars`
4. For each var in `else_vars` that is NOT in `reset_vars` → error
5. Also check: every `state_*` variable declared in `construct` must appear in
   at least one `@update_ff` reset branch

**Implementation detail**: The `if s.reset:` branch is identified by:
- `If` node where `test` is `s.reset` (Attribute: value=Name('s'), attr='reset')

**Severity**: error

```
R17: State variable 's._state_ftq_count' is assigned in @update_ff (up_ftq) else branch
     but has no reset value in 'if s.reset:' branch.
     Every state variable must be explicitly reset.
```

### R18: Interface calls only in @update_once; no CallerIfcCL call in callee method

**Scope**: All function bodies within `construct` (update blocks, CalleeIfcCL methods, etc.)
**Check**:

**Part A — No CallerIfcCL calls in CalleeIfcCL methods:**
1. For each CalleeIfcCL method function, find any `s.XXX(...)` call where `XXX`
   is a known CallerIfcCL port → error
2. Rationale: CalleeIfcCL methods (Layer 1) should only buffer requests to
   `pending_*` variables. Calling other components' interfaces is the
   responsibility of `@update_once` (Layer 4).

**Part B — Interface calls only allowed in @update_once:**
1. For each `@update_ff` function, find any `s.XXX(...)` call where `XXX` is a
   CallerIfcCL or CalleeIfcCL port → error (overlaps with R16, but R18 is
   specifically about call location discipline)
2. For each `@update` function, find any `s.XXX(...)` call where `XXX` is a
   CallerIfcCL port → error (RTL @update should not call CL interfaces)
3. `@update_once` is the ONLY place where CallerIfcCL calls are allowed

**Summary of allowed call locations:**

| Caller type | CalleeIfcCL call | CallerIfcCL call |
|-------------|-----------------|-----------------|
| CalleeIfcCL method | N/A (self-call) | **Forbidden** |
| `@update_once` | Allowed (with constraint) | **Allowed** |
| `@update_ff` | **Forbidden** | **Forbidden** |
| `@update` | **Forbidden** | **Forbidden** |

**Severity**: error

```
R18: CallerIfcCL call 's.send(...)' found in CalleeIfcCL method 'recv' (line X).
     CalleeIfcCL methods must not call CallerIfcCL ports.
     Buffer the request in pending_* and forward via @update_once.

R18: Interface call 's.ftq_to_fetch(...)' found in @update_ff (line X).
     Interface calls are only allowed in @update_once blocks.
```

### R19: CalleeIfcCL methods only write pending_*

**Scope**: Functions passed as `method=` to `CalleeIfcCL`
**Check**:
1. For each CalleeIfcCL, find the method function body
2. Extract all `s._*` write targets
3. For each write target, check prefix:
   - `pending_*` → OK
   - `next_*` → warning (unusual but sometimes needed)
   - `state_*` or `other` → error

**Exception**: `write_entry`-style combinational writes to data arrays
(e.g., `s.data[idx] = val`) are allowed if the method name contains `write`
and the target is an array indexed by a parameter. Support `# cl_check: allow`.

**Severity**: error (suppressible)

```
R19: CalleeIfcCL method 'alloc' writes to 's._state_ftq_count' (line X).
     CalleeIfcCL methods must only write to pending_* variables.
     Buffer the request through pending_* and process in @update_ff.
```

### R20: rdy() guard checks pending buffer availability

**Scope**: CalleeIfcCL `rdy=` argument
**Check**:
1. For each CalleeIfcCL that writes to a `pending_*` variable in its method:
   - If `rdy=lambda: True` → error (no guard against overwrite)
   - If `rdy` is absent → error (same as always-true)
   - If `rdy` is a lambda/function that references the same `pending_*` var → OK
2. For scalar `pending_*` (e.g., `s._pending_insert`):
   - rdy should check `s._pending_insert is None` or similar
3. For array `pending_*` with count (e.g., `_pending_alloc_count`):
   - rdy should check `_pending_alloc_count < max_allocs`

**Implementation**: Parse the rdy lambda/function body and check if it references
any of the same `pending_*` variables that the method writes to.

**Severity**: error

```
R20: CalleeIfcCL 'insert' has rdy=lambda: True but writes to pending variable
     '_pending_insert'. The rdy() guard must check pending buffer availability
     to prevent silent overwrites. Example: rdy=lambda: s._pending_insert is None
```

### R21: No while loops anywhere in construct

**Scope**: All function bodies within `construct` (update blocks, methods, etc.)
**Check**: Walk AST for `While` nodes
**Note**: R05 is a stricter subset (while in @update/@update_ff only, for RTL
synthesizability). R21 catches while loops in ALL contexts including
`@update_once` and CalleeIfcCL methods, since unbounded loops are problematic
for cycle-accurate modeling even in CL.
**Severity**: error

```
R21: 'while' loop found at line X in function 'process'.
     All loops must use 'for i in range(N)' with compile-time constant N
     for synthesizability and cycle-accuracy.
```

### R22: No recursive algorithms

**Scope**: All function bodies within `construct`
**Check**:
1. Build a call graph of local functions
2. Detect cycles (direct: `f` calls `f`; indirect: `f` calls `g` calls `f`)
3. Only check functions defined within `construct` (not external library calls)

**Severity**: error

```
R22: Recursive call detected: function 'process' calls itself at line X.
     Recursive algorithms are not synthesizable. Use iterative approach.
```

### R23: All loops use for i in range(N)

**Scope**: All function bodies within `construct`
**Check**: Walk AST for `For` nodes where the iterator is NOT `range(...)`:
- `for x in list_var` → error (variable-length iteration)
- `for x in dict_var` → error
- `for x in s.some_list` → error
- `for x in range(N)` → OK (even if N is a parameter, it's bounded)
- `for i, x in enumerate(...)` → warning (depends on container size)

**Severity**: error

```
R23: Loop at line X iterates over 's.queue' instead of range(N).
     All loops must use 'for i in range(N)' with compile-time constant N.
```

### R24: No dynamically growing lists/dicts

**Scope**: `@update_once`, `@update_ff`, and CalleeIfcCL method bodies
**Check**: Flag the following patterns:
- `list.append(...)` → error
- `list.extend(...)` → error
- `list.insert(idx, ...)` → error (positional insert, not pending buffer)
- `dict[key] = val` where dict is a state variable → error
- `list.pop(0)` → warning (O(N) operation)
- `list.pop()` → OK (O(1) from end)

**Exception**: `.append()` / `.extend()` in `construct` body (initialization) is OK.
Only flag within update blocks and methods.

**Severity**: error for append/extend/insert; warning for pop(0)

```
R24: Dynamic allocation 's.queue.append(...)' at line X in @update_once.
     Hardware does not support dynamic memory. Pre-allocate to max size
     and use valid flags for occupancy.
```

### R26: Cross-component calls use CalleeIfcCL/CallerIfcCL

**Scope**: `@update_once`, `@update_ff`, and method bodies
**Check**:
1. Find all `s.XXX.YYY(...)` call patterns where `s.XXX` is a sub-component
   (i.e., `s.XXX` was assigned as `s.XXX = SomeComponent()`)
2. Flag any direct method call on a sub-component that is NOT through an
   interface port (CalleeIfcCL/CallerIfcCL)

**Implementation**:
- Track sub-component assignments: `s.sub = SomeComponent()`
- Track interface port assignments: `s.port = CalleeIfcCL(...)` / `CallerIfcCL(...)`
- Flag `s.sub.some_method(...)` where `some_method` is not a known interface port

**Severity**: error

```
R26: Direct method call 's.rob.commit(...)' at line X.
     Cross-component calls must use CalleeIfcCL/CallerIfcCL interfaces.
     Define an interface port and connect with //=.
```

### R27: All interfaces have rdy() methods

**Scope**: CalleeIfcCL declarations
**Check**:
1. For each `CalleeIfcCL(method=..., rdy=...)`:
   - If `rdy=` is absent → warning (implicitly always-ready, but should be explicit)
   - If `rdy=lambda: True` → OK (explicitly always-ready)
   - If `rdy=<function>` → OK
2. For `@non_blocking` decorated methods:
   - Check that `rdy` argument is provided

**Severity**: warning (missing rdy is not necessarily a bug, but should be explicit)

```
R27: CalleeIfcCL 'read_head' has no rdy() method defined.
     All CalleeIfcCL interfaces should have an explicit rdy() guard.
     If always ready, use rdy=lambda: True.
```

### R28: All message types use @dataclass

**Scope**: `Type=` arguments in CalleeIfcCL and CallerIfcCL
**Check**:
1. For each interface `Type=SomeClass`:
   - Resolve `SomeClass` in the same module or imported modules
   - Check if `SomeClass` has `@dataclass` decorator
   - If `Type=None` → skip (void/handshake-only)
   - If `Type=list` → warning (should use a dataclass)
   - If `Type=<builtin>` (int, str, etc.) → warning
2. For function arguments passed across interfaces:
   - If a `dict` or `tuple` is passed → warning

**Implementation limitation**: Cross-module type resolution requires import analysis.
Phase 1: check types defined in the same file. Phase 2: resolve imports.

**Severity**: warning

```
R28: Interface 's.recv' uses Type='ReqMsg' which is not a @dataclass.
     All message types passed across interfaces should use @dataclass.
```

### R29: No unused CallerIfcCL/CalleeIfcCL ports

**Scope**: All interface port declarations
**Check**:
1. For each CallerIfcCL:
   - Check if `s.port_name(...)` call exists (used as caller)
   - Check if `s.port_name //= ...` exists (connected)
   - If neither → warning
2. For each CalleeIfcCL:
   - Check if `s.port_name` is referenced in `//= ` (connected by parent)
   - Check if `s.port_name.rdy()` is called (checked by this component)
   - If never referenced outside declaration → warning

**Severity**: warning

```
R29: CallerIfcCL 's.debug_out' is declared but never called or connected.
     Unused interface ports should be removed or documented.
```

### R37: Callback patterns flagged (warning only)

**Scope**: `@update_once` and method bodies
**Check**: Flag patterns where a function/method is passed as an argument:
- `for_all_entries(tid, func)` → warning
- `s.some_method(callback=func)` → warning
- Any call where one of the positional/keyword arguments is a local function name

**Implementation**: Detect `Call` nodes where an argument is a `Name` node
referring to a locally defined function (not a class or module).

**Severity**: warning

```
R37: Callback pattern detected: 'for_all_entries(tid, process_entry)' at line X.
     Callbacks cross component boundaries and may access/modify state in both
     caller and callee. Ensure the callback is broken into proper
     CalleeIfcCL/CallerIfcCL interfaces for RTL conversion.
```

### R_VAR: Variables must have pending_/next_/state_ prefix

**Scope**: All `s._*` variable declarations in `construct`
**Check**:
1. For each `s._XXX = ...` assignment (excluding interface ports):
   - Extract the base name (strip leading underscores): `XXX`
   - Check if it starts with one of the **only allowed** prefixes:
     - `pending_`
     - `next_`
     - `state_`
   - If no recognized prefix → error

2. **No automatic recognition of abbreviated prefixes.** The following are
   NOT recognized and will be flagged:
   - `_pa_*`, `_pi_*`, `_ps_*`, `_pr_*`, `_pp_*`, `_pc_*`, `_prst_*` → must
     rename to `_pending_*` or suppress with `# cl_check: allow`
   - `_reg_*`, `_fq_*`, `_sm_*`, `_caller_*` → must rename to `_state_*`,
     `_next_*`, or suppress

3. For variables that don't match any prefix, suggest a rename:
   - If written only in `@update_ff` → suggest `_state_*`
   - If written in CalleeIfcCL method → suggest `_pending_*`
   - If written in `@update_once` → suggest `_next_*`

**Exception**: Variables with `# cl_check: allow` comment are suppressed.
Also, loop variables and temporary variables (not stored on `s.`) are exempt.

**Severity**: error (suppressible)

```
R_VAR: Variable 's._ftq_count' lacks a recognized prefix (pending_/next_/state_).
       Based on usage (written in @update_ff), suggest renaming to 's._state_ftq_count'.
       Add '# cl_check: allow' to suppress if the naming is intentional.
```

---

## Phase 3: Checker Orchestration (checker.py)

### CLChecker Class

```python
class CLChecker:
    def __init__(self):
        self.rules = [
            R05NoWhile(),
            R14SingleWriterState(),
            R14aSingleWriterPending(),
            R14bSingleWriterNext(),
            R15NoStateOutsideFF(),
            R16NoIfcInFF(),
            R17ExplicitReset(),
            R18IfcCallLocation(),
            R19CalleeOnlyPending(),
            R20RdyChecksPending(),
            R21NoWhileAll(),
            R22NoRecursion(),
            R23RangeOnly(),
            R24NoDynAlloc(),
            R26UseIfcPorts(),
            R27RdyRequired(),
            R28DataclassTypes(),
            R29NoUnusedPorts(),
            R37CallbackWarn(),
            RVarPrefix(),
        ]

    def check_file(self, filepath: str) -> List[Violation]:
        """Check a single Python file."""
        source = Path(filepath).read_text()
        tree = ast.parse(source)
        components = extract_components(tree, filepath)
        violations = []
        for comp in components:
            for rule in self.rules:
                violations.extend(rule.check(comp, source))
        return violations

    def check_directory(self, dirpath: str) -> List[Violation]:
        """Check all .py files in a directory recursively."""
        violations = []
        for py_file in Path(dirpath).rglob("*.py"):
            violations.extend(self.check_file(str(py_file)))
        return violations
```

### Rule Base Class

```python
class Rule(ABC):
    @abstractmethod
    def check(self, comp: ComponentInfo, source: str) -> List[Violation]:
        """Run this rule against a component and return violations."""
        pass
```

### CLI Interface

```python
# Usage:
python -m cl_checker [options] <path>

# Options:
#   --rule R05,R15,...    Only run specified rules
#   --exclude R28,R29     Exclude specified rules
#   --severity error      Only show errors (not warnings)
#   --format text|json    Output format
#   --no-suppress         Ignore # cl_check: allow comments
```

---

## Suppression Mechanism

Lines ending with `# cl_check: allow` suppress violations on that line.

```python
s._state_ftq_count[tid] = 0  # cl_check: allow  -- intentional same-cycle update
```

Implementation: Before reporting a violation, check if the source line contains
`# cl_check: allow`. If so, skip the violation (unless `--no-suppress` is set).

More specific suppression:
- `# cl_check: allow=R15` — only suppress R15 on this line
- `# cl_check: allow=R15,R19` — suppress R15 and R19

---

## Implementation Order

1. **ast_utils.py** — Core extraction infrastructure
2. **violations.py** — Violation dataclass
3. **R05, R21, R22, R23** — Simple AST pattern rules (no cross-reference needed)
4. **R14, R14a, R14b** — Single-writer rules (need variable classification)
5. **R15, R16, R17, R18** — State discipline and interface call location rules
6. **R19, R20** — CalleeIfcCL method rules (need interface extraction)
7. **R24, R26** — Pattern-based rules (need sub-component tracking)
8. **R27, R28, R29** — Interface completeness rules (need full extraction)
9. **R37, R_VAR** — Heuristic/prefix rules
10. **checker.py** — Orchestration and CLI

---

## Testing Strategy

For each rule, create test fixtures in `cl_checker/tests/`:

```
tests/
├── test_r05.py
├── test_r14.py
├── test_r14a.py
├── test_r14b.py
├── ...
├── fixtures/
│   ├── good_cl_model.py       # Valid CL code (no violations)
│   ├── bad_while_in_ff.py     # R05 violations
│   ├── bad_multi_writer.py    # R14 violations
│   ├── bad_pending_multi.py   # R14a violations
│   ├── bad_next_multi.py      # R14b violations
│   └── ...
```

Each test file:
1. Parses a fixture file
2. Runs the relevant rule
3. Asserts expected violations (count, rule ID, line numbers)

---

## Known Codebase Deviations

The existing codebase has several intentional deviations that the checker must
handle gracefully (via suppression — **no automatic recognition of non-standard prefixes**):

| File | Deviation | Rule | Handling |
|------|-----------|------|----------|
| ftq_cl.py | `@update_once` writes `_ftq_count`, `_head_valid`, etc. | R15 | `# cl_check: allow` |
| storage_manager_cl.py | `write_entry` CalleeIfcCL writes `s.data[idx]` directly | R19 | `# cl_check: allow` |
| storage_manager_cl.py | Abbreviated prefixes `_pa_`, `_pi_`, etc. instead of `_pending_*` | R_VAR | `# cl_check: allow` (or rename) |
| fetch_cl.py | `_fq_*` variables are state but lack `state_` prefix | R_VAR | `# cl_check: allow` (or rename to `_state_*`) |
| Multiple files | `CalleeIfcCL` without `rdy=` (always-ready reads) | R27 | Warning only |
| Multiple files | `_reg_*` used instead of `_state_*` | R_VAR | `# cl_check: allow` (or rename) |

---

## Rule Summary Table

| Rule | Description | Scope | Severity |
|------|-------------|-------|----------|
| R05 | No while loops in @update/@update_ff | @update, @update_ff | error |
| R14 | Each state var in exactly one @update_ff | @update_ff | error |
| R14a | Each pending var in exactly one callee method | CalleeIfcCL methods | error |
| R14b | Each next var in exactly one @update_once | @update_once | error |
| R15 | No state mutation outside @update_ff | @update_once, @update, CalleeIfcCL | error (suppressible) |
| R16 | No interface calls in @update_ff | @update_ff | error |
| R17 | All state has explicit reset value | @update_ff | error |
| R18 | Interface calls only in @update_once; no CallerIfcCL in callee | All functions | error |
| R19 | CalleeIfcCL methods only write pending_* | CalleeIfcCL methods | error (suppressible) |
| R20 | rdy() checks pending buffer availability | CalleeIfcCL rdy= | error |
| R21 | No while loops anywhere | All functions in construct | error |
| R22 | No recursive algorithms | All functions in construct | error |
| R23 | All loops use for i in range(N) | All functions in construct | error |
| R24 | No dynamically growing lists/dicts | @update_once, @update_ff, CalleeIfcCL | error/warning |
| R26 | Cross-component calls use ifc ports | All functions | error |
| R27 | All CalleeIfcCL have rdy() | CalleeIfcCL declarations | warning |
| R28 | All message types use @dataclass | Interface Type= args | warning |
| R29 | No unused interface ports | All ifc declarations | warning |
| R37 | Callback patterns flagged | @update_once, methods | warning |
| R_VAR | Variables must have pending_/next_/state_ prefix | s._* declarations | error (suppressible) |
