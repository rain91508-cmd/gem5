#!/usr/bin/env python3
"""Dict census guard (dict elimination, Route E).

Fails if any dict form - a dict literal, a dict() call, or a
Dict[...] annotation - appears in the CL model (pymtl3/o3/**)
outside the censused classes below.  The classes are the
dict_pricing.md accounting made mechanical:

  * IN-BODY forms (inside a function that is not python-only
    territory): ZERO, outside the three named TERRITORIES
    below (the static-ISA seam's helper, F9's parked helper
    class, Route D's Python-side projection helper), each
    count-pinned.  Empty dict literals count as forms - the
    class the pricing census missed (WriteBack's _port_of,
    caught by the generation arm at landing time).  The
    translator additionally refuses them at generation
    (gen_engine Route E arm: OUT_OF_DIALECT for literals /
    dict() / Dict annotations / dict-method calls on
    dict-typed state in translated bodies, with the
    dict_fixtures as its negative tests).
  * Dataclass-field Dict[...] annotations (carriers): ZERO -
    carriers are fixed-shape records.
  * PYTHON-ONLY territory (allowed, counted, not pinned):
    the serializer class - any form inside a function named
    to_dict / from_dict - and the section 5 diagnostic
    readout bodies get_perf / get_train_census.  These are
    host-called Python surface, never translated.
  * FIELD-METADATA literals (allowed, counted): the
    field(metadata={"codon_cl_python_only": ...}) idiom -
    the dialect's own python-only field marker, not a data
    form.
  * MODULE-LEVEL forms: exactly the F10 census + the
    section 5 probe counters, pinned per file below.  The
    string-keyed tables (STOP-2: _OPCLASS_MAP and the
    phys-reg-file class maps) stay until their own ruling;
    the generated ISA tables stay until the generator item
    converts them; the perf registry is diagnostic data.
    A new module-level dict form anywhere else - or a count
    change in a pinned file - fails and forces a
    re-classification.

Run alongside cfg_guard.py / static_members_guard.py:
    python dict_guard.py [--root <pymtl3/o3 dir>]
Exit 0 = GREEN (zero forms outside the census).
"""
import ast
import sys
from pathlib import Path

PYONLY_FUNCS = {"to_dict", "from_dict", "get_perf",
                "get_train_census"}

# Module-level pins: relative path -> expected dict-form
# count (dict literals - empty ones included - + dict() calls
# + Dict[...] annotation subscripts, outside any function).
MODULE_PINS = {
    # F10 string-keyed tables (STOP-2, stay by ruling)
    "decode_cl.py": 1,            # _OPCLASS_MAP
    "per_thread_fetch_cl.py": 1,  # _OPCLASS_MAP
    "phys_reg_file_cl.py": 3,     # _CLS_TO_BASE/_REG_CLASS/_PENDING_ROW
    # F10 generated ISA tables (generator item, stay)
    "interfaces/static_isa_tables.py": 6,  # 5 tables + _SB_LIB cache
    "interfaces/static_isa_decode_tables.py": 5,
    # Static-ISA seam caches (section 5 class A, python-only)
    "interfaces/static_isa.py": 2,  # _tag_to_cat / _tag_to_name
    # Diagnostic perf registry (module-constant data)
    "perf_counters.py": 65,
    # Section 5 probe counters (deliberately-not-model-state)
    "lsq_parent_cl.py": 1,        # _C
    "lq_core_cl.py": 1,           # _BIT_PROBE
    # Vestigial marker stub (unreferenced anywhere)
    "storage_manager_cl.py": 1,   # _VFTQ_MAP (__VAND_FTQM__ block)
}

# In-body territories: (relative path, enclosing function
# name or None for any, expected in-body dict-form count).
# A form inside a territory is counted there, not a
# violation; a count drift fails like a pin drift.
TERRITORIES = [
    # Section 5 static-ISA seam: python-only dialect machinery
    ("interfaces/static_isa.py", None, 1),
    # F9's helper class (TageTables): parked with the
    # TageV2CL generation item - the component is
    # generation-refused, so nothing here is translated.
    ("tage_v2_cl.py", None, 5),
    # Route D's Python-side projection helper: serves the
    # TB / cosim readout in Python, never translated.
    ("csr_file_cl.py", "csr_state_to_dict", 1),
]


class Site:
    def __init__(self, rel, line, form, stack):
        self.rel = rel
        self.line = line
        self.form = form
        self.stack = stack

    def __str__(self):
        chain = "/".join(self.stack) if self.stack else "<module>"
        return f"{self.rel}:{self.line}: {self.form} in {chain}()"


