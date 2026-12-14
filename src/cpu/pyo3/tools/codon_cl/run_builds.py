#!/usr/bin/env python3
"""run_builds.py - standing build-all check for Codon CL engines.

For every class in the sweep's class list, generate its engine with
the current gen_engine.py; for every root whose report is 0 problems
(generation-clean), attempt a `codon build -release` and record the
outcome. Generation-refused roots are listed with their problem
counts and are not built. Exits nonzero when any generation-clean
root (or the PulseAccumCL demo) fails to build, so it can gate.

Usage: run_builds.py [--out DIR] [--classes JSON] [--timeout SECS]
Defaults mirror the sweep drivers: classes /tmp/cl_classes.json,
output /tmp/cl_builds, per-build timeout 900s by default, with
named per-root budgets in BUILD_TIMEOUTS below.
"""
import concurrent.futures, json, os, re, subprocess, sys, time

H = os.path.expanduser("~")
GEN = H + "/gem5/pymtl3_submodule/tools/codon_cl/gen_engine.py"
PY = H + "/gem5/venv/bin/python"
CODON = "/Local/chenpeng/codon-test/codon/bin/codon"
BASE_ENV = dict(os.environ)
BASE_ENV["PYTHONPATH"] = (H + "/gem5/pymtl3_submodule:" +
                          H + "/gem5/src/cpu/pyo3/pymtl3")
PARAMS = {  # identical to the sweep drivers'
    "PerThreadFetchCL": ["--param", "cfg.tid=0"],
    "RASCL": ["--param", "cfg.depth=32"],
    "StorageManager": ["--param", "cfg.depth=8"],
    "StorageManagerCL": ["--param", "cfg.depth=8"],
}
DEMO = {"module": "accum_cl", "class": "PulseAccumCL",
        "extra_path": H + "/gem5/pymtl3_submodule/tools/codon_cl/demo"}
# Named per-root build budgets (seconds), keyed by class name.
# These override the --timeout default for the named root only;
# every other root keeps the 900s default, which is the gate's
# hang-detector and is not relaxed. MMUCL: its full compile
# measured ~1,022s on an unloaded box (type-diverse engine:
# two TLBs, two-stage walks, dozens of distinct dataclasses),
# so under the gate's own parallel load the 900s limit killed
# a build already proven good uncapped (see e_record.md).
# User ruling 2026-12-05 (grill 2): a named budget for MMU,
# not a global raise. O3CoreCL's entry was DELETED by the
# R-8 landing (runable2 section 2's disposition): the core
# engine is the table-free form plus the manifest backdoor,
# which builds in ~112s - the ordinary 900s roster budget
# covers it with room to spare.
BUILD_TIMEOUTS = {"MMUCL": 1800}

# Interface-only census landing (2026-12-06): roots in this set
# are generated with the FULL field census (--fields-mode all)
# instead of the interface-only default. O3CoreCL's enrollment
# was REMOVED by the R-8 landing (runable3): the run-able
# layer compares at the top-level interface only, TB state
# access goes through the regulated backdoor (BACKDOOR
# below), and the core's field table - the 388,910-line
# FIELDS_ALL engine - is retired. The set stays as the
# opt-in mechanism for any future root that grows a
# full-state differential.
FIELDS_ALL = set()

# R-8a-0 (runable3 section 3): roots generated with the
# tb_access_manifest backdoor. The generator emits backdoor
# accessors for exactly the manifest's entries naming the
# root; tb_access_guard.py regulates the set.
BACKDOOR = {"O3CoreCL"}
BACKDOOR_MANIFEST = (H + "/gem5/src/cpu/pyo3/tools/codon_cl/"
                     "tb_access_manifest.json")

# Generation-clean roots whose build is HELD: enrolled and
# reported HELD, not attempted, and not counted as a fail.
# CommitCL was held here by the commit-clean landing (its
# build carried the latent B-chain); the B-chain landing
# emptied the hold. L1DCacheCL was held by the bank_map
# removal landing (2026-12-07) for its own latent build
# chain (the _make_*_slots seed family); the L1D build-chain
# landing (2026-12-07) emptied the hold. A held root is
# named here, never silently unenrolled.
BUILD_HOLD = set()


