#!/usr/bin/env python3
"""Static-members census guard (SM landing, Arm G).

Fails if any dynamic attribute-access site - a bare-name
getattr/setattr/hasattr call (or a bare reference to one of
those builtins), or an object.__setattr__ call - appears in
the translated part of the CL model (pymtl3/o3/**), outside
the exact allowlist below.

The classification (static_members_pricing.md S1-S3):
  (A) 45 python-only sites - NO ACTION, out of scope here:
      they live in territory the translator never analyzes
      (the inst_snapshot_ifc snapshot factory, the
      static_isa ctypes seam, the line_trace TB helpers).
      The guard allowlists exactly those territories, with
      per-territory site-count pins, so a NEW dynamic site
      appearing inside an allowlisted file but outside the
      named territory - or a count change inside it - fails
      and forces a re-classification.
  (B)+(C) construct-time and in-body sites in the
      translated part: ZERO, enforced here. The translator
      additionally refuses in-body forms at generation
      (gen_engine Arm T) and warning-flags construct-time
      forms for any root (its DYNAMIC-CONSTRUCT census).
  Any object.__setattr__ in the model is a plain
  violation: the two former back-reference injections
  (_iq_parent_ref, _sb_ref) were replaced by standard
  method interfaces (the backref replacement, Routes
  A+B) and the allowlist is empty.

Territory matching uses the enclosing function-name STACK:
a site belongs to a territory when the named function
appears anywhere in its enclosing chain (e.g. the
line_trace sites sit in a nested _lt helper inside
line_trace).

Run alongside cfg_guard.py / tb_access_guard.py:
    python static_members_guard.py [--root <pymtl3/o3 dir>]
Exit 0 = GREEN (zero unallowlisted sites).
"""
import ast
import sys
from pathlib import Path

DYNAMIC = ("getattr", "setattr", "hasattr")

# Allowlist territories: (relative path, enclosing function
# name or None, expected dynamic-call count).
TERRITORIES = [
    ("interfaces/inst_snapshot_ifc.py", "snapshot_from_pyisa", 27),
    ("interfaces/static_isa.py", None, 16),
    ("iew_cl.py", "line_trace", 1),
    ("o3_core_cl.py", "line_trace", 1),
]


class Site:
    def __init__(self, rel, line, form, stack, member=None):
        self.rel = rel
        self.line = line
        self.form = form
        self.stack = stack
        self.member = member

    def __str__(self):
        chain = "/".join(self.stack) if self.stack else "<module>"
        return f"{self.rel}:{self.line}: {self.form} in {chain}()"


def walk_file(path, rel):
    """Collect dynamic sites in one file, tracking the
    enclosing function-name stack."""
    tree = ast.parse(path.read_text())
    sites = []

    def visit(node, stack, is_call_func=False):
        if isinstance(node, (ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            stack = stack + (node.name,)
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id in DYNAMIC:
                sites.append(Site(rel, node.lineno,
                                  f.id + "()", stack))
            elif (isinstance(f, ast.Attribute)
                    and f.attr == "__setattr__"
                    and isinstance(f.value, ast.Name)
                    and f.value.id == "object"):
                member = None
                if (len(node.args) >= 2
                        and isinstance(node.args[1], ast.Constant)
                        and isinstance(node.args[1].value, str)):
                    member = node.args[1].value
                sites.append(Site(rel, node.lineno,
                                  "object.__setattr__", stack,
                                  member))
            visit(node.func, stack, is_call_func=True)
            for a in node.args:
                visit(a, stack)
            for k in node.keywords:
                visit(k, stack)
            return
        if (isinstance(node, ast.Name) and node.id in DYNAMIC
                and not is_call_func):
            sites.append(Site(rel, node.lineno,
                              node.id + " (bare reference)", stack))
        for child in ast.iter_child_nodes(node):
            visit(child, stack)

    visit(tree, ())
    return sites


def main():
    args = sys.argv[1:]
    if "--root" in args:
        model_dir = Path(args[args.index("--root") + 1])
    else:
        model_dir = (Path(__file__).resolve().parent.parent.parent
                     / "pymtl3" / "o3")
    if not model_dir.is_dir():
        print(f"static_members_guard: model dir not found: "
              f"{model_dir}")
        return 2

    all_sites = []
    for path in sorted(model_dir.rglob("*.py")):
        rel = str(path.relative_to(model_dir))
        all_sites.extend(walk_file(path, rel))

    violations = []
    territory_counts = {t[0] + "|" + str(t[1]): 0
                        for t in TERRITORIES}
    for s in all_sites:
        if s.form == "object.__setattr__":
            violations.append(
                f"{s} - object.__setattr__ in the translated "
                f"part of the model (zero allowed; the "
                f"back-reference allowlist is empty since "
                f"the backref replacement)")
            continue
        matched = None
        for rel, func, pin in TERRITORIES:
            if s.rel == rel and (func is None
                                 or func in s.stack):
                matched = rel + "|" + str(func)
                break
        if matched is not None:
            territory_counts[matched] += 1
        else:
            violations.append(
                f"{s} - dynamic attribute access in the "
                f"translated part of the model (zero allowed; "
                f"classify and eliminate, or extend the "
                f"allowlist by ruling)")

    for rel, func, pin in TERRITORIES:
        got = territory_counts[rel + "|" + str(func)]
        if got != pin:
            violations.append(
                f"allowlist pin drift: {rel} territory "
                f"(function {func}) has {got} dynamic "
                f"site(s), pinned at {pin} - a site was "
                f"added or removed in python-only territory; "
                f"re-classify before adjusting the pin")
    if violations:
        print("static_members_guard: FAIL")
        for v in violations:
            print(f"  VIOLATION {v}")
        return 1
    print("static_members_guard: GREEN - zero unallowlisted "
          "dynamic attribute sites in the translated part "
          f"({sum(territory_counts.values())} python-only "
          f"sites inside the pinned class-(A) territories, "
          f"no allowlisted exceptions)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
