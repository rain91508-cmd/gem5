# Implementation Plan: Extend CLLineTracePass for Selective Text Interface Tracing

## Context

The PyO3 CL model (`src/cpu/pyo3/pymtl3/o3`) is debugged today with ad-hoc scripts (`diag_*.py`, `debug_*.py`) that manually instantiate `O3CoreBareMetalTbCL`, patch individual `CalleeIfcCL.method` hooks, and print internal `_state_*` fields. This is repetitive, invasive, and hard to toggle selectively.

The existing `CLLineTracePass` in `pymtl3_submodule/pymtl3/passes/tracing/CLLineTracePass.py` already wraps every `MethodPort` to capture arguments, return values, and rdy state per cycle, but it only renders compact visual line traces (e.g. `(5)=None`). It has no textual event log and no per-interface filtering.

## Goal

Extend `CLLineTracePass` so it can emit a readable, cycle-accurate text trace of CL interface method calls, with hierarchical paths, arguments, return values, and rdy state. The feature must be:

1. **Opt-in** — disabled by default, zero overhead when off.
2. **Selective** — enable globally and filter by interface path patterns (include/exclude).
3. **Non-invasive** — reuse existing wrapping machinery in `CLLineTracePass`.
4. **Integrated with line trace** — the same captured data feeds both visual line trace and text trace.

## Files to Modify

1. `pymtl3_submodule/pymtl3/passes/tracing/CLLineTracePass.py`
2. `pymtl3_submodule/pymtl3/passes/PassGroups.py`
3. `pymtl3_submodule/pymtl3/passes/tracing/__init__.py` (export if needed)
4. `pymtl3_submodule/pymtl3/passes/tracing/test/CLInterfaceTracePass_test.py` (new)
5. `.trae/skills/pyo3-debug/SKILL.md` (add usage section)

## Design

### New `CLLineTracePass` metadata keys

- `text_trace` (`bool`, default `False`) — emit textual interface call events.
- `text_trace_include` (`list[str]`, default `["*"]`) — glob patterns for interface paths to include.
- `text_trace_exclude` (`list[str]`, default `[]`) — glob patterns to exclude (wins over include).
- `text_trace_output` (`callable` or `TextIO`, default `sys.stderr.write`) — output sink.
- `text_trace_max_len` (`int`, default `120`) — truncate long argument/return strings.
- `text_trace_rdy` (`bool`, default `False`) — also log `rdy()` calls separately (noisy).

### Filtering helper

Use `fnmatch` to match interface full names. Interface path comes from `ifc._dsl.full_name`, e.g. `s.core.iew.iq.int_iq.fu_real_complete`.

### Wrapping hook

`CLLineTracePass.wrap_callee_method` already runs after every method call and has access to `net` (all method ports in the net) and the interface object. We can locate the owning interface for the driver callee port and, if `text_trace` is enabled and the interface passes filters, emit a line at call time.

For each interface, also track `rdy.called` and `rdy.saved_ret` from the existing per-cycle state to annotate readiness in the text trace.

Proposed output format:
```
cyc=0047 CALL s.core.iew.iq.int_iq.fu_real_complete(5) -> None
```

If rdy tracing is enabled:
```
cyc=0047 RDY  s.core.iew.iq.int_iq.fu_real_complete -> True
```

### DefaultPassGroup integration

Add `cl_ifc_trace=False` argument to `DefaultPassGroup.__init__`. When `True`, set `CLLineTracePass.text_trace = True` before applying `CLLineTracePass`. Keep `CLLineTracePass.enable` behavior unchanged (enabled by default).

### Tests

Create `CLInterfaceTracePass_test.py` with:
1. Minimal CL model (callee + caller), enable text trace, verify events.
2. Include/exclude pattern filtering.
3. Disabled by default behavior.
4. Interaction with `DefaultPassGroup(linetrace=True, cl_ifc_trace=True)`.

### Skill documentation

Add a section to `.trae/skills/pyo3-debug/SKILL.md` titled "CL interface text tracing" explaining:
- How to enable: `DefaultPassGroup(linetrace=True, cl_ifc_trace=True)`.
- How to filter: set metadata `CLLineTracePass.text_trace_include`/`text_trace_exclude`.
- When to use it instead of ad-hoc scripts.

## Implementation Steps

1. Add metadata keys and helper methods to `CLLineTracePass`.
2. Modify `wrap_callee_method` to emit text traces when enabled and filtered.
3. Modify `DefaultPassGroup` to accept `cl_ifc_trace` and configure metadata.
4. Write unit tests.
5. Run existing tracing tests and a quick O3 smoke test to verify no regression.
6. Update `pyo3-debug` skill.

## Verification

- `python -m pytest pymtl3_submodule/pymtl3/passes/tracing/test/CLInterfaceTracePass_test.py -v`
- `python -m pytest pymtl3_submodule/pymtl3/passes/tracing/test/ -v`
- Smoke test: run `rv64ui-p-add` with `DefaultPassGroup(linetrace=True, cl_ifc_trace=True)` and check output.
