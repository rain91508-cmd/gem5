#!/usr/bin/env python3
"""cfg_guard.py - the cfg bundle program's drift guard
(pricing section 4.5). Asserts, over the o3 package:

1. No resolutions: no `cfg_* is None` rebind sites remain
   (the one named exception is StorageManagerCL's
   cfg_entry_factory flat-parameter fallback, disposition
   F1's named fallback form).
2. No flat cfg: every bundled class's construct signature
   is exactly its bundle parameter (plus the factory's flat
   site on StorageManagerCL), and every bundle field has a
   default.
3. Construction completeness: every in-core construction
   of a bundled child either passes a bundle whole
   (cfg=cfg / cfg=cfg.<field>) or names every bundle field
   in an explicit bundle construction.
4. Single parentage: every bundled child class has at
   most one constructing parent class in the tree.
5. Unpack discipline: no construct body writes a bundle
   field, no bare cfg_* name survives in a converted
   construct, and every bundle field is read in its
   construct or is on the guard's construct-only list.
6. Default equality: at the default configuration, every
   in-core site value for a bundled child's field equals
   the child's bundle-field default, or the feed is on
   the guard's named divergence list (DIVERGENCES, with
   both values recorded).

Usage: cfg_guard.py [--root ~/gem5/src/cpu/pyo3/pymtl3]
Exit status 0 = all assertions hold.
"""
import ast
import dataclasses
import importlib
import os
import sys

