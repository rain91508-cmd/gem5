"""R_FV10: State arrays that represent permutations (e.g. LRU) must be
maintained through recognized helpers and initialized as a permutation.

Arrays such as LRU replacement lists have a structural invariant:
their elements are exactly a permutation of ``0 .. N-1``.  If the CL model
violates this invariant, the Z3 equivalence proof may return spurious
counterexamples on unreachable states (e.g. ``lru = [1, 1]``).

This rule enforces the conventions that let the Z3 prover safely assert a
permutation invariant:

1. The array must be reset-initialized to a known permutation of ``0..N-1``.
2. The array may only be written inside helpers whose name contains
   ``lru_update`` or ``mru_update``.
3. ``@update_ff`` must not write the array directly (except in the reset
   branch).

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
)
from . import Rule


class RFV10PermutationArrayInvariant(Rule):
    """fv-strict: permutation state arrays (e.g. LRU) must follow conventions."""

    _PERM_NAME_RE = re.compile(r".*[lm]ru.*", re.IGNORECASE)
    _HELPER_NAME_RE = re.compile(r".*[lm]ru_update.*", re.IGNORECASE)

    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        violations: List[Violation] = []

        perm_arrays = self._find_permutation_arrays(comp)
        if not perm_arrays:
            return violations

        # 1. Validate reset initialization.
        for attr_name in perm_arrays:
            var_info = comp.variables.get(attr_name)
            if var_info is None:
                continue
            if not self._is_permutation_init(var_info.init_node):
                violations.append(Violation(
                    rule="R_FV10",
                    severity="error",
                    message=(
                        f"Permutation array 's.{attr_name}' (line {var_info.line}) "
                        f"is not initialized to a known permutation of 0..N-1. "
                        f"Use 'list(range(N))', '[i for i in range(N)]', or "
                        f"'[0, 1, ..., N-1]'. fv-strict: LRU-like arrays must "
                        f"start as a valid permutation. This cannot be waived."
                    ),
                    file=comp.file,
                    line=var_info.line,
                    col=0,
                ))

        # 2. Validate writes: only allowed LRU-update helpers may write the
        #    permutation arrays; @update_ff must not write them directly
        #    (except in reset branches).
        for func_node in comp.update_ff_funcs:
            func_name = func_node.name

            reset_vars, else_vars = extract_reset_branches(func_node)
            # Direct writes in the non-reset body are forbidden.
            for attr_name in else_vars & perm_arrays:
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

    def _find_permutation_arrays(self, comp: ComponentInfo) -> Set[str]:
        """Return set of attribute names that are permutation arrays."""
        result: Set[str] = set()

        for attr_name, var_info in comp.variables.items():
            if var_info.prefix != "state":
                continue

            # Heuristic 1: name contains lru/mru.
            if self._PERM_NAME_RE.match(var_info.base_name):
                result.add(attr_name)
                continue

            # Heuristic 2: initialization is a list of the form
            #   [i for i in range(N)]  or  list(range(N)).
            if self._is_permutation_init(var_info.init_node):
                result.add(attr_name)

        return result

    def _is_permutation_init(self, node: ast.expr) -> bool:
        """Check whether an initializer is a known 0..N-1 permutation."""
        if node is None:
            return False

        # Case 1: [i for i in range(N)] (identity list comprehension)
        if isinstance(node, ast.ListComp):
            if len(node.generators) != 1:
                return False
            gen = node.generators[0]
            if not isinstance(gen.target, ast.Name):
                return False
            loop_var = gen.target.id
            # element must be the loop variable
            if not (isinstance(node.elt, ast.Name) and node.elt.id == loop_var):
                return False
            # iterator must be range(...)
            if not (isinstance(gen.iter, ast.Call) and
                    isinstance(gen.iter.func, ast.Name) and
                    gen.iter.func.id == "range"):
                return False
            return True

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