def _is_field_metadata(node, parents):
    """True when the dict literal is a field(metadata={...})
    value - the dialect's python-only marker idiom."""
    for anc in parents:
        if isinstance(anc, ast.Call) \
                and isinstance(anc.func, ast.Name) \
                and anc.func.id == "field":
            return any(kw.arg == "metadata" and kw.value is node
                       for kw in anc.keywords)
    return False


def walk_file(path, rel):
    """Collect (violations, counts) for one file. counts keys:
    pyonly, metadata, module (module-level forms), territory
    (in-body forms inside a TERRITORIES entry)."""
    tree = ast.parse(path.read_text())
    violations = []
    counts = {"pyonly": 0, "metadata": 0, "module": 0,
              "territory": 0}
    terr_funcs = {func for r, func, _ in TERRITORIES if r == rel}

    # Dataclass-field Dict annotations: carriers, always a
    # violation (class-body AnnAssign with a Dict annotation).
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for st in node.body:
                if isinstance(st, ast.AnnAssign) \
                        and "Dict[" in ast.unparse(st.annotation):
                    violations.append(Site(
                        rel, st.lineno,
                        "Dict[...] dataclass field", (node.name,)))

    def visit(node, stack, parents):
        if isinstance(node, (ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            stack = stack + (node.name,)
        form = None
        if isinstance(node, ast.Dict):
            form = "dict literal"
        elif isinstance(node, ast.Call) \
                and isinstance(node.func, ast.Name) \
                and node.func.id == "dict":
            form = "dict() call"
        elif isinstance(node, ast.Subscript) \
                and isinstance(node.value, ast.Name) \
                and node.value.id == "Dict":
            form = "Dict[...] annotation"
        if form is not None:
            site = Site(rel, node.lineno, form, stack)
            if form == "dict literal" \
                    and _is_field_metadata(node, parents):
                counts["metadata"] += 1
            elif set(stack) & PYONLY_FUNCS:
                counts["pyonly"] += 1
            elif not stack:
                counts["module"] += 1
            elif None in terr_funcs \
                    or set(stack) & terr_funcs:
                counts["territory"] += 1
            else:
                violations.append(site)
        for ch in ast.iter_child_nodes(node):
            visit(ch, stack, parents + (node,))

    visit(tree, (), ())
    return violations, counts


def main():
    args = sys.argv[1:]
    if "--root" in args:
        root = Path(args[args.index("--root") + 1])
    else:
        root = Path(__file__).resolve().parents[2] / "pymtl3" / "o3"
    violations = []
    totals = {"pyonly": 0, "metadata": 0}
    module_counts = {}
    territory_counts = {}
    for path in sorted(root.rglob("*.py")):
        rel = str(path.relative_to(root))
        v, counts = walk_file(path, rel)
        violations += v
        totals["pyonly"] += counts["pyonly"]
        totals["metadata"] += counts["metadata"]
        if counts["module"]:
            module_counts[rel] = counts["module"]
        if counts["territory"]:
            territory_counts[rel] = counts["territory"]
    for rel, want in sorted(MODULE_PINS.items()):
        got = module_counts.get(rel, 0)
        if got != want:
            violations.append(Site(
                rel, 0,
                f"module-level dict forms: got {got}, "
                f"census pin is {want}", ()))
    for rel in sorted(module_counts):
        if rel not in MODULE_PINS:
            violations.append(Site(
                rel, 0,
                f"module-level dict forms in an unpinned "
                f"file: {module_counts[rel]}", ()))
    terr_want = {}
    for rel, _func, want in TERRITORIES:
        terr_want[rel] = terr_want.get(rel, 0) + want
    for rel, want in sorted(terr_want.items()):
        got = territory_counts.get(rel, 0)
        if got != want:
            violations.append(Site(
                rel, 0,
                f"in-body territory dict forms: got {got}, "
                f"census pin is {want}", ()))
    for rel in sorted(territory_counts):
        if rel not in terr_want:
            violations.append(Site(
                rel, 0,
                f"in-body territory dict forms in an "
                f"unterritoried file: {territory_counts[rel]}",
                ()))
    for s in violations:
        print(f"VIOLATION: {s}")
    print(f"dict_guard: {len(violations)} violation(s); "
          f"python-only territory {totals['pyonly']} form(s), "
          f"field-metadata {totals['metadata']} form(s), "
          f"module-level census {sum(module_counts.values())} "
          f"form(s) in {len(module_counts)} pinned file(s), "
          f"in-body territories "
          f"{sum(territory_counts.values())} form(s)")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
