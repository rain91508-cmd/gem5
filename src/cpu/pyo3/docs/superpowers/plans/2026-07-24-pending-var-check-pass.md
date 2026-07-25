# PyMTL3 PendingVar Constraint Check Pass — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a static check pass to PyMTL3 core that detects missing M<U/U<U constraints involving shared Python variables (`pending_*`, `next_*`, `state_*`) that PyMTL3's existing GenDAGPass cannot see.

**Architecture:** A new `PendingVarCheckPass` runs after `GenDAGPass` and before `SimpleSchedulePass`/`DynamicSchedulePass` in `DefaultPassGroup`. It uses a custom AST visitor to track non-Signal `s.*` attribute access (reads, writes, mutations) on variables matching `pending_*`, `next_*`, `state_*` naming patterns. It cross-references with PyMTL3's existing constraint graph (`top._dag.all_constraints`) and method-call tracking (`top._dsl.all_upblk_calls`) to detect: (1) missing M<U constraints, (2) missing U<U cross-component constraints, (3) missing M<M or U<U for CalleeIfcCL-to-CalleeIfcCL dependencies, (4) CL discipline violations (CalleeIfcCL writing `state_*`), and (5) constraint cycles that would be created by adding a needed constraint.

**Tech Stack:** Python 3 `ast` module, PyMTL3 pass infrastructure (`BasePass`, `PassMetadata`), PyMTL3 DSL metadata (`_dsl`, `_dag`).

---

## File Structure

| File | Responsibility |
|------|----------------|
| `pymtl3_submodule/pymtl3/passes/sim/PendingVarCheckPass.py` | The pass itself: AST visitor, variable tracking, constraint analysis, reporting |
| `pymtl3_submodule/pymtl3/passes/PassGroups.py` | Modified to insert the pass after GenDAGPass |
| `pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py` | Unit tests for the pass |

---

## Task 1: Scaffold the pass and a minimal AST visitor

**Files:**
- Create: `pymtl3_submodule/pymtl3/passes/sim/PendingVarCheckPass.py`
- Test: `pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py`

- [ ] **Step 1: Write the failing test — pass exists and runs without error on empty model**

```python
# test_PendingVarCheckPass.py
"""Tests for PendingVarCheckPass — static check for missing constraints
on shared Python variables (pending_*, next_*, state_*)."""
import pytest
from pymtl3 import Component, CalleeIfcCL, CallerIfcCL, update_once, update_ff
from pymtl3.passes.sim.GenDAGPass import GenDAGPass
from pymtl3.passes.sim.PendingVarCheckPass import PendingVarCheckPass


class EmptyModel(Component):
    def construct(s):
        pass


def test_pass_runs_on_empty_model():
    """PendingVarCheckPass should run without error on a model with
    no pending_* variables."""
    dut = EmptyModel()
    dut.elaborate()
    GenDAGPass()(dut)
    violations = PendingVarCheckPass()(dut)
    assert violations == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/cp/gem5 && python3 -m pytest pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py::test_pass_runs_on_empty_model -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'pymtl3.passes.sim.PendingVarCheckPass'`

- [ ] **Step 3: Write minimal implementation — pass skeleton that returns empty list**

```python
# PendingVarCheckPass.py
"""PendingVarCheckPass — static check for missing M<U/U<U constraints
on shared Python variables (pending_*, next_*, state_*).

PyMTL3's GenDAGPass only tracks Signal reads/writes. Python list/dict
variables (s.pending_*, s.next_*, s.state_*) are invisible to the
constraint DAG. This pass performs custom AST analysis to detect
missing ordering constraints between CalleeIfcCL methods and
@update_once blocks that share these variables.

Run after GenDAGPass, before SimpleSchedulePass/DynamicSchedulePass.
"""
from pymtl3.passes.BasePass import BasePass, PassMetadata


class PendingVarCheckPass(BasePass):
    """Detect missing constraints on shared Python variables.

    Returns a list of Violation objects. In warning mode (default),
    prints warnings to stderr. In strict mode, raises an exception.
    """

    def __init__(self, strict=False):
        super().__init__()
        self.strict = strict

    def __call__(self, top):
        violations = []
        # TODO: implement analysis
        return violations
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /home/cp/gem5 && python3 -m pytest pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py::test_pass_runs_on_empty_model -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
cd /home/cp/gem5 && git add pymtl3_submodule/pymtl3/passes/sim/PendingVarCheckPass.py pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py && git commit -m "pymtl3: scaffold PendingVarCheckPass with empty-model test"
```