# class -> (module, bundle class)
BUNDLED = {
    "StorageManagerCL": ("storage_manager_cl", "StorageManagerCfg"),
    "RASCL": ("ras_cl", "RASCfg"),
    "GshareV2CL": ("gshare_v2_cl", "GshareV2Cfg"),
    "BimodalV2CL": ("bimodal_v2_cl", "BimodalV2Cfg"),
    "SimpleIndirectPredictorCL": ("indirect_pred_cl",
                                  "SimpleIndirectPredictorCfg"),
    "TageV2CL": ("tage_v2_cl", "TageV2Cfg"),
    "BTBBankV2CL": ("btb_bank_v2_cl", "BTBBankV2Cfg"),
    "BTBv2CL": ("btb_v2_cl", "BTBv2Cfg"),
    "DecodeCL": ("decode_cl", "DecodeCfg"),
    "PerThreadFetchCL": ("per_thread_fetch_cl", "PerThreadFetchCfg"),
    "FTQCL": ("ftq_cl", "FTQCfg"),
    "FetchCL": ("fetch_cl", "FetchCfg"),
    "BPredUnitV2CL": ("bpred_unit_v2_cl", "BPredUnitV2Cfg"),
    "BACV2": ("bac_v2_cl", "BACV2Cfg"),
    "FrontendV2": ("frontend_cl", "FrontendV2Cfg"),
    "FreeListCL": ("free_list_cl", "FreeListCfg"),
    "RenameMapCL": ("rename_map_cl", "RenameMapCfg"),
    "RenameCL": ("rename_cl", "RenameCfg"),
    "ROBCL": ("rob_cl", "ROBCfg"),
    "CommitCL": ("commit_cl", "CommitCfg"),
    "O3ControlCL": ("o3_control_cl", "O3ControlCfg"),
    "DTLBProbeCL": ("dtlb_probe_cl", "DTLBProbeCfg"),
    "SQStoreCL": ("sq_store_cl", "SQStoreCfg"),
    "LQCoreCL": ("lq_core_cl", "LQCoreCfg"),
    "StoreSetCL": ("store_set_cl", "StoreSetCfg"),
    "LSQParentCL": ("lsq_parent_cl", "LSQParentCfg"),
    "IntIQCL": ("int_iq_cl", "IntIQCfg"),
    "MemIQCL": ("mem_iq_cl", "MemIQCfg"),
    "IQCL": ("iq_cl", "IQCfg"),
    "ReadOperandBaseCL": ("read_operand_base_cl", "ReadOperandCfg"),
    "PhysRegFileCL": ("phys_reg_file_cl", "PhysRegFileCfg"),
    "CSRFileCL": ("csr_file_cl", "CSRFileCfg"),
    "FUPoolCL": ("fu_pool_cl", "FUPoolCfg"),
    "ScoreboardCL": ("scoreboard_cl", "ScoreboardCfg"),
    "WriteBackCL": ("write_back_cl", "WriteBackCfg"),
    "DispatchCL": ("dispatch_cl", "DispatchCfg"),
    "IEWCL": ("iew_cl", "IEWCfg"),
    "O3CoreCL": ("o3_core_cl", "CoreCfg"),
}
BUNDLE_OF = {v[1]: k for k, v in BUNDLED.items()}
FLAT_OK = {"StorageManagerCL": {"cfg_entry_factory"}}
# Fields consumed in construct but never stored, per class
# (assertion 5's named set; extended only with a record).
CONSTRUCT_ONLY = {
    "O3CoreCL": {"num_phys_regs_per_class"},
    "RenameCL": {"num_checkpoints"},
}
# Fields carried on a bundle but never read by the
# construct, per class (assertion 5's named exceptions):
# CommitCfg.commit_policy - CommitCL's construct hardcodes
# COMMIT_POLICY_ROUND_ROBIN (commit_cl.py) and has never
# read the parameter; the field stays on the surface
# because O3Control's construction names it.
NEVER_READ = {
    "CommitCL": {"commit_policy"},
}
# Modules excluded from the scan: ftq_broken_cl.py is a
# dead legacy file (nothing imports it) that defines a
# second, flat FTQCL; it is not part of the component tree.
EXCLUDED_MODULES = {"ftq_broken_cl"}
# Assertion 6's named divergence list:
# (parent class, child class, field, site value, child default)
# at the default configuration. Filled from the guard's own
# derivation run at B-5 and frozen here.
DIVERGENCES = [
    ('BACV2', 'BPredUnitV2CL', 'cpred_l2_num_banks', '32', '2'),
    ('BACV2', 'BPredUnitV2CL', 'cpred_num_banks', '16', '1'),
    ('BPredUnitV2CL', 'BTBv2CL', 'num_sets', '256', '16'),
    ('BPredUnitV2CL', 'BimodalV2CL', 'hist_depth', '32', '64'),
    ('BPredUnitV2CL', 'BimodalV2CL', 'num_banks', '2', '1'),
    ('BPredUnitV2CL', 'BimodalV2CL', 'num_entries', '8192', '4096'),
    ('BPredUnitV2CL', 'BimodalV2CL', 'port_class', "'1RW'", "'2R1W'"),
    ('BPredUnitV2CL', 'BimodalV2CL', 'train_buf_depth', '4', '2'),
    ('BPredUnitV2CL', 'GshareV2CL', 'hist_depth', '32', '64'),
    ('BPredUnitV2CL', 'GshareV2CL', 'num_banks', '2', '1'),
    ('BPredUnitV2CL', 'GshareV2CL', 'num_counters', '8192', '4096'),
    ('BPredUnitV2CL', 'GshareV2CL', 'port_class', "'1RW'", "'2R1W'"),
    ('BPredUnitV2CL', 'GshareV2CL', 'shared_chkpt', 'True', 'False'),
    ('BPredUnitV2CL', 'GshareV2CL', 'train_buf_depth', '4', '2'),
    ('BPredUnitV2CL', 'RASCL', 'hist_depth', '32', '64'),
    ('BPredUnitV2CL', 'SimpleIndirectPredictorCL', 'hist_depth',
     '32', '64'),
    ('BPredUnitV2CL', 'SimpleIndirectPredictorCL', 'num_entries',
     '64', '256'),
    ('FTQCL', 'StorageManagerCL', 'enable_peek_port', 'True',
     'False'),
    ('FTQCL', 'StorageManagerCL', 'max_write_entries_per_cycle',
     '2', '1'),
    ('FTQCL', 'StorageManagerCL', 'support_squash_at_idx', 'False',
     'True'),
    ('IQCL', 'IntIQCL', 'issue_width', '4', '1'),
    ('IQCL', 'MemIQCL', 'issue_width', '5', '1'),
    ('LSQParentCL', 'DTLBProbeCL', 'DTLBPorts', '5', '1'),
    ('LSQParentCL', 'LQCoreCL', 'ResponseBufferDepth', '4', '1'),
]

FAIL = []


def fail(msg):
    FAIL.append(msg)
    print("FAIL:", msg)


def load_tree(root):
    o3dir = os.path.join(root, "o3")
    mods = {}
    for fn in sorted(os.listdir(o3dir)):
        if fn.endswith(".py") and fn[:-3] not in EXCLUDED_MODULES:
            path = os.path.join(o3dir, fn)
            src = open(path).read()
            mods[fn[:-3]] = (path, src, ast.parse(src))
    return mods


