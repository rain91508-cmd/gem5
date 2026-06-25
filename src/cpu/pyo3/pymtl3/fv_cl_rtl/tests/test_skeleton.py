"""Level 1 skeleton generator tests for fv_cl_rtl (§4.4 / ADR-0009).

Validates the skeleton generator that emits a per-module ``prove_<module>.py``
template with pre-filled state/schema boilerplate derived from an FVConfig:

  - ``_z3_decl`` emits Bool/BitVec constructor expressions
  - ``_infer_input_width`` matches the prover's heuristic
  - ``_collect_state_entries`` flattens scalar and array state mappings
  - ``_collect_input_entries`` collects shared inputs from input mappings
  - ``_module_name_from_config`` / ``default_output_path`` derive filenames
  - ``generate_skeleton`` produces syntactically valid Python (``compile()``)
    containing the expected sections (state vars, input vars, transition
    function placeholders, coupling invariant, goal, solver setup, result
    reporting)
  - The generated skeleton runs end-to-end: empty transition functions error
    cleanly; identity transition functions prove PROVEN; a deliberate
    mismatch yields a COUNTEREXAMPLE
  - The ``generate-skeleton`` CLI subcommand writes the file and reports
    state/input counts
  - The legacy flag-based CLI (no subcommand) still parses (backward compat)
"""

import os
import re
import subprocess
import sys
import tempfile

import pytest

from fv_cl_rtl.auto.fv_config import (
    ArraySpec, FVConfig, InputMapping, OutputMapping, StateMapping,
)
from fv_cl_rtl.auto.skeleton import (
    _collect_input_entries,
    _collect_state_entries,
    _default_output_path,
    _infer_input_width,
    _module_name_from_config,
    _z3_decl,
    default_output_path,
    generate_skeleton,
)
from fv_cl_rtl.auto.prover import main as prover_main


# ---------------------------------------------------------------------------
# Minimal-config builders
# ---------------------------------------------------------------------------

def _make_scalar_config(
    cl_class_path="o3.counter.CounterCL",
    rtl_class_path="o3_rtl.counter.CounterRTL",
) -> FVConfig:
    """Build a minimal FVConfig with one scalar state field and one input."""
    return FVConfig(
        cl_class_path=cl_class_path,
        rtl_class_path=rtl_class_path,
        params={"cfg_depth": 4},
        state_mappings=[
            StateMapping(cl_name="count", rtl_name="count", width=4),
        ],
        array_specs=[],
        input_mappings=[
            InputMapping(cl_method="incr",
                         rtl_signals={"incr_val": "incr_val"}),
        ],
        output_mappings=[],
    )


def _make_array_config() -> FVConfig:
    """Build an FVConfig with a 2D array state (valid + tag fields)."""
    aspec = ArraySpec(
        cl_name="_state_entries", rtl_name="entries",
        dim1=2, dim2=2,
        fields=["valid", "tag"],
        field_widths={"valid": 0, "tag": 4},
    )
    return FVConfig(
        cl_class_path="o3.btb_cl.BTBCL",
        rtl_class_path="o3_rtl.btb_rtl.BTBRTL",
        params={"cfg_num_entries": 4, "cfg_assoc": 2, "cfg_tag_bits": 4},
        state_mappings=[
            StateMapping(cl_name="_state_entries", rtl_name="entries",
                         width=0, is_array=True, array_spec="_state_entries"),
        ],
        array_specs=[aspec],
        input_mappings=[
            InputMapping(cl_method="access_req",
                         rtl_signals={"access_req_val": "access_val",
                                      "access_req_msg_pc": "access_pc"}),
        ],
        output_mappings=[],
    )


def _make_empty_state_config() -> FVConfig:
    """Build an FVConfig with no state mappings (edge case)."""
    return FVConfig(
        cl_class_path="o3.empty.EmptyCL",
        rtl_class_path="o3_rtl.empty.EmptyRTL",
        params={},
        state_mappings=[],
        array_specs=[],
        input_mappings=[],
        output_mappings=[],
    )