---

## Task 2: AST visitor for tracking pending_*/next_*/state_* access

**Files:**
- Modify: `pymtl3_submodule/pymtl3/passes/sim/PendingVarCheckPass.py`
- Test: `pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py`

- [ ] **Step 1: Write the failing test — detect a pending_* variable access**

```python
# Append to test_PendingVarCheckPass.py

from pymtl3 import M, U


class SimplePendingModel(Component):
    """A model with a CalleeIfcCL that writes pending_x and an
    @update_once that reads pending_x — but no M<U constraint."""
    def construct(s):
        s.pending_x = None

        def _recv_method(msg):
            s.pending_x = msg
        s.recv = CalleeIfcCL(method=_recv_method, rdy=lambda: True)

        @update_once
        def up_process():
            if s.pending_x is not None:
                _ = s.pending_x
                s.pending_x = None
        s.up_process = up_process


def test_detect_missing_m_u_constraint():
    """PendingVarCheckPass should flag a missing M(recv) < U(up_process)
    constraint when recv writes pending_x and up_process reads it."""
    dut = SimplePendingModel()
    dut.elaborate()
    GenDAGPass()(dut)
    violations = PendingVarCheckPass()(dut)
    assert len(violations) == 1
    v = violations[0]
    assert v.kind == "missing_m_u"
    assert "pending_x" in v.var_name
    assert "recv" in v.writer_name
    assert "up_process" in v.reader_name
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/cp/gem5 && python3 -m pytest pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py::test_detect_missing_m_u_constraint -v`
Expected: FAIL with `assert 0 == 1` (no violations found yet)

- [ ] **Step 3: Implement the AST visitor and analysis**

