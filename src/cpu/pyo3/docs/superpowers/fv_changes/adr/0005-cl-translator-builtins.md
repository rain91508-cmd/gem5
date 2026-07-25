# ADR-0005: CL Translator Builtin Extensions

**Date:** 2026-06-24
**Status:** Accepted

## Context

The `cl_to_z3.py` translator converts CL model `@update_once` and `@update_ff` blocks to Z3 expressions. The cl_checker fv-strict rules already allow certain Python builtins in CL models (listed in `RFV08PureUpdateFF._BUILTINS`):

```python
_BUILTINS = {
    "range", "len", "int", "bool", "mk_bits", "str", "float",
    "min", "max", "abs", "sum", "sorted", "enumerate", "zip",
    "list", "dict", "set", "tuple", "hex", "ord", "chr", "pow",
    "round", "repr", "hash", "isinstance", "issubclass",
    "concat", "sext", "zext", "trunc",
    "reduce_and", "reduce_or", "reduce_xor",
}
```

However, several of these are not yet handled by `cl_to_z3.py`'s `_resolve_call` method. CL models that use these builtins pass fv-strict but fail at translation time with `NotImplementedError`.

## Decision

Add Z3 translation support for the following builtins, prioritized by utility in CL models:

### Priority 1: `min`, `max`, `abs`

- **`min(a, b)`**: `z3.If(a < b, a, b)` — for two arguments. For variadic, chain Ifs.
- **`max(a, b)`**: `z3.If(a > b, a, b)` — for two arguments. For variadic, chain Ifs.
- **`abs(x)`**: For signed BitVec: `z3.If(x >= 0, x, -x)`. Requires knowing the signedness of the operand.

### Priority 2: `sum`

- **`sum(iterable)`**: For fixed-size iterables (list literals, range results), generate an explicit add chain: `z3.Sum(*args)` or `a + b + c + ...`.
- Only supported when the iterable has a compile-time-known size (which fv-strict already guarantees via R_FV02 and R_FV07).

### Priority 3: `enumerate`, `zip`

- **`enumerate(seq)`**: Desugar `for i, x in enumerate(seq)` to `for i in range(len(seq)): x = seq[i]`. This is a visitor-level transformation in `visit_For`.
- **`zip(a, b)`**: Desugar `for x, y in zip(a, b)` to `for i in range(min(len(a), len(b))): x = a[i]; y = b[i]`. Same visitor-level transformation.

### Not Adding (already banned or impractical)

| Builtin | Reason |
|---------|--------|
| `sorted` | Requires sorting network — complex, rarely needed in CL models |
| `list`, `dict`, `set`, `tuple` | Dynamic allocation — banned by fv-strict |
| `str`, `float`, `hex`, `ord`, `chr` | Not meaningful in hardware context |
| `pow`, `round` | Not synthesizable; rarely used |
| `repr`, `hash`, `isinstance`, `issubclass` | Python runtime introspection, not hardware |
| `concat`, `sext`, `zext`, `trunc` | Already supported (PyMTL3 hardware ops) |
| `reduce_and`, `reduce_or`, `reduce_xor` | Already supported |

## Consequences

- **Positive**: CL models can use `min`, `max`, `abs`, `sum`, `enumerate`, `zip` and still pass Z3 translation. These are common in CL modeling (e.g., `min(s.count, max_size)`, `sum(s.valid)`).
- **Positive**: The changes are localized to `_resolve_call` and `visit_For` in `cl_to_z3.py`.
- **Negative**: `abs` requires signedness information. The translator must infer this from the operand's Z3 sort or from FVConfig field width metadata.
- **Negative**: `enumerate`/`zip` desugaring in `visit_For` adds complexity to the loop visitor. Must handle nested `enumerate(zip(...))` patterns.