# ---------------------------------------------------------------------------
# _z3_decl
# ---------------------------------------------------------------------------

class TestZ3Decl:
    def test_bool(self):
        assert _z3_decl("x", 0) == "Bool('x')"

    def test_bitvec(self):
        assert _z3_decl("x", 8) == "BitVec('x', 8)"

    def test_bitvec_width_1(self):
        assert _z3_decl("flag", 1) == "BitVec('flag', 1)"


# ---------------------------------------------------------------------------
# _infer_input_width
# ---------------------------------------------------------------------------

class TestInferInputWidth:
    def test_explicit_width(self):
        cfg = _make_scalar_config()
        cfg.input_widths = {"incr_val": 1}
        assert _infer_input_width("incr_val", cfg) == 1

    def test_val_is_bool(self):
        cfg = _make_scalar_config()
        # Names containing "val" default to Bool (width 0)
        assert _infer_input_width("access_val", cfg) == 0
        assert _infer_input_width("flush_valid", cfg) == 0

    def test_pc_uses_cfg_addr_bits(self):
        cfg = _make_scalar_config()
        cfg.params["cfg_addr_bits"] = 8
        assert _infer_input_width("access_pc", cfg) == 8

    def test_tag_uses_cfg_tag_bits(self):
        cfg = _make_array_config()
        assert _infer_input_width("update_tag", cfg) == 4

    def test_unknown_defaults_to_bool(self):
        cfg = _make_scalar_config()
        assert _infer_input_width("mystery_signal", cfg) == 0


# ---------------------------------------------------------------------------
# _collect_state_entries
# ---------------------------------------------------------------------------

class TestCollectStateEntries:
    def test_scalar_only(self):
        cfg = _make_scalar_config()
        entries = _collect_state_entries(cfg)
        assert len(entries) == 1
        flat, width, is_array, aspec, sm = entries[0]
        assert flat == "count"
        assert width == 4
        assert is_array is False
        assert aspec is None

    def test_2d_array(self):
        cfg = _make_array_config()
        entries = _collect_state_entries(cfg)
        # 2 x 2 x 2 fields = 8 entries
        assert len(entries) == 8
        # First entry: _state_entries_0_0_valid
        flat0, width0, is_array0, aspec0, sm0 = entries[0]
        assert flat0 == "_state_entries_0_0_valid"
        assert width0 == 0  # Bool
        assert is_array0 is True
        assert aspec0 is not None
        assert aspec0.cl_name == "_state_entries"
        # Second entry: _state_entries_0_0_tag
        flat1, width1, _, _, _ = entries[1]
        assert flat1 == "_state_entries_0_0_tag"
        assert width1 == 4

    def test_empty_state(self):
        cfg = _make_empty_state_config()
        entries = _collect_state_entries(cfg)
        assert entries == []

    def test_missing_array_spec_skipped(self):
        """If is_array=True but array_spec is not found, entries are skipped."""
        cfg = FVConfig(
            cl_class_path="o3.x.X",
            rtl_class_path="o3_rtl.x.X",
            params={},
            state_mappings=[
                StateMapping(cl_name="_state_entries", rtl_name="entries",
                             width=0, is_array=True,
                             array_spec="missing_spec"),
            ],
            array_specs=[],  # No matching spec
            input_mappings=[],
        )
        entries = _collect_state_entries(cfg)
        assert entries == []


# ---------------------------------------------------------------------------
# _collect_input_entries
# ---------------------------------------------------------------------------