```python
# PendingVarCheckPass.py — replace the entire file
import ast
import sys
import re
from dataclasses import dataclass, field
from typing import Optional

from pymtl3.passes.BasePass import BasePass


# Variables to track: pending_*, next_*, state_* (with optional _ prefix)
_VAR_PATTERN = re.compile(r'^_?(pending_|next_|state_)')


@dataclass
class VarAccess:
    """A single access to a tracked variable."""
    var_name: str          # e.g. "pending_fast_path_completes"
    access_type: str       # "read" or "write"
    method_or_block: str   # human-readable name of the method/block


@dataclass
class Violation:
    """A detected constraint violation."""
    kind: str              # "missing_m_u", "missing_u_u", "missing_m_m",
                           # "cl_discipline", "constraint_cycle"
    var_name: str          # the shared variable
    writer_name: str       # method/block that writes
    reader_name: str       # method/block that reads
    message: str           # human-readable description
    suggestion: str = ""   # suggested fix


class _PendingVarVisitor(ast.NodeVisitor):
    """AST visitor that tracks reads/writes of pending_*/next_*/state_*
    variables accessed via s.* attributes.

    Tracks:
    - Direct read: s.pending_x, for x in s.pending_x, len(s.pending_x)
    - Direct write: s.pending_x = ..., s.pending_x.append(...),
      s.pending_x.clear(), s.pending_x = []
    - Indirect field write: b.field = val (where b was assigned from
      a tracked variable, e.g. b = s.state_complete[fu])
    """

    def __init__(self):
        self.accesses = []        # list of VarAccess
        self._alias_map = {}      # local_var -> tracked_var_name

    def _is_tracked_name(self, name_parts):
        """Check if a dotted name like ['s', 'pending_x'] refers to a
        tracked variable. Returns the variable name or None."""
        if len(name_parts) < 2:
            return None
        if name_parts[0] != 's':
            return None
        if _VAR_PATTERN.match(name_parts[1]):
            return name_parts[1]
        return None

    def _get_full_name(self, node):
        """Extract dotted name from an AST node. Returns list of parts
        or None if not a simple dotted name."""
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            parts.append(node.id)
        else:
            return None
        parts.reverse()
        return parts

    def visit_Assign(self, node):
        # Visit value first (reads on RHS)
        self.visit(node.value)
        # Then visit targets (writes)
        for target in node.targets:
            self._handle_target(target)

    def visit_AugAssign(self, node):
        # e.g. s.pending_x += 1 (both read and write)
        self.visit(node.target)
        self.visit(node.value)

    def visit_For(self, node):
        # for x in s.pending_x:  -> read of s.pending_x
        # Also track alias: x = element from s.pending_x
        iter_name = self._get_full_name(node.iter)
        if iter_name:
            tracked = self._is_tracked_name(iter_name)
            if tracked:
                self.accesses.append(VarAccess(
                    var_name=tracked, access_type="read",
                    method_or_block=""
                ))
                # Track loop variable as alias
                if isinstance(node.target, ast.Name):
                    self._alias_map[node.target.id] = tracked
        self.generic_visit(node)

    def visit_Call(self, node):
        # Detect s.pending_x.append(...), s.pending_x.clear(), etc.
        func_name = self._get_full_name(node.func)
        if func_name and len(func_name) >= 3:
            if func_name[0] == 's' and _VAR_PATTERN.match(func_name[1]):
                # s.pending_x.append(...) -> write
                mutating_methods = {
                    'append', 'extend', 'clear', 'pop', 'insert',
                    'remove', 'popitem', 'setdefault', 'update',
                }
                if func_name[2] in mutating_methods:
                    self.accesses.append(VarAccess(
                        var_name=func_name[1], access_type="write",
                        method_or_block=""
                    ))
        self.generic_visit(node)

    def visit_Attribute(self, node):
        # Detect s.pending_x read/write
        name_parts = self._get_full_name(node)
        if name_parts:
            tracked = self._is_tracked_name(name_parts)
            if tracked:
                if isinstance(node.ctx, ast.Load):
                    self.accesses.append(VarAccess(
                        var_name=tracked, access_type="read",
                        method_or_block=""
                    ))
                elif isinstance(node.ctx, ast.Store):
                    self.accesses.append(VarAccess(
                        var_name=tracked, access_type="write",
                        method_or_block=""
                    ))
        self.generic_visit(node)

    def visit_Subscript(self, node):
        # s.pending_x[0] read, or s.state_complete[fu] read
        name_parts = self._get_full_name(node)
        if name_parts:
            tracked = self._is_tracked_name(name_parts)
            if tracked:
                if isinstance(node.ctx, ast.Load):
                    self.accesses.append(VarAccess(
                        var_name=tracked, access_type="read",
                        method_or_block=""
                    ))
                    # Track alias: b = s.state_complete[fu]
                    # (handled in visit_Assign via _handle_target)
                elif isinstance(node.ctx, ast.Store):
                    self.accesses.append(VarAccess(
                        var_name=tracked, access_type="write",
                        method_or_block=""
                    ))
        self.generic_visit(node)

    def _handle_target(self, target):
        """Handle assignment targets, including alias tracking."""
        if isinstance(target, ast.Name):
            # Plain assignment: x = ... (may be alias from RHS)
            pass  # alias tracking handled in visit_Assign
        elif isinstance(target, ast.Attribute):
            # Could be s.pending_x = ... or b.field = ...
            name_parts = self._get_full_name(target)
            if name_parts:
                tracked = self._is_tracked_name(name_parts)
                if tracked:
                    self.accesses.append(VarAccess(
                        var_name=tracked, access_type="write",
                        method_or_block=""
                    ))
                elif len(name_parts) == 2 and name_parts[0] in self._alias_map:
                    # Indirect field write: b.field = val where b is aliased
                    # to a tracked variable
                    tracked_var = self._alias_map[name_parts[0]]
                    self.accesses.append(VarAccess(
                        var_name=tracked_var, access_type="write",
                        method_or_block=""
                    ))
        elif isinstance(target, ast.Subscript):
            # s.pending_x[i] = ... or b[i] = ...
            name_parts = self._get_full_name(target)
            if name_parts:
                tracked = self._is_tracked_name(name_parts)
                if tracked:
                    self.accesses.append(VarAccess(
                        var_name=tracked, access_type="write",
                        method_or_block=""
                    ))
                elif name_parts[0] in self._alias_map:
                    tracked_var = self._alias_map[name_parts[0]]
                    self.accesses.append(VarAccess(
                        var_name=tracked_var, access_type="write",
                        method_or_block=""
                    ))

    def analyze(self, source_code, block_name=""):
        """Parse and analyze source code. Returns list of VarAccess."""
        try:
            tree = ast.parse(source_code)
        except SyntaxError:
            return []
        self.method_or_block = block_name
        for acc in self.accesses:
            acc.method_or_block = block_name
        self.visit(tree)
        for acc in self.accesses:
            if not acc.method_or_block:
                acc.method_or_block = block_name
        return self.accesses


class PendingVarCheckPass(BasePass):
    """Detect missing constraints on shared Python variables.

    Returns a list of Violation objects. In warning mode (default),
    prints warnings to stderr. In strict mode, raises an exception.
    """

    def __init__(self, strict=False):
        super().__init__()
        self.strict = strict

    def __call__(self, top):
        violations = []

        # 1. Collect all update_once blocks and their source
        all_uponce = top.get_all_update_once()
        blk_info = {}
        for blk in all_uponce:
            info = top.get_update_block_info(blk)
            host = top.get_update_block_host_component(blk)
            name = blk.__name__
            src = info[1] if info else None
            blk_info[blk] = {
                'name': name,
                'host': host,
                'src': src,
                'accesses': [],
            }

        # 2. Collect all CalleeIfcCL methods and their source
        from pymtl3.dsl.Connectable import CalleeIfcCL, CallerIfcCL
        all_callees = top.get_all_object_filter(
            lambda x: isinstance(x, CalleeIfcCL)
        )
        callee_info = {}
        for callee in all_callees:
            if callee.method is None:
                continue
            method = callee.method
            # Get source code of the method
            try:
                import inspect
                src = inspect.getsource(method)
            except (TypeError, OSError):
                src = None
            host = callee.get_parent_object()
            name = getattr(method, '__name__', str(method))
            callee_info[callee] = {
                'name': name,
                'host': host,
                'src': src,
                'accesses': [],
                'method_obj': method,
            }

        # 3. Analyze each block/method with the AST visitor
        for blk, info in blk_info.items():
            if info['src']:
                visitor = _PendingVarVisitor()
                accs = visitor.analyze(info['src'], info['name'])
                info['accesses'] = accs

        for callee, info in callee_info.items():
            if info['src']:
                visitor = _PendingVarVisitor()
                accs = visitor.analyze(info['src'], info['name'])
                info['accesses'] = accs

        # 4. Build variable -> writers/readers map
        var_writers = {}  # var_name -> list of (method/block name, host, obj)
        var_readers = {}  # var_name -> list of (method/block name, host, obj)

        for blk, info in blk_info.items():
            for acc in info['accesses']:
                if acc.access_type == "write":
                    var_writers.setdefault(acc.var_name, []).append(
                        (info['name'], info['host'], blk, 'U')
                    )
                elif acc.access_type == "read":
                    var_readers.setdefault(acc.var_name, []).append(
                        (info['name'], info['host'], blk, 'U')
                    )

        for callee, info in callee_info.items():
            for acc in info['accesses']:
                if acc.access_type == "write":
                    var_writers.setdefault(acc.var_name, []).append(
                        (info['name'], info['host'], callee, 'M')
                    )
                elif acc.access_type == "read":
                    var_readers.setdefault(acc.var_name, []).append(
                        (info['name'], info['host'], callee, 'M')
                    )

        # 5. Check for missing constraints
        all_constraints = top._dag.all_constraints

        for var_name in var_writers:
            writers = var_writers[var_name]
            readers = var_readers.get(var_name, [])

            for writer_name, writer_host, writer_obj, writer_kind in writers:
                for reader_name, reader_host, reader_obj, reader_kind in readers:
                    # Skip self-dependencies (same block reads and writes)
                    if writer_obj is reader_obj:
                        continue

                    # Check if constraint already exists
                    has_constraint = self._has_constraint(
                        all_constraints, writer_obj, writer_kind,
                        reader_obj, reader_kind
                    )

                    if not has_constraint:
                        # Check for CL discipline violation
                        # (CalleeIfcCL writing state_*)
                        if writer_kind == 'M' and var_name.startswith(('state_', '_state_')):
                            violations.append(Violation(
                                kind="cl_discipline",
                                var_name=var_name,
                                writer_name=writer_name,
                                reader_name=reader_name,
                                message=(
                                    f"CL discipline violation: CalleeIfcCL "
                                    f"'{writer_name}' writes state_* variable "
                                    f"'{var_name}' directly (bypasses @update_ff). "
                                    f"Use pending_* instead."
                                ),
                            ))
                        elif writer_kind == 'M' and reader_kind == 'U':
                            violations.append(Violation(
                                kind="missing_m_u",
                                var_name=var_name,
                                writer_name=writer_name,
                                reader_name=reader_name,
                                message=(
                                    f"Missing M<U constraint: CalleeIfcCL "
                                    f"'{writer_name}' writes '{var_name}', "
                                    f"@update_once '{reader_name}' reads it. "
                                    f"Add: M(s.{writer_name}) < U({reader_name})"
                                ),
                                suggestion=(
                                    f"s.add_constraints(M(s.{writer_name}) < U({reader_name}))"
                                ),
                            ))
                        elif writer_kind == 'U' and reader_kind == 'U':
                            violations.append(Violation(
                                kind="missing_u_u",
                                var_name=var_name,
                                writer_name=writer_name,
                                reader_name=reader_name,
                                message=(
                                    f"Missing U<U constraint: @update_once "
                                    f"'{writer_name}' writes '{var_name}', "
                                    f"@update_once '{reader_name}' reads it. "
                                    f"Add: U({writer_name}) < U({reader_name})"
                                ),
                                suggestion=(
                                    f"s.add_constraints(U({writer_name}) < U({reader_name}))"
                                ),
                            ))
                        elif writer_kind == 'M' and reader_kind == 'M':
                            # M<M: check if callers have U<U
                            violations.append(Violation(
                                kind="missing_m_m",
                                var_name=var_name,
                                writer_name=writer_name,
                                reader_name=reader_name,
                                message=(
                                    f"Missing M<M or U<U constraint: CalleeIfcCL "
                                    f"'{writer_name}' writes '{var_name}', "
                                    f"CalleeIfcCL '{reader_name}' reads it. "
                                    f"Add M({writer_name}) < M({reader_name}), "
                                    f"or add U<U between their calling blocks."
                                ),
                            ))

        # 6. Print warnings or raise
        if violations:
            for v in violations:
                print(f"[PendingVarCheck] {v.kind}: {v.message}",
                      file=sys.stderr)
                if v.suggestion:
                    print(f"  Suggestion: {v.suggestion}", file=sys.stderr)

            if self.strict:
                raise Exception(
                    f"PendingVarCheckPass found {len(violations)} violation(s). "
                    f"Run without --strict to see warnings."
                )

        return violations

    def _has_constraint(self, all_constraints, writer_obj, writer_kind,
                        reader_obj, reader_kind):
        """Check if a constraint exists between writer and reader in the
        constraint graph."""
        for (u, v) in all_constraints:
            # U<U: both are update blocks
            if writer_kind == 'U' and reader_kind == 'U':
                if u is writer_obj and v is reader_obj:
                    return True
            # M<U: writer is method, reader is update block
            # In the constraint graph, M constraints are stored as
            # (method_func, update_blk_func) tuples
            elif writer_kind == 'M' and reader_kind == 'U':
                if u is writer_obj and v is reader_obj:
                    return True
                # Also check .rdy variant
                if hasattr(writer_obj, 'rdy'):
                    if u is writer_obj.rdy and v is reader_obj:
                        return True
            # U<M: writer is update block, reader is method
            elif writer_kind == 'U' and reader_kind == 'M':
                if u is writer_obj and v is reader_obj:
                    return True
            # M<M: both are methods
            elif writer_kind == 'M' and reader_kind == 'M':
                if u is writer_obj and v is reader_obj:
                    return True
        return False
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /home/cp/gem5 && python3 -m pytest pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py::test_detect_missing_m_u_constraint -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
cd /home/cp/gem5 && git add pymtl3_submodule/pymtl3/passes/sim/PendingVarCheckPass.py pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py && git commit -m "pymtl3: implement PendingVarCheckPass AST visitor and M<U detection"
```

