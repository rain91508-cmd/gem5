#!/usr/bin/env python3
"""
pymtl3_to_verilog.py — Generate SystemVerilog from a PyMTL3 RTL module.

Usage:
    python3 pymtl3_to_verilog.py <module_path> <module_name> [options]

Examples:
    # Translate a module by import path
    python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL

    # Specify output file and module name
    python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL -o ftq.v --module-name MyFTQ

    # Pass constructor parameters (as Python literals)
    python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL --params "ftq_entries=16,max_threads=4"

    # Add extra Python paths for imports
    python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL -I src/cpu/pyo3/pymtl3

    # No synthesis wrapper (wrap module in `ifndef SYNTHESIS)
    python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL --no-synthesis
"""

import argparse
import ast
import importlib
import os
import sys
import traceback


def parse_params(params_str):
    """Parse a parameter string like 'ftq_entries=16,max_threads=4' into a dict."""
    if not params_str:
        return {}
    result = {}
    # Simple parser: split by comma, then by first '='
    for part in params_str.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise ValueError(
                f"Parameter '{part}' must be in the form key=value"
            )
        key, value = part.split("=", 1)
        key = key.strip()
        value = value.strip()
        # Try to evaluate as a Python literal
        try:
            value = ast.literal_eval(value)
        except (ValueError, SyntaxError):
            # Keep as string if not a valid literal
            pass
        result[key] = value
    return result


def import_module(module_path, extra_paths=None):
    """Import a module by dotted path, handling relative imports via manual loading."""
    try:
        return importlib.import_module(module_path)
    except (ModuleNotFoundError, ImportError) as e:
        # Try to find the module by walking up the path
        parts = module_path.split(".")
        for i in range(len(parts) - 1, 0, -1):
            parent = ".".join(parts[:i])
            try:
                importlib.import_module(parent)
                # Parent exists, try again
                return importlib.import_module(module_path)
            except (ModuleNotFoundError, ImportError):
                continue

        # If that failed, try manual loading from filesystem using extra_paths
        if extra_paths:
            for base_path in extra_paths:
                base_path = os.path.abspath(base_path)
                # Try to construct file path from module_path
                rel_path = os.path.join(*module_path.split(".")) + ".py"
                candidate = os.path.join(base_path, rel_path)
                if os.path.isfile(candidate):
                    # We found the file. Now we need to set up parent packages.
                    # Walk up and create/load each parent package.
                    for j in range(1, len(parts)):
                        pkg_name = ".".join(parts[:j])
                        pkg_path = os.path.join(base_path, *parts[:j])
                        init_file = os.path.join(pkg_path, "__init__.py")
                        if pkg_name not in sys.modules:
                            if os.path.isfile(init_file):
                                loader = importlib.machinery.SourceFileLoader(
                                    pkg_name, init_file
                                )
                                spec = importlib.util.spec_from_loader(
                                    pkg_name, loader, origin=init_file
                                )
                                pkg_mod = importlib.util.module_from_spec(spec)
                                pkg_mod.__file__ = init_file
                                sys.modules[pkg_name] = pkg_mod
                                spec.loader.exec_module(pkg_mod)
                            else:
                                # Create a namespace package
                                pkg_mod = type(sys)("pymtl3")
                                pkg_mod.__path__ = []
                                sys.modules[pkg_name] = pkg_mod

                    # Load the target module
                    mod_name = module_path
                    loader = importlib.machinery.SourceFileLoader(
                        mod_name, candidate
                    )
                    spec = importlib.util.spec_from_loader(
                        mod_name, loader, origin=candidate
                    )
                    mod = importlib.util.module_from_spec(spec)
                    mod.__file__ = candidate
                    sys.modules[mod_name] = mod
                    spec.loader.exec_module(mod)
                    return mod

        raise e


