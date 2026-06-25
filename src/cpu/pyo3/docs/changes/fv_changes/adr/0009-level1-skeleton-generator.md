# ADR-0009: Level 1 Skeleton Generator

**Date:** 2026-06-25
**Status:** Accepted

## Context

The skill `RTL-designer/formal-equivalence-checking.md` documents "Three Levels of Automation" for CL↔RTL formal equivalence:

- **Level 1**: Prover skeleton generator — emits a per-module `prove_<module>.py` file with pre-filled state/schema boilerplate and a placeholder transition function.
- **Level 2**: RTL-automated + CL-manual — `rtl_to_z3.py` translates RTL automatically; CL transition functions are hand-written (`prove_equivalence()` auto/manual mode).
- **Level 3**: Full automation via `--fv-strict` — both CL and RTL translated automatically via `prove_with_config()`.

Levels 2 and 3 are implemented. **Level 1 — a standalone skeleton generator that emits a per-module proof file — does not exist as a packaged tool.** The review (`fv_cl_rtl_cl_checker_review.md` §4.4) flags this as a MEDIUM gap: for modules that fail `--fv-strict` or whose CL is too complex for `cl_to_z3.py`, the only fallback is hand-writing a proof from scratch. A skeleton generator lowers the manual-encoding barrier by emitting 80% of the boilerplate (state/input variable construction, coupling invariant, solver setup, result reporting) so the user only fills in the 20% that requires human understanding (the transition function).

The alternative — removing Level 1 from the skill documentation — was rejected. Level 1 serves a real purpose: it is the on-ramp for modules that cannot yet be auto-translated, and it is the natural starting point for users learning the FV tool. Removing it would leave a documentation gap with no replacement.

## Decision

Implement a Level 1 skeleton generator as a CLI subcommand `generate-skeleton` that consumes an `FVConfig` and emits a per-module `prove_<module>.py` template with pre-filled state/schema boilerplate.

### CLI

```
python -m fv_cl_rtl.auto.prover generate-skeleton \
    --config path/to/fv_config.py \
    -o prove_<module>.py
```

- `--config` (required): path to an FVConfig file. The config already contains the CL/RTL class paths, state mappings, array specs, input mappings, and params — reusing it avoids re-analyzing the models and keeps the skeleton generator consistent with the config-driven pattern of the rest of the tool (ADR-0001, ADR-0006, ADR-0008).
- `-o` / `--output` (optional): output file path. Defaults to `prove_<module>.py` in the current directory, where `<module>` is derived from the RTL class name (e.g., `BTBRTL` → `prove_btb.py`).

### Why derive from FVConfig (not from CL/RTL analysis)?

The review suggested `--cl <file> --rtl <file>`, but the agreed design derives boilerplate from FVConfig instead:

1. **Consistency**: The rest of the tool is config-driven (ADR-0001, ADR-0006, ADR-0008). The skeleton generator should follow the same pattern.
2. **No re-analysis**: FVConfig already captures the result of CL/RTL analysis (state mappings, array specs, input/output mappings). Re-analyzing the models would duplicate work and risk divergence.
3. **Availability**: FVConfig is produced during CL→RTL conversion and is the single source of truth. If a user has an FVConfig, they already have everything the skeleton needs.
4. **Escape hatch**: If no FVConfig exists (e.g., the user is starting from scratch), they can hand-write a minimal config with just `cl_class_path`, `rtl_class_path`, `params`, `state_mappings`, and `input_mappings` — the skeleton generator works from that.

### Emitted template structure

The generated `prove_<module>.py` contains:

1. **Module docstring**: explains this is a generated skeleton, what to fill in (the transition functions), and how to run it.
2. **Imports**: `z3` (BitVec, Bool, Solver, And, Or, Not, sat, unsat), `FVConfig` loader (for reference / re-loading the config).
3. **State variable construction**: For each `StateMapping` in the config, create `cl_<name>` and `rtl_<name>` Z3 variables. For array mappings, use the `ArraySpec.flat_name` convention to flatten 2D arrays into individual Z3 variables (mirroring `cl_to_z3.py` and `rtl_to_z3.py`). Bool fields (width=0) become `Bool`; BitVec fields become `BitVec(name, width)`.
4. **Input variable construction**: For each `InputMapping`, create `inp_<cl_name>` Z3 variables from the `rtl_signals` dict (the values are the shared CL-side input names).
5. **Placeholder transition functions**:
   ```python
   def cl_next_state(state, inputs):
       """CL next-state function. TODO: fill in to mirror CL @update_ff logic."""
       ns = {}
       # TODO: for each state field, compute ns[name] from state and inputs
       return ns

   def rtl_next_state(state, inputs):
       """RTL next-state function. TODO: fill in to mirror RTL @update_ff logic."""
       ns = {}
       # TODO: for each state field, compute ns[name] from state and inputs
       return ns
   ```