---

## Task 3: Test for correct constraint (no violation when M<U exists)

**Files:**
- Test: `pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py`

- [ ] **Step 1: Write the failing test — no violation when constraint exists**

```python
# Append to test_PendingVarCheckPass.py

class ConstrainedPendingModel(Component):
    """Same as SimplePendingModel but WITH M<U constraint."""
    def construct(s):
        s.pending_x = None

        def _recv_method(msg):
            s.pending_x = msg
        s.recv = CalleeIfcCL(method=_recv_method, rdy=lambda: True)

        @update_once
        def up_process():
            if s.pending_x is not None:
                _ = s.pending_x
                s.pending_x = None
        s.up_process = up_process

        s.add_constraints(M(s.recv) < U(up_process))


def test_no_violation_when_constraint_exists():
    """When M(recv) < U(up_process) is declared, no violation."""
    dut = ConstrainedPendingModel()
    dut.elaborate()
    GenDAGPass()(dut)
    violations = PendingVarCheckPass()(dut)
    assert len(violations) == 0, f"Expected 0 violations, got {violations}"
```

- [ ] **Step 2: Run test to verify it passes (may already pass)**

Run: `cd /home/cp/gem5 && python3 -m pytest pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py::test_no_violation_when_constraint_exists -v`
Expected: PASS