def constructs(tree):
    """yield (module, class name, construct FunctionDef)"""
    for mod, (_p, _s, t) in sorted(tree.items()):
        for node in t.body:
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) \
                            and item.name == "construct":
                        yield mod, node.name, item


def main():
    root = os.path.expanduser("~/gem5/src/cpu/pyo3/pymtl3")
    if "--root" in sys.argv:
        root = sys.argv[sys.argv.index("--root") + 1]
    tree = load_tree(root)

    # ---- assertion 1: no `cfg_* is None` rebind sites ----
    for mod, (_p, _s, t) in sorted(tree.items()):
        for node in ast.walk(t):
            if isinstance(node, ast.If) \
                    and isinstance(node.test, ast.Compare) \
                    and isinstance(node.test.left, ast.Name) \
                    and node.test.left.id.startswith("cfg_") \
                    and len(node.test.ops) == 1 \
                    and isinstance(node.test.ops[0], ast.Is) \
                    and isinstance(node.test.comparators[0],
                                   ast.Constant) \
                    and node.test.comparators[0].value is None:
                if mod == "storage_manager_cl" \
                        and node.test.left.id == "cfg_entry_factory":
                    continue  # disposition F1's named fallback
                fail("resolution site %s:%d (%s)"
                     % (mod, node.lineno, node.test.left.id))

    # ---- assertion 2: signatures + bundle defaults ----
    sys.path.insert(0, os.path.dirname(root))
    sys.path.insert(0, root)
    bundle_fields = {}
    for cls, (mod, bundle) in sorted(BUNDLED.items()):
        m = importlib.import_module("o3." + mod)
        bc = getattr(m, bundle)
        fields = dataclasses.fields(bc)
        bundle_fields[bundle] = [f.name for f in fields]
        for f in fields:
            if f.default is dataclasses.MISSING \
                    and f.default_factory is dataclasses.MISSING:
                fail("%s.%s lacks a default" % (bundle, f.name))
        found = False
        for mmod, cname, ctor in constructs(tree):
            if cname == cls and mmod == mod:
                found = True
                params = [a.arg for a in ctor.args.args[1:]] \
                    + [a.arg for a in ctor.args.kwonlyargs]
                flat = set(FLAT_OK.get(cls, set()))
                want = ["cfg"] + sorted(flat)
                if params != want and set(params) != set(want):
                    fail("%s construct params %s != %s"
                         % (cls, params, want))
        if not found:
            fail("%s: no construct found" % cls)

    # ---- assertions 3+4: construction sites ----
    parents = {}
    sites = []
    for mod, cname, ctor in constructs(tree):
        for node in ast.walk(ctor):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            if not isinstance(fn, ast.Name):
                continue
            child = fn.id
            if child not in BUNDLED:
                continue
            parents.setdefault(child, set()).add(cname)
            sites.append((mod, cname, child, node))
    for child, ps in sorted(parents.items()):
        if len(ps) > 1:
            fail("single parentage: %s constructed by %s"
                 % (child, sorted(ps)))
    for mod, cname, child, node in sites:
        bundle = BUNDLED[child][1]
        kw = {k.arg: k.value for k in node.keywords if k.arg}
        if "cfg" not in kw:
            if node.args and isinstance(node.args[0], ast.Call) \
                    and isinstance(node.args[0].func, ast.Name) \
                    and node.args[0].func.id == bundle:
                v = node.args[0]  # positional bundle construction
            elif node.args and isinstance(node.args[0],
                                          (ast.Attribute, ast.Name)):
                continue  # positional pass-down of a whole bundle
            else:
                fail("construction completeness: %s constructs %s "
                     "without cfg= (%s:%d)"
                     % (cname, child, mod, node.lineno))
                continue
        else:
            v = kw["cfg"]
        if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) \
                and v.func.id == bundle:
            named = {k.arg for k in v.keywords if k.arg}
            want = set(bundle_fields[bundle])
            if named != want:
                fail("construction completeness: %s -> %s names "
                     "%s, want %s (%s:%d)"
                     % (cname, child, sorted(named ^ want),
                        "every field", mod, node.lineno))
        elif isinstance(v, (ast.Attribute, ast.Name)):
            pass  # pass-down of a whole bundle
        else:
            fail("construction completeness: %s -> %s cfg= has "
                 "an unrecognized form (%s:%d)"
                 % (cname, child, mod, node.lineno))

    # ---- assertion 5: unpack discipline ----
    for cls, (mod, bundle) in sorted(BUNDLED.items()):
        for mmod, cname, ctor in constructs(tree):
            if cname != cls or mmod != mod:
                continue
            reads = set()
            for node in ast.walk(ctor):
                if isinstance(node, ast.Attribute) \
                        and isinstance(node.value, ast.Name) \
                        and node.value.id == "cfg":
                    reads.add(node.attr)
                if isinstance(node, ast.Name) \
                        and node.id.startswith("cfg_") \
                        and node.id not in FLAT_OK.get(cls, set()):
                    fail("unpack discipline: bare %s survives in "
                         "%s construct" % (node.id, cls))
                if isinstance(node, (ast.Assign, ast.AugAssign,
                                     ast.AnnAssign)):
                    tgts = node.targets if isinstance(
                        node, ast.Assign) else [node.target]
                    for t in tgts:
                        if isinstance(t, ast.Attribute) \
                                and isinstance(t.value, ast.Name) \
                                and t.value.id == "cfg":
                            fail("unpack discipline: %s writes "
                                 "cfg.%s" % (cls, t.attr))
            missing = set(bundle_fields[bundle]) - reads \
                - CONSTRUCT_ONLY.get(cls, set()) \
                - NEVER_READ.get(cls, set())
            if missing:
                fail("unpack discipline: %s fields never read in "
                     "construct: %s" % (cls, sorted(missing)))

    assertion6(root, tree, sites)

    print("cfg_guard: %d bundled classes, %d construction sites, "
          "%d failure(s)" % (len(BUNDLED), len(sites), len(FAIL)))
    return 1 if FAIL else 0