class TestCollectInputEntries:
    def test_scalar_config_inputs(self):
        cfg = _make_scalar_config()
        entries = _collect_input_entries(cfg)
        names = [name for name, _ in entries]
        # incr_val from the input mapping + flush_val/update_val/access_val defaults
        assert "incr_val" in names
        assert "flush_val" in names
        assert "update_val" in names
        assert "access_val" in names

    def test_array_config_inputs(self):
        cfg = _make_array_config()
        entries = _collect_input_entries(cfg)
        names = [name for name, _ in entries]
        assert "access_val" in names
        assert "access_pc" in names
        # access_pc should be 8 bits (cfg_addr_bits default)
        widths = {name: w for name, w in entries}
        assert widths["access_val"] == 0  # Bool
        assert widths["access_pc"] == 8

    def test_no_duplicate_inputs(self):
        cfg = _make_array_config()
        entries = _collect_input_entries(cfg)
        names = [name for name, _ in entries]
        assert len(names) == len(set(names))


# ---------------------------------------------------------------------------
# _module_name_from_config / default_output_path
# ---------------------------------------------------------------------------

class TestModuleNameAndPath:
    def test_module_name_strips_rtl_suffix(self):
        cfg = _make_scalar_config()  # rtl_class_path ends with CounterRTL
        assert _module_name_from_config(cfg) == "counter"

    def test_module_name_lowercase(self):
        cfg = _make_array_config()  # ends with BTBRTL
        assert _module_name_from_config(cfg) == "btb"

    def test_default_output_path(self):
        cfg = _make_array_config()
        assert _default_output_path(cfg) == "prove_btb.py"
        assert default_output_path(cfg) == "prove_btb.py"

    def test_default_output_path_scalar(self):
        cfg = _make_scalar_config()
        assert default_output_path(cfg) == "prove_counter.py"

    def test_module_name_no_rtl_suffix(self):
        cfg = FVConfig(
            cl_class_path="o3.foo.Foo",
            rtl_class_path="o3_rtl.foo.Bar",  # No RTL suffix
            params={},
            state_mappings=[],
            array_specs=[],
            input_mappings=[],
        )
        # No suffix to strip -> name is lowercased class name
        assert _module_name_from_config(cfg) == "bar"


# ---------------------------------------------------------------------------
# generate_skeleton — syntactic validity and structure
# ---------------------------------------------------------------------------