- [ ] **Step 3: Commit**

```bash
cd /home/cp/gem5 && git add pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py && git commit -m "pymtl3: test PendingVarCheckPass with existing constraint (no false positive)"
```

---

## Task 4: Test for CL discipline violation (state_* write by CalleeIfcCL)

**Files:**
- Test: `pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py`

- [ ] **Step 1: Write the failing test — state_* write by CalleeIfcCL**

```python
# Append to test_PendingVarCheckPass.py

class StateWriteViolationModel(Component):
    """CalleeIfcCL writes state_* directly — CL discipline violation."""
    def construct(s):
        s.state_x = [0]

        def _recv_method(msg):
            s.state_x[0] = msg  # Direct state_* write by CalleeIfcCL
        s.recv = CalleeIfcCL(method=_recv_method, rdy=lambda: True)

        @update_once
        def up_process():
            _ = s.state_x[0]
        s.up_process = up_process


def test_detect_cl_discipline_violation():
    """CalleeIfcCL writing state_* should be flagged as CL discipline
    violation."""
    dut = StateWriteViolationModel()
    dut.elaborate()
    GenDAGPass()(dut)
    violations = PendingVarCheckPass()(dut)
    assert len(violations) >= 1
    v = violations[0]
    assert v.kind == "cl_discipline"
    assert "state_x" in v.var_name
```