def one(job, out_root, timeout):
    mod, cls = job["module"], job["class"]
    d = os.path.join(out_root, f"{mod}__{cls}")
    os.makedirs(d, exist_ok=True)
    env = dict(BASE_ENV)
    if job.get("extra_path"):
        env["PYTHONPATH"] = job["extra_path"] + ":" + env["PYTHONPATH"]
    eng = os.path.join(d, "engine.codon")
    rep = os.path.join(d, "report.txt")
    cmd = [PY, GEN, "--module", mod, "--class", cls, "--out", eng,
           "--fields", os.path.join(d, "fields.json"), "--report", rep,
           "--map", os.path.join(d, "map.json")] + PARAMS.get(cls, [])
    if cls in FIELDS_ALL:
        cmd += ["--fields-mode", "all"]
    if cls in BACKDOOR:
        cmd += ["--backdoor-manifest", BACKDOOR_MANIFEST]
    try:
        g = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=900, env=env, cwd=d)
        gen_rc = g.returncode
    except subprocess.TimeoutExpired:
        return (cls, "GENERATION TIMEOUT", "")
    probs = None
    if os.path.exists(rep):
        m = re.search(r"(\d+) problem\(s\)", open(rep).read())
        if m:
            probs = int(m.group(1))
    if probs is None:
        return (cls, f"GENERATION FAILED rc={gen_rc}", "")
    if probs > 0:
        return (cls, f"GENERATION REFUSED ({probs} problems)", "")
    if cls in BUILD_HOLD:
        return (cls, "HELD", "build held: L1D build chain "
                "(bankmap_pricing.md S3)")
    budget = BUILD_TIMEOUTS.get(cls, timeout)
    t_build = time.time()
    # S-C: an engine carrying the extern-link marker declares
    # sb_* @C externs whose symbols libstatic_isa.so provides;
    # link it (library name on the command line, its directory
    # on LIBRARY_PATH for the link and LD_LIBRARY_PATH for any
    # later run of the produced binary). All other engines
    # build exactly as before.
    build_cmd = [CODON, "build", "-release", "-o",
                 os.path.join(d, "engine"), eng]
    build_env = None
    if "codon_cl: extern-link libstatic_isa.so" in open(eng).read():
        isa_out = (H + "/gem5/src/cpu/pyo3/pymtl3/pyisa/out/riscv")
        build_cmd += ["-l", "static_isa"]
        build_env = dict(os.environ)
        build_env["LIBRARY_PATH"] = isa_out
        build_env["LD_LIBRARY_PATH"] = isa_out
    try:
        b = subprocess.run(build_cmd,
                           capture_output=True, text=True,
                           timeout=budget, cwd=d, env=build_env)
    except subprocess.TimeoutExpired:
        return (cls, "BUILD FAIL", f"timeout (>{budget}s budget)")
    if b.returncode == 0:
        if cls in BUILD_TIMEOUTS:
            return (cls, "BUILD PASS",
                    f"built in {time.time() - t_build:.0f}s "
                    f"of {budget}s budget")
        return (cls, "BUILD PASS", "")
    err = (b.stderr or b.stdout).strip().splitlines()
    first = next((ln.strip() for ln in err if "error" in ln.lower()),
                 err[0].strip() if err else f"rc={b.returncode}")
    return (cls, "BUILD FAIL", first[:200])


def main():
    args = sys.argv[1:]
    out_root = "/tmp/cl_builds"
    classes = "/tmp/cl_classes.json"
    timeout = 900
    while args:
        k = args.pop(0)
        if k == "--out":
            out_root = args.pop(0)
        elif k == "--classes":
            classes = args.pop(0)
        elif k == "--timeout":
            timeout = int(args.pop(0))
    jobs = [r for r in json.load(open(classes)) if "class" in r]
    jobs.append(DEMO)
    t0 = time.time()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(one, j, out_root, timeout): j for j in jobs}
        for f in concurrent.futures.as_completed(futs):
            results.append(f.result())
            print(results[-1][0], results[-1][1], results[-1][2],
                  flush=True)
    results.sort()
    print("\n=== run_builds summary ===")
    fails = 0
    for cls, status, detail in results:
        print(f"{cls:24s} {status}" + (f"  {detail}" if detail else ""))
        if status == "BUILD FAIL":
            fails += 1
    clean = sum(1 for _, s, _ in results
                if s in ("BUILD PASS", "BUILD FAIL"))
    print(f"clean roots: {clean}, build fails: {fails}, "
          f"elapsed {time.time() - t0:.0f}s")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