def load_module_isolated(module_path, extra_paths=None):
    """Load a module in isolation, pre-loading only its direct dependencies.

    This avoids triggering the full o3/__init__.py which imports CL models
    that conflict with RTL-only usage.
    """
    if extra_paths:
        for base_path in extra_paths:
            base_path = os.path.abspath(base_path)
            parts = module_path.split(".")
            # Try to find the target .py file
            rel_path = os.path.join(*parts) + ".py"
            candidate = os.path.join(base_path, rel_path)
            if not os.path.isfile(candidate):
                continue

            # Pre-load o3.params (dependency of ftq_rtl)
            params_file = os.path.join(base_path, "o3", "params.py")
            if os.path.isfile(params_file) and "o3.params" not in sys.modules:
                loader = importlib.machinery.SourceFileLoader(
                    "o3.params", params_file
                )
                spec = importlib.util.spec_from_loader(
                    "o3.params", loader, origin=params_file
                )
                params_mod = importlib.util.module_from_spec(spec)
                params_mod.__file__ = params_file
                sys.modules["o3.params"] = params_mod
                spec.loader.exec_module(params_mod)

            # Set up parent packages for the target module
            for j in range(1, len(parts)):
                pkg_name = ".".join(parts[:j])
                pkg_path = os.path.join(base_path, *parts[:j])
                init_file = os.path.join(pkg_path, "__init__.py")
                if pkg_name not in sys.modules:
                    if os.path.isfile(init_file):
                        loader = importlib.machinery.SourceFileLoader(
                            pkg_name, init_file
                        )
                        spec = importlib.util.spec_from_loader(
                            pkg_name, loader, origin=init_file
                        )
                        pkg_mod = importlib.util.module_from_spec(spec)
                        pkg_mod.__file__ = init_file
                        sys.modules[pkg_name] = pkg_mod
                        spec.loader.exec_module(pkg_mod)
                    else:
                        pkg_mod = type(sys)(pkg_name)
                        pkg_mod.__path__ = []
                        sys.modules[pkg_name] = pkg_mod

            # Load the target module
            mod_name = module_path
            loader = importlib.machinery.SourceFileLoader(mod_name, candidate)
            spec = importlib.util.spec_from_loader(
                mod_name, loader, origin=candidate
            )
            mod = importlib.util.module_from_spec(spec)
            mod.__file__ = candidate
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)
            return mod

    raise ImportError(
        f"Could not load module {module_path} from {extra_paths}"
    )