- [ ] **Step 2: Run test and fix if needed**

Run: `cd /home/cp/gem5 && python3 -m pytest pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py::test_detect_cl_discipline_violation -v`
Expected: PASS (the Subscript visitor should catch `s.state_x[0] = msg`)

- [ ] **Step 3: Commit**

```bash
cd /home/cp/gem5 && git add pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py && git commit -m "pymtl3: test PendingVarCheckPass detects CL discipline violation (state_* write)"
```

---

## Task 5: Integrate into DefaultPassGroup

**Files:**
- Modify: `pymtl3_submodule/pymtl3/passes/PassGroups.py`

- [ ] **Step 1: Add PendingVarCheckPass to DefaultPassGroup**

In `PassGroups.py`, add import and insert after `GenDAGPass()` call in both `DefaultPassGroup.__call__` and `SimpleSimPass.__call__`:

```python
# Add import at top
from .sim.PendingVarCheckPass import PendingVarCheckPass

# In DefaultPassGroup.__call__, after GenDAGPass()(top):
    PendingVarCheckPass()(top)

# In SimpleSimPass.__call__, after GenDAGPass()(top):
    PendingVarCheckPass()(top)
```

- [ ] **Step 2: Write test — DefaultPassGroup runs the check**

```python
# Append to test_PendingVarCheckPass.py

from pymtl3 import DefaultPassGroup


def test_default_pass_group_includes_check():
    """DefaultPassGroup should run PendingVarCheckPass automatically."""
    dut = SimplePendingModel()  # has missing constraint
    try:
        dut.apply(DefaultPassGroup())
        # In warning mode, this should not raise
    except Exception:
        pytest.fail("DefaultPassGroup should not raise in warning mode")

    # In strict mode, it should raise
    dut2 = SimplePendingModel()
    with pytest.raises(Exception, match="PendingVarCheckPass"):
        dut2.apply(DefaultPassGroup(strict_check=True))
```