class TestGenerateSkeletonStructure:
    def test_returns_nonempty_string(self):
        src = generate_skeleton(_make_scalar_config())
        assert isinstance(src, str)
        assert len(src) > 0

    def test_compiles_as_python(self):
        src = generate_skeleton(_make_scalar_config())
        compile(src, "<skeleton>", "exec")

    def test_array_config_compiles(self):
        src = generate_skeleton(_make_array_config())
        compile(src, "<skeleton>", "exec")

    def test_empty_state_config_compiles(self):
        src = generate_skeleton(_make_empty_state_config())
        compile(src, "<skeleton>", "exec")

    def test_contains_module_docstring(self):
        src = generate_skeleton(_make_array_config())
        assert "Level 1 proof skeleton for btb" in src
        assert "auto-generated" in src

    def test_contains_z3_imports(self):
        src = generate_skeleton(_make_scalar_config())
        assert "from z3 import" in src
        assert "BitVec" in src
        assert "Bool" in src
        assert "Solver" in src
        assert "And" in src
        assert "Or" in src
        assert "sat" in src
        assert "unsat" in src

    def test_contains_cl_and_rtl_state_dicts(self):
        src = generate_skeleton(_make_scalar_config())
        assert "cl_state = {}" in src
        assert "rtl_state = {}" in src

    def test_contains_input_dict(self):
        src = generate_skeleton(_make_scalar_config())
        assert "inputs = {}" in src

    def test_contains_cl_state_var_declarations(self):
        src = generate_skeleton(_make_scalar_config())
        assert "cl_count = BitVec('cl_count', 4)" in src
        assert "rtl_count = BitVec('rtl_count', 4)" in src

    def test_contains_input_var_declarations(self):
        src = generate_skeleton(_make_scalar_config())
        assert "inp_incr_val = Bool('inp_incr_val')" in src
        assert "inputs['incr_val'] = inp_incr_val" in src

    def test_contains_array_state_var_declarations(self):
        src = generate_skeleton(_make_array_config())
        # 2D array flat names follow ArraySpec.flat_name
        assert "cl__state_entries_0_0_valid = Bool('cl__state_entries_0_0_valid')" in src
        assert "rtl__state_entries_0_0_valid = Bool('rtl__state_entries_0_0_valid')" in src
        assert "cl__state_entries_1_1_tag = BitVec('cl__state_entries_1_1_tag', 4)" in src

    def test_contains_transition_function_placeholders(self):
        src = generate_skeleton(_make_scalar_config())
        assert "def cl_next_state(state, inputs):" in src
        assert "def rtl_next_state(state, inputs):" in src
        # The placeholder body should include a TODO comment
        assert "TODO" in src

    def test_contains_coupling_invariant(self):
        src = generate_skeleton(_make_scalar_config())
        assert "state_equiv" in src
        assert "cl_state['count'] == rtl_state['count']" in src

    def test_contains_goal(self):
        src = generate_skeleton(_make_scalar_config())
        assert "next_diff" in src
        assert "cl_next['count'] != rtl_next['count']" in src

    def test_contains_solver_setup(self):
        src = generate_skeleton(_make_scalar_config())
        assert "solver = Solver()" in src
        assert "solver.add(state_equiv)" in src
        assert "solver.add(next_diff)" in src

    def test_contains_result_reporting(self):
        src = generate_skeleton(_make_scalar_config())
        assert "PROVEN" in src
        assert "COUNTEREXAMPLE" in src
        assert "solver.check()" in src

    def test_contains_main_block(self):
        src = generate_skeleton(_make_scalar_config())
        assert 'if __name__ == "__main__":' in src

    def test_contains_cross_reference_to_level_2_3(self):
        src = generate_skeleton(_make_scalar_config())
        assert "Level 2" in src
        assert "Level 3" in src
        assert "prove_equivalence" in src
        assert "prove_with_config" in src

    def test_empty_state_emits_trivial_invariant(self):
        src = generate_skeleton(_make_empty_state_config())
        # No state fields -> state_equiv is BoolVal(True)
        assert "BoolVal(True)" in src
        assert "BoolVal(False)" in src  # next_diff is also trivial


# ---------------------------------------------------------------------------
# generate_skeleton — end-to-end execution
# ---------------------------------------------------------------------------

