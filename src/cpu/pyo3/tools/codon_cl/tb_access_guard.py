#!/usr/bin/env python3
"""tb_access_guard.py - the tb backdoor's drift guard
(runable3_pricing.md section 3.2). Asserts, over the
bare-metal TB sources and the checked-in manifest:

1. Resolution: every tb_access_manifest.json entry
   resolves against the elaborated O3CoreCL tree - the
   guard runs the real generator with the manifest, and a
   BackdoorError (generation refused) fails the guard.
2. Agreement: the generated engine carries backdoor
   accessors for exactly the manifest entries - the
   fields.json state map matches the manifest entry by
   entry (storage, key/value types, rw), every recorded
   symbol is defined in the engine, and no other
   eng_bd_*/eng_addr_* accessor exists.
3. Drift: a static re-census of the TB sources (the
   census's static arm, mechanized). Every core-rooted
   state-shaped access - an attribute chain ending in a
   _state_* field, reached directly from the core or
   through a one-level local alias, plus the perf
   readout's data table - is a manifest entry or is on
   the guard's named exclusion list below; every
   core-rooted cfg_* read is on the exclusion list; a
   stale exclusion (no longer found in the sources)
   fails too.

The dynamic arm of the census lives in tb_access_trace.py
(the checked-in instrument); the guard is the static arm.

Usage: tb_access_guard.py [--manifest PATH]
Exit status 0 = all assertions hold.
"""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile

H = os.path.expanduser("~")
GUARD_DIR = os.path.dirname(os.path.abspath(__file__))
PYO3_DIR = os.path.normpath(os.path.join(GUARD_DIR, "..", ".."))
GEM5_DIR = os.path.normpath(os.path.join(PYO3_DIR, "..", "..", ".."))
GEN = os.path.join(GEM5_DIR, "pymtl3_submodule", "tools",
                   "codon_cl", "gen_engine.py")
PY = os.path.join(GEM5_DIR, "venv", "bin", "python")
DEFAULT_MANIFEST = os.path.join(GUARD_DIR,
                                "tb_access_manifest.json")
TB_SOURCES = [
    os.path.join(PYO3_DIR, "pymtl3", "o3_testbench",
                 "o3_core_bare_metal_tb_cl.py"),
    # The worker is the suite's golden driver: it constructs
    # the TB and ticks it, so its core-rooted accesses are
    # census surface too.
    os.path.join(PYO3_DIR, "_run_one_test_worker.py"),
]

# The named exclusion list (assertion 3): (path, field)
# pairs the census found and runable3 section 2.4 excludes
# from the manifest, each with its reason. The perf
# get_perf[...] rows are a family (the readout's method
# form), matched by prefix.
EXCLUSIONS = [
    ("iew.lsq.dtlb_probe", "cfg_DTLBPorts",
     "construct-time configuration read (TB construct): "
     "the TB reads back the DTLB port count it itself "
     "configured - the driver is the configurer, not a "
     "state consumer (runable3 section 2.4)"),
    ("control.commit", "_state_perf_loads",
     "diagnostic perf readout (get_perf_counters), "
     "excluded from manifest v1 (runable3 section 2.4)"),
    ("control.commit", "_state_perf_lr",
     "diagnostic perf readout, as above"),
    ("control.commit", "_state_perf_stores",
     "diagnostic perf readout, as above"),
    ("control.commit", "_state_perf_sc",
     "diagnostic perf readout, as above"),
    ("iew.lsq.lq_core", "_state_perf_store_violation",
     "diagnostic perf readout, as above"),
    ("control.rob", "_state_perf_squashes",
     "diagnostic perf readout, as above"),
]
PERF_METHOD_FAMILY = (
    "get_perf[...]",
    "the perf readout's method-form rows (get_perf() "
    "accessor calls): behavior, not state, and "
    "diagnostic-only (runable3 section 2.4)")

FAIL = []


def fail(msg):
    FAIL.append(msg)
    print("FAIL:", msg)


