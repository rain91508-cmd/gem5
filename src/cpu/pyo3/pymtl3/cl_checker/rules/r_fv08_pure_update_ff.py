"""R_FV08: @update_ff must be pure — but PURE helpers are allowed.

A helper function is considered PURE if it satisfies ALL of:
  1. No writes to s.* (no state/pending/next mutation)
  2. No interface calls (no CalleeIfcCL/CallerIfcCL method invocations)
  3. No dynamic allocation (no .append/.pop/comprehensions)
  4. No while loops
  5. No recursion
  6. All loops are for i in range(N) with constant/cfg_ bound

Pure helpers like _index(pc), _tag(pc), _find_way(set, tag) are safe to
inline into the Z3 transition function.

Impure helpers (write state, call interfaces, allocate memory) are forbidden
because they violate the single-writer / no-side-effects semantics that Z3
needs.

Exception: a construct-local helper with `# cl_check: const_func` on the
line above its `def` is a declared constant factory.  R_FV12 proves it writes
no s.*, calls no interface and returns a value, so a call to it is pure by
contract and is not reported here.
"""

import ast
from typing import (
    Dict,
    List,
    Set,
)

from ..ast_utils import (
    ComponentInfo,
    extract_all_writes_recursive,
    extract_calls_on_s,
    extract_const_funcs,
)
from ..violations import Violation
from . import Rule