class TestSkeletonEndToEnd:
    def _write_skeleton(self, config, tmp_path, filename="prove_test.py"):
        """Generate a skeleton file and return its path."""
        src = generate_skeleton(config)
        path = tmp_path / filename
        path.write_text(src)
        return path

    def test_empty_transition_functions_error_cleanly(self, tmp_path):
        path = self._write_skeleton(_make_scalar_config(), tmp_path)
        result = subprocess.run(
            [sys.executable, str(path)],
            capture_output=True, text=True,
        )
        # The skeleton should detect empty dicts and exit 1 with a helpful message
        assert result.returncode == 1
        assert "ERROR" in result.stdout or "ERROR" in result.stderr
        assert "transition functions return empty" in result.stdout

    def test_identity_transition_proves(self, tmp_path):
        """Both CL and RTL return current state -> next-states agree -> PROVEN."""
        path = self._write_skeleton(_make_scalar_config(), tmp_path)
        src = path.read_text()
        # Replace both transition function bodies with `return dict(state)`
        new_src = re.sub(
            r"def cl_next_state\(state, inputs\):.*?    return ns",
            "def cl_next_state(state, inputs):\n    return dict(state)",
            src, count=1, flags=re.DOTALL,
        )
        new_src = re.sub(
            r"def rtl_next_state\(state, inputs\):.*?    return ns",
            "def rtl_next_state(state, inputs):\n    return dict(state)",
            new_src, count=1, flags=re.DOTALL,
        )
        assert new_src != src, "regex replacement failed"
        path.write_text(new_src)

        result = subprocess.run(
            [sys.executable, str(path)],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        assert "PROVEN" in result.stdout

    def test_mismatched_transition_finds_counterexample(self, tmp_path):
        """CL returns identity; RTL flips count -> COUNTEREXAMPLE."""
        path = self._write_skeleton(_make_scalar_config(), tmp_path)
        src = path.read_text()
        # CL: identity
        new_src = re.sub(
            r"def cl_next_state\(state, inputs\):.*?    return ns",
            "def cl_next_state(state, inputs):\n    return dict(state)",
            src, count=1, flags=re.DOTALL,
        )
        # RTL: flip count by XOR with 1
        new_src = re.sub(
            r"def rtl_next_state\(state, inputs\):.*?    return ns",
            ("def rtl_next_state(state, inputs):\n"
             "    ns = dict(state)\n"
             "    ns['count'] = state['count'] + BitVecVal(1, 4)\n"
             "    return ns"),
            new_src, count=1, flags=re.DOTALL,
        )
        assert new_src != src, "regex replacement failed"
        path.write_text(new_src)

        result = subprocess.run(
            [sys.executable, str(path)],
            capture_output=True, text=True,
        )
        assert result.returncode == 1, f"stdout: {result.stdout}"
        assert "COUNTEREXAMPLE" in result.stdout

    def test_array_config_identity_proves(self, tmp_path):
        """Identity transition on the 2D array config -> PROVEN."""
        path = self._write_skeleton(_make_array_config(), tmp_path,
                                     filename="prove_array.py")
        src = path.read_text()
        new_src = re.sub(
            r"def cl_next_state\(state, inputs\):.*?    return ns",
            "def cl_next_state(state, inputs):\n    return dict(state)",
            src, count=1, flags=re.DOTALL,
        )
        new_src = re.sub(
            r"def rtl_next_state\(state, inputs\):.*?    return ns",
            "def rtl_next_state(state, inputs):\n    return dict(state)",
            new_src, count=1, flags=re.DOTALL,
        )
        path.write_text(new_src)

        result = subprocess.run(
            [sys.executable, str(path)],
            capture_output=True, text=True,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        assert "PROVEN" in result.stdout


# ---------------------------------------------------------------------------
# CLI subcommand
# ---------------------------------------------------------------------------

class TestCliSubcommand:
    def test_generate_skeleton_writes_file(self, tmp_path, monkeypatch):
        """The generate-skeleton CLI writes the skeleton to the output file."""
        cfg_path = tmp_path / "fv_config.py"
        # Write a minimal config file that FVConfig.load can parse
        cfg_path.write_text(
            "CONFIG = {\n"
            '    "cl_class_path": "o3.counter.CounterCL",\n'
            '    "rtl_class_path": "o3_rtl.counter.CounterRTL",\n'
            '    "params": {"cfg_depth": 4},\n'
            '    "state_mappings": [\n'
            '        {"cl_name": "count", "rtl_name": "count", "width": 4},\n'
            "    ],\n"
            '    "array_specs": [],\n'
            '    "input_mappings": [\n'
            '        {"cl_method": "incr", "rtl_signals": {"incr_val": "incr_val"}},\n'
            "    ],\n"
            "}\n"
        )
        out_path = tmp_path / "prove_counter.py"

        # monkeypatch sys.argv so prover_main sees the subcommand
        monkeypatch.setattr(
            sys, "argv",
            ["prover", "generate-skeleton",
             "--config", str(cfg_path),
             "-o", str(out_path)],
        )
        rc = prover_main()
        assert rc == 0
        assert out_path.exists()
        src = out_path.read_text()
        compile(src, "<cli_skeleton>", "exec")
        assert "def cl_next_state(state, inputs):" in src
        assert "def rtl_next_state(state, inputs):" in src

    def test_generate_skeleton_default_output(self, tmp_path, monkeypatch):
        """Without -o, the default output is prove_<module>.py in cwd."""
        cfg_path = tmp_path / "fv_config.py"
        cfg_path.write_text(
            "CONFIG = {\n"
            '    "cl_class_path": "o3.counter.CounterCL",\n'
            '    "rtl_class_path": "o3_rtl.counter.CounterRTL",\n'
            '    "params": {"cfg_depth": 4},\n'
            '    "state_mappings": [\n'
            '        {"cl_name": "count", "rtl_name": "count", "width": 4},\n'
            "    ],\n"
            '    "array_specs": [],\n'
            '    "input_mappings": [],\n'
            "}\n"
        )
        # Change cwd to tmp_path so the default output lands here
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(
            sys, "argv",
            ["prover", "generate-skeleton", "--config", str(cfg_path)],
        )
        rc = prover_main()
        assert rc == 0
        default_path = tmp_path / "prove_counter.py"
        assert default_path.exists()

    def test_generate_skeleton_reports_counts(self, tmp_path, monkeypatch, capsys):
        """The CLI output reports state and input field counts."""
        cfg_path = tmp_path / "fv_config.py"
        cfg_path.write_text(
            "CONFIG = {\n"
            '    "cl_class_path": "o3.counter.CounterCL",\n'
            '    "rtl_class_path": "o3_rtl.counter.CounterRTL",\n'
            '    "params": {"cfg_depth": 4},\n'
            '    "state_mappings": [\n'
            '        {"cl_name": "count", "rtl_name": "count", "width": 4},\n'
            "    ],\n"
            '    "array_specs": [],\n'
            '    "input_mappings": [\n'
            '        {"cl_method": "incr", "rtl_signals": {"incr_val": "incr_val"}},\n'
            "    ],\n"
            "}\n"
        )
        out_path = tmp_path / "prove_counter.py"
        monkeypatch.setattr(
            sys, "argv",
            ["prover", "generate-skeleton",
             "--config", str(cfg_path),
             "-o", str(out_path)],
        )
        rc = prover_main()
        captured = capsys.readouterr()
        assert rc == 0
        assert "State fields: 1" in captured.out
        # incr_val + flush_val + update_val + access_val = 4 inputs
        assert "Input fields: 4" in captured.out

    def test_generate_skeleton_missing_config_errors(self, tmp_path, monkeypatch):
        """Missing --config should produce a parser error and non-zero exit."""
        monkeypatch.setattr(
            sys, "argv",
            ["prover", "generate-skeleton", "-o", str(tmp_path / "out.py")],
        )
        with pytest.raises(SystemExit) as exc_info:
            prover_main()
        # argparse exits with code 2 on argument errors
        assert exc_info.value.code == 2


# ---------------------------------------------------------------------------
# Legacy CLI backward compatibility
# ---------------------------------------------------------------------------

class TestLegacyCliBackwardCompat:
    def test_no_subcommand_uses_legacy_parser(self, monkeypatch):
        """With no subcommand, main() dispatches to the legacy flag-based CLI.

        We verify by passing --help and expecting SystemExit(0).
        """
        monkeypatch.setattr(sys, "argv", ["prover", "--help"])
        with pytest.raises(SystemExit) as exc_info:
            prover_main()
        assert exc_info.value.code == 0

    def test_legacy_help_lists_config_flag(self, monkeypatch, capsys):
        monkeypatch.setattr(sys, "argv", ["prover", "--help"])
        with pytest.raises(SystemExit):
            prover_main()
        captured = capsys.readouterr()
        assert "--config" in captured.out
        assert "--cl" in captured.out
        assert "--rtl" in captured.out

    def test_main_accepts_argv_argument(self):
        """main(argv=[...]) should work without touching sys.argv."""
        # --help triggers SystemExit
        with pytest.raises(SystemExit):
            prover_main(["--help"])