def chain_of(node):
    """[base_name, attr, ...] for an attribute chain rooted
    at a bare name, else None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return list(reversed(parts))
    return None


def census_file(path):
    """State-shaped and cfg-shaped core-rooted accesses in
    one TB source: a list of (path, field, kind, lineno)
    with kind in {"state", "cfg", "perf-method"}; paths are
    dotted, rooted below the core."""
    src = open(path).read()
    tree = ast.parse(src)
    found = []

    # The perf readout's data table: (path, attr) string
    # pairs rooted at "core." - data-driven accesses the
    # attribute-chain walk cannot see.
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for v in node.values:
                if isinstance(v, ast.Tuple) and len(v.elts) == 2 \
                        and all(isinstance(e, ast.Constant)
                                and isinstance(e.value, str)
                                for e in v.elts):
                    pth, attr = (v.elts[0].value,
                                 v.elts[1].value)
                    if not pth.startswith("core."):
                        continue
                    if attr.startswith("_state_"):
                        found.append((pth[5:], attr, "state",
                                      v.lineno))
                    elif attr.startswith("get_perf["):
                        found.append((pth[5:], attr,
                                      "perf-method", v.lineno))

    # Attribute chains, with one-level local aliases of
    # core-rooted chains (csr = s.core.iew.csr_file).
    funcs = [n for n in ast.walk(tree)
             if isinstance(n, (ast.FunctionDef,
                               ast.AsyncFunctionDef))]
    for func in funcs:
        aliases = {}
        for node in ast.walk(func):
            if isinstance(node, ast.Assign) \
                    and len(node.targets) == 1 \
                    and isinstance(node.targets[0], ast.Name):
                ch = chain_of(node.value)
                if ch and len(ch) >= 2 and ch[1] == "core":
                    aliases[node.targets[0].id] = ch[2:]
        for node in ast.walk(func):
            if not isinstance(node, ast.Attribute):
                continue
            ch = chain_of(node)
            if not ch:
                continue
            if len(ch) >= 3 and ch[1] == "core":
                rest = ch[2:]
            elif ch[0] in aliases and len(ch) >= 2:
                rest = aliases[ch[0]] + ch[1:]
            else:
                continue
            field = rest[-1]
            if field.startswith("_state_"):
                found.append((".".join(rest[:-1]), field,
                              "state", node.lineno))
            elif field.startswith("cfg_"):
                found.append((".".join(rest[:-1]), field,
                              "cfg", node.lineno))
    return found


def main():
    manifest_path = DEFAULT_MANIFEST
    if "--manifest" in sys.argv:
        manifest_path = sys.argv[
            sys.argv.index("--manifest") + 1]
    manifest = json.load(open(manifest_path))
    entries = manifest.get("entries", [])

    # ---- manifest well-formedness ----
    for e in entries:
        for key in ("root", "path", "field", "storage", "rw",
                    "tb_site", "reason"):
            if key not in e:
                fail(f"manifest entry lacks {key!r}: {e!r}")
        if e.get("storage") == "dict":
            for key in ("key_type", "value_type"):
                if key not in e:
                    fail(f"dict manifest entry lacks "
                         f"{key!r}: {e!r}")
        if e.get("storage") in ("record", "list_record") \
                and not e.get("leaves"):
            fail(f"record manifest entry lacks 'leaves': "
                 f"{e!r}")

    # ---- assertions 1+2: generate with the manifest ----
    env = dict(os.environ)
    env["PYTHONPATH"] = (
        os.path.join(GEM5_DIR, "pymtl3_submodule") + ":" +
        os.path.join(PYO3_DIR, "pymtl3"))
    with tempfile.TemporaryDirectory() as td:
        eng = os.path.join(td, "engine.codon")
        fields = os.path.join(td, "fields.json")
        rep = os.path.join(td, "report.txt")
        cmd = [PY, GEN, "--module", "o3.o3_core_cl",
               "--class", "O3CoreCL", "--out", eng,
               "--fields", fields, "--report", rep,
               "--map", os.path.join(td, "map.json"),
               "--backdoor-manifest", manifest_path]
        g = subprocess.run(cmd, capture_output=True,
                           text=True, env=env, cwd=td,
                           timeout=1800)
        if g.returncode != 0:
            tail = ""
            if os.path.exists(rep):
                tail = open(rep).read()[-800:]
            fail(f"resolution: generation with the manifest "
                 f"refused (rc={g.returncode}): {tail}")
            bd_map = []
            eng_text = ""
        else:
            meta = json.load(open(fields))
            bd_map = meta.get("backdoor", [])
            eng_text = open(eng).read()

    if g.returncode == 0:
        if len(bd_map) != len(entries):
            fail(f"agreement: state map carries "
                 f"{len(bd_map)} backdoor record(s) for "
                 f"{len(entries)} manifest entries")
        symbols = set()
        for e in entries:
            rec = next((r for r in bd_map
                        if r["root"] == e["root"]
                        and r["path"] == e["path"]
                        and r["field"] == e["field"]), None)
            if rec is None:
                fail(f"agreement: no state-map record for "
                     f"manifest entry {e['path']}.{e['field']}")
                continue
            for key, mkey in (("storage", "storage"),
                              ("key_type", "key_type"),
                              ("value_type", "element_type"),
                              ("rw", "rw")):
                if key in e and rec.get(mkey) != e[key]:
                    fail(f"agreement: {e['path']}.{e['field']} "
                         f"{key}: manifest {e[key]!r} != "
                         f"generated {rec.get(mkey)!r}")
            for sym in rec["symbols"].values():
                symbols.add(sym)
                if f"def {sym}(" not in eng_text:
                    fail(f"agreement: symbol {sym} recorded "
                         f"but not defined in the engine")
        present = set(re.findall(
            r"^def (eng_(?:bd|addr)_[A-Za-z0-9_]*)\(",
            eng_text, re.M))
        if present != symbols:
            fail(f"agreement: engine backdoor accessors "
                 f"{sorted(present)} != manifest symbols "
                 f"{sorted(symbols)}")

    # ---- assertion 3: drift census ----
    found = []
    for path in TB_SOURCES:
        found += [(p, f, k, f"{path}:{ln}")
                  for p, f, k, ln in census_file(path)]
    found = list(dict.fromkeys(found))
    manifest_keys = {(e["path"], e["field"]) for e in entries}
    exclusion_keys = {(p, f) for p, f, _r in EXCLUSIONS}
    seen_exclusions = set()
    perf_method_seen = False
    for p, f, kind, where in found:
        if kind == "perf-method":
            perf_method_seen = True
            continue
        if (p, f) in manifest_keys:
            continue
        if (p, f) in exclusion_keys:
            seen_exclusions.add((p, f))
            continue
        fail(f"drift: core-rooted {kind} access "
             f"{p}.{f} at {where} is neither a manifest "
             f"entry nor a named exclusion")
    for p, f in sorted(exclusion_keys - seen_exclusions):
        fail(f"drift: stale exclusion {p}.{f} - no longer "
             f"found in the TB sources")
    if not perf_method_seen:
        fail("drift: stale exclusion - the perf readout's "
             "get_perf[...] rows are gone")

    print(f"tb_access_guard: {len(entries)} manifest "
          f"entries, {len(found)} censused accesses, "
          f"{len(FAIL)} failure(s)")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