def translate_to_verilog(
    module_path,
    class_name,
    params=None,
    output_file=None,
    module_name=None,
    no_synthesis=False,
    no_clk=False,
    no_reset=False,
    extra_paths=None,
    verbose=False,
):
    """Translate a PyMTL3 component to SystemVerilog.

    Parameters
    ----------
    module_path : str
        Dotted Python import path (e.g., 'o3_rtl.ftq_rtl')
    class_name : str
        Name of the component class within the module (e.g., 'FTQRTL')
    params : dict, optional
        Constructor parameters to pass to the component
    output_file : str, optional
        Explicit output filename (default: auto-generated)
    module_name : str, optional
        Explicit module name in the generated Verilog
    no_synthesis : bool
        Wrap module in `ifndef SYNTHESIS
    no_clk : bool
        Remove clk pin (requires no_synthesis=True)
    no_reset : bool
        Remove reset pin (requires no_synthesis=True)
    extra_paths : list of str, optional
        Extra directories to add to sys.path
    verbose : bool
        Print verbose output

    Returns
    -------
    str
        Path to the generated Verilog file
    """
    # Add extra paths
    if extra_paths:
        for p in extra_paths:
            p = os.path.abspath(p)
            if p not in sys.path:
                sys.path.insert(0, p)
                if verbose:
                    print(f"[INFO] Added to sys.path: {p}")

    # Import pymtl3 (the installed one, not local)
    import pymtl3
    from pymtl3.passes.backends.verilog import VerilogTranslationPass

    # Import the target module
    if verbose:
        print(f"[INFO] Importing module: {module_path}")
    try:
        mod = import_module(module_path, extra_paths)
    except (ImportError, AttributeError):
        # Fallback: try isolated loading to avoid CL model conflicts
        mod = load_module_isolated(module_path, extra_paths)

    # Get the component class
    if not hasattr(mod, class_name):
        raise ValueError(
            f"Module '{module_path}' does not have class '{class_name}'. "
            f"Available: {[n for n in dir(mod) if not n.startswith('_')]}"
        )
    ComponentClass = getattr(mod, class_name)

    if verbose:
        print(f"[INFO] Instantiating {class_name}({params or ''})")

    # Instantiate with parameters
    params = params or {}
    dut = ComponentClass(**params)

    # Elaborate
    if verbose:
        print("[INFO] Elaborating...")
    dut.elaborate()

    # Set translation metadata
    dut.set_metadata(VerilogTranslationPass.enable, True)
    if output_file:
        dut.set_metadata(
            VerilogTranslationPass.explicit_file_name, output_file
        )
    if module_name:
        dut.set_metadata(
            VerilogTranslationPass.explicit_module_name, module_name
        )
    if no_synthesis:
        dut.set_metadata(VerilogTranslationPass.no_synthesis, True)
    if no_clk:
        dut.set_metadata(VerilogTranslationPass.no_synthesis_no_clk, True)
    if no_reset:
        dut.set_metadata(VerilogTranslationPass.no_synthesis_no_reset, True)

    # Apply translation pass
    if verbose:
        print("[INFO] Applying VerilogTranslationPass...")
    dut.apply(VerilogTranslationPass())

    # Get generated filename from metadata
    translated_filename = dut.get_metadata(
        VerilogTranslationPass.translated_filename
    )
    top_module = dut.get_metadata(VerilogTranslationPass.translated_top_module)

    if verbose:
        print(f"[INFO] Generated module: {top_module}")
        print(f"[INFO] Output file: {translated_filename}")
        print(
            f"[INFO] File size: {os.path.getsize(translated_filename)} bytes"
        )

    return translated_filename


def main():
    parser = argparse.ArgumentParser(
        description="Translate a PyMTL3 RTL component to SystemVerilog.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL
  python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL -o ftq.v --module-name MyFTQ
  python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL --params "ftq_entries=16"
  python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL -I src/cpu/pyo3/pymtl3 --verbose
        """,
    )

    parser.add_argument(
        "module_path", help="Dotted Python import path (e.g., o3_rtl.ftq_rtl)"
    )
    parser.add_argument(
        "class_name", help="Component class name (e.g., FTQRTL)"
    )
    parser.add_argument(
        "-o",
        "--output",
        dest="output_file",
        default=None,
        help="Output Verilog file name",
    )
    parser.add_argument(
        "--module-name",
        dest="module_name",
        default=None,
        help="Explicit module name in generated Verilog",
    )
    parser.add_argument(
        "--params",
        dest="params",
        default=None,
        help="Constructor parameters as key=value pairs separated by commas",
    )
    parser.add_argument(
        "-I",
        "--include-path",
        dest="extra_paths",
        action="append",
        default=[],
        help="Extra directory to add to Python path (can be given multiple times)",
    )
    parser.add_argument(
        "--no-synthesis",
        action="store_true",
        help="Wrap module in `ifndef SYNTHESIS",
    )
    parser.add_argument(
        "--no-clk",
        action="store_true",
        help="Remove clk pin (requires --no-synthesis)",
    )
    parser.add_argument(
        "--no-reset",
        action="store_true",
        help="Remove reset pin (requires --no-synthesis)",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Print verbose output"
    )

    args = parser.parse_args()

    try:
        params = parse_params(args.params)
        result = translate_to_verilog(
            module_path=args.module_path,
            class_name=args.class_name,
            params=params,
            output_file=args.output_file,
            module_name=args.module_name,
            no_synthesis=args.no_synthesis,
            no_clk=args.no_clk,
            no_reset=args.no_reset,
            extra_paths=args.extra_paths,
            verbose=args.verbose,
        )
        print(f"SUCCESS: Generated {result}")
    except Exception as e:
        print(f"ERROR: {e}")
        if args.verbose:
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