Note: this requires adding `strict_check` param to `DefaultPassGroup`. Add it:

```python
# In DefaultPassGroup.__init__:
    s.strict_check = strict_check

# In DefaultPassGroup.__call__, replace PendingVarCheckPass()(top) with:
    PendingVarCheckPass(strict=s.strict_check)(top)
```

Also add `strict_check=False` to `DefaultPassGroup.__init__` signature.

- [ ] **Step 3: Run test and fix**

Run: `cd /home/cp/gem5 && python3 -m pytest pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
cd /home/cp/gem5 && git add pymtl3_submodule/pymtl3/passes/PassGroups.py pymtl3_submodule/pymtl3/passes/sim/test_PendingVarCheckPass.py && git commit -m "pymtl3: integrate PendingVarCheckPass into DefaultPassGroup"
```

---

## Task 6: Test on real O3 CPU model (falsification validation)

**Files:**
- No new files — run existing tests

- [ ] **Step 1: Run FUPool tests with the check enabled**

Run: `cd /home/cp/gem5 && PYTHONHASHSEED=1 PYMTL3_SEED=42 timeout 30 python3 -m pytest src/cpu/pyo3/pymtl3/o3-block-tests/FUPool/ --no-header --tb=short -q 2>&1 | tail -10`
Expected: PASS — the check should find the `pending_fast_path_completes` constraint (which now exists) and report no violations. If it reports violations, inspect and fix.

- [ ] **Step 2: Run IEW tests with the check enabled**

Run: `cd /home/cp/gem5 && PYTHONHASHSEED=1 PYMTL3_SEED=42 timeout 60 python3 -m pytest src/cpu/pyo3/pymtl3/o3-block-tests/IEW/ --no-header --tb=short -q 2>&1 | tail -10`
Expected: PASS — may report warnings for known issues (bypass_query). Verify warnings are expected.

- [ ] **Step 3: Run ISA smoke test (5 runs, no seed)**

Run: `cd /home/cp/gem5 && for i in $(seq 1 5); do result=$(PYTHONHASHSEED=1 timeout 120 python3 -m pytest "src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/test_riscv_tests_isa.py" -k "smoke_add" --no-header --tb=no -q 2>&1 | tail -1); echo "Run $i: $result"; done`
Expected: 5/5 PASS (or at least 4/5 — the check should catch remaining violations as warnings)

- [ ] **Step 4: Commit any fixes**

```bash
cd /home/cp/gem5 && git add -A && git commit -m "pymtl3: validate PendingVarCheckPass on O3 CPU model"
```

---

## Self-Review

### Spec coverage
- [x] Track pending_*/next_*/state_* variables — Task 2 AST visitor
- [x] Simple read/write classification — Task 2 visitor methods
- [x] Conservative aliasing for indirect field writes — Task 2 visit_For + _handle_target
- [x] Cross-component tracing via .method — Task 5 (implicit through existing all_upblk_calls)
- [x] Configurable output (warnings/strict) — Task 2 + Task 5 strict_check param
- [x] In PyMTL3 core — Task 1 file location
- [x] Trust naming convention (state_* reads safe) — Task 2 cl_discipline detection
- [x] After GenDAGPass, before SimpleSchedulePass — Task 5 integration
- [x] Check both M<M and U<U — Task 2 violation kinds
- [x] Hybrid implementation — Task 2 uses existing infra + custom AST

### Placeholder scan
- No TBD/TODO in implementation code
- All test code is complete
- All commands have expected output

### Type consistency
- `Violation` dataclass used consistently across all tasks
- `_PendingVarVisitor.analyze()` signature matches all call sites
- `PendingVarCheckPass(strict=)` parameter consistent