6. **Coupling invariant**: `state_equiv = And(*[cl_state[name] == rtl_state[name] for name in common_state])`.
7. **Goal**: `next_diff = Or(*[cl_next[name] != rtl_next[name] for name in common_state])`.
8. **Solver setup**: `solver = Solver(); solver.set("timeout", ...); solver.add(state_equiv); solver.add(next_diff)`.
9. **Result reporting**: print `PROVEN` (unsat) or `COUNTEREXAMPLE` (sat) with the model.
10. **`if __name__ == "__main__":`** block.

The template is **syntactically valid Python** that compiles and runs immediately — but the transition functions return empty dicts, so the proof will report an error ("No common next-state variables to compare") until the user fills them in. This is intentional: the user runs the skeleton once to verify it loads, then fills in the transition functions.

### Relationship to Level 2 and Level 3

- **Level 1 (this ADR)**: User fills in *both* CL and RTL transition functions by hand. The skeleton provides the variable construction and solver setup.
- **Level 2 (`prove_equivalence()` manual mode)**: User provides transition functions as Python callables; the prover handles variable construction and solver setup internally.
- **Level 3 (`prove_with_config()`)**: Both transition functions are auto-translated from CL/RTL source.

Level 1 is strictly more manual than Level 2, but it produces a *visible, editable file* — useful for debugging, teaching, and modules where the auto-translators fail. Level 2 is preferable when the user is comfortable writing transition functions as callables; Level 1 is preferable when they want a self-contained script.

## Considered Options

- **Option A: Derive skeleton from FVConfig (chosen).** Consistent with the config-driven pattern. Reuses existing analysis. The skeleton generator is a pure function of FVConfig → Python source string. Effort: low-medium — one new module (`skeleton.py`), one CLI subcommand, tests.

- **Option B: Derive skeleton from CL/RTL analysis (review's suggestion).** Use `analyze_cl_model()` and `analyze_rtl_model()` to extract state/input schemas directly from the model classes. More work (re-analysis), risk of divergence from FVConfig, and requires the models to be importable (which may fail for modules that don't pass `--fv-strict` — exactly the case where Level 1 is needed). Rejected.

- **Option C: Remove Level 1 from the skill documentation.** Mark Level 2 as the lowest-automation tier. Lower effort but leaves no on-ramp for modules that cannot be auto-translated. Rejected — Level 1 has distinct value (visible, editable file) that Level 2 (in-memory callables) does not provide.

- **Option D: Emit a skeleton that calls `prove_equivalence()` in manual mode.** The skeleton would construct a `StateSchema` and pass it to `prove_equivalence()` with `cl_next_state_func` and `rtl_next_state_func`. Rejected because it hides the solver setup inside the prover — the pedagogical value of Level 1 is that the user sees the full proof structure (coupling invariant, goal, solver) inline. Option A keeps the structure visible.

## Consequences

- **Positive**: Closes the §4.4 gap. Users have a packaged tool for the manual-encoding fallback path.
- **Positive**: The skeleton is a pure function of FVConfig → string, making it easy to test (no model import required).
- **Positive**: The emitted template is syntactically valid Python that compiles and runs immediately (with a "fill in transition functions" error), so users can verify the skeleton loads before investing effort in the transition functions.
- **Positive**: Consistent with the config-driven pattern — the same FVConfig works for Level 1 (skeleton), Level 2 (`prove_equivalence()` manual), and Level 3 (`prove_with_config()`).
- **Negative**: The skeleton generator does not extract reset state (the skill mentions "auto-extracted reset state from `sim_reset()`"). Reset state extraction requires running `sim_reset()` on an elaborated model, which requires importable models — defeating the purpose of Level 1 (escape hatch for un-importable models). The skeleton includes a `# TODO: reset state` comment instead. Users who want reset state can copy it from the FVConfig's `params` or run `sim_reset()` manually.
- **Negative**: The skeleton's transition functions are entirely hand-written — no assistance from the auto-translators. This is by design (Level 1 is the manual tier), but users may not realize Level 2/3 are available. The skeleton's docstring cross-references Level 2/3.
- **Negative**: The skeleton uses the FVConfig's state/input mappings, which may not capture every nuance (e.g., pending variables, scalar mappings). The skeleton includes comments noting where these would go, but the user must handle them manually.

## Implementation plan

1. Create `fv_cl_rtl/auto/skeleton.py` with `generate_skeleton(config: FVConfig) -> str` that emits the template source.
2. Add a `generate-skeleton` subcommand to `prover.py :: main()`. The subcommand takes `--config` (required) and `-o`/`--output` (optional). It loads the FVConfig, calls `generate_skeleton()`, and writes the result to the output file (defaulting to `prove_<module>.py`).
3. Keep the existing flag-based CLI backward-compatible: if no subcommand is given, the existing `--config`/`--cl`/`--rtl` flags work as before.
4. Add `test_skeleton.py` covering: template generation from a minimal FVConfig, template generation from the BTB FVConfig, syntactic validity (`compile()` succeeds), presence of expected sections (state vars, input vars, transition function placeholders, solver setup, result reporting), and the CLI subcommand.
5. Update the skill's "Three Levels of Automation" section to reference the implemented CLI.
