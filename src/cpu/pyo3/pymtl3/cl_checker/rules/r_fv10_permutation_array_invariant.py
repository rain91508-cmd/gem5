"""R_FV10: State arrays that represent permutations (e.g. LRU) must be
maintained through recognized helpers and initialized as a permutation.

Arrays such as LRU replacement lists have a structural invariant:
their elements are exactly a permutation of ``0 .. N-1``.  If the CL model
violates this invariant, the Z3 equivalence proof may return spurious
counterexamples on unreachable states (e.g. ``lru = [1, 1]``).

This rule enforces the conventions that let the Z3 prover safely assert a
permutation invariant:

1. The variable must be an array (a list/tuple initializer) whose initial
   value is a known permutation of ``0..N-1``.
2. The array may only be written inside helpers whose name contains
   ``lru_update`` or ``mru_update``.
3. ``@update_ff`` must not write the array directly (except in the reset
   branch).

A ``*lru*``/``*mru*`` name alone is NOT enough: a level counter or touch
clock is a recency-counter structure, not a permutation array, and is
reported as a warning instead (rename it to stop matching the array
convention, or declare it as a permutation array).

These constraints are fv-strict and cannot be waived.
"""

import ast
import re
from typing import Any, Dict, List, Set, Tuple

from ..violations import Violation
from ..ast_utils import (
    ComponentInfo,
    extract_writes_with_values,
    extract_local_calls,
    extract_reset_branches,
    extract_const_funcs,
)
from . import Rule


