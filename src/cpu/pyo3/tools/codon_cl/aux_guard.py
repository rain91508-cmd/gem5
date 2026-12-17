#!/usr/bin/env python3
"""aux_guard.py - census guard for the auxiliary-observer
hook arm (compiled-cosim landing, Option A).

The translator's hook arm is generic: it inserts calls to a
manifest-declared auxiliary module at manifest-declared
anchor sites in model method bodies, and emits a drain/word
export pair over the module's state. This guard is the
census that keeps the arm honest, in the tb_access_guard
pattern:

  1. MANIFEST: the aux manifest is well-formed - the aux
     block names a module file, a state global/type/factory
     and the flatten/word functions; every declared function
     exists in the aux module as a module-level def with
     complete annotations (the translator's declared-params
     mechanism pins helper signatures from annotations, so an
     unannotated aux function is a census violation); hook
     names are unique; hook kinds and argument expressions
     parse.
  2. GENERATION + AGREEMENT: a real generation with the
     manifest succeeds with zero problems; fields.json's aux
     section records exactly the manifest's hooks (names,
     sites, resolved counts); engine.codon defines the drain
     and word exports and no other eng_aux_* symbol.
  3. ANCHOR CENSUS: every hook's anchor is independently
     re-resolved against the current model sources - the
     guard re-implements the anchor match (whitespace-
     normalized statement text for statement anchors; callee
     tail name for call anchors) over the elaborated plan's
     own ASTs, and the occurrence index must land inside the
     counted matches, agreeing with the count the generator
     recorded.
  4. BOUNDARY: the translator source contains no trace of
     the aux module's content - none of its function names,
     its state global, or its module stem may appear in
     gen_engine.py. The arm is generic; the observer's
     content lives in the aux module + manifest only.

Exit 0 and prints AUX GUARD GREEN on success; any violation
prints AUX GUARD FAIL lines and exits 1.
"""

import ast
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
PYO3_DIR = os.path.normpath(os.path.join(_HERE, "..", ".."))
GEM5_DIR = os.path.normpath(
    os.path.join(PYO3_DIR, "..", "..", ".."))
PYMTL3_DIR = os.path.join(GEM5_DIR, "pymtl3_submodule")
MODEL_DIR = os.path.join(PYO3_DIR, "pymtl3")
GEN_ENGINE = os.path.join(
    PYMTL3_DIR, "tools", "codon_cl", "gen_engine.py")
BACKDOOR_MANIFEST = os.path.join(_HERE, "tb_access_manifest.json")
AUX_MANIFEST = os.path.join(_HERE, "aux", "cosim_aux_manifest.json")