# ---- assertion 6: default equality (appended pass) ----
def _canon(v):
    if isinstance(v, (list, tuple)):
        return tuple(_canon(x) for x in v)
    if dataclasses.is_dataclass(v) and not isinstance(v, type):
        return ("dc", type(v).__name__, tuple(
            (f.name, _canon(getattr(v, f.name)))
            for f in dataclasses.fields(v)))
    return v


def assertion6(root, tree, sites):
    """Evaluate every explicit in-core bundle construction's
    field values at the default configuration and compare
    against the child bundle's field defaults. Mismatches
    must be on DIVERGENCES; stale entries fail."""
    derive = "--derive" in sys.argv
    seen = set()
    for mod, cname, child, node in sites:
        bundle = BUNDLED[child][1]
        kw = {k.arg: k.value for k in node.keywords if k.arg}
        v = kw.get("cfg")
        if v is None and node.args and isinstance(
                node.args[0], ast.Call):
            v = node.args[0]
        if not (isinstance(v, ast.Call)
                and isinstance(v.func, ast.Name)
                and v.func.id == bundle):
            continue
        m = importlib.import_module("o3." + mod)
        ns = dict(vars(m))
        if cname in BUNDLED:
            pmod, pbundle = BUNDLED[cname]
            pm = importlib.import_module("o3." + pmod)
            ns["cfg"] = getattr(pm, pbundle)()
        child_cls = getattr(
            importlib.import_module("o3." + BUNDLED[child][0]),
            bundle)
        defaults = child_cls()
        for k in v.keywords:
            if k.arg is None:
                continue
            try:
                val = eval(compile(ast.Expression(k.value),
                                   "<site>", "eval"), ns)
            except Exception:
                continue  # derivation locals etc: not evaluable
            dv = getattr(defaults, k.arg)
            if _canon(val) != _canon(dv):
                key = (cname, child, k.arg, repr(_canon(val)),
                       repr(_canon(dv)))
                seen.add(key)
                if key not in [tuple(d) for d in DIVERGENCES] \
                        and not derive:
                    fail("default equality: %s -> %s.%s = %r, "
                         "child default %r (unlisted divergence)"
                         % key)
    for d in DIVERGENCES:
        if tuple(d) not in seen:
            fail("default equality: stale divergence entry %r"
                 % (d,))
    if derive:
        print("DERIVED DIVERGENCES:")
        for key in sorted(seen):
            print("    %r," % (key,))
    return seen


if __name__ == "__main__":
    sys.exit(main())