class RFV08PureUpdateFF(Rule):
    """fv-strict: @update_ff must be pure.

    Helper calls are ALLOWED if the helper is proven pure:
      - No writes to s.* (read-only)
      - No interface calls (no CallerIfcCL/CalleeIfcCL invocations)
      - No dynamic allocation
      - No while loops / no recursion / for range only

    Impure helper calls are FORBIDDEN and cannot be waived.

    A call to a construct-local helper marked `# cl_check: const_func` is a
    constant factory, not an impure helper: R_FV12 already proves such a
    helper writes no s.*, calls no interface and returns a value, so the call
    is pure by contract and is not reported.
    """

    _BUILTINS: Set[str] = {
        "range",
        "len",
        "int",
        "bool",
        "mk_bits",
        "str",
        "float",
        "min",
        "max",
        "abs",
        "sum",
        "sorted",
        "enumerate",
        "zip",
        "list",
        "dict",
        "set",
        "tuple",
        "hex",
        "ord",
        "chr",
        "pow",
        "round",
        "repr",
        "hash",
        "isinstance",
        "issubclass",
        "getattr",
        "hasattr",
        "setattr",
        "delattr",
        "concat",
        "sext",
        "zext",
        "trunc",
        "reduce_and",
        "reduce_or",
        "reduce_xor",
        "any",
        "all",
    }

    def check(
        self, comp: ComponentInfo, source_lines: List[str]
    ) -> List[Violation]:
        violations = []

        # Construct-local factories declared pure via `# cl_check: const_func`
        # (same contract R_FV12 verifies).
        const_funcs = extract_const_funcs(comp, source_lines)

        # Step 1: Analyze each helper function for purity
        # Cache results: {func_name: (is_pure, reason_if_impure)}
        purity_cache: Dict[str, tuple] = {}

        for func_node in comp.update_ff_funcs:
            for node in ast.walk(func_node):
                if not isinstance(node, ast.Call):
                    continue

                # Exception: nested method calls (s.XXX.rdy(), s.XXX.msg, etc.)
                # These are interface port accesses — always exempt.
                if isinstance(node.func, ast.Attribute):
                    # Check if this is a DIRECT s.method() call (not s.port.attr())
                    if (
                        isinstance(node.func.value, ast.Name)
                        and node.func.value.id == "s"
                    ):
                        method_name = node.func.attr
                        # Declared constant factory — pure, never reported.
                        if method_name in const_funcs:
                            continue
                        # If it's a known construct-internal helper, check it
                        if method_name in comp.all_construct_funcs:
                            if method_name not in purity_cache:
                                helper_ast = comp.all_construct_funcs[
                                    method_name
                                ]
                                purity_cache[method_name] = (
                                    self._check_update_ff_helper_purity(
                                        comp, helper_ast
                                    )
                                )
                            is_pure, reason = purity_cache[method_name]
                            if not is_pure:
                                line = getattr(node, "lineno", 0)
                                violations.append(
                                    Violation(
                                        rule="R_FV08",
                                        severity="error",
                                        message=(
                                            f"@update_ff '{func_node.name}' calls impure helper "
                                            f"'s.{method_name}()' at line {line}. "
                                            f"Reason: {reason}. "
                                            "fv-strict: helpers called from @update_ff must be pure "
                                            "(no interface calls, no dynamic alloc, "
                                            "no while/recursion). State writes (s.*=) are allowed. "
                                            "This cannot be waived."
                                        ),
                                        file=comp.file,
                                        line=line,
                                        col=0,
                                    )
                                )
                        # else: unknown s.method() — might be interface, skip
                    continue

                # ast.Name call
                if isinstance(node.func, ast.Name):
                    name = node.func.id
                    if name in self._BUILTINS:
                        continue
                    # Declared constant factory — pure, never reported.
                    if name in const_funcs:
                        continue
                    if name not in comp.all_construct_funcs:
                        # Unknown external function — flag it
                        line = getattr(node, "lineno", 0)
                        violations.append(
                            Violation(
                                rule="R_FV08",
                                severity="error",
                                message=(
                                    f"@update_ff '{func_node.name}' calls unknown function "
                                    f"'{name}()' at line {line}. "
                                    "fv-strict: @update_ff may only call builtins or pure "
                                    "helpers defined in construct(). This cannot be waived."
                                ),
                                file=comp.file,
                                line=line,
                                col=0,
                            )
                        )
                        continue

                    # Check purity of the helper (with cache)
                    if name not in purity_cache:
                        helper_ast = comp.all_construct_funcs[name]
                        purity_cache[name] = self._check_purity(
                            comp, helper_ast
                        )

                    is_pure, reason = purity_cache[name]
                    if not is_pure:
                        line = getattr(node, "lineno", 0)
                        violations.append(
                            Violation(
                                rule="R_FV08",
                                severity="error",
                                message=(
                                    f"@update_ff '{func_node.name}' calls impure helper "
                                    f"'{name}()' at line {line}. "
                                    f"Reason: {reason}. "
                                    "fv-strict: helpers called from @update_ff must be pure "
                                    "(no writes to s.*, no interface calls, no dynamic alloc, "
                                    "no while/recursion). This cannot be waived."
                                ),
                                file=comp.file,
                                line=line,
                                col=0,
                            )
                        )

        return violations

    def _check_purity(
        self, comp: ComponentInfo, func_node: ast.FunctionDef
    ) -> tuple:
        """Check if a helper function is pure (strict — no writes to s.*).

        Returns (is_pure: bool, reason: str).
        Pure means: no writes to s.*, no interface calls, no dynamic alloc,
        no while loops, no recursion, for-range only.
        Tracks through helper function calls recursively.
        """
        # 1. No writes to s.* attributes (recursive through helpers)
        writes = extract_all_writes_recursive(
            func_node, comp.all_construct_funcs
        )
        if writes:
            targets = ", ".join(name for name, _, _ in writes[:3])
            return (False, f"writes to s.{targets}")

        return self._check_no_forbidden_patterns(comp, func_node)

    def _check_update_ff_helper_purity(
        self, comp: ComponentInfo, func_node: ast.FunctionDef
    ) -> tuple:
        """Check if an s.method() helper called from @update_ff is safe.

        Unlike strict purity, state writes (s.* = ...) are ALLOWED —
        the helper is a factored-out piece of @update_ff state transition.

        Forbidden: interface calls, dynamic alloc, while loops, recursion.
        """
        return self._check_no_forbidden_patterns(comp, func_node)

    def _check_no_forbidden_patterns(
        self, comp: ComponentInfo, func_node: ast.FunctionDef
    ) -> tuple:
        """Check for forbidden patterns: interface calls, dynamic alloc,
        while loops, recursion. State writes are NOT checked here."""
        # 2. No interface calls (CalleeIfcCL/CallerIfcCL invocations)
        caller_names = (
            set(comp.caller_ifcs.keys()) if comp.caller_ifcs else set()
        )
        callee_names = (
            set(comp.callee_ifcs.keys()) if comp.callee_ifcs else set()
        )
        ifc_names = caller_names | callee_names

        for node in ast.walk(func_node):
            if isinstance(node, ast.Call) and isinstance(
                node.func, ast.Attribute
            ):
                # Check s.XXX(...) where XXX is an interface port
                if (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "s"
                    and node.func.attr in ifc_names
                ):
                    return (False, f"calls interface s.{node.func.attr}()")

        # 3. No dynamic allocation (.append, .pop, comprehensions)
        for node in ast.walk(func_node):
            if isinstance(node, ast.Call) and isinstance(
                node.func, ast.Attribute
            ):
                if node.func.attr in ("append", "extend", "insert", "pop"):
                    return (False, f"dynamic allocation .{node.func.attr}()")
            if isinstance(node, (ast.ListComp, ast.DictComp, ast.SetComp)):
                return (
                    False,
                    "comprehension creates variable-length structure",
                )

        # 4. No while loops
        for node in ast.walk(func_node):
            if isinstance(node, ast.While):
                return (False, "while loop is unbounded")

        # 5. No recursion (direct or indirect through known helpers)
        called_funcs: Set[str] = set()
        for node in ast.walk(func_node):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in comp.all_construct_funcs:
                    called_funcs.add(node.func.id)

        if func_node.name in called_funcs:
            return (False, "direct recursion")

        # Indirect recursion check (simplified: check 1 level deep)
        for called in called_funcs:
            if called == func_node.name:
                continue
            called_ast = comp.all_construct_funcs.get(called)
            if called_ast:
                for inner_node in ast.walk(called_ast):
                    if (
                        isinstance(inner_node, ast.Call)
                        and isinstance(inner_node.func, ast.Name)
                        and inner_node.func.id == func_node.name
                    ):
                        return (False, f"indirect recursion via {called}()")

        # 6. All loops are for i in range(N)
        for node in ast.walk(func_node):
            if isinstance(node, ast.For):
                if not (
                    isinstance(node.iter, ast.Call)
                    and isinstance(node.iter.func, ast.Name)
                    and node.iter.func.id == "range"
                ):
                    return (False, "non-range for loop")

        return (True, "")