for _p in (os.path.join(PYMTL3_DIR, "tools", "codon_cl"),
           PYMTL3_DIR, MODEL_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

FAILS = []


def fail(msg):
    FAILS.append(msg)
    print(f"AUX GUARD FAIL: {msg}")


def _norm_stmt(node):
    return " ".join(ast.unparse(node).split())


def _call_tail(func):
    node = func
    while isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return None


def _count_matches(stmts, hook):
    """The guard's own anchor matcher (written independently
    of the arm's, over the same semantics): every statement
    in the nested statement lists of the body, in document
    order, whose normalized text equals the anchor (statement
    kinds) or which contains a call to the anchor's tail name
    (call kinds). Returns the list of matches."""
    kind = hook["anchor"]["kind"]
    match = hook["anchor"]["match"]
    want = " ".join(match.split())
    out = []

    def visit(body):
        for st in body:
            if kind in ("after_stmt", "before_stmt"):
                if _norm_stmt(st) == want:
                    out.append(st)
            else:
                # Call anchors name the statement that
                # performs the call (its own value is the
                # call), not a compound statement containing
                # it in a nested suite.
                if isinstance(st, (ast.Expr, ast.Assign,
                                   ast.AnnAssign, ast.AugAssign,
                                   ast.Return)) and \
                        isinstance(st.value, ast.Call) and \
                        _call_tail(st.value.func) == match:
                    out.append(st)
            for field in ("body", "orelse", "finalbody"):
                sub = getattr(st, field, None)
                if isinstance(sub, list):
                    visit(sub)
            for h in getattr(st, "handlers", []) or []:
                visit(h.body)
            for c in getattr(st, "cases", []) or []:
                visit(c.body)

    visit(list(stmts))
    return out


def check_manifest():
    man = json.load(open(AUX_MANIFEST))
    aux = man.get("aux")
    if not isinstance(aux, dict):
        fail("manifest has no aux block")
        return None, None
    mod_path = os.path.join(os.path.dirname(AUX_MANIFEST),
                            aux["module"])
    if not os.path.isfile(mod_path):
        fail(f"aux module file missing: {mod_path}")
        return None, None
    spec = importlib.util.spec_from_file_location(
        "aux_guard_probe", mod_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    src = open(mod_path).read()
    tree = ast.parse(src)
    defs = {n.name: n for n in tree.body
            if isinstance(n, ast.FunctionDef)}
    declared = aux["functions"]
    for fn in declared:
        if fn not in defs:
            fail(f"declared aux function {fn} is not a "
                 f"module-level def in {aux['module']}")
            continue
        node = defs[fn]
        if node.returns is None or any(
                a.annotation is None for a in
                node.args.posonlyargs + node.args.args):
            fail(f"aux function {fn} lacks complete "
                 f"annotations (declared-params pinning "
                 f"requires them)")
    for key in ("state_factory", "flatten_fn", "word_fn"):
        if aux[key] not in declared:
            fail(f"aux {key} {aux[key]} not in functions")
    st_cls = getattr(mod, aux["state_type"], None)
    if st_cls is None:
        fail(f"state_type {aux['state_type']} not defined "
             f"in the aux module")
    hooks = man.get("hooks", [])
    names = [h["name"] for h in hooks]
    if len(names) != len(set(names)):
        fail("hook names are not unique")
    for h in hooks:
        if h["call"] not in declared:
            fail(f"hook {h['name']} calls undeclared "
                 f"function {h['call']}")
        if h["anchor"]["kind"] not in (
                "after_stmt", "before_stmt",
                "after_call", "before_call"):
            fail(f"hook {h['name']} has unknown anchor kind "
                 f"{h['anchor']['kind']}")
        for a in h["args"]:
            try:
                ast.parse(a, mode="eval")
            except SyntaxError as e:
                fail(f"hook {h['name']} arg {a!r} does not "
                     f"parse: {e}")
    return man, mod


def check_boundary(man):
    src = open(GEN_ENGINE).read()
    aux = man["aux"]
    banned = list(aux["functions"]) + [
        aux["state_global"],
        os.path.splitext(aux["module"])[0],
        "COSIM",
        "cosim",
    ]
    for tok in banned:
        if tok in src:
            fail(f"boundary violation: {tok!r} appears in "
                 f"gen_engine.py (the hook arm must stay "
                 f"generic)")


def check_generation(man):
    tmp = tempfile.mkdtemp(prefix="aux_guard_")
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([
        PYMTL3_DIR, MODEL_DIR,
    ])
    cmd = [
        sys.executable, GEN_ENGINE,
        "--module", "o3.o3_core_cl", "--class", "O3CoreCL",
        "--param", "cfg.initial_pc=2147483648",
        "--out", os.path.join(tmp, "engine.codon"),
        "--fields", os.path.join(tmp, "fields.json"),
        "--report", os.path.join(tmp, "report.txt"),
        "--map", os.path.join(tmp, "map.json"),
        "--backdoor-manifest", BACKDOOR_MANIFEST,
        "--aux-manifest", AUX_MANIFEST,
    ]
    r = subprocess.run(cmd, env=env, capture_output=True,
                       text=True)
    report = ""
    rp = os.path.join(tmp, "report.txt")
    if os.path.isfile(rp):
        report = open(rp).read()
    if r.returncode != 0 or "GENERATION REFUSED" in report:
        fail(f"generation with the aux manifest failed: "
             f"{report[-2000:]}")
        return
    import re

    m = re.search(r"(\d+) problem\(s\)", report)
    if not m or int(m.group(1)) != 0:
        fail(f"generation report is not clean: "
             f"{m.group(0) if m else 'no problem count'}")
    meta = json.load(open(os.path.join(tmp, "fields.json")))
    aux_map = meta.get("aux")
    if aux_map is None:
        fail("fields.json has no aux section")
        return
    want = {h["name"] for h in man["hooks"]}
    got = {h["name"] for h in aux_map["hooks"]}
    if want != got:
        fail(f"fields.json aux hooks {sorted(got)} != "
             f"manifest hooks {sorted(want)}")
    codon_src = open(os.path.join(tmp, "engine.codon")).read()
    import re as _re

    exports = set(_re.findall(r"def (eng_aux_\w+)\(", codon_src))
    if exports != {aux_map["drain_export"],
                   aux_map["word_export"]}:
        fail(f"engine.codon aux exports {sorted(exports)} != "
             f"the manifest pair "
             f"{aux_map['drain_export']}/"
             f"{aux_map['word_export']}")
    # Anchor census over the elaborated plan's own ASTs
    # (pristine: no hooks are inserted in this process).
    import gen_engine as ge
    import importlib

    from pymtl3 import DefaultPassGroup

    root_mod = importlib.import_module("o3.o3_core_cl")
    cls = getattr(root_mod, "O3CoreCL")
    params = {}
    ge._apply_dotted_params(
        cls, params, {"cfg": {"initial_pc": 2147483648}})
    tr = ge.Translator(cls, params)
    dut = cls(**params)
    dut.apply(DefaultPassGroup())
    root_plan = tr.build_root(dut)
    plans = {}

    def _walk(plan, prefix):
        plans[prefix] = plan
        for seg, sub in plan.sub_plans.items():
            _walk(sub, f"{prefix}.{seg}" if prefix else seg)

    _walk(root_plan, "")
    recorded = {h["name"]: h for h in aux_map["hooks"]}
    for h in man["hooks"]:
        plan = plans.get(h["component"])
        if plan is None:
            fail(f"hook {h['name']}: component "
                 f"{h['component']} not in the plan tree")
            continue
        named = {}
        for _ctx, bnode in plan.all_bodies():
            if isinstance(bnode, ast.FunctionDef):
                named.setdefault(bnode.name, {})[id(bnode)] = \
                    bnode
        for bname, (_kind, bnode) in plan.info.blocks.items():
            if isinstance(bnode, ast.FunctionDef):
                named.setdefault(bname, {})[id(bnode)] = bnode
        cands = list(named.get(h["method"], {}).values())
        if len(cands) != 1:
            fail(f"hook {h['name']}: method {h['method']} "
                 f"resolves to {len(cands)} bodies")
            continue
        matches = _count_matches(cands[0].body, h)
        occ = int(h["anchor"].get("occurrence", 1))
        if not (1 <= occ <= len(matches)):
            fail(f"hook {h['name']}: occurrence "
                 f"{occ} outside the "
                 f"{len(matches)} anchor matches in the "
                 f"current source")
        rec = recorded.get(h["name"])
        if rec is not None and \
                rec["matches"] != len(matches):
            fail(f"hook {h['name']}: generator recorded "
                 f"{rec['matches']} matches, guard census "
                 f"counts {len(matches)}")


def main():
    man, _mod = check_manifest()
    if man is not None:
        check_boundary(man)
        check_generation(man)
    if FAILS:
        print(f"AUX GUARD: {len(FAILS)} violation(s)")
        return 1
    print("AUX GUARD GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