class RFV10PermutationArrayInvariant(Rule):
    """fv-strict: permutation state arrays (e.g. LRU) must follow conventions."""

    _PERM_NAME_RE = re.compile(r".*[lm]ru.*", re.IGNORECASE)
    _HELPER_NAME_RE = re.compile(r".*[lm]ru_update.*", re.IGNORECASE)

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        const_funcs = extract_const_funcs(comp, source_lines)

        # Classify: only a variable initialized as a permutation array is
        # subject to the permutation invariant.  A name-only lru/mru match on
        # a non-permutation initializer is a recency-counter structure (e.g. a
        # touch clock held in an int) — warned about, never invariant-checked.
        perm_arrays: Set[str] = set()
        for attr_name, var_info in comp.variables.items():
            if var_info.prefix not in ("state", "other"):
                continue
            if self._is_permutation_array(
                var_info.init_node, comp.all_construct_funcs, const_funcs
            ):
                perm_arrays.add(attr_name)
            elif self._PERM_NAME_RE.match(var_info.base_name):
                violations.append(Violation(
                    rule="R_FV10",
                    severity="warning",
                    message=(
                        f"'s.{attr_name}' (line {var_info.line}) matches the "
                        f"LRU/MRU naming convention but is not initialized as a "
                        f"permutation array: recency-counter structure, not a "
                        f"permutation — rename or declare. The permutation "
                        f"invariant is not applied to it."
                    ),
                    file=comp.file,
                    line=var_info.line,
                    col=0,
                ))

        if not perm_arrays:
            return violations

        # Validate writes: only allowed LRU-update helpers may write the
        # permutation arrays; @update_ff must not write them directly
        # (except in reset branches).
        for func_node in comp.update_ff_funcs:
            func_name = func_node.name

            reset_vars, else_vars = extract_reset_branches(func_node)
            # Direct writes in the non-reset body are forbidden,
            # EXCEPT the standard commit-copy pattern:
            #     s.lru[set_idx] = list(s._next_lru[set_idx])
            # which is the normal CL _next_ → state commitment.
            for attr_name in else_vars & perm_arrays:
                # Check if this write is a commit copy from _next_*
                # If so, it's the standard CL pattern and should be allowed.
                if self._is_commit_copy(func_node, attr_name):
                    continue
                # Find a line for the report: locate first direct write.
                line = self._first_write_line(func_node, attr_name)
                violations.append(Violation(
                    rule="R_FV10",
                    severity="error",
                    message=(
                        f"@update_ff '{func_name}' directly writes permutation "
                        f"array 's.{attr_name}' at line {line}. "
                        f"fv-strict: LRU-like arrays must be updated only through "
                        f"recognized _mru_update/_lru_update helpers. "
                        f"This cannot be waived."
                    ),
                    file=comp.file,
                    line=line,
                    col=0,
                ))

            # Recursively check all helpers reachable from this @update_ff.
            reachable = self._reachable_helpers(func_node, comp.all_construct_funcs)
            for helper_name, helper_node in reachable.items():
                if self._HELPER_NAME_RE.match(helper_name):
                    continue  # allowed helper
                writes = extract_writes_with_values(helper_node)
                for attr_name, line, _ in writes:
                    if attr_name in perm_arrays:
                        violations.append(Violation(
                            rule="R_FV10",
                            severity="error",
                            message=(
                                f"Helper '{helper_name}' (called from "
                                f"@update_ff '{func_name}') writes permutation "
                                f"array 's.{attr_name}' at line {line}. "
                                f"fv-strict: only _mru_update/_lru_update helpers "
                                f"may write LRU-like arrays. This cannot be waived."
                            ),
                            file=comp.file,
                            line=line,
                            col=0,
                        ))

        return violations

    def _is_permutation_array(
        self,
        init_node: ast.expr,
        all_funcs: Dict[str, ast.FunctionDef],
        const_funcs: Set[str],
    ) -> bool:
        """A permutation array is an ARRAY whose initializer is a permutation.

        `_is_permutation_init` only accepts list/tuple-producing forms —
        `list(range(N))`, `[i for i in range(N)]`, `[0, 1, ..., N-1]`,
        `[val] * N` and const_func factories returning one — so a scalar
        initializer such as `s._state_lru_clock = 0` can never be classified
        as a permutation array.
        """
        if init_node is None:
            return False
        if not isinstance(
            init_node, (ast.List, ast.Tuple, ast.ListComp, ast.Call, ast.BinOp)
        ):
            return False
        return self._is_permutation_init(init_node, all_funcs, const_funcs)

    def _is_permutation_init(self, node: ast.expr, all_funcs: Dict[str, ast.FunctionDef] = None, const_funcs: Set[str] = None) -> bool:
        """Check whether an initializer is a known 0..N-1 permutation."""
        if node is None:
            return False
        if all_funcs is None:
            all_funcs = {}
        if const_funcs is None:
            const_funcs = set()

        # Case 0: const_func call — look through to the function body
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in const_funcs and node.func.id in all_funcs:
                func_node = all_funcs[node.func.id]
                # Find the return statement
                for stmt in ast.walk(func_node):
                    if isinstance(stmt, ast.Return) and stmt.value is not None:
                        return self._is_permutation_init(stmt.value, all_funcs, const_funcs)
                return False

        # Case 0b: [const_func()] * N — flat array of permutations (FV12 pattern)
        # Also handles [[const_func()] * N] * M — 2D array
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            if isinstance(node.left, ast.List) and len(node.left.elts) == 1:
                return self._is_permutation_init(node.left.elts[0], all_funcs, const_funcs)

        # Case 1: [i for i in range(N)] (identity list comprehension)
        if isinstance(node, ast.ListComp):
            if len(node.generators) != 1:
                return False
            gen = node.generators[0]
            if not isinstance(gen.target, ast.Name):
                return False
            loop_var = gen.target.id
            # Check for [i for i in range(N)]
            if isinstance(node.elt, ast.Name) and node.elt.id == loop_var:
                if isinstance(gen.iter, ast.Call) and \
                   isinstance(gen.iter.func, ast.Name) and \
                   gen.iter.func.id == "range":
                    return True
            # Check for [list(range(N)) for _ in range(M)] — 2D LRU init
            # Each element is a list(range(N)), each row is a permutation
            if isinstance(node.elt, ast.Call) and \
               isinstance(node.elt.func, ast.Name) and \
               node.elt.func.id == "list" and len(node.elt.args) == 1 and \
               isinstance(node.elt.args[0], ast.Call) and \
               isinstance(node.elt.args[0].func, ast.Name) and \
               node.elt.args[0].func.id == "range":
                return True
            # iterator must be range(...) for other patterns
            if not (isinstance(gen.iter, ast.Call) and
                    isinstance(gen.iter.func, ast.Name) and
                    gen.iter.func.id == "range"):
                return False

        # Case 2: list(range(N))
        if (isinstance(node, ast.Call) and
                isinstance(node.func, ast.Name) and
                node.func.id == "list" and
                len(node.args) == 1 and
                isinstance(node.args[0], ast.Call) and
                isinstance(node.args[0].func, ast.Name) and
                node.args[0].func.id == "range"):
            return True

        # Case 3: explicit [0, 1, 2, ..., N-1]
        if isinstance(node, ast.List):
            values = []
            for elt in node.elts:
                if isinstance(elt, ast.Constant) and isinstance(elt.value, int):
                    values.append(elt.value)
                else:
                    return False
            if not values:
                return False
            return sorted(values) == list(range(len(values)))

        return False

    def _reachable_helpers(
        self,
        func_node: ast.FunctionDef,
        all_funcs: Dict[str, ast.FunctionDef],
    ) -> Dict[str, ast.FunctionDef]:
        """Return all local helpers reachable from func_node (excluding itself)."""
        reachable: Dict[str, ast.FunctionDef] = {}
        visited: Set[str] = set()

        def visit(name: str, node: ast.AST):
            if name in visited:
                return
            visited.add(name)
            for callee, _ in extract_local_calls(node):
                if callee in all_funcs and callee not in reachable:
                    reachable[callee] = all_funcs[callee]
                    visit(callee, all_funcs[callee])

        visit(func_node.name, func_node)
        return reachable

    def _first_write_line(self, func_node: ast.FunctionDef, attr_name: str) -> int:
        """Return the line of the first direct write to attr_name in func_node."""
        writes = extract_writes_with_values(func_node)
        for name, line, _ in writes:
            if name == attr_name:
                return line
        return getattr(func_node, "lineno", 0)

    @staticmethod
    def _is_commit_copy(func_node: ast.FunctionDef, attr_name: str) -> bool:
        """Check if all non-reset writes to attr_name are commit-copy patterns.

        The commit-copy pattern is:
            s.{attr_name}[idx] = list(s._next_{attr_name}[idx])
        which is the standard CL _next_ → state commitment.

        Only checks writes OUTSIDE the if-s.reset branch (the else branch).
        """
        # Find the else branch body
        else_body = None
        for stmt in func_node.body:
            if isinstance(stmt, ast.If):
                # Check if this is 'if s.reset:'
                if (isinstance(stmt.test, ast.Attribute) and
                    isinstance(stmt.test.value, ast.Name) and
                    stmt.test.value.id == "s" and
                    stmt.test.attr == "reset"):
                    else_body = stmt.orelse
                    break

        if else_body is None:
            return False

        # Scan else body for writes to attr_name
        for stmt in ast.walk(ast.Module(body=else_body, type_ignores=[])):
            if not isinstance(stmt, ast.Assign):
                continue
            for target in stmt.targets:
                if not isinstance(target, ast.Subscript):
                    continue
                if not isinstance(target.value, ast.Attribute):
                    continue
                if not (isinstance(target.value.value, ast.Name) and
                        target.value.value.id == "s"):
                    continue
                if target.value.attr != attr_name:
                    continue
                # Found a write to attr_name — check if it's a commit copy
                if not isinstance(stmt.value, ast.Call):
                    return False
                if not isinstance(stmt.value.func, ast.Name):
                    return False
                if stmt.value.func.id != "list":
                    return False
                if not stmt.value.args:
                    return False
                inner = stmt.value.args[0]
                if not isinstance(inner, ast.Subscript):
                    return False
                if not isinstance(inner.value, ast.Attribute):
                    return False
                if not (isinstance(inner.value.value, ast.Name) and
                        inner.value.value.id == "s"):
                    return False
                next_name = f"_next_{attr_name}"
                if inner.value.attr != next_name:
                    return False
        return True